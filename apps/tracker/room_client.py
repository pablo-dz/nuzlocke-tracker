"""Send saved tracker facts to a room independently of the mGBA receiver."""

from contextlib import closing, contextmanager
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import json
import re
import sqlite3
import ssl
import sys
from threading import Event, Thread
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID

if __package__:
    from .room_sync import read_batch
    from .room_view import read_room_view
    from .storage import TrackerStorage
else:
    from room_sync import read_batch
    from room_view import read_room_view
    from storage import TrackerStorage


DEFAULT_ROOM_URL = "http://127.0.0.1:8770"
REQUEST_TIMEOUT = 2
IDLE_INTERVAL = 0.5
VIEW_INTERVAL = 2
MAX_RETRY_INTERVAL = 15
MAX_RESPONSE_BYTES = 8192


class RetrySync(Exception):
    pass


def _cursor(response):
    position = response.get("last_position")
    if type(position) is not int or not 0 <= position <= 2**63 - 1:
        raise ValueError("Invalid cursor from the room service")
    return position


def room_tls_context(cafile=None):
    """Keep explicit private CAs; use public roots on Windows when available."""
    if cafile is None and sys.platform == "win32":
        try:
            import certifi
        except ImportError:
            pass
        else:
            cafile = certifi.where()
    return ssl.create_default_context(cafile=cafile)


class RoomClient:
    def __init__(self, url, room_id, token, *, cafile=None):
        endpoint = urlsplit(url)
        if (endpoint.scheme not in ("http", "https") or not endpoint.hostname or endpoint.username is not None
                or endpoint.path not in ("", "/") or endpoint.query or endpoint.fragment):
            raise ValueError("Room URL must be an HTTP or HTTPS origin")
        if endpoint.scheme == "http" and endpoint.hostname != "127.0.0.1":
            raise ValueError("HTTP is only available on 127.0.0.1. Use HTTPS for network rooms")
        if cafile is not None and endpoint.scheme != "https":
            raise ValueError("A room CA file requires HTTPS")
        self.host = endpoint.hostname
        self.port = endpoint.port if endpoint.port is not None else (443 if endpoint.scheme == "https" else 80)
        if not 1 <= self.port <= 65535:
            raise ValueError("Invalid room port")
        try:
            self.room_path = f"/v1/rooms/{UUID(room_id)}"
        except ValueError as error:
            raise ValueError("Room ID must be a UUID") from error
        if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise ValueError("Set NUZLOCKE_ROOM_TOKEN to the player's room token")
        self.headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        self.tls = room_tls_context(cafile) if endpoint.scheme == "https" else None

    def _request(self, method, route, payload):
        connection = (HTTPSConnection(self.host, self.port, timeout=REQUEST_TIMEOUT, context=self.tls)
                      if self.tls else HTTPConnection(self.host, self.port, timeout=REQUEST_TIMEOUT))
        with closing(connection):
            connection.request(method, self.room_path + route,
                               body=json.dumps(payload, separators=(",", ":")).encode(), headers=self.headers)
            with connection.getresponse() as response:
                if response.status in (408, 429) or 500 <= response.status <= 599:
                    raise RetrySync(f"HTTP {response.status}")
                if response.status == 409 and route == "/view":
                    raise RetrySync("The room view cursor changed")
                if response.status != 200:
                    raise ValueError(f"Room service rejected the request (HTTP {response.status})")
                expected_bytes = response.length
                body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("Room service response exceeds the size limit")
        if expected_bytes is not None and len(body) != expected_bytes:
            raise RetrySync("Room response ended before its advertised length")
        try:
            result = json.loads(body)
        except (ValueError, RecursionError):
            raise ValueError("Invalid JSON from the room service") from None
        if not isinstance(result, dict):
            raise ValueError("Invalid JSON from the room service")
        return result

    def bind(self, source_id, game_code):
        payload = {"source_id": source_id, "game_code": game_code}
        result = self._request("PUT", "/run", payload)
        if (result.get("source_id"), result.get("game_code")) != (source_id, game_code):
            raise ValueError("Room service returned a different run binding")
        return _cursor(result)

    def send_batch(self, batch):
        position = _cursor(self._request("POST", "/facts", batch))
        if position < batch["facts"][-1]["position"]:
            raise ValueError("Room service did not acknowledge the entire batch")
        return position

    def publish_view(self, source_id, view):
        result = self._request("PUT", "/view", dict(view, source_id=source_id))
        if not isinstance(result.get("received_at"), str):
            raise ValueError("Invalid room view acknowledgement")


def sync_loop(database, run_id, game_code, source_id, client, stop):
    """Poll the local journal and rebind after a transient failure."""
    try:
        with closing(TrackerStorage(database, run_id, game_code, run_mode="inspect")) as storage:
            position = None
            view_key, next_view = None, 0
            delay = IDLE_INTERVAL
            offline = False
            while not stop.is_set():
                try:
                    connecting = position is None
                    if connecting:
                        position = client.bind(source_id, game_code)
                        if stop.is_set():
                            return
                    batch = read_batch(storage, position)
                    if stop.is_set():
                        return
                    if batch["facts"]:
                        position = client.send_batch(batch)
                    elif monotonic() >= next_view:
                        next_view = monotonic() + VIEW_INTERVAL
                        pending = read_room_view(storage, position, view_key)
                        if pending is not None and not stop.is_set():
                            key, view = pending
                            client.publish_view(source_id, view)
                            view_key = key
                    if connecting:
                        print("[SYNC] Room connected", flush=True)
                    delay = IDLE_INTERVAL
                    offline = False
                    if not batch["facts"]:
                        stop.wait(IDLE_INTERVAL)
                except ssl.SSLCertVerificationError:
                    print("[SYNC] Room certificate verification failed. Check the URL and trusted CA. "
                          "Local tracking continues.", flush=True)
                    return
                except (OSError, HTTPException, RetrySync):
                    if not offline:
                        print("[SYNC] Room unavailable. Keeping facts in the local journal.", flush=True)
                    position = None
                    view_key, next_view = None, 0
                    offline = True
                    stop.wait(delay)
                    delay = min(delay * 2, MAX_RETRY_INTERVAL)
    except (ValueError, sqlite3.Error, OSError):
        # Never include remote response contents or credentials in the terminal.
        print("[SYNC] Synchronization stopped. Check the room, credential and saved cursor. "
              "Local tracking continues.", flush=True)


@contextmanager
def background_sync(database, run_id, game_code, source_id, client):
    stop = Event()
    worker = Thread(target=sync_loop, args=(database, run_id, game_code, source_id, client, stop), daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=REQUEST_TIMEOUT)
