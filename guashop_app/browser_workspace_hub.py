"""Zero-Risk-Control Browser Plugin & Passive Network Capture Hub (`browser_workspace_hub.py`).

Implements:
1. Zero-MainWorld-Tampering Architecture:
   - NEVER monkey-patches `window.fetch` or `XMLHttpRequest.prototype` in MainWorld (avoids ByteDance `bdms.js` / `webmssdk.js` signature poisoning).
   - NEVER calls CDP `Runtime.enable` on MainWorld.
   - NEVER initiates cross-origin `fetch("http://127.0.0.1:...")` from inside HTTPS platform webpages (avoids PNA & Slardar CSP violation reports).
   - NEVER auto-harvests or runs synthetic `.click()` loops on page load/scroll.
2. Passive Protocol-Level API Capture (`PersistentCdpTabSession`):
   - Passively listens to `Network.responseReceived` + `Network.loadingFinished` -> `Network.getResponseBody` over a persistent RFC-6455 CDP WebSocket.
   - Injects UI strictly into Chromium Isolated World (`worldName="gs_iso"`) via `Page.addScriptToEvaluateOnNewDocument`.
3. Standard Manifest V3 Browser Extension Bundle (`extensions/guashop-helper`):
   - Ready to load into any daily external Edge / Chrome (`edge://extensions` / `chrome://extensions`) without `--remote-debugging-port`.
   - Content script runs in `"world": "ISOLATED"`; Service Worker runs in `chrome-extension://` origin and relays actions to local GuaShop HTTP RPC.
4. On-Demand Competitor-Grade Features:
   - 图 1 `视频复制列表`: Ranked Product -> Horizontal Associated Videos (`1..5` + `更多(N)` + publish timestamps + `[填入一刀不剪]` / `[送 1:1 复刻]` / `[复制选中]` / `[下载选中]`).
   - 图 2 `透视查看`: Inline 4-column Near-30-Day `商品决策页` data card (`销售渠道` / `受众画像` / `内容/成交` / `达人/月销` + `[算]` badge for derived `视频均`, zero fabricated numbers) + inline `[复制链接] [复制 ID] [复制标题]`.
"""
from __future__ import annotations

import base64
import copy
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import struct
import threading
import time
from typing import Any, Callable
import urllib.parse

from .config import ASSETS, ROOT, atomic_json

MV3_EXTENSION_VERSION = "1.2.1"
ISOLATED_WORLD_NAME = "gs_iso"

# Whitelist of official e-commerce ranking / selection / decision API URL patterns captured passively
PASSIVE_API_URL_RE = re.compile(
    r"(?:"
    r"compass_api|"
    r"business_api/.*(?:rank|product|video|chance|content|author)|"
    r"product_rank|video_rank|video_bring_good|bring_good_flow_hot|top_videos|after_watch|common_rank|talent_rank|merchandise|"
    r"/pc/selection/|pack_detail|merch_picking|material_list|inspiration|hot[-_]?video|daren[-_]?square|promotion_list|search_merch|"
    r"ffa/content[-_]?tool|short[-_]?video|follow[-_]?shoot|"
    r"/api/creation/|get-aweme-list|list-products|unicreate|material/list|creative|"
    r"chanmama\.com/v\d+|"
    r"kwaixiaodian\.com.*(?:rank|video|item)|niu\.e\.kuaishou\.com.*(?:creative|photo|unit)|"
    r"ad\.qq\.com.*(?:creative|asset|insight|recommend)"
    r")",
    re.I,
)

NOISE_API_URL_RE = re.compile(
    r"(?:slardar|mon\.zijieapi|mcs\.snssdk|verify\.snssdk|verifycenter|secsdk|captcha|frontier|log_settings|collect/batch|abtest|heartbeat|config_center/.*metric|zijieapi\.com.*metric|/metrics/emit|beacon|\.js(?:\?|$)|\.css(?:\?|$)|\.png(?:\?|$)|\.jpg(?:\?|$)|\.webp(?:\?|$)|\.woff)",
    re.I,
)


def _ws_recv_exact(sock: socket.socket, buf: bytearray, n: int) -> bytes:
    while len(buf) < n:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("CDP WebSocket closed")
        buf.extend(chunk)
    out = bytes(buf[:n])
    del buf[:n]
    return out


def _ws_send_masked_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    first_byte = 0x80 | (opcode & 0x0F)
    length = len(payload)
    if length < 126:
        header = struct.pack("!BB", first_byte, 0x80 | length)
    elif length < 65536:
        header = struct.pack("!BBH", first_byte, 0x80 | 126, length)
    else:
        header = struct.pack("!BBQ", first_byte, 0x80 | 127, length)
    mask_key = os.urandom(4)
    masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    sock.sendall(header + mask_key + masked)


def _ws_read_message(sock: socket.socket, buf: bytearray) -> str:
    fragments: list[bytes] = []
    while True:
        b0, b1 = _ws_recv_exact(sock, buf, 2)
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        if length == 126:
            (length,) = struct.unpack("!H", _ws_recv_exact(sock, buf, 2))
        elif length == 127:
            (length,) = struct.unpack("!Q", _ws_recv_exact(sock, buf, 8))
        mask_key = _ws_recv_exact(sock, buf, 4) if masked else b""
        data = _ws_recv_exact(sock, buf, length) if length > 0 else b""
        if masked and mask_key:
            data = bytes(b ^ mask_key[i & 3] for i, b in enumerate(data))
        if opcode == 0x8:
            raise ConnectionError("CDP WebSocket closed by browser")
        if opcode == 0x9:
            _ws_send_masked_frame(sock, 0xA, data)
            continue
        if opcode == 0xA:
            continue
        if opcode in (0x0, 0x1, 0x2):
            fragments.append(data)
            if fin:
                return b"".join(fragments).decode("utf-8", errors="replace")


def _fmt_ts(val: Any) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, str):
        s = val.strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}", s):
            return s[:19]
        if s.isdigit():
            val = int(s)
        else:
            return s[:19]
    if isinstance(val, (int, float)):
        ts = float(val)
        if ts > 1e12:
            ts = ts / 1000.0
        if 1.4e9 <= ts <= 2.5e9:
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    return ""


def _fmt_range_endpoint(unit: str, val: float) -> str:
    u = str(unit or "number").lower()
    if u in ("price", "money", "amount", "cent"):
        yuan = float(val) / 100.0
        if yuan >= 1e8:
            return f"¥{yuan / 1e8:.2f}亿".replace(".00亿", "亿").rstrip("0").rstrip(".") + ("" if "亿" in f"¥{yuan / 1e8:.2f}亿".replace(".00亿", "亿") else "")
        if yuan >= 10000:
            s_w = f"{yuan / 10000:.2f}".rstrip("0").rstrip(".")
            return f"¥{s_w}万"
        if abs(yuan - round(yuan)) < 1e-6:
            iv = int(round(yuan))
            return f"¥{iv:,}" if iv >= 1000 else f"¥{iv}"
        return f"¥{yuan:.2f}".rstrip("0").rstrip(".")
    if u in ("ratio", "rate", "percent", "pct"):
        pct = float(val) * 100.0 if abs(float(val)) <= 1.5 else float(val)
        s_p = f"{pct:.2f}".rstrip("0").rstrip(".")
        return f"{s_p}%"
    num = float(val)
    if num >= 1e8:
        s_y = f"{num / 1e8:.2f}".rstrip("0").rstrip(".")
        return f"{s_y}亿"
    if num >= 10000:
        s_w = f"{num / 10000:.2f}".rstrip("0").rstrip(".")
        return f"{s_w}万"
    if abs(num - round(num)) < 1e-6:
        iv = int(round(num))
        return f"{iv:,}" if iv >= 1000 else str(iv)
    return f"{num:.2f}".rstrip("0").rstrip(".")


def _fmt_metric_val(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):
        # Support Douyin Compass 2026 `{"value_range": [{"unit": "price"|"number"|"ratio", "value": ...}, ...]}`
        vr = v.get("value_range")
        if isinstance(vr, list) and len(vr) >= 1 and isinstance(vr[0], dict):
            u0 = str(vr[0].get("unit") or "number")
            n0 = vr[0].get("value")
            n1 = vr[1].get("value") if len(vr) >= 2 and isinstance(vr[1], dict) else None
            if isinstance(n0, (int, float)):
                s0 = _fmt_range_endpoint(u0, float(n0))
                if isinstance(n1, (int, float)):
                    if n1 < 0:
                        return f"{s0}+"
                    if abs(float(n1) - float(n0)) < 1e-9:
                        return s0
                    u1 = str(vr[1].get("unit") or u0)
                    return f"{s0}-{_fmt_range_endpoint(u1, float(n1))}"
                return s0
        for k in ("format_value", "value_str", "display_value", "text", "label", "format", "val_str"):
            sv = v.get(k)
            if sv is not None and str(sv).strip() and str(sv).strip() not in ("None", "null"):
                return str(sv).strip()
        for k in ("value", "num", "count", "amount"):
            if v.get(k) is not None:
                return _fmt_metric_val(v.get(k))
        return ""
    if isinstance(v, bool):
        return ""
    if isinstance(v, int):
        if v >= 100000:
            s_w = f"{v / 10000:.2f}".rstrip("0").rstrip(".")
            return f"{s_w}万"
        return f"{v:,}"
    if isinstance(v, float):
        if v >= 100000:
            s_w = f"{v / 10000:.2f}".rstrip("0").rstrip(".")
            return f"{s_w}万"
        if abs(v - round(v)) < 1e-6:
            return f"{int(round(v)):,}"
        return f"{v:.2f}"
    s = str(v).strip()
    return "" if s in ("None", "null", "undefined") else s


def _parse_single_num_token(tok: str) -> float | None:
    s = str(tok or "").strip().replace(",", "").replace("¥", "").replace("￥", "").replace("+", "").replace("%", "")
    if not s:
        return None
    mult = 1.0
    if "亿" in s:
        mult = 1e8
        s = s.replace("亿", "")
    elif "万" in s or "w" in s.lower():
        mult = 1e4
        s = re.sub(r"[万wW]", "", s)
    try:
        v = float(s) * mult
        return v if v >= 0 else None
    except ValueError:
        return None


def _parse_approx_number(val: Any) -> float | None:
    """Parse exact or `8.77万` / `1,017` style numbers for `[算]` derived `视频均`. Returns None for ranges like `1万~2.5万`."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if val >= 0 else None
    if isinstance(val, dict):
        for k in ("value", "num", "count"):
            raw_n = val.get(k)
            if isinstance(raw_n, (int, float)) and raw_n >= 0:
                return float(raw_n)
        val = _fmt_metric_val(val)
    s = str(val or "").strip()
    if not s or "~" in s or "-" in s[1:]:
        return None
    return _parse_single_num_token(s)


def _parse_numeric_bounds(val: Any) -> tuple[float, float] | None:
    """Parse either an exact number `(x, x)` or a desensitized range `25万-50万` -> `(250000, 500000)` for rigorous interval `[算]` math."""
    exact = _parse_approx_number(val)
    if exact is not None:
        return (exact, exact)
    s = str(_fmt_metric_val(val) if isinstance(val, dict) else (val or "")).strip()
    if not s or s in ("-", "--"):
        return None
    parts = re.split(r"\s*[~～\-—]\s*", s)
    if len(parts) == 2:
        lo = _parse_single_num_token(parts[0])
        hi = _parse_single_num_token(parts[1])
        if lo is not None and hi is not None and hi >= lo:
            return (lo, hi)
    return None


def _extract_cover_url(obj: Any) -> str:
    if not obj:
        return ""
    if isinstance(obj, str):
        u = obj.strip()
        if u.startswith("//"):
            u = "https:" + u
        return u if u.startswith(("http://", "https://")) and "/play.png" not in u.lower() else ""
    if isinstance(obj, list):
        for x in obj:
            u = _extract_cover_url(x)
            if u:
                return u
        return ""
    if isinstance(obj, dict):
        for k in ("url_list", "urls", "cover_url", "cover", "video_cover", "pic", "img", "image", "thumb", "uri_url", "url"):
            if k in obj:
                u = _extract_cover_url(obj.get(k))
                if u:
                    return u
    return ""


def _extract_video_play_url(obj: Any) -> str:
    if not obj:
        return ""
    if isinstance(obj, str):
        u = obj.strip()
        if u.startswith("//"):
            u = "https:" + u
        low = u.lower()
        if not u.startswith(("http://", "https://")):
            return ""
        if any(bad in low for bad in ("~tplv-image", "/play.png", ".jpg", ".jpeg", ".png", ".webp", ".gif")):
            return ""
        if any(ok in low for ok in (".mp4", "aweme/v1/play", "video_id=", "douyinvod", "zjcdn", "v26-", "v3-", "v9-", "v6-", "upos-", "finder.video", "alimov2")):
            return u
        return ""
    if isinstance(obj, list):
        for x in obj:
            u = _extract_video_play_url(x)
            if u:
                return u
        return ""
    if isinstance(obj, dict):
        for k in ("play_addr", "download_addr", "play_url", "video_url", "main_url", "backup_url", "url_list", "urls", "url", "src"):
            if k in obj:
                u = _extract_video_play_url(obj.get(k))
                if u:
                    return u
    return ""


def _extract_video_entry(v_raw: dict[str, Any], *, default_product_id: str = "", default_product_title: str = "", platform: str = "compass") -> dict[str, Any] | None:
    if not isinstance(v_raw, dict):
        return None
    vi = v_raw.get("video_info") if isinstance(v_raw.get("video_info"), dict) else {}
    v_sub = v_raw.get("video") if isinstance(v_raw.get("video"), dict) else {}
    aweme_info = v_raw.get("aweme_info") if isinstance(v_raw.get("aweme_info"), dict) else {}
    src = {**v_raw, **v_sub, **aweme_info, **vi} if (vi or v_sub or aweme_info) else v_raw

    vid = ""
    for k in ("aweme_id", "video_id", "item_id", "group_id", "material_id", "creative_id", "photo_id"):
        cand = str(src.get(k) or v_raw.get(k) or "").strip()
        if re.fullmatch(r"\d{12,24}", cand):
            vid = cand
            break

    video_ref = str(src.get("video_ref") or v_raw.get("video_ref") or "").strip()
    play_u = (
        _extract_video_play_url(src)
        or _extract_video_play_url(v_raw.get("video"))
        or _extract_video_play_url(src.get("video_play_url"))
    )
    share_u = ""
    for k in ("share_url", "video_link", "video_jump_url", "aweme_url", "detail_url", "url"):
        cu = str(src.get(k) or v_raw.get(k) or "").strip()
        if cu.startswith(("http://", "https://")) and any(w in cu.lower() for w in ("douyin.com/video/", "v.douyin.com", "kuaishou.com/short-video")):
            share_u = cu
            if not vid:
                m_aid = re.search(r"/video/(\d{15,23})", cu)
                if m_aid:
                    vid = m_aid.group(1)
            break

    if not vid and not play_u and not share_u and not video_ref:
        return None

    if vid and not share_u and platform in ("compass", "buyin", "qianchuan", "chanmama", "douyin"):
        share_u = f"https://www.douyin.com/video/{vid}"

    cover_u = (
        _extract_cover_url(src.get("cover_url"))
        or _extract_cover_url(src.get("video_img"))
        or _extract_cover_url(src.get("video_cover"))
        or _extract_cover_url(src.get("cover"))
        or _extract_cover_url((src.get("video") or {}).get("cover") if isinstance(src.get("video"), dict) else None)
    )
    title = ""
    for k in ("video_title", "video_name", "title", "desc", "description", "material_title", "caption"):
        tv = str(src.get(k) or v_raw.get(k) or "").strip()
        if tv and tv not in ("--", "None", "null"):
            title = tv
            break
    if not title:
        title = default_product_title or (f"带货视频 #{vid[-6:]}" if vid else "带货短视频")

    pub_ts = ""
    for k in ("publish_time", "publish_ts", "create_time", "release_time", "pub_time", "video_create_time", "start_time", "upload_time"):
        ts_cand = _fmt_ts(src.get(k) if src.get(k) is not None else v_raw.get(k))
        if ts_cand:
            pub_ts = ts_cand
            break

    author = ""
    auth_obj = v_raw.get("author_info") or src.get("author_info") or src.get("author") or {}
    if isinstance(auth_obj, dict):
        author = str(auth_obj.get("nickname") or auth_obj.get("author_nick_name") or auth_obj.get("name") or auth_obj.get("author_name") or "").strip()
    if not author:
        author = str(src.get("author_name") or src.get("nickname") or src.get("account_name") or "").strip()

    sales_txt = _fmt_metric_val(
        v_raw.get("pay_amt") or src.get("pay_amt") or src.get("sales_amount") or src.get("gmv") or src.get("stat_cost")
    )
    play_txt = _fmt_metric_val(
        v_raw.get("watch_cnt") or src.get("watch_cnt") or src.get("play_cnt") or src.get("vv") or src.get("views")
    )
    dur_raw = src.get("duration") or (src.get("video") or {}).get("duration") if isinstance(src.get("video"), dict) else src.get("duration")
    dur_sec = 0.0
    if isinstance(dur_raw, (int, float)) and dur_raw > 0:
        dur_sec = float(dur_raw) / 1000.0 if dur_raw > 900 else float(dur_raw)

    key = vid or hashlib.sha1((video_ref or play_u or share_u).encode("utf-8", errors="ignore")).hexdigest()[:16]
    return {
        "key": key,
        "aweme_id": vid,
        "video_ref": video_ref,
        "video_url": play_u,
        "share_url": share_u or play_u,
        "cover_url": cover_u,
        "title": title[:160],
        "publish_time": pub_ts,
        "author": author,
        "sales_text": sales_txt,
        "play_text": play_txt,
        "duration": round(dur_sec, 1),
        "product_id": default_product_id,
        "product_title": default_product_title,
        "platform": platform,
    }


def extract_products_and_video_groups_from_api(api_url: str, payload: Any, *, page_url: str = "") -> dict[str, Any]:
    """Parse official Compass / Buyin / Qianchuan / Chanmama JSON responses into:
    - `groups`: Ranked product -> associated videos (`图1 视频复制列表`)
    - `products`: Product ID -> metadata for row copy & `图2 透视查看`
    - `decision_insights`: Product ID -> 30-day decision card if `pack_detail` response
    """
    out: dict[str, Any] = {"groups": [], "products": {}, "decision_insights": {}, "board_label": ""}
    if not isinstance(payload, dict):
        return out

    low_api = str(api_url or "").lower()
    low_page = str(page_url or "").lower()
    platform = "compass"
    if "buyin.jinritemai.com" in low_api or "buyin.jinritemai.com" in low_page:
        platform = "buyin"
    elif "qianchuan.jinritemai.com" in low_api or "oceanengine.com" in low_api or "qianchuan" in low_page:
        platform = "qianchuan"
    elif "chanmama.com" in low_api or "chanmama.com" in low_page:
        platform = "chanmama"
    elif "kuaishou" in low_api or "kwaixiaodian" in low_api:
        platform = "kuaishou_jinniu"
    elif "qq.com" in low_api:
        platform = "wechat_channels"

    data = payload.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            data = None

    # 1. Check if this is a Buyin `pack_detail` response (`商品决策页`)
    if "pack_detail" in low_api and isinstance(data, dict):
        biz_id = str(payload.get("biz_id") or data.get("product_id") or data.get("promotion_id") or "").strip()
        parsed_dec = parse_buyin_pack_detail_fragment(data)
        if biz_id and parsed_dec:
            out["decision_insights"][biz_id] = parsed_dec
        # Also extract any dynamic video list inside `pack_detail`
        v_list = (
            data.get("video_list")
            or (data.get("sale_content_data") or {}).get("list")
            if isinstance(data.get("sale_content_data"), dict)
            else data.get("list")
        )
        if isinstance(v_list, list) and v_list:
            vids = []
            for vr in v_list:
                ve = _extract_video_entry(vr, default_product_id=biz_id, platform="buyin")
                if ve:
                    vids.append(ve)
            if vids:
                out["groups"].append(
                    {
                        "group_id": biz_id or "buyin_pack_videos",
                        "rank": 1,
                        "product_id": biz_id,
                        "product_title": parsed_dec.get("title") or (f"商品 {biz_id}" if biz_id else "关联带货短视频"),
                        "product_cover": parsed_dec.get("cover") or vids[0].get("cover_url") or "",
                        "product_url": f"https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id={biz_id}" if biz_id else "",
                        "price_text": parsed_dec.get("price_text") or "",
                        "sales_text": parsed_dec.get("month_sales") or "",
                        "videos": vids,
                    }
                )
        return out

    # 2. Locate candidate list arrays inside `data` (including Compass 2026 `module_data.*.compass_general_table_value.data`)
    general_table_lists: list[list[Any]] = []
    candidate_lists: list[list[Any]] = []
    root_scan = data if data is not None else payload

    def _collect_table_lists(node: Any, depth: int = 0) -> None:
        if depth > 5 or node is None:
            return
        if isinstance(node, list):
            if node and isinstance(node[0], dict):
                candidate_lists.append(node)
            return
        if isinstance(node, dict):
            cgt = node.get("compass_general_table_value")
            if isinstance(cgt, dict) and isinstance(cgt.get("data"), list) and cgt["data"]:
                general_table_lists.append(cgt["data"])
                return
            mod_d = node.get("module_data")
            if isinstance(mod_d, dict):
                for mv in mod_d.values():
                    _collect_table_lists(mv, depth + 1)
            for k in (
                "data_result",
                "list",
                "items",
                "product_list",
                "video_list",
                "rank_list",
                "aweme_list",
                "materials",
                "promotions",
                "merch_list",
                "records",
                "rows",
                "data",
            ):
                v = node.get(k)
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    candidate_lists.append(v)
                elif isinstance(v, dict) and depth < 3:
                    _collect_table_lists(v, depth + 1)

    _collect_table_lists(root_scan, 0)

    if not general_table_lists and not candidate_lists:
        return out

    primary_list = max(general_table_lists, key=len) if general_table_lists else max(candidate_lists, key=len)
    groups: list[dict[str, Any]] = []
    flat_videos: list[dict[str, Any]] = []

    def _unwrap_compass_cell_val(cobj: Any) -> Any:
        """Unwrap Compass `cell_info.<col>.<col>_value.value` or inner dict."""
        if not isinstance(cobj, dict):
            return cobj
        for k, v in cobj.items():
            if k.endswith("_value") and isinstance(v, dict):
                if "value" in v:
                    return v["value"]
                return v
        return cobj

    for idx, raw_row in enumerate(primary_list, 1):
        if not isinstance(raw_row, dict):
            continue
        row = dict(raw_row)
        # Unwrap Compass 2026 `cell_info` unified table row schema (`cell_info.product_info`, `cell_info.video`, `cell_info.id`, etc.)
        cell_info = row.get("cell_info")
        if isinstance(cell_info, dict):
            for ck, cv in cell_info.items():
                unwrapped = _unwrap_compass_cell_val(cv)
                if ck in ("id", "product_id") and unwrapped is not None:
                    id_s = _fmt_metric_val(unwrapped).replace(",", "")
                    if re.fullmatch(r"\d{10,24}", id_s):
                        row.setdefault("product_id", id_s)
                elif ck in ("product", "product_info", "goods", "merch") and isinstance(cv, dict):
                    inner_p = cv.get("product") or cv.get("product_info") or unwrapped
                    if isinstance(inner_p, dict):
                        row.setdefault("product_info", inner_p)
                elif ck in ("shop", "shop_info") and isinstance(cv, dict):
                    inner_s = cv.get("shop") or cv.get("shop_info") or unwrapped
                    if isinstance(inner_s, dict):
                        row.setdefault("shop_info", inner_s)
                    elif isinstance(inner_s, str):
                        row.setdefault("shop_name", inner_s)
                elif ck in ("video", "short_video", "bring_good_video", "video_list", "videos"):
                    if isinstance(cv, list):
                        row.setdefault("video_list", cv)
                    elif isinstance(cv, dict):
                        for vlk in ("video_list", "videos", "list", "items"):
                            if isinstance(cv.get(vlk), list):
                                row.setdefault("video_list", cv[vlk])
                                break
                        else:
                            if isinstance(cv.get("video"), dict):
                                row.setdefault("video_info", cv["video"])
                            elif isinstance(cv.get("video"), list):
                                row.setdefault("video_list", cv["video"])
                elif ck in ("pay_amt", "video_pay_amt", "gmv") and not row.get("pay_amt"):
                    row["pay_amt"] = _fmt_metric_val(unwrapped)
                elif ck in ("video_click_cnt", "click_cnt", "watch_cnt") and not row.get("view_num"):
                    row["view_num"] = _fmt_metric_val(unwrapped)
                elif ck in ("pay_cnt", "pay_combo_cnt", "sales") and not row.get("sales"):
                    row["sales"] = _fmt_metric_val(unwrapped)
                elif ck in ("video_cnt", "bring_good_video_cnt") and not row.get("video_count"):
                    row["video_count"] = _fmt_metric_val(unwrapped)

        # Merge nested Buyin/Compass sub-objects (`base_info`, `product_info`, `data_info`, `sale_info`, `commission_info`, `shop_info`, `statistics`)
        merged_p: dict[str, Any] = dict(row)
        for sub_k in ("statistics", "shop_info", "commission_info", "sale_info", "data_info", "base_info", "product_info"):
            sub_d = row.get(sub_k)
            if isinstance(sub_d, dict):
                merged_p.update({k: v for k, v in sub_d.items() if v is not None and v != ""})
        p_info = merged_p
        pid = ""
        for pk in ("product_id", "promotion_id", "commodity_id", "goods_id", "merch_id", "spu_id", "id"):
            cand_p = str(p_info.get(pk) or row.get(pk) or "").strip()
            if re.fullmatch(r"\d{10,24}", cand_p):
                if pk == "id" and ("video_title" in row or "aweme_id" in row) and "product_name" not in p_info and "product_title" not in p_info:
                    continue
                pid = cand_p
                break

        ptitle = ""
        for tk in ("product_name", "product_title", "title", "name", "goods_name"):
            if tk == "title" and ("video_info" in row or "aweme_id" in row) and p_info is row and not pid:
                continue
            tv = str(p_info.get(tk) or row.get(tk) or "").strip()
            if tv and tv not in ("--", "None", "null"):
                ptitle = tv
                break

        pcover = (
            _extract_cover_url(p_info.get("product_img"))
            or _extract_cover_url(p_info.get("image_url"))
            or _extract_cover_url(p_info.get("cover"))
            or _extract_cover_url(p_info.get("cover_url"))
            or _extract_cover_url(p_info.get("pic"))
            or _extract_cover_url(p_info.get("imgs"))
            or _extract_cover_url(row.get("cover_url"))
        )
        purl = str(
            p_info.get("detail_url")
            or p_info.get("product_detail_h5_url")
            or p_info.get("product_url")
            or row.get("detail_url")
            or ""
        ).strip()
        if not purl and pid:
            purl = f"https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id={pid}"

        price_val = _fmt_metric_val(
            p_info.get("price_str")
            or p_info.get("price_bin")
            or p_info.get("price_band")
            or row.get("price_bin")
            or row.get("price_band")
        )
        if not price_val:
            raw_pr = p_info.get("price") if p_info.get("price") is not None else row.get("price")
            if isinstance(raw_pr, (int, float)) and raw_pr > 0:
                # Buyin/Compass often stores price in cents (`1680` -> `¥16.8`)
                price_val = f"¥{raw_pr / 100:.2f}".rstrip("0").rstrip(".") if raw_pr >= 100 else f"¥{raw_pr}"
            elif isinstance(raw_pr, dict):
                price_val = _fmt_metric_val(raw_pr)

        sales_val = _fmt_metric_val(
            row.get("pay_combo_cnt")
            or row.get("pay_amt")
            or row.get("new_pay_amt")
            or row.get("sales")
            or row.get("sell_num")
            or row.get("volume_str")
            or p_info.get("sales")
            or p_info.get("sell_num")
        )
        kol_val = _fmt_metric_val(row.get("kol_num") or row.get("author_cnt") or p_info.get("kol_num") or row.get("author_count"))
        cos_val = _fmt_metric_val(p_info.get("cos_ratio") or row.get("cos_ratio") or p_info.get("commission_rate"))
        if cos_val and re.fullmatch(r"\d+(?:\.\d+)?", cos_val):
            fv = float(cos_val)
            cos_val = f"{fv / 100:.1f}%".replace(".0%", "%") if fv > 100 else f"{fv:g}%"
        good_val = _fmt_metric_val(p_info.get("good_ratio") or row.get("good_ratio") or p_info.get("praise_rate"))
        shop_name = str(p_info.get("shop_name") or row.get("shop_name") or "").strip()
        if not shop_name and isinstance(p_info.get("shop_list"), list) and p_info["shop_list"]:
            s0 = p_info["shop_list"][0]
            if isinstance(s0, dict):
                shop_name = str(s0.get("shop_name") or ((s0.get("author_info") or {}).get("author_nick_name") if isinstance(s0.get("author_info"), dict) else "") or "").strip()
        rank_no = p_info.get("rank") or row.get("rank") or row.get("rank_no") or row.get("rank_num") or idx
        try:
            rank_int = int(rank_no)
        except Exception:
            rank_int = idx

        if pid:
            m_uri = re.search(r"(tos-[a-z0-9-]+/[A-Za-z0-9_-]{10,}|ecom-shop-material/[A-Za-z0-9_-]{10,})", pcover or "")
            snap_view = p_info.get("view_num") if p_info.get("view_num") is not None else row.get("product_click_cnt")
            snap_vcnt = p_info.get("video_count") if p_info.get("video_count") is not None else row.get("video_cnt")
            prod_rec = {
                "product_id": pid,
                "promotion_id": str(p_info.get("promotion_id") or row.get("promotion_id") or pid),
                "title": ptitle or f"商品 {pid}",
                "cover": pcover,
                "cover_uri": m_uri.group(1) if m_uri else "",
                "product_url": purl,
                "price_text": price_val,
                "sales_text": sales_val,
                "gmv_text": _fmt_metric_val(row.get("pay_amt") or row.get("new_pay_amt")),
                "kol_text": kol_val,
                "commission_text": cos_val,
                "good_ratio_text": good_val,
                "shop_name": shop_name,
                "leaf_category_id": p_info.get("leaf_category_id") or "",
                "rank": rank_int,
                "platform": platform,
                "raw_snapshot": {
                    **(
                        {"view_num": _fmt_metric_val(snap_view)}
                        if snap_view is not None
                        else {}
                    ),
                    **(
                        {"video_count": _fmt_metric_val(snap_vcnt)}
                        if snap_vcnt is not None
                        else {}
                    ),
                    **{
                        k: p_info.get(k)
                        for k in (
                            "kol_num",
                            "sales",
                            "sell_num",
                            "live_sale_rate",
                            "video_sale_rate",
                            "channel_data",
                            "crowd_data",
                        )
                        if k in p_info
                    },
                },
            }
            out["products"][pid] = prod_rec
            p_promo = prod_rec["promotion_id"]
            if p_promo and p_promo != pid:
                out["products"][p_promo] = prod_rec

        # Check nested associated video arrays inside this product row (`图1`的商品关联 10 条短视频!)
        nested_v_lists: list[Any] = []
        for vk in (
            "video_list",
            "videos",
            "bring_good_video_list",
            "relate_videos",
            "related_videos",
            "top_videos",
            "aweme_list",
            "hot_videos",
            "content_list",
        ):
            cand_vl = row.get(vk)
            if not isinstance(cand_vl, list) and isinstance(p_info, dict):
                cand_vl = p_info.get(vk)
            if isinstance(cand_vl, list) and cand_vl:
                nested_v_lists = cand_vl
                break
            if isinstance(cand_vl, dict) and isinstance(cand_vl.get("list"), list):
                nested_v_lists = cand_vl["list"]
                break

        row_videos: list[dict[str, Any]] = []
        seen_vkeys: set[str] = set()
        for nv in nested_v_lists:
            ve = _extract_video_entry(nv, default_product_id=pid, default_product_title=ptitle, platform=platform)
            if ve and ve["key"] not in seen_vkeys:
                seen_vkeys.add(ve["key"])
                row_videos.append(ve)

        if row_videos:
            groups.append(
                {
                    "group_id": pid or f"grp_{idx}",
                    "rank": rank_int,
                    "product_id": pid,
                    "product_title": ptitle or row_videos[0]["title"],
                    "product_cover": pcover or row_videos[0].get("cover_url") or "",
                    "product_url": purl,
                    "price_text": price_val,
                    "sales_text": sales_val,
                    "shop_name": shop_name,
                    "videos": row_videos,
                }
            )
            continue

        # Otherwise check if this row itself IS a single video entry (e.g. 视频销量榜 / 短视频运营 /video_bring_good)
        single_ve = _extract_video_entry(row, default_product_id=pid, default_product_title=ptitle, platform=platform)
        if single_ve:
            flat_videos.append((rank_int, pid, ptitle, pcover, purl, price_val, sales_val, shop_name, single_ve))
        elif pid and ptitle and ("merchandise-product-rank" in low_api or "product-rank" in low_api or "product_rank" in low_api or "merch-picking" in low_api):
            # Ranked product row whose associated videos are loaded on click (`[更多]` / `video_bring_good`)
            groups.append(
                {
                    "group_id": pid,
                    "rank": rank_int,
                    "product_id": pid,
                    "product_title": ptitle,
                    "product_cover": pcover,
                    "product_url": purl,
                    "price_text": price_val,
                    "sales_text": sales_val,
                    "shop_name": shop_name,
                    "videos": [],
                    "lazy_load_videos": True,
                }
            )

    # Group flat videos by product_id (if multiple videos share a product) or 1 group per ranked video/product
    if flat_videos and not groups:
        by_prod: dict[str, dict[str, Any]] = {}
        for rank_int, pid, ptitle, pcover, purl, price_val, sales_val, shop_name, ve in flat_videos:
            gkey = pid or f"vid_{ve['key']}"
            if gkey not in by_prod:
                by_prod[gkey] = {
                    "group_id": gkey,
                    "rank": len(by_prod) + 1,
                    "product_id": pid,
                    "product_title": ptitle or ve["title"],
                    "product_cover": pcover or ve.get("cover_url") or "",
                    "product_url": purl or ve.get("share_url") or "",
                    "price_text": price_val,
                    "sales_text": sales_val or ve.get("sales_text") or "",
                    "shop_name": shop_name or ve.get("author") or "",
                    "videos": [],
                }
            existing_keys = {x["key"] for x in by_prod[gkey]["videos"]}
            if ve["key"] not in existing_keys:
                by_prod[gkey]["videos"].append(ve)
        groups = list(by_prod.values())

    out["groups"] = groups
    return out


def parse_buyin_pack_detail_fragment(data: dict[str, Any]) -> dict[str, Any]:
    """Extract genuine official 30-day fields from Buyin `/pc/selection/decision/pack_detail` response fragment.
    Strictly preserves official strings/ranges (`已按原文搬，没算的不编`)."""
    if not isinstance(data, dict):
        return {}
    frag: dict[str, Any] = {}

    # Base / overview fields
    base = data.get("base_info") if isinstance(data.get("base_info"), dict) else data
    if base.get("title") or base.get("product_name"):
        frag["title"] = str(base.get("title") or base.get("product_name")).strip()
    cov = _extract_cover_url(base.get("cover") or base.get("imgs") or base.get("product_img"))
    if cov:
        frag["cover"] = cov

    # Recursive key harvester across `pack_detail` modules (`sale_data`, `channel_data`, `crowd_data`, `overview_data`, etc.)
    def _dig(d: Any, *keys: str) -> Any:
        if not isinstance(d, dict):
            return None
        for k in keys:
            if k in d and d[k] is not None and d[k] != "":
                return d[k]
        for v in d.values():
            if isinstance(v, dict):
                hit = _dig(v, *keys)
                if hit is not None:
                    return hit
        return None

    # Channel distribution (`销售渠道`: 流量 / 视频 / 直播 / 图文 / 橱窗)
    total_flow = _fmt_metric_val(_dig(data, "total_flow", "flow_num", "view_num", "pv", "product_view_cnt", "browse_cnt", "total_view_cnt"))
    if total_flow:
        frag["flow_total"] = total_flow

    def _fmt_channel_pair(v_raw_x: Any, r_raw_x: Any) -> str:
        v_str = _fmt_metric_val(v_raw_x)
        r_str = _fmt_metric_val(r_raw_x)
        r_clean = r_str.replace(",", "")
        if r_clean and not r_clean.endswith("%") and re.fullmatch(r"\d+(?:\.\d+)?", r_clean):
            rf = float(r_clean)
            if rf <= 1.0:
                r_str = f"{rf * 100:.0f}%"
            elif rf > 100.0 and rf <= 10000.0:
                r_str = f"{rf / 100:.0f}%"
            else:
                r_str = f"{rf:.0f}%"
        return f"{v_str} ({r_str})" if (v_str and r_str) else v_str

    for ch_key, names in (
        ("ch_video", ("video_flow", "video_view", "short_video_flow", "video_channel", "video")),
        ("ch_live", ("live_flow", "live_view", "live_channel", "live")),
        ("ch_image", ("image_flow", "tuwen_flow", "article_flow", "image_text", "graphic")),
        ("ch_showcase", ("window_flow", "showcase_flow", "shop_window", "mall_flow", "product_card_flow", "window")),
    ):
        raw_ch = _dig(data, *names)
        if isinstance(raw_ch, dict):
            comb = _fmt_channel_pair(
                raw_ch.get("value") if raw_ch.get("value") is not None else (raw_ch.get("flow") or raw_ch.get("num") or raw_ch.get("sales") or raw_ch),
                raw_ch.get("ratio") if raw_ch.get("ratio") is not None else (raw_ch.get("rate") or raw_ch.get("percent") or raw_ch.get("pct")),
            )
            if comb:
                frag[ch_key] = comb
        elif raw_ch is not None and not isinstance(raw_ch, list):
            v_str = _fmt_metric_val(raw_ch)
            if v_str:
                frag[ch_key] = v_str

    # Also support list-style channel distribution arrays in Buyin `pack_detail` (`channel_list` / `flow_distribution` / `sale_channel`)
    ch_arr = _dig(data, "channel_list", "flow_channel_list", "flow_distribution", "channel_distribution", "sale_channel_list", "channel_flow_list")
    if isinstance(ch_arr, list):
        for cit in ch_arr:
            if not isinstance(cit, dict):
                continue
            cname = str(cit.get("name") or cit.get("label") or cit.get("channel_name") or cit.get("key") or "").strip().lower()
            cval = cit.get("value") if cit.get("value") is not None else (cit.get("flow") or cit.get("view_num") or cit.get("num") or cit.get("cnt"))
            crat = cit.get("ratio") if cit.get("ratio") is not None else (cit.get("rate") or cit.get("percent") or cit.get("pct"))
            comb = _fmt_channel_pair(cval, crat)
            if not comb:
                continue
            if any(w in cname for w in ("视频", "video")):
                frag.setdefault("ch_video", comb)
            elif any(w in cname for w in ("直播", "live")):
                frag.setdefault("ch_live", comb)
            elif any(w in cname for w in ("图文", "image", "tuwen", "graphic")):
                frag.setdefault("ch_image", comb)
            elif any(w in cname for w in ("橱窗", "商品卡", "商城", "window", "showcase", "card", "mall")):
                frag.setdefault("ch_showcase", comb)

    # Audience portrait (`受众画像`: 性别 / 年龄 / 地区 / 人群)
    def _top_portrait_item(items_raw: Any) -> str:
        if isinstance(items_raw, dict):
            for lk in ("list", "items", "distribution", "data"):
                if isinstance(items_raw.get(lk), list):
                    items_raw = items_raw[lk]
                    break
            else:
                # Key-value dict like `{"male": 0.5151, "female": 0.4849}` or `{"1": 5151, "2": 4849}`
                kv_list = [
                    {"name": str(k), "rate": v}
                    for k, v in items_raw.items()
                    if isinstance(v, (int, float, str)) and str(k) not in ("total", "type", "title")
                ]
                if kv_list:
                    items_raw = kv_list
        if not isinstance(items_raw, list) or not items_raw:
            return ""
        # Detect scale (`~1.0` fraction vs `~100` percent vs `~10000` ByteDance basis points)
        raw_nums: list[float] = []
        for it in items_raw:
            if not isinstance(it, dict):
                continue
            rp = it.get("rate") if it.get("rate") is not None else (it.get("ratio") if it.get("ratio") is not None else (it.get("percent") if it.get("percent") is not None else it.get("value")))
            if rp is not None and "%" not in str(rp):
                pn = _parse_approx_number(str(rp))
                if pn is not None:
                    raw_nums.append(pn)
        total_sum = sum(raw_nums)
        is_bps = 8500.0 <= total_sum <= 11500.0 and any(x > 100.0 for x in raw_nums)

        best_lbl = ""
        best_pct = -1.0
        best_pct_str = ""
        for it in items_raw:
            if not isinstance(it, dict):
                continue
            lbl = str(it.get("name") or it.get("label") or it.get("key") or it.get("tag") or it.get("desc") or "").strip()
            raw_p = it.get("rate") if it.get("rate") is not None else (it.get("ratio") if it.get("ratio") is not None else (it.get("percent") if it.get("percent") is not None else it.get("value")))
            if not lbl or raw_p is None:
                continue
            p_num = _parse_approx_number(str(raw_p).replace("%", ""))
            if p_num is None:
                continue
            if is_bps and "%" not in str(raw_p):
                score = p_num / 100.0
                p_disp = f"{score:.2f}%"
            elif 0 < p_num <= 1.0 and "%" not in str(raw_p) and total_sum <= 1.5:
                score = p_num * 100.0
                p_disp = f"{score:.2f}%"
            else:
                score = p_num
                p_disp = f"{p_num:.2f}%" if p_num <= 100 else _fmt_metric_val(raw_p)
            if score > best_pct:
                best_pct = score
                best_lbl = {"male": "男", "female": "女", "1": "男", "2": "女", "man": "男", "woman": "女"}.get(lbl.lower(), lbl)
                best_pct_str = p_disp
        return f"{best_lbl} ({best_pct_str})" if best_lbl else ""

    for aud_key, cand_fields in (
        ("aud_gender", ("gender_distribution", "gender_list", "sex_distribution", "sex_list", "gender")),
        ("aud_age", ("age_distribution", "age_list", "age_range", "age_group", "age")),
        ("aud_region", ("province_distribution", "region_list", "province_list", "city_distribution", "city_list", "area_list", "province")),
        ("aud_crowd", ("crowd_distribution", "eight_crowd", "eight_crowd_list", "crowd_tags", "user_tag_list", "crowd_list", "persona_list")),
    ):
        top_s = _top_portrait_item(_dig(data, *cand_fields))
        if top_s:
            frag[aud_key] = top_s

    # Content & Conversion (`内容/成交`: 视频销 / 浏览量 / 视频数 / 内容数 / 转化率)
    for dst_k, src_keys in (
        ("video_sales", ("video_sales", "video_gmv", "video_pay_amt", "short_video_sales", "video_sale_amount", "video_order_amount")),
        ("browse_views", ("video_view_num", "video_pv", "browse_num", "view_num", "vv_total", "product_click_cnt")),
        ("video_count", ("video_count", "video_num", "relate_video_num", "aweme_count", "short_video_cnt", "video_cnt")),
        ("content_count", ("content_count", "content_num", "material_cnt", "total_content_num")),
        ("conv_rate", ("conversion_rate", "cvr", "pay_rate", "order_conversion_rate", "convert_rate", "product_click_pay_cnt_ratio")),
        ("kol_count", ("kol_num", "author_num", "author_cnt", "daren_count", "kol_count", "promoter_num", "kol_cnt")),
        ("month_sales", ("sales", "month_sales", "sell_num", "thirty_day_sales", "order_num", "pay_cnt", "pay_combo_cnt")),
        ("daren_channel_pct", ("kol_sale_rate", "kol_sale_ratio", "daren_sale_ratio", "alliance_sale_rate", "talent_ratio")),
        ("video_mode_pct", ("video_sale_rate", "video_sale_ratio", "kol_video_rate", "short_video_ratio")),
    ):
        hit_v = _fmt_metric_val(_dig(data, *src_keys))
        if hit_v:
            frag[dst_k] = hit_v

    return frag


def build_decision_30d_card(
    product_id: str,
    merged_fragments: dict[str, Any],
    row_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble 图2's exact 4-column `商品决策页` Near-30-Day card.
    Never fabricates missing fields (`--`), and explicitly flags derived `视频均 = 浏览量 ÷ 视频数` with `derived: True` (`[算]`)."""
    meta = row_meta or {}
    f = merged_fragments or {}

    title = str(f.get("title") or meta.get("title") or f"商品 {product_id}").strip()
    browse_str = str(f.get("browse_views") or f.get("flow_total") or _fmt_metric_val((meta.get("raw_snapshot") or {}).get("view_num")) or "--")
    flow_total = str(f.get("flow_total") or (browse_str if browse_str != "--" else "--"))
    video_cnt_str = str(f.get("video_count") or _fmt_metric_val((meta.get("raw_snapshot") or {}).get("video_count")) or "--")
    content_cnt_str = str(f.get("content_count") or (video_cnt_str if video_cnt_str != "--" else "--"))
    kol_str = str(f.get("kol_count") or meta.get("kol_text") or "--")
    month_sales_str = str(f.get("month_sales") or meta.get("sales_text") or "--")

    # Derived `视频均` (`视频浏览量 ÷ 视频数`):
    # - Exact numbers (from Buyin `商品决策页`, e.g. `5.44万 ÷ 1,017`) -> exact integer `53 [算]`
    # - Desensitized positive intervals (from Compass, e.g. `25万-50万 ÷ 500-750`) -> rigorous interval bound `333-1,000 [算]`
    video_avg_str = "--"
    video_avg_derived = False
    ch_vid_raw = re.sub(r"\s*\([^)]*\)\s*$", "", str(f.get("ch_video") or "")).strip()
    v_views_num = _parse_approx_number(ch_vid_raw) if ch_vid_raw and ch_vid_raw != "--" else _parse_approx_number(browse_str)
    v_cnt_num = _parse_approx_number(video_cnt_str)
    if v_views_num is not None and v_cnt_num is not None and v_cnt_num > 0:
        avg_val = int(round(v_views_num / v_cnt_num))
        video_avg_str = _fmt_metric_val(avg_val)
        video_avg_derived = True
    else:
        b_views = _parse_numeric_bounds(ch_vid_raw) if (ch_vid_raw and ch_vid_raw != "--") else _parse_numeric_bounds(browse_str)
        b_cnt = _parse_numeric_bounds(video_cnt_str)
        if b_views is not None and b_cnt is not None and b_cnt[0] > 0 and b_cnt[1] > 0:
            lo_avg = max(1, int(round(b_views[0] / b_cnt[1])))
            hi_avg = max(lo_avg, int(round(b_views[1] / b_cnt[0])))
            video_avg_str = _fmt_metric_val(lo_avg) if lo_avg == hi_avg else f"{_fmt_metric_val(lo_avg)}-{_fmt_metric_val(hi_avg)}"
            video_avg_derived = True

    def _norm_pct(val_s: Any) -> str:
        s = str(val_s or "").strip()
        if not s or s == "--":
            return ""
        if "%" in s:
            return s
        try:
            fv = float(s.replace(",", ""))
            if fv <= 1.0:
                return f"{fv * 100:.2f}%"
            if 100.0 < fv <= 10000.0:
                return f"{fv / 100:.2f}%"
            return f"{fv:.2f}%"
        except ValueError:
            return s

    daren_pct = _norm_pct(f.get("daren_channel_pct"))
    video_pct = _norm_pct(f.get("video_mode_pct"))
    source_note = str(
        f.get("_source_note")
        or "来源：该商品「商品决策页」近30天（带货数据 + 受众数据），已按原文搬，没算的不编"
    )
    extra_badges: list[dict[str, str]] = []
    shop_nm = str(f.get("shop_name") or meta.get("shop_name") or "").strip()
    price_bd = str(f.get("price_band") or meta.get("price_text") or "").strip()
    if shop_nm:
        extra_badges.append({"prefix": "所属店铺", "highlight": shop_nm})
    if price_bd:
        extra_badges.append({"prefix": "价格带", "highlight": price_bd})

    return {
        "ok": True,
        "product_id": product_id,
        "title": title,
        "source_note": source_note,
        "buyin_unlock_tip": str(f.get("_buyin_unlock_tip") or ""),
        "foot_note": "金额与销量是平台脱敏区间，原样显示，不做配平；「视频均」= 视频浏览量 ÷ 视频数，标「算」的是推算值。",
        "columns": [
            {
                "header": "销售渠道",
                "rows": [
                    {"label": "流量", "value": flow_total},
                    {"label": "视频", "value": str(f.get("ch_video") or "--")},
                    {"label": "直播", "value": str(f.get("ch_live") or "--")},
                    {"label": "图文", "value": str(f.get("ch_image") or "--")},
                    {"label": "橱窗", "value": str(f.get("ch_showcase") or "--")},
                ],
            },
            {
                "header": "受众画像",
                "rows": [
                    {"label": "性别", "value": str(f.get("aud_gender") or "--")},
                    {"label": "年龄", "value": str(f.get("aud_age") or "--")},
                    {"label": "地区", "value": str(f.get("aud_region") or "--")},
                    {"label": "人群", "value": str(f.get("aud_crowd") or "--")},
                ],
            },
            {
                "header": "内容 / 成交",
                "rows": [
                    {"label": "视频销", "value": str(f.get("video_sales") or "--")},
                    {"label": "浏览量", "value": browse_str},
                    {"label": "视频数", "value": video_cnt_str},
                    {"label": "内容数", "value": content_cnt_str},
                    {"label": "转化率", "value": str(f.get("conv_rate") or "--")},
                ],
            },
            {
                "header": "达人 / 月销",
                "rows": [
                    {"label": "达人", "value": kol_str},
                    {"label": "月销", "value": month_sales_str},
                    {"label": "视频均", "value": video_avg_str, "derived": video_avg_derived},
                ],
            },
        ],
        "badges": [
            *(
                [{"prefix": "销售渠道", "highlight": f"达人带货 {daren_pct}"}]
                if daren_pct
                else []
            ),
            *(
                [{"prefix": "达人带货方式", "highlight": f"视频 {video_pct}"}]
                if video_pct
                else []
            ),
            *extra_badges,
        ],
    }


# ==================== Isolated-World Content Script (Shared by CDP `gs_iso` & MV3 `content.js`) ====================
ISOLATED_PLUGIN_JS = r"""(() => {
  if (window.__gsIsoPluginV57Ready) {
    if (typeof window.__gsIsoScanRows === "function") window.__gsIsoScanRows();
    return "already_ready";
  }
  window.__gsIsoPluginV57Ready = true;
  if (window.__gsBuyinWaitTimer) {
    clearInterval(window.__gsBuyinWaitTimer);
    window.__gsBuyinWaitTimer = null;
  }
  // Clean up any older isolated UI style/host if hot-upgraded in-place
  try {
    document.querySelectorAll("[data-gs-iso-ui], #gs-iso-row-style, .gs-insight-trigger-btn").forEach((el) => el.remove());
  } catch (_) {}

  const isExtensionEnv = Boolean(typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.id);
  const outbox = [];
  const pendingCallbacks = new Map();
  let reqSeq = 1;

  window.__gsIsoDrain = function () {
    if (!outbox.length) return "";
    const batch = outbox.splice(0, 24);
    return JSON.stringify(batch);
  };

  window.__gsIsoDeliver = function (resp) {
    if (!resp || typeof resp !== "object") return;
    if (resp.push_command) {
      handleHostPushCommand(resp.push_command, resp.payload || {});
      return;
    }
    const cb = pendingCallbacks.get(resp.reqId);
    if (cb) {
      pendingCallbacks.delete(resp.reqId);
      cb(resp);
    }
  };

  function sendPluginRpc(action, payload) {
    return new Promise((resolve) => {
      const reqId = "req_" + Date.now() + "_" + (reqSeq++);
      if (isExtensionEnv) {
        try {
          chrome.runtime.sendMessage({ type: "gs_ext_rpc", reqId, action, payload: payload || {} }, (res) => {
            resolve(res || { ok: false, error: (chrome.runtime.lastError && chrome.runtime.lastError.message) || "连接主程序失败" });
          });
          return;
        } catch (err) {
          resolve({ ok: false, error: String(err) });
          return;
        }
      }
      const timer = setTimeout(() => {
        if (pendingCallbacks.has(reqId)) {
          pendingCallbacks.delete(reqId);
          resolve({ ok: false, error: "主程序响应超时，请点顶栏「补注插件」重试" });
        }
      }, 15000);
      pendingCallbacks.set(reqId, (res) => {
        clearTimeout(timer);
        resolve(res || { ok: false });
      });
      outbox.push({ reqId, action, payload: Object.assign({ page_url: location.href, page_title: document.title }, payload || {}) });
    });
  }

  function escHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function copyText(txt) {
    const val = String(txt || "").trim();
    if (!val) return false;
    try {
      await navigator.clipboard.writeText(val);
      return true;
    } catch (_) {
      try {
        const ta = document.createElement("textarea");
        ta.value = val;
        ta.style.cssText = "position:fixed;left:-9999px;top:-9999px;opacity:0;";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
        return true;
      } catch (__) {
        const r = await sendPluginRpc("clipboard_set", { text: val });
        return Boolean(r && r.ok);
      }
    }
  }

  // Shadow-DOM Host for Toast, Corner Pill (external browser mode), and 图1 `视频复制列表` Modal
  let uiHost = null;
  let shadow = null;
  let modalWrap = null;
  let toastEl = null;
  let pillWrap = null;

  function ensureShadowUi() {
    if (shadow && uiHost && document.documentElement.contains(uiHost)) return shadow;
    uiHost = document.createElement("div");
    uiHost.setAttribute("data-gs-iso-ui", "v46");
    uiHost.style.cssText = "position:fixed;z-index:2147483640;left:0;top:0;width:0;height:0;pointer-events:none;";
    document.documentElement.appendChild(uiHost);
    shadow = uiHost.attachShadow({ mode: "closed" });
    shadow.innerHTML = `
      <style>
        * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Microsoft YaHei", "PingFang SC", sans-serif; }
        .gs-toast {
          position: fixed; top: 20px; left: 50%; transform: translateX(-50%);
          background: rgba(15, 23, 42, 0.94); color: #FFF; padding: 8px 16px; border-radius: 8px;
          font-size: 12.5px; font-weight: 600; box-shadow: 0 10px 26px rgba(15,23,42,0.25);
          pointer-events: none; opacity: 0; transition: opacity 0.18s ease; z-index: 2147483647;
        }
        .gs-toast.is-show { opacity: 1; }
        .gs-toast.is-err { background: rgba(185, 28, 28, 0.96); }

        .gs-corner-pill {
          position: fixed; right: 18px; bottom: 18px; pointer-events: auto;
          display: inline-flex; align-items: center; gap: 6px;
          background: rgba(15, 23, 42, 0.93); color: #F8FAFC;
          border: 1px solid rgba(148, 163, 184, 0.35); border-radius: 999px;
          padding: 6px 12px; box-shadow: 0 8px 24px rgba(15, 23, 42, 0.25);
          font-size: 12px; z-index: 2147483642;
        }
        .gs-corner-pill.is-embedded-hidden { display: none; }
        .gs-dot { width: 7px; height: 7px; border-radius: 50%; background: #10B981; flex-shrink: 0; }
        .gs-pill-btn {
          border: 1px solid rgba(148,163,184,0.4); background: rgba(255,255,255,0.1);
          color: #FFF; border-radius: 999px; padding: 3px 10px; font-size: 11.5px; font-weight: 600;
          cursor: pointer; transition: background 0.15s;
        }
        .gs-pill-btn:hover { background: rgba(59, 130, 246, 0.85); border-color: #60A5FA; }
        .gs-pill-btn.is-primary { background: #2563EB; border-color: #3B82F6; }
        .gs-pill-btn.is-primary:hover { background: #1D4ED8; }

        /* 图 1: 视频复制列表 Modal */
        .gs-modal-mask {
          position: fixed; inset: 0; background: rgba(15, 23, 42, 0.42);
          display: none; align-items: center; justify-content: center;
          pointer-events: auto; z-index: 2147483645; padding: 20px;
        }
        .gs-modal-mask.is-open { display: flex; }
        .gs-modal {
          width: min(1040px, 95vw); max-height: 86vh; background: #FFFFFF;
          border-radius: 12px; box-shadow: 0 22px 60px rgba(15, 23, 42, 0.26);
          display: flex; flex-direction: column; overflow: hidden; border: 1px solid #E2E8F0;
        }
        .gs-m-hd {
          padding: 14px 20px 10px; border-bottom: 1px solid #F1F5F9;
          display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
        }
        .gs-m-title { font-size: 16px; font-weight: 700; color: #0F172A; margin: 0 0 6px; }
        .gs-m-sub-pill {
          display: inline-flex; align-items: center; gap: 6px;
          background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px;
          padding: 2px 9px; font-size: 12px; color: #334155; font-weight: 600;
        }
        .gs-m-sub-info { font-size: 12px; color: #64748B; margin-top: 5px; }
        .gs-m-close {
          border: none; background: transparent; font-size: 20px; line-height: 1;
          color: #94A3B8; cursor: pointer; padding: 4px 8px; border-radius: 6px;
        }
        .gs-m-close:hover { background: #F1F5F9; color: #0F172A; }

        .gs-m-toolbar {
          padding: 10px 20px; background: #FFFFFF; border-bottom: 1px solid #E2E8F0;
          display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
        }
        .gs-chk-lbl {
          display: inline-flex; align-items: center; gap: 7px; font-size: 13px;
          color: #1E293B; font-weight: 600; cursor: pointer; user-select: none;
        }
        .gs-chk-lbl input { width: 15px; height: 15px; cursor: pointer; accent-color: #2563EB; }
        .gs-m-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .gs-act-btn {
          border-radius: 6px; padding: 6px 14px; font-size: 12.5px; font-weight: 600;
          cursor: pointer; border: 1px solid #CBD5E1; background: #FFFFFF; color: #334155;
          transition: all 0.14s;
        }
        .gs-act-btn:hover { background: #F8FAFC; border-color: #94A3B8; }
        .gs-act-btn.is-amber { background: #FFFBEB; border-color: #FCD34D; color: #B45309; }
        .gs-act-btn.is-amber:hover { background: #FEF3C7; border-color: #F59E0B; }
        .gs-act-btn.is-purple { background: #EFF6FF; border-color: #93C5FD; color: #1D4ED8; }
        .gs-act-btn.is-purple:hover { background: #DBEAFE; }
        .gs-act-btn.is-blue { background: #2563EB; border-color: #1D4ED8; color: #FFFFFF; }
        .gs-act-btn.is-blue:hover { background: #1D4ED8; }

        .gs-m-body {
          flex: 1; overflow-y: auto; padding: 12px 20px; background: #F8FAFC;
          display: flex; flex-direction: column; gap: 10px;
        }
        .gs-grp-card {
          background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px;
          padding: 12px 14px; display: flex; align-items: flex-start; gap: 14px;
        }
        .gs-grp-left {
          width: 265px; flex-shrink: 0; display: flex; align-items: flex-start; gap: 10px;
        }
        .gs-grp-chk { width: 16px; height: 16px; margin-top: 4px; cursor: pointer; accent-color: #2563EB; flex-shrink: 0; }
        .gs-grp-cover {
          width: 58px; height: 58px; border-radius: 6px; object-fit: cover;
          border: 1px solid #E2E8F0; background: #F1F5F9; flex-shrink: 0;
        }
        .gs-grp-meta { min-width: 0; flex: 1; }
        .gs-grp-title {
          font-size: 13px; font-weight: 600; color: #0F172A; line-height: 1.4;
          display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
        }
        .gs-grp-rank { font-size: 12px; color: #64748B; margin-top: 5px; }

        .gs-grp-right {
          flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
        }
        .gs-v-list { display: flex; align-items: flex-start; gap: 9px; flex-wrap: wrap; flex: 1; }
        .gs-v-item {
          width: 82px; cursor: pointer; user-select: none; display: flex; flex-direction: column; align-items: center;
        }
        .gs-v-thumb-box {
          position: relative; width: 76px; height: 76px; border-radius: 8px; overflow: hidden;
          border: 2px solid #E2E8F0; background: #0F172A; transition: border-color 0.14s, transform 0.12s;
        }
        .gs-v-item.is-selected .gs-v-thumb-box {
          border-color: #2563EB; box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.22);
        }
        .gs-v-thumb-box img { width: 100%; height: 100%; object-fit: cover; display: block; }
        .gs-v-idx {
          position: absolute; right: 4px; bottom: 4px; background: rgba(15,23,42,0.75);
          color: #FFF; font-size: 10.5px; font-weight: 700; padding: 1px 5px; border-radius: 4px;
        }
        .gs-v-check {
          position: absolute; left: 4px; top: 4px; width: 18px; height: 18px; border-radius: 4px;
          background: rgba(15,23,42,0.45); border: 1.5px solid #FFF; color: #FFF;
          display: flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 800;
        }
        .gs-v-item.is-selected .gs-v-check { background: #2563EB; border-color: #2563EB; }
        .gs-v-play {
          position: absolute; right: 4px; top: 4px; width: 19px; height: 19px; border-radius: 50%;
          background: rgba(15,23,42,0.68); color: #FFF; border: 1px solid rgba(255,255,255,0.75);
          display: flex; align-items: center; justify-content: center; font-size: 9.5px; cursor: pointer;
        }
        .gs-v-play:hover { background: #2563EB; border-color: #FFF; }
        .gs-v-time {
          font-size: 10.5px; color: #64748B; text-align: center; line-height: 1.25;
          margin-top: 4px; font-variant-numeric: tabular-nums;
        }
        .gs-more-btn {
          background: #2563EB; color: #FFFFFF; border: none; border-radius: 6px;
          padding: 6px 12px; font-size: 12px; font-weight: 600; cursor: pointer; flex-shrink: 0;
        }
        .gs-more-btn:hover { background: #1D4ED8; }

        .gs-m-ft {
          padding: 10px 20px; background: #FFFFFF; border-top: 1px solid #E2E8F0;
          display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; color: #475569;
        }
        .gs-clear-link { border: none; background: transparent; color: #64748B; cursor: pointer; font-size: 12.5px; }
        .gs-clear-link:hover { color: #DC2626; text-decoration: underline; }
      </style>
      <div class="gs-toast" id="gsToast"></div>
      <div class="gs-corner-pill" id="gsCornerPill">
        <span class="gs-dot" id="gsConnDot" title="已连接瓜瓜带货大师桌面端"></span>
        <span style="font-weight:700;" id="gsConnLabel">瓜瓜插件</span>
        <button type="button" class="gs-pill-btn is-primary" id="gsBtnReadPage" title="读取本页全部带货视频并自由勾选送入一刀不剪或 1:1 复刻">读取本页列表</button>
        <button type="button" class="gs-pill-btn" id="gsBtnCurToFission" style="background:rgba(245,158,11,0.24);border-color:rgba(251,191,36,0.65);color:#FDE68A;" title="一键提取当前正在播放/打开的视频源直接送入「一刀不剪」">当前视频送一刀不剪</button>
        <button type="button" class="gs-pill-btn" id="gsBtnCurToClone" style="background:rgba(59,130,246,0.28);border-color:rgba(147,197,253,0.7);color:#DBEAFE;" title="一键提取当前正在播放/打开的视频源直接送入「1:1 爆款复刻」">当前视频送1:1复刻</button>
        <button type="button" class="gs-pill-btn" id="gsBtnHarvestLinks" title="采集并复制本页全部无水印视频链接">采集链接</button>
      </div>
      <div class="gs-modal-mask" id="gsModalMask">
        <div class="gs-modal" role="dialog" aria-modal="true">
          <div class="gs-m-hd">
            <div>
              <h3 class="gs-m-title">视频复制列表</h3>
              <div class="gs-m-sub-pill" id="gsModalBoardTag">• 当前页带货视频列表</div>
              <div class="gs-m-sub-info" id="gsModalSummaryInfo">共 0 条视频</div>
            </div>
            <button type="button" class="gs-m-close" id="gsModalClose" title="关闭">×</button>
          </div>
          <div class="gs-m-toolbar">
            <label class="gs-chk-lbl">
              <input type="checkbox" id="gsModalSelectAll" />
              <span>全选</span>
            </label>
            <div class="gs-m-actions">
              <button type="button" class="gs-act-btn is-amber" id="gsActSendFission">填入一刀不剪</button>
              <button type="button" class="gs-act-btn is-purple" id="gsActSendClone">送 1:1 复刻</button>
              <button type="button" class="gs-act-btn" id="gsActCopyLinks">复制选中</button>
              <button type="button" class="gs-act-btn is-blue" id="gsActDownload">下载选中</button>
            </div>
          </div>
          <div class="gs-m-body" id="gsModalBody"></div>
          <div class="gs-m-ft">
            <span id="gsModalFootStat">本页 0 条视频，已选 0 条</span>
            <button type="button" class="gs-clear-link" id="gsModalClearSel">清空</button>
          </div>
        </div>
      </div>
    `;
    toastEl = shadow.getElementById("gsToast");
    modalWrap = shadow.getElementById("gsModalMask");
    pillWrap = shadow.getElementById("gsCornerPill");

    if (window.__gsEmbeddedMode) {
      pillWrap.classList.add("is-embedded-hidden");
    }

    shadow.getElementById("gsBtnReadPage").onclick = () => openVideoCopyListModal(false);
    shadow.getElementById("gsBtnHarvestLinks").onclick = () => openVideoCopyListModal(true);
    const btnCurFis = shadow.getElementById("gsBtnCurToFission");
    if (btnCurFis) btnCurFis.onclick = () => sendCurrentPageVideoDirect("fission", "送入一刀不剪队列");
    const btnCurCln = shadow.getElementById("gsBtnCurToClone");
    if (btnCurCln) btnCurCln.onclick = () => sendCurrentPageVideoDirect("clone", "送入 1:1 爆款复刻");
    shadow.getElementById("gsModalClose").onclick = () => modalWrap.classList.remove("is-open");
    modalWrap.onclick = (e) => {
      if (e.target === modalWrap) modalWrap.classList.remove("is-open");
    };
    return shadow;
  }

  function showToast(msg, isErr) {
    ensureShadowUi();
    if (!toastEl) return;
    toastEl.textContent = String(msg || "");
    toastEl.className = "gs-toast is-show" + (isErr ? " is-err" : "");
    clearTimeout(toastEl._timer);
    toastEl._timer = setTimeout(() => {
      toastEl.classList.remove("is-show");
    }, 2600);
  }

  // ==================== Modal State for 图1 `视频复制列表` ====================
  const copyModalState = {
    groups: [],
    expandedGroups: new Set(),
    selectedKeys: new Set(),
    videoByKey: new Map(),
  };

  function guessPagePlatform() {
    const h = location.hostname.toLowerCase();
    if (h.includes("compass.jinritemai.com") || h.includes("fxg.jinritemai.com")) return "compass";
    if (h.includes("buyin.jinritemai.com")) return "buyin";
    if (h.includes("qianchuan.jinritemai.com") || h.includes("oceanengine.com")) return "qianchuan";
    if (h.includes("chanmama.com")) return "chanmama";
    if (h.includes("kuaishou.com") || h.includes("kwaixiaodian.com")) return "kuaishou_jinniu";
    if (h.includes("qq.com")) return "wechat_channels";
    return "douyin";
  }

  function extractDirectVideoSrcFromElement(vEl) {
    if (!vEl) return "";
    const cands = [vEl.currentSrc, vEl.src, vEl.getAttribute && vEl.getAttribute("src")];
    const sources = vEl.querySelectorAll ? Array.from(vEl.querySelectorAll("source[src]")) : [];
    for (const s of sources) {
      cands.push(s.src || s.getAttribute("src") || "");
    }
    for (const raw of cands) {
      const u = String(raw || "").trim();
      if (/^https?:\/\//i.test(u) && !/\.m3u8(\?|$)/i.test(u)) return u;
    }
    return "";
  }

  function findRecentDirectVideoResourceUrl() {
    try {
      const entries = (window.performance && window.performance.getEntriesByType && window.performance.getEntriesByType("resource")) || [];
      const streamRx = /(douyinvod\.com|bytevcloudcdn\.com|zjcdn\.com|ecombdvideo|bdxiguaimg\.com|tos-cn-v-|\/aweme\/v1\/play|mime_type=video_mp4|kwimgs\.com.*\.mp4|kwaicdn\.com.*\.mp4|yximgs\.com.*\.mp4|finder\.video\.qq\.com|wxsnsdy\.tc\.qq\.com|adsmind\.gdtimg\.com|svp\.tencent-cloud\.com|ads_svp_video|xhscdn\.com.*\.mp4)/i;
      for (let i = entries.length - 1; i >= 0; i--) {
        const u = String((entries[i] && entries[i].name) || "");
        if (!u || !/^https?:\/\//i.test(u) || !streamRx.test(u)) continue;
        if (/\.(m4s|ts|mpd)(\?|$)|range=\d+-\d+|bytestart=/i.test(u)) continue;
        return u;
      }
    } catch (_) {}
    return "";
  }

  function extractCurrentActiveVideoOnPage() {
    const plat = guessPagePlatform();
    const href = String(location.href || "");
    const urlAid =
      ((href.match(/douyin\.com\/(?:video|note)\/(\d{15,23})/i) || [])[1]) ||
      ((href.match(/[?&](?:modal_id|aweme_id|item_ids|vid)=(\d{15,23})/i) || [])[1]) ||
      "";
    const ksId = ((href.match(/kuaishou\.com\/short-video\/([A-Za-z0-9_-]{8,32})/i) || [])[1]) || "";

    // Inspect visible <video> elements on page (prioritize playing / largest viewport player)
    const vids = Array.from(document.querySelectorAll("video"));
    let bestV = null;
    let bestScore = -1;
    for (const v of vids) {
      const rc = v.getBoundingClientRect();
      const area = Math.max(0, rc.width) * Math.max(0, rc.height);
      if (area < 3600) continue;
      const inVp = rc.bottom > 40 && rc.top < window.innerHeight - 40 && rc.right > 40 && rc.left < window.innerWidth - 40;
      if (!inVp) continue;
      let score = area + (!v.paused ? 500000 : 0) + (extractDirectVideoSrcFromElement(v) ? 250000 : 0);
      if (score > bestScore) {
        bestScore = score;
        bestV = v;
      }
    }

    let directUrl = extractDirectVideoSrcFromElement(bestV);
    let domAid = urlAid;
    let coverUrl = (bestV && bestV.poster && /^https?:\/\//i.test(bestV.poster) ? bestV.poster : "") || "";
    let dur = bestV && Number.isFinite(bestV.duration) && bestV.duration > 0.5 ? Number(bestV.duration.toFixed(1)) : 0;
    let title = "";

    if (bestV) {
      const card = bestV.closest("[data-e2e='feed-active-video'], [data-aweme-id], [data-video-id], [role='dialog'], [class*='modal'], [class*='player'], [class*='video']") || bestV.parentElement;
      if (card) {
        if (!domAid) {
          domAid =
            card.getAttribute("data-aweme-id") ||
            card.getAttribute("data-video-id") ||
            (((card.querySelector("a[href*='/video/']") || {}).href || "").match(/\/video\/(\d{15,23})/) || [])[1] ||
            "";
        }
        if (!coverUrl) {
          const im = card.querySelector("img[src^='http']");
          if (im && !(im.src || "").includes("/play.png")) coverUrl = im.currentSrc || im.src || "";
        }
        const descEl = card.querySelector("[data-e2e='video-desc'], h1, [class*='title'], [class*='desc']");
        if (descEl && (descEl.innerText || "").trim().length >= 3) {
          title = (descEl.innerText || "").split("\n")[0].trim().slice(0, 90);
        }
      }
      if (!directUrl && !domAid) {
        directUrl = findRecentDirectVideoResourceUrl();
      }
    }

    if (!directUrl && !domAid && !ksId) {
      return null;
    }

    const cleanTitle =
      title ||
      String(document.title || "")
        .replace(/\s*[-|｜_]\s*(抖音|抖音电商罗盘|巨量百应|巨量千川|快手|蝉妈妈).*$/g, "")
        .trim()
        .slice(0, 90) ||
      "外部浏览器同步视频";

    const shareUrl = domAid
      ? ("https://www.douyin.com/video/" + domAid)
      : (ksId ? ("https://www.kuaishou.com/short-video/" + ksId) : (directUrl || href));

    return {
      key: domAid || ksId || directUrl || href,
      aweme_id: domAid,
      video_url: directUrl,
      share_url: shareUrl,
      cover_url: coverUrl,
      title: cleanTitle,
      duration: dur,
      platform: plat,
    };
  }

  async function sendCurrentPageVideoDirect(targetAction, label) {
    ensureShadowUi();
    const curVid = extractCurrentActiveVideoOnPage();
    if (!curVid) {
      showToast("当前页未检测到正在播放的单条视频，正在为您打开本页视频选择列表...");
      await openVideoCopyListModal(false);
      return;
    }
    showToast(`正在将当前视频${label}并同步唤起主程序...`);
    const res = await sendPluginRpc("batch_selected_videos_action", {
      target: targetAction,
      videos: [curVid],
    });
    if (res && res.ok !== false) {
      showToast(`已成功将当前视频${label}（软件已自动切入对应工作台）`);
    } else {
      showToast(`同步失败：${(res && res.error) || "请先打开瓜瓜带货大师桌面端"}`, true);
    }
  }

  function collectDomFallbackGroups() {
    // Used in external browsers & SSR pages when passive CDP cache has not captured an API packet yet
    const groups = [];
    const seenVid = new Set();
    const plat = guessPagePlatform();
    const rows = Array.from(document.querySelectorAll("tr, [class*='table-row'], [class*='TableRow'], [class*='item-row'], [class*='list-item']"));
    let rankCounter = 1;
    for (const r of rows) {
      const links = Array.from(r.querySelectorAll("a[href*='douyin.com/video/'], a[href^='/video/'], a[href*='aweme_id='], a[href*='kuaishou.com/short-video/'], [data-aweme-id], [data-video-id]"));
      const vids = [];
      for (const a of links) {
        const href = a.href || a.getAttribute("href") || "";
        const aid =
          a.getAttribute("data-aweme-id") ||
          a.getAttribute("data-video-id") ||
          ((href.match(/\/video\/(\d{15,23})/) || [])[1]) ||
          ((href.match(/aweme_id=(\d{15,23})/) || [])[1]) ||
          ((href.match(/short-video\/([A-Za-z0-9_-]{8,32})/) || [])[1]) ||
          "";
        if (!aid || seenVid.has(aid)) continue;
        seenVid.add(aid);
        const img = a.querySelector("img") || r.querySelector("img");
        const cov = (img && (img.currentSrc || img.src)) || "";
        if (cov.includes("/play.png")) continue;
        const isDyAid = /^\d{15,23}$/.test(aid);
        vids.push({
          key: aid,
          aweme_id: isDyAid ? aid : "",
          share_url: isDyAid ? ("https://www.douyin.com/video/" + aid) : (href.startsWith("http") ? href : location.href),
          video_url: "",
          cover_url: cov,
          title: (r.innerText || "").split("\n")[0].slice(0, 80) || ("带货视频 #" + aid.slice(-6)),
          publish_time: "",
          platform: plat,
        });
      }
      if (vids.length) {
        const pInfo = extractRowProductInfo(r);
        const pTitle = pInfo.title || (r.innerText || "").split("\n").map((x) => x.trim()).find((x) => x.length >= 6 && !/^\d+$/.test(x)) || vids[0].title;
        groups.push({
          group_id: pInfo.id || ("dom_" + rankCounter),
          rank: rankCounter++,
          product_id: pInfo.id,
          product_title: pTitle,
          product_cover: pInfo.imgSrc || vids[0].cover_url,
          videos: vids,
        });
      } else {
        // Ranked product table row (e.g. Buyin 选品广场 or Compass 商品榜) where associated videos load per-product
        const pInfo = extractRowProductInfo(r);
        if (pInfo.id && pInfo.title) {
          groups.push({
            group_id: pInfo.id,
            rank: rankCounter++,
            product_id: pInfo.id,
            product_title: pInfo.title,
            product_cover: pInfo.imgSrc || "",
            videos: [],
            lazy_load_videos: true,
          });
        }
      }
    }

    // Also support Douyin / Kuaishou grid cards (search results, creator home, short-video center) & active <video> player
    if (!groups.length) {
      const cardAnchors = Array.from(document.querySelectorAll("a[href*='/video/'], a[href*='short-video/']"));
      const gridVids = [];
      for (const a of cardAnchors) {
        const href = a.href || a.getAttribute("href") || "";
        const aid = ((href.match(/\/video\/(\d{15,23})/) || [])[1]) || ((href.match(/short-video\/([A-Za-z0-9_-]{8,32})/) || [])[1]) || "";
        if (!aid || seenVid.has(aid)) continue;
        seenVid.add(aid);
        const card = a.closest("li, [class*='card'], [class*='item']") || a;
        const im = a.querySelector("img") || card.querySelector("img");
        const cov = (im && (im.currentSrc || im.src)) || "";
        const txt = ((card.innerText || a.innerText || "").split("\n").map((s) => s.trim()).find((s) => s.length >= 4 && !/^\d+[:：]\d+$/.test(s)) || ("爆款视频 #" + aid.slice(-6))).slice(0, 80);
        const isDyAid = /^\d{15,23}$/.test(aid);
        gridVids.push({
          key: aid,
          aweme_id: isDyAid ? aid : "",
          share_url: isDyAid ? ("https://www.douyin.com/video/" + aid) : href,
          video_url: "",
          cover_url: cov,
          title: txt,
          publish_time: "",
          platform: plat,
        });
      }
      const activeSingle = extractCurrentActiveVideoOnPage();
      if (activeSingle && !seenVid.has(activeSingle.key)) {
        gridVids.unshift(activeSingle);
      }
      if (gridVids.length) {
        groups.push({
          group_id: "page_videos_1",
          rank: 1,
          product_id: "",
          product_title: (document.title || "当前页面视频列表").slice(0, 48),
          product_cover: gridVids[0].cover_url || "",
          videos: gridVids,
        });
      }
    }
    return groups;
  }

  function getRecentRankResourceUrls() {
    try {
      const entries = (window.performance && window.performance.getEntriesByType && window.performance.getEntriesByType("resource")) || [];
      const rx = /(compass_api\/(?:shop|app|multi_shop)\/(?:product|video|mall)|business_api\/shop\/(?:product|video)|ffa\/content[-_]?tool|\/pc\/selection\/|\/api\/creation\/v1\/aweme\/get-aweme-list|chanmama\.com\/v\d+.*rank)/i;
      const out = [];
      for (let i = entries.length - 1; i >= 0 && out.length < 6; i--) {
        const u = String((entries[i] && entries[i].name) || "");
        if (!u || !rx.test(u) || /slardar|secsdk|verify\.snssdk|verifycenter|pack_detail|config_center|price_bin|entity_by_ref/i.test(u)) continue;
        if (!out.includes(u)) out.push(u);
      }
      return out;
    } catch (_) {
      return [];
    }
  }

  async function tryFetchRecentRankingResourceSameOrigin() {
    const urls = getRecentRankResourceUrls();
    if (!urls.length) return [];
    // 1. Try backend `bdms.js`-signed session replay first (works in both embedded CDP & external browser when desktop session is logged in!)
    try {
      const signedRes = await sendPluginRpc("replay_ranking_resource_signed", { candidate_urls: urls });
      if (signedRes && signedRes.data && Array.isArray(signedRes.data.groups) && signedRes.data.groups.length) {
        return signedRes.data.groups;
      }
    } catch (_) {}
    // 2. External daily Chrome/Edge MV3 same-origin fallback
    if (isExtensionEnv) {
      try {
        for (const u of urls) {
          const r = await window.fetch(u, { credentials: "include" });
          if (!r.ok) continue;
          const j = await r.json();
          if (j && typeof j === "object") {
            const ing = await sendPluginRpc("ingest_passive_api_json", { api_url: u, payload: j });
            if (ing && ing.data && Array.isArray(ing.data.groups) && ing.data.groups.length) {
              return ing.data.groups;
            }
          }
        }
      } catch (_) {}
    }
    return [];
  }

  async function openVideoCopyListModal(autoCopyAllLinks) {
    ensureShadowUi();
    showToast("正在读取当前页榜单商品与关联带货视频...");
    const domGroups = collectDomFallbackGroups();
    const res = await sendPluginRpc("read_current_page_videos", {});
    const data = (res && res.data) || res || {};
    let groups = Array.isArray(data.groups) && data.groups.length ? data.groups : [];
    const hasPassiveVideos = groups.some((g) => Array.isArray(g.videos) && g.videos.length > 0);
    if (!groups.length || !hasPassiveVideos) {
      const replayed = await tryFetchRecentRankingResourceSameOrigin();
      if (replayed.length) groups = replayed;
    }
    if (!groups.length) {
      groups = domGroups;
    }

    if (!groups.length) {
      showToast("当前页暂未检测到带货视频列表（请先进入短视频榜/商品短视频榜或等待列表加载完成）", true);
      return;
    }

    copyModalState.groups = groups;
    copyModalState.expandedGroups.clear();
    copyModalState.selectedKeys.clear();
    copyModalState.videoByKey.clear();
    let totalVideos = 0;
    for (const g of groups) {
      for (const v of (g.videos || [])) {
        const k = String(v.key || v.aweme_id || v.share_url || Math.random());
        v.key = k;
        copyModalState.videoByKey.set(k, Object.assign({}, v, { product_id: g.product_id || "", product_title: g.product_title || "" }));
        totalVideos++;
      }
    }

    if (autoCopyAllLinks && totalVideos > 0) {
      const allVids = Array.from(copyModalState.videoByKey.values());
      let allLinks = allVids.map((v) => v.share_url || v.video_url).filter(Boolean);
      if (allLinks.length < allVids.length) {
        const rslv = await sendPluginRpc("resolve_video_refs_live", { videos: allVids });
        if (rslv && Array.isArray(rslv.links) && rslv.links.length) {
          allLinks = rslv.links;
        }
      }
      if (allLinks.length) {
        await copyText(allLinks.join("\n"));
        showToast(`已一键采集并复制当前页 ${allLinks.length} 条无水印视频链接（也可在列表中勾选直推一刀不剪）`);
      }
    }

    const boardLabel = data.board_label || document.title || location.hostname;
    shadow.getElementById("gsModalBoardTag").textContent = "• " + boardLabel;
    shadow.getElementById("gsModalSummaryInfo").textContent =
      `排名 1–${groups.length} · 本页 ${totalVideos} 条真实带货视频（0 干扰缩略图）`;

    renderVideoCopyListBody();
    modalWrap.classList.add("is-open");
  }

  function renderVideoCopyListBody() {
    const body = shadow.getElementById("gsModalBody");
    const chkAll = shadow.getElementById("gsModalSelectAll");
    const footStat = shadow.getElementById("gsModalFootStat");
    const totalCount = copyModalState.videoByKey.size;
    const selCount = copyModalState.selectedKeys.size;
    chkAll.checked = totalCount > 0 && selCount === totalCount;
    footStat.textContent = `本页 ${totalCount} 条视频，已选 ${selCount} 条`;

    body.innerHTML = copyModalState.groups.map((g, gIdx) => {
      const vids = Array.isArray(g.videos) ? g.videos : [];
      const expanded = copyModalState.expandedGroups.has(g.group_id);
      const visibleVids = expanded ? vids : vids.slice(0, 5);
      const hiddenCount = Math.max(0, vids.length - 5);
      const allGrpChecked = vids.length > 0 && vids.every((v) => copyModalState.selectedKeys.has(v.key));

      return `
        <div class="gs-grp-card" data-gid="${escHtml(g.group_id)}">
          <div class="gs-grp-left">
            <input type="checkbox" class="gs-grp-chk" data-grp-idx="${gIdx}" ${allGrpChecked ? "checked" : ""} ${!vids.length && !g.product_id ? "disabled" : ""} />
            ${g.product_cover ? `<img class="gs-grp-cover" src="${escHtml(g.product_cover)}" alt="" loading="lazy" />` : `<div class="gs-grp-cover"></div>`}
            <div class="gs-grp-meta">
              <div class="gs-grp-title" title="${escHtml(g.product_title)}">${escHtml(g.product_title)}</div>
              <div class="gs-grp-rank">排名: ${escHtml(g.rank || (gIdx + 1))}${g.sales_text ? ` · ${escHtml(g.sales_text)}` : ""}</div>
            </div>
          </div>
          <div class="gs-grp-right">
            <div class="gs-v-list">
              ${visibleVids.length ? visibleVids.map((v, vIdx) => {
                const isSel = copyModalState.selectedKeys.has(v.key);
                const tsParts = String(v.publish_time || "").split(" ");
                return `
                  <div class="gs-v-item ${isSel ? "is-selected" : ""}" data-vkey="${escHtml(v.key)}" title="${escHtml(v.title || "")}">
                    <div class="gs-v-thumb-box">
                      ${v.cover_url ? `<img src="${escHtml(v.cover_url)}" alt="" loading="lazy" />` : ""}
                      <span class="gs-v-check">${isSel ? '<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M3 8.5l3.2 3.2L13 4.8"/></svg>' : ""}</span>
                      <span class="gs-v-play" data-preview-vkey="${escHtml(v.key)}" title="点击预览该条视频"><svg viewBox="0 0 16 16" width="10" height="10" fill="currentColor"><path d="M5 3.5l8 4.5-8 4.5z"/></svg></span>
                      <span class="gs-v-idx">${vIdx + 1}</span>
                    </div>
                    ${v.publish_time ? `<div class="gs-v-time">${escHtml(tsParts[0] || "")}<br>${escHtml(tsParts[1] || "")}</div>` : `<div class="gs-v-time">${escHtml(v.sales_text || "带货视频")}</div>`}
                  </div>
                `;
              }).join("") : `<span style="font-size:12px;color:#64748B;">点击右侧「加载带货视频」获取该商品近7~30天关联短视频</span>`}
            </div>
            ${hiddenCount > 0 && !expanded ? `<button type="button" class="gs-more-btn" data-expand-gid="${escHtml(g.group_id)}">更多(${hiddenCount})</button>` : ""}
            ${(!vids.length || (vids.length <= 5 && g.lazy_load_videos)) && g.product_id ? `<button type="button" class="gs-more-btn" data-fetchmore-idx="${gIdx}">${vids.length ? "深挖更多" : "加载带货视频"}</button>` : ""}
          </div>
        </div>
      `;
    }).join("");

    // Bind events inside modal
    chkAll.onchange = () => {
      if (chkAll.checked) {
        for (const k of copyModalState.videoByKey.keys()) copyModalState.selectedKeys.add(k);
      } else {
        copyModalState.selectedKeys.clear();
      }
      renderVideoCopyListBody();
    };
    shadow.getElementById("gsModalClearSel").onclick = () => {
      copyModalState.selectedKeys.clear();
      renderVideoCopyListBody();
    };
    body.querySelectorAll(".gs-grp-chk").forEach((el) => {
      el.onchange = async () => {
        const g = copyModalState.groups[Number(el.dataset.grpIdx)];
        if (!g) return;
        if (el.checked && (!g.videos || !g.videos.length) && g.product_id) {
          el.disabled = true;
          const fetched = await fetchProductVideosSameOrigin(g.product_id, g.product_title);
          el.disabled = false;
          if (fetched.length) {
            g.videos = fetched;
            g.lazy_load_videos = false;
            copyModalState.expandedGroups.add(g.group_id);
            for (const v of fetched) {
              const k = String(v.key || v.aweme_id || v.share_url);
              v.key = k;
              copyModalState.videoByKey.set(k, v);
              copyModalState.selectedKeys.add(k);
            }
          } else {
            el.checked = false;
            showToast("平台接口未返回该商品的关联公开带货视频", true);
          }
          renderVideoCopyListBody();
          return;
        }
        for (const v of (g.videos || [])) {
          if (el.checked) copyModalState.selectedKeys.add(v.key);
          else copyModalState.selectedKeys.delete(v.key);
        }
        renderVideoCopyListBody();
      };
    });
    body.querySelectorAll(".gs-v-item").forEach((el) => {
      el.onclick = async (e) => {
        const playBtn = e.target.closest("[data-preview-vkey]");
        if (playBtn) {
          e.stopPropagation();
          const vObj = copyModalState.videoByKey.get(playBtn.dataset.previewVkey);
          if (vObj) {
            const pr = await sendPluginRpc("preview_single_video", { video: vObj });
            if (!pr || pr.ok === false) {
              const u = vObj.share_url || vObj.video_url;
              if (u) window.open(u, "_blank", "noopener");
            }
          }
          return;
        }
        const k = el.dataset.vkey;
        if (copyModalState.selectedKeys.has(k)) copyModalState.selectedKeys.delete(k);
        else copyModalState.selectedKeys.add(k);
        renderVideoCopyListBody();
      };
    });
    body.querySelectorAll("[data-expand-gid]").forEach((btn) => {
      btn.onclick = () => {
        copyModalState.expandedGroups.add(btn.dataset.expandGid);
        renderVideoCopyListBody();
      };
    });
    body.querySelectorAll("[data-fetchmore-idx]").forEach((btn) => {
      btn.onclick = async () => {
        const idx = Number(btn.dataset.fetchmoreIdx);
        const g = copyModalState.groups[idx];
        if (!g || !g.product_id) return;
        btn.disabled = true;
        btn.textContent = "读取中...";
        const fetched = await fetchProductVideosSameOrigin(g.product_id, g.product_title);
        if (fetched.length) {
          g.videos = fetched;
          g.lazy_load_videos = false;
          copyModalState.expandedGroups.add(g.group_id);
          for (const v of fetched) {
            const k = String(v.key || v.aweme_id || v.share_url);
            v.key = k;
            copyModalState.videoByKey.set(k, v);
          }
          renderVideoCopyListBody();
          showToast(`已加载该商品 ${fetched.length} 条真实带货视频`);
        } else {
          btn.disabled = false;
          btn.textContent = "暂无公开视频";
          showToast("平台接口未返回该商品的关联公开带货视频", true);
        }
      };
    });

    const getPickedList = () => {
      const arr = [];
      for (const k of copyModalState.selectedKeys) {
        const v = copyModalState.videoByKey.get(k);
        if (v) arr.push(v);
      }
      return arr;
    };

    shadow.getElementById("gsActCopyLinks").onclick = async () => {
      const picked = getPickedList();
      if (!picked.length) return showToast("请先勾选至少 1 条视频", true);
      let links = picked.map((v) => v.share_url || v.video_url).filter(Boolean);
      if (links.length < picked.length) {
        showToast("正在解析罗盘加密视频原画直链...");
        const rslv = await sendPluginRpc("resolve_video_refs_live", { videos: picked });
        if (rslv && Array.isArray(rslv.links) && rslv.links.length) {
          links = rslv.links;
        }
      }
      if (!links.length) return showToast("未能解析出可复制的视频链接", true);
      await copyText(links.join("\n"));
      showToast(`已复制 ${links.length} 条视频链接到剪贴板`);
    };

    const runBatchTarget = async (targetAction, label) => {
      const picked = getPickedList();
      if (!picked.length) return showToast("请先勾选至少 1 条视频", true);
      showToast(`正在将所选 ${picked.length} 条视频${label}（保留已有任务，绝不顶掉）...`);
      const res = await sendPluginRpc("batch_selected_videos_action", {
        target: targetAction,
        videos: picked,
      });
      if (res && res.ok !== false) {
        modalWrap.classList.remove("is-open");
        showToast(`已成功将 ${picked.length} 条视频${label}`);
      } else {
        showToast(`操作失败：${(res && res.error) || "请确认主程序已启动"}`, true);
      }
    };

    shadow.getElementById("gsActSendFission").onclick = () => runBatchTarget("fission", "填入一刀不剪队列");
    shadow.getElementById("gsActSendClone").onclick = () => runBatchTarget("clone", "送入 1:1 爆款复刻");
    shadow.getElementById("gsActDownload").onclick = () => runBatchTarget("download", "加入后台无水印原片下载");
  }

  // On-demand single-product video fetch: uses passive cache + backend `bdms.js`-signed MainWorld session (never sends unsigned `IsolatedWorld` fetch!)
  async function fetchProductVideosSameOrigin(productId, productTitle) {
    const pid = String(productId || "").replace(/\D+/g, "");
    if (pid.length < 8) return [];
    try {
      const liveRes = await sendPluginRpc("fetch_product_videos_live", {
        product_id: pid,
        product_title: productTitle || "",
        recent_rank_urls: getRecentRankResourceUrls(),
      });
      if (liveRes && Array.isArray(liveRes.videos) && liveRes.videos.length) {
        return liveRes.videos;
      }
    } catch (_) {}
    if (!isExtensionEnv) return [];
    const host = location.hostname.toLowerCase();
    const out = [];
    try {
      if (host.includes("buyin.jinritemai.com")) {
        const r = await window.fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {
          method: "POST",
          credentials: "include",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            data_module: "dynamic",
            biz_id: pid,
            dynamic_params: {
              param_type: 12,
              sale_content_data_params: { content_type: "video", page_no: 1, page_size: 20, days: 30 }
            }
          })
        });
        const j = await r.json();
        const list = (j && j.data && (j.data.video_list || j.data.list || (j.data.sale_content_data && j.data.sale_content_data.list))) || [];
        for (const v of list) {
          const vid = String(v.video_id || v.aweme_id || v.item_id || "");
          if (!vid) continue;
          const tsRaw = v.publish_time || v.create_time || "";
          let pubStr = typeof tsRaw === "string" && tsRaw.includes("-") ? tsRaw.slice(0, 19) : "";
          if (!pubStr && Number(tsRaw) > 1e9) {
            const n = Number(tsRaw);
            const d = new Date(n > 1e12 ? n : n * 1000);
            const pad = (x) => String(x).padStart(2, "0");
            pubStr = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
          }
          out.push({
            key: vid,
            aweme_id: vid,
            share_url: "https://www.douyin.com/video/" + vid,
            cover_url: String(v.cover || v.cover_url || v.video_cover || ""),
            title: String(v.title || v.video_title || productTitle || "百应带货视频"),
            publish_time: pubStr,
            product_id: pid,
            product_title: productTitle || "",
          });
        }
      }
    } catch (_) {}
    return out;
  }

  // ==================== 图 2: Row-Level `[复制链接] [复制 ID] [复制标题]` + `[透视查看]` 30-Day Data Plugin ====================
  let cachedProductIndex = {};

  function injectRowStyleOnce() {
    if (document.getElementById("gs-iso-row-style")) return;
    const st = document.createElement("style");
    st.id = "gs-iso-row-style";
    st.textContent = `
      .gs-row-copy-bar {
        display: inline-flex; align-items: center; gap: 5px; margin-top: 5px; flex-wrap: wrap;
      }
      .gs-mini-copy-btn {
        border: 1px solid #CBD5E1; background: #F8FAFC; color: #475569;
        border-radius: 4px; padding: 1px 7px; font-size: 11.5px; line-height: 18px;
        cursor: pointer; transition: all 0.14s; font-weight: 500;
      }
      .gs-mini-copy-btn:hover { border-color: #3B82F6; color: #1D4ED8; background: #EFF6FF; }
      .gs-insight-trigger-btn {
        display: inline-flex; align-items: center; justify-content: center;
        margin-top: 5px; border: 1px solid #FDA4AF; background: #FFF1F2; color: #E11D48;
        border-radius: 4px; padding: 2px 10px; font-size: 12px; line-height: 20px;
        font-weight: 600; cursor: pointer; transition: all 0.14s;
      }
      .gs-insight-trigger-btn:hover { background: #FFE4E6; border-color: #F43F5E; }
      .gs-decision-card-tr td, .gs-decision-card-wrap {
        background: #FFFFFF !important;
      }
      .gs-decision-card {
        margin: 6px 10px 12px; padding: 14px 18px; background: #FAFCFF;
        border: 1px solid #E2E8F0; border-radius: 10px;
        box-shadow: 0 6px 20px rgba(15, 23, 42, 0.06); color: #0F172A;
        font-size: 12.5px; position: sticky; left: 12px;
        max-width: min(1160px, calc(100vw - 88px));
        box-sizing: border-box; text-align: left; white-space: normal;
      }
      .gs-dc-hd { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
      .gs-dc-title { font-size: 14px; font-weight: 700; color: #0F172A; }
      .gs-dc-src { font-size: 11.5px; color: #94A3B8; margin-top: 3px; }
      .gs-dc-close { border: none; background: transparent; color: #94A3B8; font-size: 18px; cursor: pointer; padding: 0 6px; }
      .gs-dc-close:hover { color: #0F172A; }
      .gs-dc-grid {
        display: grid; grid-template-columns: repeat(4, minmax(160px, 1fr)); gap: 18px;
        padding: 10px 0; border-top: 1px solid #F1F5F9; border-bottom: 1px solid #F1F5F9;
      }
      .gs-dc-col-hd { font-size: 12px; font-weight: 700; color: #64748B; margin-bottom: 7px; }
      .gs-dc-row { display: flex; align-items: baseline; gap: 10px; margin-bottom: 5px; line-height: 1.45; }
      .gs-dc-lbl { color: #94A3B8; width: 44px; flex-shrink: 0; font-size: 12px; }
      .gs-dc-val { color: #0F172A; font-weight: 700; font-variant-numeric: tabular-nums; font-size: 12.5px; }
      .gs-dc-calc-tag {
        display: inline-block; margin-left: 4px; padding: 0 4px; border-radius: 3px;
        background: #EFF6FF; border: 1px solid #BFDBFE; color: #2563EB; font-size: 10.5px; font-weight: 700;
      }
      .gs-dc-ft {
        margin-top: 10px; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
      }
      .gs-dc-note { font-size: 11.5px; color: #94A3B8; }
      .gs-dc-pills { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
      .gs-dc-pill {
        display: inline-flex; align-items: center; gap: 5px;
        padding: 2px 9px; border-radius: 5px; font-size: 11.5px; font-weight: 600;
        background: #F8FAFC; border: 1px solid #E2E8F0; color: #475569;
      }
      .gs-dc-pill.is-pink { background: #FFF1F2; border-color: #FECDD3; color: #E11D48; }
      .gs-dc-pill strong { color: #E11D48; font-weight: 800; }
      .gs-dc-vid-btn {
        border: 1px solid #93C5FD; background: #EFF6FF; color: #1D4ED8;
        border-radius: 5px; padding: 2px 10px; font-size: 11.5px; font-weight: 700; cursor: pointer;
      }
      .gs-dc-vid-btn:hover { background: #DBEAFE; }
      .gs-dc-unlock-bar {
        display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
        margin: 0 0 10px; padding: 7px 11px; border-radius: 7px;
        background: #FFFBEB; border: 1px solid #FDE68A; color: #92400E; font-size: 11.5px; line-height: 1.45;
      }
      .gs-dc-unlock-btn {
        border: 1px solid #F59E0B; background: #F59E0B; color: #FFFFFF;
        border-radius: 5px; padding: 3px 11px; font-size: 11.5px; font-weight: 700;
        cursor: pointer; flex-shrink: 0; transition: background 0.14s;
      }
      .gs-dc-unlock-btn:hover { background: #D97706; border-color: #D97706; }
    `;
    (document.head || document.documentElement).appendChild(st);
  }

  function stripPromoTitlePrefix(s) {
    return String(s || "")
      .replace(/^(?:狂欢季|双11|双12|年货节|618|好物节|官方立减|严选|品牌|旗舰|热卖|爆款)\s*/g, "")
      .replace(/\.\.\.$|…$/g, "")
      .trim();
  }

  function findRowCoverSrc(rowEl) {
    const imgs = Array.from(rowEl.querySelectorAll("img"));
    for (const im of imgs) {
      const s = im.currentSrc || im.src || "";
      if (s.startsWith("http://") || s.startsWith("https://")) return s;
    }
    const bgEls = Array.from(rowEl.querySelectorAll("[style*='background-image']"));
    for (const el of bgEls) {
      const bg = (el.style && el.style.backgroundImage) || "";
      const m = bg.match(/url\(["']?(https?:\/\/[^"')]+)["']?\)/i);
      if (m) return m[1];
    }
    return "";
  }

  function extractRowProductInfo(rowEl) {
    let pid = "";
    let url = "";
    let title = "";
    const imgSrc = findRowCoverSrc(rowEl);
    const imgUriMatch = imgSrc.match(/(tos-[a-z0-9-]+\/[A-Za-z0-9_-]{10,}|ecom-shop-material\/[A-Za-z0-9_-]{10,})/);
    const imgUri = imgUriMatch ? imgUriMatch[1] : "";

    // 1. Check anchor hrefs & data attributes (`data-row-key="3858453717552595100_1"` on Compass TOP200!)
    const anchors = Array.from(rowEl.querySelectorAll("a[href]"));
    for (const a of anchors) {
      const h = a.getAttribute("href") || "";
      const m = h.match(/(?:id|product_id|promotion_id|goods_id)=(\d{10,24})/i) || h.match(/\/detail\/(\d{10,24})/);
      if (m) {
        pid = m[1];
        url = h.startsWith("http") ? h : (location.origin + (h.startsWith("/") ? "" : "/") + h);
        break;
      }
    }
    if (!pid) {
      for (const attrName of ["data-row-key", "data-id", "data-product-id", "data-item-key"]) {
        const v = rowEl.getAttribute(attrName) || "";
        const m = v.match(/(\d{10,24})/);
        if (m) {
          pid = m[1];
          break;
        }
      }
    }
    // 2. Match against passively captured API product index by TOS image URI hash OR cleaned title!
    const titleEl = rowEl.querySelector("[class*='name-'], [class*='title-'] [class*='name'], [class*='product-title'], [class*='goods-title']");
    if (titleEl && (titleEl.innerText || "").trim().length >= 4) {
      title = stripPromoTitlePrefix(titleEl.innerText || "");
    } else {
      const textLines = (rowEl.innerText || "")
        .split(/\r?\n/)
        .map((s) => stripPromoTitlePrefix(s))
        .filter((s) => s.length >= 6 && !/^(复制链接|复制\s*ID|复制标题|加选品车|看数据|查看详情|加入追踪|找货源|透视查看|首次上榜|价格带)/.test(s));
      title = textLines[0] || "";
    }

    if (!pid && Object.keys(cachedProductIndex).length) {
      if (imgUri) {
        for (const [candId, rec] of Object.entries(cachedProductIndex)) {
          if (rec && rec.cover_uri && rec.cover_uri === imgUri) {
            pid = rec.product_id || candId;
            url = rec.product_url || url;
            title = rec.title || title;
            break;
          }
        }
      }
      if (!pid && title) {
        const cleanT = stripPromoTitlePrefix(title).slice(0, 12);
        if (cleanT.length >= 4) {
          for (const [candId, rec] of Object.entries(cachedProductIndex)) {
            if (rec && rec.title && stripPromoTitlePrefix(rec.title).includes(cleanT)) {
              pid = rec.product_id || candId;
              url = rec.product_url || url;
              title = rec.title;
              break;
            }
          }
        }
      }
    }
    if (pid && cachedProductIndex[pid]) {
      title = cachedProductIndex[pid].title || title;
      url = cachedProductIndex[pid].product_url || url;
    }
    if (pid && !url) {
      url = `https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=${pid}`;
    }
    return { id: pid, url, title, imgUri, imgSrc };
  }

  async function ensureResolvedRowInfo(rowEl) {
    const info = extractRowProductInfo(rowEl);
    if (info.id) return info;
    if (!info.title && !info.imgUri) return info;
    const r = await sendPluginRpc("resolve_row_product", { title: info.title, cover_uri: info.imgUri });
    if (r && r.product && r.product.product_id) {
      cachedProductIndex[r.product.product_id] = r.product;
      info.id = r.product.product_id;
      info.title = r.product.title || info.title;
      info.url = r.product.product_url || `https://haohuo.jinritemai.com/ecommerce/trade/detail/index.html?id=${info.id}`;
    }
    return info;
  }

  async function requestBuyinPackDetailModules(pid) {
    if (!location.hostname.toLowerCase().includes("buyin.jinritemai.com") || !pid) return [];
    const payloads = [
      { data_module: "base", biz_id: pid },
      { data_module: "sale_data", biz_id: pid, sale_data_params: { days: 30 } },
      { data_module: "crowd_data", biz_id: pid, crowd_data_params: { days: 30 } },
      { data_module: "dynamic", biz_id: pid, dynamic_params: { param_type: 1, days: 30 } },
      { data_module: "dynamic", biz_id: pid, dynamic_params: { param_type: 2, days: 30 } },
    ];
    const results = [];
    let gotCrowd = false;
    for (const bodyObj of payloads) {
      try {
        const r = await window.fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {
          method: "POST",
          credentials: "include",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(bodyObj),
        });
        const j = await r.json();
        if (j && j.data && typeof j.data === "object" && Object.keys(j.data).length > 0) {
          results.push(j.data);
          if (bodyObj.data_module === "crowd_data") gotCrowd = true;
        }
      } catch (_) {}
    }
    if (!gotCrowd) {
      try {
        const rAlt = await window.fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {
          method: "POST",
          credentials: "include",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ data_module: "crowd_data", biz_id: pid, biz_id_type: 2, product_id: pid, crowd_data_params: { days: 30 } }),
        });
        const jAlt = await rAlt.json();
        if (jAlt && jAlt.data && typeof jAlt.data === "object" && Object.keys(jAlt.data).length > 0) results.push(jAlt.data);
      } catch (_) {}
    }
    return results;
  }

  let lastBuyinCheckTs = 0;

  async function refreshOpenDecisionCards(onlyNeedsBuyin, showSyncedToast) {
    const hosts = Array.from(document.querySelectorAll(".gs-decision-host"));
    let refreshedCount = 0;
    for (const h of hosts) {
      if (typeof h.__gsRefreshCard !== "function") continue;
      if (onlyNeedsBuyin && h.dataset.gsNeedsBuyin !== "1") continue;
      if (h.dataset.gsRefreshing === "1") continue;
      refreshedCount++;
      h.__gsRefreshCard({ autoRefresh: true, showSyncedToast: Boolean(showSyncedToast && refreshedCount === 1) });
    }
    return refreshedCount;
  }

  async function checkBuyinAndRefreshIfNeeded(forceCheck) {
    const waitingHosts = document.querySelectorAll('.gs-decision-host[data-gs-needs-buyin="1"]');
    if (!waitingHosts.length) {
      if (window.__gsBuyinWaitTimer) {
        clearInterval(window.__gsBuyinWaitTimer);
        window.__gsBuyinWaitTimer = null;
      }
      return false;
    }
    const now = Date.now();
    if (!forceCheck && now - lastBuyinCheckTs < 1400) return false;
    lastBuyinCheckTs = now;
    const st = await sendPluginRpc("check_buyin_auth_status", {});
    if (st && st.buyin_authed) {
      if (window.__gsBuyinWaitTimer) {
        clearInterval(window.__gsBuyinWaitTimer);
        window.__gsBuyinWaitTimer = null;
      }
      await refreshOpenDecisionCards(true, true);
      return true;
    }
    return false;
  }

  function startBuyinAuthWatchLoop() {
    if (window.__gsBuyinWaitTimer) clearInterval(window.__gsBuyinWaitTimer);
    let ticks = 0;
    window.__gsBuyinWaitTimer = setInterval(() => {
      ticks++;
      if (ticks > 120 || !document.querySelector('.gs-decision-host[data-gs-needs-buyin="1"]')) {
        clearInterval(window.__gsBuyinWaitTimer);
        window.__gsBuyinWaitTimer = null;
        return;
      }
      checkBuyinAndRefreshIfNeeded(true);
    }, 2200);
  }

  async function renderDecisionHostCard(rowEl, hostEl, cellEl, info, opts) {
    const options = opts || {};
    if (!hostEl.isConnected || hostEl.dataset.gsRefreshing === "1") return;
    hostEl.dataset.gsRefreshing = "1";
    if (options.autoRefresh) {
      const unlockBar = cellEl.querySelector(".gs-dc-unlock-bar");
      if (unlockBar) {
        unlockBar.innerHTML = `<span style="color:#059669;font-weight:700;">检测到巨量百应已登录，正在自动跨端同步受众画像与近 30 天数据...</span>`;
      }
    } else {
      cellEl.innerHTML = `<div class="gs-decision-card"><div style="color:#64748B;">正在读取该商品「商品决策页」近 30 天带货与受众数据...</div></div>`;
    }

    try {
      // In embedded/CDP mode, backend `BrowserWorkspaceHub` performs `bdms.js`-signed MainWorld fetches across Buyin (19225) & Compass (19223) with zero risk control!
      let liveFragments = [];
      if (isExtensionEnv && info.id && location.hostname.toLowerCase().includes("buyin.jinritemai.com")) {
        liveFragments = await requestBuyinPackDetailModules(info.id);
      }

      // Scrape structured `{columnHeader -> cellText}` from `<table>` (`thead th` -> `td`) for genuine zero-fabrication display on Compass & Buyin
      const rowKv = {};
      if (rowEl && rowEl.isConnected && rowEl.tagName === "TR") {
        const tbl = rowEl.closest("table");
        const ths = tbl ? Array.from(tbl.querySelectorAll("thead th")).map((th) => (th.innerText || "").replace(/\s+/g, "").trim()) : [];
        const tds = Array.from(rowEl.children);
        tds.forEach((td, i) => {
          const hk = ths[i] || `col_${i}`;
          const val = (td.innerText || "").replace(/\s*\n\s*-\s*\n\s*/g, "-").replace(/\s+/g, " ").trim();
          if (hk && val) rowKv[hk] = val;
        });
      }
      const rowText = (rowEl && rowEl.innerText) || "";
      const priceMatch = rowText.match(/价格带\s*([¥￥][0-9.,~\-\s¥￥万]+)/);
      if (priceMatch) rowKv["价格带"] = priceMatch[1].replace(/\s+/g, "");

      const res = await sendPluginRpc("build_product_decision_card", {
        product_id: info.id,
        product_title: info.title,
        page_host: location.hostname,
        live_fragments: liveFragments,
        recent_rank_urls: getRecentRankResourceUrls(),
        row_kv: rowKv,
        row_text: rowText.slice(0, 600),
        force_buyin_refresh: Boolean(options.autoRefresh),
      });
      const card = (res && res.card) || (res && res.data) || null;
      if (!card || !Array.isArray(card.columns)) {
        cellEl.innerHTML = `<div class="gs-decision-card"><div style="color:#DC2626;">未能获取到该商品的近 30 天决策数据（请确认当前商品行已加载商品 ID 或点击「看数据」后再试）</div></div>`;
        hostEl.dataset.gsNeedsBuyin = "0";
        return;
      }

      const needsBuyin = Boolean(card.buyin_unlock_tip);
      hostEl.dataset.gsNeedsBuyin = needsBuyin ? "1" : "0";
      hostEl.dataset.gsProductId = String(info.id || "");

      cellEl.innerHTML = `
        <div class="gs-decision-card">
          <div class="gs-dc-hd">
            <div>
              <div class="gs-dc-title">${escHtml(card.title)}</div>
              <div class="gs-dc-src">${escHtml(card.source_note)}</div>
            </div>
            <button type="button" class="gs-dc-close" title="收起">×</button>
          </div>
          ${card.buyin_unlock_tip ? `
            <div class="gs-dc-unlock-bar">
              <span>${escHtml(card.buyin_unlock_tip)}</span>
              <button type="button" class="gs-dc-unlock-btn" data-open-buyin-bridge="1">登录百应同步受众画像</button>
            </div>
          ` : ""}
          <div class="gs-dc-grid">
            ${card.columns.map((col) => `
              <div>
                <div class="gs-dc-col-hd">${escHtml(col.header)}</div>
                ${(col.rows || []).map((r) => `
                  <div class="gs-dc-row">
                    <span class="gs-dc-lbl">${escHtml(r.label)}</span>
                    <span class="gs-dc-val">${escHtml(r.value)}${r.derived ? `<span class="gs-dc-calc-tag">算</span>` : ""}</span>
                  </div>
                `).join("")}
              </div>
            `).join("")}
          </div>
          <div class="gs-dc-ft">
            <div class="gs-dc-note">${escHtml(card.foot_note)}</div>
            <div class="gs-dc-pills">
              <span class="gs-dc-pill is-pink">核心指标</span>
              ${(card.badges || []).map((b) => `<span class="gs-dc-pill">${escHtml(b.prefix)} <strong>${escHtml(b.highlight)}</strong></span>`).join("")}
              ${info.id ? `<button type="button" class="gs-dc-vid-btn" data-open-prod-vids="1">提取该品带货视频</button>` : ""}
            </div>
          </div>
        </div>
      `;
      cellEl.querySelector(".gs-dc-close").onclick = () => hostEl.remove();
      const unlockBtn = cellEl.querySelector("[data-open-buyin-bridge]");
      if (unlockBtn) {
        startBuyinAuthWatchLoop();
        unlockBtn.onclick = async () => {
          unlockBtn.disabled = true;
          unlockBtn.textContent = "正在打开百应罗盘...";
          startBuyinAuthWatchLoop();
          const rOpen = await sendPluginRpc("open_buyin_for_perspective", { product_id: info.id, product_title: card.title });
          unlockBtn.disabled = false;
          unlockBtn.textContent = "登录百应同步受众画像";
          if (rOpen && rOpen.ok !== false) {
            showToast("已切换至「百应罗盘」：扫码登录后本页会自动检测状态并同步受众画像！");
          } else {
            showToast("请点击顶部标签栏「百应罗盘」扫码登录一次达人号即可自动联动透视", true);
          }
        };
      } else if (options.showSyncedToast) {
        showToast("已自动检测到巨量百应登录状态，受众画像数据已同步刷新！");
      }
      const vidBtn = cellEl.querySelector("[data-open-prod-vids]");
      if (vidBtn) {
        vidBtn.onclick = async () => {
          vidBtn.disabled = true;
          vidBtn.textContent = "读取视频中...";
          const vids = await fetchProductVideosSameOrigin(info.id, card.title);
          vidBtn.disabled = false;
          vidBtn.textContent = "提取该品带货视频";
          if (!vids.length) {
            showToast("该商品暂未查询到公开关联带货短视频", true);
            return;
          }
          ensureShadowUi();
          copyModalState.groups = [{
            group_id: info.id,
            rank: 1,
            product_id: info.id,
            product_title: card.title,
            product_cover: vids[0].cover_url || "",
            videos: vids,
          }];
          copyModalState.expandedGroups.clear();
          copyModalState.expandedGroups.add(info.id);
          copyModalState.selectedKeys.clear();
          copyModalState.videoByKey.clear();
          for (const v of vids) {
            copyModalState.videoByKey.set(v.key, v);
            copyModalState.selectedKeys.add(v.key);
          }
          shadow.getElementById("gsModalBoardTag").textContent = "• 单品带货短视频透视 · " + card.title.slice(0, 24);
          shadow.getElementById("gsModalSummaryInfo").textContent = `共提取到 ${vids.length} 条带货视频（已默认全选，可直接填入一刀不剪）`;
          renderVideoCopyListBody();
          modalWrap.classList.add("is-open");
        };
      }
    } finally {
      hostEl.dataset.gsRefreshing = "0";
    }
  }

  async function toggleRowDecisionCard(rowEl, info) {
    const nextEl = rowEl.nextElementSibling;
    if (nextEl && nextEl.classList.contains("gs-decision-host")) {
      nextEl.remove();
      return;
    }

    // Create inline expansion container right below the row (`<tr>` or `<div>`)
    const isTr = rowEl.tagName === "TR";
    const hostEl = document.createElement(isTr ? "tr" : "div");
    hostEl.className = "gs-decision-host" + (isTr ? " gs-decision-card-tr" : " gs-decision-card-wrap");
    let cellEl = hostEl;
    if (isTr) {
      cellEl = document.createElement("td");
      cellEl.colSpan = Math.max(1, rowEl.children.length || 8);
      hostEl.appendChild(cellEl);
    }
    rowEl.insertAdjacentElement("afterend", hostEl);
    hostEl.__gsRefreshCard = (opts) => renderDecisionHostCard(rowEl, hostEl, cellEl, info, opts);
    await renderDecisionHostCard(rowEl, hostEl, cellEl, info, { autoRefresh: false });
  }

  function ensureCompassDefaultVideoSubTab() {
    if (window.__gsCompassVideoTabLockedOnce) return;
    if (!location.hostname.toLowerCase().includes("compass.jinritemai.com")) return;
    if (!location.pathname.includes("/shop/chance/product-rank")) return;
    if (!location.search.includes("rank_type=5")) return;
    const targetTab = document.querySelector('.aurora-tabs-tab[data-node-key="5"]');
    if (!targetTab) return;
    window.__gsCompassVideoTabLockedOnce = true;
    if (!targetTab.classList.contains("aurora-tabs-tab-active")) {
      const clickEl = targetTab.querySelector(".aurora-tabs-tab-btn") || targetTab;
      clickEl.click();
    }
  }

  function decorateProductRows() {
    const host = location.hostname.toLowerCase();
    if (!host.includes("jinritemai.com") && !host.includes("chanmama.com")) return;
    injectRowStyleOnce();
    ensureCompassDefaultVideoSubTab();

    const rows = Array.from(document.querySelectorAll("tbody tr, tr.aurora-table-row, [class*='merch-item'], [class*='table-row'], [class*='product-item']"));
    for (const row of rows) {
      if (row.classList.contains("gs-decision-host")) continue;
      const hasBar = Boolean(row.querySelector(".gs-row-copy-bar"));
      const hasBtn = Boolean(row.querySelector(".gs-insight-trigger-btn"));
      if (hasBar && hasBtn) continue;
      if ((row.innerText || "").trim().length < 15) continue;
      // Must look like a product/ranking row (has HTTP image or CSS background-image + price/metric or action button)
      const hasCover = Boolean(findRowCoverSrc(row));
      if (!hasCover) continue;
      const txt = row.innerText || "";
      if (!/[¥￥%万]|看数据|加选品车|查看详情|找货源|价格带|排名/.test(txt)) continue;

      row.dataset.gsDecorated = "1";

      // 1. Inject `[复制链接] [复制 ID] [复制标题]` right below product title / `价格带` (matching 图1 & 图2)
      const cells = row.tagName === "TR" ? Array.from(row.children) : [];
      const infoHost =
        row.querySelector("[class*='product-info'], [class*='goods-info'], [class*='merch-info'], [class*='info-'], [class*='title-wrap']") ||
        (cells.length >= 2 ? (cells[1].querySelector("[class*='info']") || cells[1].querySelector("div") || cells[1]) : cells[0]);

      if (infoHost && !row.querySelector(".gs-row-copy-bar")) {
        const bar = document.createElement("div");
        bar.className = "gs-row-copy-bar";
        bar.innerHTML = `
          <button type="button" class="gs-mini-copy-btn" data-gs-copy="url">复制链接</button>
          <button type="button" class="gs-mini-copy-btn" data-gs-copy="id">复制 ID</button>
          <button type="button" class="gs-mini-copy-btn" data-gs-copy="title">复制标题</button>
        `;
        bar.onclick = async (e) => {
          const btn = e.target.closest("[data-gs-copy]");
          if (!btn) return;
          e.stopPropagation();
          e.preventDefault();
          const info = await ensureResolvedRowInfo(row);
          const kind = btn.dataset.gsCopy;
          if (kind === "id") {
            if (!info.id) return showToast("当前行暂未解析到商品 ID，请点「补注插件」同步接口缓存", true);
            await copyText(info.id);
            showToast(`已复制商品 ID：${info.id}`);
          } else if (kind === "url") {
            if (!info.url) return showToast("当前行暂未解析到商品链接", true);
            await copyText(info.url);
            showToast("已复制商品链接");
          } else {
            if (!info.title) return showToast("当前行暂未解析到商品标题", true);
            await copyText(info.title);
            showToast(`已复制标题：${info.title.slice(0, 22)}...`);
          }
        };
        infoHost.appendChild(bar);
      }

      // 2. Inject `[透视查看]` in the right-most operation column (especially on Buyin 选品广场 / Compass 商品榜)
      const opCell =
        (cells.length >= 3 ? cells[cells.length - 1] : null) ||
        row.querySelector("[class*='action'], [class*='operate'], [class*='operation']");
      if (opCell && !row.querySelector(".gs-insight-trigger-btn")) {
        const pBtn = document.createElement("button");
        pBtn.type = "button";
        pBtn.className = "gs-insight-trigger-btn";
        pBtn.textContent = "透视查看";
        pBtn.onclick = async (e) => {
          e.stopPropagation();
          e.preventDefault();
          const info = await ensureResolvedRowInfo(row);
          toggleRowDecisionCard(row, info);
        };
        const btnStack = opCell.querySelector("div") || opCell;
        btnStack.appendChild(pBtn);
      }
    }
  }

  function handleHostPushCommand(cmd, payload) {
    if (cmd === "set_embedded_mode") {
      window.__gsEmbeddedMode = Boolean(payload.embedded);
      ensureShadowUi();
      if (pillWrap) {
        pillWrap.classList.toggle("is-embedded-hidden", Boolean(payload.embedded));
      }
    } else if (cmd === "sync_product_index" && payload && typeof payload.products === "object") {
      cachedProductIndex = Object.assign({}, cachedProductIndex, payload.products);
      decorateProductRows();
    } else if (cmd === "open_read_current_page") {
      openVideoCopyListModal(false);
    } else if (cmd === "open_harvest_links") {
      openVideoCopyListModal(true);
    } else if (cmd === "refresh_open_decision_cards") {
      const onlyWaiting = payload && payload.only_needs_buyin !== undefined ? Boolean(payload.only_needs_buyin) : true;
      refreshOpenDecisionCards(onlyWaiting, true);
    } else if (cmd === "reinject_scan") {
      ensureShadowUi();
      decorateProductRows();
      refreshOpenDecisionCards(true, true);
      showToast("插件就绪：行内快捷复制与「透视查看」已挂载");
    }
  }

  window.__gsIsoScanRows = decorateProductRows;
  window.__gsIsoTriggerCommand = handleHostPushCommand;

  // Boot cleanly on idle without monkey-patching anything in MainWorld
  const boot = () => {
    ensureShadowUi();
    decorateProductRows();
    window.addEventListener("focus", () => { checkBuyinAndRefreshIfNeeded(false); });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") checkBuyinAndRefreshIfNeeded(false);
    });
    // Keep embedded browser clicks (`<a target="_blank">`) strictly inside the embedded viewport instead of spawning external tabbed browser windows!
    document.addEventListener(
      "click",
      (ev) => {
        if (!window.__gsEmbeddedMode || ev.defaultPrevented || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
        const a = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
        if (!a || a.hasAttribute("download")) return;
        const tgt = String(a.getAttribute("target") || "").trim().toLowerCase();
        if (tgt !== "_blank" && tgt !== "blank") return;
        const href = String(a.href || a.getAttribute("href") || "").trim();
        if (!href || !/^https?:\/\//i.test(href)) return;
        a.removeAttribute("target");
      },
      true
    );
    // Clean up any expanded `<tr class="gs-decision-host">` inside `<tbody>` BEFORE React reconciles pagination / tabs / filters
    document.addEventListener(
      "mousedown",
      (ev) => {
        const t = ev.target && ev.target.closest
          ? ev.target.closest(".aurora-tabs-tab, .aurora-pagination-item, .aurora-pagination-prev, .aurora-pagination-next, .aurora-select, [class*='pagination'], [role='tab']")
          : null;
        if (t) {
          document.querySelectorAll("tr.gs-decision-host").forEach((el) => el.remove());
        }
      },
      true
    );
    let debounceTimer = null;
    const obs = new MutationObserver(() => {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(decorateProductRows, 420);
    });
    if (document.body) {
      obs.observe(document.body, { childList: true, subtree: true });
    }
    // Sync passive product index & live app connection status when running inside external MV3 browser extension
    if (isExtensionEnv) {
      try {
        chrome.runtime.onMessage.addListener((msg, _sender, sendResp) => {
          if (msg && msg.type === "gs_ext_fetch_buyin_pack" && msg.product_id) {
            requestBuyinPackDetailModules(String(msg.product_id))
              .then((frags) => sendResp({ ok: true, fragments: frags || [] }))
              .catch(() => sendResp({ ok: false, fragments: [] }));
            return true;
          }
          if (msg && msg.type === "gs_ext_refresh_cards") {
            refreshOpenDecisionCards(true, true);
            sendResp({ ok: true });
            return false;
          }
          return false;
        });
      } catch (_) {}
      const checkExtConn = () => {
        try {
          chrome.runtime.sendMessage({ type: "gs_ext_ping" }, (res) => {
            ensureShadowUi();
            const dot = shadow && shadow.getElementById("gsConnDot");
            const lbl = shadow && shadow.getElementById("gsConnLabel");
            const ok = Boolean(res && res.ok);
            if (dot) {
              dot.style.background = ok ? "#10B981" : "#F59E0B";
              dot.title = ok ? "已同步连接瓜瓜带货大师桌面端" : "尚未检测到桌面端开启，请先打开瓜瓜带货大师";
            }
            if (lbl) lbl.textContent = ok ? "瓜瓜已连接" : "瓜瓜未连接";
          });
        } catch (_) {}
      };
      setTimeout(checkExtConn, 450);
      setInterval(checkExtConn, 8000);
      setTimeout(async () => {
        const r = await sendPluginRpc("get_cached_products", { page_url: location.href });
        if (r && r.products) {
          cachedProductIndex = Object.assign({}, cachedProductIndex, r.products);
          decorateProductRows();
        }
      }, 1200);
    }
  };

  if (document.readyState === "loading") {
    window.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
  return "iso_plugin_v54_booted";
})();
"""


# ==================== MV3 Standard Extension Bundle Builder ====================
def ensure_mv3_extension_bundle(default_port: int = 18790) -> Path:
    """Write/update a clean Manifest V3 browser extension under `D:/视频/瓜瓜带货大师/extensions/guashop-helper`
    that users can load directly into daily Edge/Chrome (`edge://extensions` -> 加载解压缩的扩展)."""
    ext_dir = (ROOT / "extensions" / "guashop-helper").resolve()
    ext_dir.mkdir(parents=True, exist_ok=True)

    logo_src = ASSETS / "brand" / "guashop_logo.png"
    if logo_src.is_file():
        shutil.copy2(logo_src, ext_dir / "icon128.png")

    manifest = {
        "manifest_version": 3,
        "name": "瓜瓜带货大师 · 选品透视与视频提取插件",
        "version": MV3_EXTENSION_VERSION,
        "description": "外部浏览器一键同步视频源直推「一刀不剪」与「1:1 爆款复刻」，支持罗盘/百应/千川/蝉妈妈/抖音/快手读取当前页与近30天透视查看。",
        "permissions": ["clipboardWrite", "storage", "tabs"],
        "host_permissions": [
            "http://127.0.0.1/*",
            "https://*.jinritemai.com/*",
            "https://*.oceanengine.com/*",
            "https://*.douyin.com/*",
            "https://*.chanmama.com/*",
            "https://*.kuaishou.com/*",
            "https://*.kwaixiaodian.com/*",
            "https://*.qq.com/*",
        ],
        "background": {
            "service_worker": "background.js",
        },
        "content_scripts": [
            {
                "matches": [
                    "https://*.jinritemai.com/*",
                    "https://*.oceanengine.com/*",
                    "https://*.douyin.com/*",
                    "https://*.chanmama.com/*",
                    "https://*.kuaishou.com/*",
                    "https://*.kwaixiaodian.com/*",
                    "https://*.qq.com/*",
                ],
                "js": ["content.js"],
                "run_at": "document_idle",
                "world": "ISOLATED",
            }
        ],
        **(
            {"icons": {"128": "icon128.png"}, "action": {"default_title": "瓜瓜带货大师数据插件", "default_icon": "icon128.png"}}
            if (ext_dir / "icon128.png").is_file()
            else {}
        ),
    }
    atomic_json(ext_dir / "manifest.json", manifest)

    port_list = []
    for p_cand in (int(default_port), 18790, 18791, 18792, 18793, 18794, 18795, 8766):
        if p_cand not in port_list:
            port_list.append(p_cand)

    bg_js = f"""// GuaShop MV3 Service Worker (Runs in chrome-extension:// origin — zero webpage CSP / PNA risk!)
const CANDIDATE_PORTS = {json.dumps(port_list)};
let activePort = {int(default_port)};

function fetchWithTimeout(url, opts = {{}}, timeoutMs = 1800) {{
  const ctrl = new AbortController();
  const tid = setTimeout(() => ctrl.abort(), timeoutMs);
  return fetch(url, {{ ...opts, signal: ctrl.signal }}).finally(() => clearTimeout(tid));
}}

async function discoverOpenPort() {{
  try {{
    const fast = await fetchWithTimeout(`http://127.0.0.1:${{activePort}}/api/ext/ping?browser=chromium_mv3`, {{ method: "GET" }}, 650);
    if (fast.ok) {{
      const j = await fast.json();
      if (j && j.ok) return {{ port: activePort, info: j }};
    }}
  }} catch (_) {{}}
  const others = CANDIDATE_PORTS.filter((p) => p !== activePort);
  if (!others.length) return null;
  try {{
    const hit = await Promise.any(
      others.map(async (p) => {{
        const r = await fetchWithTimeout(`http://127.0.0.1:${{p}}/api/ext/ping?browser=chromium_mv3`, {{ method: "GET" }}, 1100);
        if (!r.ok) throw new Error("bad_status");
        const j = await r.json();
        if (!j || !j.ok) throw new Error("not_guashop");
        return {{ port: p, info: j }};
      }})
    );
    if (hit && hit.port) {{
      activePort = hit.port;
      return hit;
    }}
  }} catch (_) {{}}
  return null;
}}

async function pingApp() {{
  const found = await discoverOpenPort();
  return found ? {{ ok: true, port: found.port, ...(found.info || {{}}) }} : {{ ok: false }};
}}

async function callAppRpc(method, args) {{
  try {{
    const resp = await fetchWithTimeout(`http://127.0.0.1:${{activePort}}/api/rpc`, {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ method, args }}),
    }}, 8000);
    if (resp.ok) {{
      const j = await resp.json();
      return j && j.ok ? (j.result || {{ ok: true }}) : (j || {{ ok: false }});
    }}
  }} catch (_) {{}}
  const found = await discoverOpenPort();
  if (found && found.port) {{
    try {{
      const resp2 = await fetchWithTimeout(`http://127.0.0.1:${{found.port}}/api/rpc`, {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ method, args }}),
      }}, 8000);
      if (resp2.ok) {{
        const j2 = await resp2.json();
        return j2 && j2.ok ? (j2.result || {{ ok: true }}) : (j2 || {{ ok: false }});
      }}
    }} catch (_) {{}}
  }}
  return {{ ok: false, error: "未连接到瓜瓜带货大师桌面端，请先打开主程序" }};
}}

async function findLoggedInBuyinTabs() {{
  try {{
    const tabs = await chrome.tabs.query({{ url: "*://buyin.jinritemai.com/*" }});
    return (tabs || []).filter((t) => {{
      const u = String((t && t.url) || "").toLowerCase();
      return t && t.id && u.includes("buyin.jinritemai.com") && !u.includes("/login") && !u.includes("/passport") && !u.includes("verifycenter");
    }});
  }} catch (_) {{
    return [];
  }}
}}

try {{
  chrome.tabs.onUpdated.addListener((_tabId, changeInfo, tab) => {{
    const u = String((changeInfo && changeInfo.url) || (tab && tab.url) || "").toLowerCase();
    if (changeInfo.status === "complete" && u.includes("buyin.jinritemai.com") && !u.includes("/login") && !u.includes("/passport")) {{
      chrome.tabs.query({{ url: ["*://compass.jinritemai.com/*", "*://*.chanmama.com/*"] }}, (otherTabs) => {{
        for (const ot of otherTabs || []) {{
          if (ot && ot.id) {{
            try {{ chrome.tabs.sendMessage(ot.id, {{ type: "gs_ext_refresh_cards" }}, () => void chrome.runtime.lastError); }} catch (_) {{}}
          }}
        }}
      }});
    }}
  }});
}} catch (_) {{}}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {{
  if (!msg) return false;
  if (msg.type === "gs_ext_ping") {{
    pingApp().then((res) => sendResponse(res)).catch(() => sendResponse({{ ok: false }}));
    return true;
  }}
  if (msg.type !== "gs_ext_rpc") return false;
  (async () => {{
    const action = String(msg.action || "");
    const payload = Object.assign({{}}, msg.payload || {{}});
    if (action === "open_buyin_for_perspective") {{
      const existing = await chrome.tabs.query({{ url: "*://buyin.jinritemai.com/*" }}).catch(() => []);
      if (existing && existing.length && existing[0].id) {{
        await chrome.tabs.update(existing[0].id, {{ active: true }}).catch(() => {{}});
      }} else {{
        await chrome.tabs.create({{ url: "https://buyin.jinritemai.com/mpa/account/login?type=24", active: true }}).catch(() => {{}});
      }}
      sendResponse({{ ok: true }});
      return;
    }}
    if (action === "check_buyin_auth_status") {{
      const bTabs = await findLoggedInBuyinTabs();
      if (bTabs.length > 0) {{
        sendResponse({{ ok: true, buyin_authed: true }});
        return;
      }}
    }}
    if (action === "build_product_decision_card" && payload.product_id && (!Array.isArray(payload.live_fragments) || !payload.live_fragments.length)) {{
      const bTabs = await findLoggedInBuyinTabs();
      if (bTabs.length > 0) {{
        payload.ext_buyin_authed = true;
        const frags = await new Promise((resolve) => {{
          try {{
            chrome.tabs.sendMessage(bTabs[0].id, {{ type: "gs_ext_fetch_buyin_pack", product_id: payload.product_id }}, (r) => {{
              void chrome.runtime.lastError;
              resolve((r && Array.isArray(r.fragments)) ? r.fragments : []);
            }});
          }} catch (_) {{
            resolve([]);
          }}
        }});
        if (frags.length) payload.live_fragments = frags;
      }}
    }}
    const res = await callAppRpc("radar_plugin_action", {{
      plugin_action: action,
      payload,
      source: "mv3_extension",
    }});
    sendResponse(res);
  }})().catch((err) => sendResponse({{ ok: false, error: String(err) }}));
  return true;
}});
"""
    (ext_dir / "background.js").write_text(bg_js, encoding="utf-8")
    (ext_dir / "content.js").write_text(ISOLATED_PLUGIN_JS, encoding="utf-8")
    readme_txt = (
        "【瓜瓜带货大师 · 外置浏览器浏览器同步插件（Manifest V3）安装说明】\n"
        "1. 打开日常使用的 Microsoft Edge 或 Google Chrome 浏览器；\n"
        "2. Edge 地址栏输入 edge://extensions （Chrome 输入 chrome://extensions）并回车；\n"
        "3. 打开右上角/左侧的「开发人员模式（Developer mode）」开关；\n"
        "4. 点击「加载解压缩的扩展（Load unpacked）」，选择当前文件夹：\n"
        f"   {ext_dir}\n"
        "5. 安装后在外部浏览器打开 抖音 / 电商罗盘 / 巨量百应 / 巨量千川 / 蝉妈妈 / 快手：\n"
        "   - 观看任意视频时，点击右下角「当前视频送一刀不剪」或「当前视频送1:1复刻」，即刻将原画视频源同步送入主程序对应工作台；\n"
        "   - 浏览榜单/搜索列表时，点击「读取本页列表」即可自由勾选多条视频一键送入一刀不剪或 1:1 爆款复刻；\n"
        "   - 商品行自动带「复制链接 / 复制ID / 复制标题」与「透视查看（近30天商品决策页四栏画像）」。\n"
    )
    (ext_dir / "安装说明.txt").write_text(readme_txt, encoding="utf-8")
    return ext_dir


# ==================== Persistent Passive CDP Session & Workspace Hub ====================
class PersistentCdpTabSession:
    """Zero-MainWorld-intrusion persistent CDP session for one browser tab."""

    def __init__(
        self,
        tab_id: str,
        ws_url: str,
        initial_url: str,
        on_api_payload: Callable[[str, str, str, dict[str, Any]], None],
        on_iso_rpc: Callable[[str, dict[str, Any]], dict[str, Any]],
        is_embedded_fn: Callable[[], bool],
        cdp_port: int = 0,
        on_main_navigated: Callable[["PersistentCdpTabSession", str], None] | None = None,
        on_popup_target: Callable[["PersistentCdpTabSession", dict[str, Any]], None] | None = None,
        on_load_fired: Callable[["PersistentCdpTabSession"], None] | None = None,
    ) -> None:
        self.tab_id = tab_id
        self.ws_url = ws_url
        self.current_url = initial_url
        self.cdp_port = int(cdp_port or 0)
        self._on_api_payload = on_api_payload
        self._on_iso_rpc = on_iso_rpc
        self._is_embedded_fn = is_embedded_fn
        self._on_main_navigated = on_main_navigated
        self._on_popup_target = on_popup_target
        self._on_load_fired = on_load_fired
        self._login_baseline_cookies: dict[str, str] | None = None
        self._post_qr_cookie_sig: str = ""
        self._post_qr_cookie_ts: float = 0.0
        self._auto_dash_jumped_sig: str = ""
        self._last_rescue_ts: float = 0.0

        self._sock: socket.socket | None = None
        self._rx_buf = bytearray()
        self._send_lock = threading.Lock()
        self._msg_id = 0
        self._pending: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._tracked_requests: dict[str, str] = {}
        self._main_frame_id = ""
        self._iso_ctx_id: int | None = None
        self.alive = False

    def connect(self) -> bool:
        try:
            parsed = urllib.parse.urlparse(self.ws_url)
            host = parsed.hostname or "127.0.0.1"
            port = parsed.port or 9222
            resource = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
            raw_sock = socket.create_connection((host, port), timeout=3.5)
            sock: socket.socket = raw_sock
            if parsed.scheme == "wss":
                sock = ssl.create_default_context().wrap_socket(raw_sock, server_hostname=host)
            sec_key = base64.b64encode(os.urandom(16)).decode("ascii")
            hs = (
                f"GET {resource} HTTP/1.1\r\nHost: {host}:{port}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {sec_key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode("ascii")
            sock.sendall(hs)
            while b"\r\n\r\n" not in self._rx_buf:
                chunk = sock.recv(8192)
                if not chunk:
                    raise ConnectionError("Empty CDP handshake")
                self._rx_buf.extend(chunk)
            sep = self._rx_buf.index(b"\r\n\r\n")
            hdr = bytes(self._rx_buf[:sep]).decode("latin-1", errors="replace")
            del self._rx_buf[: sep + 4]
            if " 101 " not in hdr:
                raise ConnectionError(f"CDP handshake rejected: {hdr[:60]}")
            sock.settimeout(None)
            self._sock = sock
            self.alive = True
            threading.Thread(target=self._reader_loop, daemon=True, name=f"gs-cdp-rx-{self.tab_id[:6]}").start()

            # Enable ONLY Page, passive Network, and Target discovery (NEVER Runtime.enable!)
            self.call("Page.enable", {}, timeout=3.0)
            self.call("Network.enable", {"maxPostDataSize": 65536}, timeout=3.0)
            self.call("Target.setDiscoverTargets", {"discover": True}, timeout=2.0)
            # Prevent Chromium 60s Intensive Background Timer Throttling when tab is occluded or hidden (`SW_HIDE`) during cross-tab Buyin<->Compass perspective!
            self.call("Page.setWebLifecycleState", {"state": "active"}, timeout=2.0)
            self.call("Emulation.setFocusEmulationEnabled", {"enabled": True}, timeout=2.0)
            ft = self.call("Page.getFrameTree", {}, timeout=3.0)
            self._main_frame_id = str((((ft.get("result") or {}).get("frameTree") or {}).get("frame") or {}).get("id") or "")

            emb_prefix = f"window.__gsEmbeddedMode = {'true' if self._is_embedded_fn() else 'false'};\n"
            self.call(
                "Page.addScriptToEvaluateOnNewDocument",
                {"worldName": ISOLATED_WORLD_NAME, "source": emb_prefix + ISOLATED_PLUGIN_JS},
                timeout=3.5,
            )
            self.ensure_isolated_plugin_injected()
            return True
        except Exception:
            self.close()
            return False

    def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 4.0) -> dict[str, Any]:
        if not self.alive or self._sock is None:
            return {}
        ev = threading.Event()
        box: dict[str, Any] = {}
        with self._send_lock:
            self._msg_id += 1
            cid = self._msg_id
            self._pending[cid] = (ev, box)
            try:
                payload = json.dumps({"id": cid, "method": method, "params": params or {}}).encode("utf-8")
                _ws_send_masked_frame(self._sock, 0x1, payload)
            except Exception:
                self._pending.pop(cid, None)
                self.close()
                return {}
        ev.wait(timeout)
        self._pending.pop(cid, None)
        return box.get("res", {})

    def _reader_loop(self) -> None:
        while self.alive and self._sock is not None:
            try:
                raw = _ws_read_message(self._sock, self._rx_buf)
                msg = json.loads(raw)
            except Exception:
                break
            if "id" in msg:
                ev_box = self._pending.get(msg["id"])
                if ev_box is not None:
                    ev_box[1]["res"] = msg
                    ev_box[0].set()
                continue

            method = str(msg.get("method") or "")
            params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
            if method == "Page.frameNavigated":
                fr = params.get("frame") if isinstance(params.get("frame"), dict) else {}
                if not fr.get("parentId"):
                    self._main_frame_id = str(fr.get("id") or self._main_frame_id)
                    self.current_url = str(fr.get("url") or self.current_url)
                    self._iso_ctx_id = None
                    if self._on_main_navigated is not None:
                        threading.Thread(
                            target=self._on_main_navigated,
                            args=(self, self.current_url),
                            daemon=True,
                        ).start()
                    threading.Thread(target=self._delayed_reinject_after_nav, daemon=True).start()
            elif method == "Page.navigatedWithinDocument":
                fr_id = str(params.get("frameId") or "")
                nav_u = str(params.get("url") or "")
                if nav_u and (not self._main_frame_id or fr_id == self._main_frame_id):
                    self.current_url = nav_u
                    if self._on_main_navigated is not None:
                        threading.Thread(
                            target=self._on_main_navigated,
                            args=(self, self.current_url),
                            daemon=True,
                        ).start()
            elif method == "Page.loadEventFired":
                threading.Thread(target=self.ensure_isolated_plugin_injected, daemon=True).start()
                if self._on_load_fired is not None:
                    threading.Thread(target=self._on_load_fired, args=(self,), daemon=True).start()
            elif method in ("Target.targetCreated", "Target.targetInfoChanged"):
                t_info = params.get("targetInfo") if isinstance(params.get("targetInfo"), dict) else {}
                if t_info and self._on_popup_target is not None:
                    threading.Thread(target=self._on_popup_target, args=(self, dict(t_info)), daemon=True).start()
            elif method == "Network.responseReceived":
                req_id = str(params.get("requestId") or "")
                resp = params.get("response") if isinstance(params.get("response"), dict) else {}
                r_url = str(resp.get("url") or "")
                mime = str(resp.get("mimeType") or "").lower()
                if (
                    req_id
                    and r_url.startswith(("http://", "https://"))
                    and not NOISE_API_URL_RE.search(r_url)
                    and (PASSIVE_API_URL_RE.search(r_url) or "json" in mime)
                ):
                    if PASSIVE_API_URL_RE.search(r_url):
                        self._tracked_requests[req_id] = r_url
                        if len(self._tracked_requests) > 300:
                            # Evict oldest
                            oldest_k = next(iter(self._tracked_requests))
                            self._tracked_requests.pop(oldest_k, None)
            elif method == "Network.loadingFinished":
                req_id = str(params.get("requestId") or "")
                r_url = self._tracked_requests.pop(req_id, "")
                if r_url:
                    threading.Thread(
                        target=self._pull_response_body,
                        args=(req_id, r_url),
                        daemon=True,
                    ).start()
        self.close()

    def _pull_response_body(self, req_id: str, r_url: str) -> None:
        try:
            res = self.call("Network.getResponseBody", {"requestId": req_id}, timeout=4.0)
            r_obj = res.get("result") if isinstance(res.get("result"), dict) else {}
            body_str = str(r_obj.get("body") or "")
            if not body_str:
                return
            if r_obj.get("base64Encoded"):
                body_str = base64.b64decode(body_str).decode("utf-8", errors="replace")
            body_str = body_str.strip()
            if not (body_str.startswith("{") or body_str.startswith("[")):
                return
            parsed = json.loads(body_str)
            if isinstance(parsed, dict):
                self._on_api_payload(self.tab_id, self.current_url, r_url, parsed)
        except Exception:
            pass

    def _get_iso_context_id(self) -> int | None:
        if not self.alive:
            return None
        if self._iso_ctx_id is not None:
            return self._iso_ctx_id
        if not self._main_frame_id:
            ft = self.call("Page.getFrameTree", {}, timeout=2.5)
            self._main_frame_id = str((((ft.get("result") or {}).get("frameTree") or {}).get("frame") or {}).get("id") or "")
        if not self._main_frame_id:
            return None
        iso = self.call(
            "Page.createIsolatedWorld",
            {"frameId": self._main_frame_id, "worldName": ISOLATED_WORLD_NAME, "grantUniveralAccess": False},
            timeout=2.5,
        )
        cid = (iso.get("result") or {}).get("executionContextId")
        if isinstance(cid, int):
            self._iso_ctx_id = cid
            return cid
        return None

    def eval_in_isolated_world(self, expression: str, timeout: float = 3.5) -> Any:
        cid = self._get_iso_context_id()
        if cid is None:
            return None
        res = self.call(
            "Runtime.evaluate",
            {"contextId": cid, "expression": expression, "returnByValue": True, "silent": True, "awaitPromise": False},
            timeout=timeout,
        )
        if "error" in res:
            # Context invalidated after navigation -> recreate once
            self._iso_ctx_id = None
            cid = self._get_iso_context_id()
            if cid is None:
                return None
            res = self.call(
                "Runtime.evaluate",
                {"contextId": cid, "expression": expression, "returnByValue": True, "silent": True},
                timeout=timeout,
            )
        return ((res.get("result") or {}).get("result") or {}).get("value")

    def eval_in_main_world_signed(self, expression: str, timeout: float = 6.5) -> Any:
        """Execute a one-shot, zero-mutation async expression in MainWorld WITHOUT ever calling `Runtime.enable`.
        Calls ByteDance's own untouched `bdms.js`-wrapped `window.fetch` so `msToken` + `a_bogus` are natively signed with zero risk control."""
        if not self.alive:
            return None
        # Ensure occluded/background tab timers (`bdms.js` micro-timers) are awake (< 1ms)
        self.call("Page.setWebLifecycleState", {"state": "active"}, timeout=1.5)
        self.call("Emulation.setFocusEmulationEnabled", {"enabled": True}, timeout=1.5)
        res = self.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "silent": True,
                "awaitPromise": True,
            },
            timeout=timeout,
        )
        return ((res.get("result") or {}).get("result") or {}).get("value")

    def _delayed_reinject_after_nav(self) -> None:
        time.sleep(0.35)
        self.ensure_isolated_plugin_injected()

    def ensure_isolated_plugin_injected(self) -> bool:
        if not self.alive:
            return False
        low_u = self.current_url.lower()
        if not low_u.startswith(("http://", "https://")):
            return False
        emb_js = f"window.__gsEmbeddedMode = {'true' if self._is_embedded_fn() else 'false'};\n"
        out = self.eval_in_isolated_world(emb_js + ISOLATED_PLUGIN_JS, timeout=4.0)
        return bool(out)

    def push_command_to_plugin(self, cmd: str, payload: dict[str, Any] | None = None) -> bool:
        if not self.alive:
            return False
        self.ensure_isolated_plugin_injected()
        msg = json.dumps({"push_command": cmd, "payload": payload or {}}, ensure_ascii=False)
        self.eval_in_isolated_world(f"window.__gsIsoDeliver && window.__gsIsoDeliver({msg})", timeout=3.0)
        return True

    def poll_isolated_outbox(self) -> None:
        if not self.alive:
            return
        raw = self.eval_in_isolated_world(
            "window.__gsIsoPluginV57Ready ? (window.__gsIsoDrain ? window.__gsIsoDrain() : '') : '__NEED_INJECT__'",
            timeout=1.5,
        )
        if raw == "__NEED_INJECT__":
            self.ensure_isolated_plugin_injected()
            return
        if not raw or not isinstance(raw, str):
            return
        try:
            reqs = json.loads(raw)
        except Exception:
            return
        if not isinstance(reqs, list):
            return
        for item in reqs:
            if not isinstance(item, dict):
                continue
            req_id = str(item.get("reqId") or "")
            action = str(item.get("action") or "")
            pl = item.get("payload") if isinstance(item.get("payload"), dict) else {}
            threading.Thread(
                target=self._handle_single_iso_rpc,
                args=(req_id, action, pl),
                daemon=True,
            ).start()

    def _handle_single_iso_rpc(self, req_id: str, action: str, payload: dict[str, Any]) -> None:
        try:
            res = self._on_iso_rpc(action, {"tab_id": self.tab_id, **payload})
        except Exception as exc:
            res = {"ok": False, "error": str(exc)}
        reply = json.dumps({"reqId": req_id, **(res if isinstance(res, dict) else {"ok": True})}, ensure_ascii=False)
        self.eval_in_isolated_world(f"window.__gsIsoDeliver && window.__gsIsoDeliver({reply})", timeout=3.0)

    def close(self) -> None:
        self.alive = False
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None


class BrowserWorkspaceHub:
    """Central manager for Zero-Risk-Control passive API caches, MV3 extension bundle, and 图1/图2 data actions."""

    def __init__(self, radar_hub: Any) -> None:
        self.radar_hub = radar_hub
        self._lock = threading.RLock()
        self._sessions: dict[str, PersistentCdpTabSession] = {}
        # Per-tab and per-host passive caches (never pushed into radar-items.json automatically!)
        self._tab_groups: dict[str, list[dict[str, Any]]] = {}
        self._host_groups: dict[str, list[dict[str, Any]]] = {}
        self._products: dict[str, dict[str, Any]] = {}
        self._product_videos: dict[str, list[dict[str, Any]]] = {}
        self._decision_fragments: dict[str, dict[str, Any]] = {}
        self._resolved_video_refs: dict[str, str] = {}
        self._embedded_mode: bool = True
        self._daemon_started: bool = False
        self._primary_tab_ids: set[str] = set()
        self._platform_tab_ids: dict[str, str] = {}
        self._known_popup_openers: dict[str, str] = {}
        self._absorbed_popup_targets: set[str] = set()
        self._last_buyin_broadcast_ts: float = 0.0
        self.extension_dir = ensure_mv3_extension_bundle()

    BUYIN_DASH_URL = "https://buyin.jinritemai.com/dashboard/merch-picking-library"
    BUYIN_LOGIN_CLEAN_URL = "https://buyin.jinritemai.com/mpa/account/login?type=24"
    _BUYIN_STRICT_COOKIE_NAMES = frozenset({"BUYIN_SASID", "ucas_c0_buyin", "ecom_us_lt_buyin", "passport_auth_status_daren"})
    _BUYIN_SSO_COOKIE_NAMES = frozenset({"SASID", "sessionid", "sessionid_ss", "sid_tt", "sid_guard"})
    _OAUTH_POPUP_MARKERS = ("open.weixin.qq.com", "graph.qq.com", "/oauth2/", "/qrconnect", "api.weibo.com/oauth2")

    def register_primary_tab_id(self, tab_id: str, platform_id: str = "") -> None:
        tid = str(tab_id or "").strip()
        pid = str(platform_id or "").strip()
        if tid:
            with self._lock:
                if tid not in self._known_popup_openers and tid not in self._absorbed_popup_targets:
                    self._primary_tab_ids.add(tid)
                    if pid:
                        self._platform_tab_ids[pid] = tid

    def _read_buyin_auth_cookies(self, sess: PersistentCdpTabSession) -> dict[str, str]:
        if not sess.alive:
            return {}
        res = sess.call(
            "Network.getCookies",
            {"urls": ["https://buyin.jinritemai.com/", "https://buyin-daren-sso.jinritemai.com/", "https://sso.jinritemai.com/"]},
            timeout=2.0,
        )
        cookies = ((res.get("result") or {}).get("cookies")) or []
        watched = self._BUYIN_STRICT_COOKIE_NAMES | self._BUYIN_SSO_COOKIE_NAMES
        out: dict[str, str] = {}
        for c in cookies:
            if not isinstance(c, dict):
                continue
            nm = str(c.get("name") or "").strip()
            val = str(c.get("value") or "").strip()
            dom = str(c.get("domain") or "").strip().lower()
            if nm in watched and val:
                out[f"{dom}:{nm}"] = val
        return out

    def has_live_buyin_auth_cookies(self, sess: PersistentCdpTabSession | None = None) -> bool:
        target_sess = sess or self.find_active_session(platform_id="buyin")
        if target_sess is None or not target_sess.alive:
            return False
        cmap = self._read_buyin_auth_cookies(target_sess)
        return any(k.split(":", 1)[-1] in self._BUYIN_STRICT_COOKIE_NAMES for k in cmap)

    def is_buyin_authenticated(self) -> bool:
        return self.find_authenticated_session("buyin.jinritemai.com") is not None

    def broadcast_buyin_auth_ready(self) -> int:
        """Push live `refresh_open_decision_cards` to all open non-Buyin tabs (e.g. `抖音罗盘` / `蝉妈妈`)
        so any expanded `透视查看` card waiting on Buyin login immediately replaces the yellow lock bar with live 30d data."""
        self._last_buyin_broadcast_ts = time.monotonic()
        with self._lock:
            sessions = [s for s in self._sessions.values() if s.alive]
        pushed = 0
        for s in sessions:
            if s.cdp_port in (19225, 19226) or "buyin.jinritemai.com" in str(s.current_url or "").lower():
                continue
            try:
                if s.push_command_to_plugin("refresh_open_decision_cards", {"buyin_authed": True, "only_needs_buyin": True}):
                    pushed += 1
            except Exception:
                pass
        if callable(self.radar_hub.emit_event):
            try:
                self.radar_hub.emit_event({"type": "buyin_auth_status_changed", "data": {"buyin_authed": True, "refreshed_tabs": pushed}})
            except Exception:
                pass
        return pushed

    def _mark_buyin_authed(self, authed: bool) -> None:
        cur_st = self.radar_hub.store.read("embed-auth-state", default={})
        st_dict = dict(cur_st) if isinstance(cur_st, dict) else {}
        prev_authed = bool(st_dict.get("buyin_authed"))
        changed = prev_authed != bool(authed)
        if changed:
            st_dict["buyin_authed"] = bool(authed)
            self.radar_hub.store.write("embed-auth-state", st_dict)
        if authed and (changed or (time.monotonic() - self._last_buyin_broadcast_ts) >= 2.5):
            self._last_buyin_broadcast_ts = time.monotonic()
            threading.Thread(target=self.broadcast_buyin_auth_ready, daemon=True).start()

    def _on_tab_load_fired(self, sess: PersistentCdpTabSession) -> None:
        if sess.cdp_port not in (19225, 19226):
            return
        low_u = str(sess.current_url or "").lower()
        if "/account/login" in low_u and sess._login_baseline_cookies is None:
            # Snapshot cookies right after login/logout page finishes loading so any newly-set QR login cookie is detected unambiguously
            sess._login_baseline_cookies = self._read_buyin_auth_cookies(sess)
            sess._post_qr_cookie_sig = ""
            sess._post_qr_cookie_ts = 0.0

    def _on_popup_target_event(self, sess: PersistentCdpTabSession, t_info: dict[str, Any]) -> None:
        """Absorb `window.open` / `target='_blank'` / post-QR login new-tab popups directly into the embedded browser viewport
        so Edge `--app` NEVER spawns external tabbed browser windows!"""
        if not self._embedded_mode or not sess.alive:
            return
        if str(t_info.get("type") or "") != "page":
            return
        popup_tid = str(t_info.get("targetId") or "").strip()
        if not popup_tid or popup_tid == sess.tab_id:
            return
        opener_id = str(t_info.get("openerId") or "").strip()
        with self._lock:
            if not opener_id:
                opener_id = self._known_popup_openers.get(popup_tid, "")
            if sess.tab_id not in self._primary_tab_ids:
                return
            if popup_tid in self._absorbed_popup_targets:
                return
            is_child_popup = opener_id == sess.tab_id
            is_buyin_second_win = (
                (sess.cdp_port in (19225, 19226))
                and (popup_tid not in self._primary_tab_ids)
                and ("/account/login" in str(sess.current_url or "").lower())
            )
            if not (is_child_popup or is_buyin_second_win):
                return
            # Record popup ancestry immediately (even while initial URL is still `about:blank`) so `attach_now` NEVER promotes it to a primary tab!
            self._known_popup_openers[popup_tid] = opener_id or sess.tab_id
            self._primary_tab_ids.discard(popup_tid)
            if len(self._known_popup_openers) > 256:
                oldest_p = next(iter(self._known_popup_openers))
                self._known_popup_openers.pop(oldest_p, None)
        popup_url = str(t_info.get("url") or "").strip()
        if not popup_url.startswith(("http://", "https://")):
            return
        low_pu = popup_url.lower()
        if any(m in low_pu for m in self._OAUTH_POPUP_MARKERS):
            return
        with self._lock:
            if popup_tid in self._absorbed_popup_targets:
                return
            self._absorbed_popup_targets.add(popup_tid)
            if len(self._absorbed_popup_targets) > 256:
                self._absorbed_popup_targets.clear()
                self._absorbed_popup_targets.add(popup_tid)

        dest_url = popup_url
        if sess.cdp_port in (19225, 19226) and "buyin.jinritemai.com/dashboard" in low_pu:
            self._mark_buyin_authed(True)
            if low_pu.rstrip("/") == "https://buyin.jinritemai.com/dashboard":
                dest_url = self.BUYIN_DASH_URL
        try:
            sess.call("Target.closeTarget", {"targetId": popup_tid}, timeout=2.0)
        except Exception:
            pass
        try:
            sess.call("Page.navigate", {"url": dest_url}, timeout=3.5)
        except Exception:
            pass

    def _poll_buyin_post_qr_transition(self, sess: PersistentCdpTabSession) -> None:
        """If Buyin QR scan completes and sets fresh session cookies while `/mpa/account/login?log_out=1&type=24` stays on the QR page,
        transition smoothly into `选品广场` (`BUYIN_DASH_URL`) inside the embedded viewport."""
        if sess.cdp_port not in (19225, 19226) or not sess.alive:
            return
        low_u = str(sess.current_url or "").lower()
        if "/account/login" not in low_u:
            return
        if sess._login_baseline_cookies is None:
            sess._login_baseline_cookies = self._read_buyin_auth_cookies(sess)
            return
        cur_ck = self._read_buyin_auth_cookies(sess)
        if not cur_ck:
            return
        base_ck = sess._login_baseline_cookies or {}
        changed_auth = {
            k: v
            for k, v in cur_ck.items()
            if base_ck.get(k) != v
        }
        # Also detect strict creator cookies (`BUYIN_SASID` / `ucas_c0_buyin` / `passport_auth_status_daren`) even if user scanned QR before CDP attached;
        # `_auto_dash_jumped_sig` guarantees at most 1 attempt per unique cookie hash so stale cookies can never loop!
        has_any_strict_cookie = any(
            k.split(":", 1)[-1] in self._BUYIN_STRICT_COOKIE_NAMES for k in cur_ck
        )
        if not changed_auth and not has_any_strict_cookie:
            return
        sig_src = changed_auth if changed_auth else cur_ck
        sig = hashlib.sha1(json.dumps(sig_src, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        if sig == sess._auto_dash_jumped_sig:
            return
        now_m = time.monotonic()
        if sess._post_qr_cookie_sig != sig:
            sess._post_qr_cookie_sig = sig
            sess._post_qr_cookie_ts = now_m
            return
        # Allow 1.5s for Buyin's own router to redirect naturally; if still stuck on `/account/login`, jump directly inside embedded browser!
        if (now_m - sess._post_qr_cookie_ts) >= 1.5 and "/account/login" in str(sess.current_url or "").lower():
            sess._auto_dash_jumped_sig = sig
            self._mark_buyin_authed(True)
            sess.call("Page.navigate", {"url": self.BUYIN_DASH_URL}, timeout=3.5)

    def _on_tab_main_navigated(self, sess: PersistentCdpTabSession, new_url: str) -> None:
        """Persist Buyin authenticated state once `/dashboard` is reached, clear stale board groups on route change,
        and rescue Buyin ONLY when unauthenticated `douyinec.com` marketing page appears (NEVER re-trigger `?log_out=1` mid-login!)."""
        low_u = str(new_url or "").lower()
        try:
            new_path = urllib.parse.urlparse(new_url).path
            old_path = getattr(sess, "_last_nav_path", "")
            if old_path and new_path and new_path != old_path:
                with self._lock:
                    self._tab_groups.pop(sess.tab_id, None)
            sess._last_nav_path = new_path
        except Exception:
            pass
        try:
            if "/account/login" not in low_u:
                sess._login_baseline_cookies = None
                sess._post_qr_cookie_sig = ""
                sess._post_qr_cookie_ts = 0.0
            if "buyin.jinritemai.com/dashboard" in low_u or (
                "buyin.jinritemai.com" in low_u
                and not any(m in low_u for m in ("/login", "/account/login", "/passport", "verifycenter", "douyinec.com"))
            ):
                self._mark_buyin_authed(True)
            elif sess.cdp_port in (19225, 19226) and "douyinec.com" in low_u:
                now_m = time.monotonic()
                if (now_m - sess._last_rescue_ts) >= 3.5:
                    sess._last_rescue_ts = now_m
                    if self.has_live_buyin_auth_cookies(sess):
                        self._mark_buyin_authed(True)
                        sess.call("Page.navigate", {"url": self.BUYIN_DASH_URL}, timeout=3.5)
                    else:
                        self._mark_buyin_authed(False)
                        sess.call("Page.navigate", {"url": self.BUYIN_LOGIN_CLEAN_URL}, timeout=3.5)
            elif (
                sess.cdp_port in (19225, 19226)
                and "buyin.jinritemai.com/mpa/account/login" in low_u
                and "type=24" not in low_u
                and not any(tok in low_u for tok in ("ticket=", "code=", "token=", "state=", "sso"))
            ):
                # Expired `/dashboard` session bounced to MCN login without `type=24` -> switch to Daren QR `type=24` WITHOUT `log_out=1`!
                now_m = time.monotonic()
                if (now_m - sess._last_rescue_ts) >= 4.0:
                    sess._last_rescue_ts = now_m
                    self._mark_buyin_authed(False)
                    sess.call("Page.navigate", {"url": self.BUYIN_LOGIN_CLEAN_URL}, timeout=3.5)
        except Exception:
            pass

    def set_embedded_mode(self, embedded: bool) -> None:
        self._embedded_mode = bool(embedded)
        with self._lock:
            sessions = list(self._sessions.values())
        for s in sessions:
            if s.alive:
                s.push_command_to_plugin("set_embedded_mode", {"embedded": self._embedded_mode})

    def attach_now(self, bypass_closed_memo: bool = False) -> int:
        """Immediately discover and attach passive `Network.enable` sessions to any open CDP tabs (< 100ms, zero Page-1 miss)."""
        from .radar_uncut_hub import BROWSER_CDP_PORTS, _OVERLAY_TARGET_DOMAINS

        attached = 0
        for port in set(BROWSER_CDP_PORTS.values()):
            probe = self.radar_hub.probe_local_cdp(
                f"http://127.0.0.1:{port}",
                timeout=0.5,
                bypass_closed_memo=bypass_closed_memo,
            )
            if not probe.get("connected"):
                continue
            port_tabs = probe.get("tabs") or []
            # Query live `Target.getTargets` from any existing session on this port because HTTP `/json/list` omits `openerId`!
            live_openers: dict[str, str] = {}
            with self._lock:
                any_port_sess = next((s for s in self._sessions.values() if s.alive and s.cdp_port == port), None)
            if any_port_sess is not None:
                try:
                    tg_res = any_port_sess.call("Target.getTargets", {}, timeout=1.2)
                    for ti in (((tg_res.get("result") or {}).get("targetInfos")) or []):
                        if isinstance(ti, dict) and ti.get("targetId") and ti.get("openerId"):
                            live_openers[str(ti["targetId"])] = str(ti["openerId"])
                except Exception:
                    pass
            for t in port_tabs:
                tid = str(t.get("id") or "")
                t_url = str(t.get("url") or "")
                ws_u = str(t.get("ws_url") or "")
                if not tid or not ws_u:
                    continue
                low_u = t_url.lower()
                if low_u.endswith("/sw.js") or not any(d in low_u for d in _OVERLAY_TARGET_DOMAINS):
                    continue
                with self._lock:
                    opener_id = str(t.get("openerId") or live_openers.get(tid) or self._known_popup_openers.get(tid) or "").strip()
                    if opener_id:
                        self._known_popup_openers[tid] = opener_id
                        self._primary_tab_ids.discard(tid)
                    existing = self._sessions.get(tid)
                    is_known_primary = tid in self._primary_tab_ids
                    is_absorbed = tid in self._absorbed_popup_targets
                    primary_on_port = next(
                        (s for s in self._sessions.values() if s.alive and s.cdp_port == port and s.tab_id in self._primary_tab_ids),
                        None,
                    )
                    opener_sess = self._sessions.get(opener_id) if opener_id else None
                if is_absorbed:
                    continue
                if self._embedded_mode and not is_known_primary:
                    host_primary = opener_sess if (opener_sess is not None and opener_sess.alive) else (
                        primary_on_port if (port in (19225, 19226) and primary_on_port is not None and "/account/login" in primary_on_port.current_url.lower()) else None
                    )
                    if host_primary is not None and host_primary.tab_id != tid:
                        self._on_popup_target_event(
                            host_primary,
                            {"type": "page", "targetId": tid, "url": t_url, "openerId": opener_id or host_primary.tab_id},
                        )
                        continue
                if existing is not None and existing.alive:
                    prev_u = existing.current_url
                    existing.current_url = t_url
                    if t_url and t_url != prev_u:
                        self._on_tab_main_navigated(existing, t_url)
                    continue
                if not opener_id and tid not in self._known_popup_openers:
                    self.register_primary_tab_id(tid, platform_id="buyin" if port in (19225, 19226) else "")
                new_sess = PersistentCdpTabSession(
                    tab_id=tid,
                    ws_url=ws_u,
                    initial_url=t_url,
                    on_api_payload=self._on_passive_api_payload,
                    on_iso_rpc=self.handle_plugin_action,
                    is_embedded_fn=lambda: self._embedded_mode,
                    cdp_port=port,
                    on_main_navigated=self._on_tab_main_navigated,
                    on_popup_target=self._on_popup_target_event,
                    on_load_fired=self._on_tab_load_fired,
                )
                if new_sess.connect():
                    with self._lock:
                        self._sessions[tid] = new_sess
                    self._on_tab_main_navigated(new_sess, t_url)
                    if "/account/login" in low_u:
                        self._on_tab_load_fired(new_sess)
                    attached += 1
        return attached

    def ensure_daemon(self) -> None:
        with self._lock:
            if self._daemon_started:
                return
            self._daemon_started = True

        def _loop() -> None:
            scan_tick = 0
            while True:
                time.sleep(0.38)
                scan_tick += 1
                with self._lock:
                    dead_ids = [tid for tid, s in self._sessions.items() if not s.alive]
                    for tid in dead_ids:
                        self._sessions.pop(tid, None)
                    live_sessions = list(self._sessions.values())

                for sess in live_sessions:
                    try:
                        sess.poll_isolated_outbox()
                        if scan_tick % 3 == 0:
                            if sess.cdp_port in (19225, 19226):
                                self._poll_buyin_post_qr_transition(sess)
                            cu_low = str(sess.current_url or "").lower()
                            if "buyin.jinritemai.com" in cu_low and not any(
                                m in cu_low for m in ("/login", "/account/login", "/passport", "verifycenter", "douyinec.com")
                            ):
                                self._mark_buyin_authed(True)
                    except Exception:
                        pass

                # Fast ~0.76s tab discovery so newly opened pages never miss Page-1 API responses
                if scan_tick % 2 != 1:
                    continue
                try:
                    self.attach_now()
                except Exception:
                    pass

        threading.Thread(target=_loop, daemon=True, name="guashop-passive-cdp-hub").start()

    def _on_passive_api_payload(self, tab_id: str, page_url: str, api_url: str, payload: dict[str, Any]) -> None:
        parsed = extract_products_and_video_groups_from_api(api_url, payload, page_url=page_url)
        groups = parsed.get("groups") or []
        products = parsed.get("products") or {}
        decisions = parsed.get("decision_insights") or {}

        host = ""
        try:
            host = urllib.parse.urlparse(page_url or api_url).hostname or ""
        except Exception:
            pass

        low_api = api_url.lower()
        is_single_prod_drilldown = "pack_detail" in low_api or bool(re.search(r"[?&]search_info=[^&]+", low_api)) or (
            len(groups) == 1
            and any(w in low_api for w in ("product_id=", "biz_id=", "video_rank_detail", "detail_video_analyse"))
        )
        with self._lock:
            if products:
                self._products.update(products)
            for pid, frag in decisions.items():
                cur = self._decision_fragments.setdefault(pid, {})
                cur.update(frag)
            for g in groups:
                g_pid = str(g.get("product_id") or "").strip()
                g_vids = g.get("videos")
                if g_pid and isinstance(g_vids, list) and g_vids:
                    self._product_videos[g_pid] = copy.deepcopy(g_vids)
            if groups and "pack_detail" not in low_api:
                if is_single_prod_drilldown and tab_id in self._tab_groups and len(self._tab_groups[tab_id]) > 1:
                    # Enrich matching product group in-place without clobbering the rest of the multi-product table!
                    by_pid = {str(g.get("product_id") or ""): g for g in groups if g.get("product_id") and g.get("videos")}
                    for existing_g in self._tab_groups[tab_id]:
                        ep = str(existing_g.get("product_id") or "")
                        if ep and ep in by_pid:
                            existing_g["videos"] = copy.deepcopy(by_pid[ep]["videos"])
                            existing_g["lazy_load_videos"] = False
                else:
                    self._tab_groups[tab_id] = groups
                    if host:
                        self._host_groups[host.lower()] = groups

        if products:
            with self._lock:
                sess = self._sessions.get(tab_id)
            if sess and sess.alive:
                light_prods = {
                    pid: {
                        "product_id": p.get("product_id"),
                        "title": p.get("title"),
                        "product_url": p.get("product_url"),
                        "cover_uri": p.get("cover_uri") or "",
                    }
                    for pid, p in list(products.items())[:80]
                }
                sess.push_command_to_plugin("sync_product_index", {"products": light_prods})

    def find_active_session(self, platform_id: str = "", url_hint: str = "") -> PersistentCdpTabSession | None:
        from .radar_uncut_hub import _PLATFORM_DOMAINS

        self.ensure_daemon()
        pid = str(platform_id or "").strip().lower()
        doms = _PLATFORM_DOMAINS.get(pid) or ()
        with self._lock:
            sessions = [s for s in self._sessions.values() if s.alive]
            bound_tid = self._platform_tab_ids.get(pid, "") if pid else ""
            bound_sess = self._sessions.get(bound_tid) if bound_tid else None
        if bound_sess is not None and bound_sess.alive:
            return bound_sess
        if url_hint:
            h_low = url_hint.lower()
            for s in reversed(sessions):
                if h_low in s.current_url.lower():
                    return s
        # Enforce strict port isolation so `buyin` (19225/19226) and merchant `compass`/other platforms (19223/19222) NEVER cross-match!
        if pid == "buyin":
            for s in reversed(sessions):
                if s.cdp_port in (19225, 19226) or "buyin.jinritemai.com" in s.current_url.lower():
                    return s
            return None
        if pid:
            non_buyin = [s for s in sessions if s.cdp_port not in (19225, 19226)]
            if doms:
                for s in reversed(non_buyin):
                    if any(d in s.current_url.lower() for d in doms):
                        return s
            return None
        return sessions[-1] if sessions else None

    def find_authenticated_session(self, domain_substr: str) -> PersistentCdpTabSession | None:
        """Locate an open, logged-in CDP tab for `buyin.jinritemai.com` or `compass.jinritemai.com` across all browser ports."""
        needle = str(domain_substr or "").lower()
        login_markers = ("/login", "/account/login", "/passport", "verifycenter", "douyinec.com", "sso.oceanengine")

        def _scan() -> PersistentCdpTabSession | None:
            with self._lock:
                sessions = [s for s in self._sessions.values() if s.alive]
            for s in reversed(sessions):
                cu = str(s.current_url or "").lower()
                if needle in cu and not any(m in cu for m in login_markers):
                    return s
            if "buyin.jinritemai.com" in needle:
                for s in reversed(sessions):
                    cu = str(s.current_url or "").lower()
                    if "buyin.jinritemai.com" in cu and self.has_live_buyin_auth_cookies(s):
                        self._mark_buyin_authed(True)
                        return s
            return None

        hit = _scan()
        if hit is not None:
            return hit
        try:
            self.attach_now()
        except Exception:
            pass
        return _scan()

    @staticmethod
    def _strip_bdms_sig_params(raw_url: str) -> str:
        """Remove single-use `msToken` / `a_bogus` / `_lid` query parameters so MainWorld `bdms.js` signs a fresh valid request."""
        try:
            p = urllib.parse.urlsplit(raw_url)
            q = [
                (k, v)
                for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
                if k not in ("msToken", "a_bogus", "_lid", "X-Bogus", "_signature")
            ]
            return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(q), ""))
        except Exception:
            return raw_url

    def _extract_compass_cate_query(self, sess: PersistentCdpTabSession | None, recent_rank_urls: list[str] | None = None, pid: str = "") -> tuple[str, str]:
        urls = list(recent_rank_urls or [])
        if not urls and sess is not None and sess.alive:
            try:
                raw_u = sess.eval_in_isolated_world(
                    """JSON.stringify((performance.getEntriesByType('resource') || []).map(e => e.name).filter(u => u.includes('industry_id=')))""",
                    timeout=2.0,
                )
                if isinstance(raw_u, str) and raw_u.startswith("["):
                    urls = list(reversed(json.loads(raw_u)))
            except Exception:
                pass
        for u in urls:
            try:
                qs = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(u).query, keep_blank_values=True))
                ind = str(qs.get("industry_id") or "").strip()
                cat = str(qs.get("category_id") or "").strip()
                if ind:
                    return ind, cat
            except Exception:
                continue
        with self._lock:
            p_rec = self._products.get(pid) or {}
        leaf = str(p_rec.get("leaf_category_id") or "").strip()
        return ("15", leaf) if leaf and leaf != "0" else ("", "")

    def resolve_compass_video_refs(self, videos: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Resolve Douyin Compass encrypted `video_ref` (`k1....`) entries into genuine HD watermark-free `douyinvod.com` MP4 URLs
        via `/compass_api/shop/common/market/entity_by_ref` signed by MainWorld `bdms.js`."""
        if not videos:
            return []
        out_vids = [copy.deepcopy(v) for v in videos if isinstance(v, dict)]
        need_refs: list[str] = []
        with self._lock:
            for v in out_vids:
                vref = str(v.get("video_ref") or "").strip()
                if vref and not v.get("video_url"):
                    cached_u = self._resolved_video_refs.get(vref)
                    if cached_u:
                        v["video_url"] = cached_u
                        if not v.get("share_url"):
                            v["share_url"] = cached_u
                    elif vref not in need_refs:
                        need_refs.append(vref)

        if need_refs:
            c_sess = self.find_authenticated_session("compass.jinritemai.com")
            if c_sess is not None and c_sess.alive:
                js = f"""(async () => {{
                  const refs = {json.dumps(need_refs[:25])};
                  const resolved = {{}};
                  for (const ref of refs) {{
                    try {{
                      const r = await window.fetch('/compass_api/shop/common/market/entity_by_ref', {{
                        method: 'POST',
                        credentials: 'include',
                        headers: {{'content-type': 'application/json'}},
                        body: JSON.stringify({{ref, access_type: 1}})
                      }});
                      const j = await r.json();
                      const u = j && j.entity && j.entity.video && (j.entity.video.play_url || j.entity.video.video_url);
                      if (u && typeof u === 'string' && u.startsWith('http')) {{
                        resolved[ref] = u;
                      }}
                    }} catch (_) {{}}
                  }}
                  return JSON.stringify(resolved);
                }})()"""
                raw_map = c_sess.eval_in_main_world_signed(js, timeout=12.0)
                if isinstance(raw_map, str) and raw_map.startswith("{"):
                    try:
                        rmap = json.loads(raw_map)
                    except Exception:
                        rmap = {}
                    if isinstance(rmap, dict) and rmap:
                        with self._lock:
                            for rk, ru in rmap.items():
                                if isinstance(ru, str) and ru.startswith("http"):
                                    self._resolved_video_refs[str(rk)] = ru
                        for v in out_vids:
                            vref = str(v.get("video_ref") or "").strip()
                            if vref and vref in rmap and not v.get("video_url"):
                                v["video_url"] = rmap[vref]
                                if not v.get("share_url"):
                                    v["share_url"] = rmap[vref]
        return out_vids

    def _fetch_buyin_pack_detail_30d_live(self, buyin_sess: PersistentCdpTabSession, pid: str) -> dict[str, Any]:
        """Query Buyin's official `商品决策页` (`pack_detail`, `biz_id=pid`) across all 4 30-day modules (`base`, `sale_data`, `crowd_data`, `dynamic`)
        via MainWorld's `bdms.js`-signed `window.fetch`. Works whether the user clicked `[透视查看]` on `抖音罗盘` OR `百应罗盘`!"""
        if not pid or not buyin_sess.alive:
            return {}
        js = f"""(async () => {{
          const pid = {json.dumps(pid)};
          const postPack = async (bodyObj) => {{
            try {{
              const r = await window.fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {{
                method: "POST",
                credentials: "include",
                headers: {{ "content-type": "application/json" }},
                body: JSON.stringify(bodyObj)
              }});
              const j = await r.json();
              if (j && j.data && typeof j.data === "object" && Object.keys(j.data).length > 0) return j.data;
            }} catch (_) {{}}
            return null;
          }};
          const payloads = [
            {{ data_module: "base", biz_id: pid }},
            {{ data_module: "sale_data", biz_id: pid, sale_data_params: {{ days: 30 }} }},
            {{ data_module: "crowd_data", biz_id: pid, crowd_data_params: {{ days: 30 }} }},
            {{ data_module: "dynamic", biz_id: pid, dynamic_params: {{ param_type: 1, days: 30 }} }},
            {{ data_module: "dynamic", biz_id: pid, dynamic_params: {{ param_type: 2, days: 30 }} }}
          ];
          const frags = [];
          let gotCrowd = false;
          for (const bodyObj of payloads) {{
            const d = await postPack(bodyObj);
            if (d) {{
              frags.push(d);
              if (bodyObj.data_module === "crowd_data") gotCrowd = true;
            }}
          }}
          if (!gotCrowd) {{
            const dAlt = await postPack({{ data_module: "crowd_data", biz_id: pid, biz_id_type: 2, product_id: pid, crowd_data_params: {{ days: 30 }} }});
            if (dAlt) frags.push(dAlt);
          }}
          return JSON.stringify(frags);
        }})()"""
        raw = buyin_sess.eval_in_main_world_signed(js, timeout=9.5)
        if not isinstance(raw, str) or not raw.startswith("["):
            return {}
        try:
            arr = json.loads(raw)
        except Exception:
            return {}
        merged: dict[str, Any] = {}
        for item in (arr or []):
            if isinstance(item, dict):
                pf = parse_buyin_pack_detail_fragment(item)
                merged.update({k: v for k, v in pf.items() if v})
        return merged

    def _fetch_compass_multi_rank_30d_live(
        self,
        compass_sess: PersistentCdpTabSession,
        pid: str,
        recent_rank_urls: list[str] | None = None,
    ) -> dict[str, Any]:
        """Aggregate genuine official 30-day (`date_type=23`, fallback 7d `date_type=21`) data across Douyin Compass's 5 sibling boards:
        `总榜 (market_hot_sale)` + `短视频榜 (video_bring_good)` + `直播榜 (live_product)` + `达人带货榜 (author_bring_good)` + `商品卡榜 (product_card_hot_v2)`."""
        if not pid or not compass_sess.alive:
            return {}
        ind_id, cat_id = self._extract_compass_cate_query(compass_sess, recent_rank_urls=recent_rank_urls, pid=pid)
        if not ind_id:
            return {}
        q_ind = urllib.parse.quote(ind_id, safe="")
        q_cat = urllib.parse.quote(cat_id, safe="")
        js = f"""(async () => {{
          const pid = {json.dumps(pid)};
          const runForDateType = async (dt) => {{
            const bq = `page_no=1&page_size=5&industry_id={q_ind}&category_id={q_cat}&brand_type=-1&price_bin=%E4%B8%8D%E9%99%90&search_info=${{encodeURIComponent(pid)}}&rank_data_type=1&date_type=${{dt}}&activity_id=`;
            const pickFirst = async (path) => {{
              try {{
                const r = await window.fetch(`${{path}}?${{bq}}`, {{ credentials: "include" }});
                const j = await r.json();
                const dr = (j && j.data && (j.data.data_result || j.data.card_list || j.data.list)) || [];
                return dr.find((x) => String((x && x.product_info && x.product_info.id) || (x && x.product_id) || "") === pid) || dr[0] || null;
              }} catch (_) {{
                return null;
              }}
            }};
            const hot = await pickFirst("/compass_api/shop/product/product_rank/market_hot_sale");
            const vid = await pickFirst("/compass_api/shop/product/product_rank/video_bring_good");
            const live = await pickFirst("/compass_api/shop/product/product_rank/live_product");
            const auth = await pickFirst("/compass_api/shop/product/product_rank/author_bring_good");
            const card = await pickFirst("/compass_api/shop/mall/product_rank/product_card_hot_v2");
            return {{ dt, hot, vid, live, auth, card }};
          }};
          let pack = await runForDateType(23);
          if (!pack.hot && !pack.vid && !pack.auth && !pack.live) {{
            pack = await runForDateType(21);
          }}
          return JSON.stringify(pack);
        }})()"""
        raw = compass_sess.eval_in_main_world_signed(js, timeout=10.0)
        if not isinstance(raw, str) or not raw.startswith("{"):
            return {}
        try:
            pack = json.loads(raw)
        except Exception:
            return {}
        if not isinstance(pack, dict):
            return {}

        frag: dict[str, Any] = {}
        period_lbl = "近30天" if pack.get("dt") == 23 else "近7天"
        hot = pack.get("hot") if isinstance(pack.get("hot"), dict) else {}
        vid = pack.get("vid") if isinstance(pack.get("vid"), dict) else {}
        live = pack.get("live") if isinstance(pack.get("live"), dict) else {}
        auth = pack.get("auth") if isinstance(pack.get("auth"), dict) else {}
        card = pack.get("card") if isinstance(pack.get("card"), dict) else {}

        if hot:
            ft = _fmt_metric_val(hot.get("product_click_cnt"))
            if ft:
                frag["flow_total"] = ft
            ms = _fmt_metric_val(hot.get("pay_combo_cnt"))
            if ms:
                frag["month_sales"] = ms
            cvr = _fmt_metric_val(hot.get("product_click_pay_cnt_ratio"))
            if cvr:
                frag["conv_rate"] = cvr

        if vid:
            vf = _fmt_metric_val(vid.get("product_click_cnt"))
            if vf:
                frag["ch_video"] = vf
                frag["browse_views"] = vf
            vs = _fmt_metric_val(vid.get("pay_amt"))
            if vs:
                frag["video_sales"] = vs
            vc = _fmt_metric_val(vid.get("video_cnt"))
            if vc:
                frag["video_count"] = vc
            if not frag.get("month_sales"):
                vms = _fmt_metric_val(vid.get("pay_combo_cnt"))
                if vms:
                    frag["month_sales"] = vms
            # Cache associated `video_list` (including `video_ref`) for instant `[提取该品带货视频]`
            p_sub = vid.get("product_info") if isinstance(vid.get("product_info"), dict) else {}
            p_nm = str(p_sub.get("name") or "").strip()
            v_entries: list[dict[str, Any]] = []
            for raw_ve in (vid.get("video_list") or []):
                ve = _extract_video_entry(raw_ve, default_product_id=pid, default_product_title=p_nm, platform="compass")
                if ve:
                    v_entries.append(ve)
            if v_entries:
                with self._lock:
                    self._product_videos[pid] = v_entries

        if live:
            lf = _fmt_metric_val(live.get("product_click_cnt"))
            if lf:
                frag["ch_live"] = lf
            # Combine `video_cnt` + `live_room_cnt` bounds for `内容数` if both exist
            b_vc = _parse_numeric_bounds(frag.get("video_count"))
            b_lc = _parse_numeric_bounds(live.get("live_room_cnt"))
            if b_vc is not None and b_lc is not None and b_lc[1] > 0:
                c_lo = int(round(b_vc[0] + b_lc[0]))
                c_hi = int(round(b_vc[1] + b_lc[1]))
                frag["content_count"] = _fmt_metric_val(c_lo) if c_lo == c_hi else f"{_fmt_metric_val(c_lo)}-{_fmt_metric_val(c_hi)}"

        if auth:
            kc = _fmt_metric_val(auth.get("author_cnt"))
            if kc:
                frag["kol_count"] = kc

        if card:
            cf = _fmt_metric_val(card.get("product_click_cnt"))
            if cf:
                frag["ch_showcase"] = cf

        if frag:
            frag["_compass_period"] = period_lbl
        return frag

    def navigate_embedded_history(self, action: str, platform_id: str = "") -> dict[str, Any]:
        sess = self.find_active_session(platform_id=platform_id)
        if sess is None:
            try:
                self.attach_now()
            except Exception:
                pass
            sess = self.find_active_session(platform_id=platform_id)
        if sess is None or not sess.alive:
            return {"ok": False, "error": "当前内嵌标签页尚未就绪"}
        act = str(action or "reload").strip().lower()
        if act == "reload":
            sess.call("Page.reload", {"ignoreCache": False}, timeout=3.0)
            return {"ok": True, "action": "reload", "url": sess.current_url}
        hist = (sess.call("Page.getNavigationHistory", {}, timeout=2.5).get("result")) or {}
        entries = hist.get("entries") if isinstance(hist.get("entries"), list) else []
        cur_idx = int(hist.get("currentIndex") or 0)
        target_idx = cur_idx - 1 if act == "back" else (cur_idx + 1 if act == "forward" else cur_idx)
        if 0 <= target_idx < len(entries):
            eid = entries[target_idx].get("id")
            if eid is not None:
                sess.call("Page.navigateToHistoryEntry", {"entryId": int(eid)}, timeout=3.0)
                return {"ok": True, "action": act, "url": str(entries[target_idx].get("url") or sess.current_url)}
        return {"ok": False, "action": act, "error": "没有可后退的历史页面" if act == "back" else "没有可前进的页面"}

    def trigger_top_bar_command(self, cmd: str, platform_id: str = "") -> dict[str, Any]:
        """Trigger `open_read_current_page` / `open_harvest_links` / `reinject_scan` / `nav_back` / `nav_reload` from the embedded top bar."""
        c_norm = str(cmd or "").strip()
        if c_norm in ("nav_back", "nav_forward", "nav_reload"):
            return self.navigate_embedded_history(c_norm.replace("nav_", ""), platform_id=platform_id)
        sess = self.find_active_session(platform_id=platform_id)
        if sess is None:
            try:
                self.attach_now()
            except Exception:
                pass
            sess = self.find_active_session(platform_id=platform_id)
        if sess is None:
            return {"ok": False, "error": "页面插件通道正在连接中，请稍候 1 秒再试"}
        sess.push_command_to_plugin(cmd, {"embedded": self._embedded_mode})
        return {"ok": True, "tab_id": sess.tab_id, "url": sess.current_url}

    def handle_plugin_action(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        act = str(action or "").strip()
        pl = payload if isinstance(payload, dict) else {}

        if act == "clipboard_set":
            txt = str(pl.get("text") or "")
            try:
                from PySide6.QtGui import QGuiApplication

                cb = QGuiApplication.clipboard()
                if cb is not None:
                    cb.setText(txt)
                    return {"ok": True}
            except Exception:
                pass
            return {"ok": False}

        if act == "get_cached_products":
            with self._lock:
                light = {
                    pid: {
                        "product_id": p.get("product_id"),
                        "title": p.get("title"),
                        "product_url": p.get("product_url"),
                        "cover_uri": p.get("cover_uri") or "",
                    }
                    for pid, p in list(self._products.items())[-150:]
                }
            return {"ok": True, "products": light}

        if act == "resolve_row_product":
            q_uri = str(pl.get("cover_uri") or "").strip()
            q_title = re.sub(r"^(?:狂欢季|双11|双12|年货节|618|好物节|官方立减|严选|品牌)\s*", "", str(pl.get("title") or "")).strip()[:12]
            with self._lock:
                all_p = list(self._products.values())
            hit_p = None
            if q_uri:
                hit_p = next((p for p in reversed(all_p) if p.get("cover_uri") == q_uri), None)
            if hit_p is None and len(q_title) >= 4:
                hit_p = next((p for p in reversed(all_p) if q_title in str(p.get("title") or "")), None)
            return {
                "ok": hit_p is not None,
                "product": (
                    {
                        "product_id": hit_p.get("product_id"),
                        "title": hit_p.get("title"),
                        "product_url": hit_p.get("product_url"),
                        "cover_uri": hit_p.get("cover_uri") or "",
                    }
                    if hit_p
                    else None
                ),
            }

        if act == "ingest_passive_api_json":
            api_u = str(pl.get("api_url") or "")
            page_u = str(pl.get("page_url") or api_u)
            tab_id = str(pl.get("tab_id") or "ext_tab")
            raw_obj = pl.get("payload")
            if isinstance(raw_obj, dict):
                self._on_passive_api_payload(tab_id, page_u, api_u, raw_obj)
            with self._lock:
                groups = copy.deepcopy(self._tab_groups.get(tab_id) or [])
            return {"ok": True, "data": {"groups": groups}}

        if act == "replay_ranking_resource_signed":
            tab_id = str(pl.get("tab_id") or "")
            page_u = str(pl.get("page_url") or "")
            cand_urls = pl.get("candidate_urls") if isinstance(pl.get("candidate_urls"), list) else []
            with self._lock:
                sess = self._sessions.get(tab_id)
            if sess is None or not sess.alive:
                sess = self.find_active_session(url_hint=urllib.parse.urlparse(page_u).hostname or "")
            if sess is not None and sess.alive:
                for raw_u in cand_urls[:4]:
                    clean_u = self._strip_bdms_sig_params(str(raw_u or ""))
                    if not clean_u.startswith(("http://", "https://")):
                        continue
                    raw_body = sess.eval_in_main_world_signed(
                        f"""(async () => {{
                          const r = await window.fetch({json.dumps(clean_u)}, {{ credentials: "include" }});
                          return r.ok ? await r.text() : "";
                        }})()""",
                        timeout=6.0,
                    )
                    if isinstance(raw_body, str) and raw_body.strip().startswith("{"):
                        try:
                            j_obj = json.loads(raw_body)
                            self._on_passive_api_payload(sess.tab_id, page_u or sess.current_url, clean_u, j_obj)
                            with self._lock:
                                groups = copy.deepcopy(self._tab_groups.get(sess.tab_id) or [])
                            if groups:
                                return {"ok": True, "data": {"groups": groups}}
                        except Exception:
                            continue
            return {"ok": False, "data": {"groups": []}}

        if act == "resolve_video_refs_live":
            vids_in = pl.get("videos") if isinstance(pl.get("videos"), list) else []
            resolved_vids = self.resolve_compass_video_refs(vids_in)
            links = [str(v.get("share_url") or v.get("video_url") or "").strip() for v in resolved_vids]
            links = [u for u in links if u]
            return {"ok": True, "videos": resolved_vids, "links": links}

        if act == "fetch_product_videos_live":
            q_pid = re.sub(r"\D+", "", str(pl.get("product_id") or ""))
            q_title = str(pl.get("product_title") or "").strip()
            recent_urls = pl.get("recent_rank_urls") if isinstance(pl.get("recent_rank_urls"), list) else []
            if len(q_pid) < 8:
                return {"ok": False, "videos": []}
            with self._lock:
                cached_v = copy.deepcopy(self._product_videos.get(q_pid) or [])
            if cached_v:
                return {"ok": True, "videos": cached_v}

            # 1. Try authenticated Buyin session (`pack_detail` `dynamic` `param_type: 12`, 30d)
            b_sess = self.find_authenticated_session("buyin.jinritemai.com")
            if b_sess is not None and b_sess.alive:
                raw_bv = b_sess.eval_in_main_world_signed(
                    f"""(async () => {{
                      const r = await window.fetch("https://buyin.jinritemai.com/pc/selection/decision/pack_detail", {{
                        method: "POST",
                        credentials: "include",
                        headers: {{ "content-type": "application/json" }},
                        body: JSON.stringify({{
                          data_module: "dynamic",
                          biz_id: {json.dumps(q_pid)},
                          dynamic_params: {{
                            param_type: 12,
                            sale_content_data_params: {{ content_type: "video", page_no: 1, page_size: 20, days: 30 }}
                          }}
                        }})
                      }});
                      return r.ok ? await r.text() : "";
                    }})()""",
                    timeout=6.5,
                )
                if isinstance(raw_bv, str) and raw_bv.strip().startswith("{"):
                    try:
                        bj = json.loads(raw_bv)
                        bdata = bj.get("data") if isinstance(bj.get("data"), dict) else {}
                        vlist = (
                            bdata.get("video_list")
                            or ((bdata.get("sale_content_data") or {}).get("list") if isinstance(bdata.get("sale_content_data"), dict) else None)
                            or bdata.get("list")
                            or []
                        )
                        out_bv = [
                            ve
                            for vr in (vlist if isinstance(vlist, list) else [])
                            if (ve := _extract_video_entry(vr, default_product_id=q_pid, default_product_title=q_title, platform="buyin"))
                        ]
                        if out_bv:
                            with self._lock:
                                self._product_videos[q_pid] = copy.deepcopy(out_bv)
                            return {"ok": True, "videos": out_bv}
                    except Exception:
                        pass

            # 2. Try authenticated Compass session (`video_bring_good?search_info=pid`)
            c_sess = self.find_authenticated_session("compass.jinritemai.com")
            if c_sess is not None and c_sess.alive:
                self._fetch_compass_multi_rank_30d_live(c_sess, q_pid, recent_rank_urls=recent_urls)
                with self._lock:
                    after_cv = copy.deepcopy(self._product_videos.get(q_pid) or [])
                if after_cv:
                    return {"ok": True, "videos": after_cv}
            return {"ok": True, "videos": []}

        if act == "check_buyin_auth_status":
            return {"ok": True, "buyin_authed": self.is_buyin_authenticated()}

        if act == "open_buyin_for_perspective":
            if callable(self.radar_hub.emit_event):
                self.radar_hub.emit_event(
                    {
                        "type": "switch_embedded_browser_tab",
                        "data": {
                            "platform_id": "buyin",
                            "product_id": str(pl.get("product_id") or ""),
                            "product_title": str(pl.get("product_title") or ""),
                        },
                    }
                )
                return {"ok": True}
            return {"ok": False}

        if act == "preview_single_video":
            v = pl.get("video") if isinstance(pl.get("video"), dict) else {}
            if v.get("video_ref") and not v.get("video_url"):
                resolved_one = self.resolve_compass_video_refs([v])
                if resolved_one:
                    v = resolved_one[0]
            aid = str(v.get("aweme_id") or "").strip()
            vu = str(v.get("video_url") or "").strip()
            su = str(v.get("share_url") or (f"https://www.douyin.com/video/{aid}" if aid else "")).strip()
            if callable(self.radar_hub.emit_event) and (vu or su or aid):
                ing = self.radar_hub.ingest_sniffed_items(
                    {
                        "manual_pick": True,
                        "items": [
                            {
                                "aweme_id": aid,
                                "video_url": vu,
                                "share_url": su,
                                "cover_url": str(v.get("cover_url") or ""),
                                "title": str(v.get("title") or "带货短视频预览"),
                                "platform": str(v.get("platform") or "compass"),
                            }
                        ],
                    },
                    platform=str(v.get("platform") or "compass"),
                )
                added_it = (ing.get("added_items") or [{}])[0] if ing.get("added_items") else {}
                rid = str(added_it.get("id") or "")
                if not rid and aid:
                    for it_s in self.radar_hub._load_items():
                        if str(it_s.get("aweme_id") or "") == aid:
                            rid = str(it_s.get("id") or "")
                            break
                self.radar_hub.emit_event(
                    {
                        "type": "builtin_native_video_preview",
                        "data": {
                            "item_id": rid,
                            "video_url": vu or su,
                            "share_url": su,
                            "cover_url": str(v.get("cover_url") or ""),
                            "title": str(v.get("title") or "带货短视频预览"),
                            "platform": str(v.get("platform") or "compass"),
                            "platform_label": "选品视频预览",
                        },
                    }
                )
                return {"ok": True}
            return {"ok": False}

        if act == "read_current_page_videos":
            tab_id = str(pl.get("tab_id") or "")
            page_url = str(pl.get("page_url") or "")
            page_title = str(pl.get("page_title") or "").strip()
            host = ""
            try:
                host = (urllib.parse.urlparse(page_url).hostname or "").lower()
            except Exception:
                pass
            with self._lock:
                groups = copy.deepcopy(self._tab_groups.get(tab_id) or (self._host_groups.get(host) if host else None) or [])
                for g in groups:
                    gp = str(g.get("product_id") or "")
                    if gp and not g.get("videos") and gp in self._product_videos:
                        g["videos"] = copy.deepcopy(self._product_videos[gp])
                        g["lazy_load_videos"] = False
            return {
                "ok": True,
                "data": {
                    "board_label": page_title or host or "当前榜单页",
                    "groups": groups,
                },
            }

        if act == "get_product_cached_videos":
            q_pid = re.sub(r"\D+", "", str(pl.get("product_id") or ""))
            with self._lock:
                vids = copy.deepcopy(self._product_videos.get(q_pid) or [])
            return {"ok": True, "videos": vids}

        if act == "build_product_decision_card":
            pid = re.sub(r"\D+", "", str(pl.get("product_id") or ""))
            ptitle = str(pl.get("product_title") or "").strip()
            page_host = str(pl.get("page_host") or "").lower()
            live_frags = pl.get("live_fragments") if isinstance(pl.get("live_fragments"), list) else []
            recent_rank_urls = pl.get("recent_rank_urls") if isinstance(pl.get("recent_rank_urls"), list) else []
            row_kv = pl.get("row_kv") if isinstance(pl.get("row_kv"), dict) else {}
            force_buyin_refresh = bool(pl.get("force_buyin_refresh"))
            ext_buyin_authed = bool(pl.get("ext_buyin_authed"))

            with self._lock:
                row_meta = copy.deepcopy(self._products.get(pid) or {})
                merged = copy.deepcopy(self._decision_fragments.get(pid) or {})
            # Never inherit stale pre-login `_buyin_unlock_tip` or `_source_note` across auth transitions!
            merged.pop("_buyin_unlock_tip", None)
            merged.pop("_source_note", None)

            for raw_f in live_frags:
                if isinstance(raw_f, dict):
                    parsed_f = parse_buyin_pack_detail_fragment(raw_f)
                    merged.update({k: v for k, v in parsed_f.items() if v})

            # Tier 1: Cross-Platform 30-Day `巨量百应 · 商品决策页` (`pack_detail`) via logged-in Buyin session (port 19225 or any Buyin tab)!
            # Works seamlessly whether user clicked `[透视查看]` inside `百应罗盘` OR `抖音罗盘` OR `蝉妈妈`!
            buyin_sess = self.find_authenticated_session("buyin.jinritemai.com") if len(pid) >= 8 else None
            is_buyin_ready = (buyin_sess is not None) or ext_buyin_authed
            has_buyin_portrait = bool(merged.get("aud_gender") or merged.get("aud_age") or merged.get("aud_region") or merged.get("aud_crowd"))
            if buyin_sess is not None and len(pid) >= 8 and (force_buyin_refresh or not has_buyin_portrait or not merged.get("flow_total")):
                buyin_30d = self._fetch_buyin_pack_detail_30d_live(buyin_sess, pid)
                if buyin_30d:
                    merged.update({k: v for k, v in buyin_30d.items() if v})
                    has_buyin_portrait = bool(merged.get("aud_gender") or merged.get("aud_age") or merged.get("aud_region") or merged.get("aud_crowd"))
            if has_buyin_portrait:
                merged["_source_note"] = "来源：该商品「巨量百应 · 商品决策页」近30天（带货数据 + 受众画像），已按原文搬，没算的不编"

            # Tier 2: Douyin Compass 30-Day 5-Board Deep Penetration (`总榜 + 短视频榜 + 直播榜 + 达人带货榜 + 商品卡榜`)
            if len(pid) >= 8 and (not merged.get("kol_count") or not merged.get("conv_rate") or not merged.get("flow_total")):
                compass_sess = self.find_authenticated_session("compass.jinritemai.com")
                if compass_sess is not None:
                    comp_30d = self._fetch_compass_multi_rank_30d_live(compass_sess, pid, recent_rank_urls=recent_rank_urls)
                    if comp_30d:
                        period_s = str(comp_30d.pop("_compass_period", "近30天"))
                        for ck, cv in comp_30d.items():
                            if cv and not merged.get(ck):
                                merged[ck] = cv
                        if not has_buyin_portrait:
                            merged["_source_note"] = (
                                f"来源：抖音电商·罗盘该商品{period_s}跨榜穿透数据 + 巨量百应已连接（该商品暂未开通百应达人联盟或样本未达画像披露门槛，受众画像官方返回 --）"
                                if is_buyin_ready
                                else f"来源：抖音电商·罗盘该商品{period_s}跨榜穿透数据（总榜 + 短视频榜 + 直播榜 + 达人带货榜；脱敏区间原样搬运，绝不编造）"
                            )

            # Map genuine visible table columns from Douyin Compass / Buyin row cells as baseline fallback without fabricating missing fields
            for hk, hv in row_kv.items():
                val_s = str(hv or "").strip()
                if not val_s or val_s in ("-", "--"):
                    continue
                if any(w in hk for w in ("短视频用户支付金额", "视频销售额", "短视频成交金额")):
                    merged.setdefault("video_sales", val_s)
                elif any(w in hk for w in ("短视频点击次数", "短视频播放", "视频浏览")):
                    merged.setdefault("ch_video", val_s)
                    merged.setdefault("browse_views", val_s)
                elif any(w in hk for w in ("短视频成交件数", "销量", "成交件数")):
                    merged.setdefault("month_sales", val_s)
                elif any(w in hk for w in ("带货视频数", "关联视频数", "视频数")):
                    merged.setdefault("video_count", val_s)
                elif any(w in hk for w in ("带货达人数", "达人数")):
                    merged.setdefault("kol_count", val_s)
                elif "店铺名称" in hk:
                    merged.setdefault("shop_name", val_s)
                elif hk == "价格带" or "到手价" in hk:
                    merged.setdefault("price_band", val_s)

            if "compass.jinritemai.com" in page_host and not has_buyin_portrait:
                if not is_buyin_ready:
                    merged.setdefault(
                        "_source_note",
                        "来源：抖音电商·罗盘该商品官方榜单数据（脱敏区间原样搬运，未返回字段显示 -- 绝不编造）",
                    )
                    merged["_buyin_unlock_tip"] = (
                        "抖店商家罗盘未开放跨店竞品的受众画像（性别/年龄/地区/人群）；"
                        "点击右侧扫码登录一次巨量百应达人号，登录完成后本卡片将自动刷新同步受众画像。"
                    )
                else:
                    merged.setdefault(
                        "_source_note",
                        "来源：抖音电商·罗盘该商品官方榜单数据 + 巨量百应已连接（该商品暂未开通百应达人联盟或样本未达画像披露门槛，受众画像官方返回 --）",
                    )
                    merged.pop("_buyin_unlock_tip", None)
            elif has_buyin_portrait or is_buyin_ready:
                merged.pop("_buyin_unlock_tip", None)

            if pid and merged:
                to_cache = {k: v for k, v in merged.items() if not k.startswith("_")}
                with self._lock:
                    self._decision_fragments[pid] = copy.deepcopy(to_cache)

            if ptitle and not merged.get("title"):
                merged["title"] = ptitle

            card = build_decision_30d_card(pid or "unknown", merged, row_meta=row_meta)
            return {"ok": True, "card": card}

        if act == "batch_selected_videos_action":
            target = str(pl.get("target") or "fission").strip().lower()
            raw_videos = pl.get("videos") if isinstance(pl.get("videos"), list) else []
            if not raw_videos:
                return {"ok": False, "error": "未选择任何视频"}
            # Automatically resolve any Compass encrypted `video_ref` (`k1....`) into direct HD `douyinvod.com` MP4 URLs!
            videos = self.resolve_compass_video_refs(raw_videos)

            # Ingest ONLY the user-checked real videos into radar store so they have stable `rad_*` IDs
            ing_items = []
            for v in videos:
                if not isinstance(v, dict):
                    continue
                aid = str(v.get("aweme_id") or "").strip()
                vu = str(v.get("video_url") or "").strip()
                su = str(v.get("share_url") or (f"https://www.douyin.com/video/{aid}" if aid else "")).strip()
                if not aid and not vu and not su:
                    continue
                ing_items.append(
                    {
                        "aweme_id": aid,
                        "video_url": vu,
                        "share_url": su,
                        "cover_url": str(v.get("cover_url") or ""),
                        "title": str(v.get("title") or v.get("product_title") or "爆款带货视频"),
                        "product_id": str(v.get("product_id") or ""),
                        "product_name": str(v.get("product_title") or ""),
                        "author_or_shop": str(v.get("author") or ""),
                        "sales_or_cost": str(v.get("sales_text") or ""),
                        "duration": float(v.get("duration") or 0.0),
                        "platform": str(v.get("platform") or "compass"),
                    }
                )
            if not ing_items:
                return {"ok": False, "error": "所选条目缺少有效视频 ID 或直链"}

            ing_res = self.radar_hub.ingest_sniffed_items(
                {"items": ing_items, "manual_pick": True},
                platform=str(ing_items[0].get("platform") or "compass"),
            )
            added_records = ing_res.get("added_items") or []
            # Resolve matching radar IDs for all picked videos (including already-stored items)
            all_stored = self.radar_hub._load_items()
            picked_aids = {str(x.get("aweme_id") or "") for x in ing_items if x.get("aweme_id")}
            picked_urls = {str(x.get("share_url") or x.get("video_url") or "") for x in ing_items if (x.get("share_url") or x.get("video_url"))}
            target_ids: list[str] = []
            target_records: list[dict[str, Any]] = []
            for st_it in all_stored:
                st_aid = str(st_it.get("aweme_id") or "")
                st_su = str(st_it.get("share_url") or st_it.get("video_url") or "")
                if (st_aid and st_aid in picked_aids) or (st_su and st_su in picked_urls):
                    rid = str(st_it.get("id") or "")
                    if rid and rid not in target_ids:
                        target_ids.append(rid)
                        target_records.append(st_it)

            if not target_ids and added_records:
                target_ids = [str(x.get("id")) for x in added_records if x.get("id")]
                target_records = list(added_records)

            if target == "download":
                threading.Thread(
                    target=lambda: self.radar_hub.download_items(target_ids, max_workers=3),
                    daemon=True,
                ).start()
                if callable(self.radar_hub.emit_event):
                    self.radar_hub.emit_event(
                        {
                            "type": "browser_batch_video_action",
                            "data": {"target": "download", "item_ids": target_ids, "count": len(target_ids)},
                        }
                    )
                return {"ok": True, "count": len(target_ids), "item_ids": target_ids}

            # For `fission` (`填入一刀不剪`) or `clone` (`送 1:1 复刻`), emit event to main UI so it appends cleanly without displacing any active task!
            if callable(self.radar_hub.emit_event):
                self.radar_hub.emit_event(
                    {
                        "type": "browser_batch_video_action",
                        "data": {
                            "target": target,
                            "item_ids": target_ids,
                            "items": target_records,
                            "count": len(target_ids),
                        },
                    }
                )
            return {"ok": True, "count": len(target_ids), "item_ids": target_ids}

        return {"ok": False, "error": f"未知插件动作: {act}"}
