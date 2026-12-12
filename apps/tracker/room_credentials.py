"""Opt-in room credentials stored in the operating system's native vault."""

import hashlib
import json
import sys


ACCOUNT = "room-token"


def native_store():
    """Never select a third-party or plaintext keyring backend."""
    try:
        if sys.platform == "darwin":
            from keyring.backends.macOS import Keyring
            return Keyring()
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring
            return WinVaultKeyring()
    except Exception:
        # Optional library or native vault unavailable. No insecure fallback.
        return None
    return None


def credential_service(origin, room_id, database, run_id):
    """Separate different rooms, origins and local runs, even on one machine."""
    scope = json.dumps([str(database.resolve()), run_id], ensure_ascii=True)
    digest = hashlib.sha256(scope.encode("utf-8")).hexdigest()
    return f"Nuzlocke Tracker: {origin} / {room_id} / {digest}"
