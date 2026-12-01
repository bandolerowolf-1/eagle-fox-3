"""Ajustes, marcadores e historial (JSON en la carpeta de datos del usuario). Sin Qt."""
from __future__ import annotations

import time
from collections import Counter
from urllib.parse import urlparse

from util import data_dir, json_load, json_save

DEFAULTS: dict = {
    "search_engine": "DuckDuckGo",
    "startup": "newtab",  # newtab | home | restore
    "homepage": "https://duckduckgo.com",
    "https_first": True,
    "eagleclaw_enabled": True,
    "eagleclaw_service": True,
    "eagleclaw_url": "http://127.0.0.1:47831",
    "block_trackers_subrequests": True,
    "send_gpc": True,
    "ask_download_location": False,
    "download_dir": "",
    "proxy_mode": "direct",  # direct | tor | custom
    "proxy_type": "socks5",  # socks5 | http
    "proxy_host": "127.0.0.1",
    "proxy_port": 1081,
    "tor_path": "",
    "tor_port": 9150,
    "session_urls": [],
    "stats_blocked_total": 0,
    "default_zoom": 100,
}


class Store:
    def __init__(self) -> None:
        self.dir = data_dir()
        self._settings_path = self.dir / "settings.json"
        self._bookmarks_path = self.dir / "bookmarks.json"
        self._history_path = self.dir / "history.json"
        self.settings: dict = {**DEFAULTS, **json_load(self._settings_path, {})}
        self.bookmarks: list[dict] = json_load(self._bookmarks_path, [])
        self.history: list[dict] = json_load(self._history_path, [])
        self._dirty: set[str] = set()

    # ------------------------------------------------------------ ajustes
    def get(self, key: str, default=None):
        return self.settings.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value) -> None:
        self.settings[key] = value
        self._dirty.add("settings")

    # ------------------------------------------------------------ marcadores
    def is_bookmarked(self, url: str) -> bool:
        return any(b["url"] == url for b in self.bookmarks)

    def toggle_bookmark(self, url: str, title: str) -> bool:
        """Devuelve True si quedo marcado, False si se quito."""
        for b in self.bookmarks:
            if b["url"] == url:
                self.bookmarks.remove(b)
                self._dirty.add("bookmarks")
                return False
        self.bookmarks.append({"title": title or url, "url": url})
        self._dirty.add("bookmarks")
        return True

    def remove_bookmark(self, url: str) -> None:
        self.bookmarks = [b for b in self.bookmarks if b["url"] != url]
        self._dirty.add("bookmarks")

    # ------------------------------------------------------------ historial
    def add_history(self, url: str, title: str) -> None:
        if urlparse(url).scheme not in ("http", "https"):
            return
        now = time.time()
        if self.history and self.history[-1]["url"] == url and now - self.history[-1]["ts"] < 5:
            self.history[-1]["title"] = title or self.history[-1]["title"]
        else:
            self.history.append({"title": title or url, "url": url, "ts": now})
            if len(self.history) > 5000:
                self.history = self.history[-5000:]
        self._dirty.add("history")

    def clear_history(self) -> None:
        self.history = []
        self._dirty.add("history")

    def top_sites(self, n: int = 8) -> list[tuple[str, str]]:
        counts: Counter = Counter()
        titles: dict[str, str] = {}
        for h in self.history:
            host = urlparse(h["url"]).netloc
            if host:
                counts[host] += 1
                titles[host] = h["title"]
        out = []
        for host, _ in counts.most_common(n):
            out.append((titles[host][:24] or host, "https://" + host))
        return out

    # ------------------------------------------------------------ guardado
    def flush(self) -> None:
        if "settings" in self._dirty:
            json_save(self._settings_path, self.settings)
        if "bookmarks" in self._dirty:
            json_save(self._bookmarks_path, self.bookmarks)
        if "history" in self._dirty:
            json_save(self._history_path, self.history)
        self._dirty.clear()
