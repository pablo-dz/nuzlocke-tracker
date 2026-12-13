"""HTTP or HTTPS service for authenticated room operations and fact batches."""

import argparse
from contextlib import closing
from dataclasses import asdict
from functools import lru_cache
from hashlib import sha256
from secrets import token_urlsafe
from time import monotonic
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import IPv4Address
import json
from pathlib import Path
import re
import sqlite3
import ssl
from urllib.parse import parse_qs, urlsplit

from .storage import RoomStore
from .view import ViewConflict


DEFAULT_DATABASE = Path(__file__).resolve().parents[2] / ".local" / "rooms.sqlite3"
ROOM_PATH = re.compile(r"/v1/rooms/([^/]+)(?:/(members|run|facts|view))?")
MAX_BODY_BYTES = 2 * 1024 * 1024
LOCAL_HOST = "127.0.0.1"
DASHBOARD = Path(__file__).with_name("dashboard")
DASHBOARD_ASSETS = {
    "/dashboard": ("index.html", "text/html; charset=utf-8"),
    "/dashboard/style.css": ("style.css", "text/css; charset=utf-8"),
    "/dashboard/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


@lru_cache(maxsize=1)
def species_names():
    catalog = Path(__file__).resolve().parents[2] / "data" / "games" / "emerald" / "catalog.json"
    return json.dumps(json.loads(catalog.read_text(encoding="utf-8"))["species"], separators=(",", ":")).encode()


class RequestError(Exception):
    pass


class RoomHTTPServer(HTTPServer):
    """Serve one request at a time on loopback or on a private interface with TLS."""

    def __init__(self, database, port, *, host=LOCAL_HOST, certfile=None, keyfile=None):
        address = IPv4Address(host)
        if not address.is_private or address.is_unspecified or address.is_reserved:
            raise ValueError("Bind to a specific private IPv4 address")
        if (certfile is None) != (keyfile is None):
            raise ValueError("Supply both --tls-cert and --tls-key")
        if not address.is_loopback and certfile is None:
            raise ValueError("Serving on a private network interface requires TLS")
        self.tls = None
        if certfile is not None:
            self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
            self.tls.load_cert_chain(certfile, keyfile)
        self.database = database
        self.dashboard_tickets = {}
        with closing(RoomStore(database)):
            pass
        super().__init__((str(address), port), RoomHandler)

    def _prune_tickets(self):
        now = monotonic()
        self.dashboard_tickets = {key: value for key, value in self.dashboard_tickets.items()
                                  if value[2] > now}

    def service_actions(self):
        self._prune_tickets()

    def issue_dashboard_ticket(self, room_id, token):
        """Transient, bounded handoff to the browser; never persist a bearer."""
        self._prune_tickets()
        if len(self.dashboard_tickets) >= 128:
            raise RequestError(HTTPStatus.TOO_MANY_REQUESTS, "Too many pending dashboard openings")
        code = token_urlsafe(32)
        self.dashboard_tickets[sha256(code.encode("ascii")).digest()] = (room_id, token, monotonic() + 60)
        return code

    def redeem_dashboard_ticket(self, room_id, code, store):
        self._prune_tickets()
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code):
            raise ValueError("Invalid dashboard access")
        digest = sha256(code.encode("ascii")).digest()
        ticket = self.dashboard_tickets.get(digest)
        if ticket is None or ticket[0] != room_id:
            raise ValueError("Dashboard access expired or already used")
        del self.dashboard_tickets[digest]
        token = ticket[1]
        player = store.authenticate(token)
        if player is None or store.get_member(room_id, player) is None:
            raise RequestError(HTTPStatus.UNAUTHORIZED, "Dashboard access revoked")
        return token

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        if self.tls is not None:
            try:
                connection = self.tls.wrap_socket(connection, server_side=True)
            except OSError:
                connection.close()
                raise
        return connection, address


class RoomHandler(BaseHTTPRequestHandler):
    def _json_body(self, fields=None):
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
            raise RequestError(HTTPStatus.BAD_REQUEST, "A valid Content-Length is required")
        size = int(lengths[0])
        if size > MAX_BODY_BYTES:
            raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Request body exceeds the size limit")
        if self.headers.get_content_type() != "application/json":
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Expected application/json")
        body = self.rfile.read(size)
        if len(body) != size:
            raise ValueError("Incomplete request body")
        data = json.loads(body.decode("utf-8"))
        if not isinstance(data, dict) or (fields is not None and data.keys() != fields):
            raise ValueError("Unexpected JSON fields")
        return data

    def _player(self, store):
        auth = self.headers.get_all("Authorization", [])
        parts = auth[0].split() if len(auth) == 1 else []
        if len(parts) == 2 and parts[0].lower() == "bearer":
            player = store.authenticate(parts[1])
            if player is not None:
                return player
        raise RequestError(HTTPStatus.UNAUTHORIZED, "A valid player token is required")

    def _dispatch(self, store):
        url = urlsplit(self.path)
        if self.command == "GET" and not url.query:
            if url.path == "/health":
                return {"status": "ok", "service": "nuzlocke-rooms", "api_version": 1}
            if url.path == "/":
                return {"service": "nuzlocke-rooms", "health": "/health",
                        "api": "/v1/rooms", "dashboard": "/dashboard", "authentication": "Bearer token"}
        # Only a valid, private, unexpired invitation can provision a credential.
        invitation = re.fullmatch(r"/v1/rooms/([^/]+)/redeem", url.path)
        if invitation and self.command == "POST" and not url.query:
            data = self._json_body({"code", "token"})
            return asdict(store.redeem_invitation(invitation[1], data["code"], data["token"]))
        access = re.fullmatch(r"/v1/rooms/([^/]+)/dashboard-access", url.path)
        if access and self.command == "POST" and not url.query:
            data = self._json_body({"code"})
            return {"token": self.server.redeem_dashboard_ticket(access[1], data["code"], store)}
        player = self._player(store)
        ticket = re.fullmatch(r"/v1/rooms/([^/]+)/dashboard-ticket", url.path)
        if ticket and self.command == "POST" and not url.query:
            self._json_body(set())
            member = store.get_member(ticket[1], player)
            if member is None:
                raise RequestError(HTTPStatus.NOT_FOUND, "Room not found")
            token = self.headers.get("Authorization").split()[1]
            return {"code": self.server.issue_dashboard_ticket(member.room_id, token)}
        if url.path == "/v1/rooms" and self.command == "POST" and not url.query:
            data = self._json_body({"room_id", "name", "display_name"})
            room = store.create_room(data["room_id"], data["name"], player, data["display_name"])
            return asdict(room)

        match = ROOM_PATH.fullmatch(url.path)
        if match is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Route not found")
        room_id, section = match.groups()
        membership = store.get_member(room_id, player)
        if membership is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Room not found")
        room_id = membership.room_id
        if url.query and not (section in ("facts", "view") and self.command == "GET"):
            raise ValueError("Unexpected query parameters")
        if section is None and self.command == "GET":
            room = store.get_room(room_id)
            return {"room": asdict(room), "viewer_id": player,
                    "members": [asdict(member) for member in store.list_members(room_id)]}
        if section == "members" and self.command == "POST":
            if store.get_room(room_id).owner_id != player:
                raise RequestError(HTTPStatus.FORBIDDEN, "Only the room owner can add players")
            data = self._json_body({"player_id", "display_name"})
            if not store.has_player(data["player_id"]):
                raise ValueError("Player has no service credential")
            return asdict(store.join_room(room_id, data["player_id"], data["display_name"]))
        if section == "run" and self.command == "PUT":
            data = self._json_body({"source_id", "game_code"})
            return asdict(store.bind_run(room_id, player, data["source_id"], data["game_code"]))
        if section == "run" and self.command == "GET":
            binding = store.get_run(room_id, player)
            if binding is None:
                raise RequestError(HTTPStatus.NOT_FOUND, "Player has no linked run")
            return asdict(binding)
        if section == "facts" and self.command == "POST":
            return {"last_position": store.apply_batch(room_id, player, self._json_body())}
        if section == "facts" and self.command == "GET":
            return self._read_facts(store, room_id, player, url.query)
        if section == "view" and self.command == "PUT":
            return {"received_at": store.publish_view(room_id, player, self._json_body())}
        if section == "view" and self.command == "GET":
            values = parse_qs(url.query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
            if (not values.keys() <= {"player_id", "include_releases"}
                    or any(len(value) != 1 for value in values.values())
                    or values.get("include_releases", ["1"]) != ["1"]):
                raise ValueError("Unexpected query parameters")
            view = store.get_view(room_id, values.get("player_id", [player])[0],
                                  include_releases="include_releases" in values)
            if view is None:
                raise RequestError(HTTPStatus.NOT_FOUND, "Player has no shared observations in this room")
            return view
        raise RequestError(HTTPStatus.NOT_FOUND, "Route not found")

    def _read_facts(self, store, room_id, player, query):
        values = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
        if not values.keys() <= {"player_id", "after", "limit"} or any(len(value) != 1 for value in values.values()):
            raise ValueError("Unexpected query parameters")
        target = values.get("player_id", [player])[0]
        if store.get_run(room_id, target) is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "Player has no linked run in this room")
        after = int(values.get("after", ["0"])[0])
        limit = int(values.get("limit", ["64"])[0])
        return {"facts": store.read_facts(room_id, target, after, limit)}

    def _handle(self):
        if self.command == "GET" and self._serve_dashboard():
            return
        try:
            with closing(RoomStore(self.server.database)) as store:
                payload = self._dispatch(store)
            status = HTTPStatus.OK
        except RequestError as error:
            status, message = error.args
            payload = {"error": message}
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            status, payload = HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON request"}
        except ViewConflict as error:
            status, payload = HTTPStatus.CONFLICT, {"error": str(error)}
        except ValueError as error:
            status, payload = HTTPStatus.BAD_REQUEST, {"error": str(error)}
        except sqlite3.Error:
            status, payload = HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Room storage unavailable"}
        except TimeoutError:
            status, payload = HTTPStatus.REQUEST_TIMEOUT, {"error": "Request timed out"}
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if status == HTTPStatus.UNAUTHORIZED:
            self.send_header("WWW-Authenticate", 'Bearer realm="nuzlocke-rooms"')
        self.end_headers()
        self.wfile.write(body)

    def _serve_dashboard(self):
        path = self.path.partition("?")[0]
        if path == "/dashboard/species.json":
            body = species_names()
            content_type = "application/json"
        elif path in DASHBOARD_ASSETS:
            filename, content_type = DASHBOARD_ASSETS[path]
            body = (DASHBOARD / filename).read_bytes()
        else:
            return False
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True

    do_GET = do_POST = do_PUT = _handle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Serve the room API on loopback or on a private network with TLS")
    serve.add_argument("--port", type=int, default=8770)
    serve.add_argument("--host", default=LOCAL_HOST, help="IPv4 address of the interface to listen on")
    serve.add_argument("--tls-cert", type=Path, help="TLS certificate chain in PEM format")
    serve.add_argument("--tls-key", type=Path, help="TLS private key in PEM format")
    provision = commands.add_parser("issue-token", help="Issue or rotate a player's token locally")
    provision.add_argument("player_id", help="Stable UUID of the player")
    args = parser.parse_args()
    try:
        args.database.parent.mkdir(parents=True, exist_ok=True)
        if args.command == "issue-token":
            with closing(RoomStore(args.database)) as store:
                print(store.provision_player(args.player_id))
            return
        if not 0 <= args.port <= 65535:
            parser.error("Port must be between 0 and 65535")
        with RoomHTTPServer(args.database, args.port, host=args.host,
                            certfile=args.tls_cert, keyfile=args.tls_key) as server:
            scheme = "https" if server.tls is not None else "http"
            print(f"Room API listening on {scheme}://{args.host}:{server.server_port}", flush=True)
            server.serve_forever()
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.error(str(error))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
