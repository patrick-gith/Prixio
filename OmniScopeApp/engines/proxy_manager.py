"""Rotation de proxies et gestion de sessions partagées."""
import os
import random
from threading import Lock


class ProxyManager:
    _instance = None
    _lock = Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._init()
        return cls._instance

    def _init(self):
        raw = os.environ.get("OMNI_PROXIES", "")
        self.proxies = [p.strip() for p in raw.split(",") if p.strip()]
        self.failures = {p: 0 for p in self.proxies}

    def get(self):
        if not self.proxies:
            return None
        healthy = [p for p in self.proxies if self.failures.get(p, 0) < 3]
        pool = healthy or self.proxies
        return random.choice(pool)

    def mark_failure(self, proxy):
        if proxy in self.failures:
            self.failures[proxy] += 1

    def mark_success(self, proxy):
        if proxy in self.failures:
            self.failures[proxy] = 0
