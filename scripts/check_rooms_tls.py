"""Verify two independent trackers and room access over actual HTTPS loopback."""

from contextlib import ExitStack, closing
from pathlib import Path
import ssl
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from check_mgba_bridge import room_http_server, room_request, wait_for_room_cursor

from apps.rooms.storage import RoomStore
from apps.tracker.room_client import RoomClient, background_sync
from apps.tracker.room_sync import enroll_run, read_batch
from apps.tracker.storage import TrackerStorage


def check_certificate(client, source_id):
    try:
        client.bind(source_id, "BPEE")
    except ssl.SSLCertVerificationError:
        return
    raise AssertionError("The client accepted an untrusted or mismatched certificate")


def verify(directory):
    cert, key = (directory / name for name in ("server.pem", "server-key.pem"))
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                    "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)

    database = directory / "rooms.sqlite3"
    room_id, owner, guest = (str(uuid4()) for _ in range(3))
    path = f"/v1/rooms/{room_id}"
    with closing(RoomStore(database)) as store:
        owner_token = store.provision_player(owner)
        guest_token = store.provision_player(guest)

    with room_http_server(database, certfile=cert, keyfile=key) as port, ExitStack() as workers:
        url = f"https://localhost:{port}"
        room_request(port, owner_token, "POST", "/v1/rooms",
                     {"room_id": room_id, "name": "Oldale", "display_name": "May"}, cafile=cert)
        room_request(port, owner_token, "POST", f"{path}/members",
                     {"player_id": guest, "display_name": "Brendan"}, cafile=cert)
        check_certificate(RoomClient(url, room_id, owner_token), str(uuid4()))
        check_certificate(RoomClient(f"https://127.0.0.1:{port}", room_id, owner_token, cafile=cert), str(uuid4()))

        for player, token, badges in ((owner, owner_token, 1), (guest, guest_token, 3)):
            local = directory / f"{player}.sqlite3"
            with closing(TrackerStorage(local, "emerald", "BPEE")) as tracker:
                source = enroll_run(tracker)
                session = tracker.start_session()
                tracker.record_context_event(session, 1, "progress_observed",
                                             {"badge_mask": badges, "league_cleared": False})
                cursor = read_batch(tracker, 0)["facts"][-1]["position"]
            client = RoomClient(url, room_id, token, cafile=cert)
            workers.enter_context(background_sync(local, "emerald", "BPEE", source, client))
            wait_for_room_cursor(database, room_id, player, cursor, require_view=True)

        for token, peer, badges in ((owner_token, guest, 3), (guest_token, owner, 1)):
            result = room_request(port, token, "GET", f"{path}/view?player_id={peer}", cafile=cert)
            assert result["observation"]["progress"]["badge_mask"] == badges, result
    print("HTTPS verified for two independent trackers, including certificate trust and hostname checks")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="nuzlocke-room-tls-") as temporary:
        verify(Path(temporary))
