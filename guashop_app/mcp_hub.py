"""Global Open-Permission MCP Hub (`http://127.0.0.1:8766/mcp` + `stdio`) for 瓜瓜带货大师."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import threading
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
import uuid

import requests

from .config import APP_NAME, APP_VERSION, DATA, MCP_HOST, MCP_PORT, atomic_json
from .media_engine import CREATE_NO_WINDOW, find_ffmpeg, probe_media
from .radar_uncut_hub import decode_tencent_svp_url
from .service import Service

_COVER_LOCKS_GUARD = threading.Lock()
_COVER_KEY_LOCKS: dict[str, threading.Lock] = {}
_DURATION_PROBED_IDS: set[str] = set()
from concurrent.futures import ThreadPoolExecutor

_FFMPEG_BG_SEM = threading.BoundedSemaphore(4)
_BG_DUR_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="guashop-bg-dur")
_STREAM_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_DIRECT_POOL_SESSION = requests.Session()
_DIRECT_POOL_SESSION.trust_env = False
_DIRECT_POOL_SESSION.proxies = {"http": "", "https": ""}
_DIRECT_ADAPTER = requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=32)
_DIRECT_POOL_SESSION.mount("http://", _DIRECT_ADAPTER)
_DIRECT_POOL_SESSION.mount("https://", _DIRECT_ADAPTER)
_WX_KEYSTREAM_CACHE: dict[str, bytes | None] = {}


def _get_cover_lock(key: str) -> threading.Lock:
    with _COVER_LOCKS_GUARD:
        lk = _COVER_KEY_LOCKS.get(key)
        if lk is None:
            if len(_COVER_KEY_LOCKS) > 512:
                _COVER_KEY_LOCKS.clear()
            lk = threading.Lock()
            _COVER_KEY_LOCKS[key] = lk
        return lk


def _proxy_free_env() -> dict[str, str]:
    """Strip HTTP/HTTPS/ALL_PROXY env vars so FFmpeg connects directly to domestic CN CDNs without proxy lag."""
    env = dict(os.environ)
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env.pop(k, None)
    env["NO_PROXY"] = "*"
    env["no_proxy"] = "*"
    return env


def _referer_for_media_url(url: str) -> str:
    low = str(url or "").lower()
    if any(d in low for d in ("kwimgs.com", "kwaicdn.com", "yximgs.com", "kuaishou.com", "kwaixiaodian.com", "gifshow.com")):
        return "https://www.kuaishou.com/"
    if any(d in low for d in ("douyinvod.com", "bytevcloudcdn.com", "zjcdn.com", "douyin.com", "iesdouyin.com", "jinritemai.com", "oceanengine.com")):
        return "https://www.douyin.com/"
    if any(d in low for d in ("xhscdn.com", "xiaohongshu.com", "xhslink.com")):
        return "https://www.xiaohongshu.com/"
    if any(d in low for d in ("gdtimg.com", "tencent-cloud.com", "admuse.qq.com", "ad.qq.com")):
        return "https://admuse.qq.com/"
    if any(d in low for d in ("qq.com", "qpic.cn", "mmecimage.cn")):
        return "https://channels.weixin.qq.com/"
    return ""


def _is_direct_stream_url(url: str) -> bool:
    low = str(url or "").lower()
    if not low.startswith(("http://", "https://")):
        return False
    path_only = low.split("?", 1)[0]
    if path_only.endswith((".mp4", ".m4v", ".mov", ".webm", ".flv", ".m3u8")):
        return True
    return any(
        h in low
        for h in (
            "douyinvod.com",
            "bytevcloudcdn.com",
            "zjcdn.com",
            "ecombdvideo",
            "tos-cn-v-",
            "/aweme/v1/play",
            "mime_type=video_mp4",
            "kwimgs.com",
            "kwaicdn.com",
            "yximgs.com",
            "finder.video.qq.com",
            "wxsnsdy.tc.qq.com",
            "adsmind.gdtimg.com",
            "ads_svp_video",
            "svp.tencent-cloud.com",
            "xhscdn.com",
            "127.0.0.1:",
            "localhost:",
        )
    )


def _parse_ffmpeg_stderr_duration(stderr_bytes: bytes | str) -> float:
    txt = stderr_bytes.decode("utf-8", errors="ignore") if isinstance(stderr_bytes, (bytes, bytearray)) else str(stderr_bytes or "")
    m = re.search(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?)", txt)
    if not m:
        return 0.0
    sec = int(m.group(1)) * 3600.0 + int(m.group(2)) * 60.0 + float(m.group(3))
    return round(sec, 1) if 0.2 <= sec <= 7200.0 else 0.0


def _ebml_read_id(buf: bytes, pos: int) -> tuple[bytes, int] | None:
    if pos >= len(buf):
        return None
    b0 = buf[pos]
    for length in range(1, 5):
        if b0 & (1 << (8 - length)):
            if pos + length > len(buf):
                return None
            return buf[pos : pos + length], length
    return None


def _ebml_read_vint(buf: bytes, pos: int) -> tuple[int, int, bool] | None:
    if pos >= len(buf):
        return None
    b0 = buf[pos]
    for length in range(1, 9):
        mask = 1 << (8 - length)
        if b0 & mask:
            if pos + length > len(buf):
                return None
            val = b0 & (mask - 1)
            for i in range(1, length):
                val = (val << 8) | buf[pos + i]
            unknown = val == (1 << (7 * length)) - 1
            return val, length, unknown
    return None


def _inject_webm_duration_ebml(chunk: bytes, duration_sec: float) -> bytes:
    """Inject Matroska `Duration` (`0x4489`, float64 ms) into FFmpeg `pipe:1` WebM `Segment -> Info` header on byte 1."""
    if duration_sec <= 0.05 or len(chunk) < 64:
        return chunk
    pos = 0
    seg_body_pos = -1
    while pos < min(len(chunk), 512):
        eid = _ebml_read_id(chunk, pos)
        if not eid:
            return chunk
        elem_id, id_len = eid
        vsz = _ebml_read_vint(chunk, pos + id_len)
        if not vsz:
            return chunk
        body_len, sz_len, is_unknown = vsz
        if elem_id == b"\x18\x53\x80\x67":
            if not is_unknown:
                return chunk
            seg_body_pos = pos + id_len + sz_len
            break
        if is_unknown:
            return chunk
        pos += id_len + sz_len + body_len
    if seg_body_pos < 0:
        return chunk

    out = bytearray(chunk[:seg_body_pos])
    cur = seg_body_pos
    patched = False
    while cur < len(chunk):
        eid = _ebml_read_id(chunk, cur)
        if not eid:
            break
        elem_id, id_len = eid
        vsz = _ebml_read_vint(chunk, cur + id_len)
        if not vsz:
            break
        body_len, sz_len, is_unknown = vsz
        elem_end = cur + id_len + sz_len + body_len
        if elem_id == b"\x1f\x43\xb6\x75" or is_unknown or elem_end > len(chunk):
            break
        if elem_id == b"\x11\x4d\x9b\x74":
            # Replace SeekHead with an exact-length EBML Void (0xEC) so changing Info length never shifts SeekPositions
            total_sh_len = id_len + sz_len + body_len
            if total_sh_len >= 9:
                void_len = total_sh_len - 9
                out.extend(b"\xec" + struct.pack(">Q", 0x0100000000000000 | void_len) + (b"\x00" * void_len))
            elif total_sh_len >= 2:
                void_len = total_sh_len - 2
                out.extend(b"\xec" + bytes([0x80 | void_len]) + (b"\x00" * void_len))
            else:
                out.extend(chunk[cur:elem_end])
            cur = elem_end
            continue
        if elem_id == b"\x15\x49\xa9\x66":
            info_body = chunk[cur + id_len + sz_len : elem_end]
            clean_info = bytearray()
            ic = 0
            while ic < len(info_body):
                ie = _ebml_read_id(info_body, ic)
                if not ie:
                    clean_info.extend(info_body[ic:])
                    break
                iid, i_id_len = ie
                isz = _ebml_read_vint(info_body, ic + i_id_len)
                if not isz or isz[2] or (ic + i_id_len + isz[1] + isz[0] > len(info_body)):
                    clean_info.extend(info_body[ic:])
                    break
                iend = ic + i_id_len + isz[1] + isz[0]
                if iid != b"\x44\x89":
                    clean_info.extend(info_body[ic:iend])
                ic = iend
            clean_info.extend(b"\x44\x89\x88" + struct.pack(">d", float(duration_sec) * 1000.0))
            out.extend(b"\x15\x49\xa9\x66" + struct.pack(">Q", 0x0100000000000000 | len(clean_info)))
            out.extend(clean_info)
            patched = True
            cur = elem_end
            break
        out.extend(chunk[cur:elem_end])
        cur = elem_end

    if not patched:
        return chunk
    out.extend(chunk[cur:])
    return bytes(out)


def _resolve_stream_target(
    svc: Service,
    *,
    item_id: str = "",
    video_path: str = "",
    video_url: str = "",
    cover_url: str = "",
    decode_key: str = "",
    allow_live_probe: bool = False,
) -> tuple[str, str, str, str]:
    """Resolve `(local_path, direct_http_url, cover_candidate, decode_key)` without full-file blocking downloads."""
    local_p = str(video_path or "").strip()
    v_url = str(video_url or "").strip()
    cov_cand = str(cover_url or "").strip()
    dec_k = str(decode_key or "").strip()

    hit_item: dict[str, Any] | None = None
    if item_id:
        try:
            if hasattr(svc.radar_hub, "find_item_fast"):
                hit_item = svc.radar_hub.find_item_fast(item_id)
            else:
                for it in svc.radar_hub._load_items():
                    if str(it.get("id") or "") == item_id:
                        hit_item = it
                        break
        except Exception:
            hit_item = None
        if hit_item is None and hasattr(svc, "shop_monitor"):
            try:
                hit_item = svc.shop_monitor.find_peer_video(item_id)
            except Exception:
                hit_item = None

    if hit_item is not None:
        if not local_p or not Path(local_p).is_file():
            cand_lp = str(
                hit_item.get("local_video_path")
                or hit_item.get("local_path")
                or hit_item.get("uncut_output_path")
                or ""
            ).strip()
            if cand_lp and Path(cand_lp).is_file():
                local_p = cand_lp
        if not v_url:
            v_url = str(hit_item.get("video_url") or hit_item.get("share_url") or "").strip()
        if not dec_k and hit_item.get("decode_key"):
            dec_k = str(hit_item.get("decode_key") or "").strip()
        hit_cov = str(hit_item.get("cover_path") or hit_item.get("cover_url") or hit_item.get("cover") or hit_item.get("product_cover") or "").strip()
        if hit_cov:
            cov_cand = hit_cov

    if v_url.lower().startswith("file://"):
        import urllib.parse as _up
        import urllib.request as _ur

        fp_local = Path(_ur.url2pathname(_up.urlparse(v_url).path))
        if fp_local.is_file():
            local_p = str(fp_local.resolve())
            v_url = ""
    elif v_url and not v_url.lower().startswith(("http://", "https://")) and Path(v_url).is_file():
        local_p = str(Path(v_url).resolve())
        v_url = ""

    if (
        allow_live_probe
        and (not local_p or not Path(local_p).is_file())
        and not v_url
        and hit_item is not None
        and threading.current_thread() is not threading.main_thread()
    ):
        try:
            if hasattr(svc.radar_hub, "resolve_item_stream_live"):
                live_u = svc.radar_hub.resolve_item_stream_live(hit_item)
                if live_u.startswith(("http://", "https://")):
                    v_url = live_u
        except Exception:
            pass

    if (not local_p or not Path(local_p).is_file()) and v_url.startswith(("http://", "https://")):
        if "svp.tencent-cloud.com/encfile" in v_url:
            v_url = decode_tencent_svp_url(v_url)
            if item_id:
                _persist_item_patch(svc, item_id, {"video_url": v_url})
        if "/playwm/" in v_url:
            v_url = v_url.replace("/playwm/", "/play/")
        if not _is_direct_stream_url(v_url):
            # Resolve share page link (Douyin / Kuaishou / XHS) to direct CDN MP4 stream in ~0.4s without downloading
            low_u = v_url.lower()
            resolved_u = ""
            try:
                if any(d in low_u for d in ("douyin.com", "iesdouyin.com")):
                    can_hd = bool(allow_live_probe and threading.current_thread() is not threading.main_thread())
                    info = svc.uncut_fission._resolve_douyin_link(v_url, allow_headless_hd=can_hd)
                    resolved_u = str(info.get("video_url") or "").strip()
                elif any(d in low_u for d in ("kuaishou.com", "gifshow.com", "chenzhongtech.com")):
                    info = svc.uncut_fission._resolve_kuaishou_link(v_url)
                    resolved_u = str(info.get("video_url") or "").strip()
                elif any(d in low_u for d in ("xiaohongshu.com", "xhslink.com")):
                    info = svc.uncut_fission._resolve_xiaohongshu_link(v_url)
                    resolved_u = str(info.get("video_url") or "").strip()
            except Exception:
                resolved_u = ""
            if resolved_u.startswith(("http://", "https://")):
                v_url = resolved_u
                if item_id:
                    _persist_item_patch(svc, item_id, {"video_url": resolved_u})

    return local_p, v_url, cov_cand, dec_k


def _persist_item_patch(svc: Service, item_id: str, patch: dict[str, Any]) -> None:
    if not item_id or not patch:
        return
    matched_radar = False
    try:
        with svc.radar_hub._lock:
            items = svc.radar_hub._load_items()
            changed = False
            for rec in items:
                if str(rec.get("id") or "") == item_id:
                    matched_radar = True
                    for k, v in patch.items():
                        if v and rec.get(k) != v:
                            rec[k] = v
                            changed = True
                    break
            if changed:
                svc.radar_hub._save_items(items)
    except Exception:
        pass
    if not matched_radar and hasattr(svc, "shop_monitor"):
        try:
            svc.shop_monitor.patch_peer_video(item_id, patch)
        except Exception:
            pass


def _schedule_bg_duration_probe(svc: Service, item_id: str, local_p: str, direct_u: str, dec_k: str) -> None:
    """When a card loads `/api/cover.jpg` and its stored `duration` is still 0, probe its stream header in background via bounded 2-worker pool (never starving visible covers)."""
    if not item_id or item_id in _DURATION_PROBED_IDS:
        return
    try:
        cur_it = svc.radar_hub.find_item_fast(item_id) if hasattr(svc.radar_hub, "find_item_fast") else None
        if cur_it is None and hasattr(svc, "shop_monitor"):
            cur_it = svc.shop_monitor.find_peer_video(item_id)
        if not cur_it or float(cur_it.get("duration") or 0.0) > 0.0:
            _DURATION_PROBED_IDS.add(item_id)
            return
    except Exception:
        return
    if not (local_p and Path(local_p).is_file()) and not (direct_u and _is_direct_stream_url(direct_u) and not dec_k):
        return
    _DURATION_PROBED_IDS.add(item_id)

    def _worker() -> None:
        dur = 0.0
        try:
            if local_p and Path(local_p).is_file() and not dec_k:
                dur = round(float(probe_media(Path(local_p)).get("duration") or 0.0), 1)
            elif direct_u and _is_direct_stream_url(direct_u):
                ff_exe = find_ffmpeg()
                ref = _referer_for_media_url(direct_u)
                net_hdrs = ["-user_agent", _STREAM_UA]
                if ref:
                    net_hdrs.extend(["-headers", f"Referer: {ref}\r\n"])
                proc_p = subprocess.run(
                    [ff_exe, "-hide_banner", "-analyzeduration", "500000", "-probesize", "500000", *net_hdrs, "-i", direct_u, "-t", "0.01", "-f", "null", "-"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    env=_proxy_free_env(),
                    timeout=7,
                    creationflags=CREATE_NO_WINDOW,
                )
                dur = _parse_ffmpeg_stderr_duration(proc_p.stderr)
        except Exception:
            dur = 0.0
        if dur > 0.0:
            upd = svc.radar_hub.update_item_duration(item_id, dur)
            if upd.get("updated"):
                try:
                    svc._broadcast("radar_item_duration", {"item_id": item_id, "duration": dur})
                except Exception:
                    pass
            elif hasattr(svc, "shop_monitor"):
                p_upd = svc.shop_monitor.update_peer_video_duration(item_id, dur)
                if p_upd.get("updated"):
                    try:
                        svc._broadcast("peer_item_duration", {"item_id": item_id, "duration": dur})
                    except Exception:
                        pass

    _BG_DUR_POOL.submit(_worker)


def _ensure_cover_jpg(
    svc: Service,
    *,
    item_id: str = "",
    video_path: str = "",
    video_url: str = "",
    cover_url: str = "",
    decode_key: str = "",
) -> Path | None:
    """Return cached or freshly extracted 1st-frame JPEG cover in ~0.25s (bypassing domestic proxies, zero browser clicking)."""
    local_p, direct_u, cov_cand, dec_k = _resolve_stream_target(
        svc,
        item_id=item_id,
        video_path=video_path,
        video_url=video_url,
        cover_url=cover_url,
        decode_key=decode_key,
        allow_live_probe=False,
    )
    if cov_cand and not cov_cand.lower().startswith(("http://", "https://")):
        cp_obj = Path(cov_cand)
        if cp_obj.is_file() and cp_obj.stat().st_size > 256:
            if item_id:
                _schedule_bg_duration_probe(svc, item_id, local_p, direct_u, dec_k)
            return cp_obj.resolve()

    safe_id = re.sub(r"[^A-Za-z0-9_\-]", "", item_id)[:36]
    key_seed = safe_id or hashlib.sha1(f"{local_p}|{direct_u}|{cov_cand}".encode("utf-8", errors="ignore")).hexdigest()[:16]
    thumb_dir = (svc.store.root / "radar_thumbs").resolve()
    thumb_dir.mkdir(parents=True, exist_ok=True)
    thumb_jpg = thumb_dir / f"cover_{key_seed}.jpg"

    with _get_cover_lock(key_seed):
        if thumb_jpg.is_file() and thumb_jpg.stat().st_size > 256:
            if item_id:
                _persist_item_patch(svc, item_id, {"cover_path": str(thumb_jpg)})
                _schedule_bg_duration_probe(svc, item_id, local_p, direct_u, dec_k)
            return thumb_jpg

        # 1) Remote cover image URL if present -> reuse HTTP Keep-Alive pool bypassing proxy first (skip Tencent transparent watermark PNG `8uRFjYyt`)
        if cov_cand.lower().startswith(("http://", "https://")) and "8uRFjYyt" not in cov_cand:
            ref = _referer_for_media_url(cov_cand)
            headers = {"User-Agent": _STREAM_UA}
            if ref:
                headers["Referer"] = ref
            for use_pool in (True, False):
                sess = _DIRECT_POOL_SESSION if use_pool else requests.Session()
                try:
                    r = sess.get(cov_cand, headers=headers, timeout=(2.8, 5.5), allow_redirects=True)
                    ctype = str(r.headers.get("Content-Type") or "").lower()
                    if r.ok and len(r.content) > 256 and "text/html" not in ctype:
                        tmp_img = thumb_dir / f".tmp_{key_seed}_{uuid.uuid4().hex[:6]}.jpg"
                        tmp_img.write_bytes(r.content)
                        os.replace(str(tmp_img), str(thumb_jpg))
                        if item_id:
                            _persist_item_patch(svc, item_id, {"cover_path": str(thumb_jpg)})
                            _schedule_bg_duration_probe(svc, item_id, local_p, direct_u, dec_k)
                        return thumb_jpg
                except Exception:
                    pass
                finally:
                    if not use_pool:
                        sess.close()

        # 2) Extract 1st frame directly from local video or remote CDN video stream via FFmpeg (zero full download!)
        ff_exe = find_ffmpeg()
        tmp_jpg = thumb_dir / f".tmp_{key_seed}_{uuid.uuid4().hex[:6]}.jpg"
        try:
            if local_p and Path(local_p).is_file():
                src_bytes_pipe: bytes | None = None
                if dec_k:
                    from .uncut_fission_engine import decrypt_wechat_channels_bytes

                    with open(local_p, "rb") as f_in:
                        head_raw = f_in.read(1024 * 1024)
                    src_bytes_pipe = decrypt_wechat_channels_bytes(head_raw, dec_k)
                if src_bytes_pipe is not None:
                    try:
                        subprocess.run(
                            [ff_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-frames:v", "1", "-vf", "scale=240:-2", "-q:v", "4", str(tmp_jpg)],
                            input=src_bytes_pipe,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            env=_proxy_free_env(),
                            timeout=8,
                            creationflags=CREATE_NO_WINDOW,
                        )
                    except (subprocess.SubprocessError, OSError):
                        pass
                else:
                    for seek_args in (["-ss", "0.12"], []):
                        try:
                            subprocess.run(
                                [ff_exe, "-y", "-hide_banner", "-loglevel", "error", *seek_args, "-i", str(local_p), "-frames:v", "1", "-vf", "scale=240:-2", "-q:v", "4", str(tmp_jpg)],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                env=_proxy_free_env(),
                                timeout=8,
                                creationflags=CREATE_NO_WINDOW,
                            )
                        except (subprocess.SubprocessError, OSError):
                            pass
                        if tmp_jpg.is_file() and tmp_jpg.stat().st_size > 256:
                            break
            elif direct_u.startswith(("http://", "https://")):
                ref = _referer_for_media_url(direct_u)
                if dec_k:
                    from .uncut_fission_engine import decrypt_wechat_channels_bytes

                    sess = requests.Session()
                    sess.trust_env = False
                    sess.proxies = {"http": "", "https": ""}
                    try:
                        hdrs = {"User-Agent": _STREAM_UA, "Range": "bytes=0-1048575"}
                        if ref:
                            hdrs["Referer"] = ref
                        r_head = sess.get(direct_u, headers=hdrs, timeout=(4.0, 8.0), allow_redirects=True)
                        if r_head.ok and len(r_head.content) > 1024:
                            dec_head = decrypt_wechat_channels_bytes(r_head.content, dec_k)
                            subprocess.run(
                                [ff_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-frames:v", "1", "-vf", "scale=240:-2", "-q:v", "4", str(tmp_jpg)],
                                input=dec_head,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                env=_proxy_free_env(),
                                timeout=8,
                                creationflags=CREATE_NO_WINDOW,
                            )
                    except Exception:
                        pass
                    finally:
                        sess.close()
                else:
                    net_hdrs = ["-rw_timeout", "5500000", "-user_agent", _STREAM_UA]
                    if ref:
                        net_hdrs.extend(["-headers", f"Referer: {ref}\r\n"])
                    with _FFMPEG_BG_SEM:
                        for seek_args in (["-ss", "0.12"], []):
                            try:
                                proc_cov = subprocess.run(
                                    [
                                        ff_exe,
                                        "-y",
                                        "-hide_banner",
                                        "-loglevel",
                                        "info",
                                        "-analyzeduration",
                                        "800000",
                                        "-probesize",
                                        "800000",
                                        *net_hdrs,
                                        *seek_args,
                                        "-i",
                                        direct_u,
                                        "-frames:v",
                                        "1",
                                        "-vf",
                                        "scale=240:-2",
                                        "-q:v",
                                        "4",
                                        str(tmp_jpg),
                                    ],
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE,
                                    env=_proxy_free_env(),
                                    timeout=8,
                                    creationflags=CREATE_NO_WINDOW,
                                )
                            except (subprocess.SubprocessError, OSError):
                                break
                            if item_id:
                                cov_dur = _parse_ffmpeg_stderr_duration(proc_cov.stderr)
                                if cov_dur > 0.0:
                                    _DURATION_PROBED_IDS.add(item_id)
                                    upd_c = svc.radar_hub.update_item_duration(item_id, cov_dur)
                                    if upd_c.get("updated"):
                                        try:
                                            svc._broadcast("radar_item_duration", {"item_id": item_id, "duration": cov_dur})
                                        except Exception:
                                            pass
                            if tmp_jpg.is_file() and tmp_jpg.stat().st_size > 256:
                                break

            if tmp_jpg.is_file() and tmp_jpg.stat().st_size > 256:
                os.replace(str(tmp_jpg), str(thumb_jpg))
                if item_id:
                    _persist_item_patch(svc, item_id, {"cover_path": str(thumb_jpg)})
                return thumb_jpg
        finally:
            tmp_jpg.unlink(missing_ok=True)
    return None


class _ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    """Windows-safe HTTP server that NEVER hijacks, probes, or shares an occupied port (`SO_EXCLUSIVEADDRUSE`)."""

    allow_reuse_address = False

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

MODE_RULEBOOKS: dict[str, dict[str, Any]] = {
    "all": {
        "mode": "all",
        "label": "瓜瓜带货大师全模块总览",
        "rules": (
            "【瓜瓜带货大师 V1.0.0 · 全局开放 MCP 执行准则】\n"
            "1. 全模块 100% 开放：AI爆款复刻 (`clone`)、AI脚本直生 (`script_gen`)、智能混剪 (`remix`)、带货视频插画 (`illustration`)、视频图文 (`video_story`)、单品6槽位镜头库 (`library`)。\n"
            "2. 严禁翻读仓库 `.py` 源码摸索参数：直接通过本 MCP 工具集即可一步完成建品、拆解、出15宫格、并发出视频、智能混剪与导出唯一 `.mp4`。\n"
            "3. 15宫格省钱暂停门禁（默认开启）：调 `guashop_clone_studio(action='prepare_storyboards')` 生成 15 宫格图（默认走本机 Codex CLI 4并发，¥0 API 费）后，将宫格图拷入当前对话 `brain` 目录直接在聊天窗内嵌渲染展示，附上预估 H3 扣费金额；用户确认（或调 `redraw_storyboard` 免费局部单格重绘）后再调 `confirm_and_produce`。\n"
            "4. 单品隔离与语音柔性复用：不同商品严格分库（`guashop_product`），绝不串货；旁白与局部补音自动探测复用本机瓜瓜 `Qwen3-TTS-0.6B` 服务（`127.0.0.1:18629`），不存在时自动回退 Edge/轻量云端语音。"
        ),
    },
    "clone": {
        "mode": "clone",
        "label": "AI爆款复刻与脚本直生",
        "rules": (
            "1. 流程：`analyze` (参考视频五维拆解，脚本直生可跳过) -> `prepare_storyboards` (靶向替换人/景/品 + 防查重只增不减排段 + Codex 4并发出15宫格并暂停) -> 聊天窗内嵌展示宫格图等用户点头 -> `confirm_and_produce` (精简干净参考喂H3 + 防分屏/OCR按需遮罩/Whisper核验 + 无字底片去0.1s脏帧自动入6槽位库 + 导出唯一 `.mp4`)。\n"
            "2. 局部省钱救活：某格构图微瑕调 `redraw_storyboard(cell_index=1..15)` 免费单格重画；H3 特写镜念错参数调 `rescue_audio` 用本地 Qwen 1.5s 无损替换语音，免重跑视频。"
        ),
    },
    "remix": {
        "mode": "remix",
        "label": "智能混剪 / 视频插画 / 视频图文",
        "rules": (
            "1. 智能混剪 (`guashop_remix`) 支持三模式：`formula_6`（6步黄金公式按卖点词抽6槽位特写）、`keep_intro_xy`（锁原视频任意 X~Y 秒开头接新旁白与镜头库）、`folder_batch`（源视频夹批量裂变）及 `horse_race_3s=True`（固定后段卖点仅裂变前3秒钩子赛马）。\n"
            "2. 带货视频插画 (`guashop_illustration`)：100%保留目标原片真实口播人声，按台词卖点词智能贴本品镜头（75% 批量错位露原片破千川判重）。\n"
            "3. 自动挂车箭头：字幕时间轴命中 `左下角/小黄车/购物车/下单/带两双/带一套/带回去` 等促单词时自动在对应秒数弹出动态箭头。"
        ),
    },
}

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "guashop_status",
        "description": "读取瓜瓜带货大师实时运行状态：当前激活带货商品、6槽位镜头统计、本地Qwen语音复用状态、WeNew余额、模型配置与授权状态。",
        "inputSchema": {"type": "object", "properties": {"check_balance": {"type": "boolean"}}},
    },
    {
        "name": "guashop_load_rules",
        "description": "按模块加载瓜瓜带货大师标准执行规范（all / clone / remix），避免翻读源码。",
        "inputSchema": {
            "type": "object",
            "properties": {"mode": {"type": "string", "enum": ["all", "clone", "remix"]}},
        },
    },
    {
        "name": "guashop_product",
        "description": "管理单品货架、6槽位智能镜头库与多任务（不同商品隔离、同商品多任务共用素材库并可一键复制）：list / create / create_from_image / select / update / delete / add_images / set_hero_image / parse_detail_image / ingest_videos / update_shot / delete_shot / task_list / task_create / task_clone / task_select / task_delete / fonts_list。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list", "create", "create_from_image", "select", "update", "delete",
                        "add_images", "set_hero_image", "purify_images", "check_shot_pool", "parse_detail_image", "ingest_videos",
                        "update_shot", "delete_shot",
                        "task_list", "task_create", "task_clone", "task_select", "task_delete", "fonts_list",
                    ],
                },
                "product_id": {"type": "string"},
                "task_id": {"type": "string"},
                "active_mode": {"type": "string"},
                "name": {"type": "string"},
                "selling_points": {"type": ["array", "string"]},
                "target_audience": {"type": "string"},
                "pain_points": {"type": "string"},
                "cta_offer": {"type": "string"},
                "paths": {"type": "array", "items": {"type": "string"}},
                "image_path": {"type": "string"},
                "image_id": {"type": "string"},
                "label": {"type": "string"},
                "role": {"type": "string", "enum": ["product", "persona", "scene"]},
                "shot_id": {"type": "string"},
                "slot": {"type": "string"},
                "description": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_compliance",
        "description": "毫秒级扫描带货脚本中的抖音/快手电商广告法极限违禁词，并返回安全高转化平替文本。",
        "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
    },
    {
        "name": "guashop_clone_studio",
        "description": "全AI爆款带货视频复刻与脚本直生工作台：analyze(五维拆解) / generate_scripts(一键出稿与裂变) / prepare_storyboards(生15宫格并暂停省视频费) / redraw_storyboard(单格或整张免费重画) / confirm_and_produce(并发跑H3视频+质检+拆镜入库+直出MP4) / rescue_audio(单句错词无损补音) / get_run。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["analyze", "generate_scripts", "prepare_storyboards", "redraw_storyboard", "confirm_and_produce", "recompose", "finalize_cleanup", "rescue_audio", "get_run"]},
                "product_id": {"type": "string"},
                "video_path": {"type": "string"},
                "submode": {"type": "string", "enum": ["video_clone", "script_direct"]},
                "script_genre": {"type": "string", "enum": ["seed_6step", "drama_soft"]},
                "user_script": {"type": "string"},
                "strength": {"type": "string", "enum": ["high", "medium", "low"]},
                "person_mode": {"type": "string", "enum": ["keep", "ai_new", "upload"]},
                "person_prompt": {"type": "string"},
                "person_image": {"type": "string"},
                "scene_mode": {"type": "string", "enum": ["keep", "ai_new", "upload"]},
                "scene_prompt": {"type": "string"},
                "scene_image": {"type": "string"},
                "duration_mode": {"type": "string", "enum": ["follow", "plus_5", "plus_10", "custom"]},
                "custom_duration_sec": {"type": "number"},
                "fission_count": {"type": "integer"},
                "pause_on_storyboard": {"type": "boolean"},
                "run_id": {"type": "string"},
                "variant_idx": {"type": "integer"},
                "segment_idx": {"type": "integer"},
                "cell_index": {"type": "integer"},
                "custom_instruction": {"type": "string"},
                "start_sec": {"type": "number"},
                "end_sec": {"type": "number"},
                "correct_text": {"type": "string"},
                "settings": {"type": "object"},
                "async_job": {"type": "boolean"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_remix",
        "description": "智能带货混剪与文案裂变：支持6步公式语义匹配混剪(formula_6)、保留原视频任意X~Y秒开头接混剪(keep_intro_xy)、源视频文件夹批量裂变(folder_batch)、前3秒钩子赛马裂变(horse_race_3s)及可选导出剪映草稿。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["fission_copy", "produce", "export_draft"]},
                "product_id": {"type": "string"},
                "base_copy": {"type": "string"},
                "scripts": {"type": "array", "items": {"type": "string"}},
                "count": {"type": "integer"},
                "settings": {"type": "object"},
                "async_job": {"type": "boolean"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_illustration",
        "description": "带货视频插画（100%保留目标原片真实人声，按台词卖点词智能贴本品特写镜头，默认75%批量错位防重过千川/快手首发）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string"},
                "source_video": {"type": "string"},
                "keep_intro_sec": {"type": "number"},
                "ratio_pct": {"type": "integer"},
                "style": {"type": "string", "enum": ["fullscreen", "pip_card"]},
                "count": {"type": "integer"},
                "settings": {"type": "object"},
                "async_job": {"type": "boolean"},
            },
        },
    },
    {
        "name": "guashop_video_story",
        "description": "带货视频图文（支持 generate_3x3_grid 一键生9:16锁脸九宫格故事图、redraw_3x3_grid 单格重绘，以及 produce 前段可选动态片头+后段平滑推拉运镜成片）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["produce", "generate_3x3_grid", "redraw_3x3_grid"]},
                "product_id": {"type": "string"},
                "intro_video": {"type": "string"},
                "images": {"type": "array", "items": {"type": "string"}},
                "grid_path": {"type": "string"},
                "cell_index": {"type": "integer"},
                "persona_preset": {"type": "string"},
                "scene_preset": {"type": "string"},
                "custom_instruction": {"type": "string"},
                "narration_text": {"type": "string"},
                "settings": {"type": "object"},
                "async_job": {"type": "boolean"},
            },
        },
    },
    {
        "name": "guashop_voice",
        "description": "旁白与零样本克隆配音控制：status(查看本地Qwen复用状态) / start_qwen(预热本地Qwen) / clone_voice(5秒音频一键克隆) / synthesize(合成并切气口对齐字幕)。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "start_qwen", "clone_voice", "delete_voice", "synthesize"]},
                "name": {"type": "string"},
                "sample_audio_path": {"type": "string"},
                "voice_id": {"type": "string"},
                "text": {"type": "string"},
                "provider": {"type": "string"},
                "rate_pct": {"type": "integer"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_models_and_jobs",
        "description": "管理模型密钥、一键同步本机已有模型配置、查询异步作业进度与清理临时缓存。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list_models", "save_model", "sync_peer_keys", "check_balance", "doubao_pool_status", "doubao_pool_save", "doubao_pool_disconnect", "job_status", "job_wait", "job_cancel", "clean_cache"]},
                "profile": {"type": "object"},
                "api_key": {"type": "string"},
                "gateway": {"type": "string"},
                "takeover_all": {"type": "boolean"},
                "clear_key": {"type": "boolean"},
                "job_id": {"type": "string"},
                "timeout_sec": {"type": "number"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_clone_v2",
        "description": "1:1爆款视频复刻与跨品口播改写引擎（单视频精调分镜绑图表 + 多视频批量队列）：parse_link(短链去水印与3秒钩子评分) / build_shots(拉片分镜表+跨品口播与手部动作防穿帮改写+真图锁品) / get_run / update_shots / redraw_shot / produce(生成1:1成片) / batch_enqueue / batch_list / batch_remove / batch_run。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "parse_link", "build_shots", "get_run", "update_shots", "redraw_shot",
                        "ai_rewrite_copy", "forensics", "upscale_video",
                        "produce", "batch_enqueue", "batch_list", "batch_remove", "batch_clear", "batch_run",
                    ],
                },
                "url": {"type": "string"},
                "video_path": {"type": "string"},
                "output_path": {"type": "string"},
                "product_id": {"type": "string"},
                "run_id": {"type": "string"},
                "shot_index": {"type": "integer"},
                "clone_submode": {"type": "string"},
                "script_strategy": {"type": "string", "enum": ["cross_product_rewrite", "same_product_keep", "custom_script"]},
                "custom_script": {"type": "string"},
                "vision_profile_id": {"type": "string"},
                "rewrite_profile_id": {"type": "string"},
                "style_instruction": {"type": "string"},
                "auto_15grid": {"type": "boolean"},
                "upscale_enabled": {"type": "boolean"},
                "upscale_mode": {"type": "string", "enum": ["local_cas", "external_api"]},
                "upscale_profile_id": {"type": "string"},
                "person_image": {"type": "string"},
                "product_images": {"type": "array", "items": {"type": "string"}},
                "scene_image": {"type": "string"},
                "mask_image": {"type": "string"},
                "mention_prompt": {"type": "string"},
                "shots": {"type": "array", "items": {"type": "object"}},
                "share_links_text": {"type": "string"},
                "video_paths": {"type": "array", "items": {"type": "string"}},
                "folder_path": {"type": "string"},
                "item_ids": {"type": "array", "items": {"type": "string"}},
                "max_workers": {"type": "integer"},
                "video_profile_id": {"type": "string"},
                "quality": {"type": "string"},
                "export_dir": {"type": "string"},
                "async_job": {"type": "boolean"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_radar_uncut",
        "description": "千川(巨量创意)/巨量百应/抖店电商罗盘/蝉妈妈爆款榜单采集与批量一刀不剪中心：platforms / list / clear / browser_open / browser_sniff / cdp_probe / cdp_sniff / import_data(支持Excel/CSV/短链口令) / download_items(批量无水印下载) / run_uncut(0损容器洗码或轻度抗查重批量一刀不剪)。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "platforms", "list", "clear", "browser_status", "browser_open", "browser_sniff",
                        "cdp_probe", "cdp_sniff", "import_data", "download_items", "run_uncut",
                        "preview_video", "product_groups", "account_sessions", "query_ranking",
                    ],
                },
                "platform": {"type": "string"},
                "platform_id": {"type": "string"},
                "url": {"type": "string"},
                "cdp_url": {"type": "string"},
                "tab_id": {"type": "string"},
                "file_path": {"type": "string"},
                "raw_text": {"type": "string"},
                "keyword": {"type": "string"},
                "item_ids": {"type": "array", "items": {"type": "string"}},
                "video_paths": {"type": "array", "items": {"type": "string"}},
                "mode": {"type": "string", "enum": ["lossless_scrub", "anti_dup_light"]},
                "floating_watermark": {"type": "string"},
                "out_dir": {"type": "string"},
                "prefix": {"type": "string"},
                "max_workers": {"type": "integer"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_uncut_fission",
        "description": "乌鸦一刀不剪 v2.6.1 四维物理去重与前3秒钩子裂变中心（1改N 1..300条、微信视频号Isaac64解密下载、抖音/快手/小红书去水印直采、dHash差异率自检）：list / add_materials / parse_link / clear / remove / run_fission / self_check_diff。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "add_materials", "scan_wechat_cache", "parse_link", "clear", "remove", "run_fission", "self_check_diff", "get_logs", "clear_logs", "cache_stats", "clear_cache"]},
                "paths": {"type": "array", "items": {"type": "string"}},
                "folder_path": {"type": "string"},
                "url": {"type": "string"},
                "raw_text": {"type": "string"},
                "decode_key": {"type": "string"},
                "target_platform": {"type": "string", "enum": ["all_three", "douyin", "kuaishou", "wechat_channels"]},
                "material_ids": {"type": "array", "items": {"type": "string"}},
                "mode": {"type": "string", "enum": ["lossless_scrub", "anti_dup_light", "deep_v3", "hook_3s_fission"]},
                "v3_strength": {"type": "string", "enum": ["light", "standard", "heavy", "extreme"]},
                "fission_count": {"type": "integer"},
                "naming_rule": {"type": "string", "enum": ["clean_number", "spec_number", "date_number", "keep_title"]},
                "out_dir": {"type": "string"},
                "src_path": {"type": "string"},
                "out_path": {"type": "string"},
                "async_job": {"type": "boolean"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_shop_monitor",
        "description": "同行店铺/达人爆款追踪（抖音/快手/视频号/蝉妈妈）与千川/磁力金牛投放计划自动盯盘规则引擎：list / add_peer / remove_peer / toggle_peer / check_peers / mark_read / save_rule / delete_rule / toggle_rule / check_rules / clear_logs / start_timer / stop_timer。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list", "add_peer", "remove_peer", "toggle_peer", "check_peers", "mark_read",
                        "save_rule", "delete_rule", "toggle_rule", "check_rules", "clear_logs", "start_timer", "stop_timer",
                    ],
                },
                "peer_id": {"type": "string"},
                "platform": {"type": "string"},
                "name": {"type": "string"},
                "url_or_handle": {"type": "string"},
                "category": {"type": "string"},
                "enabled": {"type": "boolean"},
                "rule": {"type": "object"},
                "rule_id": {"type": "string"},
                "interval_min": {"type": "integer"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "guashop_auto_clip",
        "description": "AutoClip 双引擎智能自动切片、6大营销槽位×4大画面景别切片库与 1+3+5+2+4 切片打乱重组导出引擎：list / slice / update / delete / sync_shots / preview_shuffle / generate_script / run_shuffle / clear_outputs。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list", "slice", "update", "delete", "sync_shots",
                        "preview_shuffle", "generate_script", "run_shuffle", "clear_outputs",
                    ],
                },
                "scope": {"type": "string", "enum": ["product", "global"]},
                "product_id": {"type": "string"},
                "video_paths": {"type": "array", "items": {"type": "string"}},
                "folder_path": {"type": "string"},
                "engine_mode": {"type": "string", "enum": ["hybrid", "visual_fast", "asr_semantic"]},
                "clip_ids": {"type": "array", "items": {"type": "string"}},
                "clip_id": {"type": "string"},
                "slot": {"type": "string"},
                "shot_type": {"type": "string"},
                "shuffle_rule": {"type": "string", "enum": ["odd_even", "random_unique", "reverse_mid", "custom_order"]},
                "variant_count": {"type": "integer"},
                "lock_first_clip": {"type": "boolean"},
                "lock_last_clip": {"type": "boolean"},
                "audio_mode": {"type": "string", "enum": ["reuse_original", "regenerate_tts"]},
                "reuse_submode": {"type": "string", "enum": ["av_sync", "keep_master_audio"]},
                "narration_text": {"type": "string"},
                "voice_provider": {"type": "string"},
                "voice_id": {"type": "string"},
                "burn_subtitles": {"type": "boolean"},
                "real_camera_gps_enabled": {"type": "boolean"},
                "dedup_enhanced": {"type": "boolean"},
                "output_dir": {"type": "string"},
                "prefix": {"type": "string"},
            },
            "required": ["action"],
        },
    },
]


def execute_mcp_tool(service: Service, name: str, arguments: dict[str, Any] | None = None, *, session_id: str = "mcp_default") -> dict[str, Any]:
    """Execute one MCP tool call against `Service` and return structured JSON payload."""
    args = dict(arguments or {})
    service.touch_mcp_session(session_id)

    if name == "guashop_status":
        boot = service.dispatch_rpc("bootstrap", {})
        bal = service.dispatch_rpc("check_balance", {}) if args.get("check_balance") else {"skipped": True}
        return {
            "ok": True,
            "app": boot["app"],
            "active_product": boot["products_state"]["active_product"],
            "product_count": len(boot["products_state"]["items"]),
            "active_task": boot["active_task"],
            "task_count": boot["tasks_state"]["all_count"],
            "font_count": len(boot["fonts_state"]["items"]),
            "qwen_voice_status": boot["voices_state"].get("qwen_status"),
            "models": boot["models_state"],
            "doubao_pool": boot.get("doubao_pool_state"),
            "license": {"authorized": boot["license_state"].get("authorized"), "expires_text": boot["license_state"].get("expires_text", "")},
            "mcp": boot["mcp_state"],
            "balance": bal,
        }

    if name == "guashop_load_rules":
        m = str(args.get("mode") or "all").strip().lower()
        return {"ok": True} | MODE_RULEBOOKS.get(m, MODE_RULEBOOKS["all"])

    if name == "guashop_product":
        act = args["action"]
        mapping = {
            "list": "product_list",
            "create": "product_create",
            "create_from_image": "product_create_from_image",
            "select": "product_select",
            "update": "product_update",
            "delete": "product_delete",
            "add_images": "product_add_images",
            "set_hero_image": "product_set_hero_image",
            "purify_images": "product_purify_images",
            "check_shot_pool": "check_shot_pool",
            "parse_detail_image": "product_parse_detail_image",
            "ingest_videos": "product_ingest_videos",
            "update_shot": "product_update_shot",
            "delete_shot": "product_delete_shot",
            "task_list": "task_list",
            "task_create": "task_create",
            "task_clone": "task_clone",
            "task_select": "task_select",
            "task_delete": "task_delete",
            "fonts_list": "fonts_list",
        }
        return service.dispatch_rpc(mapping[act], args | {"async_job": False})

    if name == "guashop_compliance":
        return service.dispatch_rpc("compliance_scan", args)

    if name == "guashop_clone_studio":
        act = args["action"]
        mapping = {
            "analyze": "clone_analyze",
            "generate_scripts": "clone_generate_scripts",
            "prepare_storyboards": "clone_prepare_storyboards",
            "redraw_storyboard": "clone_redraw_storyboard",
            "confirm_and_produce": "clone_confirm_produce",
            "recompose": "clone_recompose",
            "finalize_cleanup": "clone_finalize_cleanup",
            "rescue_audio": "clone_rescue_audio",
            "get_run": "clone_get_run",
        }
        call_args = dict(args)
        call_args.setdefault("async_job", False)
        return service.dispatch_rpc(mapping[act], call_args)

    if name == "guashop_remix":
        act = args["action"]
        if act == "fission_copy":
            return service.dispatch_rpc("fission_copy", args)
        if act == "export_draft":
            return service.dispatch_rpc("export_draft", args)
        call_args = dict(args)
        call_args.setdefault("async_job", False)
        return service.dispatch_rpc("produce_remix", call_args)

    if name == "guashop_illustration":
        st_patch = dict(args.get("settings") or {})
        if args.get("source_video"):
            st_patch["illustration_source_video"] = args["source_video"]
        if args.get("keep_intro_sec") is not None:
            st_patch["illustration_keep_intro_sec"] = args["keep_intro_sec"]
        if args.get("ratio_pct") is not None:
            st_patch["illustration_ratio_pct"] = args["ratio_pct"]
        if args.get("style"):
            st_patch["illustration_style"] = args["style"]
        return service.dispatch_rpc("produce_illustration", args | {"settings": st_patch, "async_job": bool(args.get("async_job", False))})

    if name == "guashop_video_story":
        act_vs = str(args.get("action") or "produce").strip().lower()
        if act_vs == "generate_3x3_grid":
            return service.dispatch_rpc("story_generate_3x3_grid", args | {"async_job": bool(args.get("async_job", False))})
        if act_vs == "redraw_3x3_grid":
            return service.dispatch_rpc("story_redraw_3x3_grid", args | {"async_job": bool(args.get("async_job", False))})
        st_patch = dict(args.get("settings") or {})
        if args.get("intro_video") is not None:
            st_patch["story_intro_video"] = args["intro_video"]
        if args.get("images") is not None:
            st_patch["story_images"] = args["images"]
        if args.get("narration_text") is not None:
            st_patch["narration_text"] = args["narration_text"]
        return service.dispatch_rpc("produce_video_story", args | {"settings": st_patch, "async_job": bool(args.get("async_job", False))})

    if name == "guashop_voice":
        act = args["action"]
        if act == "status":
            return service.dispatch_rpc("voice_list", {})
        if act == "start_qwen":
            return service.dispatch_rpc("voice_start_qwen", {})
        if act == "clone_voice":
            return service.dispatch_rpc("voice_clone_create", args)
        if act == "delete_voice":
            return service.dispatch_rpc("voice_clone_delete", args)
        if act == "synthesize":
            return service.dispatch_rpc("prepare_narration", args)

    if name == "guashop_models_and_jobs":
        act = args["action"]
        if act == "list_models":
            return service.dispatch_rpc("models_list", {})
        if act == "save_model":
            return service.dispatch_rpc("models_save", args)
        if act == "sync_peer_keys":
            return service.dispatch_rpc("models_sync_peer", {})
        if act == "check_balance":
            return service.dispatch_rpc("check_balance", args)
        if act == "doubao_pool_status":
            return service.dispatch_rpc("doubao_pool_status", args)
        if act == "doubao_pool_save":
            return service.dispatch_rpc("doubao_pool_save", args)
        if act == "doubao_pool_disconnect":
            return service.dispatch_rpc("doubao_pool_disconnect", args)
        if act == "job_status":
            return service.dispatch_rpc("job_status", args)
        if act == "job_cancel":
            return service.dispatch_rpc("job_cancel", args)
        if act == "clean_cache":
            return service.dispatch_rpc("clean_temp_cache", {})
        if act == "job_wait":
            deadline = time.time() + float(args.get("timeout_sec") or 600.0)
            jid = str(args.get("job_id") or "")
            while time.time() < deadline:
                j = service.get_job(jid)
                if j["status"] in ("completed", "failed", "cancelled"):
                    return j
                time.sleep(1.0)
            return service.get_job(jid)

    if name == "guashop_clone_v2":
        act = str(args["action"]).strip().lower()
        mapping = {
            "parse_link": "clone_v2_parse_link",
            "build_shots": "clone_v2_build_shots",
            "get_run": "clone_v2_get_run",
            "update_shots": "clone_v2_update_shots",
            "redraw_shot": "clone_v2_redraw_shot",
            "ai_rewrite_copy": "clone_v2_ai_rewrite_copy",
            "forensics": "clone_v2_forensics",
            "upscale_video": "clone_v2_upscale_video",
            "produce": "clone_v2_produce",
            "batch_enqueue": "clone_v2_batch_enqueue",
            "batch_list": "clone_v2_batch_list",
            "batch_remove": "clone_v2_batch_remove",
            "batch_clear": "clone_v2_batch_clear",
            "batch_run": "clone_v2_batch_run",
        }
        call_args = dict(args)
        call_args.setdefault("async_job", False)
        return service.dispatch_rpc(mapping[act], call_args)

    if name == "guashop_radar_uncut":
        act = str(args["action"]).strip().lower()
        mapping = {
            "platforms": "radar_platforms",
            "list": "radar_list",
            "clear": "radar_clear_items",
            "browser_status": "radar_browser_status",
            "browser_open": "radar_browser_open",
            "browser_sniff": "radar_browser_sniff",
            "cdp_probe": "radar_cdp_probe",
            "cdp_sniff": "radar_cdp_sniff",
            "import_data": "radar_import_data",
            "download_items": "radar_download_items",
            "run_uncut": "radar_run_uncut",
            "preview_video": "radar_preview_video",
            "product_groups": "radar_product_groups",
            "account_sessions": "radar_account_sessions",
            "query_ranking": "radar_query_ranking",
        }
        return service.dispatch_rpc(mapping[act], dict(args))

    if name == "guashop_uncut_fission":
        act = str(args["action"]).strip().lower()
        mapping = {
            "list": "uncut_list_materials",
            "add_materials": "uncut_add_materials",
            "scan_wechat_cache": "uncut_scan_wechat_cache",
            "parse_link": "uncut_parse_and_download_link",
            "clear": "uncut_clear_materials",
            "remove": "uncut_remove_materials",
            "run_fission": "uncut_run_fission",
            "self_check_diff": "uncut_self_check_diff",
            "get_logs": "uncut_get_logs",
            "clear_logs": "uncut_clear_logs",
            "cache_stats": "uncut_cache_stats",
            "clear_cache": "uncut_clear_cache",
        }
        call_args = dict(args)
        call_args.setdefault("async_job", False)
        return service.dispatch_rpc(mapping[act], call_args)

    if name == "guashop_shop_monitor":
        act = str(args["action"]).strip().lower()
        mapping = {
            "list": "shop_monitor_list",
            "add_peer": "shop_monitor_add_peer",
            "remove_peer": "shop_monitor_remove_peer",
            "toggle_peer": "shop_monitor_toggle_peer",
            "check_peers": "shop_monitor_check_peers",
            "mark_read": "shop_monitor_mark_read",
            "save_rule": "shop_monitor_save_rule",
            "delete_rule": "shop_monitor_delete_rule",
            "toggle_rule": "shop_monitor_toggle_rule",
            "check_rules": "shop_monitor_check_rules",
            "clear_logs": "shop_monitor_clear_logs",
            "start_timer": "shop_monitor_start_timer",
            "stop_timer": "shop_monitor_stop_timer",
        }
        call_args = dict(args)
        call_args.setdefault("async_job", False)
        return service.dispatch_rpc(mapping[act], call_args)

    if name == "guashop_auto_clip":
        act = str(args["action"]).strip().lower()
        mapping = {
            "list": "auto_clip_state",
            "slice": "auto_clip_slice",
            "update": "auto_clip_update",
            "delete": "auto_clip_delete",
            "sync_shots": "auto_clip_sync_shots",
            "preview_shuffle": "auto_clip_preview_shuffle",
            "generate_script": "auto_clip_generate_script",
            "run_shuffle": "auto_clip_run_shuffle",
            "clear_outputs": "auto_clip_clear_outputs",
        }
        call_args = dict(args)
        call_args.setdefault("async_job", False)
        return service.dispatch_rpc(mapping[act], call_args)

    raise ValueError(f"未知的 MCP 工具：{name}")


def handle_jsonrpc_message(service: Service, msg: dict[str, Any], *, session_id: str = "http_mcp") -> dict[str, Any] | None:
    """Process a single MCP JSON-RPC 2.0 request/notification."""
    method = str(msg.get("method") or "")
    req_id = msg.get("id")

    if method.startswith("notifications/"):
        return None

    try:
        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "guashop-mcp", "title": APP_NAME, "version": APP_VERSION},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": MCP_TOOLS}
        elif method == "tools/call":
            params = msg.get("params") or {}
            tname = str(params.get("name") or "")
            targs = params.get("arguments") or {}
            out = execute_mcp_tool(service, tname, targs, session_id=session_id)
            result = {
                "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                "isError": False,
            }
        else:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    except Exception as exc:
        if method == "tools/call":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            }
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}}


class LiveHttpMcpServer:
    """Embedded HTTP Server (`http://127.0.0.1:8766/mcp` + `/api/rpc` UI fallback)."""

    def __init__(self, service: Service, host: str = MCP_HOST, port: int = MCP_PORT) -> None:
        self.service = service
        self.host = host
        self.port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> int:
        svc = self.service

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _send_json(self, status: int, data: Any) -> None:
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Private-Network", "true")
                    self.end_headers()
                    self.wfile.write(raw)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Mcp-Session-Id, Range")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.end_headers()

            def _serve_file_with_range(self, file_path: Path, content_type: str, *, cache_control: str = "public, max-age=3600") -> None:
                try:
                    total_size = file_path.stat().st_size
                except OSError:
                    self.send_response(404)
                    self.end_headers()
                    return

                range_hdr = str(self.headers.get("Range") or "").strip()
                start = 0
                end = max(0, total_size - 1)
                is_partial = False
                if range_hdr.startswith("bytes=") and total_size > 0:
                    m_rng = re.match(r"bytes=(\d*)-(\d*)", range_hdr)
                    if m_rng:
                        s_str, e_str = m_rng.group(1), m_rng.group(2)
                        if s_str:
                            start = min(int(s_str), total_size - 1)
                            end = min(int(e_str), total_size - 1) if e_str else total_size - 1
                            is_partial = True
                        elif e_str:
                            suffix_len = min(int(e_str), total_size)
                            start = max(0, total_size - suffix_len)
                            end = total_size - 1
                            is_partial = True

                length = max(0, end - start + 1) if total_size > 0 else 0
                try:
                    self.send_response(206 if is_partial else 200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Accept-Ranges", "bytes")
                    if is_partial:
                        self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
                    self.send_header("Content-Length", str(length))
                    self.send_header("Cache-Control", cache_control)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Private-Network", "true")
                    self.end_headers()
                    if length > 0:
                        with open(file_path, "rb") as fh:
                            fh.seek(start)
                            rem = length
                            while rem > 0:
                                blk = fh.read(min(65536, rem))
                                if not blk:
                                    break
                                self.wfile.write(blk)
                                rem -= len(blk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return

            def _handle_progressive_preview_webm(self, qs: dict[str, list[str]]) -> None:
                item_id = unquote((qs.get("item_id") or [""])[0]).strip()
                raw_vp = unquote((qs.get("video_path") or qs.get("path") or [""])[0]).strip()
                raw_vu = unquote((qs.get("video_url") or qs.get("url") or [""])[0]).strip()
                raw_dk = unquote((qs.get("decode_key") or [""])[0]).strip()

                local_p, direct_u, _cov, dec_k = _resolve_stream_target(
                    svc,
                    item_id=item_id,
                    video_path=raw_vp,
                    video_url=raw_vu,
                    decode_key=raw_dk,
                    allow_live_probe=True,
                )

                has_local = bool(local_p and Path(local_p).is_file())
                if has_local and local_p.lower().endswith(".webm") and not dec_k:
                    self._serve_file_with_range(Path(local_p).resolve(), "video/webm")
                    return

                if has_local:
                    p_res = Path(local_p).resolve()
                    st = p_res.stat()
                    fp = hashlib.sha1(f"loc|{p_res}|{st.st_size}|{st.st_mtime_ns}|{dec_k}".encode("utf-8", errors="ignore")).hexdigest()[:16]
                elif direct_u.startswith(("http://", "https://")):
                    stable_u = item_id or direct_u.split("?", 1)[0]
                    fp = hashlib.sha1(f"net|{stable_u}|{dec_k}".encode("utf-8", errors="ignore")).hexdigest()[:16]
                else:
                    self.send_response(404)
                    self.end_headers()
                    return

                cache_dir = (svc.store.root / "web_preview_cache").resolve()
                cache_dir.mkdir(parents=True, exist_ok=True)
                cached_webm = cache_dir / f"preview_v4_{fp}.webm"
                if cached_webm.is_file() and cached_webm.stat().st_size > 1024:
                    self._serve_file_with_range(cached_webm, "video/webm")
                    return

                known_dur = 0.0
                stored_dur = 0.0
                if item_id:
                    try:
                        hit_it = next((x for x in svc.radar_hub._load_items() if str(x.get("id") or "") == item_id), None)
                        if hit_it is not None:
                            stored_dur = float(hit_it.get("duration") or 0.0)
                            known_dur = stored_dur
                    except Exception:
                        known_dur = 0.0
                if has_local and not dec_k and known_dur <= 0.0:
                    try:
                        known_dur = round(float(probe_media(Path(local_p).resolve()).get("duration") or 0.0), 1)
                    except Exception:
                        known_dur = 0.0

                # Short local SSD clips (<= 20s): transcode directly to cached_webm in ~0.2s so first play immediately supports HTTP Range seeking
                if has_local and not dec_k and 0.1 <= known_dur <= 20.0:
                    local_short = Path(local_p).resolve()
                    ff_exe_s = find_ffmpeg()
                    tmp_short = cache_dir / f".short_v4_{fp}_{uuid.uuid4().hex[:6]}.webm"
                    proc_s = subprocess.run(
                        [
                            ff_exe_s, "-y", "-hide_banner", "-loglevel", "error",
                            "-i", str(local_short),
                            "-map", "0:v:0", "-map", "0:a:0?",
                            "-vf", "scale='min(368,iw)':-2", "-r", "24",
                            "-c:v", "libvpx", "-threads", "8", "-row-mt", "1",
                            "-b:v", "520k", "-crf", "32", "-deadline", "realtime", "-cpu-used", "8", "-g", "30",
                            "-c:a", "libvorbis", "-q:a", "3", "-f", "webm", str(tmp_short),
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        env=_proxy_free_env(),
                        timeout=15,
                        creationflags=CREATE_NO_WINDOW,
                    )
                    if proc_s.returncode == 0 and tmp_short.is_file() and tmp_short.stat().st_size > 1024:
                        try:
                            os.replace(str(tmp_short), str(cached_webm))
                        except OSError:
                            tmp_short.unlink(missing_ok=True)
                    else:
                        tmp_short.unlink(missing_ok=True)
                    if cached_webm.is_file() and cached_webm.stat().st_size > 1024:
                        if item_id:
                            upd_s = svc.radar_hub.update_item_duration(item_id, known_dur)
                            if upd_s.get("updated"):
                                try:
                                    svc._broadcast("radar_item_duration", {"item_id": item_id, "duration": known_dur})
                                except Exception:
                                    pass
                        self._serve_file_with_range(cached_webm, "video/webm")
                        return

                ff_exe = find_ffmpeg()
                tmp_webm = cache_dir / f".stream_v4_{fp}_{uuid.uuid4().hex[:6]}.webm"
                cmd = [ff_exe, "-hide_banner", "-loglevel", "info", "-analyzeduration", "2000000", "-probesize", "5000000"]
                stdin_mode: Any = subprocess.DEVNULL
                feeder_stop = threading.Event()

                if has_local:
                    local_src = Path(local_p).resolve()
                    if dec_k:
                        from .uncut_fission_engine import decrypt_wechat_channels_file

                        dec_mp4 = cache_dir / f"wxdec_{fp}.mp4"
                        if not dec_mp4.is_file() or dec_mp4.stat().st_size < 1024:
                            decrypt_wechat_channels_file(local_src, dec_mp4, decode_key=dec_k)
                        if dec_mp4.is_file():
                            local_src = dec_mp4
                    cmd.extend(["-i", str(local_src)])
                elif dec_k:
                    stdin_mode = subprocess.PIPE
                    cmd.extend(["-i", "pipe:0"])
                else:
                    ref = _referer_for_media_url(direct_u)
                    cmd.extend(["-user_agent", _STREAM_UA])
                    if ref:
                        cmd.extend(["-headers", f"Referer: {ref}\r\n"])
                    cmd.extend(["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "2", "-i", direct_u])

                # Real-time progressive `pipe:1` WebM streaming (~0.35s time-to-first-frame, full video length, zero disk blocking!)
                cmd.extend(
                    [
                        "-map", "0:v:0",
                        "-map", "0:a:0?",
                        "-vf", "scale='min(368,iw)':-2",
                        "-r", "24",
                        "-c:v", "libvpx",
                        "-threads", "8",
                        "-row-mt", "1",
                        "-b:v", "520k",
                        "-crf", "32",
                        "-deadline", "realtime",
                        "-cpu-used", "8",
                        "-g", "30",
                        "-c:a", "libvorbis",
                        "-q:a", "3",
                        "-f", "webm",
                        "pipe:1",
                    ]
                )

                proc = subprocess.Popen(
                    cmd,
                    stdin=stdin_mode,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=_proxy_free_env(),
                    creationflags=CREATE_NO_WINDOW,
                )

                stderr_holder: dict[str, float] = {"dur": 0.0}
                stderr_dur_ready = threading.Event()

                def _stderr_reader() -> None:
                    buf = bytearray()
                    try:
                        assert proc.stderr is not None
                        while True:
                            piece = proc.stderr.read1(4096) if hasattr(proc.stderr, "read1") else proc.stderr.read(4096)
                            if not piece:
                                break
                            if not stderr_dur_ready.is_set() and len(buf) < 65536:
                                buf.extend(piece)
                                d_parsed = _parse_ffmpeg_stderr_duration(buf)
                                if d_parsed > 0.0:
                                    stderr_holder["dur"] = d_parsed
                                    stderr_dur_ready.set()
                    except Exception:
                        pass
                    finally:
                        stderr_dur_ready.set()

                threading.Thread(target=_stderr_reader, daemon=True, name="webm-stderr-dur").start()

                if not has_local and dec_k and proc.stdin is not None:
                    from .uncut_fission_engine import WECHAT_HEADER_XOR_LEN, decrypt_wechat_channels_bytes

                    ref_wx = _referer_for_media_url(direct_u)

                    def _wx_pipe_feeder() -> None:
                        for bypass in (True, False):
                            if feeder_stop.is_set():
                                break
                            sess = requests.Session()
                            if bypass:
                                sess.trust_env = False
                                sess.proxies = {"http": "", "https": ""}
                            wrote_any = False
                            try:
                                hdrs = {"User-Agent": _STREAM_UA}
                                if ref_wx:
                                    hdrs["Referer"] = ref_wx
                                with sess.get(direct_u, headers=hdrs, stream=True, timeout=(4.5, 60.0), allow_redirects=True) as resp:
                                    if not resp.ok:
                                        continue
                                    head_buf = bytearray()
                                    header_flushed = False
                                    for chunk in resp.iter_content(chunk_size=65536):
                                        if feeder_stop.is_set() or not chunk:
                                            break
                                        assert proc.stdin is not None
                                        if not header_flushed:
                                            head_buf.extend(chunk)
                                            if len(head_buf) >= WECHAT_HEADER_XOR_LEN:
                                                dec_head = decrypt_wechat_channels_bytes(bytes(head_buf[:WECHAT_HEADER_XOR_LEN]), dec_k)
                                                tail_plain = bytes(head_buf[WECHAT_HEADER_XOR_LEN:])
                                                proc.stdin.write(dec_head)
                                                if tail_plain:
                                                    proc.stdin.write(tail_plain)
                                                proc.stdin.flush()
                                                head_buf.clear()
                                                header_flushed = True
                                                wrote_any = True
                                        else:
                                            proc.stdin.write(chunk)
                                            proc.stdin.flush()
                                            wrote_any = True
                                    if not header_flushed and head_buf and not feeder_stop.is_set():
                                        dec_small = decrypt_wechat_channels_bytes(bytes(head_buf), dec_k)
                                        assert proc.stdin is not None
                                        proc.stdin.write(dec_small)
                                        proc.stdin.flush()
                                        wrote_any = True
                                    if wrote_any:
                                        break
                            except Exception:
                                if wrote_any:
                                    break
                            finally:
                                sess.close()
                        try:
                            if proc.stdin is not None:
                                proc.stdin.close()
                        except Exception:
                            pass

                    threading.Thread(target=_wx_pipe_feeder, daemon=True, name="wx-preview-feeder").start()

                head_buf = bytearray()
                try:
                    assert proc.stdout is not None
                    while len(head_buf) < 32768:
                        piece = proc.stdout.read1(16384) if hasattr(proc.stdout, "read1") else proc.stdout.read(8192)
                        if not piece:
                            break
                        head_buf.extend(piece)
                        if b"\x1f\x43\xb6\x75" in head_buf:
                            break
                except Exception:
                    pass

                if len(head_buf) < 64:
                    feeder_stop.set()
                    try:
                        proc.kill()
                        proc.wait(timeout=1.5)
                    except Exception:
                        pass
                    self.send_response(502)
                    self.end_headers()
                    return

                if known_dur <= 0.0:
                    stderr_dur_ready.wait(timeout=0.08)
                eff_dur = known_dur if known_dur > 0.0 else stderr_holder["dur"]
                if eff_dur > 0.0 and item_id and stored_dur <= 0.0:
                    try:
                        upd_r = svc.radar_hub.update_item_duration(item_id, eff_dur)
                        if upd_r.get("updated"):
                            svc._broadcast("radar_item_duration", {"item_id": item_id, "duration": eff_dur})
                    except Exception:
                        pass

                first_chunk = _inject_webm_duration_ebml(bytes(head_buf), eff_dur) if eff_dur > 0.0 else bytes(head_buf)
                client_aborted = False
                total_streamed = 0

                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "video/webm")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Video-Duration", f"{eff_dur:.1f}" if eff_dur > 0 else "0")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()

                    with open(tmp_webm, "wb") as tee_fh:
                        tee_fh.write(first_chunk)
                        self.wfile.write(first_chunk)
                        self.wfile.flush()
                        total_streamed += len(first_chunk)

                        assert proc.stdout is not None
                        while True:
                            chunk = proc.stdout.read1(32768) if hasattr(proc.stdout, "read1") else proc.stdout.read(32768)
                            if not chunk:
                                break
                            tee_fh.write(chunk)
                            self.wfile.write(chunk)
                            self.wfile.flush()
                            total_streamed += len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    client_aborted = True
                finally:
                    feeder_stop.set()
                    try:
                        if proc.stdin is not None:
                            proc.stdin.close()
                    except Exception:
                        pass
                    if proc.poll() is None:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    try:
                        proc.wait(timeout=2.0)
                    except Exception:
                        pass
                    for pipe_obj in (proc.stdout, proc.stderr):
                        if pipe_obj is not None:
                            try:
                                pipe_obj.close()
                            except Exception:
                                pass

                if not client_aborted and proc.returncode == 0 and total_streamed > 1024 and tmp_webm.is_file():
                    try:
                        if not cached_webm.is_file():
                            os.replace(str(tmp_webm), str(cached_webm))
                        else:
                            tmp_webm.unlink(missing_ok=True)
                    except OSError:
                        tmp_webm.unlink(missing_ok=True)
                else:
                    tmp_webm.unlink(missing_ok=True)

            def _handle_raw_mp4_passthrough(self, qs: dict[str, list[str]], *, head_only: bool = False) -> None:
                """Zero-transcode HTTP 200/206 Range raw MP4 passthrough (injects Referer + optional WeChat ISAAC-64 128KB XOR) for GPU QMediaPlayer."""
                item_id = ((qs.get("item_id") or [""])[0]).strip()
                raw_vp = ((qs.get("video_path") or qs.get("path") or [""])[0]).strip()
                raw_vu = ((qs.get("video_url") or qs.get("url") or [""])[0]).strip()
                raw_dk = ((qs.get("decode_key") or [""])[0]).strip()

                local_p, direct_u, _cov, dec_k = _resolve_stream_target(
                    svc,
                    item_id=item_id,
                    video_path=raw_vp,
                    video_url=raw_vu,
                    decode_key=raw_dk,
                    allow_live_probe=True,
                )

                if local_p and Path(local_p).is_file():
                    lp_res = Path(local_p).resolve()
                    if dec_k:
                        from .uncut_fission_engine import decrypt_wechat_channels_file

                        cache_dir = (svc.store.root / "web_preview_cache").resolve()
                        cache_dir.mkdir(parents=True, exist_ok=True)
                        fp = hashlib.sha1(f"loc|{lp_res}|{lp_res.stat().st_size}|{dec_k}".encode("utf-8", errors="ignore")).hexdigest()[:16]
                        dec_mp4 = cache_dir / f"wxdec_{fp}.mp4"
                        if not dec_mp4.is_file() or dec_mp4.stat().st_size < 1024:
                            decrypt_wechat_channels_file(lp_res, dec_mp4, decode_key=dec_k)
                        if dec_mp4.is_file():
                            lp_res = dec_mp4
                    ctype = mimetypes.guess_type(str(lp_res))[0] or "video/mp4"
                    self._serve_file_with_range(lp_res, ctype)
                    return

                if not direct_u.startswith(("http://", "https://")):
                    self.send_response(404)
                    self.end_headers()
                    return

                ref = _referer_for_media_url(direct_u)
                hdrs: dict[str, str] = {
                    "User-Agent": _STREAM_UA,
                    "Accept": "*/*",
                    "Accept-Encoding": "identity",
                }
                if ref:
                    hdrs["Referer"] = ref
                req_range = self.headers.get("Range")
                if req_range:
                    hdrs["Range"] = req_range

                keystream_128k: bytes | None = None
                cur_offset = 0
                if dec_k:
                    from .uncut_fission_engine import (
                        WECHAT_HEADER_XOR_LEN,
                        _ISO_BMFF_FOURCCS,
                        _candidate_wechat_keystreams,
                        _parse_uint64_key,
                    )

                    ks_cache_key = f"{direct_u.split('?', 1)[0]}|{dec_k}"
                    if ks_cache_key in _WX_KEYSTREAM_CACHE:
                        keystream_128k = _WX_KEYSTREAM_CACHE[ks_cache_key]
                    else:
                        cands = _candidate_wechat_keystreams(_parse_uint64_key(dec_k), WECHAT_HEADER_XOR_LEN)
                        chosen_ks: bytes | None = cands[0]
                        try:
                            probe_hdrs = {"User-Agent": _STREAM_UA, "Range": "bytes=0-15"}
                            if ref:
                                probe_hdrs["Referer"] = ref
                            with _DIRECT_POOL_SESSION.get(direct_u, headers=probe_hdrs, timeout=(3.5, 6.0), allow_redirects=True) as pr:
                                h16 = pr.content[:16]
                                if len(h16) >= 8:
                                    if h16[4:8] == b"ftyp":
                                        chosen_ks = None
                                    else:
                                        for ks_c in cands:
                                            fcc = bytes(h16[4 + i] ^ ks_c[4 + i] for i in range(4))
                                            if fcc == b"ftyp":
                                                chosen_ks = ks_c
                                                break
                                        else:
                                            for ks_c in cands:
                                                fcc = bytes(h16[4 + i] ^ ks_c[4 + i] for i in range(4))
                                                if fcc in _ISO_BMFF_FOURCCS:
                                                    chosen_ks = ks_c
                                                    break
                        except Exception:
                            pass
                        if len(_WX_KEYSTREAM_CACHE) > 128:
                            _WX_KEYSTREAM_CACHE.clear()
                        _WX_KEYSTREAM_CACHE[ks_cache_key] = chosen_ks
                        keystream_128k = chosen_ks
                    if req_range:
                        m_rng = re.match(r"bytes=(\d+)-", req_range.strip())
                        if m_rng:
                            cur_offset = int(m_rng.group(1))

                try:
                    with _DIRECT_POOL_SESSION.get(direct_u, headers=hdrs, stream=True, timeout=(4.5, 45.0), allow_redirects=True) as up_resp:
                        if up_resp.status_code >= 400:
                            self.send_response(up_resp.status_code)
                            self.end_headers()
                            return
                        c_range = up_resp.headers.get("Content-Range") or ""
                        if c_range and keystream_128k is not None:
                            m_cr = re.search(r"bytes\s+(\d+)-", c_range)
                            if m_cr:
                                cur_offset = int(m_cr.group(1))
                        self.send_response(up_resp.status_code)
                        self.send_header("Content-Type", up_resp.headers.get("Content-Type") or "video/mp4")
                        self.send_header("Accept-Ranges", "bytes")
                        if up_resp.headers.get("Content-Length"):
                            self.send_header("Content-Length", up_resp.headers["Content-Length"])
                        if c_range:
                            self.send_header("Content-Range", c_range)
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.end_headers()
                        if head_only:
                            return
                        for chunk in up_resp.iter_content(chunk_size=131072):
                            if not chunk:
                                break
                            if keystream_128k is not None and cur_offset < len(keystream_128k):
                                overlap = min(len(chunk), len(keystream_128k) - cur_offset)
                                xored = bytes(a ^ b for a, b in zip(chunk[:overlap], keystream_128k[cur_offset : cur_offset + overlap]))
                                out_chunk = xored + chunk[overlap:]
                            else:
                                out_chunk = chunk
                            cur_offset += len(chunk)
                            self.wfile.write(out_chunk)
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError, requests.RequestException):
                    return

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, HEAD, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Mcp-Session-Id, Range")
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Access-Control-Max-Age", "86400")
                self.end_headers()

            def do_HEAD(self) -> None:
                parsed = urlsplit(self.path)
                if parsed.path.startswith("/health"):
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.end_headers()
                    return
                if parsed.path.startswith("/api/raw_mp4"):
                    qs = parse_qs(parsed.query)
                    self._handle_raw_mp4_passthrough(qs, head_only=True)
                    return
                self.send_response(200)
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()

            def do_GET(self) -> None:
                parsed = urlsplit(self.path)
                if parsed.path.startswith("/health"):
                    self._send_json(200, {"ok": True, "app": APP_NAME, "version": APP_VERSION, "mcp_port": self.server.server_port})
                    return
                if parsed.path.startswith("/api/ext/ping"):
                    qs = parse_qs(parsed.query)
                    browser_tag = unquote((qs.get("browser") or ["chromium_mv3"])[0]).strip()
                    if hasattr(svc, "touch_browser_extension_heartbeat"):
                        svc.touch_browser_extension_heartbeat(source=browser_tag)
                    total_cnt = 0
                    picks_cnt = 0
                    auto_on = True
                    try:
                        total_cnt = len(svc.radar_hub._load_items())
                        picks_items, _ = svc.radar_hub._load_self_picks()
                        picks_cnt = len(picks_items)
                        auto_on = bool(svc.radar_hub.get_harvest_prefs().get("auto_harvest_enabled", True))
                    except Exception:
                        pass
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "app": APP_NAME,
                            "version": APP_VERSION,
                            "port": self.server.server_port,
                            "total_items": total_cnt,
                            "self_picks_count": picks_cnt,
                            "auto_harvest_enabled": auto_on,
                        },
                    )
                    return
                if parsed.path.startswith("/api/ext/qianchuan_queue"):
                    self._send_json(200, svc.radar_hub.get_qianchuan_upload_queue())
                    return
                if parsed.path.startswith("/api/ext/staged_file"):
                    qs = parse_qs(parsed.query)
                    tok = unquote((qs.get("token") or [""])[0]).strip()
                    staged = svc.radar_hub.resolve_staged_file(tok)
                    if staged is not None and staged.is_file():
                        ctype = mimetypes.guess_type(str(staged))[0] or "application/octet-stream"
                        self._serve_file_with_range(staged, ctype, cache_control="no-store")
                        return
                    self.send_response(404)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    return
                if parsed.path.startswith("/api/cover.jpg"):
                    qs = parse_qs(parsed.query)
                    cov_file = _ensure_cover_jpg(
                        svc,
                        item_id=unquote((qs.get("item_id") or [""])[0]).strip(),
                        video_path=unquote((qs.get("video_path") or qs.get("path") or [""])[0]).strip(),
                        video_url=unquote((qs.get("video_url") or qs.get("url") or [""])[0]).strip(),
                        cover_url=unquote((qs.get("cover_url") or [""])[0]).strip(),
                        decode_key=unquote((qs.get("decode_key") or [""])[0]).strip(),
                    )
                    if cov_file is not None and cov_file.is_file():
                        ctype = mimetypes.guess_type(str(cov_file))[0] or "image/jpeg"
                        self._serve_file_with_range(cov_file, ctype, cache_control="public, max-age=86400")
                        return
                    self.send_response(404)
                    self.end_headers()
                    return
                if parsed.path.startswith("/api/raw_mp4"):
                    qs = parse_qs(parsed.query)
                    self._handle_raw_mp4_passthrough(qs)
                    return
                if parsed.path.startswith("/api/preview.webm"):
                    qs = parse_qs(parsed.query)
                    self._handle_progressive_preview_webm(qs)
                    return
                if parsed.path.startswith("/api/media"):
                    qs = parse_qs(parsed.query)
                    raw_p = (qs.get("path") or [""])[0]
                    mp = Path(unquote(raw_p))
                    if mp.is_file():
                        ctype = mimetypes.guess_type(str(mp))[0] or "application/octet-stream"
                        self._serve_file_with_range(mp, ctype)
                        return
                    self.send_response(404)
                    self.end_headers()
                    return
                self._send_json(200, svc.mcp_info())

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
                sid = self.headers.get("Mcp-Session-Id") or "http_client"
                if self.path.startswith("/api/ext/ingest"):
                    try:
                        plat_arg = str(body.get("platform") or body.get("platform_guess") or "auto")
                        res = svc.radar_hub.ingest_sniffed_items(body, platform=plat_arg)
                        src_tag = str(body.get("source") or "browser_extension")
                        p_url = str(body.get("page_url") or body.get("tab_url") or "")
                        if hasattr(svc, "touch_browser_extension_heartbeat"):
                            svc.touch_browser_extension_heartbeat(
                                source=src_tag,
                                page_url=p_url,
                                added=int(res.get("added") or 0),
                                batch_size=len(body.get("items") or []) if isinstance(body.get("items"), list) else 0,
                            )
                        svc._broadcast(
                            "radar_sniffed",
                            {
                                "added": int(res.get("added") or 0),
                                "total": int(res.get("total") or 0),
                                "source": src_tag,
                                "page_url": p_url,
                            },
                        )
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "added": int(res.get("added") or 0),
                                "total": int(res.get("total") or 0),
                                "port": self.server.server_port,
                                "auto_harvest_enabled": bool(svc.radar_hub.get_harvest_prefs().get("auto_harvest_enabled", False)),
                            },
                        )
                    except Exception as exc:
                        self._send_json(200, {"ok": False, "error": str(exc)})
                    return
                if self.path.startswith("/api/ext/prefs"):
                    try:
                        auto_flag = bool(body.get("auto_harvest_enabled", False))
                        res_pr = svc.radar_hub.set_harvest_prefs(auto_flag)
                        svc._broadcast("radar_harvest_prefs_changed", {"auto_harvest_enabled": auto_flag, "source": "browser_overlay"})
                        self._send_json(200, {"ok": True, **res_pr, "port": self.server.server_port})
                    except Exception as exc:
                        self._send_json(200, {"ok": False, "error": str(exc)})
                    return
                if self.path.startswith("/api/ext/self_pick"):
                    try:
                        prods = body.get("products") if isinstance(body.get("products"), list) else [body]
                        res_sp = svc.radar_hub.self_pick_add(
                            prods,
                            default_group=str(body.get("group") or "默认分组"),
                        )
                        svc._broadcast(
                            "self_picks_updated",
                            {
                                "added": int(res_sp.get("added") or 0),
                                "updated": int(res_sp.get("updated") or 0),
                                "total": int(res_sp.get("total") or 0),
                                "source": str(body.get("source") or "external_overlay"),
                            },
                        )
                        self._send_json(200, {"ok": True, **res_sp, "port": self.server.server_port})
                    except Exception as exc:
                        self._send_json(200, {"ok": False, "error": str(exc)})
                    return
                if self.path.startswith("/api/ext/search_1688_image"):
                    try:
                        res_img = svc.radar_hub.search_1688_by_image(
                            image_path=str(body.get("image_path") or ""),
                            image_url=str(body.get("image_url") or body.get("cover_url") or ""),
                            video_path=str(body.get("video_path") or ""),
                            item_id=str(body.get("item_id") or ""),
                            pick_id=str(body.get("pick_id") or ""),
                            fallback_keyword=str(body.get("fallback_keyword") or body.get("product_name") or body.get("title") or ""),
                            open_browser=bool(body.get("open_browser", True)),
                        )
                        self._send_json(200, {"ok": True, **res_img, "port": self.server.server_port})
                    except Exception as exc:
                        self._send_json(200, {"ok": False, "error": str(exc)})
                    return
                if self.path.startswith("/api/ext/direct_video_action"):
                    try:
                        res_act = svc.radar_hub.trigger_browser_video_action(body if isinstance(body, dict) else {})
                        self._send_json(200, {"ok": True, **res_act, "port": self.server.server_port})
                    except Exception as exc:
                        self._send_json(200, {"ok": False, "error": str(exc)})
                    return
                if self.path.startswith("/api/ext/qianchuan_cdp_fill"):
                    try:
                        res_qc = svc.radar_hub.fill_qianchuan_upload_via_cdp(
                            body if isinstance(body, dict) else {},
                            page_url=str((body or {}).get("page_url") or ""),
                        )
                        self._send_json(200, {**res_qc, "port": self.server.server_port})
                    except Exception as exc:
                        self._send_json(200, {"ok": False, "filled": 0, "error": str(exc)})
                    return
                if self.path.startswith("/api/rpc"):
                    try:
                        res = svc.dispatch_rpc(str(body.get("method") or ""), body.get("args") or {})
                        self._send_json(200, {"ok": True, "result": res})
                    except Exception as exc:
                        self._send_json(200, {"ok": False, "error": str(exc)})
                    return
                resp = handle_jsonrpc_message(svc, body, session_id=sid)
                if resp is None:
                    self.send_response(202)
                    self.end_headers()
                else:
                    self._send_json(200, resp)

        # Kernel-enforced SO_EXCLUSIVEADDRUSE: never touches or hijacks any occupied port!
        chosen_httpd: _ExclusiveThreadingHTTPServer | None = None
        candidates = [0] if self.port == 0 else list(range(max(1024, self.port), max(1024, self.port) + 120)) + [0]
        for cand_port in candidates:
            try:
                chosen_httpd = _ExclusiveThreadingHTTPServer((self.host, cand_port), _Handler)
                break
            except OSError:
                continue
        if chosen_httpd is None:
            chosen_httpd = _ExclusiveThreadingHTTPServer((self.host, 0), _Handler)

        self._httpd = chosen_httpd
        self.port = int(self._httpd.server_port)
        svc.live_mcp_port = self.port
        svc.live_http_started = True
        port_record_path = svc.store.root / "mcp-active-port.json"
        try:
            atomic_json(port_record_path, {"host": self.host, "port": self.port, "pid": os.getpid()})
        except Exception:
            pass
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True, name="guashop-mcp-http")
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self.service.live_http_started = False
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
        try:
            pfile = self.service.store.root / "mcp-active-port.json"
            if pfile.is_file():
                info = json.loads(pfile.read_text(encoding="utf-8"))
                if int(info.get("pid") or 0) == os.getpid():
                    pfile.unlink(missing_ok=True)
        except Exception:
            pass
