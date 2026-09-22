"""Thread-safe, bounded logs shared by the UI and worker."""
import logging
from logging.handlers import RotatingFileHandler
import os
import sys
import threading


def get_app_path():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Logger:
    def __init__(self, path=None):
        self.log_path = path or os.path.join(get_app_path(), "login.log")
        self._lock = threading.RLock()
        self.last_message = None
        self._handler = RotatingFileHandler(
            self.log_path, maxBytes=512 * 1024, backupCount=2,
            encoding="utf-8", delay=True,
        )
        self._handler.setFormatter(logging.Formatter(
            "[%(asctime)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))

    def log(self, message):
        message = str(message).replace("\r", " ").replace("\n", " ")
        with self._lock:
            if message == self.last_message:
                return
            self.last_message = message
            record = logging.LogRecord("bjtu", logging.INFO, "", 0, message, (), None)
            try:
                self._handler.handle(record)
            except OSError:
                pass

    def tail(self, limit=60):
        with self._lock:
            try:
                with open(self.log_path, "rb") as stream:
                    stream.seek(0, os.SEEK_END)
                    size = stream.tell()
                    stream.seek(max(0, size - 65536))
                    lines = stream.read().decode("utf-8", errors="replace").splitlines()
                    if size > 65536:
                        lines = lines[1:]
                    return lines[-limit:]
            except OSError:
                return []

    def clear(self):
        with self._lock:
            try:
                self._handler.close()
                with open(self.log_path, "w", encoding="utf-8"):
                    pass
                self.last_message = None
                self.log("日志已清空")
                return True
            except OSError:
                return False


logger = Logger()
