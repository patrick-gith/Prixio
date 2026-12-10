"""Pool de navigateurs Playwright réutilisables par worker Celery."""
import atexit
import threading


class BrowserPool:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._browser = None
                    cls._instance._playwright = None
                    cls._instance._lock = threading.Lock()
                    atexit.register(cls._instance.shutdown)
        return cls._instance

    def _ensure(self):
        if self._browser is not None:
            return
        with self._lock:
            if self._browser is not None:
                return
            from playwright.sync_api import sync_playwright
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled",
                      "--no-sandbox"],
            )

    def get(self):
        self._ensure()
        return self._browser

    def new_context(self, **kwargs):
        self._ensure()
        defaults = dict(
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/131.0.0.0 Safari/537.36"),
            viewport={"width": 1366, "height": 768},
            locale="fr-FR",
        )
        defaults.update(kwargs)
        return self._browser.new_context(**defaults)

    def shutdown(self):
        try:
            if self._browser:
                self._browser.close()
                self._browser = None
            if self._playwright:
                self._playwright.stop()
                self._playwright = None
        except Exception:
            pass
