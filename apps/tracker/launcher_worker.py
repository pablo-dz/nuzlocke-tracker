"""Private launcher entry point: close the receiver cooperatively on stdin EOF."""

from contextlib import contextmanager
from functools import partial
import os
import socket
import sys
from threading import Event, Lock, Thread

from .main import main, serve


class ReceiverControl:
    def __init__(self):
        self.stopped = Event()
        self._lock = Lock()
        self._connection = None

    @contextmanager
    def track(self, connection):
        with self._lock:
            self._connection = connection
            if self.stopped.is_set():
                self._shutdown()
        try:
            yield
        finally:
            with self._lock:
                self._connection = None

    def _shutdown(self):
        if self._connection is not None:
            try:
                self._connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def stop(self):
        self.stopped.set()
        with self._lock:
            self._shutdown()


def run():
    control = ReceiverControl()

    def watch_parent():
        # The launcher owns this pipe. EOF also covers a launcher crash.
        os.read(sys.stdin.fileno(), 1)
        control.stop()

    Thread(target=watch_parent, daemon=True).start()
    try:
        main(receiver=partial(serve, control=control),
             token_prompt=lambda origin, **kwargs: os.getenv("NUZLOCKE_ROOM_TOKEN"))
    except KeyboardInterrupt:
        pass
    finally:
        print("[INFO] Tracker stopped", flush=True)


if __name__ == "__main__":
    run()
