"""Peer Shop / Creator Viral Video Monitor (蝉妈妈式同行上新爆款监控) & Shunbao-Style Ad Campaign Auto-Monitor (瞬宝式千川/磁力金牛盯盘引擎)."""
from __future__ import annotations

import copy
import hashlib
import inspect
import json
from pathlib import Path
import re
import threading
from typing import Any, Callable
import urllib.parse
import uuid

import requests

from .config import DATA, VIDEO_EXTS, Store, now_iso

MAX_PEER_VIDEOS = 300
MAX_EXEC_LOGS = 200
MAX_SEEN_VIDEO_IDS = 2000
SUPPORTED_INTERVAL_MINUTES: tuple[int, ...] = (3, 5, 15, 30, 60)

PEER_PLATFORMS: dict[str, str] = {
    "douyin": "抖音同行",
    "compass": "抖店店铺",
    "buyin": "百应达人",
    "kuaishou_jinniu": "快手同行",
    "wechat_channels": "微信视频号",
    "chanmama": "蝉妈妈监控",
}

AD_PLATFORMS: dict[str, str] = {
    "qianchuan": "巨量千川全域",
    "qianchuan_chengfang": "巨量千川乘方",
    "kuaishou_jinniu": "快手磁力金牛",
}

AD_METRICS: dict[str, dict[str, str]] = {
    "cost": {"label": "整体消耗", "unit": "元", "fmt": "money"},
    "roi": {"label": "净成交ROI", "unit": "", "fmt": "roi"},
    "order_cost": {"label": "成交成本", "unit": "元", "fmt": "money"},
    "ctr": {"label": "点击率", "unit": "%", "fmt": "pct"},
    "orders": {"label": "成交订单数", "unit": "单", "fmt": "int"},
}

AD_OPERATORS: dict[str, str] = {
    "gt": ">",
    "gte": ">=",
    "lt": "<",
    "lte": "<=",
}

_OP_ALIASES: dict[str, str] = {
    "gt": "gt",
    ">": "gt",
    "gte": "gte",
    ">=": "gte",
    "≥": "gte",
    "lt": "lt",
    "<": "lt",
    "lte": "lte",
    "<=": "lte",
    "≤": "lte",
}

AD_ACTIONS: dict[str, str] = {
    "pause_plan": "暂停推广",
    "increase_budget_pct": "提高预算(%)",
    "adjust_budget": "修改预算",
    "adjust_roi": "修改ROI目标",
    "alert_only": "强提醒告警",
}

_DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_URL_RE = re.compile(r"https?://[^\s\"'<>`|]+", re.IGNORECASE)
_AWEME_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"douyin\.com/(?:video|note)/(\d{15,22})", re.IGNORECASE),
    re.compile(r"iesdouyin\.com/share/(?:video|slides)/(\d{15,22})", re.IGNORECASE),
    re.compile(r"[?&](?:modal_id|item_ids|aweme_id|vid|video_id)=(\d{15,22})", re.IGNORECASE),
)
_KEEP_QUERY_KEYS = {
    "id",
    "shop_id",
    "shopid",
    "author_id",
    "authorid",
    "user_id",
    "userid",
    "sec_uid",
    "sec_user_id",
    "uid",
    "modal_id",
    "aweme_id",
    "finder_username",
}
_DOMESTIC_HOST_TOKENS: tuple[str, ...] = (
    "douyin.com",
    "iesdouyin.com",
    "jinritemai.com",
    "oceanengine.com",
    "chanmama.com",
    "chandashi.com",
    "kuaishou.com",
    "kwaixiaodian.com",
    "qq.com",
    ".cn",
)
_INACTIVE_PLAN_STATUSES = {
    "paused",
    "pause",
    "deleted",
    "delete",
    "disabled",
    "offline",
    "stopped",
    "closed",
    "已暂停",
    "暂停",
    "已删除",
    "已关闭",
    "已停止",
    "不在投放中",
}


def detect_peer_platform(url_or_id: str, fallback: str = "douyin") -> str:
    """Auto-detect monitoring platform from URL or identifier."""
    low = str(url_or_id or "").strip().lower()
    if low:
        if "kuaishou.com" in low or "kwaixiaodian.com" in low:
            return "kuaishou_jinniu"
        if "weixin.qq.com" in low:
            return "wechat_channels"
        if "chanmama.com" in low or "chandashi.com" in low:
            return "chanmama"
        if "buyin.jinritemai.com" in low:
            return "buyin"
        if "jinritemai.com" in low:
            return "compass"
        if "douyin.com" in low or "iesdouyin.com" in low:
            return "douyin"
    clean_fb = str(fallback or "douyin").strip().lower()
    return clean_fb if clean_fb in PEER_PLATFORMS else "douyin"


def _clean_url_or_id(raw: str) -> tuple[str, str]:
    """Extract clean URL (or raw identifier) and any bracketed author hint from pasted share text."""
    txt = str(raw or "").strip()
    if not txt:
        return "", ""
    author_hint = ""
    m_au = re.search(r"【([^】]{1,40}?)(?:的作品|的橱窗|的店铺)?】", txt)
    if m_au:
        author_hint = m_au.group(1).strip()
    m_url = _URL_RE.search(txt)
    if m_url:
        u = m_url.group(0).rstrip("，,。！!？?；;)）】]\"'")
        return u, author_hint
    return txt, author_hint


def _normalize_target_key(url_or_id: str) -> str:
    """Normalize URL or platform ID for peer target deduplication."""
    s = str(url_or_id or "").strip()
    if not s:
        return ""
    try:
        parsed = urllib.parse.urlparse(s)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            host = parsed.netloc.lower()
            if host.startswith("www."):
                host = host[4:]
            path = parsed.path.rstrip("/")
            q_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
            kept = sorted((k.lower(), v.strip()) for k, v in q_pairs if k.lower() in _KEEP_QUERY_KEYS and v.strip())
            q_part = ("?" + urllib.parse.urlencode(kept)) if kept else ""
            return f"{host}{path}{q_part}"
    except Exception:
        pass
    return s.lower()


def _extract_aweme_id(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    if re.fullmatch(r"\d{15,22}", s):
        return s
    for pat in _AWEME_ID_PATTERNS:
        m = pat.search(s)
        if m:
            return m.group(1)
    return ""


def _normalize_media_url(url: str) -> str:
    u = str(url or "").strip()
    if not u:
        return ""
    aid = _extract_aweme_id(u)
    if aid:
        return f"aweme:{aid}"
    try:
        p = urllib.parse.urlparse(u)
        if p.scheme in ("http", "https") and p.netloc:
            return f"{p.netloc.lower()}{p.path.rstrip('/')}"
    except Exception:
        pass
    return u.lower()


def _is_direct_video_file_url(url: str) -> bool:
    try:
        path = urllib.parse.urlparse(str(url or "").lower()).path
        return any(path.endswith(ext) for ext in VIDEO_EXTS)
    except Exception:
        return False


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", "").replace("¥", "").replace("￥", "").replace("元", "").replace("%", "").replace("单", "")
    if not s:
        return None
    mult = 1.0
    if s.endswith(("w", "W", "万")):
        mult = 10000.0
        s = s[:-1].strip()
    try:
        return float(s) * mult
    except ValueError:
        return None


def _format_count_text(val: Any) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return ""
        if not re.fullmatch(r"\d+(?:\.\d+)?", s):
            return s
        num = float(s)
    elif isinstance(val, (int, float)):
        num = float(val)
    else:
        return str(val).strip()
    if num <= 0:
        return ""
    if num >= 10000:
        return f"{num / 10000.0:.1f}w"
    if num.is_integer():
        return str(int(num))
    return f"{num:.1f}"


def _format_condition_value(metric: str, value: float) -> str:
    meta = AD_METRICS.get(metric) or {"label": metric, "unit": "", "fmt": "num"}
    unit = meta.get("unit", "")
    fmt = meta.get("fmt", "num")
    if fmt == "roi":
        return f"{value:.2f}{unit}"
    if fmt == "int":
        return f"{int(round(value))}{unit}" if float(value).is_integer() else f"{value:g}{unit}"
    if float(value).is_integer():
        return f"{int(value)}{unit}"
    return f"{value:.2f}".rstrip("0").rstrip(".") + unit


def _format_action_label(action: str, action_value: float = 0.0) -> str:
    base = AD_ACTIONS.get(action, "暂停推广")
    if action == "adjust_budget" and action_value:
        val_txt = str(int(action_value)) if float(action_value).is_integer() else f"{action_value:g}"
        return f"{base}({val_txt}元)"
    if action == "adjust_roi" and action_value:
        return f"{base}({action_value:.2f})"
    return base


def build_ad_rule_auto_name(
    conditions: list[dict[str, Any]],
    match_mode: str = "all",
    action: str = "pause_plan",
    action_value: float = 0.0,
) -> str:
    """Build Shunbao-style human-readable rule name from condition group + action.
    Example: '整体消耗>300元 且 净成交ROI<1.50 / 暂停推广'
    """
    parts: list[str] = []
    for cond in conditions:
        metric = str(cond.get("metric") or "cost").strip()
        op_key = _OP_ALIASES.get(str(cond.get("op") or "gt").strip().lower(), "gt")
        val = float(cond.get("value") or 0.0)
        m_label = (AD_METRICS.get(metric) or {}).get("label") or metric
        op_sym = AD_OPERATORS.get(op_key, ">")
        parts.append(f"{m_label}{op_sym}{_format_condition_value(metric, val)}")
    joiner = " 或 " if str(match_mode or "all").lower() == "any" else " 且 "
    cond_str = joiner.join(parts) if parts else "默认条件"
    act_str = _format_action_label(action, action_value)
    return f"{cond_str} / {act_str}"


def _emit_progress(
    cb: Callable[..., Any] | None,
    pct: int,
    message: str,
    done: int,
    total: int,
) -> None:
    if not callable(cb):
        return
    try:
        sig = inspect.signature(cb)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
        if has_varargs or len(params) >= 4:
            cb(pct, message, done, total)
        elif len(params) == 3:
            cb(pct, message, done)
        elif len(params) == 2:
            cb(pct, message)
        elif len(params) == 1:
            cb({"progress": pct, "percent": pct, "phase": message, "message": message, "done": done, "total": total})
        else:
            cb()
    except Exception:
        pass


# ==================== Lightweight Public HTML Video Extractor ====================
def _pick_first_url(val: Any, base_url: str = "") -> str:
    if not val:
        return ""
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("//"):
            return "https:" + s
        if s.startswith(("http://", "https://")):
            return s
        if base_url and s.startswith("/"):
            return urllib.parse.urljoin(base_url, s)
        return ""
    if isinstance(val, list):
        for item in val:
            found = _pick_first_url(item, base_url=base_url)
            if found:
                return found
    elif isinstance(val, dict):
        for k in ("url_list", "urlList", "play_url", "playUrl", "main_url", "mainMvUrls", "url", "src"):
            if k in val:
                found = _pick_first_url(val[k], base_url=base_url)
                if found:
                    return found
    return ""


def _walk_json_for_videos(node: Any, out: list[dict[str, Any]], base_url: str = "", depth: int = 0) -> None:
    if depth > 14 or len(out) >= 60:
        return
    if isinstance(node, list):
        for elem in node[:80]:
            _walk_json_for_videos(elem, out, base_url=base_url, depth=depth + 1)
        return
    if not isinstance(node, dict):
        return

    # Douyin / IESDouyin / Chanmama aweme item shape
    aweme_id = str(
        node.get("aweme_id")
        or node.get("awemeId")
        or node.get("aweme_id_str")
        or ""
    ).strip()
    photo_id = str(node.get("photoId") or node.get("photo_id") or "").strip()
    vid_obj = node.get("video") if isinstance(node.get("video"), dict) else {}

    if aweme_id and re.fullmatch(r"\d{15,22}", aweme_id) and (vid_obj or node.get("desc") or node.get("title")):
        play_url = (
            _pick_first_url(vid_obj.get("play_addr") or vid_obj.get("playAddr"), base_url=base_url)
            or _pick_first_url(node.get("video_url") or node.get("play_url"), base_url=base_url)
        )
        if play_url:
            play_url = play_url.replace("/playwm/", "/play/")
        cover_url = (
            _pick_first_url(vid_obj.get("cover") or vid_obj.get("origin_cover") or vid_obj.get("dynamic_cover"), base_url=base_url)
            or _pick_first_url(node.get("cover_url") or node.get("cover"), base_url=base_url)
        )
        raw_dur = _to_float(vid_obj.get("duration") or node.get("duration")) or 0.0
        if raw_dur > 1000.0:
            raw_dur = round(raw_dur / 1000.0, 2)
        stats = node.get("statistics") if isinstance(node.get("statistics"), dict) else (
            node.get("stats") if isinstance(node.get("stats"), dict) else {}
        )
        out.append(
            {
                "video_id": aweme_id,
                "title": str(node.get("desc") or node.get("title") or f"作品_{aweme_id[-6:]}").strip(),
                "share_url": f"https://www.douyin.com/video/{aweme_id}",
                "video_url": play_url,
                "cover_url": cover_url,
                "duration": raw_dur,
                "likes_text": _format_count_text(stats.get("digg_count") or stats.get("diggCount") or node.get("likes")),
                "play_text": _format_count_text(stats.get("play_count") or stats.get("playCount") or node.get("play_count")),
                "sales_text": _format_count_text(node.get("sales") or node.get("volume") or node.get("gmv")),
            }
        )
        return

    # Kuaishou public profile INIT_STATE / APOLLO_STATE photo item shape
    if photo_id and (node.get("caption") or node.get("photoUrl") or node.get("mainMvUrls")):
        play_url = _pick_first_url(node.get("photoUrl") or node.get("mainMvUrls"), base_url=base_url)
        cover_url = _pick_first_url(node.get("coverUrl") or node.get("poster") or node.get("headurls"), base_url=base_url)
        raw_dur = _to_float(node.get("duration")) or 0.0
        if raw_dur > 1000.0:
            raw_dur = round(raw_dur / 1000.0, 2)
        out.append(
            {
                "video_id": f"ks_{photo_id}",
                "title": str(node.get("caption") or node.get("title") or f"快手作品_{photo_id[-6:]}").strip(),
                "share_url": f"https://www.kuaishou.com/short-video/{photo_id}",
                "video_url": play_url,
                "cover_url": cover_url,
                "duration": raw_dur,
                "likes_text": _format_count_text(node.get("likeCount") or node.get("realLikeCount")),
                "play_text": _format_count_text(node.get("viewCount")),
                "sales_text": "",
            }
        )
        return

    for v in node.values():
        if isinstance(v, (dict, list)):
            _walk_json_for_videos(v, out, base_url=base_url, depth=depth + 1)


def _extract_balanced_json(html: str, marker: str) -> Any:
    idx = html.find(marker)
    if idx < 0:
        return None
    start = html.find("{", idx + len(marker))
    if start < 0 or (start - idx - len(marker)) > 120:
        return None
    depth = 0
    in_str = False
    esc = False
    end = -1
    limit = min(len(html), start + 900_000)
    for pos in range(start, limit):
        ch = html[pos]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = pos + 1
                    break
    if end <= start:
        return None
    try:
        return json.loads(html[start:end])
    except Exception:
        return None


def _fetch_public_page_videos(platform: str, url_or_id: str) -> list[dict[str, Any]]:
    """Best-effort public HTML extraction with domestic direct-connection fallback. Never fabricates items."""
    raw = str(url_or_id or "").strip()
    if not raw:
        return []
    url = ""
    if raw.lower().startswith(("http://", "https://")):
        url = raw
    elif platform == "douyin":
        aid = _extract_aweme_id(raw)
        if aid:
            url = f"https://www.iesdouyin.com/share/video/{aid}/"
        elif raw.startswith("MS4wLjABAAAA"):
            url = f"https://www.douyin.com/user/{raw}"
    if not url or _is_direct_video_file_url(url):
        return []

    host = (urllib.parse.urlparse(url).hostname or "").lower()
    is_domestic = any(tok in host for tok in _DOMESTIC_HOST_TOKENS)
    bypass_order = (True, False) if is_domestic else (False, True)

    html = ""
    final_url = url
    headers = {
        "User-Agent": _DESKTOP_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    for bypass in bypass_order:
        sess = requests.Session()
        if bypass:
            sess.trust_env = False
            sess.proxies = {"http": None, "https": None}  # type: ignore[assignment]
        try:
            resp = sess.get(url, headers=headers, timeout=(3.5, 6.0), allow_redirects=True)
            if resp.status_code == 200 and resp.text:
                html = resp.text[:1_500_000]
                final_url = str(resp.url or url)
                break
        except Exception:
            continue
        finally:
            sess.close()

    if not html:
        return []

    discovered: list[dict[str, Any]] = []

    # 1) RENDER_DATA script tag (URL-encoded JSON)
    m_render = re.search(r'<script[^>]+id=["\']RENDER_DATA["\'][^>]*>(.*?)</script>', html, re.DOTALL | re.IGNORECASE)
    if m_render:
        try:
            decoded_txt = urllib.parse.unquote(m_render.group(1).strip())
            _walk_json_for_videos(json.loads(decoded_txt), discovered, base_url=final_url)
        except Exception:
            pass

    # 2) __UNIVERSAL_DATA_FOR_REHYDRATION__ script tag
    m_univ = re.search(
        r'<script[^>]+id=["\']__UNIVERSAL_DATA_FOR_REHYDRATION__["\'][^>]*>(.*?)</script>',
        html,
        re.DOTALL | re.IGNORECASE,
    )
    if m_univ:
        try:
            _walk_json_for_videos(json.loads(m_univ.group(1).strip()), discovered, base_url=final_url)
        except Exception:
            pass

    # 3) Douyin _ROUTER_DATA / Kuaishou INIT_STATE & __APOLLO_STATE__ / Chanmama __NUXT__ or __NEXT_DATA__
    for marker in ("window._ROUTER_DATA", "window.INIT_STATE", "window.__APOLLO_STATE__", "__INITIAL_STATE__"):
        obj = _extract_balanced_json(html, marker)
        if obj is not None:
            _walk_json_for_videos(obj, discovered, base_url=final_url)

    m_next = re.search(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', html, re.DOTALL | re.IGNORECASE)
    if m_next:
        try:
            _walk_json_for_videos(json.loads(m_next.group(1).strip()), discovered, base_url=final_url)
        except Exception:
            pass

    # 4) Explicit OpenGraph video tag fallback (only when an actual og:video stream or video share ID exists)
    if not discovered:
        m_og_vid = re.search(r'<meta[^>]+property=["\']og:video(?::url)?["\'][^>]+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
        aid_final = _extract_aweme_id(final_url)
        if m_og_vid or aid_final:
            m_og_title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
            m_og_img = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
            vid_u = m_og_vid.group(1).strip() if m_og_vid else ""
            if vid_u or aid_final:
                discovered.append(
                    {
                        "video_id": aid_final or "",
                        "title": (m_og_title.group(1).strip() if m_og_title else f"公开作品_{aid_final[-6:] if aid_final else 'new'}"),
                        "share_url": final_url,
                        "video_url": vid_u,
                        "cover_url": m_og_img.group(1).strip() if m_og_img else "",
                    }
                )

    return discovered


_SINGLE_VIDEO_URL_RX = re.compile(
    r"(?:/video/\d+|/note/\d+|/short-video/[A-Za-z0-9_-]+|/share/video/\d+|v\.douyin\.com/|v\.kuaishou\.com/)",
    re.IGNORECASE,
)

_CONTAMINATED_NAV_TITLES = frozenset(
    {
        "去发品",
        "发ai视频",
        "发图文",
        "返回首页",
        "短视频运营",
        "抖店短视频运营 · 带货灵感视频",
    }
)


def is_single_video_url(url_str: str) -> bool:
    u = str(url_str or "").strip()
    return bool(u and _SINGLE_VIDEO_URL_RX.search(u))


def resolve_peer_patrol_url(platform: str, name: str, url_or_id: str) -> tuple[str, str]:
    """Resolve effective creator/shop patrol URL and mode (`'profile'` vs `'search'`).

    If `url_or_id` is empty or points to a single old video (`/video/12345`), automatically construct
    the creator/shop video search page so new uploads can actually be discovered!
    """
    raw_u = str(url_or_id or "").strip()
    clean_n = str(name or "").strip()
    plat = str(platform or "douyin").strip().lower()

    if raw_u.startswith(("http://", "https://")) and not is_single_video_url(raw_u):
        return raw_u, "profile"

    enc_n = urllib.parse.quote(clean_n) if clean_n else ""
    if "kuaishou" in plat or "jinniu" in plat:
        if raw_u and not raw_u.startswith(("http://", "https://")) and re.fullmatch(r"[A-Za-z0-9_-]{6,48}", raw_u):
            return f"https://www.kuaishou.com/profile/{raw_u}", "profile"
        return (f"https://www.kuaishou.com/search/video?searchKey={enc_n}" if enc_n else "https://www.kuaishou.com/"), "search"
    if "chanmama" in plat:
        return (f"https://www.chanmama.com/bloggerSearch?keyword={enc_n}" if enc_n else "https://www.chanmama.com/"), "search"
    if "wechat" in plat or "wx" in plat:
        return "https://ad.qq.com/cm/creative-assets?page=ADMUSE_INSPIRATION", "search"
    if raw_u and not raw_u.startswith(("http://", "https://")) and raw_u.startswith("MS4wLjAB"):
        return f"https://www.douyin.com/user/{raw_u}", "profile"
    if enc_n:
        return f"https://www.douyin.com/search/{enc_n}?type=video", "search"
    return (raw_u if raw_u.startswith(("http://", "https://")) else "https://www.douyin.com/"), "search"


# ==================== ShopMonitorEngine ====================
class ShopMonitorEngine:
    """Unified Chanmama-style Peer Shop/Creator Viral Monitor + Shunbao-style Ad Campaign Rule Monitor."""

    KEY_PEER_TARGETS = "monitor-peer-targets"
    KEY_PEER_VIDEOS = "monitor-peer-videos"
    KEY_AD_RULES = "monitor-ad-rules"
    KEY_EXEC_LOGS = "monitor-exec-logs"
    KEY_SCHEDULE = "monitor-schedule"

    def __init__(
        self,
        store: Store,
        radar_hub: Any = None,
        live_sniffer_cb: Callable[[str, str], dict[str, Any]] | None = None,
        ad_action_cb: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.store = store if store is not None else Store(DATA)
        self.radar_hub = radar_hub
        self.live_sniffer_cb = live_sniffer_cb
        self.ad_action_cb = ad_action_cb

        self._lock = threading.RLock()
        self._timer_stop_event: threading.Event | None = None
        self._timer_thread: threading.Thread | None = None
        self._auto_running: bool = False

    # -------------------- Internal Persistence Helpers --------------------
    def _load_list(self, key: str) -> list[dict[str, Any]]:
        raw = self.store.read(key, default=[])
        if not isinstance(raw, list):
            return []
        return [it for it in raw if isinstance(it, dict)]

    def _load_schedule_cfg(self) -> dict[str, Any]:
        raw = self.store.read(self.KEY_SCHEDULE, default={})
        if not isinstance(raw, dict):
            raw = {}
        iv = int(raw.get("interval_minutes") or 15)
        if iv <= 0:
            iv = 15
        running = bool(self._auto_running and self._timer_thread is not None and self._timer_thread.is_alive())
        return {
            "interval_minutes": iv,
            "auto_running": running,
            "last_tick_at": str(raw.get("last_tick_at") or ""),
        }

    def _save_schedule_cfg(self, interval_minutes: int, last_tick_at: str | None = None) -> dict[str, Any]:
        cur = self.store.read(self.KEY_SCHEDULE, default={})
        if not isinstance(cur, dict):
            cur = {}
        cur["interval_minutes"] = max(1, int(interval_minutes or 15))
        if last_tick_at is not None:
            cur["last_tick_at"] = str(last_tick_at)
        elif "last_tick_at" not in cur:
            cur["last_tick_at"] = ""
        self.store.write(self.KEY_SCHEDULE, cur)
        return self._load_schedule_cfg()

    @staticmethod
    def _is_contaminated_peer_video(pv: dict[str, Any], target_name_by_id: dict[str, str]) -> bool:
        """Detect records leaked from global `radar-items.json` (e.g. `抖店短视频运营 · 带货灵感视频` or `<OtherShop> · 爆款带货视频`)."""
        title_clean = str(pv.get("title") or "").strip()
        if not title_clean or title_clean.lower() in _CONTAMINATED_NAV_TITLES:
            return True
        tid = str(pv.get("target_id") or "")
        t_name = str(target_name_by_id.get(tid) or pv.get("target_name") or "").strip()
        m_shop_suffix = re.match(r"^(.+?)\s*·\s*爆款带货视频$", title_clean)
        if m_shop_suffix and t_name:
            other_shop = m_shop_suffix.group(1).strip()
            if other_shop and other_shop not in ("精选带货店铺", "--") and other_shop.lower() != t_name.lower() and t_name.lower() not in other_shop.lower():
                return True
        return False

    # -------------------- 1. Unified State --------------------
    def get_state(self) -> dict[str, Any]:
        with self._lock:
            peer_targets = self._load_list(self.KEY_PEER_TARGETS)
            raw_peer_videos = self._load_list(self.KEY_PEER_VIDEOS)[:MAX_PEER_VIDEOS]
            t_name_map = {str(t.get("id") or ""): str(t.get("name") or "") for t in peer_targets}
            purged_vids_by_tid: dict[str, set[str]] = {}
            peer_videos: list[dict[str, Any]] = []
            dirty_vids = False
            dirty_targets = False
            for pv in raw_peer_videos:
                if self._is_contaminated_peer_video(pv, t_name_map):
                    dirty_vids = True
                    ptid_bad = str(pv.get("target_id") or "")
                    pvid_bad = str(pv.get("video_id") or "")
                    if ptid_bad and pvid_bad:
                        purged_vids_by_tid.setdefault(ptid_bad, set()).add(pvid_bad)
                    continue
                peer_videos.append(pv)

            if purged_vids_by_tid:
                kept_by_tid: dict[str, list[dict[str, Any]]] = {}
                for pv in peer_videos:
                    kept_by_tid.setdefault(str(pv.get("target_id") or ""), []).append(pv)
                for t in peer_targets:
                    tid_cur = str(t.get("id") or "")
                    bad_set = purged_vids_by_tid.get(tid_cur)
                    if not bad_set:
                        continue
                    old_seen = [str(x) for x in (t.get("seen_video_ids") or []) if str(x)]
                    new_seen = [x for x in old_seen if x not in bad_set]
                    kept_list = kept_by_tid.get(tid_cur, [])
                    t["seen_video_ids"] = new_seen
                    t["total_videos_found"] = max(len(new_seen), len(kept_list))
                    t["new_count"] = sum(1 for v in kept_list if bool(v.get("is_new")))
                    dirty_targets = True

            for pv in peer_videos:
                lp = str(pv.get("local_path") or pv.get("local_video_path") or "").strip()
                if lp:
                    if Path(lp).is_file():
                        if pv.get("download_status") != "downloaded":
                            pv["download_status"] = "downloaded"
                            dirty_vids = True
                    else:
                        if pv.get("download_status") != "file_missing":
                            pv["download_status"] = "file_missing"
                            dirty_vids = True
                elif pv.get("download_status") not in ("pending", "", None):
                    pv["download_status"] = "pending"
                    dirty_vids = True
            if dirty_vids:
                self.store.write(self.KEY_PEER_VIDEOS, peer_videos)
            if dirty_targets:
                self.store.write(self.KEY_PEER_TARGETS, peer_targets)
            unread_new_count = sum(1 for v in peer_videos if bool(v.get("is_new")))
            ad_rules = self._load_list(self.KEY_AD_RULES)
            exec_logs = self._load_list(self.KEY_EXEC_LOGS)[:MAX_EXEC_LOGS]
            schedule = self._load_schedule_cfg()
            return {
                "ok": True,
                "peer_targets": peer_targets,
                "peer_videos": peer_videos,
                "unread_new_count": unread_new_count,
                "ad_rules": ad_rules,
                "exec_logs": exec_logs,
                "schedule": schedule,
            }

    def record_peer_video_downloads(self, downloaded_by_id: dict[str, str]) -> dict[str, Any]:
        """Persist local downloaded MP4 paths onto `peer_videos` so Peer Monitor renders emerald downloaded state."""
        if not downloaded_by_id:
            return self.get_state()
        with self._lock:
            peer_videos = self._load_list(self.KEY_PEER_VIDEOS)
            updated = 0
            for pv in peer_videos:
                vid_k = str(pv.get("id") or "")
                alt_k = str(pv.get("video_id") or "")
                hit_p = downloaded_by_id.get(vid_k) or downloaded_by_id.get(alt_k) or ""
                if hit_p and Path(hit_p).is_file():
                    resolved_s = str(Path(hit_p).resolve())
                    pv["local_path"] = resolved_s
                    pv["local_video_path"] = resolved_s
                    pv["download_status"] = "downloaded"
                    updated += 1
            if updated:
                self.store.write(self.KEY_PEER_VIDEOS, peer_videos[:MAX_PEER_VIDEOS])
        return {"ok": True, "updated_downloads": updated} | self.get_state()

    def verify_peer_video_file(self, video_id: str, fallback_path: str = "") -> dict[str, Any]:
        """Verify local file existence for a Peer Monitor video; mark `file_missing` immediately if deleted on disk."""
        vid = str(video_id or "").strip()
        with self._lock:
            peer_videos = self._load_list(self.KEY_PEER_VIDEOS)
            hit = next((pv for pv in peer_videos if str(pv.get("id") or "") == vid or str(pv.get("video_id") or "") == vid), None)
            cand_p = str((hit or {}).get("local_path") or (hit or {}).get("local_video_path") or fallback_path or "").strip()
            if cand_p and Path(cand_p).is_file():
                rp = str(Path(cand_p).resolve())
                if hit is not None and hit.get("download_status") != "downloaded":
                    hit["local_path"] = rp
                    hit["download_status"] = "downloaded"
                    self.store.write(self.KEY_PEER_VIDEOS, peer_videos[:MAX_PEER_VIDEOS])
                return {"ok": True, "exists": True, "path": rp, "status": "downloaded"}
            if hit is not None:
                hit["download_status"] = "file_missing"
                self.store.write(self.KEY_PEER_VIDEOS, peer_videos[:MAX_PEER_VIDEOS])
            return {"ok": True, "exists": False, "path": cand_p, "status": "file_missing"}

    def find_peer_video(self, video_id: str) -> dict[str, Any] | None:
        vid = str(video_id or "").strip()
        if not vid:
            return None
        with self._lock:
            peer_videos = self._load_list(self.KEY_PEER_VIDEOS)
            hit = next(
                (pv for pv in peer_videos if str(pv.get("id") or "") == vid or str(pv.get("video_id") or "") == vid),
                None,
            )
            return copy.deepcopy(hit) if hit is not None else None

    def patch_peer_video(self, video_id: str, patch: dict[str, Any]) -> bool:
        vid = str(video_id or "").strip()
        if not vid or not patch:
            return False
        with self._lock:
            peer_videos = self._load_list(self.KEY_PEER_VIDEOS)
            changed = False
            for pv in peer_videos:
                if str(pv.get("id") or "") == vid or str(pv.get("video_id") or "") == vid:
                    for k, v in patch.items():
                        if v and pv.get(k) != v:
                            pv[k] = v
                            changed = True
                    break
            if changed:
                self.store.write(self.KEY_PEER_VIDEOS, peer_videos[:MAX_PEER_VIDEOS])
            return changed

    def update_peer_video_duration(self, video_id: str, duration_sec: float) -> dict[str, Any]:
        dur = round(max(0.0, float(duration_sec or 0.0)), 1)
        if dur <= 0.2:
            return {"updated": False}
        updated = self.patch_peer_video(video_id, {"duration": dur})
        return {"updated": updated, "item_id": video_id, "duration": dur}

    # -------------------- 2. Peer Shop / Creator Viral Monitor --------------------
    def add_peer_target(
        self,
        name: str,
        platform: str = "douyin",
        url_or_id: str = "",
        category: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        clean_url, author_hint = _clean_url_or_id(url_or_id)
        clean_name = str(name or "").strip() or author_hint
        eff_platform = detect_peer_platform(clean_url or url_or_id, fallback=platform)
        plat_label = PEER_PLATFORMS.get(eff_platform, PEER_PLATFORMS["douyin"])

        if not clean_name and not clean_url:
            raise ValueError("请填写同行店铺/达人名称或主页链接")
        if not clean_name:
            tail = clean_url.rstrip("/").split("/")[-1].split("?")[0][:24] or uuid.uuid4().hex[:6]
            clean_name = f"{plat_label}_{tail}"

        norm_key = _normalize_target_key(clean_url)
        clean_cat = str(category or "").strip()
        clean_note = str(note or "").strip()

        with self._lock:
            targets = self._load_list(self.KEY_PEER_TARGETS)
            for existing in targets:
                ex_key = _normalize_target_key(str(existing.get("url_or_id") or ""))
                same_url = bool(norm_key and ex_key and norm_key == ex_key)
                same_name = (
                    str(existing.get("platform") or "") == eff_platform
                    and str(existing.get("name") or "").strip().lower() == clean_name.lower()
                )
                if same_url or same_name:
                    if clean_url and not existing.get("url_or_id"):
                        existing["url_or_id"] = clean_url
                    if clean_cat:
                        existing["category"] = clean_cat
                    if clean_note:
                        existing["note"] = clean_note
                    existing["platform"] = eff_platform
                    existing["platform_label"] = plat_label
                    existing["enabled"] = True
                    self.store.write(self.KEY_PEER_TARGETS, targets)
                    return {"ok": True, "target": copy.deepcopy(existing), "duplicated": True} | self.get_state()

            new_target: dict[str, Any] = {
                "id": f"peer_{uuid.uuid4().hex[:10]}",
                "name": clean_name,
                "platform": eff_platform,
                "platform_label": plat_label,
                "url_or_id": clean_url,
                "category": clean_cat,
                "note": clean_note,
                "enabled": True,
                "seen_video_ids": [],
                "total_videos_found": 0,
                "new_count": 0,
                "last_checked_at": "",
                "last_status": "待巡检",
                "created_at": now_iso(),
            }
            targets.append(new_target)
            self.store.write(self.KEY_PEER_TARGETS, targets)
            return {"ok": True, "target": copy.deepcopy(new_target), "duplicated": False} | self.get_state()

    def remove_peer_target(self, target_id: str) -> dict[str, Any]:
        tid = str(target_id or "").strip()
        with self._lock:
            targets = self._load_list(self.KEY_PEER_TARGETS)
            kept = [t for t in targets if str(t.get("id") or "") != tid]
            removed = len(kept) != len(targets)
            if removed:
                self.store.write(self.KEY_PEER_TARGETS, kept)
            return {"ok": True, "removed": removed, "target_id": tid} | self.get_state()

    def toggle_peer_target(self, target_id: str, enabled: bool | None = None) -> dict[str, Any]:
        tid = str(target_id or "").strip()
        with self._lock:
            targets = self._load_list(self.KEY_PEER_TARGETS)
            found = next((t for t in targets if str(t.get("id") or "") == tid), None)
            if found is None:
                raise ValueError(f"未找到同行监控目标: {tid}")
            found["enabled"] = (not bool(found.get("enabled", True))) if enabled is None else bool(enabled)
            self.store.write(self.KEY_PEER_TARGETS, targets)
            return {"ok": True, "target": copy.deepcopy(found)} | self.get_state()

    def _collect_radar_matching_items(self, target: dict[str, Any]) -> list[dict[str, Any]]:
        if self.radar_hub is None:
            return []
        try:
            if hasattr(self.radar_hub, "_load_items") and callable(self.radar_hub._load_items):
                radar_items = self.radar_hub._load_items()
            elif hasattr(self.radar_hub, "store") and isinstance(self.radar_hub.store, Store):
                radar_items = self.radar_hub.store.read("radar-items", default=[])
            else:
                return []
        except Exception:
            return []

        if not isinstance(radar_items, list):
            return []
        t_name = str(target.get("name") or "").strip().lower()
        raw_t_url = str(target.get("url_or_id") or "").strip()
        t_url_key = _normalize_target_key(raw_t_url) if (raw_t_url and not is_single_video_url(raw_t_url)) else ""
        matched: list[dict[str, Any]] = []
        for it in radar_items:
            if not isinstance(it, dict):
                continue
            title_v = str(it.get("title") or "").strip()
            if title_v.lower() in _CONTAMINATED_NAV_TITLES:
                continue
            author = str(it.get("author_or_shop") or "").strip().lower()
            if author in ("", "--", "精选带货店铺"):
                author = ""
            sh_key = _normalize_target_key(str(it.get("share_url") or ""))
            name_hit = bool(t_name and author and (t_name == author or (len(t_name) >= 2 and t_name in author)))
            url_hit = bool(t_url_key and sh_key and t_url_key == sh_key)
            if name_hit or url_hit:
                matched.append(
                    {
                        "video_id": str(it.get("aweme_id") or it.get("video_id") or ""),
                        "title": str(it.get("title") or ""),
                        "share_url": str(it.get("share_url") or ""),
                        "video_url": str(it.get("video_url") or ""),
                        "cover_url": str(it.get("cover_url") or ""),
                        "duration": float(it.get("duration") or 0.0),
                        "sales_text": str(it.get("sales_or_cost") or it.get("sales_text") or ""),
                        "likes_text": str(it.get("likes") or it.get("likes_text") or ""),
                        "play_text": str(it.get("play_text") or ""),
                        "decode_key": str(it.get("decode_key") or ""),
                    }
                )
        return matched

    @staticmethod
    def _normalize_discovered_video(
        raw: dict[str, Any],
        target: dict[str, Any],
        discovered_at: str,
    ) -> tuple[str, dict[str, Any]] | None:
        share_url = str(raw.get("share_url") or raw.get("url") or "").strip()
        video_url = str(raw.get("video_url") or raw.get("play_url") or raw.get("media_url") or "").strip()
        if video_url.lower().startswith("blob:"):
            video_url = ""
        title = re.sub(r"\s+", " ", str(raw.get("title") or raw.get("desc") or raw.get("caption") or "")).strip()
        explicit_vid = str(
            raw.get("video_id")
            or raw.get("aweme_id")
            or raw.get("photo_id")
            or raw.get("photoId")
            or raw.get("item_id")
            or ""
        ).strip()
        if not explicit_vid:
            explicit_vid = _extract_aweme_id(share_url) or _extract_aweme_id(video_url)

        if not any((explicit_vid, share_url, video_url, title)):
            return None

        if not share_url and explicit_vid and re.fullmatch(r"\d{15,22}", explicit_vid):
            share_url = f"https://www.douyin.com/video/{explicit_vid}"

        if explicit_vid:
            dedup_id = explicit_vid
        else:
            basis = f"{_normalize_media_url(share_url)}|{_normalize_media_url(video_url)}|{title.lower()}"
            dedup_id = "sha1_" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]

        plat = str(target.get("platform") or "douyin")
        plat_lbl = str(target.get("platform_label") or PEER_PLATFORMS.get(plat, "抖音同行"))
        if not title:
            title = f"{target.get('name', plat_lbl)}_上新_{dedup_id[-6:]}"

        dur = _to_float(raw.get("duration")) or 0.0
        if dur > 1000.0 and raw.get("duration_ms"):
            dur = round(dur / 1000.0, 2)

        record: dict[str, Any] = {
            "id": str(raw.get("id") or f"pvid_{uuid.uuid4().hex[:10]}"),
            "video_id": dedup_id,
            "target_id": str(target.get("id") or ""),
            "target_name": str(target.get("name") or ""),
            "platform": plat,
            "platform_label": plat_lbl,
            "title": title[:160],
            "share_url": share_url,
            "video_url": video_url,
            "cover_url": str(raw.get("cover_url") or raw.get("cover") or "").strip(),
            "duration": round(float(dur), 2),
            "sales_text": _format_count_text(raw.get("sales_text") or raw.get("sales_or_cost") or raw.get("sales")),
            "likes_text": _format_count_text(raw.get("likes_text") or raw.get("likes") or raw.get("digg_count")),
            "play_text": _format_count_text(raw.get("play_text") or raw.get("plays") or raw.get("play_count")),
            "decode_key": str(raw.get("decode_key") or raw.get("decrypt_key") or "").strip(),
            "is_new": True,
            "discovered_at": discovered_at,
        }
        return dedup_id, record

    def check_peer_targets(
        self,
        target_id: str = "",
        injected_items: list[dict[str, Any]] | None = None,
        on_progress: Callable[..., Any] | None = None,
        auto_pop_login: bool = True,
    ) -> dict[str, Any]:
        tid = str(target_id or "").strip()
        checked_at = now_iso()

        # Sanitize any legacy leaked records before snapshot
        self.get_state()

        with self._lock:
            all_targets = self._load_list(self.KEY_PEER_TARGETS)
            if tid:
                selected_ids = {str(t.get("id")) for t in all_targets if str(t.get("id") or "") == tid}
                if not selected_ids:
                    raise ValueError(f"未找到同行监控目标: {tid}")
            else:
                selected_ids = {str(t.get("id")) for t in all_targets if bool(t.get("enabled", True))}
            targets_snapshot = [copy.deepcopy(t) for t in all_targets if str(t.get("id")) in selected_ids]

        total_targets = len(targets_snapshot)
        if total_targets == 0:
            return {
                "ok": True,
                "checked_targets": 0,
                "new_videos_count": 0,
                "checked_at": checked_at,
                "need_login": False,
                "opened_builtin_login": False,
            } | self.get_state()

        # Perform network / live-sniffer discovery outside lock so UI state reads never block
        discovered_by_tid: dict[str, list[dict[str, Any]]] = {}
        need_login_by_tid: dict[str, dict[str, Any]] = {}
        upgraded_home_by_tid: dict[str, str] = {}
        any_opened_builtin_login = False

        for idx, t_snap in enumerate(targets_snapshot, start=1):
            cur_tid = str(t_snap["id"])
            t_name_clean = str(t_snap.get("name") or "").strip()
            t_plat = str(t_snap.get("platform") or "douyin")
            raw_url_or_id = str(t_snap.get("url_or_id") or "")
            eff_url, patrol_mode = resolve_peer_patrol_url(t_plat, t_name_clean, raw_url_or_id)

            _emit_progress(
                on_progress,
                int(round(10 + 75 * (idx - 1) / max(1, total_targets))),
                f"正在巡检同行 [{t_name_clean}] ({idx}/{total_targets})…",
                idx - 1,
                total_targets,
            )
            candidates: list[dict[str, Any]] = []
            target_need_login = False
            if injected_items is not None:
                for raw_it in injected_items:
                    if not isinstance(raw_it, dict):
                        continue
                    item_tid = str(raw_it.get("target_id") or "").strip()
                    if item_tid and item_tid != cur_tid:
                        continue
                    candidates.append(raw_it)
            else:
                if callable(self.live_sniffer_cb):
                    try:
                        try:
                            sn_res = self.live_sniffer_cb(
                                t_plat,
                                eff_url,
                                {**t_snap, "effective_url": eff_url, "patrol_mode": patrol_mode, "auto_pop_login": auto_pop_login},
                            )
                        except TypeError:
                            sn_res = self.live_sniffer_cb(t_plat, eff_url)
                        if isinstance(sn_res, dict):
                            if sn_res.get("need_login"):
                                target_need_login = True
                                any_opened_builtin_login = any_opened_builtin_login or bool(sn_res.get("opened_builtin_login"))
                                need_login_by_tid[cur_tid] = {
                                    "platform": str(sn_res.get("platform") or t_plat),
                                    "platform_label": str(sn_res.get("platform_label") or t_snap.get("platform_label") or PEER_PLATFORMS.get(t_plat, "对应平台")),
                                    "url": str(sn_res.get("url") or eff_url),
                                    "opened_builtin_login": bool(sn_res.get("opened_builtin_login")),
                                }
                            disc_home = str(sn_res.get("discovered_home_url") or "").strip()
                            if disc_home.startswith(("http://", "https://")) and (not raw_url_or_id or is_single_video_url(raw_url_or_id)):
                                upgraded_home_by_tid[cur_tid] = disc_home
                            arr = sn_res.get("items") or sn_res.get("videos") or sn_res.get("data") or []
                            if isinstance(arr, list):
                                candidates.extend(x for x in arr if isinstance(x, dict))
                        elif isinstance(sn_res, list):
                            candidates.extend(x for x in sn_res if isinstance(x, dict))
                    except Exception:
                        pass

                if not target_need_login:
                    if raw_url_or_id and not is_single_video_url(raw_url_or_id):
                        http_items = _fetch_public_page_videos(t_plat, raw_url_or_id)
                        if http_items:
                            candidates.extend(http_items)

                    radar_matched = self._collect_radar_matching_items(t_snap)
                    if radar_matched:
                        candidates.extend(radar_matched)

                # Filter out navigation junk & unrelated authors on search pages
                filtered_cands: list[dict[str, Any]] = []
                t_low = t_name_clean.lower()
                for c_it in candidates:
                    c_title = str(c_it.get("title") or c_it.get("desc") or "").strip()
                    if c_title.lower() in _CONTAMINATED_NAV_TITLES:
                        continue
                    c_author = str(c_it.get("author_or_shop") or c_it.get("author") or c_it.get("shop_name") or "").strip()
                    if c_author in ("--", "精选带货店铺"):
                        c_author = ""
                    card_txt = str(c_it.get("card_text") or "").strip()
                    combined_ctx = f"{c_author} {c_title} {card_txt}".lower()
                    if t_low:
                        if patrol_mode == "search":
                            if t_low not in combined_ctx:
                                continue
                            m_other = re.match(r"^(.+?)\s*·\s*爆款带货视频$", c_title)
                            if m_other and t_low not in m_other.group(1).strip().lower():
                                continue
                        elif c_author:
                            ca_low = c_author.lower()
                            if t_low not in ca_low and ca_low not in t_low and t_low not in card_txt.lower():
                                continue
                    filtered_cands.append(c_it)
                candidates = filtered_cands

            discovered_by_tid[cur_tid] = candidates

        new_videos_count = 0
        radar_sync_batches: list[tuple[str, list[dict[str, Any]]]] = []

        with self._lock:
            targets = self._load_list(self.KEY_PEER_TARGETS)
            peer_videos = self._load_list(self.KEY_PEER_VIDEOS)
            all_prepended: list[dict[str, Any]] = []

            for t in targets:
                cur_tid = str(t.get("id") or "")
                if cur_tid not in discovered_by_tid:
                    continue

                if cur_tid in upgraded_home_by_tid:
                    t["url_or_id"] = upgraded_home_by_tid[cur_tid]

                raw_cands = discovered_by_tid[cur_tid]
                seen_list = [str(x) for x in (t.get("seen_video_ids") or []) if str(x)]
                seen_set = set(seen_list)
                valid_count = 0
                target_new_records: list[dict[str, Any]] = []
                radar_batch: list[dict[str, Any]] = []

                for cand in raw_cands:
                    norm_pair = self._normalize_discovered_video(cand, t, checked_at)
                    if norm_pair is None:
                        continue
                    valid_count += 1
                    dedup_id, rec = norm_pair
                    if dedup_id in seen_set:
                        continue
                    seen_set.add(dedup_id)
                    seen_list.append(dedup_id)
                    target_new_records.append(rec)
                    radar_batch.append(
                        {
                            "title": rec["title"],
                            "share_url": rec["share_url"],
                            "video_url": rec["video_url"],
                            "cover_url": rec["cover_url"],
                            "duration": rec["duration"],
                            "likes": rec["likes_text"],
                            "sales_or_cost": rec["sales_text"],
                            "author_or_shop": rec["target_name"],
                            "aweme_id": dedup_id if re.fullmatch(r"\d{15,22}", dedup_id) else "",
                        }
                    )

                t["last_checked_at"] = checked_at
                t["seen_video_ids"] = seen_list[-MAX_SEEN_VIDEO_IDS:]

                if cur_tid in need_login_by_tid and valid_count == 0:
                    nl_meta = need_login_by_tid[cur_tid]
                    t["last_status"] = f"未登录【{nl_meta['platform_label']}】：已弹内置浏览器，请登录一次留存 Cookie"
                elif valid_count == 0:
                    t["last_status"] = "暂未发现公开新作品（建议在内置浏览器确认已登录该平台）"
                else:
                    added_n = len(target_new_records)
                    new_videos_count += added_n
                    t["total_videos_found"] = max(len(t["seen_video_ids"]), int(t.get("total_videos_found") or 0) + added_n)
                    t["new_count"] = int(t.get("new_count") or 0) + added_n
                    t["last_status"] = (
                        f"发现 {added_n} 条新爆款（本次识别 {valid_count} 条）"
                        if added_n > 0
                        else f"巡检正常，暂无新上新（已识别 {valid_count} 条）"
                    )
                    if target_new_records:
                        all_prepended.extend(target_new_records)
                    if radar_batch:
                        radar_plat = str(t.get("platform") or "douyin")
                        if radar_plat not in ("qianchuan", "compass", "buyin", "kuaishou_jinniu", "wechat_channels", "chanmama", "douyin"):
                            radar_plat = "douyin"
                        radar_sync_batches.append((radar_plat, radar_batch))

            if all_prepended:
                peer_videos = (all_prepended + peer_videos)[:MAX_PEER_VIDEOS]
                # Keep target new_count strictly consistent with retained unread videos
                unread_by_tid: dict[str, int] = {}
                for pv in peer_videos:
                    if pv.get("is_new"):
                        ptid = str(pv.get("target_id") or "")
                        unread_by_tid[ptid] = unread_by_tid.get(ptid, 0) + 1
                for t in targets:
                    t["new_count"] = unread_by_tid.get(str(t.get("id") or ""), 0)
                self.store.write(self.KEY_PEER_VIDEOS, peer_videos)

            self.store.write(self.KEY_PEER_TARGETS, targets)

        if radar_sync_batches and self.radar_hub is not None and hasattr(self.radar_hub, "ingest_sniffed_items"):
            for r_plat, r_items in radar_sync_batches:
                try:
                    self.radar_hub.ingest_sniffed_items({"items": r_items}, platform=r_plat)
                except Exception:
                    pass

        need_login_flag = bool(need_login_by_tid and new_videos_count == 0)
        login_plat_labels = sorted({m["platform_label"] for m in need_login_by_tid.values()})
        login_msg = (
            f"检测到【{' / '.join(login_plat_labels)}】尚未登录：已自动弹出内置常驻浏览器，请扫码登录一次（Cookie 永久保存，登录后再点「巡检」即可直接调用）"
            if need_login_flag
            else ""
        )
        _emit_progress(
            on_progress,
            100,
            login_msg if need_login_flag else f"同行巡检完成：新增 {new_videos_count} 条视频",
            total_targets,
            total_targets,
        )
        return {
            "ok": True,
            "checked_targets": total_targets,
            "new_videos_count": new_videos_count,
            "checked_at": checked_at,
            "need_login": need_login_flag,
            "opened_builtin_login": bool(any_opened_builtin_login),
            "login_platforms": login_plat_labels,
            "login_message": login_msg,
        } | self.get_state()

    def mark_peer_videos_read(
        self,
        video_ids: list[str] | None = None,
        target_id: str = "",
    ) -> dict[str, Any]:
        tid = str(target_id or "").strip()
        id_set = {str(x).strip() for x in (video_ids or []) if str(x).strip()}

        with self._lock:
            peer_videos = self._load_list(self.KEY_PEER_VIDEOS)
            targets = self._load_list(self.KEY_PEER_TARGETS)
            marked = 0

            for pv in peer_videos:
                if not pv.get("is_new"):
                    continue
                match_vid = (not id_set) or (str(pv.get("id") or "") in id_set) or (str(pv.get("video_id") or "") in id_set)
                match_tid = (not tid) or (str(pv.get("target_id") or "") == tid)
                if match_vid and match_tid:
                    pv["is_new"] = False
                    marked += 1

            unread_by_tid: dict[str, int] = {}
            for pv in peer_videos:
                if pv.get("is_new"):
                    ptid = str(pv.get("target_id") or "")
                    unread_by_tid[ptid] = unread_by_tid.get(ptid, 0) + 1

            for t in targets:
                cur_tid = str(t.get("id") or "")
                if not id_set and (not tid or cur_tid == tid):
                    t["new_count"] = 0
                else:
                    t["new_count"] = unread_by_tid.get(cur_tid, 0)

            self.store.write(self.KEY_PEER_VIDEOS, peer_videos[:MAX_PEER_VIDEOS])
            self.store.write(self.KEY_PEER_TARGETS, targets)
            return {"ok": True, "marked_count": marked} | self.get_state()

    def delete_peer_videos(
        self,
        video_ids: list[str] | None = None,
        clear_all: bool = False,
    ) -> dict[str, Any]:
        """Batch delete checked peer monitor videos and recompute unread badges per peer."""
        id_set = {str(x).strip() for x in (video_ids or []) if str(x).strip()}
        with self._lock:
            peer_videos = self._load_list(self.KEY_PEER_VIDEOS)
            targets = self._load_list(self.KEY_PEER_TARGETS)
            if clear_all:
                kept: list[dict[str, Any]] = []
            else:
                kept = [
                    pv
                    for pv in peer_videos
                    if str(pv.get("id") or "") not in id_set and str(pv.get("video_id") or "") not in id_set
                ]
            removed = len(peer_videos) - len(kept)

            unread_by_tid: dict[str, int] = {}
            for pv in kept:
                if pv.get("is_new"):
                    ptid = str(pv.get("target_id") or "")
                    unread_by_tid[ptid] = unread_by_tid.get(ptid, 0) + 1
            for t in targets:
                t["new_count"] = unread_by_tid.get(str(t.get("id") or ""), 0)

            self.store.write(self.KEY_PEER_VIDEOS, kept[:MAX_PEER_VIDEOS])
            self.store.write(self.KEY_PEER_TARGETS, targets)
            return {"ok": True, "removed": removed} | self.get_state()

    # -------------------- 3. Shunbao-Style Ad Campaign Auto-Monitor --------------------
    def save_ad_rule(self, rule: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(rule, dict):
            raise ValueError("盯盘规则格式错误，需传入字典对象")

        raw_id = str(rule.get("id") or "").strip()
        platform = str(rule.get("platform") or "qianchuan").strip().lower()
        if platform not in AD_PLATFORMS:
            platform = "qianchuan"

        match_mode = "any" if str(rule.get("match_mode") or "all").strip().lower() == "any" else "all"
        raw_conds = rule.get("conditions")
        if not isinstance(raw_conds, list) or not raw_conds:
            raise ValueError("每条盯盘规则需配置 1~6 个触发条件")

        norm_conds: list[dict[str, Any]] = []
        for c in raw_conds[:6]:
            if not isinstance(c, dict):
                continue
            metric = str(c.get("metric") or "cost").strip().lower()
            if metric not in AD_METRICS:
                raise ValueError(f"不支持的监控指标: {metric}")
            op = _OP_ALIASES.get(str(c.get("op") or "gt").strip().lower(), "")
            if not op:
                raise ValueError(f"不支持的比较运算符: {c.get('op')}")
            val = _to_float(c.get("value"))
            if val is None:
                raise ValueError(f"指标 {metric} 的阈值无效: {c.get('value')}")
            norm_conds.append({"metric": metric, "op": op, "value": float(val)})

        if not norm_conds:
            raise ValueError("每条盯盘规则需配置至少 1 个有效触发条件")

        action = str(rule.get("action") or "pause_plan").strip().lower()
        if action not in AD_ACTIONS:
            action = "pause_plan"
        action_value = float(_to_float(rule.get("action_value")) or 0.0)

        group_name = str(rule.get("group_name") or "").strip() or "默认分组"
        plan_scope = rule.get("plan_scope") if rule.get("plan_scope") is not None else "all_active"
        if isinstance(plan_scope, str):
            plan_scope = plan_scope.strip() or "all_active"
        plan_ids = [str(x).strip() for x in (rule.get("plan_ids") or []) if str(x).strip()] if isinstance(rule.get("plan_ids"), list) else []
        plan_keyword = str(rule.get("plan_keyword") or "").strip()

        custom_name = str(rule.get("name") or "").strip()
        eff_name = custom_name or build_ad_rule_auto_name(
            conditions=norm_conds,
            match_mode=match_mode,
            action=action,
            action_value=action_value,
        )

        with self._lock:
            rules = self._load_list(self.KEY_AD_RULES)
            existing = next((r for r in rules if raw_id and str(r.get("id") or "") == raw_id), None)

            stop_after_hit = (
                bool(rule["stop_after_hit"])
                if "stop_after_hit" in rule
                else (bool(existing.get("stop_after_hit", True)) if existing else True)
            )
            enabled = (
                bool(rule["enabled"])
                if "enabled" in rule
                else (bool(existing.get("enabled", True)) if existing else True)
            )

            record: dict[str, Any] = {
                "id": raw_id or f"rule_{uuid.uuid4().hex[:10]}",
                "name": eff_name,
                "group_name": group_name,
                "platform": platform,
                "platform_label": AD_PLATFORMS[platform],
                "match_mode": match_mode,
                "conditions": norm_conds,
                "action": action,
                "action_label": _format_action_label(action, action_value),
                "action_value": action_value,
                "plan_scope": plan_scope,
                "plan_ids": plan_ids,
                "plan_keyword": plan_keyword,
                "stop_after_hit": stop_after_hit,
                "enabled": enabled,
                "last_checked_at": str((existing or {}).get("last_checked_at") or rule.get("last_checked_at") or ""),
                "last_triggered_at": str((existing or {}).get("last_triggered_at") or rule.get("last_triggered_at") or ""),
                "hit_count": int((existing or {}).get("hit_count") or rule.get("hit_count") or 0),
                "created_at": str((existing or {}).get("created_at") or now_iso()),
                "updated_at": now_iso(),
            }

            if existing is not None:
                existing.clear()
                existing.update(record)
            else:
                rules.append(record)

            self.store.write(self.KEY_AD_RULES, rules)
            return {"ok": True, "rule": copy.deepcopy(record)} | self.get_state()

    def toggle_ad_rule(self, rule_id: str, enabled: bool | None = None) -> dict[str, Any]:
        rid = str(rule_id or "").strip()
        with self._lock:
            rules = self._load_list(self.KEY_AD_RULES)
            found = next((r for r in rules if str(r.get("id") or "") == rid), None)
            if found is None:
                raise ValueError(f"未找到盯盘规则: {rid}")
            found["enabled"] = (not bool(found.get("enabled", True))) if enabled is None else bool(enabled)
            found["updated_at"] = now_iso()
            self.store.write(self.KEY_AD_RULES, rules)
            return {"ok": True, "rule": copy.deepcopy(found)} | self.get_state()

    def delete_ad_rule(self, rule_id: str) -> dict[str, Any]:
        rid = str(rule_id or "").strip()
        with self._lock:
            rules = self._load_list(self.KEY_AD_RULES)
            kept = [r for r in rules if str(r.get("id") or "") != rid]
            deleted = len(kept) != len(rules)
            if deleted:
                self.store.write(self.KEY_AD_RULES, kept)
            return {"ok": True, "deleted": deleted, "rule_id": rid} | self.get_state()

    def clear_exec_logs(self) -> dict[str, Any]:
        with self._lock:
            self.store.write(self.KEY_EXEC_LOGS, [])
            return {"ok": True} | self.get_state()

    @staticmethod
    def _plan_matches_rule_scope(rule: dict[str, Any], plan: dict[str, Any]) -> bool:
        plan_plat = str(plan.get("platform") or "").strip().lower()
        rule_plat = str(rule.get("platform") or "qianchuan").strip().lower()
        if plan_plat and plan_plat != rule_plat:
            return False

        status = str(plan.get("status") or "").strip().lower()
        if status and status in _INACTIVE_PLAN_STATUSES:
            return False

        pid = str(plan.get("plan_id") or plan.get("id") or "").strip()
        pname = str(plan.get("plan_name") or plan.get("name") or "").strip()

        explicit_ids = [str(x).strip() for x in (rule.get("plan_ids") or []) if str(x).strip()]
        if explicit_ids and pid not in explicit_ids:
            return False

        explicit_kw = str(rule.get("plan_keyword") or "").strip().lower()
        if explicit_kw and (explicit_kw not in pname.lower() and explicit_kw not in pid.lower()):
            return False

        scope = rule.get("plan_scope", "all_active")
        if isinstance(scope, list):
            scope_ids = {str(x).strip() for x in scope if str(x).strip()}
            return (not scope_ids) or (pid in scope_ids)
        if isinstance(scope, dict):
            s_ids = {str(x).strip() for x in (scope.get("plan_ids") or []) if str(x).strip()}
            s_kw = str(scope.get("plan_keyword") or scope.get("keyword") or "").strip().lower()
            if s_ids and pid not in s_ids:
                return False
            if s_kw and (s_kw not in pname.lower() and s_kw not in pid.lower()):
                return False
            return True

        scope_str = str(scope or "all_active").strip()
        if scope_str in ("", "all_active", "all"):
            return True
        if scope_str.startswith("ids:"):
            ids_set = {x.strip() for x in scope_str[4:].split(",") if x.strip()}
            return pid in ids_set
        if scope_str.startswith("keyword:"):
            kw = scope_str[8:].strip().lower()
            return (not kw) or (kw in pname.lower()) or (kw in pid.lower())

        csv_tokens = [x.strip() for x in scope_str.split(",") if x.strip()]
        if len(csv_tokens) > 1 and pid in csv_tokens:
            return True
        return (pid == scope_str) or (scope_str.lower() in pname.lower())

    @staticmethod
    def _extract_plan_metric(plan: dict[str, Any], metric: str) -> float | None:
        val = _to_float(plan.get(metric))
        if val is not None:
            return val
        alias_map: dict[str, tuple[str, ...]] = {
            "roi": ("net_roi", "pay_roi", "prepay_and_pay_order_roi"),
            "cost": ("stat_cost", "spend", "total_cost"),
            "ctr": ("click_rate",),
            "orders": ("pay_order_count", "order_count", "convert_cnt"),
            "order_cost": ("cpa", "convert_cost", "pay_order_cost"),
        }
        for alt_k in alias_map.get(metric, ()):
            alt_val = _to_float(plan.get(alt_k))
            if alt_val is not None:
                return alt_val
        if metric == "order_cost":
            cost = _to_float(plan.get("cost") if plan.get("cost") is not None else plan.get("stat_cost"))
            orders = _to_float(plan.get("orders") if plan.get("orders") is not None else plan.get("pay_order_count"))
            if cost is not None and orders is not None and orders > 0:
                return cost / orders
        return None

    @classmethod
    def _eval_single_condition(cls, cond: dict[str, Any], plan: dict[str, Any]) -> bool:
        metric = str(cond.get("metric") or "").strip().lower()
        op = _OP_ALIASES.get(str(cond.get("op") or "gt").strip().lower(), "gt")
        threshold = _to_float(cond.get("value"))
        actual = cls._extract_plan_metric(plan, metric)
        if actual is None or threshold is None:
            return False
        if op == "gt":
            return actual > threshold
        if op == "gte":
            return actual >= threshold
        if op == "lt":
            return actual < threshold
        if op == "lte":
            return actual <= threshold
        return False

    @classmethod
    def _summarize_plan_metrics(cls, plan: dict[str, Any]) -> str:
        parts: list[str] = []
        for m_key in ("cost", "roi", "order_cost", "ctr", "orders"):
            val = cls._extract_plan_metric(plan, m_key)
            if val is None:
                continue
            label = AD_METRICS[m_key]["label"]
            parts.append(f"{label} {_format_condition_value(m_key, val)}")
        return " · ".join(parts)

    def evaluate_ad_rules(
        self,
        plans_snapshot: list[dict[str, Any]] | None = None,
        rule_id: str = "",
        auto_pop_login: bool = True,
    ) -> dict[str, Any]:
        rid = str(rule_id or "").strip()
        plans: list[dict[str, Any]] = []
        ad_need_login = False
        ad_opened_builtin = False
        ad_login_plat = ""

        if plans_snapshot is None:
            if callable(self.live_sniffer_cb):
                try:
                    try:
                        sn = self.live_sniffer_cb("ad_plans", "", {"auto_pop_login": auto_pop_login})
                    except TypeError:
                        sn = self.live_sniffer_cb("ad_plans", "")
                    if isinstance(sn, dict):
                        ad_need_login = bool(sn.get("need_login"))
                        ad_opened_builtin = bool(sn.get("opened_builtin_login"))
                        ad_login_plat = str(sn.get("platform_label") or "")
                        arr = sn.get("plans") or sn.get("items") or sn.get("data") or []
                        if isinstance(arr, list):
                            plans = [p for p in arr if isinstance(p, dict)]
                    elif isinstance(sn, list):
                        plans = [p for p in sn if isinstance(p, dict)]
                except Exception:
                    plans = []
        else:
            plans = [p for p in plans_snapshot if isinstance(p, dict)]

        checked_at = now_iso()
        triggered: list[dict[str, Any]] = []

        with self._lock:
            rules = self._load_list(self.KEY_AD_RULES)
            exec_logs = self._load_list(self.KEY_EXEC_LOGS)

            if rid:
                target_rules = [r for r in rules if str(r.get("id") or "") == rid]
                if not target_rules:
                    raise ValueError(f"未找到盯盘规则: {rid}")
            else:
                target_rules = [r for r in rules if bool(r.get("enabled", True))]

            evaluated_rules_count = len(target_rules)

            for rule in target_rules:
                rule["last_checked_at"] = checked_at
                conds = [c for c in (rule.get("conditions") or []) if isinstance(c, dict)]
                if not conds:
                    continue
                is_any = str(rule.get("match_mode") or "all").lower() == "any"
                act = str(rule.get("action") or "pause_plan")
                act_val = float(_to_float(rule.get("action_value")) or 0.0)
                act_label = str(rule.get("action_label") or _format_action_label(act, act_val))

                for plan in plans:
                    if not self._plan_matches_rule_scope(rule, plan):
                        continue
                    matched = (
                        any(self._eval_single_condition(c, plan) for c in conds)
                        if is_any
                        else all(self._eval_single_condition(c, plan) for c in conds)
                    )
                    if not matched:
                        continue

                    exec_status = "已触发强提醒告警" if act == "alert_only" else "已命中并触发动作"
                    if callable(self.ad_action_cb):
                        try:
                            cb_res = self.ad_action_cb(copy.deepcopy(rule), copy.deepcopy(plan))
                            if isinstance(cb_res, dict):
                                exec_status = str(
                                    cb_res.get("exec_status")
                                    or cb_res.get("status")
                                    or ("执行成功" if cb_res.get("ok", True) else "执行失败")
                                )
                            else:
                                exec_status = "执行成功"
                        except Exception as exc:
                            exec_status = f"执行异常: {exc}"

                    log_entry: dict[str, Any] = {
                        "id": f"mlog_{uuid.uuid4().hex[:10]}",
                        "ts": checked_at,
                        "rule_id": str(rule.get("id") or ""),
                        "rule_name": str(rule.get("name") or ""),
                        "platform": str(rule.get("platform") or "qianchuan"),
                        "plan_id": str(plan.get("plan_id") or plan.get("id") or ""),
                        "plan_name": str(plan.get("plan_name") or plan.get("name") or ""),
                        "account_name": str(plan.get("account_name") or ""),
                        "metrics_summary": self._summarize_plan_metrics(plan),
                        "action": act,
                        "action_label": act_label,
                        "exec_status": exec_status,
                    }
                    triggered.append(log_entry)
                    exec_logs.insert(0, log_entry)
                    rule["hit_count"] = int(rule.get("hit_count") or 0) + 1
                    rule["last_triggered_at"] = checked_at

                    if bool(rule.get("stop_after_hit", True)):
                        rule["enabled"] = False
                        break

            exec_logs = exec_logs[:MAX_EXEC_LOGS]
            self.store.write(self.KEY_AD_RULES, rules)
            self.store.write(self.KEY_EXEC_LOGS, exec_logs)

        return {
            "ok": True,
            "evaluated_rules": evaluated_rules_count,
            "evaluated_plans": len(plans),
            "triggered": copy.deepcopy(triggered),
            "need_login": ad_need_login,
            "opened_builtin_login": ad_opened_builtin,
            "login_platform_label": ad_login_plat,
        } | self.get_state()

    # -------------------- 4. Background Schedule Timer --------------------
    def run_tick(self) -> dict[str, Any]:
        """Execute one full monitoring tick safely (peer shop patrol + ad rule evaluation)."""
        tick_at = now_iso()
        peer_res: dict[str, Any] = {}
        ad_res: dict[str, Any] = {}
        try:
            peer_res = self.check_peer_targets(auto_pop_login=False)
        except Exception as exc:
            peer_res = {"ok": False, "error": str(exc)}
        try:
            ad_res = self.evaluate_ad_rules(auto_pop_login=False)
        except Exception as exc:
            ad_res = {"ok": False, "error": str(exc)}
        with self._lock:
            cfg = self._load_schedule_cfg()
            self._save_schedule_cfg(cfg["interval_minutes"], last_tick_at=tick_at)
        return {
            "ok": True,
            "tick_at": tick_at,
            "peer_checked": int(peer_res.get("checked_targets") or 0),
            "new_videos_count": int(peer_res.get("new_videos_count") or 0),
            "ad_triggered_count": len(ad_res.get("triggered") or []),
        } | self.get_state()

    def set_schedule(self, interval_minutes: int = 15, auto_running: bool = False) -> dict[str, Any]:
        iv = int(interval_minutes or 15)
        if iv <= 0:
            iv = 15
        want_run = bool(auto_running)

        old_stop: threading.Event | None = None
        old_thread: threading.Thread | None = None

        with self._lock:
            old_stop = self._timer_stop_event
            old_thread = self._timer_thread
            self._timer_stop_event = None
            self._timer_thread = None
            self._auto_running = False
            self._save_schedule_cfg(iv)

        if old_stop is not None:
            old_stop.set()
        if old_thread is not None and old_thread.is_alive() and old_thread is not threading.current_thread():
            old_thread.join(timeout=1.5)

        if want_run:
            stop_evt = threading.Event()
            wait_seconds = max(1.0, float(iv) * 60.0)

            def _loop() -> None:
                while not stop_evt.wait(timeout=wait_seconds):
                    try:
                        self.run_tick()
                    except Exception:
                        pass

            worker = threading.Thread(target=_loop, name="guashop-shop-monitor-timer", daemon=True)
            with self._lock:
                self._timer_stop_event = stop_evt
                self._timer_thread = worker
                self._auto_running = True
                worker.start()

        return {"ok": True} | self.get_state()

    def shutdown(self) -> dict[str, Any]:
        """Stop background daemon schedule thread cleanly."""
        with self._lock:
            stop_evt = self._timer_stop_event
            worker = self._timer_thread
            self._timer_stop_event = None
            self._timer_thread = None
            self._auto_running = False
        if stop_evt is not None:
            stop_evt.set()
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=1.5)
        return {"ok": True, "auto_running": False}
