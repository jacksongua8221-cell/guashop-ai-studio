"""Chinese & Display Font Registry (`font_hub.py`) — Bundled SIL Open-Source + Windows System + Custom Imported Fonts."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any

from .config import ASSETS, DATA, Store, now_iso

FONT_EXTS = {".ttf", ".otf", ".ttc"}

# Common Windows CJK / E-Commerce Display Fonts (checked dynamically on disk)
WINDOWS_CJK_CANDIDATES: tuple[tuple[str, str, str, str], ...] = (
    ("win_msyhbd", "微软雅黑粗体（电商默认）", "Microsoft YaHei", "msyhbd.ttc"),
    ("win_msyh", "微软雅黑常规", "Microsoft YaHei", "msyh.ttc"),
    ("win_simhei", "中易黑体（稳重醒目）", "SimHei", "simhei.ttf"),
    ("win_dengb", "等线粗体（现代简约）", "DengXian", "Dengb.ttf"),
    ("win_kaiti", "中易楷体（温润亲切）", "KaiTi", "simkai.ttf"),
    ("win_fangsong", "中易仿宋（书卷纪实）", "FangSong", "simfang.ttf"),
    ("win_simli", "中易隶书（国潮传统）", "LiSu", "SIMLI.TTF"),
    ("win_simyou", "中易幼圆（亲和母婴）", "YouYuan", "SIMYOU.TTF"),
    ("win_sthupo", "华文琥珀（促销海报）", "STHupo", "STHUPO.TTF"),
    ("win_stxingka", "华文行楷（书法大气）", "STXingkai", "STXINGKA.TTF"),
    ("win_stxinwei", "华文新魏（品质背书）", "STXinwei", "STXINWEI.TTF"),
    ("win_fzshuti", "方正舒体", "FZShuTi", "FZSTK.TTF"),
)


def _read_ttf_windows_family(font_path: Path, fallback: str) -> str:
    """Read Windows Unicode (platformID=3) family name from TTF/OTF `name` table for exact libass matching."""
    try:
        raw = font_path.read_bytes()
        if len(raw) < 12:
            return fallback
        num_tables = int.from_bytes(raw[4:6], "big")
        if raw[:4] == b"ttcf":
            # TTC header -> read first font offset
            if len(raw) < 16:
                return fallback
            first_off = int.from_bytes(raw[12:16], "big")
            num_tables = int.from_bytes(raw[first_off + 4 : first_off + 6], "big")
            tbl_base = first_off + 12
        else:
            tbl_base = 12

        name_offset = 0
        for i in range(min(num_tables, 64)):
            pos = tbl_base + i * 16
            if pos + 16 > len(raw):
                break
            tag = raw[pos : pos + 4]
            if tag == b"name":
                name_offset = int.from_bytes(raw[pos + 8 : pos + 12], "big")
                break
        if not name_offset or name_offset + 6 > len(raw):
            return fallback

        count = int.from_bytes(raw[name_offset + 2 : name_offset + 4], "big")
        str_offset = name_offset + int.from_bytes(raw[name_offset + 4 : name_offset + 6], "big")
        en_name = ""
        zh_name = ""
        for i in range(min(count, 200)):
            rec = name_offset + 6 + i * 12
            if rec + 12 > len(raw):
                break
            pid = int.from_bytes(raw[rec : rec + 2], "big")
            eid = int.from_bytes(raw[rec + 2 : rec + 4], "big")
            lid = int.from_bytes(raw[rec + 4 : rec + 6], "big")
            nid = int.from_bytes(raw[rec + 6 : rec + 8], "big")
            slen = int.from_bytes(raw[rec + 8 : rec + 10], "big")
            soff = int.from_bytes(raw[rec + 10 : rec + 12], "big")
            if pid == 3 and eid in (1, 10) and nid == 1 and str_offset + soff + slen <= len(raw):
                val = raw[str_offset + soff : str_offset + soff + slen].decode("utf-16-be", errors="ignore").strip("\x00 ")
                if not val:
                    continue
                if lid == 0x0409:
                    en_name = val
                elif lid == 0x0804:
                    zh_name = val
                elif not zh_name:
                    zh_name = val
        return en_name or zh_name or fallback
    except Exception:
        return fallback


class FontHub:
    """Discovers bundled SIL open-source fonts, Windows system fonts, and custom imported fonts, and prepares libass `fontsdir`."""

    def __init__(self, store: Store | None = None) -> None:
        self.store = store or Store(DATA)
        self.custom_dir = self.store.root / "custom-fonts"
        self.bundle_dir = self.store.root / "font-bundle"
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        self.bundle_dir.mkdir(parents=True, exist_ok=True)

    def list_fonts(self) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        # 1. Bundled SIL OFL 1.1 Open-Source Fonts (`assets/fonts/manifest.json`)
        manifest_path = ASSETS / "fonts" / "manifest.json"
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                manifest = []
            # Re-order e-commerce punchy display fonts first!
            priority_order = {"huangyou": 0, "sans": 1, "kuaile": 2, "xiaowei": 3, "wenkai": 4, "mashan": 5, "serif": 6, "longcang": 7}
            manifest_sorted = sorted(
                [m for m in manifest if isinstance(m, dict)],
                key=lambda x: priority_order.get(str(x.get("id") or ""), 99),
            )
            for m in manifest_sorted:
                rel_file = str(m.get("file") or "").strip()
                fpath = (ASSETS.parent / rel_file) if rel_file else None
                if not fpath or not fpath.is_file():
                    continue
                fid = f"bundled_{m.get('id')}"
                ass_family = _read_ttf_windows_family(fpath, str(m.get("family") or m.get("label") or "Microsoft YaHei"))
                items.append({
                    "id": fid,
                    "label": str(m.get("label") or ass_family),
                    "family": ass_family,
                    "css_family": str(m.get("family") or ass_family),
                    "path": str(fpath.resolve()),
                    "file_url": fpath.resolve().as_uri(),
                    "rel_asset": "../" + rel_file.replace("\\", "/"),
                    "source": "bundled",
                    "badge": "开源商用",
                    "license": str(m.get("license") or "SIL OFL 1.1"),
                })
                seen_ids.add(fid)

        # 2. Installed Windows System Fonts
        win_fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for fid, label, fam, fname in WINDOWS_CJK_CANDIDATES:
            cand = win_fonts_dir / fname
            if not cand.is_file():
                # Case-insensitive fallback check
                alt = next((p for p in win_fonts_dir.glob(fname)), None) if win_fonts_dir.is_dir() else None
                cand = alt if (alt and alt.is_file()) else cand
            if cand.is_file() and fid not in seen_ids:
                items.append({
                    "id": fid,
                    "label": label,
                    "family": fam,
                    "css_family": fam,
                    "path": str(cand.resolve()),
                    "file_url": cand.resolve().as_uri(),
                    "rel_asset": "",
                    "source": "system",
                    "badge": "系统内置",
                    "license": "Windows System",
                })
                seen_ids.add(fid)

        # 3. User-Imported Custom Fonts (`data/custom-fonts/index.json`)
        custom_index = self.store.read("custom-fonts", [])
        if isinstance(custom_index, list):
            for entry in custom_index:
                if not isinstance(entry, dict):
                    continue
                cp = Path(str(entry.get("path") or ""))
                if cp.is_file() and cp.suffix.lower() in FONT_EXTS:
                    fid = str(entry.get("id") or f"custom_{cp.stem}")
                    if fid in seen_ids:
                        continue
                    fam = str(entry.get("family") or _read_ttf_windows_family(cp, cp.stem))
                    items.append({
                        "id": fid,
                        "label": str(entry.get("label") or cp.stem),
                        "family": fam,
                        "css_family": fam,
                        "path": str(cp.resolve()),
                        "file_url": cp.resolve().as_uri(),
                        "rel_asset": "",
                        "source": "custom",
                        "badge": "自定义字库",
                        "license": "User Imported",
                    })
                    seen_ids.add(fid)

        return {
            "items": items,
            "bundled_count": sum(1 for x in items if x["source"] == "bundled"),
            "system_count": sum(1 for x in items if x["source"] == "system"),
            "custom_count": sum(1 for x in items if x["source"] == "custom"),
            "fonts_dir": str(self.ensure_fonts_bundle_dir()),
        }

    def import_custom_fonts(self, paths: list[str]) -> dict[str, Any]:
        custom_index = self.store.read("custom-fonts", [])
        if not isinstance(custom_index, list):
            custom_index = []
        imported = 0
        for raw_p in paths or []:
            sp = Path(str(raw_p or "").strip())
            if not sp.is_file() or sp.suffix.lower() not in FONT_EXTS:
                continue
            digest = hashlib.sha1(sp.read_bytes()[:131072]).hexdigest()[:10]
            if any(x.get("sha1") == digest for x in custom_index if isinstance(x, dict)):
                continue
            safe_stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5_\-]+", "_", sp.stem)[:28] or "custom_font"
            dst = self.custom_dir / f"{safe_stem}_{digest}{sp.suffix.lower()}"
            shutil.copy2(str(sp), str(dst))
            fam = _read_ttf_windows_family(dst, safe_stem)
            custom_index.append({
                "id": f"custom_{digest}",
                "label": sp.stem,
                "family": fam,
                "path": str(dst.resolve()),
                "sha1": digest,
                "added_at": now_iso(),
            })
            imported += 1
        self.store.write("custom-fonts", custom_index)
        self.ensure_fonts_bundle_dir(force_sync=True)
        return self.list_fonts() | {"imported_count": imported}

    def ensure_fonts_bundle_dir(self, *, force_sync: bool = False) -> Path:
        """Stage bundled & custom `.ttf/.otf` files into a flat directory for FFmpeg `ass=...:fontsdir=...`."""
        self.bundle_dir.mkdir(parents=True, exist_ok=True)
        sources: list[Path] = []
        manifest_path = ASSETS / "fonts" / "manifest.json"
        if manifest_path.is_file():
            try:
                for m in json.loads(manifest_path.read_text(encoding="utf-8")):
                    fp = ASSETS.parent / str(m.get("file") or "")
                    if fp.is_file():
                        sources.append(fp)
            except Exception:
                pass
        for cp in self.custom_dir.glob("*"):
            if cp.is_file() and cp.suffix.lower() in FONT_EXTS:
                sources.append(cp)

        for src in sources:
            dst = self.bundle_dir / src.name
            if dst.is_file() and not force_sync and dst.stat().st_size == src.stat().st_size:
                continue
            try:
                if dst.exists():
                    dst.unlink(missing_ok=True)
                os.link(str(src), str(dst))
            except OSError:
                shutil.copy2(str(src), str(dst))
        return self.bundle_dir

    def resolve_ass_font_family(self, font_name_or_id: str) -> str:
        """Resolve any font ID, label, or CSS family name into the exact TTF Windows `Fontname` expected by libass."""
        q = str(font_name_or_id or "").strip()
        if not q:
            return "Microsoft YaHei"
        info = self.list_fonts()
        q_low = q.casefold()
        for f in info["items"]:
            if q_low in {
                str(f["id"]).casefold(),
                str(f["label"]).casefold(),
                str(f["family"]).casefold(),
                str(f["css_family"]).casefold(),
            }:
                return str(f["family"])
        return q
