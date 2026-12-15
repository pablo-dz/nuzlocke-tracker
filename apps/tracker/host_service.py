"""Own one loopback-only room service for the lifetime of the desktop host."""
from pathlib import Path
import socket
import sys
from threading import Thread

from apps.rooms.server import DEFAULT_DATABASE, LOCAL_HOST, RoomHTTPServer


class OwnedRoomHTTPServer(RoomHTTPServer):
    """Do not allow competing binds on Windows (SO_REUSEADDR differs there)."""
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class HostService:
    def __init__(self, database=DEFAULT_DATABASE, port=8770):
        self.database = Path(database).absolute()
        self.port = port
        self.server = None
        self.thread = None

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self):
        """Never attach to an unknown listener or bind to an external interface."""
        if self.running:
            return
        self.stop()
        self.database.parent.mkdir(parents=True, exist_ok=True)
        try:
            server = OwnedRoomHTTPServer(self.database, self.port, host=LOCAL_HOST)
        except OSError as error:
            raise ValueError("No se pudo iniciar el servidor local. Comprueba que no haya otro servidor abierto. "
                             "Para un servidor externo usa Administración manual.") from error
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        try:
            thread.start()
        except BaseException:
            server.server_close()
            raise
        self.server, self.thread = server, thread

    def stop(self):
        """Finish the owned listener only; an external server is never stopped."""
        if self.server is not None:
            if self.running:
                self.server.shutdown()
                self.thread.join()
            self.server.server_close()
            self.server = self.thread = None
