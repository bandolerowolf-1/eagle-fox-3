from __future__ import annotations
import json, re, ssl, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE
USER_AGENT = "VLC/3.0.20 LibVLC/3.0.20"

class IPTVMerger:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.sources_file = self.data_dir / "sources.json"
        self.merged_m3u = self.data_dir / "merged_playlist.m3u"
        self.merged_json = self.data_dir / "merged_channels.json"
        self.merged_epg = self.data_dir / "merged_epg.json"

    def load_sources(self) -> dict:
        if self.sources_file.is_file():
            try:
                return json.loads(self.sources_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"playlists": [], "epgs": []}

    def save_sources(self, data: dict) -> None:
        self.sources_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def add_playlist(self, name: str, url_or_path: str) -> dict:
        data = self.load_sources()
        item = {
            "id": f"pl_{len(data['playlists'])+1}_{abs(hash(url_or_path))%99999}",
            "name": name.strip() or "Lista IPTV",
            "source": url_or_path.strip(),
            "enabled": True,
        }
        data["playlists"] = [p for p in data["playlists"] if p["source"] != item["source"]]
        data["playlists"].append(item)
        self.save_sources(data)
        return self.rebuild_all()

    def remove_playlist(self, pl_id: str) -> dict:
        data = self.load_sources()
        data["playlists"] = [p for p in data["playlists"] if p.get("id") != pl_id]
        self.save_sources(data)
        return self.rebuild_all()

    def add_epg(self, name: str, url_or_path: str) -> dict:
        data = self.load_sources()
        item = {
            "id": f"epg_{abs(hash(url_or_path))%99999}",
            "name": name.strip() or "Guia EPG",
            "source": url_or_path.strip(),
            "enabled": True,
        }
        data["epgs"] = [e for e in data["epgs"] if e["source"] != item["source"]]
        data["epgs"].append(item)
        self.save_sources(data)
        return self.rebuild_epg()

    def _fetch_text(self, src: str) -> str:
        if src.startswith(("http://", "https://")):
            req = urllib.request.Request(src, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=20, context=_SSL_CTX) as resp:
                return resp.read(15 * 1024 * 1024).decode("utf-8", errors="replace")
        p = Path(src)
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""

    def _parse_extinf(self, line: str, source_name: str) -> dict:
        name = line.split(",")[-1].strip() or "Canal sin nombre"
        def attr(k: str) -> str:
            m = re.search(rf'{k}="([^"]*)"', line, re.IGNORECASE)
            return m.group(1).strip() if m else ""
        return {
            "tvg_id": attr("tvg-id"),
            "name": name,
            "logo": attr("tvg-logo"),
            "group": attr("group-title") or "General",
            "source_name": source_name,
        }

    def rebuild_all(self) -> dict:
        data = self.load_sources()
        channels = []
        seen_urls = set()
        chno = 1

        for pl in data.get("playlists", []):
            if not pl.get("enabled", True):
                continue
            try:
                raw = self._fetch_text(pl["source"])
            except Exception:
                continue
            meta = None
            for line in raw.splitlines():
                s = line.strip()
                if not s:
                    continue
                if s.startswith("#EXTINF:"):
                    meta = self._parse_extinf(s, pl.get("name", "Lista"))
                elif not s.startswith("#"):
                    if s not in seen_urls:
                        seen_urls.add(s)
                        entry = meta or {"tvg_id": "", "name": f"Canal {chno}", "logo": "", "group": "General", "source_name": pl.get("name", "Lista")}
                        entry["chno"] = chno
                        entry["url"] = s
                        channels.append(entry)
                        chno += 1
                    meta = None

        m3u_lines = ["#EXTM3U"]
        for ch in channels:
            m3u_lines.append(
                f'#EXTINF:-1 tvg-id="{ch["tvg_id"]}" tvg-chno="{ch["chno"]}" tvg-logo="{ch["logo"]}" group-title="{ch["group"]}",{ch["name"]}\n{ch["url"]}'
            )
        self.merged_m3u.write_text("\n".join(m3u_lines), encoding="utf-8")
        self.merged_json.write_text(json.dumps(channels, ensure_ascii=False), encoding="utf-8")
        return {"ok": True, "total": len(channels), "playlists": data.get("playlists", [])}

    def rebuild_epg(self) -> dict:
        data = self.load_sources()
        programmes: dict[str, list[dict]] = {}
        for epg in data.get("epgs", []):
            if not epg.get("enabled", True):
                continue
            try:
                raw = self._fetch_text(epg["source"])
                root = ET.fromstring(raw)
                for prog in root.findall("programme"):
                    cid = prog.attrib.get("channel", "")
                    if not cid:
                        continue
                    title_el = prog.find("title")
                    desc_el = prog.find("desc")
                    programmes.setdefault(cid, []).append({
                        "start": prog.attrib.get("start", ""),
                        "stop": prog.attrib.get("stop", ""),
                        "title": title_el.text if title_el is not None and title_el.text else "",
                        "desc": desc_el.text if desc_el is not None and desc_el.text else "",
                    })
            except Exception:
                continue
        self.merged_epg.write_text(json.dumps(programmes, ensure_ascii=False), encoding="utf-8")
        return {"ok": True, "epg_channels": len(programmes)}

    def get_channels(self) -> list[dict]:
        if self.merged_json.is_file():
            try:
                return json.loads(self.merged_json.read_text(encoding="utf-8"))
            except Exception:
                pass
        return []

    def get_epg(self) -> dict:
        if self.merged_epg.is_file():
            try:
                return json.loads(self.merged_epg.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}
