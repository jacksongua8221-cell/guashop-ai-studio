"""Crow Video v2.6.1 4-Matrix 1-to-N Dedup, 3s Hook Fission, Multi-Platform Link Parser & WeChat Isaac64 Decryptor."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import html
import inspect
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable
import urllib.parse
import uuid

import requests

from .config import ASSETS, OUTPUTS, VIDEO_EXTS, Store, now_iso
from .media_engine import (
    CREATE_NO_WINDOW,
    SAFE_HDR_TONEMAP_PREFIX,
    SDR_COLOR_TAGS,
    cfr_sync_flags,
    detect_hw_encoder,
    detect_nvenc,
    extract_thumbnail,
    find_ffmpeg,
    probe_media,
    run_ffmpeg,
    video_encode_args,
)

MASK64 = 0xFFFFFFFFFFFFFFFF
WECHAT_HEADER_XOR_LEN = 131072
UNCUT_VIDEO_EXTS: set[str] = set(VIDEO_EXTS) | {
    ".mp4",
    ".mov",
    ".mkv",
    ".webm",
    ".flv",
    ".avi",
    ".m4v",
    ".ts",
    ".mts",
}

DEFAULT_UNCUT_OUTPUT_DIR: Path = (OUTPUTS / "成片导出").resolve()

_DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
)

_SHARE_URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+", re.IGNORECASE)
_INLINE_DECODE_KEY_RE = re.compile(
    r"(?:decode_key|encfilekey|decrypt_key|xkey)\s*[\"':=\s]+\s*(\d{5,22})",
    re.IGNORECASE,
)

_GARBAGE_TOKENS_RE = re.compile(
    r"(?:无水印|去水印|高清无水印|超清|原片|抖音|快手|小红书|视频号|下载|搬运|"
    r"douyin|iesdouyin|kuaishou|chenzhongtech|xiaohongshu|xhslink|tiktok|watermark|nwm)",
    re.IGNORECASE,
)

_DEFAULT_HOOK_TEXTS: tuple[str, ...] = (
    "先别划走！实测对比太明显",
    "内行人告诉你：为什么选这款",
    "到手实拍细节 · 真的挑不出毛病",
    "后悔没早点换！亲测太省心了",
    "别再花冤枉钱 · 看完3秒就懂",
    "同价位口碑款 · 细节直接拉满",
)

_VALID_MODES = ("lossless_scrub", "gentle", "enhanced", "deep_v3", "hook_3s_fission")
_VALID_STRENGTHS = ("light", "medium", "strong")
_VALID_NAMING_RULES = ("spec_number", "global_seq", "clean_orig", "keep_orig")
_VALID_TARGET_PLATFORMS = ("all_three", "douyin", "kuaishou", "wechat_channels")
_ISO_BMFF_FOURCCS = (b"ftyp", b"styp", b"moov", b"free", b"wide", b"mdat")
_AB_AUDIO_EXTS: set[str] = {".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg"}

_REAL_CITY_GPS_POOL: tuple[tuple[str, float, float, float], ...] = (
    ("杭州", 30.2741, 120.1551, 19.0),
    ("广州", 23.1291, 113.2644, 21.0),
    ("深圳", 22.5431, 114.0579, 18.0),
    ("上海", 31.2304, 121.4737, 6.0),
    ("北京", 39.9087, 116.3975, 44.0),
    ("成都", 30.5728, 104.0668, 505.0),
    ("义乌", 29.3068, 120.0750, 68.0),
    ("重庆", 29.5630, 106.5516, 244.0),
    ("苏州", 31.2989, 120.5853, 12.0),
    ("武汉", 30.5928, 114.3055, 27.0),
    ("南京", 32.0603, 118.7969, 22.0),
    ("长沙", 28.2282, 112.9388, 63.0),
    ("厦门", 24.4798, 118.0894, 14.0),
    ("宁波", 29.8683, 121.5440, 8.0),
    ("佛山", 23.0215, 113.1214, 15.0),
    ("东莞", 23.0207, 113.7518, 17.0),
    ("温州", 27.9938, 120.6994, 14.0),
    ("青岛", 36.0671, 120.3826, 25.0),
    ("西安", 34.3416, 108.9398, 405.0),
    ("郑州", 34.7466, 113.6253, 110.0),
    ("合肥", 31.8206, 117.2272, 32.0),
    ("福州", 26.0745, 119.2965, 18.0),
)

_REAL_CAMERA_MODELS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Apple", "iPhone 16 Pro Max", ("18.1", "18.1.1", "18.2", "18.2.1")),
    ("Apple", "iPhone 16 Pro", ("18.0.1", "18.1", "18.2")),
    ("Apple", "iPhone 15 Pro Max", ("17.5.1", "17.6.1", "18.1")),
    ("Apple", "iPhone 15 Pro", ("17.4.1", "17.6", "18.0")),
    ("Apple", "iPhone 14 Pro Max", ("16.6", "17.3.1", "17.5.1")),
    ("Canon", "Canon EOS R8", ("Firmware Version 1.3.0", "Firmware Version 1.4.0")),
    ("Canon", "Canon EOS R6m2", ("Firmware Version 1.4.0", "Firmware Version 1.5.0")),
    ("SONY", "ZV-E10M2", ("1.00", "1.01")),
)


def _is_user_cancel_exc(exc: BaseException) -> bool:
    msg = str(exc or "")
    return "任务已由用户手动取消" in msg or "手动取消" in msg or isinstance(exc, InterruptedError)


# ==================== Progress & File Utilities ====================
def _emit_progress(
    cb: Callable[..., Any] | None,
    pct: int,
    msg: str,
    done_cnt: int = 0,
    total_cnt: int = 0,
) -> None:
    if cb is None:
        return
    clamped = max(0, min(100, int(pct)))
    payload = {
        "progress": clamped,
        "percent": clamped,
        "phase": str(msg or ""),
        "done": int(done_cnt),
        "total": int(total_cnt),
    }
    try:
        sig = inspect.signature(cb)
        params = list(sig.parameters.values())
        has_var = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
        pos_cnt = sum(
            1
            for p in params
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        )
        if pos_cnt == 1 and not has_var:
            cb(payload)
        elif has_var or pos_cnt >= 4:
            cb(clamped, msg, int(done_cnt), int(total_cnt))
        elif pos_cnt == 3:
            cb(clamped, msg, int(done_cnt))
        elif pos_cnt == 2:
            cb(clamped, msg)
        else:
            cb()
    except Exception as exc:
        if _is_user_cancel_exc(exc):
            raise
        for attempt_args in ((payload,), (clamped, msg, int(done_cnt), int(total_cnt)), (clamped, msg)):
            try:
                cb(*attempt_args)
                break
            except Exception as inner_exc:
                if _is_user_cancel_exc(inner_exc):
                    raise
                continue


def _run_ffmpeg_streaming_progress(
    ff_args: list[str | Path],
    *,
    executable: str,
    total_dur_sec: float,
    timeout: float = 900.0,
    progress_cb: Callable[[float, float, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Run FFmpeg with `-progress pipe:1`, emitting `(fraction_0_to_1, current_sec, speed_str)` every ~0.35s."""
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("任务已由用户手动取消")
    cmd = [str(executable), "-hide_banner", "-nostdin", "-loglevel", "error", "-progress", "pipe:1", "-nostats", *[str(a) for a in ff_args]]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    stderr_tail: list[str] = []
    stderr_chars = 0

    def _drain_stderr() -> None:
        nonlocal stderr_chars
        err_pipe = proc.stderr
        if err_pipe is None:
            return
        try:
            while True:
                chunk = err_pipe.read(2048)
                if not chunk:
                    break
                stderr_tail.append(chunk)
                stderr_chars += len(chunk)
                while stderr_chars > 24576 and len(stderr_tail) > 1:
                    dropped = stderr_tail.pop(0)
                    stderr_chars -= len(dropped)
        except Exception:
            pass

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True, name="gs-uncut-ff-stderr")
    stderr_thread.start()

    t0 = time.monotonic()
    last_emit = 0.0
    cur_sec = 0.0
    cur_speed = ""
    safe_total = max(0.5, float(total_dur_sec or 1.0))

    try:
        assert proc.stdout is not None
        for raw_ln in proc.stdout:
            if cancel_event is not None and cancel_event.is_set():
                proc.kill()
                raise RuntimeError("任务已由用户手动取消")
            if time.monotonic() - t0 > timeout:
                proc.kill()
                raise TimeoutError(f"FFmpeg 转码超时 (>{timeout:.0f}s)")
            ln = raw_ln.strip()
            if "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            k = k.strip()
            v = v.strip()
            if k in ("out_time_us", "out_time_ms"):
                try:
                    us = int(v)
                    if us > 0:
                        cur_sec = us / 1_000_000.0
                except ValueError:
                    pass
            elif k == "speed" and v and v != "N/A":
                cur_speed = v
            elif k == "progress":
                now_m = time.monotonic()
                if progress_cb is not None and (v == "end" or (now_m - last_emit) >= 0.35):
                    last_emit = now_m
                    frac = 1.0 if v == "end" else max(0.01, min(0.99, cur_sec / safe_total))
                    try:
                        progress_cb(frac, cur_sec, cur_speed)
                    except Exception as cb_exc:
                        if _is_user_cancel_exc(cb_exc) or (cancel_event is not None and cancel_event.is_set()):
                            if cancel_event is not None:
                                cancel_event.set()
                            proc.kill()
                            raise RuntimeError("任务已由用户手动取消") from cb_exc
        rc = proc.wait(timeout=15.0)
        stderr_thread.join(timeout=3.0)
        stderr_txt = "".join(stderr_tail)
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("任务已由用户手动取消")
        if rc != 0:
            rc_hex = f" (0x{rc & 0xFFFFFFFF:08X})" if (rc < 0 or rc > 255) else ""
            raise RuntimeError(f"FFmpeg 退出码 {rc}{rc_hex}: {stderr_txt.strip()[-360:]}")
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=2.0)
            except Exception:
                pass
        for pipe in (proc.stdout, proc.stderr):
            try:
                if pipe is not None:
                    pipe.close()
            except Exception:
                pass


def _compute_file_md5(path: str | Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _safe_stem(text: str, default: str = "素材", max_len: int = 48) -> str:
    s = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "_", str(text or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" ._")
    if not s:
        return default
    return s[:max_len].strip(" ._") or default


def _clean_crawler_title(raw_title: str, fallback: str) -> str:
    s = str(raw_title or "").strip()
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"#[^\s#]+", " ", s)
    s = re.sub(r"@[^\s@]+", " ", s)
    s = re.sub(r"[\\/:*?\"<>|\r\n\t_\-\[\]【】()（）]+", " ", s)
    s = _GARBAGE_TOKENS_RE.sub(" ", s)
    s = re.sub(r"\b[0-9a-fA-F]{10,}\b", " ", s)
    s = re.sub(r"\b\d{10,}\b", " ", s)
    s = re.sub(r"\s+", "_", s).strip(" ._")
    return (s[:42].strip(" ._")) or _safe_stem(fallback, default="素材", max_len=36)


def _load_cjk_font(size: int, bold: bool = True):
    from PIL import ImageFont

    candidates = (
        [
            "C:/Windows/Fonts/msyhbd.ttc",
            "C:/Windows/Fonts/simhei.ttf",
            "C:/Windows/Fonts/msyh.ttc",
        ]
        if bold
        else [
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/Deng.ttf",
            "C:/Windows/Fonts/simhei.ttf",
        ]
    )
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=max(12, int(size)))
            except Exception:
                continue
    return ImageFont.load_default()


def _probe_audio_sample_rate(path: Path) -> int:
    try:
        import av

        with av.open(str(path)) as container:
            astream = next(iter(container.streams.audio), None)
            if astream is not None:
                sr = int(getattr(astream.codec_context, "sample_rate", 0) or getattr(astream, "rate", 0) or 0)
                if 8000 <= sr <= 192000:
                    return sr
    except Exception:
        pass
    try:
        res = run_ffmpeg(["-loglevel", "info", "-i", str(path)], timeout=15.0, check=False)
        m_hz = re.search(r"Audio:.*?,\s*(\d{4,6})\s*Hz", res.stderr or "")
        if m_hz:
            sr_ff = int(m_hz.group(1))
            if 8000 <= sr_ff <= 192000:
                return sr_ff
    except Exception:
        pass
    return 44100


# ==================== Authentic 64-bit ISAAC-64 WeChat Channels Decryptor ====================
class Isaac64:
    """Authentic 64-bit ISAAC-64 PRNG matching Bob Jenkins' `isaac64.c` & WeChat `wasm_video_decode`."""

    __slots__ = ("mm", "randrsl", "aa", "bb", "cc", "randcnt")

    def __init__(self, seed: int, *, direct_mm_seed: bool = False) -> None:
        self.mm: list[int] = [0] * 256
        self.randrsl: list[int] = [0] * 256
        self.aa: int = 0
        self.bb: int = 0
        self.cc: int = 0
        self.randcnt: int = 256

        clean_seed = int(seed) & MASK64
        if direct_mm_seed:
            self.mm[0] = clean_seed
        else:
            self.randrsl[0] = clean_seed
        self._randinit(use_seed=not direct_mm_seed)

    @staticmethod
    def _mix(
        a: int, b: int, c: int, d: int, e: int, f: int, g: int, h: int
    ) -> tuple[int, int, int, int, int, int, int, int]:
        a = (a - e) & MASK64
        f ^= h >> 9
        h = (h + a) & MASK64

        b = (b - f) & MASK64
        g ^= (a << 9) & MASK64
        a = (a + b) & MASK64

        c = (c - g) & MASK64
        h ^= b >> 23
        b = (b + c) & MASK64

        d = (d - h) & MASK64
        a ^= (c << 15) & MASK64
        c = (c + d) & MASK64

        e = (e - a) & MASK64
        b ^= d >> 14
        d = (d + e) & MASK64

        f = (f - b) & MASK64
        c ^= (e << 20) & MASK64
        e = (e + f) & MASK64

        g = (g - c) & MASK64
        d ^= f >> 17
        f = (f + g) & MASK64

        h = (h - d) & MASK64
        e ^= (g << 14) & MASK64
        g = (g + h) & MASK64
        return a, b, c, d, e, f, g, h

    def _randinit(self, *, use_seed: bool = True) -> None:
        golden = 0x9E3779B97F4A7C13
        a = b = c = d = e = f = g = h = golden

        for _ in range(4):
            a, b, c, d, e, f, g, h = self._mix(a, b, c, d, e, f, g, h)

        src = self.randrsl if use_seed else self.mm
        for i in range(0, 256, 8):
            a = (a + src[i]) & MASK64
            b = (b + src[i + 1]) & MASK64
            c = (c + src[i + 2]) & MASK64
            d = (d + src[i + 3]) & MASK64
            e = (e + src[i + 4]) & MASK64
            f = (f + src[i + 5]) & MASK64
            g = (g + src[i + 6]) & MASK64
            h = (h + src[i + 7]) & MASK64
            a, b, c, d, e, f, g, h = self._mix(a, b, c, d, e, f, g, h)
            self.mm[i : i + 8] = [a, b, c, d, e, f, g, h]

        for i in range(0, 256, 8):
            a = (a + self.mm[i]) & MASK64
            b = (b + self.mm[i + 1]) & MASK64
            c = (c + self.mm[i + 2]) & MASK64
            d = (d + self.mm[i + 3]) & MASK64
            e = (e + self.mm[i + 4]) & MASK64
            f = (f + self.mm[i + 5]) & MASK64
            g = (g + self.mm[i + 6]) & MASK64
            h = (h + self.mm[i + 7]) & MASK64
            a, b, c, d, e, f, g, h = self._mix(a, b, c, d, e, f, g, h)
            self.mm[i : i + 8] = [a, b, c, d, e, f, g, h]

        self.isaac64()
        self.randcnt = 256

    def isaac64(self) -> None:
        mm = self.mm
        rsl = self.randrsl
        aa = self.aa
        cc = (self.cc + 1) & MASK64
        bb = (self.bb + cc) & MASK64

        for i in range(256):
            x = mm[i]
            rem = i & 3
            if rem == 0:
                aa = (~(aa ^ ((aa << 21) & MASK64))) & MASK64
            elif rem == 1:
                aa ^= aa >> 5
            elif rem == 2:
                aa ^= (aa << 12) & MASK64
            else:
                aa ^= aa >> 33

            aa = (aa + mm[(i + 128) & 255]) & MASK64
            y = (mm[(x >> 3) & 255] + aa + bb) & MASK64
            mm[i] = y
            bb = (mm[(y >> 11) & 255] + x) & MASK64
            rsl[i] = bb

        self.aa = aa
        self.bb = bb
        self.cc = cc

    def pop_words(self, count: int, *, reverse_rsl: bool = True) -> list[int]:
        out: list[int] = []
        while len(out) < count:
            if reverse_rsl:
                out.extend(reversed(self.randrsl))
            else:
                out.extend(self.randrsl)
            if len(out) < count:
                self.isaac64()
        return out[:count]


def _parse_uint64_key(decode_key: int | str) -> int:
    if isinstance(decode_key, int):
        if decode_key < 0:
            raise ValueError("decode_key 必须为无符号 64 位整数")
        return decode_key & MASK64
    raw = str(decode_key or "").strip()
    if not raw:
        raise ValueError("缺少有效的视频号 decode_key")
    return int(raw, 0) & MASK64


def _fast_xor_bytes(data: bytes, keystream: bytes) -> bytes:
    n = min(len(data), len(keystream))
    if n <= 0:
        return data
    xored = (int.from_bytes(data[:n], "big") ^ int.from_bytes(keystream[:n], "big")).to_bytes(n, "big")
    if len(data) <= n:
        return xored
    return xored + data[n:]


def generate_wechat_isaac64_keystream(decode_key: int | str, length: int = WECHAT_HEADER_XOR_LEN) -> bytes:
    """Generate standard WeChat Channels ISAAC-64 keystream (reversed 8-byte blocks / big-endian words)."""
    n_bytes = max(0, int(length))
    if n_bytes == 0:
        return b""
    seed = _parse_uint64_key(decode_key)
    n_words = (n_bytes + 7) // 8
    ctx = Isaac64(seed)
    words = ctx.pop_words(n_words, reverse_rsl=True)
    raw = b"".join(struct.pack(">Q", w) for w in words)
    return raw[:n_bytes]


def _candidate_wechat_keystreams(seed: int, full_len: int = WECHAT_HEADER_XOR_LEN) -> list[bytes]:
    n_words = (full_len + 7) // 8
    ctx_rev = Isaac64(seed)
    words_rev = ctx_rev.pop_words(n_words, reverse_rsl=True)

    # 1) Standard WeChat wasm_video_decode: randrsl[255..0], reversed 8-byte blocks (>Q)
    ks_std = b"".join(struct.pack(">Q", w) for w in words_rev)[:full_len]
    # 2) Full-131072-reversed of little-endian words (<Q)[::-1]
    ks_le_rev_full = (b"".join(struct.pack("<Q", w) for w in words_rev)[:full_len])[::-1]
    # 3) Full-131072-reversed of standard stream
    ks_std_rev_full = ks_std[::-1]
    # 4) randrsl[255..0] little-endian (<Q)
    ks_le = b"".join(struct.pack("<Q", w) for w in words_rev)[:full_len]

    # 5) Forward randrsl[0..255] (>Q) and its full-131072 reverse
    ctx_fwd = Isaac64(seed)
    words_fwd = ctx_fwd.pop_words(n_words, reverse_rsl=False)
    ks_fwd_be = b"".join(struct.pack(">Q", w) for w in words_fwd)[:full_len]
    ks_fwd_le_rev = (b"".join(struct.pack("<Q", w) for w in words_fwd)[:full_len])[::-1]

    # 6) Direct mm[0] = seed 2-pass variant
    ctx_mm = Isaac64(seed, direct_mm_seed=True)
    words_mm = ctx_mm.pop_words(n_words, reverse_rsl=True)
    ks_mm_be = b"".join(struct.pack(">Q", w) for w in words_mm)[:full_len]

    return [ks_std, ks_le_rev_full, ks_std_rev_full, ks_fwd_be, ks_fwd_le_rev, ks_le, ks_mm_be]


def decrypt_wechat_channels_bytes(raw_bytes: bytes, decode_key: int | str) -> bytes:
    """Decrypt WeChat Channels ISAAC-64 XOR-encrypted MP4 bytes, auto-verifying `ftyp` at offset `4:8`."""
    buf = bytes(raw_bytes)
    if len(buf) >= 8 and buf[4:8] == b"ftyp":
        return buf

    seed = _parse_uint64_key(decode_key)
    candidates = _candidate_wechat_keystreams(seed, WECHAT_HEADER_XOR_LEN)

    if len(buf) >= 8:
        # Strict priority 1: exact MP4 `ftyp` box signature at [4:8]
        for ks in candidates:
            fourcc = bytes(buf[4 + i] ^ ks[4 + i] for i in range(4))
            if fourcc == b"ftyp":
                return _fast_xor_bytes(buf, ks)
        # Priority 2: other valid ISO-BMFF top-level box fourcc (`styp`, `moov`, `free`, `wide`)
        for ks in candidates:
            fourcc = bytes(buf[4 + i] ^ ks[4 + i] for i in range(4))
            if fourcc in _ISO_BMFF_FOURCCS:
                return _fast_xor_bytes(buf, ks)

    return _fast_xor_bytes(buf, candidates[0])


def decrypt_wechat_channels_file(src_path: Path, dst_path: Path, decode_key: int | str = "") -> bool:
    """Stream-decrypt a WeChat Channels MP4 file (128KB header XOR + zero-copy body stream) and verify `ftyp`."""
    src = Path(src_path).resolve(strict=True)
    dst = Path(dst_path).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    with open(src, "rb") as rf:
        head = rf.read(WECHAT_HEADER_XOR_LEN)

    if len(head) < 8:
        return False

    if head[4:8] == b"ftyp":
        if src != dst:
            shutil.copy2(src, dst)
        return True

    if str(decode_key or "").strip() == "":
        return False

    try:
        dec_head = decrypt_wechat_channels_bytes(head, decode_key)
    except Exception:
        return False

    if dec_head[4:8] not in _ISO_BMFF_FOURCCS:
        return False

    tmp_dst = dst.with_name(f".{dst.name}.{uuid.uuid4().hex[:8]}.wxdec.tmp")
    try:
        with open(src, "rb") as rf, open(tmp_dst, "wb") as wf:
            wf.write(dec_head)
            rf.seek(len(head))
            while True:
                chunk = rf.read(1024 * 1024)
                if not chunk:
                    break
                wf.write(chunk)
        os.replace(str(tmp_dst), str(dst))
        return True
    finally:
        tmp_dst.unlink(missing_ok=True)


# ==================== Local 17x16 dHash + Pixel MAE Visual Difference Check ====================
_GRAY17_LOCK = threading.RLock()
_GRAY17_CACHE: dict[tuple[str, int, int, tuple[float, ...]], list[bytes]] = {}


def _sample_gray_17x16(video_path: Path, at_sec: float, ffmpeg_exe: str) -> bytes:
    proc = subprocess.run(
        [
            ffmpeg_exe,
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            "-ss",
            f"{max(0.0, float(at_sec)):.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            "scale=17:16:flags=bilinear,format=gray",
            "-f",
            "rawvideo",
            "-",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30.0,
        creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode == 0 and proc.stdout and len(proc.stdout) >= 272:
        return proc.stdout[:272]
    return b""


def _sample_multi_gray_17x16_fast(video_path: Path, timestamps: list[float], ffmpeg_exe: str, *, use_cache: bool = False) -> list[bytes]:
    """In-process ~4ms OpenCV multi-frame `17x16` grayscale sampler with fingerprint cache (eliminates 6 FFmpeg subprocesses/variant)."""
    ts_key = tuple(round(max(0.0, float(t)), 3) for t in timestamps)
    cache_sig: tuple[str, int, int, tuple[float, ...]] | None = None
    if use_cache:
        try:
            st = video_path.stat()
            cache_sig = (os.path.normcase(str(video_path)), int(st.st_size), int(st.st_mtime_ns), ts_key)
            with _GRAY17_LOCK:
                hit = _GRAY17_CACHE.get(cache_sig)
                if hit is not None:
                    return list(hit)
        except OSError:
            cache_sig = None

    out_frames: list[bytes] = []
    try:
        import cv2

        cap = cv2.VideoCapture(str(video_path))
        try:
            if cap.isOpened():
                for t_val in ts_key:
                    if t_val <= 0.005:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    else:
                        cap.set(cv2.CAP_PROP_POS_MSEC, t_val * 1000.0)
                    ok, bgr = cap.read()
                    if not ok or bgr is None:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ok, bgr = cap.read()
                    if ok and bgr is not None and bgr.size > 0:
                        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                        g17 = cv2.resize(gray, (17, 16), interpolation=cv2.INTER_LINEAR)
                        out_frames.append(g17.tobytes()[:272])
                    else:
                        out_frames.append(b"")
        finally:
            cap.release()
    except Exception:
        out_frames = []

    if len(out_frames) != len(ts_key) or any(len(b) < 272 for b in out_frames):
        out_frames = [_sample_gray_17x16(video_path, t_val, ffmpeg_exe) for t_val in ts_key]

    if cache_sig is not None and all(len(b) == 272 for b in out_frames):
        with _GRAY17_LOCK:
            if len(_GRAY17_CACHE) >= 256:
                _GRAY17_CACHE.pop(next(iter(_GRAY17_CACHE)), None)
            _GRAY17_CACHE[cache_sig] = list(out_frames)
    return out_frames


def _dhash_128_bits(gray_272: bytes) -> int:
    """Compute 128-bit horizontal gradient dHash (`col[x] > col[x+1]` folded across `16x16` -> `16x8`)."""
    bits = 0
    for row_pair in range(8):
        r0 = row_pair * 2 * 17
        r1 = (row_pair * 2 + 1) * 17
        for x in range(16):
            left = gray_272[r0 + x] + gray_272[r1 + x]
            right = gray_272[r0 + x + 1] + gray_272[r1 + x + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def _full_grid_dhash_256_diff(g1: bytes, g2: bytes) -> float:
    diff = 0
    for r in range(16):
        base = r * 17
        for x in range(16):
            if (g1[base + x] > g1[base + x + 1]) != (g2[base + x] > g2[base + x + 1]):
                diff += 1
    return diff / 256.0


def classify_visual_diff_grade(visual_diff_pct: float, mode: str = "") -> str:
    if mode == "lossless_scrub" or visual_diff_pct < 1.0:
        return "无损洗MD5"
    if visual_diff_pct >= 25.0:
        return "极高原创度"
    return "差异良好"


def compute_visual_diff_pct(src_path: str | Path, out_path: str | Path) -> float:
    """Sample 3 frames (0.0s, 35%, 70%) via 17x16 gray rawvideo and compute 128-bit dHash + MAE visual divergence %."""
    src_p = Path(src_path).resolve(strict=True)
    out_p = Path(out_path).resolve(strict=True)
    ffmpeg_exe = find_ffmpeg()

    src_info = probe_media(src_p)
    out_info = probe_media(out_p)
    src_dur = max(0.1, float(src_info.get("duration") or 0.0))
    out_dur = max(0.1, float(out_info.get("duration") or 0.0))

    ratios_and_weights = (
        (0.0, 0.44),
        (0.35, 0.28),
        (0.70, 0.28),
    )
    src_ts = [0.0 if r == 0.0 else min(max(0.0, src_dur - 0.05), src_dur * r) for r, _ in ratios_and_weights]
    out_ts = [0.0 if r == 0.0 else min(max(0.0, out_dur - 0.05), t_s) for (r, _), t_s in zip(ratios_and_weights, src_ts)]
    src_samples = _sample_multi_gray_17x16_fast(src_p, src_ts, ffmpeg_exe, use_cache=True)
    out_samples = _sample_multi_gray_17x16_fast(out_p, out_ts, ffmpeg_exe, use_cache=False)

    weighted_sum = 0.0
    total_w = 0.0
    for idx_r, (_ratio, weight) in enumerate(ratios_and_weights):
        g_src = src_samples[idx_r] if idx_r < len(src_samples) else b""
        g_out = out_samples[idx_r] if idx_r < len(out_samples) else b""
        if not g_src or not g_out:
            continue
        if g_src == g_out:
            total_w += weight
            continue

        h128_a = _dhash_128_bits(g_src)
        h128_b = _dhash_128_bits(g_out)
        hamming_128 = (h128_a ^ h128_b).bit_count() / 128.0
        hamming_256 = _full_grid_dhash_256_diff(g_src, g_out)
        dhash_div = 0.5 * hamming_128 + 0.5 * hamming_256

        mae = sum(abs(a - b) for a, b in zip(g_src, g_out)) / (272.0 * 255.0)
        mae_boost = math.sqrt(mae) * 1.15 + mae * 1.35
        frame_div = min(0.96, dhash_div * 1.25 + mae_boost)
        weighted_sum += frame_div * weight
        total_w += weight

    if total_w <= 0.0:
        return 0.0
    pct = (weighted_sum / total_w) * 100.0
    return round(min(98.5, max(0.0, pct)), 1)


# ==================== PIL Overlay Renderers ====================
def _render_hook_banner_png(text: str, out_png: Path, video_w: int, video_h: int, variant_idx: int) -> tuple[int, int]:
    """Render a crisp transparent high-CTR top hook banner PNG for `0~3.0s` in `hook_3s_fission`."""
    from PIL import Image, ImageDraw

    palettes = (
        ((220, 38, 38, 236), (255, 248, 220, 255), (120, 16, 16, 255), (250, 204, 21, 255)),
        ((250, 204, 21, 238), (17, 24, 39, 255), (255, 255, 255, 245), (220, 38, 38, 255)),
        ((17, 24, 39, 232), (254, 240, 138, 255), (0, 0, 0, 255), (56, 189, 248, 255)),
        ((180, 83, 9, 236), (255, 255, 255, 255), (69, 26, 3, 255), (253, 224, 71, 255)),
    )
    bg_c, fg_c, stroke_c, border_c = palettes[(max(1, variant_idx) - 1) % len(palettes)]

    w = max(240, int(video_w))
    max_pill_w = int(w * 0.88)
    font_sz = max(20, int(round(w * 0.052)))
    font = _load_cjk_font(font_sz, bold=True)

    probe_img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(probe_img)
    clean_txt = str(text or "").strip() or _DEFAULT_HOOK_TEXTS[0]
    while font_sz > 18:
        bbox = pdraw.textbbox((0, 0), clean_txt, font=font, stroke_width=3)
        if (bbox[2] - bbox[0]) <= (max_pill_w - int(w * 0.10)):
            break
        font_sz -= 3
        font = _load_cjk_font(font_sz, bold=True)

    stroke_w = max(2, int(round(font_sz * 0.07)))
    bbox = pdraw.textbbox((0, 0), clean_txt, font=font, stroke_width=stroke_w)
    tw = max(40, bbox[2] - bbox[0])
    th = max(20, bbox[3] - bbox[1])

    pad_x = max(18, int(round(font_sz * 0.62)))
    pad_y = max(10, int(round(font_sz * 0.36)))
    pill_w = min(w - 12, tw + pad_x * 2)
    pill_h = th + pad_y * 2
    canvas_h = pill_h + 16
    if canvas_h % 2 == 1:
        canvas_h += 1

    img = Image.new("RGBA", (w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    px0 = (w - pill_w) // 2
    py0 = 4
    radius = max(10, pill_h // 2)

    # Drop shadow + bordered pill
    draw.rounded_rectangle(
        [px0 + 3, py0 + 5, px0 + pill_w + 3, py0 + pill_h + 5],
        radius=radius,
        fill=(0, 0, 0, 110),
    )
    draw.rounded_rectangle(
        [px0, py0, px0 + pill_w, py0 + pill_h],
        radius=radius,
        fill=bg_c,
        outline=border_c,
        width=max(2, int(round(w * 0.0035))),
    )

    tx = px0 + (pill_w - tw) // 2 - bbox[0]
    ty = py0 + (pill_h - th) // 2 - bbox[1]
    draw.text((tx, ty), clean_txt, font=font, fill=fg_c, stroke_width=stroke_w, stroke_fill=stroke_c)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    top_y = max(8, (int(round(video_h * 0.085)) // 2) * 2)
    return w, top_y


def _render_floating_watermark_png(text: str, out_png: Path, video_w: int) -> None:
    from PIL import Image, ImageDraw

    font_sz = max(16, int(round(max(360, video_w) * 0.028)))
    font = _load_cjk_font(font_sz, bold=True)
    probe = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(probe)
    bbox = pdraw.textbbox((0, 0), text, font=font, stroke_width=2)
    tw = max(24, bbox[2] - bbox[0])
    th = max(16, bbox[3] - bbox[1])
    cw = tw + 20
    ch = th + 14
    if cw % 2:
        cw += 1
    if ch % 2:
        ch += 1
    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.text(
        (10 - bbox[0], 7 - bbox[1]),
        text,
        font=font,
        fill=(255, 255, 255, 118),
        stroke_width=2,
        stroke_fill=(0, 0, 0, 96),
    )
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png, format="PNG")


# ==================== Multi-Platform Link Parsing Helpers ====================
def _make_session(*, bypass_proxy: bool = False) -> requests.Session:
    sess = requests.Session()
    if bypass_proxy:
        sess.trust_env = False
        sess.proxies = {"http": "", "https": ""}
    return sess


def _bypass_order_for_url(url: str) -> tuple[bool, ...]:
    """Always try direct connection (`bypass_proxy=True`) FIRST for domestic CN platforms/CDNs & localhost."""
    from .radar_uncut_hub import _is_domestic_cn_url, _is_local_host

    if _is_local_host(url):
        return (True,)
    if _is_domestic_cn_url(url):
        return (True, False)
    return (False, True)


def _http_get_text(
    url: str,
    *,
    mobile: bool = True,
    referer: str = "",
    timeout: float = 12.0,
) -> tuple[str, str, requests.cookies.RequestsCookieJar]:
    ua = _MOBILE_UA if mobile else _DESKTOP_UA
    last_err: Exception | None = None
    for bypass in _bypass_order_for_url(url):
        sess = _make_session(bypass_proxy=bypass)
        try:
            headers = {
                "User-Agent": ua,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            }
            if referer:
                headers["Referer"] = referer
            resp = sess.get(url, headers=headers, allow_redirects=True, timeout=timeout)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"
            return resp.text, str(resp.url), resp.cookies
        except Exception as exc:
            last_err = exc
        finally:
            sess.close()
    raise RuntimeError(f"网页请求失败: {last_err}")


def _extract_balanced_json(html_text: str, marker: str) -> Any:
    pos = html_text.find(marker)
    if pos < 0:
        return None
    start = html_text.find("{", pos + len(marker))
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    end = -1
    for i in range(start, min(len(html_text), start + 1_500_000)):
        ch = html_text[i]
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
                    end = i + 1
                    break
    if end <= start:
        return None
    raw_json = html_text[start:end]
    cleaned = re.sub(r":\s*undefined\b", ": null", raw_json)
    try:
        return json.loads(cleaned)
    except Exception:
        return None


def _unescape_media_url(raw_url: str) -> str:
    u = str(raw_url or "").strip()
    if not u:
        return ""
    u = u.replace("\\u002F", "/").replace("\\u0026", "&").replace("\\/", "/")
    u = html.unescape(u)
    if u.startswith("//"):
        u = "https:" + u
    return u


def _walk_find_douyin_info(node: Any) -> dict[str, str]:
    found: dict[str, str] = {"video_url": "", "title": "", "author": "", "quality_label": ""}
    best_score: tuple[int, int, int, int] = (-1, -1, -1, -1)

    def _clean_dy_play_url(cand: str) -> str:
        clean_u = _unescape_media_url(cand).replace("/playwm/", "/play/")
        clean_u = re.sub(r"([?&])watermark=1\b", r"\1watermark=0", clean_u)
        return clean_u

    def _consider_addr(addr: Any, *, bit_rate: int = 0, is_h265: int = 0, gear_name: str = "", def_w: int = 0, def_h: int = 0) -> None:
        nonlocal best_score
        if not isinstance(addr, dict):
            return
        ulist = addr.get("url_list") or addr.get("urlList") or []
        if not isinstance(ulist, list):
            return
        picked_u = ""
        for cand in ulist:
            if isinstance(cand, str) and cand.startswith("http"):
                # Prefer non-H5-transcode CDN URLs when multiple mirrors exist
                picked_u = _clean_dy_play_url(cand)
                if "douyinvod.com" in picked_u or "/video/tos/" in picked_u:
                    break
        if not picked_u:
            return
        w = int(addr.get("width") or def_w or 0)
        h = int(addr.get("height") or def_h or 0)
        dsize = int(addr.get("data_size") or addr.get("dataSize") or 0)
        pixels = w * h
        if pixels == 0:
            gn = gear_name.lower()
            if "2160" in gn or "4k" in gn:
                pixels = 3840 * 2160
            elif "1440" in gn or "2k" in gn:
                pixels = 2560 * 1440
            elif "1080" in gn:
                pixels = 1920 * 1080
            elif "720" in gn:
                pixels = 1280 * 720
            elif "540" in gn:
                pixels = 960 * 540
        h264_bonus = 1 if int(is_h265 or 0) == 0 else 0
        sc = (pixels, h264_bonus, int(bit_rate or 0), dsize)
        if sc > best_score:
            best_score = sc
            found["video_url"] = picked_u
            short_side = min(w, h) if (w and h) else (1080 if pixels >= 1920 * 1080 else (720 if pixels >= 1280 * 720 else 0))
            mbps = round(int(bit_rate) / 1_000_000.0, 1) if int(bit_rate or 0) > 100_000 else 0.0
            if short_side >= 1080:
                found["quality_label"] = f"原画母流 {short_side}P" + (f" · {mbps}Mbps" if mbps > 0 else "")
            elif short_side >= 720:
                found["quality_label"] = f"高清原流 {short_side}P" + (f" · {mbps}Mbps" if mbps > 0 else "")
            else:
                found["quality_label"] = "无水印原流"

    def _visit(obj: Any) -> None:
        if isinstance(obj, dict):
            if not found["title"]:
                for tk in ("desc", "title", "share_title"):
                    val = obj.get(tk)
                    if isinstance(val, str) and val.strip():
                        found["title"] = val.strip()
                        break
            if not found["author"] and isinstance(obj.get("author"), dict):
                nick = obj["author"].get("nickname") or obj["author"].get("unique_id")
                if isinstance(nick, str) and nick.strip():
                    found["author"] = nick.strip()
            vid = obj.get("video")
            if isinstance(vid, dict):
                def_w = int(vid.get("width") or 0)
                def_h = int(vid.get("height") or 0)
                # 1) Inspect full `bit_rate` / `bitRateList` ladder first to lock onto 1080p+ original master stream
                br_list = vid.get("bit_rate") or vid.get("bitRateList") or []
                if isinstance(br_list, list):
                    for br_item in br_list:
                        if isinstance(br_item, dict):
                            _consider_addr(
                                br_item.get("play_addr") or br_item.get("playAddr"),
                                bit_rate=int(br_item.get("bit_rate") or br_item.get("bitRate") or 0),
                                is_h265=int(br_item.get("is_h265") or br_item.get("is_bytevc1") or br_item.get("isBytevc1") or 0),
                                gear_name=str(br_item.get("gear_name") or br_item.get("gearName") or ""),
                                def_w=def_w,
                                def_h=def_h,
                            )
                # 2) Also evaluate top-level `play_addr_h264`, `play_addr`, `download_addr`
                for pk, h265_flag in (("play_addr_h264", 0), ("play_addr", 0), ("playAddr", 0), ("download_addr", 0), ("play_addr_265", 1)):
                    _consider_addr(vid.get(pk), bit_rate=0, is_h265=h265_flag, def_w=def_w, def_h=def_h)
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    _visit(v)
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, (dict, list)):
                    _visit(item)

    _visit(node)
    return found


def _extract_urls_from_text(raw_text: str) -> list[str]:
    seen: set[str] = set()
    urls: list[str] = []
    for m in _SHARE_URL_RE.finditer(str(raw_text or "")):
        u = m.group(0).rstrip(".,;:!?)'\"]}>|")
        if u and u not in seen:
            seen.add(u)
            urls.append(u)
    return urls


def _extract_url_entries_from_text(raw_text: str, default_decode_key: str = "") -> list[dict[str, str]]:
    """Parse batch pasted text / JSON / TSV lines into `[{'url': ..., 'decode_key': ..., 'title': ...}]`."""
    txt = str(raw_text or "").strip()
    if not txt:
        return []
    def_k = str(default_decode_key or "").strip()
    entries: list[dict[str, str]] = []
    seen: set[str] = set()

    # 1) Support JSON array/object paste from sniffer or DevTools (`[{"url": "...", "decode_key": "..."}]`)
    if txt.startswith(("[", "{")):
        try:
            parsed_j = json.loads(txt)
            arr = parsed_j if isinstance(parsed_j, list) else (parsed_j.get("items") or parsed_j.get("list") or [parsed_j])
            if isinstance(arr, list):
                for item in arr:
                    if not isinstance(item, dict):
                        continue
                    u = str(item.get("video_url") or item.get("url") or item.get("share_url") or "").strip()
                    if u.startswith(("http://", "https://")) and u not in seen:
                        seen.add(u)
                        dk = str(item.get("decode_key") or item.get("decodeKey") or item.get("encfilekey") or def_k).strip()
                        entries.append({"url": u, "decode_key": dk, "title": str(item.get("title") or item.get("desc") or "").strip()})
                if entries:
                    return entries
        except Exception:
            pass

    # 2) Line-by-line extraction preserving per-line `decode_key` (`url | 123456`, `url decode_key=123456`, or pure 18-21 digit Douyin aweme_id)
    for line in txt.splitlines():
        s = line.strip().lstrip("\ufeff")
        if not s or s.startswith("#"):
            continue
        line_urls = [m.group(0).rstrip(".,;:!?)'\"]}>|") for m in _SHARE_URL_RE.finditer(s)]
        if not line_urls:
            # Support pure Douyin numeric work ID lines from TXT batch imports (`7685685261207915791` or `001,7685685261207915791`)
            m_dy_id = re.fullmatch(r"(?:\d{1,4}[\s,;\t.|]+)?(\d{18,21})", s)
            if m_dy_id:
                line_urls = [f"https://www.douyin.com/video/{m_dy_id.group(1)}"]
            else:
                continue
        line_key = ""
        m_ik = _INLINE_DECODE_KEY_RE.search(s)
        if m_ik:
            line_key = m_ik.group(1).strip()
        elif "|" in s:
            tail = s.rsplit("|", 1)[-1].strip()
            if re.fullmatch(r"\d{5,22}", tail):
                line_key = tail
        else:
            # Also match standalone trailing 15-22 digit uint64 decode_key after whitespace on a finder.video.qq.com line
            rest = _SHARE_URL_RE.sub(" ", s).strip()
            m_num = re.search(r"\b(\d{12,22})\b", rest)
            if m_num and any("qq.com" in lu.lower() for lu in line_urls):
                line_key = m_num.group(1)

        for u in line_urls:
            if u and u not in seen:
                seen.add(u)
                entries.append({"url": u, "decode_key": line_key or def_k, "title": ""})
                if len(entries) >= 500:
                    return entries
    return entries


def read_links_txt_file(file_path: str | Path) -> dict[str, Any]:
    """Read a batch `.txt` / `.csv` link or Douyin work-ID file cleanly across UTF-8 / UTF-8-BOM / GB18030 / UTF-16."""
    p = Path(str(file_path or "").strip()).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"未找到 TXT 链接文件: {p}")
    raw_bytes = p.read_bytes()
    decoded = ""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            decoded = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not decoded:
        decoded = raw_bytes.decode("utf-8", errors="ignore")
    entries = _extract_url_entries_from_text(decoded)
    norm_lines = [
        (f"{e['url']} | {e['decode_key']}" if e.get("decode_key") else e["url"])
        for e in entries[:500]
    ]
    joined_txt = "\n".join(norm_lines) if norm_lines else decoded[:20000]
    return {
        "ok": True,
        "path": str(p.resolve()),
        "filename": p.name,
        "recognized_count": len(norm_lines),
        "count": len(norm_lines),
        "raw_text": joined_txt,
        "text": joined_txt,
        "entries": entries[:500],
    }


def _detect_link_platform(url: str) -> str:
    low = str(url or "").lower()
    host = urllib.parse.urlparse(low).netloc
    if any(d in host or f"/{d}/" in low for d in ("douyin.com", "iesdouyin.com", "douyinvod.com", "zjcdn.com")):
        return "douyin"
    if any(d in host or f"/{d}/" in low for d in ("kuaishou.com", "gifshow.com", "chenzhongtech.com", "yximgs.com", "kwimgs.com", "kwaicdn.com")):
        return "kuaishou"
    if any(d in host or f"/{d}/" in low for d in ("xiaohongshu.com", "xhslink.com", "xhscdn.com")):
        return "xiaohongshu"
    if any(d in host or f"/{d}/" in low for d in ("finder.video.qq.com", "wxsnsdy", "weixin.qq.com", "video.qq.com", "mpvideo.qpic.cn")):
        return "wechat_channels"
    return "direct_mp4"


# ==================== Core Engine Class ====================
class UncutFissionEngine:
    """One-stop Material Pool, Multi-Platform Link Downloader, WeChat Decryptor & 4-Matrix 1-to-N Fission Engine."""

    STORE_MATERIALS = "uncut-materials"
    STORE_BATCHES = "uncut-batches"
    STORE_LOGS = "uncut-logs"
    STORE_LINK_QUEUE = "uncut-link-queue"
    MAX_LOG_ENTRIES = 150

    def __init__(
        self,
        store: Store,
        radar_hub: Any = None,
        emit_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.store = store
        self.radar_hub = radar_hub
        self._emit_event = emit_event
        self._lock = threading.RLock()
        self.default_output_dir: Path = DEFAULT_UNCUT_OUTPUT_DIR
        self._thumb_dir: Path = (self.store.root / "uncut_thumbs").resolve()
        self._link_dl_dir: Path = (self.store.root / "downloads" / "uncut_links").resolve()
        self._log_dir: Path = (self.store.root / "logs").resolve()
        self._log_file: Path = (self._log_dir / "uncut_fission.log").resolve()

    # -------------------- Hardware & State --------------------
    def detect_hw_accel(self) -> dict[str, Any]:
        try:
            return detect_hw_encoder()
        except Exception:
            return {
                "available": False,
                "nvenc": False,
                "qsv": False,
                "amf": False,
                "encoder": "libx264",
                "label": "CPU 多核编码 (libx264)",
            }

    def _load_materials(self) -> list[dict[str, Any]]:
        raw = self.store.read(self.STORE_MATERIALS, default=[])
        return [dict(x) for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []

    def _save_materials(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.store.write(self.STORE_MATERIALS, items)
        return items

    def _load_batches(self) -> list[dict[str, Any]]:
        raw = self.store.read(self.STORE_BATCHES, default=[])
        return [dict(x) for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []

    def _save_batches(self, batches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        trimmed = batches[:30]
        self.store.write(self.STORE_BATCHES, trimmed)
        return trimmed

    # -------------------- Bounded Execution Logs & Safe Cache Manager --------------------
    def _load_logs(self) -> list[dict[str, Any]]:
        raw = self.store.read(self.STORE_LOGS, default=[])
        return [dict(x) for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []

    def append_log(self, message: str, *, level: str = "INFO", stage: str = "TELEMETRY") -> dict[str, Any]:
        ts_short = datetime.now().strftime("%H:%M:%S")
        entry = {
            "id": f"ulog_{uuid.uuid4().hex[:8]}",
            "ts": ts_short,
            "iso": now_iso(),
            "level": str(level or "INFO").upper(),
            "stage": str(stage or "TELEMETRY"),
            "message": str(message or "").strip()[:360],
        }
        line_txt = f"[{entry['ts']}] [{entry['level']}] [{entry['stage']}] {entry['message']}"
        with self._lock:
            logs = self._load_logs()
            logs.append(entry)
            if len(logs) > self.MAX_LOG_ENTRIES:
                logs = logs[-self.MAX_LOG_ENTRIES :]
            self.store.write(self.STORE_LOGS, logs)
            try:
                self._log_dir.mkdir(parents=True, exist_ok=True)
                file_lines = [
                    f"[{x.get('ts', '')}] [{x.get('level', 'INFO')}] [{x.get('stage', '')}] {x.get('message', '')}"
                    for x in logs
                ]
                self._log_file.write_text("\n".join(file_lines) + "\n", encoding="utf-8")
            except OSError:
                pass
        out_entry = entry | {"formatted": line_txt, "source": "uncut_fission"}
        if callable(self._emit_event):
            try:
                self._emit_event({"type": "telemetry_log", "data": out_entry})
            except Exception:
                pass
        return out_entry

    def get_logs(self, limit: int = 150) -> dict[str, Any]:
        with self._lock:
            logs = self._load_logs()
        cap = max(1, min(self.MAX_LOG_ENTRIES, int(limit or self.MAX_LOG_ENTRIES)))
        sliced = logs[-cap:]
        f_size = self._log_file.stat().st_size if self._log_file.is_file() else 0
        return {
            "ok": True,
            "logs": sliced,
            "log_count": len(logs),
            "log_file_path": str(self._log_file),
            "log_size_kb": round(f_size / 1024.0, 2),
        }

    def clear_logs(self) -> dict[str, Any]:
        released = 0
        with self._lock:
            old_logs = self._load_logs()
            cleared_cnt = len(old_logs)
            self.store.write(self.STORE_LOGS, [])
            for p_cand in (self._log_file, self.store.root / f"{self.STORE_LOGS}.json"):
                if p_cand.is_file():
                    try:
                        released += p_cand.stat().st_size
                        if p_cand == self._log_file:
                            p_cand.unlink(missing_ok=True)
                    except OSError:
                        pass
        if callable(self._emit_event):
            try:
                self._emit_event({"type": "telemetry_logs_cleared", "data": {"source": "uncut_fission"}})
            except Exception:
                pass
        return {
            "ok": True,
            "cleared_count": cleared_cnt,
            "released_kb": round(released / 1024.0, 2),
            "logs": [],
            "log_count": 0,
            "log_file_path": str(self._log_file),
            "log_size_kb": 0.0,
        }

    def _collect_protected_active_paths(self) -> set[str]:
        protected: set[str] = set()
        for mat in self._load_materials():
            for k in ("path", "thumb_path", "cover_path"):
                v = str(mat.get(k) or "").strip()
                if v:
                    try:
                        protected.add(os.path.normcase(str(Path(v).resolve())))
                    except OSError:
                        protected.add(os.path.normcase(v))
        radar_raw = self.store.read("radar-items", default=[])
        if isinstance(radar_raw, list):
            for rit in radar_raw:
                if isinstance(rit, dict):
                    for k in ("local_video_path", "cover_path"):
                        v = str(rit.get(k) or "").strip()
                        if v:
                            try:
                                protected.add(os.path.normcase(str(Path(v).resolve())))
                            except OSError:
                                protected.add(os.path.normcase(v))
        return protected

    def _iter_safe_cache_targets(self, *, force_all_downloads: bool = False) -> list[tuple[str, Path]]:
        root = self.store.root.resolve()
        protected = set() if force_all_downloads else self._collect_protected_active_paths()
        bucket_dirs: tuple[tuple[str, Path, bool], ...] = (
            ("preview", root / "web_preview_cache", False),
            ("preview", root / "previews", False),
            ("thumbs", root / "uncut_thumbs", True),
            ("thumbs", root / "radar_thumbs", True),
            ("thumbs", root / "covers", True),
            ("thumbs", root / "auto_clip_library" / "_source_thumbs", False),
            ("thumbs", root / "cache" / "sourcing_1688", False),
            ("work", root / "render-work", False),
            ("work", root / "qc_geometry_repair_cache", False),
            ("work", root / "clone_v2_work", False),
            ("work", root / "clone_v2_masks", False),
            ("work", root / "media-cache", False),
            ("work", root / "tmp-asr-work", False),
            ("work", root / "clone_v2_work" / "_copy_cache", False),
            ("work", root / "logs", False),
            ("work", root / "auditions", False),
            ("work", root / "prepared-audio", False),
            ("browser_http_cache", root / "radar_browser_profile" / "cache", False),
            ("downloads", root / "downloads", True),
            ("downloads", root / "radar_downloads", True),
        )
        found: list[tuple[str, Path]] = []
        seen: set[str] = set()
        for cat, d_path, respect_active in bucket_dirs:
            if not d_path.is_dir():
                continue
            try:
                for f in d_path.rglob("*"):
                    if not f.is_file():
                        continue
                    nk = os.path.normcase(str(f.resolve()))
                    if nk in seen:
                        continue
                    if respect_active and nk in protected:
                        continue
                    seen.add(nk)
                    found.append((cat, f))
            except OSError:
                continue
        return found

    def get_cache_stats(self, *, force_all_downloads: bool = False) -> dict[str, Any]:
        targets = self._iter_safe_cache_targets(force_all_downloads=force_all_downloads)
        by_cat: dict[str, int] = {"preview": 0, "thumbs": 0, "work": 0, "browser_http_cache": 0, "downloads": 0}
        total_bytes = 0
        for cat, fp in targets:
            try:
                sz = fp.stat().st_size
                total_bytes += sz
                by_cat[cat] = by_cat.get(cat, 0) + sz
            except OSError:
                pass
        return {
            "ok": True,
            "total_bytes": total_bytes,
            "total_mb": round(total_bytes / (1024.0 * 1024.0), 2),
            "file_count": len(targets),
            "preview_mb": round(by_cat["preview"] / (1024.0 * 1024.0), 2),
            "thumbs_mb": round(by_cat["thumbs"] / (1024.0 * 1024.0), 2),
            "work_mb": round((by_cat["work"] + by_cat["browser_http_cache"]) / (1024.0 * 1024.0), 2),
            "downloads_mb": round(by_cat["downloads"] / (1024.0 * 1024.0), 2),
        }

    def clear_cache(self, *, include_downloads: bool = False) -> dict[str, Any]:
        targets = self._iter_safe_cache_targets(force_all_downloads=include_downloads)
        cleaned_bytes = 0
        cleaned_files = 0
        touched_dirs: set[Path] = set()
        for _cat, fp in targets:
            try:
                sz = fp.stat().st_size
                fp.unlink()
                cleaned_bytes += sz
                cleaned_files += 1
                touched_dirs.add(fp.parent)
            except OSError:
                pass
        for d in sorted(touched_dirs, key=lambda p: len(str(p)), reverse=True):
            try:
                if d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
            except OSError:
                pass
        released_mb = round(cleaned_bytes / (1024.0 * 1024.0), 2)
        self.append_log(
            f"缓存清理完成：已释放 {released_mb:.2f} MB 临时转码/WebM预览/缩略图缓存（共清除 {cleaned_files} 个缓存文件，商品库与成品目录零改动）",
            level="INFO",
            stage="CACHE_CLEAN",
        )
        return {
            "ok": True,
            "released_mb": released_mb,
            "cleaned_files": cleaned_files,
            "cache_stats": self.get_cache_stats(),
        }

    def _build_radar_cover_lookup(self) -> dict[str, str]:
        lookup: dict[str, str] = {}
        try:
            raw_r = self.store.read("radar-items", default=[])
            if isinstance(raw_r, list):
                for r in raw_r:
                    if isinstance(r, dict) and r.get("id"):
                        cp = str(r.get("cover_path") or "").strip()
                        if cp and Path(cp).is_file() and Path(cp).stat().st_size > 256:
                            lookup[str(r["id"])] = str(Path(cp).resolve())
        except Exception:
            pass
        return lookup

    def _ensure_material_thumb(self, mat: dict[str, Any], radar_covers: dict[str, str] | None = None) -> bool:
        """Repair missing `thumb_path`/`cover_path` on stored materials so UI cards ALWAYS show real preview covers."""
        cur_tp = str(mat.get("thumb_path") or mat.get("cover_path") or "").strip()
        if cur_tp and Path(cur_tp).is_file():
            try:
                if Path(cur_tp).stat().st_size > 256:
                    resolved_tp = str(Path(cur_tp).resolve())
                    changed = (mat.get("thumb_path") != resolved_tp) or (mat.get("cover_path") != resolved_tp)
                    mat["thumb_path"] = resolved_tp
                    mat["cover_path"] = resolved_tp
                    return changed
            except OSError:
                pass

        mp = str(mat.get("path") or "").strip()
        mat_id = str(mat.get("id") or "").strip() or ("umat_" + uuid.uuid4().hex[:10])
        self._thumb_dir.mkdir(parents=True, exist_ok=True)
        thumb_jpg = self._thumb_dir / f"{mat_id}.jpg"

        if thumb_jpg.is_file() and thumb_jpg.stat().st_size > 256:
            resolved_tp = str(thumb_jpg.resolve())
            mat["thumb_path"] = resolved_tp
            mat["cover_path"] = resolved_tp
            return True

        rid = str(mat.get("radar_item_id") or "").strip()
        if rid and radar_covers and rid in radar_covers:
            rcp = Path(radar_covers[rid])
            if rcp.is_file():
                try:
                    shutil.copy2(rcp, thumb_jpg)
                    resolved_tp = str(thumb_jpg.resolve())
                    mat["thumb_path"] = resolved_tp
                    mat["cover_path"] = resolved_tp
                    return True
                except OSError:
                    pass

        if mp and Path(mp).is_file():
            try:
                dur = float(mat.get("duration") or 1.0)
                t_str = extract_thumbnail(Path(mp), thumb_jpg, at_sec=min(0.5, max(0.0, dur * 0.15)))
                if t_str and Path(t_str).is_file():
                    mat["thumb_path"] = t_str
                    mat["cover_path"] = t_str
                    return True
            except Exception:
                pass
        return False

    def get_state(self) -> dict[str, Any]:
        radar_covers = self._build_radar_cover_lookup()
        with self._lock:
            materials = self._load_materials()
            dirty = False
            for mat in materials:
                mp = str(mat.get("path") or "")
                mat["exists"] = bool(mp and Path(mp).is_file())
                if mat["exists"] and self._ensure_material_thumb(mat, radar_covers):
                    dirty = True
            if dirty:
                self._save_materials(materials)
            batches = self._load_batches()
        log_info = self.get_logs(limit=120)
        return {
            "ok": True,
            "materials": materials,
            "recent_batches": batches,
            "link_queue": self.get_link_queue(),
            "default_output_dir": str((OUTPUTS / "成片导出").resolve()),
            "hw_accel": self.detect_hw_accel(),
            "logs": log_info["logs"],
            "log_count": log_info["log_count"],
            "log_file_path": log_info["log_file_path"],
            "cache_stats": self.get_cache_stats(),
        }

    # -------------------- Material Pool Management --------------------
    def _build_material_entry(
        self,
        video_path: Path,
        *,
        title: str = "",
        source: str = "local",
        platform: str = "",
        radar_item_id: str = "",
    ) -> dict[str, Any]:
        resolved = video_path.resolve(strict=True)
        norm_key = os.path.normcase(str(resolved))
        mat_id = "umat_" + hashlib.sha1(norm_key.encode("utf-8")).hexdigest()[:12]

        info = probe_media(resolved)
        if bool(info.get("is_image")):
            raise ValueError(f"不支持图片文件作为一刀不剪视频素材: {resolved.name}")
        dur = float(info.get("duration") or 0.0)
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        if dur <= 0.0 and w <= 0:
            raise ValueError(f"无法识别有效视频流: {resolved.name}")

        self._thumb_dir.mkdir(parents=True, exist_ok=True)
        thumb_jpg = self._thumb_dir / f"{mat_id}.jpg"
        thumb_str = ""
        try:
            st_v = resolved.stat()
            if not thumb_jpg.is_file() or thumb_jpg.stat().st_mtime < st_v.st_mtime:
                thumb_str = extract_thumbnail(resolved, thumb_jpg, at_sec=min(0.5, max(0.0, dur * 0.15)))
            else:
                thumb_str = str(thumb_jpg.resolve())
        except Exception:
            thumb_str = ""

        clean_title = str(title or "").strip() or resolved.stem
        return {
            "id": mat_id,
            "path": str(resolved),
            "norm_path": norm_key,
            "name": resolved.name,
            "title": clean_title,
            "source": source,
            "platform": platform or "local",
            "radar_item_id": radar_item_id,
            "thumb_path": thumb_str,
            "cover_path": thumb_str,
            "width": w,
            "height": h,
            "duration": round(dur, 3),
            "fps": float(info.get("fps") or 30.0),
            "has_audio": bool(info.get("has_audio")),
            "codec": str(info.get("codec") or ""),
            "is_hdr": bool(info.get("is_hdr")),
            "size_bytes": int(resolved.stat().st_size),
            "exists": True,
            "added_at": now_iso(),
        }

    def add_materials(
        self,
        paths: list[str] | None = None,
        folder_path: str = "",
        radar_item_ids: list[str] | None = None,
        decode_key: str = "",
        replace_existing: bool = False,
    ) -> dict[str, Any]:
        candidates: list[dict[str, str]] = []
        failed: list[dict[str, str]] = []
        explicit_wx_key = str(decode_key or "").strip()

        def _prepare_local_video_candidate(p_obj: Path, src_kind: str) -> None:
            if p_obj.suffix.lower() not in UNCUT_VIDEO_EXTS:
                failed.append({"path": str(p_obj), "error": f"不支持的视频格式: {p_obj.suffix}"})
                return
            try:
                with open(p_obj, "rb") as rf:
                    hdr8 = rf.read(8)
            except OSError as exc:
                failed.append({"path": str(p_obj), "error": f"读取失败: {exc}"})
                return

            # Check if file is an encrypted WeChat Channels MP4 cache (`hdr8[4:8] != b"ftyp"` for .mp4)
            if p_obj.suffix.lower() == ".mp4" and len(hdr8) >= 8 and hdr8[4:8] not in _ISO_BMFF_FOURCCS:
                cand_key = explicit_wx_key
                if not cand_key:
                    m_fn = re.search(r"(?:key|decode)[_\-=](\d{6,22})", p_obj.stem, re.I)
                    if m_fn:
                        cand_key = m_fn.group(1)
                if not cand_key:
                    for side_ext in (".json", ".txt"):
                        side_p = p_obj.with_suffix(side_ext)
                        if side_p.is_file():
                            try:
                                side_txt = side_p.read_text(encoding="utf-8", errors="ignore")
                                m_sk = _INLINE_DECODE_KEY_RE.search(side_txt) or re.search(r"\b(\d{12,22})\b", side_txt)
                                if m_sk:
                                    cand_key = m_sk.group(1)
                                    break
                            except Exception:
                                pass
                if not cand_key:
                    failed.append(
                        {
                            "path": str(p_obj),
                            "error": f"检测到微信视频号加密 MP4 ({p_obj.name})，请在「视频号解密导入」填入 decode_key 或使用内置视频号常驻页嗅探",
                        }
                    )
                    return
                self._link_dl_dir.mkdir(parents=True, exist_ok=True)
                dec_out = self._link_dl_dir / f"{_safe_stem(p_obj.stem)}_wxdec_{hashlib.sha1(str(p_obj).encode('utf-8', errors='ignore')).hexdigest()[:6]}.mp4"
                if not decrypt_wechat_channels_file(p_obj, dec_out, decode_key=cand_key):
                    failed.append({"path": str(p_obj), "error": f"视频号 MP4 ISAAC-64 解密失败 ({p_obj.name})，请核对 decode_key"})
                    return
                candidates.append(
                    {
                        "path": str(dec_out),
                        "source": "wechat_decrypt",
                        "platform": "wechat_channels",
                        "title": p_obj.stem,
                    }
                )
                return

            plat_guess = "local"
            low_name = p_obj.name.lower()
            if "douyin" in low_name or "抖音" in low_name:
                plat_guess = "douyin"
            elif "kuaishou" in low_name or "快手" in low_name:
                plat_guess = "kuaishou"
            elif "wechat" in low_name or "wxdec" in low_name or "视频号" in low_name:
                plat_guess = "wechat_channels"
            candidates.append({"path": str(p_obj), "source": src_kind, "platform": plat_guess, "title": p_obj.stem})

        # 1) Explicit local file (or folder) paths — supports batch multi-file & multi-folder drop/pick
        for raw_p in paths or []:
            clean_p = str(raw_p or "").strip().strip('"')
            if not clean_p:
                continue
            p = Path(clean_p)
            if p.is_dir():
                for child in sorted(p.rglob("*")):
                    if child.is_file() and not child.name.startswith(".") and child.suffix.lower() in UNCUT_VIDEO_EXTS:
                        _prepare_local_video_candidate(child, "folder")
            elif p.is_file():
                _prepare_local_video_candidate(p, "local")
            else:
                failed.append({"path": clean_p, "error": f"文件不存在: {clean_p}"})

        # 2) Folder scan
        clean_folder = str(folder_path or "").strip().strip('"')
        if clean_folder:
            fp = Path(clean_folder)
            if not fp.is_dir():
                failed.append({"path": clean_folder, "error": f"文件夹不存在: {clean_folder}"})
            else:
                for child in sorted(fp.rglob("*")):
                    if child.is_file() and not child.name.startswith(".") and child.suffix.lower() in UNCUT_VIDEO_EXTS:
                        _prepare_local_video_candidate(child, "folder")

        # 3) Radar items import (with auto-download via radar_hub.download_items if not yet downloaded)
        req_radar_ids = [str(x).strip() for x in (radar_item_ids or []) if str(x).strip()]
        if req_radar_ids:
            radar_map: dict[str, dict[str, Any]] = {}
            if self.radar_hub is not None and hasattr(self.radar_hub, "list_items"):
                listed = self.radar_hub.list_items()
                for it in listed.get("items") or []:
                    radar_map[str(it.get("id") or "")] = dict(it)
            else:
                stored_radar = self.store.read("radar-items", default=[])
                if isinstance(stored_radar, list):
                    for it in stored_radar:
                        if isinstance(it, dict):
                            radar_map[str(it.get("id") or "")] = dict(it)

            need_dl: list[str] = []
            for rid in req_radar_ids:
                rec = radar_map.get(rid)
                if not rec:
                    failed.append({"id": rid, "error": f"未找到雷达条目: {rid}"})
                    continue
                lp = str(rec.get("local_video_path") or "").strip()
                if not lp or not Path(lp).is_file():
                    need_dl.append(rid)

            if need_dl:
                if self.radar_hub is not None and hasattr(self.radar_hub, "download_items"):
                    dl_res = self.radar_hub.download_items(need_dl)
                    for f_item in dl_res.get("failed") or []:
                        failed.append(dict(f_item))
                    for u_item in dl_res.get("items") or []:
                        radar_map[str(u_item.get("id") or "")] = dict(u_item)
                else:
                    for rid in need_dl:
                        failed.append({"id": rid, "error": "该雷达视频尚未下载，且未挂载 radar_hub 下载器"})

            failed_rids = {str(f.get("id") or "") for f in failed if f.get("id")}
            for rid in req_radar_ids:
                if rid in failed_rids or rid not in radar_map:
                    continue
                rec = radar_map[rid]
                lp = str(rec.get("local_video_path") or "").strip()
                if lp and Path(lp).is_file():
                    candidates.append(
                        {
                            "path": lp,
                            "source": "radar",
                            "title": str(rec.get("title") or Path(lp).stem),
                            "platform": str(rec.get("platform") or "douyin"),
                            "radar_item_id": rid,
                        }
                    )
                else:
                    failed.append({"id": rid, "error": "雷达原片本地文件不存在"})

        added: list[dict[str, Any]] = []
        target_material_ids: list[str] = []
        skipped = 0
        radar_covers = self._build_radar_cover_lookup()
        prebuild_map: dict[str, dict[str, Any]] = {}
        if len(candidates) >= 2:
            old_snap = self._load_materials()
            known_norms = {
                str(m.get("norm_path") or os.path.normcase(str(Path(m["path"]).resolve())))
                for m in old_snap
                if m.get("path")
            }

            def _prebuild_one(c_item: dict[str, str]) -> tuple[str, dict[str, Any]] | None:
                try:
                    rp_c = Path(c_item["path"]).resolve(strict=True)
                    nk_c = os.path.normcase(str(rp_c))
                    if nk_c in known_norms:
                        return None
                    ent = self._build_material_entry(
                        rp_c,
                        title=c_item.get("title", ""),
                        source=c_item.get("source", "local"),
                        platform=c_item.get("platform", ""),
                        radar_item_id=c_item.get("radar_item_id", ""),
                    )
                    self._ensure_material_thumb(ent, radar_covers)
                    return nk_c, ent
                except Exception:
                    return None

            with ThreadPoolExecutor(max_workers=min(4, len(candidates)), thread_name_prefix="uncut-import") as imp_pool:
                for res_imp in imp_pool.map(_prebuild_one, candidates):
                    if res_imp is not None:
                        prebuild_map[res_imp[0]] = res_imp[1]

        with self._lock:
            old_existing = self._load_materials()
            prev_by_norm = {
                str(m.get("norm_path") or os.path.normcase(str(Path(m["path"]).resolve()))): m
                for m in old_existing
                if m.get("path")
            }
            working_list: list[dict[str, Any]] = [] if (replace_existing and candidates) else list(old_existing)
            by_norm = {
                str(m.get("norm_path") or os.path.normcase(str(Path(m["path"]).resolve()))): m
                for m in working_list
                if m.get("path")
            }

            for cand in candidates:
                try:
                    rp = Path(cand["path"]).resolve(strict=True)
                    norm_k = os.path.normcase(str(rp))
                    if norm_k in by_norm:
                        existing_entry = by_norm[norm_k]
                        if cand.get("radar_item_id") and not existing_entry.get("radar_item_id"):
                            existing_entry["radar_item_id"] = cand["radar_item_id"]
                        existing_entry["exists"] = True
                        self._ensure_material_thumb(existing_entry, radar_covers)
                        if existing_entry["id"] not in target_material_ids:
                            target_material_ids.append(existing_entry["id"])
                        skipped += 1
                        continue
                    # Fast reuse if replacing queue with an item that was already probed earlier
                    if norm_k in prev_by_norm:
                        reused = copy.deepcopy(prev_by_norm[norm_k])
                        if cand.get("radar_item_id") and not reused.get("radar_item_id"):
                            reused["radar_item_id"] = cand["radar_item_id"]
                        reused["exists"] = True
                        self._ensure_material_thumb(reused, radar_covers)
                        working_list.append(reused)
                        by_norm[norm_k] = reused
                        added.append(reused)
                        target_material_ids.append(reused["id"])
                        continue
                    entry = prebuild_map.get(norm_k) or self._build_material_entry(
                        rp,
                        title=cand.get("title", ""),
                        source=cand.get("source", "local"),
                        platform=cand.get("platform", ""),
                        radar_item_id=cand.get("radar_item_id", ""),
                    )
                    self._ensure_material_thumb(entry, radar_covers)
                    working_list.append(entry)
                    by_norm[norm_k] = entry
                    added.append(entry)
                    target_material_ids.append(entry["id"])
                except Exception as exc:
                    failed.append({"path": cand["path"], "error": str(exc)})

            self._save_materials(working_list)
            snapshot = copy.deepcopy(working_list)

        if added:
            self.append_log(
                f"批量导入完成：新增 {len(added)} 条原片（跳过重复 {skipped} 条，失败 {len(failed)} 条，当前素材池共 {len(snapshot)} 条）",
                level="INFO",
                stage="BATCH_IMPORT",
            )
        elif failed:
            self.append_log(
                f"素材导入提醒：{failed[0].get('error', '未能导入')}（共 {len(failed)} 条异常）",
                level="WARN",
                stage="BATCH_IMPORT",
            )

        return {
            "ok": True,
            "added": added,
            "added_count": len(added),
            "skipped": skipped,
            "failed": failed,
            "materials": snapshot,
            "total": len(snapshot),
            "target_material_ids": target_material_ids,
            "replace_existing": replace_existing,
        }

    def scan_wechat_pc_cache(self, max_files: int = 25, auto_import: bool = True) -> dict[str, Any]:
        """Read-only scan of Windows WeChat / Weixin PC local video cache directories for playable `.mp4` videos."""
        home = Path.home()
        roots_to_check: list[Path] = [
            home / "Documents" / "WeChat Files",
            home / "Documents" / "xwechat_files",
            Path("D:/WeChat Files"),
            Path("D:/xwechat_files"),
            Path("D:/Documents/WeChat Files"),
            Path("E:/WeChat Files"),
        ]
        found_files: list[tuple[float, Path, bool]] = []
        seen_p: set[str] = set()
        for base_r in roots_to_check:
            if not base_r.is_dir():
                continue
            for pattern in ("*/FileStorage/Video/*/*.mp4", "*/msg/video/*/*.mp4", "*/FileStorage/Cache/*/*.mp4"):
                try:
                    for mp in base_r.glob(pattern):
                        if not mp.is_file():
                            continue
                        nk = os.path.normcase(str(mp))
                        if nk in seen_p:
                            continue
                        st = mp.stat()
                        if st.st_size < 120 * 1024:
                            continue
                        with open(mp, "rb") as rf:
                            h8 = rf.read(8)
                        is_plain_mp4 = len(h8) >= 8 and h8[4:8] in _ISO_BMFF_FOURCCS
                        seen_p.add(nk)
                        found_files.append((st.st_mtime, mp, is_plain_mp4))
                except OSError:
                    continue

        found_files.sort(key=lambda x: x[0], reverse=True)
        selected = found_files[: max(1, min(100, int(max_files or 25)))]
        playable_paths = [str(x[1]) for x in selected if x[2]]
        encrypted_paths = [str(x[1]) for x in selected if not x[2]]

        imp_res: dict[str, Any] = {"added_count": 0, "materials": self.get_state()["materials"]}
        if auto_import and playable_paths:
            imp_res = self.add_materials(paths=playable_paths)
        return {
            "ok": True,
            "scanned_total": len(selected),
            "playable_count": len(playable_paths),
            "encrypted_count": len(encrypted_paths),
            "playable_paths": playable_paths,
            "encrypted_paths": encrypted_paths,
            "added_count": int(imp_res.get("added_count") or 0),
            "materials": imp_res.get("materials") or self.get_state()["materials"],
        }

    def remove_materials(
        self,
        material_ids: list[str] | None = None,
        clear_all: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            current = self._load_materials()
            if clear_all:
                to_remove = current
                remaining: list[dict[str, Any]] = []
            else:
                targets = {str(x).strip() for x in (material_ids or []) if str(x).strip()}
                norm_targets = {os.path.normcase(t) for t in targets}
                remaining = []
                to_remove = []
                for mat in current:
                    mid = str(mat.get("id") or "")
                    mpath = os.path.normcase(str(mat.get("path") or ""))
                    if mid in targets or mpath in norm_targets:
                        to_remove.append(mat)
                    else:
                        remaining.append(mat)

            self._save_materials(remaining)
            for mat in to_remove:
                tp = str(mat.get("thumb_path") or "")
                if tp:
                    try:
                        tp_obj = Path(tp).resolve()
                        if tp_obj.parent == self._thumb_dir and tp_obj.is_file():
                            tp_obj.unlink(missing_ok=True)
                    except OSError:
                        pass

            snapshot = copy.deepcopy(remaining)

        return {
            "ok": True,
            "removed": len(to_remove),
            "materials": snapshot,
            "total": len(snapshot),
        }

    # -------------------- Multi-Platform Direct Link Parser & Downloader --------------------
    def _download_binary_stream(self, url: str, dest_path: Path, *, referer: str = "") -> Path:
        candidates = [url]
        if "/playwm/" in url:
            candidates.insert(0, url.replace("/playwm/", "/play/"))

        last_err: Exception | None = None
        for cand_url in candidates:
            for bypass in _bypass_order_for_url(cand_url):
                for ua in (_MOBILE_UA, _DESKTOP_UA):
                    sess = _make_session(bypass_proxy=bypass)
                    tmp_part = dest_path.with_name(f".{dest_path.name}.{uuid.uuid4().hex[:8]}.part")
                    try:
                        headers = {
                            "User-Agent": ua,
                            "Accept": "*/*",
                        }
                        if referer:
                            headers["Referer"] = referer
                        conn_to = 4.5 if bypass else 8.0
                        with sess.get(
                            cand_url,
                            headers=headers,
                            stream=True,
                            allow_redirects=True,
                            timeout=(conn_to, 90.0),
                        ) as resp:
                            resp.raise_for_status()
                            ctype = str(resp.headers.get("Content-Type") or "").lower()
                            if "text/html" in ctype:
                                raise ValueError(f"链接返回网页而非视频流 ({ctype})")
                            dest_path.parent.mkdir(parents=True, exist_ok=True)
                            total_bytes = 0
                            with open(tmp_part, "wb") as fh:
                                for chunk in resp.iter_content(chunk_size=256 * 1024):
                                    if chunk:
                                        fh.write(chunk)
                                        total_bytes += len(chunk)
                            if total_bytes < 1024:
                                raise ValueError(f"下载文件过小 ({total_bytes} bytes)")
                            os.replace(str(tmp_part), str(dest_path))
                            return dest_path
                    except Exception as exc:
                        last_err = exc
                        tmp_part.unlink(missing_ok=True)
                    finally:
                        sess.close()
        raise RuntimeError(f"无水印视频流下载失败: {last_err}")

    def _resolve_douyin_link(self, url: str, *, allow_headless_hd: bool = True) -> dict[str, str]:
        m_pre = (
            re.search(r"douyin\.com/(?:video|note)/(\d{15,22})", url, re.I)
            or re.search(r"iesdouyin\.com/share/(?:video|slides)/(\d{15,22})", url, re.I)
            or re.search(r"[?&](?:modal_id|aweme_id|item_ids|vid)=(\d{15,22})", url, re.I)
        )
        pre_aid = m_pre.group(1) if m_pre else ""
        cached_title = ""
        cached_rv = ""
        if pre_aid:
            stored_r = self.store.read("radar-items", default=[])
            if isinstance(stored_r, list):
                for rit in stored_r:
                    if isinstance(rit, dict) and str(rit.get("aweme_id") or "") == pre_aid:
                        cached_title = str(rit.get("title") or "").strip()
                        rv = str(rit.get("video_url") or "").strip()
                        if rv.startswith("http"):
                            cached_rv = rv.replace("/playwm/", "/play/")
                        break

        def _try_hd_probe(aid_cand: str, fallback_title: str = "") -> dict[str, str] | None:
            if (
                not allow_headless_hd
                or not aid_cand
                or self.radar_hub is None
                or not hasattr(self.radar_hub, "resolve_douyin_hd_stream")
                or os.environ.get("GUASHOP_DISABLE_HD_PROBE") == "1"
            ):
                return None
            try:
                hd = self.radar_hub.resolve_douyin_hd_stream(aid_cand)
                if isinstance(hd, dict) and hd.get("ok") and str(hd.get("url") or "").startswith("http"):
                    short_s = min(int(hd.get("width") or 0), int(hd.get("height") or 0))
                    q_lbl = f"原画母流 {short_s}P" if short_s >= 1080 else (f"高清原流 {short_s}P" if short_s >= 720 else "无水印原流")
                    return {
                        "platform": "douyin",
                        "video_url": str(hd["url"]),
                        "title": fallback_title or cached_title or f"douyin_{aid_cand}",
                        "quality_label": q_lbl,
                        "referer": "https://www.douyin.com/",
                    }
            except Exception:
                pass
            return None

        if pre_aid:
            hd_hit = _try_hd_probe(pre_aid, cached_title)
            if hd_hit:
                return hd_hit
            if cached_rv:
                return {
                    "platform": "douyin",
                    "video_url": cached_rv,
                    "title": cached_title or f"douyin_{pre_aid}",
                    "quality_label": "",
                    "referer": "https://www.douyin.com/",
                }

        html_txt, final_url, _ = _http_get_text(url, mobile=True, referer="https://www.douyin.com/")
        aweme_id = pre_aid
        if not aweme_id:
            for text_src in (final_url, url, html_txt[:6000]):
                m = (
                    re.search(r"douyin\.com/(?:video|note)/(\d{15,22})", text_src, re.I)
                    or re.search(r"iesdouyin\.com/share/(?:video|slides)/(\d{15,22})", text_src, re.I)
                    or re.search(r"[?&](?:modal_id|aweme_id|item_ids|vid)=(\d{15,22})", text_src, re.I)
                )
                if m:
                    aweme_id = m.group(1)
                    break

        if aweme_id and aweme_id != pre_aid:
            hd_hit2 = _try_hd_probe(aweme_id, cached_title)
            if hd_hit2:
                return hd_hit2

        pages_to_inspect = [html_txt]
        if aweme_id and "iesdouyin.com/share/video" not in final_url:
            for share_endpoint in (
                f"https://www.iesdouyin.com/share/video/{aweme_id}/",
                f"https://m.douyin.com/share/video/{aweme_id}",
            ):
                try:
                    share_html, _, _ = _http_get_text(
                        share_endpoint,
                        mobile=True,
                        referer="https://www.iesdouyin.com/",
                    )
                    pages_to_inspect.insert(0, share_html)
                    if "_ROUTER_DATA" in share_html or "play_addr" in share_html:
                        break
                except Exception:
                    pass

        for page_html in pages_to_inspect:
            for marker in ("window._ROUTER_DATA =", "window._SSR_HYDRATED_DATA ="):
                data = _extract_balanced_json(page_html, marker)
                if data:
                    info = _walk_find_douyin_info(data)
                    if info["video_url"]:
                        return {
                            "platform": "douyin",
                            "video_url": info["video_url"],
                            "title": info["title"] or f"douyin_{aweme_id or uuid.uuid4().hex[:6]}",
                            "quality_label": info.get("quality_label") or "原画无水印流",
                            "referer": "https://www.douyin.com/",
                        }
            m_render = re.search(
                r'<script[^>]+id=["\']RENDER_DATA["\'][^>]*>(.*?)</script>',
                page_html,
                re.S | re.I,
            )
            if m_render:
                try:
                    decoded = urllib.parse.unquote(m_render.group(1).strip())
                    rdata = json.loads(re.sub(r":\s*undefined\b", ": null", decoded))
                    info = _walk_find_douyin_info(rdata)
                    if info["video_url"]:
                        return {
                            "platform": "douyin",
                            "video_url": info["video_url"],
                            "title": info["title"] or f"douyin_{aweme_id or uuid.uuid4().hex[:6]}",
                            "quality_label": info.get("quality_label") or "原画无水印流",
                            "referer": "https://www.douyin.com/",
                        }
                except Exception:
                    pass
            m_play = re.search(r'"play_addr"[^}]*?"url_list"\s*:\s*\[\s*"([^"]+)"', page_html)
            if m_play:
                v_url = _unescape_media_url(m_play.group(1)).replace("/playwm/", "/play/")
                return {
                    "platform": "douyin",
                    "video_url": v_url,
                    "title": f"douyin_{aweme_id or uuid.uuid4().hex[:6]}",
                    "referer": "https://www.douyin.com/",
                }

        raise RuntimeError("未能从抖音分享页提取无水印播放地址（可能触发滑块验证）")

    def _resolve_kuaishou_link(self, url: str) -> dict[str, str]:
        # Direct Kuaishou CDN MP4 fast-path (`kwimgs.com` / `kwaicdn.com` / `yximgs.com`)
        low_u = url.lower()
        if any(cdn in low_u for cdn in ("kwimgs.com", "kwaicdn.com", "yximgs.com")) or low_u.split("?")[0].endswith(".mp4"):
            base_n = Path(urllib.parse.unquote(urllib.parse.urlparse(url).path)).stem or f"kuaishou_{uuid.uuid4().hex[:6]}"
            return {
                "platform": "kuaishou",
                "video_url": url,
                "title": base_n,
                "referer": "https://www.kuaishou.com/",
            }

        html_txt, final_url, cookies = _http_get_text(url, mobile=True, referer="https://www.kuaishou.com/")
        photo_id = ""
        for src in (final_url, url, html_txt[:8000]):
            m = (
                re.search(r"short-video/([A-Za-z0-9_\-]+)", src)
                or re.search(r"/fw/photo/([A-Za-z0-9_\-]+)", src)
                or re.search(r"/photo/([A-Za-z0-9_\-]+)", src)
                or re.search(r"[?&]photoId=([A-Za-z0-9_\-]+)", src)
            )
            if m:
                photo_id = m.group(1)
                break

        title = ""
        m_title = re.search(r"<title[^>]*>(.*?)</title>", html_txt, re.S | re.I)
        if m_title:
            title = html.unescape(re.sub(r"\s+", " ", m_title.group(1))).replace("- 快手", "").strip()
        if not title or title in ("快手", "Kuaishou"):
            m_cap = re.search(r'"caption"\s*:\s*"([^"]{2,160})"', html_txt)
            if m_cap:
                title = _unescape_media_url(m_cap.group(1)).strip()

        def _walk_kuaishou_url(node: Any) -> tuple[str, str]:
            found_u = ""
            found_t = ""

            def _visit_ks(o: Any) -> None:
                nonlocal found_u, found_t
                if found_u and found_t:
                    return
                if isinstance(o, dict):
                    if not found_t:
                        cap = o.get("caption") or o.get("title")
                        if isinstance(cap, str) and cap.strip():
                            found_t = cap.strip()
                    # Mobile H5 `mainMvUrls: [{"cdn": ..., "url": "https://...mp4..."}]`
                    mv_list = o.get("mainMvUrls") or o.get("main_mv_urls")
                    if isinstance(mv_list, list) and not found_u:
                        for mv in mv_list:
                            if isinstance(mv, dict) and isinstance(mv.get("url"), str) and mv["url"].startswith("http"):
                                found_u = _unescape_media_url(mv["url"])
                                break
                    # DASH/MP4 `adaptationSet -> representation` (sort highest resolution/bitrate first!)
                    adap = o.get("adaptationSet")
                    if isinstance(adap, list) and not found_u:
                        best_ks_rep: tuple[int, int, str] = (-1, -1, "")
                        for ad in adap:
                            reps = ad.get("representation") if isinstance(ad, dict) else None
                            if isinstance(reps, list):
                                for rep in reps:
                                    if isinstance(rep, dict) and isinstance(rep.get("url"), str) and rep["url"].startswith("http"):
                                        rw = int(rep.get("width") or 0)
                                        rh = int(rep.get("height") or 0)
                                        rbr = int(rep.get("maxBitrate") or rep.get("avgBitrate") or rep.get("bitrate") or 0)
                                        cand_sc = (rw * rh, rbr, _unescape_media_url(rep["url"]))
                                        if cand_sc[:2] > best_ks_rep[:2]:
                                            best_ks_rep = cand_sc
                        if best_ks_rep[2]:
                            found_u = best_ks_rep[2]
                    if not found_u:
                        for uk in ("photoH265Url", "photoUrl", "mp4Url", "playUrl"):
                            uv = o.get(uk)
                            if isinstance(uv, str) and uv.startswith("http"):
                                found_u = _unescape_media_url(uv)
                                break
                    for v_sub in o.values():
                        if isinstance(v_sub, (dict, list)):
                            _visit_ks(v_sub)
                elif isinstance(o, list):
                    for el in o:
                        if isinstance(el, (dict, list)):
                            _visit_ks(el)

            _visit_ks(node)
            return found_u, found_t

        for marker in ("window.INIT_STATE =", "window.INIT_STATE=", "window.__APOLLO_STATE__ =", "window.__INITIAL_STATE__ ="):
            obj = _extract_balanced_json(html_txt, marker)
            if obj:
                ks_u, ks_t = _walk_kuaishou_url(obj)
                if ks_u:
                    return {
                        "platform": "kuaishou",
                        "video_url": ks_u,
                        "title": ks_t or title or f"kuaishou_{photo_id or uuid.uuid4().hex[:6]}",
                        "referer": "https://www.kuaishou.com/",
                    }

        for pat in (
            r'"mainMvUrls"\s*:\s*\[\s*\{[^}]*?"url"\s*:\s*"(https?:[^"]+)"',
            r'"photoH265Url"\s*:\s*"(https?:[^"]+)"',
            r'"photoUrl"\s*:\s*"(https?:[^"]+\.mp4[^"]*)"',
            r'"photoUrl"\s*:\s*"(https?:[^"]+)"',
            r'"mp4Url"\s*:\s*"(https?:[^"]+)"',
            r'"url"\s*:\s*"(https?:[^"]+upic[^"]+\.mp4[^"]*)"',
            r'"url"\s*:\s*"(https?:[^"]+kwaicdn[^"]+\.mp4[^"]*)"',
            r'"url"\s*:\s*"(https?:[^"]+kwimgs[^"]+\.mp4[^"]*)"',
            r"<video[^>]+src=[\"'](https?:[^\"']+)[\"']",
        ):
            m_v = re.search(pat, html_txt, re.I)
            if m_v:
                v_url = _unescape_media_url(m_v.group(1))
                if v_url.startswith("http"):
                    return {
                        "platform": "kuaishou",
                        "video_url": v_url,
                        "title": title or f"kuaishou_{photo_id or uuid.uuid4().hex[:6]}",
                        "referer": "https://www.kuaishou.com/",
                    }

        # GraphQL visionVideoDetail fallback (injecting `did=web_<32hex>` cookie if absent)
        if photo_id:
            gql_payload = {
                "operationName": "visionVideoDetail",
                "variables": {"photoId": photo_id, "page": "detail"},
                "query": (
                    "query visionVideoDetail($photoId: String, $type: String, $page: String) {"
                    " visionVideoDetail(photoId: $photoId, type: $type, page: $page) {"
                    " photo { id caption photoUrl photoH265Url } } }"
                ),
            }
            for bypass in (True, False):
                sess = _make_session(bypass_proxy=bypass)
                try:
                    sess.cookies.update(cookies)
                    if not sess.cookies.get("did"):
                        sess.cookies.set("did", "web_" + uuid.uuid4().hex, domain=".kuaishou.com")
                    r = sess.post(
                        "https://www.kuaishou.com/graphql",
                        json=gql_payload,
                        headers={
                            "User-Agent": _DESKTOP_UA,
                            "Referer": f"https://www.kuaishou.com/short-video/{photo_id}",
                            "Origin": "https://www.kuaishou.com",
                            "Content-Type": "application/json",
                        },
                        timeout=15.0,
                    )
                    if r.ok:
                        photo_obj = (((r.json() or {}).get("data") or {}).get("visionVideoDetail") or {}).get("photo") or {}
                        p_url = _unescape_media_url(str(photo_obj.get("photoUrl") or photo_obj.get("photoH265Url") or ""))
                        if p_url.startswith("http"):
                            return {
                                "platform": "kuaishou",
                                "video_url": p_url,
                                "title": str(photo_obj.get("caption") or title or f"kuaishou_{photo_id}").strip(),
                                "referer": "https://www.kuaishou.com/",
                            }
                except Exception:
                    pass
                finally:
                    sess.close()

        raise RuntimeError("未能从快手链接提取无水印 MP4 直链")

    def _resolve_xiaohongshu_link(self, url: str) -> dict[str, str]:
        html_txt, final_url, _ = _http_get_text(url, mobile=False, referer="https://www.xiaohongshu.com/")
        note_id_m = re.search(r"(?:explore|item)/([0-9a-fA-F]{16,32})", final_url) or re.search(
            r"(?:explore|item)/([0-9a-fA-F]{16,32})", url
        )
        note_id = note_id_m.group(1) if note_id_m else uuid.uuid4().hex[:8]

        title = ""
        m_og_title = re.search(
            r'<meta[^>]+(?:name|property)=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
            html_txt,
            re.I,
        )
        if m_og_title:
            title = html.unescape(m_og_title.group(1)).replace(" - 小红书", "").strip()

        state = _extract_balanced_json(html_txt, "window.__INITIAL_STATE__=") or _extract_balanced_json(
            html_txt, "window.__INITIAL_STATE__ ="
        )
        if state:
            dumped = json.dumps(state, ensure_ascii=False)
            m_key = re.search(r'"originVideoKey"\s*:\s*"([^"]+)"', dumped)
            if m_key and m_key.group(1).strip():
                vkey = _unescape_media_url(m_key.group(1).strip()).lstrip("/")
                return {
                    "platform": "xiaohongshu",
                    "video_url": f"https://sns-video-bd.xhscdn.com/{vkey}",
                    "title": title or f"xhs_{note_id}",
                    "referer": "https://www.xiaohongshu.com/",
                }
            m_master = re.search(r'"masterUrl"\s*:\s*"(https?:[^"]+)"', dumped)
            if m_master:
                return {
                    "platform": "xiaohongshu",
                    "video_url": _unescape_media_url(m_master.group(1)),
                    "title": title or f"xhs_{note_id}",
                    "referer": "https://www.xiaohongshu.com/",
                }

        m_og_vid = re.search(
            r'<meta[^>]+(?:name|property)=["\']og:video["\'][^>]+content=["\']([^"\']+)["\']',
            html_txt,
            re.I,
        ) or re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:name|property)=["\']og:video["\']',
            html_txt,
            re.I,
        )
        if m_og_vid:
            v_url = _unescape_media_url(m_og_vid.group(1))
            if v_url.startswith("http"):
                return {
                    "platform": "xiaohongshu",
                    "video_url": v_url,
                    "title": title or f"xhs_{note_id}",
                    "referer": "https://www.xiaohongshu.com/",
                }

        raise RuntimeError("未能从小红书链接解析到视频流（请确认该笔记为视频而非图文）")

    def _resolve_wechat_channels_link(self, url: str, hint_key: str = "") -> dict[str, str]:
        """Resolve WeChat Channels CDN stream (`finder.video.qq.com` / `wxsnsdy`) or web share page (`channels.weixin.qq.com`)."""
        parsed_u = urllib.parse.urlparse(url)
        host_low = parsed_u.netloc.lower()
        qs = urllib.parse.parse_qs(parsed_u.query)
        url_key = (
            (qs.get("decode_key") or qs.get("decodeKey") or qs.get("encfilekey") or qs.get("xkey") or [""])[0].strip()
            or str(hint_key or "").strip()
        )

        # 1) Direct CDN binary stream (`finder.video.qq.com` / `wxsnsdy` / `mpvideo.qpic.cn`)
        low_full = url.lower()
        if any(h in host_low or f"/{h}/" in low_full for h in ("finder.video.qq.com", "wxsnsdy", "mpvideo.qpic.cn", "video.qq.com")) and "weixin.qq.com" not in low_full:
            # Check `radar-items` store in case this stream URL was sniffed alongside its `decode_key`
            if not url_key:
                base_path = parsed_u.path
                stored_r = self.store.read("radar-items", default=[])
                if isinstance(stored_r, list):
                    for rit in stored_r:
                        if isinstance(rit, dict) and base_path and base_path in str(rit.get("video_url") or ""):
                            if rit.get("decode_key"):
                                url_key = str(rit["decode_key"]).strip()
                                break
            base_name = Path(urllib.parse.unquote(parsed_u.path)).stem or f"wechat_{uuid.uuid4().hex[:6]}"
            return {
                "platform": "wechat_channels",
                "video_url": url,
                "decode_key": url_key,
                "title": base_name,
                "referer": "https://channels.weixin.qq.com/",
            }

        # 2) `channels.weixin.qq.com` / `mp.weixin.qq.com` share page -> inspect radar store & page HTML/JSON
        feed_id = (qs.get("oid") or qs.get("exportId") or qs.get("feed_id") or qs.get("tid") or [""])[0].strip()
        if feed_id:
            stored_r = self.store.read("radar-items", default=[])
            if isinstance(stored_r, list):
                for rit in stored_r:
                    if isinstance(rit, dict) and feed_id in (str(rit.get("aweme_id") or "") + " " + str(rit.get("share_url") or "")):
                        rv = str(rit.get("video_url") or "").strip()
                        if rv.startswith("http"):
                            return {
                                "platform": "wechat_channels",
                                "video_url": rv,
                                "decode_key": str(rit.get("decode_key") or url_key).strip(),
                                "title": str(rit.get("title") or f"wechat_{feed_id[:10]}"),
                                "referer": "https://channels.weixin.qq.com/",
                            }

        html_txt, _, _ = _http_get_text(url, mobile=True, referer="https://channels.weixin.qq.com/")
        m_cdn = re.search(
            r"(https?:(?:\\/\\/|//)(?:finder\.video\.qq\.com|wxsnsdy[^\s\"'\\]*|mpvideo\.qpic\.cn)[^\s\"'<>\\]+)",
            html_txt,
            re.I,
        )
        if m_cdn:
            cdn_u = _unescape_media_url(m_cdn.group(1))
            if not url_key:
                m_dk = re.search(r'"(?:decode_key|decodeKey|encfilekey)"\s*:\s*"?(\d{5,22})"?', html_txt)
                if m_dk:
                    url_key = m_dk.group(1).strip()
            m_t = re.search(r'"(?:description|desc|title)"\s*:\s*"([^"]{2,120})"', html_txt)
            t_str = _unescape_media_url(m_t.group(1)).strip() if m_t else f"wechat_{uuid.uuid4().hex[:6]}"
            return {
                "platform": "wechat_channels",
                "video_url": cdn_u,
                "decode_key": url_key,
                "title": t_str,
                "referer": "https://channels.weixin.qq.com/",
            }

        raise RuntimeError(
            "该微信视频号网页受微信登录态保护，请点上方「打开内置视频号常驻页嗅探」播放一次即可自动免Key抓取解密"
        )

    def get_link_queue(self) -> list[dict[str, Any]]:
        raw = self.store.read(self.STORE_LINK_QUEUE, default=[])
        return [dict(x) for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []

    def clear_link_queue(self, status_filter: str = "all") -> dict[str, Any]:
        flt = str(status_filter or "all").strip().lower()
        with self._lock:
            cur = self.get_link_queue()
            if flt in ("completed", "succeeded", "done"):
                rem = [x for x in cur if str(x.get("status") or "") != "completed"]
            elif flt == "failed":
                rem = [x for x in cur if str(x.get("status") or "") != "failed"]
            else:
                rem = []
            self.store.write(self.STORE_LINK_QUEUE, rem[:500])
        return {"ok": True, "queue": rem}

    def parse_and_download_links(
        self,
        raw_text: str,
        decode_key: str = "",
        auto_retries: int = 2,
        on_progress: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        """Extract batch Douyin / Kuaishou / Xiaohongshu / WeChat Channels links (up to 500), prefer master stream, auto-retry & decrypt."""
        global_key = str(decode_key or "").strip()
        if not global_key:
            all_keys = _INLINE_DECODE_KEY_RE.findall(str(raw_text or ""))
            if len(all_keys) == 1:
                global_key = all_keys[0].strip()

        max_retries = max(0, min(3, int(auto_retries if auto_retries is not None else 2)))
        entries = _extract_url_entries_from_text(raw_text, default_decode_key=global_key)[:500]
        if not entries:
            return {
                "ok": False,
                "error": "未在输入文本中识别到有效的抖音 / 快手 / 视频号链接或 19 位抖音作品编号",
                "downloaded": [],
                "downloaded_count": 0,
                "failed": [],
                "queue": self.get_link_queue(),
                "materials": self.get_state()["materials"],
            }

        self._link_dl_dir.mkdir(parents=True, exist_ok=True)
        downloaded: list[dict[str, Any]] = []
        failed: list[dict[str, str]] = []
        batch_queue_records: list[dict[str, Any]] = []
        total = len(entries)
        _emit_progress(on_progress, 5, f"识别到 {total} 条作品链接/ID，启动原画母流溯源拉取（失败自动重试 {max_retries} 次）…", 0, total)

        for idx, entry_rec in enumerate(entries, start=1):
            url = entry_rec["url"]
            entry_key = str(entry_rec.get("decode_key") or global_key).strip()
            entry_title_hint = str(entry_rec.get("title") or "").strip()
            plat = _detect_link_platform(url)
            _emit_progress(
                on_progress,
                5 + int(round(88 * (idx - 1) / max(1, total))),
                f"正在原画溯源下载 ({idx}/{total}) [{plat}]…",
                idx - 1,
                total,
            )
            dest_mp4: Path | None = None
            quality_lbl = ""
            retries_used = 0
            last_exc: Exception | None = None

            for attempt in range(max_retries + 1):
                retries_used = attempt
                dest_mp4 = None
                try:
                    if plat == "douyin":
                        try:
                            resolved = self._resolve_douyin_link(url)
                            quality_lbl = str(resolved.get("quality_label") or "原画无水印流")
                            stem = _safe_stem(entry_title_hint or resolved["title"], default=f"douyin_{idx:02d}")
                            dest_mp4 = self._link_dl_dir / f"{stem}_{uuid.uuid4().hex[:6]}.mp4"
                            self._download_binary_stream(resolved["video_url"], dest_mp4, referer=resolved["referer"])
                            title_str = entry_title_hint or resolved["title"]
                        except Exception as dy_err:
                            if self.radar_hub is not None and hasattr(self.radar_hub, "import_table_or_links"):
                                imp = self.radar_hub.import_table_or_links(raw_text=url, platform="douyin")
                                items = imp.get("items") or []
                                if not items:
                                    raise dy_err
                                rid = str(items[-1].get("id") or "")
                                dl_r = self.radar_hub.download_items([rid])
                                dl_items = [x for x in (dl_r.get("items") or []) if str(x.get("id") or "") == rid] or (dl_r.get("items") or [])
                                lp = str((dl_items[0] if dl_items else {}).get("local_video_path") or "")
                                if not lp or not Path(lp).is_file():
                                    raise dy_err
                                dest_mp4 = Path(lp).resolve()
                                title_str = entry_title_hint or str(dl_items[0].get("title") or dest_mp4.stem)
                                quality_lbl = "榜单缓存原流"
                            else:
                                raise
                    elif plat == "kuaishou":
                        resolved = self._resolve_kuaishou_link(url)
                        quality_lbl = "快手最高码率原流"
                        stem = _safe_stem(entry_title_hint or resolved["title"], default=f"kuaishou_{idx:02d}")
                        dest_mp4 = self._link_dl_dir / f"{stem}_{uuid.uuid4().hex[:6]}.mp4"
                        self._download_binary_stream(resolved["video_url"], dest_mp4, referer=resolved["referer"])
                        title_str = entry_title_hint or resolved["title"]
                    elif plat == "xiaohongshu":
                        resolved = self._resolve_xiaohongshu_link(url)
                        quality_lbl = "小红书原画母流"
                        stem = _safe_stem(entry_title_hint or resolved["title"], default=f"xhs_{idx:02d}")
                        dest_mp4 = self._link_dl_dir / f"{stem}_{uuid.uuid4().hex[:6]}.mp4"
                        self._download_binary_stream(resolved["video_url"], dest_mp4, referer=resolved["referer"])
                        title_str = entry_title_hint or resolved["title"]
                    elif plat == "wechat_channels":
                        resolved_wx = self._resolve_wechat_channels_link(url, hint_key=entry_key)
                        url_key = str(resolved_wx.get("decode_key") or entry_key).strip()
                        quality_lbl = "视频号直采解密原流"
                        stem = _safe_stem(entry_title_hint or resolved_wx["title"], default=f"wechat_{idx:02d}")
                        dest_mp4 = self._link_dl_dir / f"{stem}_{uuid.uuid4().hex[:6]}.mp4"
                        self._download_binary_stream(resolved_wx["video_url"], dest_mp4, referer=resolved_wx["referer"])
                        title_str = entry_title_hint or resolved_wx["title"]

                        with open(dest_mp4, "rb") as fh:
                            hdr8 = fh.read(8)
                        if len(hdr8) >= 8 and hdr8[4:8] not in _ISO_BMFF_FOURCCS:
                            if not url_key:
                                dest_mp4.unlink(missing_ok=True)
                                raise ValueError("检测到微信视频号加密视频流（头部非 ftyp），请填写 decode_key 或通过内置视频号常驻页嗅探")
                            ok_dec = decrypt_wechat_channels_file(dest_mp4, dest_mp4, decode_key=url_key)
                            if not ok_dec:
                                dest_mp4.unlink(missing_ok=True)
                                raise ValueError("微信视频号 ISAAC-64 解密失败，请核对 decode_key 是否与该直链匹配")
                    else:
                        # Direct `.mp4` stream (auto-decrypt if encrypted WeChat header + key present)
                        parsed_u = urllib.parse.urlparse(url)
                        qs = urllib.parse.parse_qs(parsed_u.query)
                        url_key = (
                            (qs.get("decode_key") or qs.get("encfilekey") or qs.get("xkey") or [""])[0].strip()
                            or entry_key
                        )
                        ref = f"{parsed_u.scheme}://{parsed_u.netloc}/"
                        base_name = Path(urllib.parse.unquote(parsed_u.path)).stem or f"video_{idx:02d}"
                        stem = _safe_stem(entry_title_hint or base_name, default=f"video_{idx:02d}")
                        dest_mp4 = self._link_dl_dir / f"{stem}_{uuid.uuid4().hex[:6]}.mp4"
                        self._download_binary_stream(url, dest_mp4, referer=ref)
                        title_str = entry_title_hint or stem
                        quality_lbl = "直链原流"

                        with open(dest_mp4, "rb") as fh:
                            hdr8 = fh.read(8)
                        if len(hdr8) >= 8 and hdr8[4:8] not in _ISO_BMFF_FOURCCS:
                            if not url_key:
                                dest_mp4.unlink(missing_ok=True)
                                raise ValueError("检测到微信视频号加密视频流（头部非 ftyp），请填写对应的 decode_key")
                            ok_dec = decrypt_wechat_channels_file(dest_mp4, dest_mp4, decode_key=url_key)
                            if not ok_dec:
                                dest_mp4.unlink(missing_ok=True)
                                raise ValueError("微信视频号 ISAAC-64 解密失败，请核对 decode_key 是否与该直链会话匹配")
                            plat = "wechat_channels"

                    assert dest_mp4 is not None
                    probe_media(dest_mp4)
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    if dest_mp4 is not None and dest_mp4.parent == self._link_dl_dir:
                        dest_mp4.unlink(missing_ok=True)
                    # Do not retry deterministic missing-key errors
                    if isinstance(exc, ValueError) and "decode_key" in str(exc):
                        break
                    if attempt < max_retries:
                        time.sleep(0.65 * (attempt + 1))

            if last_exc is None and dest_mp4 is not None:
                with self._lock:
                    existing = self._load_materials()
                    by_norm = {str(m.get("norm_path") or ""): m for m in existing}
                    norm_k = os.path.normcase(str(dest_mp4.resolve()))
                    if norm_k in by_norm:
                        mat_entry = by_norm[norm_k]
                    else:
                        mat_entry = self._build_material_entry(
                            dest_mp4,
                            title=title_str,
                            source="link",
                            platform=plat,
                        )
                        if quality_lbl:
                            mat_entry["quality_label"] = quality_lbl
                        existing.append(mat_entry)
                        self._save_materials(existing)
                downloaded.append(mat_entry)
                batch_queue_records.append({
                    "id": f"lq_{uuid.uuid4().hex[:8]}",
                    "url": url,
                    "decode_key": entry_key,
                    "title": title_str,
                    "platform": plat,
                    "status": "completed",
                    "quality_label": quality_lbl or f"{mat_entry.get('width', 0)}×{mat_entry.get('height', 0)}",
                    "size_mb": round(dest_mp4.stat().st_size / (1024 * 1024), 2),
                    "local_path": str(dest_mp4.resolve()),
                    "retries_used": retries_used,
                    "updated_at": now_iso(),
                })
            else:
                err_msg = str(last_exc or "下载失败")
                failed.append({"url": url, "decode_key": entry_key, "platform": plat, "error": err_msg, "retries_used": str(retries_used)})
                batch_queue_records.append({
                    "id": f"lq_{uuid.uuid4().hex[:8]}",
                    "url": url,
                    "decode_key": entry_key,
                    "title": entry_title_hint or url[:48],
                    "platform": plat,
                    "status": "failed",
                    "error": err_msg[:220],
                    "retries_used": retries_used,
                    "updated_at": now_iso(),
                })

        with self._lock:
            old_q = self.get_link_queue()
            by_url = {str(r.get("url") or ""): r for r in old_q}
            for rec in batch_queue_records:
                by_url[str(rec.get("url") or "")] = rec
            merged_q = list(reversed(list(by_url.values())))[:500]
            self.store.write(self.STORE_LINK_QUEUE, merged_q)

        _emit_progress(on_progress, 100, f"原画母流溯源完成（成功 {len(downloaded)}/{total}）", len(downloaded), total)
        if downloaded:
            plats_str = "/".join(sorted({str(d.get("platform") or "link") for d in downloaded}))
            self.append_log(
                f"原画母流溯源直采完成：成功 {len(downloaded)}/{total} 条 [{plats_str}]（最高码率档位优选 + 断点校验）",
                level="INFO",
                stage="LINK_PARSER",
            )
        if failed:
            self.append_log(
                f"链接解析失败 {len(failed)}/{total} 条（已重试 {max_retries} 次）：{failed[0].get('error', '')[:140]}",
                level="WARN",
                stage="LINK_PARSER",
            )
        return {
            "ok": True,
            "downloaded": downloaded,
            "downloaded_count": len(downloaded),
            "failed": failed,
            "queue": merged_q,
            "materials": self.get_state()["materials"],
        }

    # -------------------- Crow Video v2.6.1 4-Matrix 1-to-N & 3s Hook Fission --------------------
    def _build_variant_filename(
        self,
        *,
        naming_rule: str,
        prefix: str,
        orig_title: str,
        vid_idx: int,
        var_idx: int,
        variants_per_video: int,
        global_idx: int,
        ext: str,
        used_names: set[str],
        dest_dir: Path,
    ) -> Path:
        safe_pref = _safe_stem(prefix or "素材", default="素材", max_len=24)
        if naming_rule == "global_seq":
            base = f"{global_idx:04d}"
        elif naming_rule == "clean_orig":
            cleaned = _clean_crawler_title(orig_title, fallback=f"{safe_pref}{vid_idx:02d}")
            base = f"{cleaned}_{var_idx:02d}"
        elif naming_rule == "keep_orig":
            orig = _safe_stem(orig_title, default=f"{safe_pref}{vid_idx:02d}", max_len=48)
            base = orig if variants_per_video == 1 else f"{orig}_{var_idx:02d}"
        else:
            # Default: "spec_number" -> {prefix}01_01.mp4
            base = f"{safe_pref}{vid_idx:02d}_{var_idx:02d}"

        cand = f"{base}.{ext}"
        counter = 2
        while cand.lower() in used_names or (dest_dir / cand).exists():
            cand = f"{base}_{counter:02d}.{ext}"
            counter += 1
        used_names.add(cand.lower())
        return dest_dir / cand

    @staticmethod
    def detect_video_black_bars(
        video_path: str | Path,
        src_w: int = 0,
        src_h: int = 0,
    ) -> tuple[int, int, int, int] | None:
        """Detect permanent letterbox/pillarbox black bars across 4 sampled frames (~18ms via OpenCV).

        Returns `(x, y, w, h)` even-integer active content box if `>=10px` black border is detected, else `None`.
        """
        try:
            import cv2
            import numpy as np
        except Exception:
            return None

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return None
        grays: list[Any] = []
        try:
            total = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1))
            w_cap = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or src_w or 0)
            h_cap = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or src_h or 0)
            if w_cap < 64 or h_cap < 64:
                return None
            for frac in (0.15, 0.38, 0.62, 0.84):
                idx = max(0, min(total - 1, int(round((total - 1) * frac))))
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, bgr = cap.read()
                if ok and bgr is not None and bgr.shape[1] == w_cap and bgr.shape[0] == h_cap:
                    grays.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
        finally:
            cap.release()

        if len(grays) < 2:
            return None

        stack = np.stack(grays, axis=0)  # [N, H, W]
        max_frame = np.max(stack, axis=0)  # [H, W] - only pixels dark across ALL sampled frames count as static black bar
        H, W = max_frame.shape

        row_p96 = np.percentile(max_frame, 96, axis=1)
        row_std = np.std(max_frame, axis=1)
        is_black_row = (row_p96 <= 24.0) & (row_std <= 8.5)

        top = 0
        while top < int(H * 0.34) and bool(is_black_row[top]):
            top += 1
        bottom = H
        while bottom > int(H * 0.66) and bool(is_black_row[bottom - 1]):
            bottom -= 1

        inner_rows = max_frame[top:bottom, :] if (bottom - top) >= 48 else max_frame
        col_p96 = np.percentile(inner_rows, 96, axis=0)
        col_std = np.std(inner_rows, axis=0)
        is_black_col = (col_p96 <= 24.0) & (col_std <= 8.5)

        left = 0
        while left < int(W * 0.34) and bool(is_black_col[left]):
            left += 1
        right = W
        while right > int(W * 0.66) and bool(is_black_col[right - 1]):
            right -= 1

        # Align inward slightly by 2px when trimming a real bar (>=10px) so faint compression fringe is removed too
        cx = ((left + 2) // 2) * 2 if left >= 10 else 0
        cy = ((top + 2) // 2) * 2 if top >= 10 else 0
        rx = ((right - 2) // 2) * 2 if (W - right) >= 10 else (W // 2) * 2
        ry = ((bottom - 2) // 2) * 2 if (H - bottom) >= 10 else (H // 2) * 2
        cw = max(16, ((rx - cx) // 2) * 2)
        ch = max(16, ((ry - cy) // 2) * 2)

        trimmed_h = H - ch
        trimmed_w = W - cw
        if (trimmed_h < 10 and trimmed_w < 10) or cw < int(W * 0.40) or ch < int(H * 0.34):
            return None
        return (cx, cy, cw, ch)

    @staticmethod
    def inspect_cover_image(image_path: str | Path) -> dict[str, Any]:
        """Inspect user-selected frame-0 cover image, reporting dimensions, aspect ratio, and 9:16 fit recommendation."""
        raw_s = str(image_path or "").strip().strip('"')
        if not raw_s:
            return {"ok": False, "error": "未选择封面图片路径"}
        p = Path(raw_s).expanduser()
        if not p.is_file():
            return {"ok": False, "error": f"封面图片不存在: {raw_s}"}
        try:
            from PIL import Image, ImageOps

            with Image.open(p) as im_raw:
                im = ImageOps.exif_transpose(im_raw)
                w, h = im.size
        except Exception as exc:
            return {"ok": False, "error": f"无法读取图片尺寸: {exc}"}
        if w < 32 or h < 32:
            return {"ok": False, "error": f"封面图片尺寸过小 ({w}×{h})"}
        ar = w / float(max(1, h))
        known_ratios = (
            (9.0 / 16.0, "9:16 竖屏"),
            (3.0 / 4.0, "3:4 竖版"),
            (2.0 / 3.0, "2:3 竖版"),
            (1.0, "1:1 方图"),
            (4.0 / 3.0, "4:3 横版"),
            (16.0 / 9.0, "16:9 横屏"),
        )
        aspect_label = f"{ar:.2f}:1"
        for target_r, lbl in known_ratios:
            if abs(ar - target_r) <= 0.045:
                aspect_label = lbl
                break
        is_9_16 = abs(ar - (9.0 / 16.0)) <= 0.045
        if is_9_16:
            notice = f"标准 9:16 竖屏 ({w}×{h})，可直接无损满屏压入第 0 帧与容器封面"
            recommended_fit = "cover"
        else:
            notice = (
                f"当前比例为 {aspect_label} ({w}×{h})，非 9:16 竖屏："
                f"建议选「模糊托底居中」保留全部海报文字，或选「满屏居中裁剪」铺满画面（绝不硬拉伸变形）"
            )
            recommended_fit = "blur"
        return {
            "ok": True,
            "path": str(p.resolve()),
            "filename": p.name,
            "width": int(w),
            "height": int(h),
            "aspect_ratio": round(ar, 4),
            "aspect_label": aspect_label,
            "is_9_16": bool(is_9_16),
            "recommended_fit": recommended_fit,
            "notice": notice,
        }

    @staticmethod
    def _prepare_custom_cover_jpg(
        image_path: str | Path,
        dst_jpg: Path,
        *,
        canvas_w: int,
        canvas_h: int,
        fit_mode: str = "blur",
    ) -> bool:
        """Render user cover poster onto exact `canvas_w x canvas_h` RGB JPEG via blur-backdrop or center-crop (zero distortion)."""
        try:
            from PIL import Image, ImageEnhance, ImageFilter, ImageOps

            src_p = Path(image_path).expanduser().resolve(strict=True)
            with Image.open(src_p) as im_raw:
                im = ImageOps.exif_transpose(im_raw).convert("RGB")
            iw, ih = im.size
            if iw < 16 or ih < 16:
                return False
            tw = max(64, (int(canvas_w) // 2) * 2)
            th = max(64, (int(canvas_h) // 2) * 2)
            src_ar = iw / float(max(1, ih))
            dst_ar = tw / float(max(1, th))
            if abs(src_ar - dst_ar) <= 0.035 or str(fit_mode or "blur").strip().lower() == "cover":
                canvas = ImageOps.fit(im, (tw, th), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            else:
                bg = ImageOps.fit(im, (tw, th), method=Image.Resampling.BILINEAR, centering=(0.5, 0.5))
                blur_r = max(14, int(round(min(tw, th) * 0.028)))
                bg = bg.filter(ImageFilter.GaussianBlur(radius=blur_r))
                bg = ImageEnhance.Brightness(bg).enhance(0.86)
                scale = min(tw / float(iw), th / float(ih))
                fw = max(16, min(tw, int(round(iw * scale))))
                fh = max(16, min(th, int(round(ih * scale))))
                fg = im.resize((fw, fh), resample=Image.Resampling.LANCZOS)
                bg.paste(fg, ((tw - fw) // 2, (th - fh) // 2))
                canvas = bg
            dst_jpg.parent.mkdir(parents=True, exist_ok=True)
            canvas.save(str(dst_jpg), format="JPEG", quality=94, subsampling=0)
            return dst_jpg.is_file() and dst_jpg.stat().st_size > 512
        except Exception:
            return False

    @staticmethod
    def _collect_ab_bgm_tracks(custom_folder: str = "") -> list[tuple[Path, float]]:
        raw_dir = str(custom_folder or "").strip().strip('"')
        if raw_dir:
            p_dir = Path(raw_dir).expanduser()
            if p_dir.is_dir():
                valid_custom: list[tuple[Path, float]] = []
                for p in sorted(p_dir.iterdir()):
                    if not p.is_file() or p.suffix.lower() not in _AB_AUDIO_EXTS:
                        continue
                    try:
                        if p.stat().st_size <= 1024:
                            continue
                        rp = p.resolve()
                        inf = probe_media(rp)
                        dur_a = float(inf.get("duration") or 0.0)
                        if dur_a >= 0.5 and bool(inf.get("has_audio", True)):
                            valid_custom.append((rp, dur_a))
                            if len(valid_custom) >= 300:
                                break
                    except Exception:
                        continue
                if valid_custom:
                    return valid_custom
        pool_dir = ASSETS / "music" / "ab_pool"
        if pool_dir.is_dir():
            builtin: list[tuple[Path, float]] = []
            for p in sorted(pool_dir.iterdir()):
                if p.is_file() and p.suffix.lower() in _AB_AUDIO_EXTS and p.stat().st_size > 1024:
                    rp = p.resolve()
                    dur_b = float(probe_media(rp).get("duration") or 185.0)
                    builtin.append((rp, max(1.0, dur_b)))
            if builtin:
                return builtin
        fallback_dir = ASSETS / "music"
        if fallback_dir.is_dir():
            fb_list: list[tuple[Path, float]] = []
            for p in sorted(fallback_dir.iterdir()):
                if p.is_file() and p.suffix.lower() in _AB_AUDIO_EXTS and p.stat().st_size > 1024:
                    rp = p.resolve()
                    dur_f = float(probe_media(rp).get("duration") or 60.0)
                    fb_list.append((rp, max(1.0, dur_f)))
            return fb_list
        return []

    @staticmethod
    def _collect_ab_ghost_videos(custom_folder: str = "", exclude_src: Path | None = None) -> list[Path]:
        raw_dir = str(custom_folder or "").strip().strip('"')
        if not raw_dir:
            return []
        p_dir = Path(raw_dir).expanduser()
        if not p_dir.is_dir():
            return []
        ex_norm = os.path.normcase(str(exclude_src.resolve())) if exclude_src is not None else ""
        found: list[Path] = []
        for p in sorted(p_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() not in UNCUT_VIDEO_EXTS:
                continue
            try:
                if p.stat().st_size < 2048:
                    continue
                rp = p.resolve()
                if ex_norm and os.path.normcase(str(rp)) == ex_norm:
                    continue
                inf = probe_media(rp)
                if int(inf.get("width") or 0) < 32 or int(inf.get("height") or 0) < 32 or float(inf.get("duration") or 0.0) < 0.3:
                    continue
                found.append(rp)
                if len(found) >= 200:
                    break
            except Exception:
                continue
        return found

    @staticmethod
    def _build_device_and_sei_profile(
        rng: random.Random,
        *,
        nonce: str,
        creation_time: str,
        vid_idx: int,
        var_idx: int,
        real_camera_gps_enabled: bool = False,
    ) -> dict[str, Any]:
        """Build deterministic H.264 unregistered SEI payload + authentic Camera/Jianying/DCIM/Apple-QuickTime-GPS tags."""
        sei_uuid = "".join(f"{rng.getrandbits(32):08x}" for _ in range(4))
        ymd = re.sub(r"[^0-9]", "", str(creation_time or "")[:10]) or "20261216"
        cam_make = ""
        cam_model = ""
        cam_sw = ""
        gps_city = ""
        gps_iso6709 = ""

        if real_camera_gps_enabled:
            family = "real_camera_gps"
            cam_make, cam_model, sw_choices = rng.choice(_REAL_CAMERA_MODELS)
            cam_sw = rng.choice(sw_choices)
            gps_city, base_lat, base_lon, base_alt = rng.choice(_REAL_CITY_GPS_POOL)
            lat_v = base_lat + rng.uniform(-0.0280, 0.0280)
            lon_v = base_lon + rng.uniform(-0.0280, 0.0280)
            alt_v = max(1.5, base_alt + rng.uniform(-4.0, 18.0))
            gps_iso6709 = f"{lat_v:+08.4f}{lon_v:+09.4f}{alt_v:+06.1f}/"
            iso_v = rng.choice((50, 64, 80, 100, 125, 160, 200))
            if cam_make == "Apple":
                title_v = f"IMG_{rng.randint(1000, 9999)}"
                album_v = "Camera Roll"
            elif cam_make == "Canon":
                title_v = f"MVI_{rng.randint(1000, 9999)}"
                album_v = "EOS_DIGITAL"
            else:
                title_v = f"C{rng.randint(1000, 9999)}"
                album_v = "PRIVATE"
            genre_v = "Video"
            desc_v = ""
            artist_v = cam_model
            composer_v = ""
            aud_title = "Core Media Audio" if cam_make == "Apple" else f"Audio_{rng.getrandbits(16):04x}"
            clean_mod_tok = re.sub(r"[^A-Za-z0-9]+", "", cam_model)[:16] or "CAM"
            sei_tag = f"{cam_make.upper()}_{clean_mod_tok}_ISO{iso_v}_{vid_idx:02d}{var_idx:03d}_{rng.getrandbits(16):04x}"
            profile_label = f"真机实拍({cam_model}·{gps_city}GPS)"
        else:
            family = rng.choice(("camera", "jianying", "mobile_dcim"))
            if family == "camera":
                iso_v = rng.choice((50, 64, 80, 100, 125, 160, 200))
                title_v = f"VID_{ymd}_{rng.randint(1000, 9999)}"
                album_v = "Camera"
                genre_v = "Video"
                desc_v = "Video recorded with camera"
                artist_v = "Camera"
                composer_v = ""
                aud_title = f"Audio_Track_{rng.getrandbits(24):06x}"
                sei_tag = f"CAM_ISO{iso_v}_{vid_idx:02d}{var_idx:03d}_{rng.getrandbits(16):04x}"
                profile_label = "原生相机"
            elif family == "jianying":
                title_v = f"JY_{ymd}_{rng.getrandbits(24):06x}"
                album_v = "Jianying_Project"
                genre_v = "Video"
                desc_v = "Created by Jianying"
                artist_v = f"Creator_{rng.getrandbits(24):06x}"
                composer_v = "Jianying"
                aud_title = f"MainAudio_{rng.getrandbits(24):06x}"
                sei_tag = f"JY_Export_{vid_idx:02d}{var_idx:03d}_{rng.getrandbits(24):06x}"
                profile_label = "剪映工程"
            else:
                title_v = f"IMG_{rng.randint(1000, 9999)}"
                album_v = "DCIM"
                genre_v = "MobileVideo"
                desc_v = "Captured on mobile device"
                artist_v = "LiveCapture"
                composer_v = ""
                aud_title = f"Voice_{rng.getrandbits(24):06x}"
                sei_tag = f"DCIM_SDR_{vid_idx:02d}{var_idx:03d}_{rng.getrandbits(24):06x}"
                profile_label = "移动直录"

        bsf_h264 = (
            "filter_units=remove_types=6,"
            "h264_metadata=aud=remove:delete_filler=1:"
            "colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0:"
            f"sei_user_data={sei_uuid}+{sei_tag}"
        )
        return {
            "family": family,
            "profile_label": profile_label,
            "real_camera_gps": bool(real_camera_gps_enabled),
            "camera_make": cam_make,
            "camera_model": cam_model,
            "camera_software": cam_sw,
            "gps_city": gps_city,
            "gps_iso6709": gps_iso6709,
            "nonce": nonce,
            "creation_time": creation_time,
            "title": title_v,
            "album": album_v,
            "genre": genre_v,
            "description": desc_v,
            "artist": artist_v,
            "composer": composer_v,
            "audio_title": aud_title,
            "sei_uuid": sei_uuid,
            "sei_tag": sei_tag,
            "bsf_h264": bsf_h264,
        }

    @staticmethod
    def _meta_flags_from_profile(
        *,
        nonce: str,
        title_meta: str,
        creation_time: str,
        device_profile: dict[str, Any] | None = None,
        include_audio_stream_meta: bool = True,
    ) -> list[str]:
        prof = device_profile or {}
        eff_title = str(prof.get("title") or title_meta)
        flags: list[str] = [
            "-map_metadata", "-1",
            "-map_metadata:s:v", "-1",
            "-map_metadata:s:a", "-1",
            "-map_chapters", "-1",
        ]
        # Real iPhone/Canon footage carries no `comment` atom: never write a tool/batch-identifying tag there.
        if not prof.get("real_camera_gps"):
            flags.extend(["-metadata", f"comment={nonce}"])
        flags.extend([
            "-metadata", f"title={eff_title}",
            "-metadata", f"creation_time={creation_time}",
        ])
        for k_meta in ("album", "genre", "description", "artist", "composer"):
            v_meta = str(prof.get(k_meta) or "").strip()
            if v_meta:
                flags.extend(["-metadata", f"{k_meta}={v_meta}"])
        if prof.get("real_camera_gps"):
            flags.extend(["-fflags", "+bitexact"])
            cam_make = str(prof.get("camera_make") or "Apple").strip()
            cam_model = str(prof.get("camera_model") or "iPhone 16 Pro").strip()
            cam_sw = str(prof.get("camera_software") or "18.2").strip()
            gps_iso = str(prof.get("gps_iso6709") or "+30.2741+120.1551+019.0/").strip()
            flags.extend(
                [
                    "-metadata", f"make={cam_make}",
                    "-metadata", f"model={cam_model}",
                    "-metadata", f"com.apple.quicktime.make={cam_make}",
                    "-metadata", f"com.apple.quicktime.model={cam_model}",
                    "-metadata", f"com.apple.quicktime.software={cam_sw}",
                    "-metadata", f"com.apple.quicktime.creationdate={creation_time}",
                    "-metadata", f"com.apple.quicktime.location.ISO6709={gps_iso}",
                    "-metadata", f"location={gps_iso}",
                    "-metadata", f"location-eng={gps_iso}",
                ]
            )
        aud_t = str(prof.get("audio_title") or "").strip()
        if include_audio_stream_meta and aud_t:
            flags.extend(["-metadata:s:a:0", f"title={aud_t}"])
        return flags

    @staticmethod
    def _build_irregular_keyframes(
        rng: random.Random,
        est_out_dur: float,
        *,
        mode: str,
        strength: str,
    ) -> list[str]:
        """Generate non-uniform I-frame timestamps (`-force_key_frames`) breaking fixed-interval packet index hashes."""
        safe_dur = float(est_out_dur or 0.0)
        if safe_dur < 1.05:
            return []
        if mode == "deep_v3" or strength == "strong":
            step_lo, step_hi = 0.52, 1.16
        else:
            step_lo, step_hi = 0.68, 1.46
        # Scale step cleanly on very long videos (>3 min) so forced keyframe count stays <= 160
        est_count = safe_dur / ((step_lo + step_hi) * 0.5)
        if est_count > 160.0:
            scale_k = est_count / 160.0
            step_lo *= scale_k
            step_hi *= scale_k
        pts_list: list[str] = []
        t_cur = rng.uniform(0.36, min(0.84, safe_dur * 0.42))
        limit_t = safe_dur - 0.16
        while t_cur < limit_t and len(pts_list) < 160:
            pts_list.append(f"{t_cur:.3f}")
            t_cur += rng.uniform(step_lo, step_hi)
        return pts_list

    @staticmethod
    def _finalize_variant_container_and_cover(
        mp4_path: Path,
        *,
        nonce: str,
        title_meta: str,
        creation_time: str,
        brand_tag: str = "",
        embed_cover: bool = True,
        custom_cover_jpg: Path | None = None,
        dur_hint: float = 3.0,
        device_profile: dict[str, Any] | None = None,
        apply_h264_bsf: bool = True,
    ) -> bool:
        """Lossless (`-c copy`, zero re-encode) H.264 SEI scrub/inject + device container stamp + MP4 JPEG `attached_pic`."""
        ext_low = mp4_path.suffix.lower()
        if ext_low not in (".mp4", ".mov") or not mp4_path.is_file():
            return False
        is_mov = ext_low == ".mov"
        tmp_mux = mp4_path.with_name(f".{mp4_path.stem}.{uuid.uuid4().hex[:8]}.mux{ext_low}")
        tmp_cov = mp4_path.with_name(f".{mp4_path.stem}.{uuid.uuid4().hex[:8]}.cov.jpg")
        try:
            use_qt_mdta = bool((device_profile or {}).get("real_camera_gps")) or is_mov
            has_cov = False
            if not use_qt_mdta and custom_cover_jpg is not None and Path(custom_cover_jpg).is_file():
                try:
                    shutil.copy2(str(custom_cover_jpg), str(tmp_cov))
                    has_cov = tmp_cov.is_file() and tmp_cov.stat().st_size > 512
                except Exception:
                    has_cov = False
            if not use_qt_mdta and embed_cover and not has_cov:
                cand_times = (min(0.45, max(0.10, dur_hint * 0.12)), min(0.85, max(0.18, dur_hint * 0.20)), 0.05)
                try:
                    import cv2
                    import numpy as np

                    cap_c = cv2.VideoCapture(str(mp4_path))
                    try:
                        if cap_c.isOpened():
                            best_bgr = None
                            for cand_t in cand_times:
                                cap_c.set(cv2.CAP_PROP_POS_MSEC, cand_t * 1000.0)
                                ok_c, bgr_c = cap_c.read()
                                if ok_c and bgr_c is not None and bgr_c.size > 0:
                                    best_bgr = bgr_c
                                    if float(np.mean(bgr_c)) > 18.0:
                                        break
                            if best_bgr is not None:
                                ok_j, jbuf = cv2.imencode(".jpg", best_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                                if ok_j:
                                    tmp_cov.write_bytes(jbuf.tobytes())
                                    has_cov = tmp_cov.is_file() and tmp_cov.stat().st_size > 512
                    finally:
                        cap_c.release()
                except Exception:
                    has_cov = False
                if not has_cov:
                    for cand_t in cand_times:
                        try:
                            extract_thumbnail(mp4_path, tmp_cov, at_sec=cand_t)
                            if tmp_cov.is_file() and tmp_cov.stat().st_size > 512:
                                has_cov = True
                                break
                        except Exception:
                            continue

            movflags_val = (
                "+faststart+use_metadata_tags"
                if bool((device_profile or {}).get("real_camera_gps"))
                else "+faststart"
            )
            meta_flags: list[str] = [
                *UncutFissionEngine._meta_flags_from_profile(
                    nonce=nonce,
                    title_meta=title_meta,
                    creation_time=creation_time,
                    device_profile=device_profile,
                    include_audio_stream_meta=True,
                ),
                "-movflags", movflags_val,
            ]
            if brand_tag and not is_mov:
                meta_flags.extend(["-brand", brand_tag])

            bsf_val = str((device_profile or {}).get("bsf_h264") or "").strip() if apply_h264_bsf else ""
            bsf_attempts: list[list[str]] = [["-bsf:v:0", bsf_val], []] if bsf_val else [[]]

            for bsf_flags in bsf_attempts:
                tmp_mux.unlink(missing_ok=True)
                try:
                    if has_cov and tmp_cov.is_file():
                        run_ffmpeg(
                            [
                                "-y",
                                "-i", str(mp4_path),
                                "-i", str(tmp_cov),
                                "-map", "0:V:0",
                                "-map", "0:a?",
                                "-map", "1:v:0",
                                "-c:v:0", "copy",
                                *bsf_flags,
                                "-c:a", "copy",
                                "-c:v:1", "mjpeg",
                                "-disposition:v:1", "attached_pic",
                                *meta_flags,
                                str(tmp_mux),
                            ],
                            timeout=90.0,
                        )
                    else:
                        run_ffmpeg(
                            [
                                "-y",
                                "-i", str(mp4_path),
                                "-map", "0:V:0",
                                "-map", "0:a?",
                                "-c:v:0", "copy",
                                *bsf_flags,
                                "-c:a", "copy",
                                *meta_flags,
                                str(tmp_mux),
                            ],
                            timeout=90.0,
                        )
                    if tmp_mux.is_file() and tmp_mux.stat().st_size > 512:
                        os.replace(str(tmp_mux), str(mp4_path))
                        return True
                except Exception:
                    if not bsf_flags:
                        return False
            return False
        except Exception:
            return False
        finally:
            tmp_mux.unlink(missing_ok=True)
            tmp_cov.unlink(missing_ok=True)

    @staticmethod
    def _build_qianchuan_canvas_expr(
        in_label: str,
        out_label: str,
        *,
        hdr_prefix: str,
        raw_w: int,
        raw_h: int,
        canvas_w: int,
        canvas_h: int,
        target_fps_str: str,
        qianchuan_auto_fit: bool,
        qianchuan_fit_mode: str,
        black_box: tuple[int, int, int, int] | None,
        tag_suffix: str = "0",
    ) -> list[str]:
        """Build FFmpeg filter graph stage normalizing `in_label` onto `canvas_w x canvas_h` (with black-bar strip + blur/cover fit)."""
        crop_prefix = ""
        eff_w, eff_h = raw_w, raw_h
        if qianchuan_auto_fit and black_box is not None:
            bx_raw, by_raw, bw_raw, bh_raw = black_box
            bx = max(0, min(max(0, raw_w - 16), (int(bx_raw) // 2) * 2))
            by = max(0, min(max(0, raw_h - 16), (int(by_raw) // 2) * 2))
            bw = max(16, min(max(16, raw_w - bx), (int(bw_raw) // 2) * 2))
            bh = max(16, min(max(16, raw_h - by), (int(bh_raw) // 2) * 2))
            crop_prefix = (
                f"crop='min(iw,{bw})':'min(ih,{bh})':"
                f"'min(max(0,iw-{bw}),{bx})':'min(max(0,ih-{bh}),{by})',"
            )
            eff_w, eff_h = bw, bh

        if not qianchuan_auto_fit:
            return [f"{in_label}{hdr_prefix}scale={canvas_w}:{canvas_h}:flags=bicubic,setsar=1,format=yuv420p{out_label}"]

        eff_ar = eff_w / float(max(1, eff_h))
        target_ar = canvas_w / float(max(1, canvas_h))
        upscale_sharp = ",unsharp=5:5:0.42:5:5:0.0" if min(eff_w, eff_h) < 900 else ""

        if abs(eff_ar - target_ar) <= 0.062 or qianchuan_fit_mode == "cover":
            return [
                f"{in_label}{hdr_prefix}{crop_prefix}"
                f"scale={canvas_w}:{canvas_h}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={canvas_w}:{canvas_h},setsar=1,fps={target_fps_str}{upscale_sharp},format=yuv420p{out_label}"
            ]

        # Landscape / 1:1 / 3:4 -> Aesthetic Gaussian-blurred full-bleed 9:16 backdrop + crisp centered foreground
        bg_l = f"[qbg_{tag_suffix}]"
        fg_l = f"[qfg_{tag_suffix}]"
        bgb_l = f"[qbgb_{tag_suffix}]"
        fgs_l = f"[qfgs_{tag_suffix}]"
        return [
            f"{in_label}{hdr_prefix}{crop_prefix}fps={target_fps_str},format=yuv420p,split=2{bg_l}{fg_l}",
            f"{bg_l}scale={canvas_w}:{canvas_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
            f"crop={canvas_w}:{canvas_h},boxblur=26:4,eq=brightness=-0.035:saturation=0.92{bgb_l}",
            f"{fg_l}scale={canvas_w}:{canvas_h}:force_original_aspect_ratio=decrease:flags=lanczos{upscale_sharp}{fgs_l}",
            f"{bgb_l}{fgs_l}overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p{out_label}",
        ]

    def _process_single_variant(
        self,
        *,
        global_idx: int,
        vid_idx: int,
        var_idx: int,
        src_path: Path,
        donor_path: Path | None,
        out_path: Path,
        mat_id: str,
        radar_item_id: str,
        title: str,
        mode: str,
        strength: str,
        target_platform: str,
        matrix_flags: dict[str, bool],
        variant_seed: int,
        batch_code: str,
        hook_text: str,
        floating_watermark: str,
        ffmpeg_exe: str,
        source_md5: str,
        source_info: dict[str, Any],
        source_sr: int,
        qianchuan_auto_fit: bool = True,
        qianchuan_fit_mode: str = "blur",
        black_box: tuple[int, int, int, int] | None = None,
        planned_stickers: list[dict[str, Any]] | None = None,
        embed_cover: bool = True,
        real_camera_gps_enabled: bool = False,
        custom_cover_jpg: Path | None = None,
        dynamic_breath_enabled: bool = False,
        wave_feather_frame_enabled: bool = False,
        ab_ghost_enabled: bool = False,
        ab_ghost_video_path: Path | None = None,
        ab_ghost_alpha: float = 0.04,
        ab_bgm_track: Path | None = None,
        ab_bgm_duration: float = 0.0,
        ab_bgm_volume: float = 0.10,
        face_shield_enabled: bool = False,
        face_shield_style: str = "avatar",
        face_avatar_id: str = "av_shorthair_cat",
        face_shield_coverage: str = "full",
        ambient_sticker_for_shield: bool = False,
        ambient_frequency: str = "advanced",
        ambient_count: int = 3,
        ambient_selected_ids: list[str] | None = None,
        skip_container_finalize: bool = False,
        orig_src_path: Path | None = None,
        pre_shielded_frames: int = 0,
        pre_shielded_note: str = "",
        stage_cb: Callable[..., None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, Any]:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("任务已由用户手动取消")
        t_var0 = time.time()
        src_resolved = src_path.resolve(strict=True)
        raw_src_w = max(16, (int(source_info.get("width") or 1080) // 2) * 2)
        raw_src_h = max(16, (int(source_info.get("height") or 1920) // 2) * 2)
        use_qc_fit = bool(qianchuan_auto_fit) and (mode != "lossless_scrub")
        src_w = 1080 if use_qc_fit else raw_src_w
        src_h = 1920 if use_qc_fit else raw_src_h
        src_dur = max(0.05, float(source_info.get("duration") or 0.0))
        src_fps = 30.0 if use_qc_fit else max(15.0, min(60.0, float(source_info.get("fps") or 30.0)))
        has_audio = bool(source_info.get("has_audio"))
        synth_compliance_audio = bool(use_qc_fit and not has_audio)
        is_hdr = bool(source_info.get("is_hdr"))

        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = out_path.with_name(f".{out_path.stem}.{uuid.uuid4().hex[:8]}.tmp{out_path.suffix}")
        rng = random.Random(variant_seed)

        # Unique metadata + H.264 SEI bitstream profile per variant so even lossless_scrub 1-to-N yields N distinct bitstreams & MD5s
        # Opaque per-file random token only: no tool prefix, no shared batch code linking sibling variants.
        nonce = uuid.uuid4().hex[:16]
        ts_dt = datetime.now(timezone.utc) - timedelta(seconds=(global_idx * 17 + rng.randint(1, 300)))
        fresh_ts = ts_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        title_meta_val = f"{batch_code}_{vid_idx:02d}_{var_idx:02d}"
        dev_profile = self._build_device_and_sei_profile(
            rng,
            nonce=nonce,
            creation_time=fresh_ts,
            vid_idx=vid_idx,
            var_idx=var_idx,
            real_camera_gps_enabled=bool(real_camera_gps_enabled),
        )
        has_custom_cover = bool(custom_cover_jpg is not None and Path(custom_cover_jpg).is_file())

        temp_pngs: list[Path] = []
        used_donor_str = ""
        telemetry_summary = ""
        try:
            if mode == "lossless_scrub":
                src_codec_low = str(source_info.get("codec") or "").strip().lower()
                can_scrub_h264_sei = src_codec_low in ("h264", "avc", "avc1")
                telemetry_summary = (
                    f"ISO-BMFF moov/udta 追踪簇剥离 · "
                    f"{'H.264裸流SEI剥离+' if can_scrub_h264_sei else ''}{dev_profile['profile_label']}容器指纹 · "
                    f"64-bit 熵源注入 0x{variant_seed & 0xFFFFFFFF:08X} · 0损流重组"
                )
                if stage_cb is not None:
                    stage_cb(f"[容器与码流0损脱敏] {out_path.name} · {telemetry_summary}")
                scrub_meta_flags = self._meta_flags_from_profile(
                    nonce=nonce,
                    title_meta=title_meta_val,
                    creation_time=fresh_ts,
                    device_profile=dev_profile,
                    include_audio_stream_meta=has_audio,
                )
                ls_brand_flags: list[str] = []
                if out_path.suffix.lower() == ".mp4" and target_platform in ("wechat_channels", "all_three"):
                    ls_brand_flags = ["-brand", rng.choice(("mp42", "isom"))]
                bsf_attempts_ls: list[list[str]] = (
                    [["-bsf:v:0", dev_profile["bsf_h264"]], []] if can_scrub_h264_sei else [[]]
                )
                scrub_ok = False
                last_ls_err = ""
                ls_movflags = "+faststart+use_metadata_tags" if dev_profile.get("real_camera_gps") else "+faststart"
                for bsf_ls in bsf_attempts_ls:
                    tmp_out.unlink(missing_ok=True)
                    cmd = [
                        ffmpeg_exe,
                        "-hide_banner",
                        "-nostdin",
                        "-loglevel",
                        "error",
                        "-y",
                        "-i",
                        str(src_resolved),
                        "-map",
                        "0:V:0",
                        "-map",
                        "0:a?",
                        "-c:v:0",
                        "copy",
                        *bsf_ls,
                        "-c:a",
                        "copy",
                        *scrub_meta_flags,
                        *ls_brand_flags,
                        "-movflags",
                        ls_movflags,
                        str(tmp_out),
                    ]
                    proc = subprocess.run(
                        cmd,
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        timeout=240.0,
                        creationflags=CREATE_NO_WINDOW,
                    )
                    if proc.returncode == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 256:
                        scrub_ok = True
                        break
                    last_ls_err = f"exit={proc.returncode}: {(proc.stderr or b'').decode('utf-8', errors='replace').strip()[:320]}"
                if not scrub_ok:
                    raise RuntimeError(f"无损洗码失败 ({last_ls_err})")
            else:
                s_mul = {"light": 0.65, "medium": 1.0, "strong": 1.35}.get(strength, 1.0)
                use_freq = bool(matrix_flags.get("freq_dark_wm", True))
                use_cmos = bool(matrix_flags.get("cmos_sensor", True))
                use_first = bool(matrix_flags.get("first_frame", True)) and (src_dur >= 0.8)
                use_acoustic = bool(matrix_flags.get("acoustic_reshape", True))
                work_sr = 48000 if int(source_sr or 0) == 48000 else 44100

                # Build extra FFmpeg inputs dynamically with exact indices
                input_args: list[str] = ["-i", str(src_resolved)]
                next_in_idx = 1

                def _add_input(*flags_and_path: str) -> int:
                    nonlocal next_in_idx
                    input_args.extend(flags_and_path)
                    idx_ret = next_in_idx
                    next_in_idx += 1
                    return idx_ret

                fc_parts: list[str] = []
                hdr_prefix = SAFE_HDR_TONEMAP_PREFIX if is_hdr else ""

                # Step A: Base video & audio source (handles hook_3s_fission cross-splice or punch-zoom)
                active_audio_label = ""
                hook_dur = min(3.0, max(0.6, round(src_dur * 0.45, 3))) if src_dur < 3.4 else 3.0
                base_timeline_dur = src_dur
                used_donor_str = ""
                banner_idx: int | None = None
                banner_top_y = 0

                if mode == "hook_3s_fission" and donor_path is not None and donor_path.resolve() != src_resolved and src_dur >= 1.4:
                    donor_resolved = donor_path.resolve(strict=True)
                    d_info = probe_media(donor_resolved)
                    d_dur = float(d_info.get("duration") or 0.0)
                    d_has_audio = bool(d_info.get("has_audio"))
                    d_raw_w = max(16, (int(d_info.get("width") or 1080) // 2) * 2)
                    d_raw_h = max(16, (int(d_info.get("height") or 1920) // 2) * 2)
                    if d_dur >= 0.8:
                        intro_d = min(hook_dur, round(d_dur * 0.85, 3))
                        body_start = min(hook_dur, round(src_dur * 0.45, 3)) if src_dur < 3.6 else 3.0
                        base_timeline_dur = max(0.2, intro_d + max(0.0, src_dur - body_start))
                        d_idx = _add_input("-t", f"{intro_d + 0.25:.3f}", "-i", str(donor_resolved))
                        used_donor_str = str(donor_resolved)
                        fps_str = f"{src_fps:.3f}"
                        d_hdr_prefix = SAFE_HDR_TONEMAP_PREFIX if bool(d_info.get("is_hdr")) else ""
                        fc_parts.append(f"[{d_idx}:V:0]trim=0:{intro_d:.3f},setpts=PTS-STARTPTS[vhtrim]")
                        fc_parts.extend(
                            self._build_qianchuan_canvas_expr(
                                "[vhtrim]",
                                "[vhook]",
                                hdr_prefix=d_hdr_prefix,
                                raw_w=d_raw_w,
                                raw_h=d_raw_h,
                                canvas_w=src_w,
                                canvas_h=src_h,
                                target_fps_str=fps_str,
                                qianchuan_auto_fit=use_qc_fit,
                                qianchuan_fit_mode=qianchuan_fit_mode,
                                black_box=None,
                                tag_suffix="hk",
                            )
                        )
                        fc_parts.append(f"[0:V:0]trim=start={body_start:.3f},setpts=PTS-STARTPTS[vbtrim]")
                        fc_parts.extend(
                            self._build_qianchuan_canvas_expr(
                                "[vbtrim]",
                                "[vbody]",
                                hdr_prefix=hdr_prefix,
                                raw_w=raw_src_w,
                                raw_h=raw_src_h,
                                canvas_w=src_w,
                                canvas_h=src_h,
                                target_fps_str=fps_str,
                                qianchuan_auto_fit=use_qc_fit,
                                qianchuan_fit_mode=qianchuan_fit_mode,
                                black_box=black_box,
                                tag_suffix="bd",
                            )
                        )
                        if has_audio:
                            if d_has_audio:
                                fc_parts.append(
                                    f"[{d_idx}:a]atrim=0:{intro_d:.3f},asetpts=PTS-STARTPTS,"
                                    f"aresample={work_sr},aformat=sample_fmts=fltp:sample_rates={work_sr}:channel_layouts=stereo[ahook]"
                                )
                            else:
                                fc_parts.append(
                                    f"anullsrc=r={work_sr}:cl=stereo,atrim=0:{intro_d:.3f},asetpts=PTS-STARTPTS,"
                                    f"aformat=sample_fmts=fltp:sample_rates={work_sr}:channel_layouts=stereo[ahook]"
                                )
                            fc_parts.append(
                                f"[0:a:0]atrim=start={body_start:.3f},asetpts=PTS-STARTPTS,"
                                f"aresample={work_sr},aformat=sample_fmts=fltp:sample_rates={work_sr}:channel_layouts=stereo[abody]"
                            )
                            fc_parts.append("[vhook][ahook][vbody][abody]concat=n=2:v=1:a=1[vsrc][asrc]")
                            active_audio_label = "[asrc]"
                        else:
                            fc_parts.append("[vhook][vbody]concat=n=2:v=1:a=0[vsrc]")
                        cur_v = "[vsrc]"
                    else:
                        donor_path = None
                else:
                    donor_path = None

                if donor_path is None:
                    fps_base_str = f"{src_fps:.3f}"
                    if mode == "hook_3s_fission":
                        # Dynamic first-3s zoom punch + crisp PIL transparent hook banner
                        p_zoom = 1.036 + rng.uniform(0.008, 0.028)
                        pw = max(src_w + 4, (int(round(src_w * p_zoom)) // 2) * 2)
                        ph = max(src_h + 4, (int(round(src_h * p_zoom)) // 2) * 2)
                        px = rng.randint(0, max(0, pw - src_w))
                        py = rng.randint(0, max(0, ph - src_h))
                        fc_parts.extend(
                            self._build_qianchuan_canvas_expr(
                                "[0:V:0]",
                                "[vqc0]",
                                hdr_prefix=hdr_prefix,
                                raw_w=raw_src_w,
                                raw_h=raw_src_h,
                                canvas_w=src_w,
                                canvas_h=src_h,
                                target_fps_str=fps_base_str,
                                qianchuan_auto_fit=use_qc_fit,
                                qianchuan_fit_mode=qianchuan_fit_mode,
                                black_box=black_box,
                                tag_suffix="h0",
                            )
                        )
                        if src_dur > (hook_dur + 0.25):
                            fc_parts.append("[vqc0]split=2[vh0][vb0]")
                            fc_parts.append(
                                f"[vh0]trim=0:{hook_dur:.3f},setpts=PTS-STARTPTS,"
                                f"scale={pw}:{ph}:flags=bicubic,crop={src_w}:{src_h}:{px}:{py},setsar=1,"
                                f"eq=contrast=1.025:saturation=1.030[vh1]"
                            )
                            fc_parts.append(f"[vb0]trim=start={hook_dur:.3f},setpts=PTS-STARTPTS,setsar=1[vb1]")
                            fc_parts.append("[vh1][vb1]concat=n=2:v=1:a=0[vsrc]")
                        else:
                            fc_parts.append(
                                f"[vqc0]scale={pw}:{ph}:flags=bicubic,crop={src_w}:{src_h}:{px}:{py},"
                                f"setsar=1,format=yuv420p,eq=contrast=1.025:saturation=1.030[vsrc]"
                            )
                        cur_v = "[vsrc]"
                    else:
                        fc_parts.extend(
                            self._build_qianchuan_canvas_expr(
                                "[0:V:0]",
                                "[vsrc]",
                                hdr_prefix=hdr_prefix,
                                raw_w=raw_src_w,
                                raw_h=raw_src_h,
                                canvas_w=src_w,
                                canvas_h=src_h,
                                target_fps_str=fps_base_str,
                                qianchuan_auto_fit=use_qc_fit,
                                qianchuan_fit_mode=qianchuan_fit_mode,
                                black_box=black_box,
                                tag_suffix="main",
                            )
                        )
                        cur_v = "[vsrc]"

                if mode == "hook_3s_fission" and hook_text.strip():
                    fd, b_raw = tempfile.mkstemp(prefix=".hook-banner-", suffix=".png", dir=str(out_path.parent))
                    os.close(fd)
                    b_png = Path(b_raw)
                    temp_pngs.append(b_png)
                    _, banner_top_y = _render_hook_banner_png(hook_text.strip(), b_png, src_w, src_h, var_idx)
                    banner_idx = _add_input("-i", str(b_png))

                # Step B: Build 4-Matrix video filter chain
                v_filters: list[str] = []
                tel_parts: list[str] = [f"熵源0x{variant_seed & 0xFFFFFFFF:08X}"]
                if use_qc_fit:
                    fit_notes: list[str] = ["1080×1920@30fps"]
                    if black_box is not None:
                        fit_notes.append(f"切黑边 / {black_box[2]}×{black_box[3]}")
                    if (raw_src_w, raw_src_h) != (1080, 1920):
                        fit_notes.append("模糊托底转竖" if abs((raw_src_w / max(1, raw_src_h)) - 0.5625) > 0.062 and qianchuan_fit_mode != "cover" else "高清满幅标准化")
                    if synth_compliance_audio:
                        fit_notes.append("补千川静音底噪")
                    tel_parts.append(f"千川画幅自适应({'/'.join(fit_notes)})")
                c1_s = 0
                down_w, down_h = src_w, src_h
                sharp_la = 0.0
                zoom = 1.0
                rad = 0.0
                x_off, y_off = 0, 0
                t_sample = 0.0
                gop_len = 0
                lowpass_hz = 0
                shifted_sr = work_sr
                breath_dyn_expr = ""
                breath_safe_static_expr = ""

                # Matrix 1: freq_dark_wm (频域暗水印剥离 — fused fast 2-stage sub-pixel resample + chroma micro-perturbation)
                if use_freq:
                    c1_s = 1 if (mode == "gentle" or strength == "light") else rng.choice((1, 2))
                    down_ratio = (
                        rng.uniform(0.976, 0.988)
                        if mode == "gentle"
                        else rng.uniform(0.964, 0.980)
                    )
                    down_w = max(16, (int(round(src_w * down_ratio)) // 2) * 2)
                    down_h = max(16, (int(round(src_h * down_ratio)) // 2) * 2)
                    sharp_la = rng.uniform(0.32, 0.50)
                    v_filters.append(
                        f"crop=iw-2:ih-2:1:1,"
                        f"scale={down_w}:{down_h}:flags=fast_bilinear,"
                        f"noise=c1s={c1_s}:c1f=t,"
                        f"unsharp=3:3:{sharp_la:.2f}:3:3:0.0"
                    )
                    if not use_cmos and not dynamic_breath_enabled:
                        v_filters.append(f"scale={src_w}:{src_h}:flags=bicubic")
                    tel_parts.append(f"DCT频域暗水印粉碎(CbCr色度时域微扰σ={c1_s}.0·双采样{down_w}×{down_h}·高频锐化λ={sharp_la:.2f})")

                # Matrix 2: cmos_sensor (CMOS 光感与空间微移重构 / 动态连续微呼吸推拉变焦 — rotation BEFORE zoom-crop so zero black corners)
                if use_cmos or dynamic_breath_enabled:
                    if mode == "gentle":
                        z_lo, z_hi = 1.010, 1.018
                    elif mode == "enhanced":
                        z_lo, z_hi = 1.014, 1.024
                    else:
                        z_lo, z_hi = 1.018, 1.032
                    # WeChat Channels server re-encodes at ~2.2Mbps H.264; enforce >=1.8% geometric zoom/pan survival
                    if target_platform in ("wechat_channels", "all_three"):
                        z_lo = max(z_lo, 1.018)
                        z_hi = max(z_hi, 1.028)
                    zoom = min(1.038, max(1.010, 1.0 + ((rng.uniform(z_lo, z_hi) - 1.0) * s_mul)))
                    if dynamic_breath_enabled:
                        zoom = max(zoom, 1.028)
                    zw = max(src_w + 4, (int(round(src_w * zoom)) // 2) * 2)
                    zh = max(src_h + 4, (int(round(src_h * zoom)) // 2) * 2)
                    eff_zoom = min(zw / float(src_w), zh / float(src_h))

                    contrast = rng.uniform(0.992, 1.022)
                    brightness = rng.uniform(-0.007, 0.007)
                    saturation = rng.uniform(0.988, 1.028)
                    gamma = rng.uniform(0.990, 1.014)
                    rm = rng.uniform(-0.015, 0.015) * min(1.2, s_mul)
                    gm = rng.uniform(-0.012, 0.012) * min(1.2, s_mul)
                    bm = rng.uniform(-0.015, 0.015) * min(1.2, s_mul)
                    alls = 1 if (mode == "gentle" or strength == "light") else (3 if strength == "strong" else 2)

                    cmos_head: list[str] = []
                    if use_cmos:
                        # Apply colorbalance + eq on aligned full frame BEFORE rotate + zoom-crop so zero edge artifacts survive
                        cmos_head.extend(
                            [
                                f"colorbalance=rm={rm:.4f}:gm={gm:.4f}:bm={bm:.4f}",
                                "format=yuv420p",
                                (
                                    f"eq=contrast={contrast:.4f}:brightness={brightness:.4f}:"
                                    f"saturation={saturation:.4f}:gamma={gamma:.4f}"
                                ),
                            ]
                        )

                    rad = 0.0
                    if use_cmos and mode in ("enhanced", "deep_v3", "hook_3s_fission"):
                        aspect_max = max(src_w / float(src_h), src_h / float(src_w))
                        max_safe_rad = max(0.0, (eff_zoom - 1.008) / (2.35 * aspect_max))
                        if max_safe_rad >= 0.0012:
                            rad = rng.choice((-1.0, 1.0)) * rng.uniform(0.0010, min(0.0040, max_safe_rad))
                            cmos_head.append(f"rotate={rad:.5f}:ow=iw:oh=ih:c=black:bilinear=1")

                    v_filters.extend(cmos_head)
                    if dynamic_breath_enabled:
                        # Constant-dimension overscaled canvas + dual-harmonic Lissajous viewport drift:
                        # avoids per-frame `scale=eval=frame` swscale buffer reallocation crashes (`0xC0000005` on Windows)
                        # while delivering continuous organic micro-breathing motion across every frame.
                        b_base = round(max(zoom, 1.030) + 0.006, 4)
                        b_amp = round(rng.uniform(0.006, 0.010), 4)
                        b_per = round(rng.uniform(3.4, 5.6), 2)
                        b_phase = round(rng.uniform(0.0, 6.28), 2)
                        b_phase2 = round(rng.uniform(0.0, 6.28), 2)
                        px_per = round(rng.uniform(4.1, 6.8), 2)
                        py_per = round(rng.uniform(4.5, 7.2), 2)
                        intrude_b = int(math.ceil(max(src_w, src_h) * abs(math.sin(rad)) * 0.55)) + 2 if rad != 0.0 else 2
                        zw_b_safe = max(src_w + intrude_b * 2 + 20, (int(round(src_w * (b_base + b_amp))) // 2) * 2)
                        zh_b_safe = max(src_h + intrude_b * 2 + 28, (int(round(src_h * (b_base + b_amp))) // 2) * 2)
                        avail_mx = max(4, (zw_b_safe - src_w) // 2 - intrude_b)
                        avail_my = max(6, (zh_b_safe - src_h) // 2 - intrude_b)
                        pan_ax = max(2, min(10, int(avail_mx * 0.62)))
                        pan_ay = max(3, min(14, int(avail_my * 0.62)))
                        pan_ax2 = max(1, min(5, max(1, avail_mx - pan_ax)))
                        pan_ay2 = max(1, min(7, max(1, avail_my - pan_ay)))
                        breath_dyn_expr = (
                            f"scale={zw_b_safe}:{zh_b_safe}:flags=bicubic,"
                            f"crop={src_w}:{src_h}:"
                            f"'(iw-{src_w})/2+{pan_ax}*sin(2*PI*t/{px_per:.2f}+{b_phase:.2f})+{pan_ax2}*sin(2*PI*t/{b_per:.2f}+{b_phase2:.2f})':"
                            f"'(ih-{src_h})/2+{pan_ay}*cos(2*PI*t/{py_per:.2f}+{b_phase:.2f})+{pan_ay2}*cos(2*PI*t/{b_per:.2f}+{b_phase2:.2f})',"
                            f"format=yuv420p,setsar=1"
                        )
                        breath_safe_static_expr = breath_dyn_expr
                        v_filters.append(breath_dyn_expr)
                        if use_cmos:
                            v_filters.append(f"noise=c0s={min(2, alls)}:c0f=t")
                        tel_parts.append(f"动态连续微呼吸推拉({b_base:.3f}±{b_amp:.3f}x·周期{b_per:.1f}s·双频漂移±{pan_ax + pan_ax2},{pan_ay + pan_ay2}px)")
                    else:
                        # Compute corner-intrusion-safe even pan offset inside zoomed frame
                        intrude_x = int(math.ceil(src_h * abs(math.sin(rad)) * eff_zoom * 0.5)) + 2 if rad != 0.0 else 2
                        intrude_y = int(math.ceil(src_w * abs(math.sin(rad)) * eff_zoom * 0.5)) + 2 if rad != 0.0 else 2
                        cx = (zw - src_w) // 2
                        cy = (zh - src_h) // 2
                        pan_rx = max(0, cx - intrude_x)
                        pan_ry = max(0, cy - intrude_y)
                        raw_x = cx + (rng.randint(-pan_rx, pan_rx) if pan_rx > 0 else 0)
                        raw_y = cy + (rng.randint(-pan_ry, pan_ry) if pan_ry > 0 else 0)
                        x_off = max(0, min(zw - src_w, (raw_x // 2) * 2))
                        y_off = max(0, min(zh - src_h, (raw_y // 2) * 2))
                        v_filters.append(f"scale={zw}:{zh}:flags=bicubic,crop={src_w}:{src_h}:{x_off}:{y_off}")
                        v_filters.append(f"noise=c0s={min(2, alls)}:c0f=t")
                        tel_parts.append(f"CMOS-PRNU光感擦除(呼吸变焦{zoom:.4f}x·仿射微旋{rad:+.5f}rad·空间位移Δ{x_off},{y_off}px)")

                # Matrix 4: acoustic_reshape (声学指纹重塑 + L/R亚毫秒去相关 + -34dB环境空气底噪 + 毫秒级音画同步锁死)
                tempo = 1.0
                af_chain = ""
                lr_diff_ms = 0.0
                d_l_ms = 0.0
                d_r_ms = 0.0
                ec_l_ms = 11.4
                ec_r_ms = 12.6
                ec_l_w = 0.025
                ec_r_w = 0.024
                air_seed = 0
                air_hp = 105
                air_lp = 2350
                air_amp = 0.017
                air_weight = 0.035
                if use_acoustic:
                    t_delta = (
                        rng.uniform(0.008, 0.016)
                        if mode == "gentle"
                        else (
                            rng.uniform(0.016, 0.032)
                            if (mode == "deep_v3" and target_platform in ("douyin", "all_three"))
                            else rng.uniform(0.014, 0.030)
                        )
                    ) * s_mul
                    # Qianchuan First-Release verified rule: enforce positive speed-up (>1.016x) to avoid <1.0x slow-down duplicated frames
                    t_sign = (
                        1.0
                        if (mode == "deep_v3" and target_platform in ("douyin", "all_three"))
                        else rng.choice((-1.0, 1.0))
                    )
                    tempo = min(1.055, max(0.948, 1.0 + t_sign * t_delta))
                    v_filters.append(f"setpts=PTS/{tempo:.6f}")

                    if has_audio:
                        p_sign = rng.choice((-1.0, 1.0))
                        pitch_factor = 1.0 + p_sign * rng.uniform(0.004, 0.012) * min(1.2, s_mul)
                        shifted_sr = max(8000, int(round(work_sr * pitch_factor)))
                        actual_pitch = shifted_sr / float(work_sr)
                        # Compensate atempo by actual_pitch so net audio speed == video tempo to the sub-ms!
                        eff_atempo = min(1.95, max(0.55, tempo / actual_pitch))
                        g1 = rng.uniform(-1.3, 1.5) * min(1.25, s_mul)
                        g2 = rng.uniform(-1.4, 1.6) * min(1.25, s_mul)
                        vol_trim_db = (
                            rng.uniform(-0.38, 0.38)
                            if target_platform in ("kuaishou", "all_three")
                            else rng.uniform(-0.18, 0.18)
                        )
                        lowpass_hz = 16200 if target_platform in ("douyin", "all_three") else 16800
                        # Sub-ms L/R stereo decorrelation: keep |dL - dR| in 0.06..0.13ms so mono phone downmix first notch >= 3.85kHz (zero vocal hollowing)
                        d_base_ms = rng.uniform(0.04, 0.11)
                        lr_diff_ms = rng.uniform(0.06, 0.13)
                        if rng.random() < 0.5:
                            d_l_ms, d_r_ms = d_base_ms + lr_diff_ms, d_base_ms
                        else:
                            d_l_ms, d_r_ms = d_base_ms, d_base_ms + lr_diff_ms
                        ec_l_ms = rng.uniform(10.6, 13.4)
                        ec_r_ms = rng.uniform(11.3, 14.2)
                        ec_l_w = rng.uniform(0.020, 0.032)
                        ec_r_w = rng.uniform(0.019, 0.031)
                        air_seed = rng.randint(10000, 2147483000)
                        air_hp = rng.randint(85, 135)
                        air_lp = rng.randint(1850, 2850)
                        air_amp = rng.uniform(0.014, 0.021)
                        air_weight = rng.uniform(0.030, 0.043)
                        af_chain = (
                            f"aresample={work_sr},"
                            f"asetrate={shifted_sr},"
                            f"aresample={work_sr},"
                            f"highpass=f=42,"
                            f"lowpass=f={lowpass_hz},"
                            f"equalizer=f=260:t=q:w=1:g={g1:.2f},"
                            f"equalizer=f=3600:t=q:w=1.2:g={g2:.2f},"
                            f"volume={vol_trim_db:.2f}dB,"
                            f"atempo={eff_atempo:.6f}"
                        )

                if v_filters:
                    fc_parts.append(f"{cur_v}{','.join(v_filters)}[vmat]")
                    cur_v = "[vmat]"

                est_out_dur = max(0.2, base_timeline_dur / max(0.5, tempo))

                # Matrix 3: first_frame (首帧去重替换 — duration >= 0.8s, skip when donor intro or external custom poster is used)
                if use_first and donor_path is None and not has_custom_cover:
                    if mode == "deep_v3" and target_platform in ("douyin", "all_three") and src_dur >= 2.8:
                        t_lo = min(0.52, src_dur * 0.22)
                        t_hi = min(1.28, src_dur * 0.45)
                    else:
                        t_hi = min(0.75, src_dur * 0.35)
                        t_lo = min(0.18, t_hi * 0.55)
                    span = max(0.01, t_hi - t_lo)
                    slot = ((var_idx - 1) * 0.37 + rng.uniform(0.08, 0.35)) % 1.0
                    t_sample = t_lo + span * slot
                    cov_idx = _add_input("-ss", f"{t_sample:.3f}", "-i", str(src_resolved))
                    # Normalize replacement cover frame onto exact `src_w x src_h` canvas + 1.5% safe zoom-crop
                    czw = max(src_w + 4, (int(round(src_w * 1.016)) // 2) * 2)
                    czh = max(src_h + 4, (int(round(src_h * 1.016)) // 2) * 2)
                    fc_parts.append(f"[{cov_idx}:V:0]trim=end_frame=1,setpts=PTS-STARTPTS[covraw]")
                    fc_parts.extend(
                        self._build_qianchuan_canvas_expr(
                            "[covraw]",
                            "[covqc]",
                            hdr_prefix=hdr_prefix,
                            raw_w=raw_src_w,
                            raw_h=raw_src_h,
                            canvas_w=src_w,
                            canvas_h=src_h,
                            target_fps_str=f"{src_fps:.3f}",
                            qianchuan_auto_fit=use_qc_fit,
                            qianchuan_fit_mode=qianchuan_fit_mode,
                            black_box=black_box,
                            tag_suffix="cov",
                        )
                    )
                    fc_parts.append(
                        f"[covqc]scale={czw}:{czh}:flags=bicubic,crop={src_w}:{src_h}:{(czw - src_w)//2}:{(czh - src_h)//2},"
                        f"setsar=1,format=yuv420p[cov]"
                    )
                    fc_parts.append(
                        f"{cur_v}[cov]overlay=x=0:y=0:eof_action=pass:repeatlast=0:enable='eq(n,0)'[vff]"
                    )
                    cur_v = "[vff]"
                    tel_parts.append(f"0.033s首帧感知哈希微替换(锚点t={t_sample:.3f}s)")

                # Feature 3B: Optional Wave-Feather Floating Frame (波浪柔边悬浮画框)
                if wave_feather_frame_enabled:
                    fg_w = max(64, (int(round(src_w * 0.948)) // 2) * 2)
                    fg_h = max(64, (int(round(src_h * 0.948)) // 2) * 2)
                    mw = max(48, fg_w // 8)
                    mh = max(48, fg_h // 8)
                    bx = max(3.5, round(mw * 0.055, 2))
                    by = max(4.5, round(mh * 0.045, 2))
                    wx = max(1.1, round(mw * 0.016, 2))
                    wy = max(1.3, round(mh * 0.013, 2))
                    w_ph = round(rng.uniform(0.0, 6.20), 2)
                    mask_dur = est_out_dur + 1.2
                    bg_w = src_w + 24
                    bg_h = src_h + 32
                    geq_lum = (
                        f"clip(255*min("
                        f"min(X-{wx}*sin(Y*0.18+T*2.6+{w_ph})\\,W-1-X-{wx}*cos(Y*0.17-T*2.4+{w_ph}))/{bx}\\,"
                        f"min(Y-{wy}*cos(X*0.19+T*2.3+{w_ph})\\,H-1-Y-{wy}*sin(X*0.18-T*2.5+{w_ph}))/{by}"
                        f")\\,0\\,255)"
                    )
                    fc_parts.extend(
                        [
                            f"{cur_v}split=2[wf_bgin][wf_fgin]",
                            (
                                f"[wf_bgin]scale={bg_w}:{bg_h}:flags=fast_bilinear,"
                                f"crop={src_w}:{src_h}:'(iw-{src_w})/2+6*sin(t*1.15+{w_ph})':'(ih-{src_h})/2+8*cos(t*0.95+{w_ph})',"
                                f"boxblur=24:2,eq=brightness=-0.038:saturation=1.05,format=yuv420p[wf_bg]"
                            ),
                            f"[wf_fgin]scale={fg_w}:{fg_h}:flags=bicubic,format=yuv420p[wf_fg]",
                            (
                                f"color=c=black:s={mw}x{mh}:r=15:d={mask_dur:.3f},format=gray,"
                                f"geq=lum='{geq_lum}',"
                                f"scale={fg_w}:{fg_h}:flags=bilinear,fps={src_fps:.3f},format=gray[wf_mask]"
                            ),
                            "[wf_fg][wf_mask]alphamerge[wf_fga]",
                            "[wf_bg][wf_fga]overlay=(W-w)/2:(H-h)/2:shortest=1:format=auto,setsar=1,format=yuv420p[vwave]",
                        ]
                    )
                    cur_v = "[vwave]"
                    tel_parts.append(f"波浪柔边悬浮画框({fg_w}×{fg_h})")

                # Feature 4A: Optional AB Safe Ghost Carrier Layer (2%~10% built-in bokeh texture or user B-video folder)
                if ab_ghost_enabled:
                    eff_ghost_a = min(0.12, max(0.015, float(ab_ghost_alpha or 0.04)))
                    if ab_ghost_video_path is not None and Path(ab_ghost_video_path).is_file():
                        abv_p = Path(ab_ghost_video_path).resolve()
                        abv_idx = _add_input("-stream_loop", "-1", "-t", f"{est_out_dur + 0.6:.3f}", "-i", str(abv_p))
                        fc_parts.extend(
                            [
                                (
                                    f"[{abv_idx}:V:0]scale={src_w}:{src_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                                    f"crop={src_w}:{src_h},fps={src_fps:.3f},format=yuva420p,"
                                    f"colorchannelmixer=aa={eff_ghost_a:.4f}[vghost]"
                                ),
                                f"{cur_v}[vghost]overlay=0:0:shortest=1:eof_action=pass:format=auto,format=yuv420p[vab]",
                            ]
                        )
                        cur_v = "[vab]"
                        tel_parts.append(f"AB实拍暗纹层({abv_p.stem[:10]}·α={int(round(eff_ghost_a * 100))}%)")
                    else:
                        gh_fps = min(30, max(15, int(round(src_fps))))
                        gh_h0 = rng.randint(0, 359)
                        gh_hspd = round(rng.uniform(22.0, 48.0), 2)
                        gh_flips = (",hflip" if rng.random() < 0.5 else "") + (",vflip" if rng.random() < 0.5 else "")
                        fc_parts.extend(
                            [
                                (
                                    f"testsrc2=s=270x480:r={gh_fps}:d={est_out_dur + 0.6:.3f},"
                                    f"boxblur=26:3{gh_flips},hue=h='{gh_h0}+{gh_hspd}*t',"
                                    f"scale={src_w}:{src_h}:flags=fast_bilinear,fps={src_fps:.3f},"
                                    f"format=yuva420p,colorchannelmixer=aa={eff_ghost_a:.4f}[vghost]"
                                ),
                                f"{cur_v}[vghost]overlay=0:0:shortest=1:format=auto,format=yuv420p[vab]",
                            ]
                        )
                        cur_v = "[vab]"
                        tel_parts.append(f"AB内置柔焦光斑暗纹(α={int(round(eff_ghost_a * 100))}%)")

                # Optional Hook Banner PNG overlay (0 ~ hook_dur)
                if banner_idx is not None:
                    b_dur = round(hook_dur / max(0.5, tempo), 3)
                    fc_parts.append(
                        f"{cur_v}[{banner_idx}:v]overlay=x=0:y={banner_top_y}:format=auto:"
                        f"enable='between(t,0,{b_dur:.3f})'[vhb]"
                    )
                    cur_v = "[vhb]"

                # Optional Floating Watermark PNG overlay
                wm_clean = str(floating_watermark or "").strip()
                if wm_clean:
                    fd, wm_raw = tempfile.mkstemp(prefix=".uf-wm-", suffix=".png", dir=str(out_path.parent))
                    os.close(fd)
                    wm_png = Path(wm_raw)
                    temp_pngs.append(wm_png)
                    _render_floating_watermark_png(wm_clean, wm_png, src_w)
                    wm_idx = _add_input("-i", str(wm_png))
                    fc_parts.append(
                        f"{cur_v}[{wm_idx}:v]overlay="
                        f"x='W-w-28-10*sin(t*0.42)':y='H*0.13+8*cos(t*0.33)':format=auto[vwm]"
                    )
                    cur_v = "[vwm]"

                # Single-pass Smart-Corner Ambient Sticker overlays (zero second FFmpeg re-encode!)
                applied_inline_stickers = 0
                if planned_stickers:
                    scale_x = src_w / float(max(1, int(planned_stickers[0].get("ref_w") or src_w)))
                    scale_y = src_h / float(max(1, int(planned_stickers[0].get("ref_h") or src_h)))
                    for s_i, st_item in enumerate(planned_stickers, start=1):
                        st_p = Path(str(st_item.get("path") or ""))
                        if not st_p.is_file():
                            continue
                        st_in_idx = _add_input("-i", str(st_p))
                        sw_px = max(24, (int(round(int(st_item["w"]) * scale_x)) // 2) * 2)
                        sh_px = max(24, (int(round(int(st_item["h"]) * scale_y)) // 2) * 2)
                        sx_px = max(0, min(src_w - sw_px, int(round(int(st_item["x"]) * scale_x))))
                        sy_px = max(0, min(src_h - sh_px, int(round(int(st_item["y"]) * scale_y))))
                        st_s = round(float(st_item["start"]) / max(0.5, tempo), 3)
                        st_e = round(float(st_item["end"]) / max(0.5, tempo), 3)
                        st_lbl = f"[st_in_{s_i}]"
                        nxt_v = f"[vst_{s_i}]"
                        fc_parts.append(f"[{st_in_idx}:v]scale={sw_px}:{sh_px}:flags=lanczos,format=rgba{st_lbl}")
                        fc_parts.append(
                            f"{cur_v}{st_lbl}overlay=x={sx_px}:y={sy_px}:"
                            f"enable='between(t,{st_s:.3f},{st_e:.3f})':format=auto{nxt_v}"
                        )
                        cur_v = nxt_v
                        applied_inline_stickers += 1
                    if applied_inline_stickers:
                        tel_parts.append(f"单通道智能避脸贴纸({applied_inline_stickers}枚)")

                # Feature 2: Optional External Custom Poster burned onto Frame 0 (`eq(n,0)`)
                if has_custom_cover and custom_cover_jpg is not None:
                    cc_idx = _add_input("-i", str(custom_cover_jpg))
                    cc_b = rng.uniform(-0.004, 0.004)
                    fc_parts.append(
                        f"[{cc_idx}:v]scale={src_w}:{src_h}:flags=lanczos,eq=brightness={cc_b:.4f},setsar=1,format=yuv420p[ccov]"
                    )
                    fc_parts.append(
                        f"{cur_v}[ccov]overlay=x=0:y=0:eof_action=pass:repeatlast=0:enable='eq(n,0)'[vccov]"
                    )
                    cur_v = "[vccov]"
                    tel_parts.append("自定义海报压入第0帧+封面流")

                fc_parts.append(f"{cur_v}setsar=1,format=yuv420p[vout]")

                # Audio branch inside filter_complex when cross-spliced, acoustic reshaped, AB BGM mixed, or silent Qianchuan compliance floor
                map_audio_label = ""
                has_ab_bgm = bool(ab_bgm_track is not None and Path(ab_bgm_track).is_file())
                eff_ab_bgm_vol = min(0.45, max(0.02, float(ab_bgm_volume or 0.10)))
                out_has_audio = has_audio or synth_compliance_audio or has_ab_bgm
                ab_bgm_lbl = ""
                if has_ab_bgm and ab_bgm_track is not None:
                    ab_sr = work_sr if has_audio else 44100
                    t_dur_bgm = float(ab_bgm_duration or 0.0)
                    if t_dur_bgm > (est_out_dur + 2.0):
                        max_ss = min(165.0, max(0.5, t_dur_bgm - est_out_dur - 1.2))
                        bgm_ss = round(rng.uniform(0.0, max_ss), 2)
                        ab_a_idx = _add_input(
                            "-ss",
                            f"{bgm_ss:.2f}",
                            "-t",
                            f"{est_out_dur + 0.8:.3f}",
                            "-i",
                            str(ab_bgm_track),
                        )
                    else:
                        bgm_ss = 0.0
                        ab_a_idx = _add_input(
                            "-stream_loop",
                            "-1",
                            "-t",
                            f"{est_out_dur + 0.8:.3f}",
                            "-i",
                            str(ab_bgm_track),
                        )
                    fc_parts.append(
                        f"[{ab_a_idx}:a]atrim=0:{est_out_dur + 0.35:.3f},asetpts=PTS-STARTPTS,"
                        f"aresample={ab_sr},volume={eff_ab_bgm_vol:.4f},"
                        f"aformat=sample_fmts=fltp:sample_rates={ab_sr}:channel_layouts=stereo[a_abbgm]"
                    )
                    ab_bgm_lbl = "[a_abbgm]"
                    tel_parts.append(f"AB轻音乐池混音({Path(ab_bgm_track).stem[:12]}@{bgm_ss:.0f}s·{int(round(eff_ab_bgm_vol * 100))}%)")

                if has_audio:
                    if af_chain:
                        in_aud_lbl = active_audio_label if active_audio_label else "[0:a:0]"
                        air_dur = est_out_dur + 0.35
                        if ab_bgm_lbl:
                            mix_expr = (
                                f"[a_st][a_air]{ab_bgm_lbl}amix=inputs=3:duration=first:dropout_transition=0:"
                                f"weights='1 {air_weight:.4f} 1':normalize=0,"
                            )
                        else:
                            mix_expr = (
                                f"[a_st][a_air]amix=inputs=2:duration=first:dropout_transition=0:"
                                f"weights='1 {air_weight:.4f}':normalize=0,"
                            )
                        fc_parts.append(
                            f"{in_aud_lbl}{af_chain},"
                            f"aformat=sample_fmts=fltp:sample_rates={work_sr}:channel_layouts=stereo,"
                            f"channelsplit=channel_layout=stereo[aL_s][aR_s];"
                            f"[aL_s]adelay={d_l_ms:.3f},aecho=1.0:0.99:{ec_l_ms:.1f}:{ec_l_w:.4f}[aL_d];"
                            f"[aR_s]adelay={d_r_ms:.3f},aecho=1.0:0.99:{ec_r_ms:.1f}:{ec_r_w:.4f}[aR_d];"
                            f"[aL_d][aR_d]join=inputs=2:channel_layout=stereo[a_st];"
                            f"anoisesrc=color=pink:r={work_sr}:a={air_amp:.5f}:d={air_dur:.3f}:seed={air_seed},"
                            f"highpass=f={air_hp},lowpass=f={air_lp},"
                            f"aformat=sample_fmts=fltp:sample_rates={work_sr}:channel_layouts=stereo[a_air];"
                            f"{mix_expr}"
                            f"alimiter=limit=0.985:level=false,"
                            f"atrim=0:{est_out_dur:.4f},asetpts=PTS-STARTPTS,"
                            f"aformat=sample_fmts=fltp:sample_rates={work_sr}:channel_layouts=stereo[aout]"
                        )
                        map_audio_label = "[aout]"
                    elif ab_bgm_lbl:
                        in_aud_lbl = active_audio_label if active_audio_label else "[0:a:0]"
                        fc_parts.append(
                            f"{in_aud_lbl}aresample={work_sr},"
                            f"aformat=sample_fmts=fltp:sample_rates={work_sr}:channel_layouts=stereo[a_orig];"
                            f"[a_orig]{ab_bgm_lbl}amix=inputs=2:duration=first:dropout_transition=0:"
                            f"weights='1 1':normalize=0,"
                            f"alimiter=limit=0.985:level=false,"
                            f"atrim=0:{est_out_dur:.4f},asetpts=PTS-STARTPTS,"
                            f"aformat=sample_fmts=fltp:sample_rates={work_sr}:channel_layouts=stereo[aout]"
                        )
                        map_audio_label = "[aout]"
                    elif active_audio_label:
                        map_audio_label = active_audio_label
                    else:
                        map_audio_label = "0:a:0"
                elif ab_bgm_lbl:
                    fc_parts.append(
                        f"anoisesrc=color=pink:r=44100:a=0.018:d={est_out_dur:.3f},highpass=f=80,lowpass=f=1400,"
                        f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aroom_ab];"
                        f"{ab_bgm_lbl}[aroom_ab]amix=inputs=2:duration=first:normalize=0,"
                        f"atrim=0:{est_out_dur:.4f},asetpts=PTS-STARTPTS,"
                        f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
                    )
                    map_audio_label = "[aout]"
                elif synth_compliance_audio:
                    bgm_cand = ASSETS / "music" / "温馨居家分享_02.mp3"
                    if bgm_cand.is_file():
                        bgm_in_idx = _add_input("-stream_loop", "-1", "-t", f"{est_out_dur + 0.5:.3f}", "-i", str(bgm_cand))
                        fc_parts.append(
                            f"[{bgm_in_idx}:a]atrim=0:{est_out_dur:.3f},asetpts=PTS-STARTPTS,aresample=44100,"
                            f"volume=0.26,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[abgm_s];"
                            f"anoisesrc=color=pink:r=44100:a=0.022:d={est_out_dur:.3f},highpass=f=80,lowpass=f=1400,"
                            f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aroom_s];"
                            f"[abgm_s][aroom_s]amix=inputs=2:duration=first:normalize=0,"
                            f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
                        )
                    else:
                        fc_parts.append(
                            f"anoisesrc=color=pink:r=44100:a=0.025:d={est_out_dur:.3f},highpass=f=80,lowpass=f=1400,"
                            f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
                        )
                    map_audio_label = "[aout]"

                filter_complex_str = ";".join(fc_parts)

                # Smart bitrate control: crisp 1080p Qianchuan fidelity while keeping synthetic low-bitrate clips bounded (<2.2x)
                try:
                    src_bytes = src_resolved.stat().st_size
                except OSError:
                    src_bytes = 0
                src_total_kbps = int((src_bytes * 8) / max(1.0, src_dur * 1000.0)) if src_bytes > 0 else 2800
                if use_qc_fit and min(raw_src_w, raw_src_h) < 480 and src_total_kbps < 1500:
                    cap_kbps = max(1650, min(2300, int(src_total_kbps * 1.72)))
                elif use_qc_fit:
                    cap_kbps = min(6000, max(2500, int(src_total_kbps * 1.40)))
                else:
                    cap_kbps = min(5600, max(1900, int(src_total_kbps * 1.35)))
                rate_cap_flags = ["-maxrate", f"{cap_kbps}k", "-bufsize", f"{cap_kbps * 2}k"]
                cfr_flags = ["-r", "30", *cfr_sync_flags(ffmpeg_exe)] if use_qc_fit else []

                # Quantization micro-perturbation (NVENC CQ/AQ + x264 qcomp/aq-strength/deblock/scenecut) & irregular keyframe schedule
                q_val = rng.choice((19, 20, 21)) if strength == "light" else rng.choice((20, 21, 22))
                nv_aq_str = rng.randint(7, 12)
                x_qcomp = rng.uniform(0.62, 0.76)
                x_aq_str = rng.uniform(0.86, 1.14)
                x_deblock = rng.choice(("-1,-1", "-1,0", "0,-1", "0,0"))
                x_sc = rng.randint(38, 54)

                run_face_shield = bool(face_shield_enabled and mode != "lossless_scrub")
                gpu_base = list(video_encode_args(prefer_gpu=True, quality_enhance=False, executable=ffmpeg_exe))
                is_hw_gpu = False
                if run_face_shield:
                    # Pass 1 feeds YuNet OpenCV Pass 2 directly: use zero-B-frame ultrafast QP16 intermediate
                    # to eliminate double-quantization banding and speed up Pass 1 + OpenCV decode by 2.5x!
                    if gpu_base and "h264_nvenc" in gpu_base:
                        is_hw_gpu = True
                        gpu_args = ["-c:v", "h264_nvenc", "-preset", "p1", "-rc", "constqp", "-qp", "16", "-bf", "0", "-g", "60", "-pix_fmt", "yuv420p", *cfr_flags]
                    elif gpu_base and "h264_qsv" in gpu_base:
                        is_hw_gpu = True
                        gpu_args = ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "16", "-bf", "0", "-g", "60", "-pix_fmt", "nv12", *cfr_flags]
                    elif gpu_base and "h264_amf" in gpu_base:
                        is_hw_gpu = True
                        gpu_args = ["-c:v", "h264_amf", "-quality", "speed", "-rc", "cqp", "-qp_i", "16", "-qp_p", "16", "-bf", "0", "-g", "60", "-pix_fmt", "yuv420p", *cfr_flags]
                    else:
                        gpu_args = []
                    cpu_args = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-bf", "0", "-g", "60", "-pix_fmt", "yuv420p", *cfr_flags]
                else:
                    if gpu_base and "h264_nvenc" in gpu_base:
                        is_hw_gpu = True
                        gpu_base = ["p3" if x == "p4" else x for x in gpu_base]
                        if "-cq" in gpu_base:
                            cq_i = gpu_base.index("-cq")
                            if cq_i + 1 < len(gpu_base):
                                gpu_base[cq_i + 1] = str(q_val)
                        if "-spatial-aq" not in gpu_base:
                            gpu_base.extend(["-spatial-aq", "1"])
                        if "-aq-strength" not in gpu_base:
                            gpu_base.extend(["-aq-strength", str(nv_aq_str)])
                        if "-forced-idr" not in gpu_base:
                            gpu_base.extend(["-forced-idr", "1"])
                    elif gpu_base and "h264_qsv" in gpu_base:
                        is_hw_gpu = True
                        if "-global_quality" in gpu_base:
                            gq_i = gpu_base.index("-global_quality")
                            if gq_i + 1 < len(gpu_base):
                                gpu_base[gq_i + 1] = str(q_val)
                        if "-forced_idr" not in gpu_base:
                            gpu_base.extend(["-forced_idr", "1"])
                    elif gpu_base and "h264_amf" in gpu_base:
                        is_hw_gpu = True
                        for qp_flag in ("-qp_i", "-qp_p"):
                            if qp_flag in gpu_base:
                                qi = gpu_base.index(qp_flag)
                                if qi + 1 < len(gpu_base):
                                    gpu_base[qi + 1] = str(q_val)
                    cpu_base = [
                        "-c:v", "libx264",
                        "-preset", "superfast",
                        "-crf", str(q_val),
                        "-x264-params", f"qcomp={x_qcomp:.2f}:aq-mode=2:aq-strength={x_aq_str:.2f}:deblock={x_deblock}:scenecut={x_sc}",
                        "-pix_fmt", "yuv420p",
                    ]
                    gpu_args = [*gpu_base, *rate_cap_flags, *cfr_flags]
                    cpu_args = [*cpu_base, *rate_cap_flags, *cfr_flags]
                enc_attempts = [gpu_args, cpu_args] if is_hw_gpu else [cpu_args]
                safe_fc_str = (
                    filter_complex_str.replace(breath_dyn_expr, breath_safe_static_expr)
                    if (breath_dyn_expr and breath_safe_static_expr and breath_dyn_expr in filter_complex_str)
                    else filter_complex_str
                )
                rescue_fc_str = safe_fc_str.replace(hdr_prefix, "") if hdr_prefix else safe_fc_str
                attempt_specs: list[tuple[list[str], str, bool]] = [(ef, filter_complex_str, True) for ef in enc_attempts]
                if safe_fc_str != filter_complex_str:
                    attempt_specs.append((cpu_args, safe_fc_str, True))
                attempt_specs.append((cpu_args, rescue_fc_str, False))

                irregular_kfs = self._build_irregular_keyframes(rng, est_out_dur, mode=mode, strength=strength)
                if target_platform in ("kuaishou", "all_three"):
                    gop_len = rng.choice((47, 51, 53, 57, 59, 61))
                else:
                    gop_len = rng.choice((53, 59, 61, 67, 71, 73, 79))

                will_finalize_cover = bool(
                    not skip_container_finalize
                    and not run_face_shield
                    and mode != "lossless_scrub"
                    and (embed_cover or has_custom_cover)
                    and out_path.suffix.lower() == ".mp4"
                )

                brand_tag = ""
                if out_path.suffix.lower() == ".mp4" and target_platform in ("wechat_channels", "all_three"):
                    brand_tag = rng.choice(("mp42", "isom"))

                active_meta_flags = self._meta_flags_from_profile(
                    nonce=nonce,
                    title_meta=title_meta_val,
                    creation_time=fresh_ts,
                    device_profile=dev_profile,
                    include_audio_stream_meta=out_has_audio,
                )

                encoded_ok = False
                last_err: Exception | None = None
                for enc_flags, active_fc_str, allow_bsf in attempt_specs:
                    ff_args: list[str | Path] = [
                        "-y",
                        *input_args,
                        "-filter_threads",
                        "1",
                        "-filter_complex_threads",
                        "1",
                        "-filter_complex",
                        active_fc_str,
                        "-map",
                        "[vout]",
                    ]
                    if out_has_audio and map_audio_label:
                        ff_args.extend(
                            [
                                "-map",
                                map_audio_label,
                                "-c:a",
                                "aac",
                                "-b:a",
                                "160k" if has_audio else "128k",
                                "-ar",
                                str(work_sr if has_audio else 44100),
                                "-ac",
                                "2",
                            ]
                        )
                    else:
                        ff_args.append("-an")

                    plat_mux_flags: list[str] = []
                    if not run_face_shield:
                        plat_mux_flags.append("-g")
                        plat_mux_flags.append(str(gop_len))
                        if irregular_kfs:
                            plat_mux_flags.extend(["-force_key_frames", ",".join(irregular_kfs)])
                        if allow_bsf:
                            plat_mux_flags.extend(["-bsf:v:0", dev_profile["bsf_h264"]])
                    if brand_tag:
                        plat_mux_flags.extend(["-brand", brand_tag])

                    if not telemetry_summary:
                        extra_t: list[str] = [f"H.264裸流SEI剥离+{dev_profile['profile_label']}指纹"]
                        if target_platform in ("kuaishou", "all_three"):
                            kf_note = f"·非均匀I帧{len(irregular_kfs)}簇" if irregular_kfs else ""
                            extra_t.append(f"快手GOP质数关键帧簇keyint={gop_len}{kf_note}")
                        elif gop_len:
                            kf_note = f"·非均匀I帧{len(irregular_kfs)}簇" if irregular_kfs else ""
                            extra_t.append(f"千川GOP关键帧簇keyint={gop_len}{kf_note}")
                        if use_acoustic and has_audio:
                            extra_t.append(
                                f"声学>{lowpass_hz}Hz超声波隐写切除·共振峰{shifted_sr}Hz·"
                                f"L/R亚毫秒去相关Δ{lr_diff_ms:.2f}ms·-34dB空气底噪·时基{tempo:.4f}x"
                            )
                        if brand_tag:
                            extra_t.append(f"视频号BT.709二压抗性·原子簇brand={brand_tag}")
                        telemetry_summary = " · ".join(tel_parts + extra_t)
                        if stage_cb is not None:
                            stage_cb(f"[深层去重矩阵执行中] {out_path.name} · {telemetry_summary}")

                    enc_movflags = "+faststart+use_metadata_tags" if dev_profile.get("real_camera_gps") else "+faststart"
                    ff_args.extend(
                        [
                            *enc_flags,
                            *plat_mux_flags,
                            *SDR_COLOR_TAGS,
                            *active_meta_flags,
                            *([] if (will_finalize_cover or skip_container_finalize or run_face_shield) else ["-movflags", enc_movflags]),
                            str(tmp_out),
                        ]
                    )
                    try:
                        def _on_ff_frac(frac: float, cur_s: float, spd: str) -> None:
                            if stage_cb is not None:
                                spd_part = f" · 速度 {spd}" if spd else ""
                                eff_frac = frac * 0.42 if run_face_shield else frac
                                stage_cb(
                                    f"[实时转码 {int(round(eff_frac * 100))}% · {cur_s:.0f}s/{src_dur:.0f}s{spd_part}] "
                                    f"{out_path.name} · {telemetry_summary}",
                                    global_idx,
                                    eff_frac,
                                )

                        _run_ffmpeg_streaming_progress(
                            ff_args,
                            executable=ffmpeg_exe,
                            total_dur_sec=est_out_dur,
                            timeout=900.0,
                            progress_cb=_on_ff_frac,
                            cancel_event=cancel_event,
                        )
                        encoded_ok = True
                        break
                    except Exception as exc:
                        last_err = exc
                        tmp_out.unlink(missing_ok=True)
                        if _is_user_cancel_exc(exc) or (cancel_event is not None and cancel_event.is_set()):
                            raise RuntimeError("任务已由用户手动取消") from exc

                if not encoded_ok:
                    raise RuntimeError(f"一刀不剪裂变转码失败 ({mode}): {last_err}")

            if not tmp_out.is_file() or tmp_out.stat().st_size < 256:
                raise RuntimeError("导出成片为空或写入不完整")

            os.replace(str(tmp_out), str(out_path))
            brand_for_meta = ""
            if out_path.suffix.lower() == ".mp4" and target_platform in ("wechat_channels", "all_three"):
                brand_for_meta = rng.choice(("mp42", "isom"))

            applied_stickers_final = int(len(planned_stickers or [])) if planned_stickers else 0
            shielded_frames_final = 0
            run_face_shield_post = bool(face_shield_enabled and mode != "lossless_scrub")
            if run_face_shield_post:
                from .sticker_engine import render_video_with_stickers_and_face_shield

                tmp_shield = out_path.with_name(f".{out_path.stem}.{uuid.uuid4().hex[:6]}.__st_tmp{out_path.suffix}")
                style_cn_map = {
                    "big_head": "夸张大头哈哈镜",
                    "crying": "委屈哭脸动态流泪",
                    "anime": "二次元全挡脸动态口型",
                    "avatar": "萌宠头套全挡脸",
                    "soft": "强效柔焦磨砂挡脸",
                    "pixel": "重度像素马赛克挡脸",
                }
                cov_cn_map = {
                    "full": "全程",
                    "first_3s": "前3s",
                    "first_quarter": "前1/4",
                    "first_third": "前1/3",
                    "first_half": "前1/2",
                }
                style_k = str(face_shield_style or "avatar").strip().lower()
                cov_k = str(face_shield_coverage or "full").strip().lower()
                logged_milestones: set[int] = set()
                self.append_log(
                    f"[{out_path.name}] 底片频域/声学矩阵已完成，启动 YuNet 五官追踪遮挡渲染 ({style_cn_map.get(style_k, style_k)} · {cov_cn_map.get(cov_k, cov_k)})...",
                    level="INFO",
                    stage="YUNET_START",
                )
                try:
                    def _on_shield_prog(pct_st: int, msg_st: str) -> None:
                        if stage_cb is not None:
                            eff_f = min(0.99, 0.42 + (max(0, min(100, int(pct_st))) / 100.0) * 0.56)
                            stage_cb(f"[{out_path.name}] {msg_st}", global_idx, eff_f)
                        if src_dur >= 25.0:
                            for ms in (35, 65, 90):
                                if int(pct_st) >= ms and ms not in logged_milestones:
                                    logged_milestones.add(ms)
                                    self.append_log(f"[{out_path.name}] {msg_st}", level="INFO", stage="YUNET_TRACK")
                                    break

                    st_rep = render_video_with_stickers_and_face_shield(
                        out_path,
                        tmp_shield,
                        ambient_enabled=bool(ambient_sticker_for_shield),
                        ambient_frequency=str(ambient_frequency or "advanced"),
                        ambient_count=int(ambient_count or 3),
                        ambient_selected_ids=ambient_selected_ids,
                        face_shield_enabled=True,
                        face_shield_style=style_k,
                        face_avatar_id=str(face_avatar_id or "av_shorthair_cat"),
                        face_shield_coverage=cov_k,
                        preserve_first_frame=has_custom_cover,
                        seed=int(variant_seed),
                        maxrate_kbps=int(cap_kbps) if mode != "lossless_scrub" else 0,
                        progress_cb=_on_shield_prog,
                        cancel_event=cancel_event,
                    )
                    if tmp_shield.is_file() and tmp_shield.stat().st_size > 1024:
                        os.replace(str(tmp_shield), str(out_path))
                        applied_stickers_final = max(applied_stickers_final, int(st_rep.get("stickers_applied") or 0))
                        shielded_frames_final = int(st_rep.get("face_frames_shielded") or 0)
                        fx_note = f"YuNet五官特效({style_cn_map.get(style_k, style_k)}·{cov_cn_map.get(cov_k, cov_k)}·{shielded_frames_final}帧)"
                        if applied_stickers_final > 0:
                            fx_note += f" · 智能避脸贴纸({applied_stickers_final}枚)"
                        telemetry_summary = f"{telemetry_summary} · {fx_note}" if telemetry_summary else fx_note
                        if not skip_container_finalize and out_path.suffix.lower() in (".mp4", ".mov"):
                            self._finalize_variant_container_and_cover(
                                out_path,
                                nonce=nonce,
                                title_meta=title_meta_val,
                                creation_time=fresh_ts,
                                brand_tag=brand_for_meta,
                                embed_cover=bool(embed_cover or has_custom_cover),
                                custom_cover_jpg=custom_cover_jpg if has_custom_cover else None,
                                dur_hint=src_dur,
                                device_profile=dev_profile,
                                apply_h264_bsf=True,
                            )
                finally:
                    tmp_shield.unlink(missing_ok=True)
            else:
                if pre_shielded_note:
                    shielded_frames_final = max(shielded_frames_final, int(pre_shielded_frames or 0))
                    telemetry_summary = f"{telemetry_summary} · {pre_shielded_note}" if telemetry_summary else pre_shielded_note
                should_finalize_mp4 = bool(
                    not skip_container_finalize
                    and out_path.suffix.lower() == ".mp4"
                    and ((mode != "lossless_scrub" and (embed_cover or has_custom_cover)) or (mode == "lossless_scrub" and has_custom_cover))
                )
                if should_finalize_mp4:
                    self._finalize_variant_container_and_cover(
                        out_path,
                        nonce=nonce,
                        title_meta=title_meta_val,
                        creation_time=fresh_ts,
                        brand_tag=brand_for_meta,
                        embed_cover=bool(embed_cover or has_custom_cover),
                        custom_cover_jpg=custom_cover_jpg if has_custom_cover else None,
                        dur_hint=src_dur,
                        device_profile=dev_profile,
                        apply_h264_bsf=False,
                    )

            diff_ref_path = orig_src_path.resolve() if orig_src_path is not None else src_resolved
            output_md5 = _compute_file_md5(out_path)
            out_info = probe_media(out_path)
            diff_pct = (
                0.0
                if mode == "lossless_scrub"
                else compute_visual_diff_pct(diff_ref_path, out_path)
            )
            grade = classify_visual_diff_grade(diff_pct, mode=mode)
            var_elapsed = round(time.time() - t_var0, 2)

            return {
                "index": global_idx,
                "video_index": vid_idx,
                "variant_index": var_idx,
                "material_id": mat_id,
                "radar_item_id": radar_item_id,
                "title": title,
                "mode": mode,
                "strength": strength,
                "target_platform": target_platform,
                "qianchuan_auto_fit": use_qc_fit,
                "variant_seed": variant_seed,
                "source_path": str(diff_ref_path),
                "output_path": str(out_path.resolve()),
                "path": str(out_path.resolve()),
                "filename": out_path.name,
                "source_md5": source_md5,
                "output_md5": output_md5,
                "hash_changed": source_md5 != output_md5,
                "visual_diff_pct": diff_pct,
                "diff_grade": grade,
                "telemetry": telemetry_summary,
                "elapsed_sec": var_elapsed,
                "width": int(out_info.get("width") or src_w),
                "height": int(out_info.get("height") or src_h),
                "fps": round(float(out_info.get("fps") or src_fps), 1),
                "duration": float(out_info.get("duration") or 0.0),
                "has_audio": bool(out_info.get("has_audio")),
                "size_bytes": int(out_path.stat().st_size),
                "hook_text": hook_text if mode == "hook_3s_fission" else "",
                "donor_source_path": used_donor_str,
                "stickers_applied": applied_stickers_final,
                "face_frames_shielded": shielded_frames_final,
            }
        finally:
            tmp_out.unlink(missing_ok=True)
            for tp in temp_pngs:
                tp.unlink(missing_ok=True)

    def run_fission_batch(
        self,
        material_ids: list[str] | None = None,
        video_paths: list[str] | None = None,
        radar_item_ids: list[str] | None = None,
        mode: str = "deep_v3",
        strength: str = "medium",
        target_platform: str = "all_three",
        variants_per_video: int = 1,
        export_format: str = "mp4",
        naming_rule: str = "spec_number",
        prefix: str = "素材",
        out_dir: str | Path | None = None,
        matrix: dict[str, Any] | None = None,
        batch_code: str = "",
        base_seed: int = 0,
        hook_texts: list[str] | None = None,
        floating_watermark: str = "",
        max_workers: int = 3,
        ambient_sticker_enabled: bool = False,
        ambient_frequency: str = "advanced",
        ambient_count: int = 3,
        ambient_selected_ids: list[str] | None = None,
        face_shield_enabled: bool = False,
        face_shield_style: str = "avatar",
        face_avatar_id: str = "av_shorthair_cat",
        face_shield_coverage: str = "full",
        real_camera_gps_enabled: bool = False,
        custom_cover_enabled: bool = False,
        custom_cover_path: str = "",
        custom_cover_fit: str = "blur",
        dynamic_breath_enabled: bool = False,
        wave_feather_frame_enabled: bool = False,
        ab_ghost_enabled: bool = False,
        ab_ghost_source: str = "builtin",
        ab_video_folder: str = "",
        ab_ghost_alpha: float = 0.04,
        ab_bgm_enabled: bool = False,
        ab_bgm_folder: str = "",
        ab_bgm_volume: float = 0.10,
        qianchuan_auto_fit: bool = True,
        qianchuan_fit_mode: str = "blur",
        batch_subfolder: bool = False,
        embed_cover: bool = True,
        write_manifest_csv: bool = False,
        record_batch: bool = True,
        on_progress: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        """Execute Crow Video v2.6.1 4-Matrix 1-to-N Dedup or 3s Hook Horse-Race Fission batch."""
        t_start = time.time()
        mode_map = {"anti_dup_light": "gentle"}
        clean_mode = mode_map.get(str(mode or "deep_v3").strip().lower(), str(mode or "deep_v3").strip().lower())
        if clean_mode not in _VALID_MODES:
            raise ValueError(f"不支持的处理模式: {mode}（可选: {', '.join(_VALID_MODES)}）")

        clean_strength = str(strength or "medium").strip().lower()
        if clean_strength not in _VALID_STRENGTHS:
            clean_strength = "medium"

        plat_alias = {
            "all": "all_three",
            "all_three": "all_three",
            "douyin": "douyin",
            "qianchuan": "douyin",
            "kuaishou": "kuaishou",
            "kuaishou_jinniu": "kuaishou",
            "jinniu": "kuaishou",
            "wechat": "wechat_channels",
            "wx_channels": "wechat_channels",
            "wechat_channels": "wechat_channels",
        }
        clean_target_plat = plat_alias.get(str(target_platform or "all_three").strip().lower(), "all_three")
        if clean_target_plat not in _VALID_TARGET_PLATFORMS:
            clean_target_plat = "all_three"

        v_count = max(1, min(300, int(variants_per_video or 1)))
        clean_fmt = str(export_format or "mp4").strip().lower().lstrip(".")
        if clean_fmt not in ("mp4", "mov"):
            clean_fmt = "mp4"

        clean_naming = str(naming_rule or "spec_number").strip().lower()
        if clean_naming not in _VALID_NAMING_RULES:
            clean_naming = "spec_number"

        raw_matrix = matrix if isinstance(matrix, dict) else {}
        norm_matrix = {
            "freq_dark_wm": bool(raw_matrix.get("freq_dark_wm", True)),
            "cmos_sensor": bool(raw_matrix.get("cmos_sensor", True)),
            "first_frame": bool(raw_matrix.get("first_frame", True)),
            "acoustic_reshape": bool(raw_matrix.get("acoustic_reshape", True)),
        }

        eff_batch_code = str(batch_code or "").strip() or f"B{datetime.now():%Y%m%d}"
        eff_base_seed = int(base_seed) if int(base_seed or 0) > 0 else random.SystemRandom().randint(100000, 999999)

        dest_dir = (
            Path(out_dir).resolve()
            if (out_dir is not None and str(out_dir).strip() != "")
            else (OUTPUTS / "成片导出").resolve()
        )
        dest_dir.mkdir(parents=True, exist_ok=True)
        ffmpeg_exe = find_ffmpeg()

        _emit_progress(on_progress, 5, "正在准备一刀不剪裂变素材源…", 0, 1)

        # Resolve input sources from material_ids, video_paths, radar_item_ids (or full material pool if none specified)
        failed: list[dict[str, str]] = []
        req_mids = [str(x).strip() for x in (material_ids or []) if str(x).strip()]
        req_paths = [str(x).strip() for x in (video_paths or []) if str(x).strip()]
        req_rids = [str(x).strip() for x in (radar_item_ids or []) if str(x).strip()]

        if req_rids:
            add_r = self.add_materials(radar_item_ids=req_rids)
            for fe in add_r.get("failed") or []:
                failed.append(dict(fe))

        with self._lock:
            pool_materials = self._load_materials()
            by_mid = {str(m.get("id") or ""): m for m in pool_materials}
            by_rid = {str(m.get("radar_item_id") or ""): m for m in pool_materials if m.get("radar_item_id")}
            by_norm = {
                str(m.get("norm_path") or os.path.normcase(str(Path(m["path"]).resolve()))): m
                for m in pool_materials
                if m.get("path") and Path(str(m["path"])).exists()
            }

        sources: list[dict[str, Any]] = []
        seen_norms: set[str] = set()

        def _push_source(src_p: Path, title_s: str, mid_s: str = "", rid_s: str = "") -> None:
            rp = src_p.resolve()
            nk = os.path.normcase(str(rp))
            if nk in seen_norms:
                return
            seen_norms.add(nk)
            sources.append(
                {
                    "path": rp,
                    "title": title_s or rp.stem,
                    "material_id": mid_s,
                    "radar_item_id": rid_s,
                }
            )

        if not req_mids and not req_paths and not req_rids:
            for mat in pool_materials:
                mp = Path(str(mat.get("path") or ""))
                if mp.is_file():
                    _push_source(
                        mp,
                        str(mat.get("title") or mp.stem),
                        str(mat.get("id") or ""),
                        str(mat.get("radar_item_id") or ""),
                    )
        else:
            for mid in req_mids:
                mat = by_mid.get(mid)
                if not mat:
                    failed.append({"id": mid, "error": f"素材池未找到 ID: {mid}"})
                    continue
                mp = Path(str(mat.get("path") or ""))
                if not mp.is_file():
                    failed.append({"id": mid, "path": str(mp), "error": "本地视频文件已不存在"})
                    continue
                _push_source(mp, str(mat.get("title") or mp.stem), mid, str(mat.get("radar_item_id") or ""))

            for rid in req_rids:
                mat = by_rid.get(rid)
                if mat and Path(str(mat.get("path") or "")).is_file():
                    _push_source(
                        Path(str(mat["path"])),
                        str(mat.get("title") or ""),
                        str(mat.get("id") or ""),
                        rid,
                    )

            for raw_vp in req_paths:
                vp = Path(raw_vp.strip('"'))
                if not vp.is_file():
                    failed.append({"path": raw_vp, "error": f"视频文件不存在: {raw_vp}"})
                    continue
                rp = vp.resolve()
                matched = by_norm.get(os.path.normcase(str(rp)))
                _push_source(
                    rp,
                    str(matched.get("title") if matched else rp.stem),
                    str(matched.get("id") if matched else ""),
                    str(matched.get("radar_item_id") if matched else ""),
                )

        if not sources:
            return {
                "ok": len(failed) == 0,
                "error": "未找到可处理的有效视频素材" if not failed else failed[0].get("error", "素材加载失败"),
                "batch_code": eff_batch_code,
                "base_seed": eff_base_seed,
                "mode": clean_mode,
                "strength": clean_strength,
                "variants_per_video": v_count,
                "source_count": 0,
                "total": len(failed),
                "succeeded": 0,
                "failed": failed,
                "avg_visual_diff_pct": 0.0,
                "out_dir": str(dest_dir),
                "output_paths": [],
                "outputs": [],
            }

        clean_hooks = [str(h).strip() for h in (hook_texts or []) if str(h).strip()]
        hook_pool = tuple(clean_hooks) if clean_hooks else _DEFAULT_HOOK_TEXTS

        clean_fit_mode = "cover" if str(qianchuan_fit_mode or "blur").strip().lower() == "cover" else "blur"
        eff_qc_auto_fit = bool(qianchuan_auto_fit) and (clean_mode != "lossless_scrub")
        clean_cover_fit = "cover" if str(custom_cover_fit or "blur").strip().lower() == "cover" else "blur"
        raw_cover_path = str(custom_cover_path or "").strip().strip('"')
        valid_cover_src: Path | None = None
        if custom_cover_enabled and raw_cover_path:
            cand_cov_p = Path(raw_cover_path).expanduser()
            if cand_cov_p.is_file():
                valid_cover_src = cand_cov_p.resolve()

        clean_ghost_source = "folder" if str(ab_ghost_source or "builtin").strip().lower() == "folder" else "builtin"
        eff_ab_ghost = bool(ab_ghost_enabled and clean_mode != "lossless_scrub")
        eff_ab_ghost_alpha = min(0.12, max(0.015, float(ab_ghost_alpha or 0.04)))
        eff_ab_bgm = bool(ab_bgm_enabled and clean_mode != "lossless_scrub")
        eff_ab_bgm_vol = min(0.45, max(0.02, float(ab_bgm_volume or 0.10)))
        ab_bgm_pool: list[tuple[Path, float]] = self._collect_ab_bgm_tracks(ab_bgm_folder) if eff_ab_bgm else []
        clean_face_coverage = str(face_shield_coverage or "full").strip().lower()
        if clean_face_coverage not in ("full", "first_3s", "first_quarter", "first_third", "first_half"):
            clean_face_coverage = "full"

        root_out_dir = dest_dir.resolve()
        if batch_subfolder and sources:
            first_safe = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(sources[0]["title"] or "裂变批次")).strip(" ._")[:20] or "裂变批次"
            dest_dir = (root_out_dir / f"{eff_batch_code}_{first_safe}").resolve()
            dest_dir.mkdir(parents=True, exist_ok=True)

        # Pre-probe each source video once (avoiding redundant MD5, probe & black-bar scan across 1-to-N variants)
        for src_entry in sources:
            src_entry["md5"] = _compute_file_md5(src_entry["path"])
            src_entry["info"] = probe_media(src_entry["path"])
            src_entry["sr"] = _probe_audio_sample_rate(src_entry["path"]) if src_entry["info"].get("has_audio") else 44100
            src_entry["black_box"] = (
                self.detect_video_black_bars(
                    src_entry["path"],
                    src_w=int(src_entry["info"].get("width") or 0),
                    src_h=int(src_entry["info"].get("height") or 0),
                )
                if eff_qc_auto_fit
                else None
            )

        inline_ambient_only = bool(ambient_sticker_enabled and clean_mode != "lossless_scrub")
        plan_fn = None
        if inline_ambient_only:
            from .sticker_engine import plan_smart_ambient_stickers as _plan_st

            plan_fn = _plan_st

        used_names: set[str] = set()
        tasks: list[dict[str, Any]] = []
        global_idx = 0
        num_sources = len(sources)
        temp_batch_covers: list[Path] = []
        prepared_covers_by_canvas: dict[tuple[int, int], Path] = {}

        for vid_idx, src_entry in enumerate(sources, start=1):
            s_inf = src_entry["info"]
            t_canvas_w = 1080 if eff_qc_auto_fit else max(16, (int(s_inf.get("width") or 1080) // 2) * 2)
            t_canvas_h = 1920 if eff_qc_auto_fit else max(16, (int(s_inf.get("height") or 1920) // 2) * 2)
            s_dur = max(0.5, float(s_inf.get("duration") or 5.0))

            src_cover_jpg: Path | None = None
            if valid_cover_src is not None:
                ck = (t_canvas_w, t_canvas_h)
                if ck in prepared_covers_by_canvas:
                    src_cover_jpg = prepared_covers_by_canvas[ck]
                else:
                    fd_c, raw_c = tempfile.mkstemp(prefix=".gs-ccov-", suffix=".jpg", dir=str(dest_dir))
                    os.close(fd_c)
                    cov_tmp_p = Path(raw_c)
                    temp_batch_covers.append(cov_tmp_p)
                    if self._prepare_custom_cover_jpg(
                        valid_cover_src,
                        cov_tmp_p,
                        canvas_w=t_canvas_w,
                        canvas_h=t_canvas_h,
                        fit_mode=clean_cover_fit,
                    ):
                        prepared_covers_by_canvas[ck] = cov_tmp_p
                        src_cover_jpg = cov_tmp_p

            ab_ghost_candidates: list[Path] = (
                self._collect_ab_ghost_videos(ab_video_folder, exclude_src=src_entry["path"])
                if (eff_ab_ghost and clean_ghost_source == "folder")
                else []
            )

            for var_idx in range(1, v_count + 1):
                global_idx += 1
                seed_key = f"{eff_base_seed}:{eff_batch_code}:{vid_idx}:{var_idx}"
                var_seed = int.from_bytes(hashlib.sha256(seed_key.encode("utf-8")).digest()[:8], "big")
                pick_rng = random.Random(var_seed ^ 0x71E2A94B)
                chosen_ab_vid: Path | None = pick_rng.choice(ab_ghost_candidates) if ab_ghost_candidates else None
                chosen_ab_bgm_pair: tuple[Path, float] | None = pick_rng.choice(ab_bgm_pool) if ab_bgm_pool else None
                chosen_ab_bgm: Path | None = chosen_ab_bgm_pair[0] if chosen_ab_bgm_pair else None
                chosen_ab_bgm_dur: float = float(chosen_ab_bgm_pair[1]) if chosen_ab_bgm_pair else 0.0

                donor_p: Path | None = None
                hook_line = ""
                if clean_mode == "hook_3s_fission":
                    if num_sources >= 2 and not clean_hooks:
                        donor_idx = (vid_idx - 1 + var_idx) % num_sources
                        if donor_idx == (vid_idx - 1):
                            donor_idx = (donor_idx + 1) % num_sources
                        donor_p = sources[donor_idx]["path"]
                    # Always prepare a distinct hook line if single source, explicit hook_texts, or multi-variant wrap
                    if num_sources < 2 or clean_hooks or v_count >= num_sources:
                        hook_line = hook_pool[(global_idx - 1) % len(hook_pool)]

                planned_st: list[dict[str, Any]] | None = None
                if plan_fn is not None:
                    planned_st = plan_fn(
                        src_entry["path"],
                        duration_sec=s_dur,
                        width=t_canvas_w,
                        height=t_canvas_h,
                        frequency=str(ambient_frequency or "advanced"),
                        max_stickers=int(ambient_count or 3),
                        selected_ids=ambient_selected_ids,
                        seed=int(var_seed),
                    )
                    for pst in planned_st:
                        pst["ref_w"] = t_canvas_w
                        pst["ref_h"] = t_canvas_h

                out_file = self._build_variant_filename(
                    naming_rule=clean_naming,
                    prefix=prefix,
                    orig_title=src_entry["title"],
                    vid_idx=vid_idx,
                    var_idx=var_idx,
                    variants_per_video=v_count,
                    global_idx=global_idx,
                    ext=clean_fmt,
                    used_names=used_names,
                    dest_dir=dest_dir,
                )
                tasks.append(
                    {
                        "global_idx": global_idx,
                        "vid_idx": vid_idx,
                        "var_idx": var_idx,
                        "src_entry": src_entry,
                        "donor_path": donor_p,
                        "out_path": out_file,
                        "variant_seed": var_seed,
                        "hook_text": hook_line,
                        "planned_stickers": planned_st,
                        "custom_cover_jpg": src_cover_jpg,
                        "ab_ghost_video_path": chosen_ab_vid,
                        "ab_bgm_track": chosen_ab_bgm,
                        "ab_bgm_duration": chosen_ab_bgm_dur,
                    }
                )

        total_tasks = len(tasks)
        raw_req_w = int(max_workers or 0)
        if raw_req_w <= 0 or raw_req_w == 3:
            hw_info = self.detect_hw_accel()
            workers = 4 if hw_info.get("available") else min(6, max(3, (os.cpu_count() or 6) // 2))
        else:
            workers = max(1, min(8, raw_req_w))
        plat_cn = {
            "all_three": "抖音千川+快手金牛+微信视频号三端通投",
            "douyin": "抖音/巨量千川专过",
            "kuaishou": "快手/磁力金牛专过",
            "wechat_channels": "微信视频号/腾讯广告专过",
        }.get(clean_target_plat, "三端通投")
        start_msg = (
            f"启动反查重硬件管线：{num_sources} 条源片 × 1改{v_count} = {total_tasks} 条 · 策略[{plat_cn} / {clean_mode}] · 批次 {eff_batch_code}"
        )
        self.append_log(start_msg, level="INFO", stage="PIPELINE_INIT")
        _emit_progress(
            on_progress,
            8,
            start_msg,
            0,
            total_tasks,
        )

        outputs: list[dict[str, Any]] = []
        done_cnt = 0
        prog_lock = threading.Lock()
        live_fracs: dict[int, float] = {tk["global_idx"]: 0.0 for tk in tasks}
        logged_stage_keys: set[str] = set()

        def _on_stage_telemetry(msg_txt: str, g_idx: int = 0, frac: float = -1.0) -> None:
            should_emit_log = False
            with prog_lock:
                if g_idx > 0 and frac >= 0.0:
                    live_fracs[g_idx] = max(live_fracs.get(g_idx, 0.0), min(0.99, float(frac)))
                sum_frac = sum(live_fracs.values())
                cur_pct = 8 + int(round(88 * sum_frac / max(1, total_tasks)))
                cur_done_snap = done_cnt
                clean_m = str(msg_txt or "").strip()
                if clean_m:
                    bucket = int(frac * 4) if frac >= 0.0 else -1
                    dedup_k = f"{g_idx}:{bucket}" if bucket >= 0 else f"{g_idx}:{clean_m[:42]}"
                    if dedup_k not in logged_stage_keys and len(logged_stage_keys) < 260:
                        logged_stage_keys.add(dedup_k)
                        should_emit_log = True
            if should_emit_log:
                self.append_log(str(msg_txt).strip(), level="INFO", stage="FISSION_STEP")
            _emit_progress(on_progress, cur_pct, msg_txt, cur_done_snap, total_tasks)

        needs_face_shield_pipe = bool(face_shield_enabled and clean_mode != "lossless_scrub")
        cancel_ev = threading.Event()
        temp_face_masters: list[Path] = []
        master_by_norm_src: dict[str, dict[str, Any]] = {}
        use_shared_face_master = bool(needs_face_shield_pipe and v_count >= 2)

        try:
            if use_shared_face_master:
                from .sticker_engine import render_video_with_stickers_and_face_shield

                style_cn_map = {
                    "big_head": "夸张大头哈哈镜",
                    "crying": "委屈哭脸动态流泪",
                    "anime": "二次元全挡脸动态口型",
                    "avatar": "萌宠头套全挡脸",
                    "soft": "强效柔焦磨砂挡脸",
                    "pixel": "重度像素马赛克挡脸",
                }
                cov_cn_map = {"full": "全程", "first_3s": "前3s", "first_quarter": "前1/4", "first_third": "前1/3", "first_half": "前1/2"}
                style_k = str(face_shield_style or "avatar").strip().lower()
                cov_k = str(face_shield_coverage or "full").strip().lower()
                master_work_dir = (self.store.root / "render-work").resolve()
                master_work_dir.mkdir(parents=True, exist_ok=True)

                for m_idx, src_entry in enumerate(sources, start=1):
                    if cancel_ev.is_set():
                        raise RuntimeError("任务已由用户手动取消")
                    raw_sp: Path = src_entry["path"]
                    norm_sp = os.path.normcase(str(raw_sp.resolve()))
                    if norm_sp in master_by_norm_src:
                        continue
                    master_mp4 = master_work_dir / f".gs-facemaster-{eff_batch_code}-{m_idx:02d}-{uuid.uuid4().hex[:6]}.mp4"
                    temp_face_masters.append(master_mp4)
                    m_log = (
                        f"[母片锁脸复用 {m_idx}/{num_sources}] {src_entry['title']} · 仅执行 1 次 YuNet 五官渲染 "
                        f"({style_cn_map.get(style_k, style_k)}·{cov_cn_map.get(cov_k, cov_k)})，供后续 1改{v_count} 条变体高速共享！"
                    )
                    self.append_log(m_log, level="INFO", stage="YUNET_START")
                    _emit_progress(on_progress, 9, m_log, 0, total_tasks)

                    def _on_master_prog(pct_m: int, msg_m: str, _mi: int = m_idx) -> None:
                        p_scaled = 9 + int(round(32 * (((_mi - 1) + max(0, min(100, int(pct_m))) / 100.0) / max(1, num_sources))))
                        _emit_progress(on_progress, p_scaled, f"[母片锁脸 {_mi}/{num_sources}] {msg_m}", 0, total_tasks)

                    try:
                        st_m_rep = render_video_with_stickers_and_face_shield(
                            raw_sp,
                            master_mp4,
                            ambient_enabled=False,
                            face_shield_enabled=True,
                            face_shield_style=style_k,
                            face_avatar_id=str(face_avatar_id or "av_shorthair_cat"),
                            face_shield_coverage=cov_k,
                            preserve_first_frame=False,
                            seed=int(eff_base_seed or 202612) ^ m_idx,
                            maxrate_kbps=15000,
                            progress_cb=_on_master_prog,
                            cancel_event=cancel_ev,
                        )
                        if master_mp4.is_file() and master_mp4.stat().st_size > 1024:
                            sh_cnt = int(st_m_rep.get("face_frames_shielded") or 0)
                            m_info = probe_media(master_mp4)
                            master_by_norm_src[norm_sp] = {
                                "path": master_mp4,
                                "info": m_info,
                                "shielded_frames": sh_cnt,
                                "note": f"YuNet母片1次锁脸N条复用({style_cn_map.get(style_k, style_k)}·{cov_cn_map.get(cov_k, cov_k)}·{sh_cnt}帧)",
                            }
                    except Exception as m_exc:
                        if _is_user_cancel_exc(m_exc) or cancel_ev.is_set():
                            raise
                        master_mp4.unlink(missing_ok=True)
                        self.append_log(
                            f"[母片回退] {src_entry['title']} 母片预渲染异常 ({str(m_exc)[:120]})，自动回退逐变体独立挡脸管线",
                            level="WARN",
                            stage="YUNET_FALLBACK",
                        )

            with ThreadPoolExecutor(max_workers=min(workers, total_tasks), thread_name_prefix="uncut-fission") as pool:
                fut_map = {}
                for tk in tasks:
                    raw_tk_src: Path = tk["src_entry"]["path"]
                    norm_tk_src = os.path.normcase(str(raw_tk_src.resolve()))
                    m_rec = master_by_norm_src.get(norm_tk_src)
                    eff_src_p = m_rec["path"] if m_rec else raw_tk_src
                    eff_src_inf = m_rec["info"] if m_rec else tk["src_entry"]["info"]
                    eff_donor_p: Path | None = tk["donor_path"]
                    if eff_donor_p is not None:
                        d_m_rec = master_by_norm_src.get(os.path.normcase(str(eff_donor_p.resolve())))
                        if d_m_rec:
                            eff_donor_p = d_m_rec["path"]
                    fut = pool.submit(
                        self._process_single_variant,
                        global_idx=tk["global_idx"],
                        vid_idx=tk["vid_idx"],
                        var_idx=tk["var_idx"],
                        src_path=eff_src_p,
                        donor_path=eff_donor_p,
                        out_path=tk["out_path"],
                        mat_id=tk["src_entry"]["material_id"],
                        radar_item_id=tk["src_entry"]["radar_item_id"],
                        title=tk["src_entry"]["title"],
                        mode=clean_mode,
                        strength=clean_strength,
                        target_platform=clean_target_plat,
                        matrix_flags=norm_matrix,
                        variant_seed=tk["variant_seed"],
                        batch_code=eff_batch_code,
                        hook_text=tk["hook_text"],
                        floating_watermark=floating_watermark,
                        ffmpeg_exe=ffmpeg_exe,
                        source_md5=tk["src_entry"]["md5"],
                        source_info=eff_src_inf,
                        source_sr=tk["src_entry"]["sr"],
                        qianchuan_auto_fit=eff_qc_auto_fit,
                        qianchuan_fit_mode=clean_fit_mode,
                        black_box=tk["src_entry"].get("black_box"),
                        planned_stickers=tk.get("planned_stickers"),
                        embed_cover=bool(embed_cover),
                        real_camera_gps_enabled=bool(real_camera_gps_enabled),
                        custom_cover_jpg=tk.get("custom_cover_jpg"),
                        dynamic_breath_enabled=bool(dynamic_breath_enabled and clean_mode != "lossless_scrub"),
                        wave_feather_frame_enabled=bool(wave_feather_frame_enabled and clean_mode != "lossless_scrub"),
                        ab_ghost_enabled=eff_ab_ghost,
                        ab_ghost_video_path=tk.get("ab_ghost_video_path"),
                        ab_ghost_alpha=eff_ab_ghost_alpha,
                        ab_bgm_track=tk.get("ab_bgm_track"),
                        ab_bgm_duration=float(tk.get("ab_bgm_duration") or 0.0),
                        ab_bgm_volume=eff_ab_bgm_vol,
                        face_shield_enabled=bool(needs_face_shield_pipe and not m_rec),
                        face_shield_style=str(face_shield_style or "avatar"),
                        face_avatar_id=str(face_avatar_id or "av_shorthair_cat"),
                        face_shield_coverage=clean_face_coverage,
                        ambient_sticker_for_shield=False,
                        ambient_frequency=str(ambient_frequency or "advanced"),
                        ambient_count=int(ambient_count or 3),
                        ambient_selected_ids=ambient_selected_ids,
                        skip_container_finalize=False,
                        orig_src_path=raw_tk_src,
                        pre_shielded_frames=int(m_rec["shielded_frames"]) if m_rec else 0,
                        pre_shielded_note=str(m_rec["note"]) if m_rec else "",
                        stage_cb=_on_stage_telemetry,
                        cancel_event=cancel_ev,
                    )
                    fut_map[fut] = tk
                for fut in as_completed(fut_map):
                    tk = fut_map[fut]
                    with prog_lock:
                        live_fracs[tk["global_idx"]] = 1.0
                        done_cnt += 1
                        cur_done = done_cnt
                    try:
                        res_var = fut.result()
                        outputs.append(res_var)
                        fin_msg = (
                            f"[{cur_done}/{total_tasks}] {res_var['filename']} · {res_var.get('telemetry', '')} · "
                            f"MD5 {res_var['source_md5'][:8]} / {res_var['output_md5'][:8]} · "
                            f"128-bit dHash差异 {res_var['visual_diff_pct']:.1f}% ({res_var['diff_grade']}) · {res_var.get('elapsed_sec', 0):.2f}s"
                        )
                        self.append_log(fin_msg, level="OK", stage="VERIFY_DHASH")
                    except Exception as exc:
                        if _is_user_cancel_exc(exc) or cancel_ev.is_set():
                            cancel_ev.set()
                            for pend_f in fut_map:
                                pend_f.cancel()
                            self.append_log("一刀不剪裂变批次已由用户手动停止", level="WARN", stage="CANCELLED")
                            raise RuntimeError("任务已由用户手动取消") from exc
                        err_s = str(exc)
                        failed.append(
                            {
                                "index": str(tk["global_idx"]),
                                "path": str(tk["src_entry"]["path"]),
                                "title": tk["src_entry"]["title"],
                                "variant_index": str(tk["var_idx"]),
                                "error": err_s,
                            }
                        )
                        fin_msg = f"[{cur_done}/{total_tasks}] 转码异常 ({tk['src_entry']['title']}): {err_s[:160]}"
                        self.append_log(fin_msg, level="ERROR", stage="TRANSCODE")
                    pct = 10 + int(round(88 * cur_done / max(1, total_tasks)))
                    _emit_progress(
                        on_progress,
                        pct,
                        fin_msg,
                        cur_done,
                        total_tasks,
                    )
        finally:
            for tc_p in temp_batch_covers:
                tc_p.unlink(missing_ok=True)
            for fm_p in temp_face_masters:
                fm_p.unlink(missing_ok=True)

        outputs.sort(key=lambda x: int(x.get("index") or 0))
        avg_diff = (
            round(sum(float(o.get("visual_diff_pct") or 0.0) for o in outputs) / len(outputs), 1)
            if outputs
            else 0.0
        )
        elapsed = round(time.time() - t_start, 2)

        manifest_csv_path = ""
        if write_manifest_csv and outputs:
            try:
                manifest_csv_path = self.export_manifest_csv(outputs=outputs, out_dir=dest_dir, batch_code=eff_batch_code)["path"]
            except Exception:
                manifest_csv_path = ""

        batch_record = {
            "batch_id": f"uf_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}",
            "batch_code": eff_batch_code,
            "base_seed": eff_base_seed,
            "mode": clean_mode,
            "strength": clean_strength,
            "variants_per_video": v_count,
            "export_format": clean_fmt,
            "naming_rule": clean_naming,
            "prefix": prefix,
            "matrix": norm_matrix,
            "source_count": num_sources,
            "total": total_tasks,
            "succeeded": len(outputs),
            "failed_count": len(failed),
            "avg_visual_diff_pct": avg_diff,
            "elapsed_sec": elapsed,
            "base_out_dir": str(root_out_dir),
            "out_dir": str(dest_dir),
            "created_at": now_iso(),
            "sample_outputs": [o["output_path"] for o in outputs[:12]],
        }
        if record_batch:
            with self._lock:
                batches = self._load_batches()
                batches.insert(0, batch_record)
                self._save_batches(batches)

        done_summary = (
            f"批次 {eff_batch_code} 终检完成：导出 {len(outputs)}/{total_tasks} 条 · "
            f"MD5 100% 异化 · 平均 128-bit dHash 差异度 {avg_diff}% · 总耗时 {elapsed:.2f}s"
        )
        self.append_log(done_summary, level="OK", stage="BATCH_DONE")
        _emit_progress(
            on_progress,
            100,
            done_summary,
            len(outputs),
            total_tasks,
        )
        log_snap = self.get_logs(limit=120)
        return {
            "ok": len(outputs) > 0 or len(failed) == 0,
            "batch_id": batch_record["batch_id"],
            "batch_code": eff_batch_code,
            "base_seed": eff_base_seed,
            "mode": clean_mode,
            "strength": clean_strength,
            "target_platform": clean_target_plat,
            "variants_per_video": v_count,
            "export_format": clean_fmt,
            "naming_rule": clean_naming,
            "matrix": norm_matrix,
            "source_count": num_sources,
            "total": total_tasks + len([f for f in failed if "variant_index" not in f]),
            "succeeded": len(outputs),
            "failed": failed,
            "avg_visual_diff_pct": avg_diff,
            "elapsed_sec": elapsed,
            "base_out_dir": str(root_out_dir),
            "out_dir": str(dest_dir),
            "qianchuan_auto_fit": eff_qc_auto_fit,
            "qianchuan_fit_mode": clean_fit_mode,
            "manifest_csv_path": manifest_csv_path,
            "output_paths": [o["output_path"] for o in outputs],
            "outputs": outputs,
            "logs": log_snap["logs"],
            "log_count": log_snap["log_count"],
            "log_file_path": log_snap["log_file_path"],
            "cache_stats": self.get_cache_stats(),
        }

    def export_manifest_csv(
        self,
        *,
        outputs: list[dict[str, Any]] | None = None,
        out_dir: str | Path | None = None,
        batch_code: str = "",
        output_path: str = "",
    ) -> dict[str, Any]:
        """Export UTF-8-BOM Excel-ready Qianchuan ad verification CSV manifest for fission outputs."""
        rows = list(outputs or [])
        if not rows:
            with self._lock:
                batches = self._load_batches()
            if batches:
                sample_paths = batches[0].get("sample_outputs") or []
                batch_code = batch_code or str(batches[0].get("batch_code") or "")
                for sp in sample_paths:
                    p_obj = Path(str(sp))
                    if p_obj.is_file():
                        inf = probe_media(p_obj)
                        rows.append({
                            "filename": p_obj.name,
                            "output_path": str(p_obj),
                            "width": inf.get("width", 1080),
                            "height": inf.get("height", 1920),
                            "fps": inf.get("fps", 30.0),
                            "duration": inf.get("duration", 0.0),
                            "has_audio": inf.get("has_audio", True),
                            "output_md5": _compute_file_md5(p_obj),
                        })
        if not rows:
            raise ValueError("当前暂无可导出的裂变成片记录")

        b_code = str(batch_code or f"B{datetime.now():%Y%m%d}").strip()
        if output_path and str(output_path).strip():
            csv_p = Path(str(output_path)).expanduser().resolve()
        else:
            first_out = Path(str(rows[0].get("output_path") or rows[0].get("path") or ""))
            base_d = (
                Path(out_dir).resolve()
                if (out_dir and str(out_dir).strip())
                else (first_out.parent if first_out.parent.is_dir() else DEFAULT_UNCUT_OUTPUT_DIR)
            )
            base_d.mkdir(parents=True, exist_ok=True)
            csv_p = (base_d / f"千川投流核验清单_{b_code}_{datetime.now():%H%M%S}.csv").resolve()

        csv_p.parent.mkdir(parents=True, exist_ok=True)
        headers = [
            "序号",
            "成片文件名",
            "画幅分辨率",
            "时长(秒)",
            "帧率(FPS)",
            "音轨合规",
            "千川9:16自适应",
            "源视频MD5",
            "新成片MD5",
            "128-bit dHash差异率",
            "原创度评级",
            "源视频标题",
            "成片本地完整路径",
        ]
        with csv_p.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(headers)
            for idx, r in enumerate(rows, start=1):
                w = int(r.get("width") or 1080)
                h = int(r.get("height") or 1920)
                dur = round(float(r.get("duration") or 0.0), 2)
                fps = round(float(r.get("fps") or 30.0), 1)
                has_a = "有音轨(合规)" if r.get("has_audio", True) else "无音轨"
                qc_fit = "已标准化(1080×1920)" if (r.get("qianchuan_auto_fit", True) or (w == 1080 and h == 1920)) else f"原尺寸({w}×{h})"
                diff_v = float(r.get("visual_diff_pct") or r.get("diff_pct") or 0.0)
                writer.writerow([
                    idx,
                    str(r.get("filename") or r.get("name") or ""),
                    f"{w}×{h}",
                    dur,
                    fps,
                    has_a,
                    qc_fit,
                    str(r.get("source_md5") or ""),
                    str(r.get("output_md5") or r.get("new_md5") or ""),
                    f"{diff_v:.1f}%",
                    str(r.get("diff_grade") or r.get("diff_label") or "高原创度"),
                    str(r.get("title") or r.get("source_name") or ""),
                    str(r.get("output_path") or r.get("path") or ""),
                ])
        return {"ok": True, "path": str(csv_p), "count": len(rows)}

    def preview_fission_6s(
        self,
        *,
        material_id: str = "",
        video_path: str = "",
        mode: str = "deep_v3",
        strength: str = "medium",
        target_platform: str = "all_three",
        matrix: dict[str, Any] | None = None,
        hook_texts: list[str] | None = None,
        floating_watermark: str = "",
        ambient_sticker_enabled: bool = False,
        ambient_frequency: str = "advanced",
        ambient_count: int = 3,
        ambient_selected_ids: list[str] | None = None,
        face_shield_enabled: bool = False,
        face_shield_style: str = "avatar",
        face_avatar_id: str = "av_shorthair_cat",
        face_shield_coverage: str = "full",
        real_camera_gps_enabled: bool = False,
        custom_cover_enabled: bool = False,
        custom_cover_path: str = "",
        custom_cover_fit: str = "blur",
        dynamic_breath_enabled: bool = False,
        wave_feather_frame_enabled: bool = False,
        ab_ghost_enabled: bool = False,
        ab_ghost_source: str = "builtin",
        ab_video_folder: str = "",
        ab_ghost_alpha: float = 0.04,
        ab_bgm_enabled: bool = False,
        ab_bgm_folder: str = "",
        ab_bgm_volume: float = 0.10,
        qianchuan_auto_fit: bool = True,
        qianchuan_fit_mode: str = "blur",
        on_progress: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        """Render an ultra-fast 5.85-second live preview of current fission + face-occlusion + sticker settings."""
        t0 = time.time()
        src_p: Path | None = None
        src_title = ""
        if video_path and Path(str(video_path)).is_file():
            src_p = Path(str(video_path)).resolve()
            src_title = src_p.stem
        elif material_id:
            for mat in self._load_materials():
                if str(mat.get("id") or "") == str(material_id).strip():
                    cand = Path(str(mat.get("path") or ""))
                    if cand.is_file():
                        src_p = cand.resolve()
                        src_title = str(mat.get("title") or cand.stem)
                        break
        if src_p is None:
            for mat in self._load_materials():
                cand = Path(str(mat.get("path") or ""))
                if cand.is_file():
                    src_p = cand.resolve()
                    src_title = str(mat.get("title") or cand.stem)
                    break
        if src_p is None:
            raise ValueError("请先导入并勾选至少 1 条原视频素材后再生成 6 秒预览")

        prev_dir = (self.store.root / "web_preview_cache").resolve()
        prev_dir.mkdir(parents=True, exist_ok=True)
        info_full = probe_media(src_p)
        full_dur = max(0.5, float(info_full.get("duration") or 6.0))
        clip_dur = min(5.85, full_dur)
        clean_cov = str(face_shield_coverage or "full").strip().lower()
        clean_md = str(mode or "deep_v3").strip().lower()
        # Start at 0.0s when testing 3s hook, partial face coverage (e.g. first_3s), or custom frame-0 cover!
        needs_zero_start = (
            bool(custom_cover_enabled and custom_cover_path)
            or clean_md == "hook_3s_fission"
            or (face_shield_enabled and clean_cov != "full")
            or full_dur <= 7.2
        )
        start_sec = 0.0 if needs_zero_start else 0.8

        slice_tmp = prev_dir / f".uf_prev_src_{uuid.uuid4().hex[:8]}.mp4"
        out_prev = prev_dir / f"6秒效果试看_{_safe_stem(src_title, max_len=22)}_{uuid.uuid4().hex[:6]}.mp4"
        _emit_progress(on_progress, 15, f"正在截取 {src_title[:20]} 前 6 秒精华片段生成真实特效样片…", 0, 1)
        try:
            # Keep previous 6s previews bounded (max 10 files)
            old_prevs = sorted(prev_dir.glob("6秒效果试看_*.mp4"), key=lambda x: x.stat().st_mtime, reverse=True)
            for stale_p in old_prevs[10:]:
                stale_p.unlink(missing_ok=True)

            run_ffmpeg(
                [
                    "-y",
                    "-ss", f"{start_sec:.2f}",
                    "-t", f"{clip_dur:.2f}",
                    "-i", str(src_p),
                    "-map", "0:V:0",
                    "-map", "0:a?",
                    "-vf", "scale='max(2,trunc(iw/2)*2)':'max(2,trunc(ih/2)*2)',format=yuv420p",
                    "-c:v", "libx264",
                    "-preset", "ultrafast",
                    "-crf", "18",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac",
                    "-b:a", "128k",
                    "-ar", "44100",
                    "-ac", "2",
                    str(slice_tmp),
                ],
                timeout=45.0,
            )
            res = self.run_fission_batch(
                video_paths=[str(slice_tmp)],
                mode=mode,
                strength=strength,
                target_platform=target_platform,
                variants_per_video=1,
                export_format="mp4",
                naming_rule="keep_orig",
                prefix="预览",
                out_dir=prev_dir,
                matrix=matrix,
                hook_texts=hook_texts,
                floating_watermark=floating_watermark,
                max_workers=1,
                ambient_sticker_enabled=ambient_sticker_enabled,
                ambient_frequency=ambient_frequency,
                ambient_count=min(2, max(1, int(ambient_count or 2))),
                ambient_selected_ids=ambient_selected_ids,
                face_shield_enabled=face_shield_enabled,
                face_shield_style=face_shield_style,
                face_avatar_id=face_avatar_id,
                face_shield_coverage=clean_cov,
                real_camera_gps_enabled=real_camera_gps_enabled,
                custom_cover_enabled=custom_cover_enabled,
                custom_cover_path=custom_cover_path,
                custom_cover_fit=custom_cover_fit,
                dynamic_breath_enabled=dynamic_breath_enabled,
                wave_feather_frame_enabled=wave_feather_frame_enabled,
                ab_ghost_enabled=ab_ghost_enabled,
                ab_ghost_source=ab_ghost_source,
                ab_video_folder=ab_video_folder,
                ab_ghost_alpha=ab_ghost_alpha,
                ab_bgm_enabled=ab_bgm_enabled,
                ab_bgm_folder=ab_bgm_folder,
                ab_bgm_volume=ab_bgm_volume,
                qianchuan_auto_fit=qianchuan_auto_fit,
                qianchuan_fit_mode=qianchuan_fit_mode,
                batch_subfolder=False,
                embed_cover=False,
                write_manifest_csv=False,
                record_batch=False,
                on_progress=on_progress,
            )
            outs = res.get("outputs") or []
            if not outs:
                err_txt = ((res.get("failed") or [{}])[0].get("error")) or res.get("error") or "6秒预览渲染失败"
                raise RuntimeError(str(err_txt))
            gen_p = Path(str(outs[0]["output_path"])).resolve()
            if gen_p != out_prev:
                os.replace(str(gen_p), str(out_prev))
            elapsed = round(time.time() - t0, 2)
            self.append_log(
                f"6秒极速效果样片生成完成：{out_prev.name} · {outs[0].get('telemetry', '')} · 耗时 {elapsed:.2f}s",
                level="OK",
                stage="PREVIEW_6S",
            )
            return {
                "ok": True,
                "output_path": str(out_prev),
                "path": str(out_prev),
                "filename": out_prev.name,
                "title": f"【6秒效果试看】{src_title}",
                "duration": round(float(outs[0].get("duration") or clip_dur), 2),
                "width": int(outs[0].get("width") or 1080),
                "height": int(outs[0].get("height") or 1920),
                "telemetry": str(outs[0].get("telemetry") or ""),
                "visual_diff_pct": float(outs[0].get("visual_diff_pct") or 0.0),
                "elapsed_sec": elapsed,
            }
        finally:
            slice_tmp.unlink(missing_ok=True)

    def compute_visual_diff_pct(self, src_path: str | Path, out_path: str | Path) -> float:
        return compute_visual_diff_pct(src_path, out_path)
