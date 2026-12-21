"""One desktop window per OS user, shared by all launchers."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import inscrawler.ui.qt as ui_qt


def instance_directory() -> Path:
    location = ui_qt.QStandardPaths.writableLocation(
        ui_qt.QStandardPaths.StandardLocation.AppLocalDataLocation
    )
    if not location:
        raise OSError("No local application data directory")
    return Path(location)


class SingleInstance(ui_qt.QObject):
    """The lock owns the launch decision. The local socket only asks to show the UI."""

    activation_requested = ui_qt.Signal()

    def __init__(self, directory: Path):
        super().__init__()
        directory.mkdir(parents=True, exist_ok=True)
        path = directory.resolve() / "inscrawler.lock"
        self._lock = ui_qt.QLockFile(str(path))
        self._lock.setStaleLockTime(0)
        # Keep pipe names short and separate across user profiles.
        key = hashlib.sha256(os.fsencode(os.path.normcase(path))).hexdigest()[:24]
        self._name = f"inscrawler-{key}"
        self._server = ui_qt.QLocalServer(self)
        self._server.setSocketOptions(ui_qt.QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._activate)

    def start(self) -> bool:
        """Return True for the owner, False after notifying an existing owner."""
        # A simultaneous launch may see the lock just before listen() is ready.
        for wait_ms in (0, 50, 100, 200, 400):
            if self._lock.tryLock(wait_ms):
                self._listen()
                return True
            if self._lock.error() != ui_qt.QLockFile.LockError.LockFailedError:
                raise OSError(self._lock.error().name)
            socket = ui_qt.QLocalSocket()
            socket.connectToServer(self._name)
            if socket.waitForConnected(200):
                socket.disconnectFromServer()
                return False
        raise OSError("The running instance did not respond")

    def _listen(self):
        if self._server.listen(self._name):
            return
        # Unix can leave a socket behind after a crash. Only the lock owner
        # may clear it. On Windows even two live servers can share a pipe.
        if (
            os.name != "nt"
            and self._server.serverError()
            == ui_qt.QAbstractSocket.SocketError.AddressInUseError
            and ui_qt.QLocalServer.removeServer(self._name)
            and self._server.listen(self._name)
        ):
            return
        error = self._server.errorString()
        self.close()
        raise OSError(error)

    @ui_qt.Slot()
    def _activate(self):
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            socket.close()
            socket.deleteLater()
        self.activation_requested.emit()

    def close(self):
        self._server.close()
        if self._lock.isLocked():
            self._lock.unlock()
