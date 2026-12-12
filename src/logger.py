"""Thread-safe recent messages for the current session."""
from collections import deque
from datetime import datetime
import threading


class Logger:
    def __init__(self):
        self._lines = deque(maxlen=60)
        self._lock = threading.RLock()
        self.last_message = None

    def log(self, message):
        message = str(message).replace("\r", " ").replace("\n", " ")
        with self._lock:
            if message != self.last_message:
                self.last_message = message
                self._lines.append(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}")

    def tail(self, limit=60):
        with self._lock:
            return list(self._lines)[-limit:] if limit > 0 else []

    def clear(self):
        with self._lock:
            self._lines.clear()
            self.last_message = None
            self.log("日志已清空")
            return True


logger = Logger()
