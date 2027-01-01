"""Shared password, independent idle deadlines per browser session."""
import json
import secrets
import threading
import time
from pathlib import Path

LOGIN = '/api/v1/auth/login'
SESSION = '/api/v1/auth/session'
POSTS = (LOGIN, '/api/v1/switches', '/api/v1/drive', '/api/v1/shuttle')


class Sessions:
    def __init__(self, password='', minutes=30):
        self.password = password.encode()
        self.timeout = minutes * 60
        self.lock = threading.Lock()
        self.sessions = {}
        self.failures = {}

    @classmethod
    def load(cls):
        try:
            config = json.loads(Path(__file__).with_name('config.json').read_text(encoding='utf-8-sig'))
            password = config['controlPassword']
            minutes = config.get('sessionTimeoutMinutes', 30)
            if isinstance(password, str) and password.strip() and type(minutes) is int and 0 < minutes <= 1440:
                return cls(password, minutes)
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return cls()

    def login(self, ip, password):
        with self.lock:
            now = time.monotonic()
            self.failures = {k:v for k,v in self.failures.items() if v[1] > now}
            count, until = self.failures.get(ip, (0, now + 60))
            if count >= 5:
                return 429, dict(message="Zu viele Versuche. Bitte gleich erneut versuchen.")
            if not self.password:
                return 403, dict(message="Steuerung nicht konfiguriert")
            if not isinstance(password, str) or not secrets.compare_digest(password.encode(), self.password):
                self.failures[ip] = (count + 1, until)
                return 401, dict(message="Falsches Passwort")
            self.failures.pop(ip, None)
            self.sessions = {k:v for k,v in self.sessions.items() if v > now}
            key = secrets.token_urlsafe(32)
            self.sessions[key] = now + self.timeout
            return 200, dict(key=key, remaining=self.timeout)

    def remaining(self, key, renew=False):
        with self.lock:
            now = time.monotonic()
            if self.sessions.get(key, 0) <= now:
                self.sessions.pop(key, None)
                return 0
            if renew:
                self.sessions[key] = now + self.timeout
            return self.sessions[key] - now
