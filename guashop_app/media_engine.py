"""FFmpeg/PyAV media probing, GPU/CPU encoding, scene-cut ingestion, black-bar crop, cover rendering, and temp workdirs."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from typing import Any, Iterator

from .config import ASPECTS, DATA, GUAGUA_PEER_ROOT, IMAGE_EXTS, ROOT, VIDEO_EXTS, atomic_json

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SDR_COLOR_TAGS = (
    "-color_primaries", "bt709",
    "-color_trc", "bt709",
    "-colorspace", "bt709",
    "-color_range", "tv",
)
# Explicit input transfer/matrix/primaries fallback prevents libzimg `code 3074: no path between colorspaces`
# on partially-tagged 10-bit BT.2020 / iPhone HLG / HDR10 streams across FFmpeg 5.x–9.x.
SAFE_HDR_TONEMAP_PREFIX = (
    "zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:"
    "t=linear:m=bt2020nc:p=bt2020:r=tv:npl=100,"
    "format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
    "zscale=t=bt709:m=bt709:r=tv,"
)

_BIN_LOCK = threading.RLock()
_NVENC_LOCK = threading.RLock()
_FFMPEG_CACHE: str | None = None
_FFPROBE_CACHE: str | None = None
_NVENC_CACHE: bool | None = None
_HW_ENC_CACHE: dict[str, Any] | None = None
_HW_ENC_MEMO: dict[str, dict[str, Any]] = {}
_HW_ENC_KEY: str = ""
_FPS_MODE_MEMO: dict[str, tuple[str, str]] = {}

_BLACKBAR_LOCK = threading.RLock()
_BLACKBAR_MEMO: dict[str, dict[str, list[int] | None]] = {}

_PROBE_LOCK = threading.RLock()
_PROBE_MEMO: dict[tuple[str, int, int], dict[str, Any]] = {}

_WORKDIR_LOCK = threading.RLock()
_ACTIVE_WORKDIRS: set[str] = set()


def file_fingerprint(path: str | Path) -> str:
    """Deterministic file fingerprint from resolved path, byte size, and mtime_ns."""
    p = Path(path).resolve(strict=True)
    st = p.stat()
    raw = f"{os.path.normcase(str(p))}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def find_ffmpeg() -> str:
    """Locate a working `ffmpeg` executable across project `bin/`, peer runtime, `imageio_ffmpeg`, and PATH."""
    global _FFMPEG_CACHE
    with _BIN_LOCK:
        if _FFMPEG_CACHE and Path(_FFMPEG_CACHE).is_file():
            return _FFMPEG_CACHE

        exe_names = ("ffmpeg.exe", "ffmpeg") if os.name == "nt" else ("ffmpeg",)
        candidates: list[Path] = []
        for base in (
            ROOT / "bin",
            ROOT / "runtime" / "ffmpeg-nvenc",
            GUAGUA_PEER_ROOT / "bin",
            GUAGUA_PEER_ROOT / "runtime" / "ffmpeg-nvenc",
        ):
            for name in exe_names:
                candidates.append(base / name)

        for cand in candidates:
            try:
                if cand.is_file():
                    _FFMPEG_CACHE = str(cand.resolve())
                    return _FFMPEG_CACHE
            except OSError:
                continue

        try:
            import imageio_ffmpeg
            iio_exe = imageio_ffmpeg.get_ffmpeg_exe()
            if iio_exe and Path(iio_exe).is_file():
                _FFMPEG_CACHE = str(Path(iio_exe).resolve())
                return _FFMPEG_CACHE
        except Exception:
            pass

        which_exe = shutil.which("ffmpeg")
        if which_exe:
            _FFMPEG_CACHE = str(Path(which_exe).resolve())
            return _FFMPEG_CACHE

        raise FileNotFoundError("未找到可用的 FFmpeg 可执行文件，请检查 bin 目录或运行环境")


def find_ffprobe() -> str:
    """Locate `ffprobe` across project `bin/`, peer runtime, `imageio_ffmpeg`/PyAV dirs, or PATH (empty string if absent)."""
    global _FFPROBE_CACHE
    with _BIN_LOCK:
        if _FFPROBE_CACHE is not None:
            if not _FFPROBE_CACHE or Path(_FFPROBE_CACHE).is_file():
                return _FFPROBE_CACHE

        exe_names = ("ffprobe.exe", "ffprobe") if os.name == "nt" else ("ffprobe",)
        search_dirs: list[Path] = [
            ROOT / "bin",
            ROOT / "runtime" / "ffmpeg-nvenc",
            GUAGUA_PEER_ROOT / "bin",
            GUAGUA_PEER_ROOT / "runtime" / "ffmpeg-nvenc",
        ]
        try:
            import imageio_ffmpeg
            iio_exe = imageio_ffmpeg.get_ffmpeg_exe()
            if iio_exe:
                search_dirs.append(Path(iio_exe).resolve().parent)
        except Exception:
            pass
        try:
            import av
            av_dir = Path(av.__file__).resolve().parent
            search_dirs.extend([av_dir, av_dir.parent / "av.libs"])
        except Exception:
            pass

        for folder in search_dirs:
            for name in exe_names:
                cand = folder / name
                try:
                    if cand.is_file():
                        _FFPROBE_CACHE = str(cand.resolve())
                        return _FFPROBE_CACHE
                except OSError:
                    continue

        which_probe = shutil.which("ffprobe")
        _FFPROBE_CACHE = str(Path(which_probe).resolve()) if which_probe else ""
        return _FFPROBE_CACHE


def _compact_ffmpeg_stderr(stderr_text: str, max_chars: int = 420) -> str:
    lines = [ln.strip() for ln in str(stderr_text or "").splitlines() if ln.strip()]
    if not lines:
        return "FFmpeg 未返回详细错误信息"
    noise = ("input #", "output #", "stream #", "metadata:", "duration:", "stream mapping:", "press [q]", "frame=")
    filtered = [ln for ln in lines if not ln.lower().startswith(noise)]
    chosen = filtered[-3:] if filtered else lines[-2:]
    joined = " | ".join(re.sub(r"\s+", " ", ln) for ln in chosen)
    return (joined[: max_chars - 1] + "…") if len(joined) > max_chars else joined


def run_ffmpeg(
    args: list[str | Path],
    timeout: float = 600.0,
    *,
    check: bool = True,
    executable: str | Path | None = None,
) -> subprocess.CompletedProcess:
    """Execute FFmpeg with `CREATE_NO_WINDOW` on Windows, UTF-8 capture, and filter-script spill for long graphs."""
    str_args = [str(a) for a in args]
    exe = str(executable) if executable else find_ffmpeg()

    # If caller already passed ffmpeg binary at index 0, strip it before normalizing base flags
    if str_args and os.path.basename(str_args[0]).lower() in ("ffmpeg", "ffmpeg.exe"):
        exe = str_args[0]
        str_args = str_args[1:]

    temp_scripts: list[Path] = []
    rewritten: list[str] = []
    idx = 0
    while idx < len(str_args):
        tok = str_args[idx]
        if tok in ("-filter_complex", "-vf") and idx + 1 < len(str_args) and len(str_args[idx + 1]) > 10000:
            work_base = DATA / "render-work"
            work_base.mkdir(parents=True, exist_ok=True)
            fd, sp_raw = tempfile.mkstemp(prefix=".ffgraph-", suffix=".txt", dir=str(work_base))
            os.close(fd)
            sp_path = Path(sp_raw)
            sp_path.write_text(str_args[idx + 1], encoding="utf-8")
            temp_scripts.append(sp_path)
            rewritten.extend(["-/filter_complex" if tok == "-filter_complex" else "-/vf", str(sp_path)])
            idx += 2
            continue
        rewritten.append(tok)
        idx += 1

    prefix = [exe, "-hide_banner", "-nostdin"]
    if "-loglevel" not in rewritten and "-v" not in rewritten:
        prefix.extend(["-loglevel", "error"])
    cmd = [*prefix, *rewritten]

    try:
        completed = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=float(timeout),
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"FFmpeg 处理超时（>{timeout:g}s）") from exc
    finally:
        for sp in temp_scripts:
            try:
                sp.unlink(missing_ok=True)
            except OSError:
                pass

    stdout_str = (completed.stdout or b"").decode("utf-8", errors="replace")
    stderr_str = (completed.stderr or b"").decode("utf-8", errors="replace")
    result = subprocess.CompletedProcess(cmd, completed.returncode, stdout_str, stderr_str)
    if check and result.returncode != 0:
        err = RuntimeError(f"FFmpeg 执行失败 (exit={result.returncode}): {_compact_ffmpeg_stderr(stderr_str)}")
        err.returncode = result.returncode  # type: ignore[attr-defined]
        err.stdout = stdout_str  # type: ignore[attr-defined]
        err.stderr = stderr_str  # type: ignore[attr-defined]
        raise err
    return result


def _display_rotation(vstream: Any) -> int:
    side_data = getattr(vstream.codec_context, "coded_side_data", None) or {}
    matrix = side_data.get("display_matrix") if isinstance(side_data, dict) else None
    if matrix and len(matrix) >= 36:
        vals = struct.unpack("<9i", matrix[:36])
        return int(round(-math.degrees(math.atan2(vals[1], vals[0]))))
    try:
        return int(round(float((vstream.metadata or {}).get("rotate", 0) or 0)))
    except (TypeError, ValueError):
        return 0


def _probe_via_ffprobe_or_ffmpeg(p: Path) -> dict[str, Any]:
    probe_bin = find_ffprobe()
    if probe_bin:
        proc = subprocess.run(
            [probe_bin, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(p)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30.0,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode == 0 and proc.stdout:
            payload = json.loads(proc.stdout.decode("utf-8", errors="replace"))
            streams = payload.get("streams") or []
            fmt = payload.get("format") or {}
            vs = next((s for s in streams if s.get("codec_type") == "video"), None)
            aus = next((s for s in streams if s.get("codec_type") == "audio"), None)
            dur = float(fmt.get("duration") or (vs or aus or {}).get("duration") or 0.0)
            w = int((vs or {}).get("width") or 0)
            h = int((vs or {}).get("height") or 0)
            fps = 30.0
            r_frame = str((vs or {}).get("avg_frame_rate") or (vs or {}).get("r_frame_rate") or "30/1")
            if "/" in r_frame:
                num, den = r_frame.split("/", 1)
                if float(den or 0) > 0:
                    fps = float(num) / float(den)
            codec = str((vs or aus or {}).get("codec_name") or "")
            pix_fmt = str((vs or {}).get("pix_fmt") or "")
            trc = str((vs or {}).get("color_transfer") or "").lower()
            is_hdr = trc in ("smpte2084", "arib-std-b67") or ("10" in pix_fmt and "bt2020" in str((vs or {}).get("color_primaries") or "").lower())
            audio_codec = str((aus or {}).get("codec_name") or "").lower()
            sample_rate = int((aus or {}).get("sample_rate") or 0)
            return {
                "path": str(p),
                "name": p.name,
                "width": w,
                "height": h,
                "duration": max(0.0, dur),
                "fps": round(fps, 3) if fps > 0 else 30.0,
                "has_audio": aus is not None,
                "audio_codec": audio_codec,
                "sample_rate": sample_rate,
                "codec": codec,
                "pix_fmt": pix_fmt,
                "is_hdr": bool(is_hdr),
                "rotation": 0,
                "is_image": False,
            }

    # Fallback: parse `ffmpeg -i` stderr when standalone ffprobe is not installed
    res = run_ffmpeg(["-loglevel", "info", "-i", str(p)], timeout=25.0, check=False)
    text = res.stderr or ""
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    dur = (int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))) if m_dur else 0.0
    m_vid = re.search(r"Video:\s*([A-Za-z0-9_]+).*?,\s*([A-Za-z0-9_]+)(?:\([^)]*\))?,\s*(\d+)x(\d+)", text)
    codec, pix_fmt, w, h = (m_vid.group(1), m_vid.group(2), int(m_vid.group(3)), int(m_vid.group(4))) if m_vid else ("", "", 0, 0)
    m_fps = re.search(r"(\d+(?:\.\d+)?)\s*fps", text)
    fps = float(m_fps.group(1)) if m_fps else 30.0
    m_aud = re.search(r"Stream\s+#\d+:\d+.*?Audio:\s*([A-Za-z0-9_]+)", text)
    has_audio = bool(m_aud)
    audio_codec = str(m_aud.group(1)).lower() if m_aud else ""
    low = text.lower()
    is_hdr = ("smpte2084" in low) or ("arib-std-b67" in low)
    if dur <= 0.0 and w <= 0 and not has_audio:
        raise ValueError(f"无法解析媒体文件信息：{p.name}")
    return {
        "path": str(p),
        "name": p.name,
        "width": w,
        "height": h,
        "duration": round(dur, 4),
        "fps": round(fps, 3),
        "has_audio": has_audio,
        "audio_codec": audio_codec,
        "codec": codec,
        "pix_fmt": pix_fmt,
        "is_hdr": is_hdr,
        "rotation": 0,
        "is_image": False,
    }


def probe_media(path: str | Path) -> dict[str, Any]:
    """Probe video, audio, or image metadata via PyAV (`av.open`) with `(path, size, mtime_ns)` memoization and `ffprobe`/`ffmpeg` fallback."""
    p = Path(path).resolve(strict=True)
    st = p.stat()
    memo_key = (os.path.normcase(str(p)), int(st.st_size), int(st.st_mtime_ns))
    with _PROBE_LOCK:
        cached = _PROBE_MEMO.get(memo_key)
        if cached is not None:
            return dict(cached)

    def _store_and_return(res_dict: dict[str, Any]) -> dict[str, Any]:
        with _PROBE_LOCK:
            if len(_PROBE_MEMO) >= 512:
                _PROBE_MEMO.pop(next(iter(_PROBE_MEMO)), None)
            _PROBE_MEMO[memo_key] = dict(res_dict)
        return res_dict

    ext = p.suffix.lower()
    if ext in IMAGE_EXTS:
        from PIL import Image, ImageOps
        with Image.open(p) as im:
            fmt = (im.format or ext.lstrip(".")).lower()
            im_t = ImageOps.exif_transpose(im)
            w, h = im_t.size
        return _store_and_return({
            "path": str(p),
            "name": p.name,
            "width": int(w),
            "height": int(h),
            "duration": 0.0,
            "fps": 30.0,
            "has_audio": False,
            "codec": fmt,
            "pix_fmt": "rgb24",
            "is_hdr": False,
            "rotation": 0,
            "is_image": True,
        })

    try:
        import av
        with av.open(str(p)) as container:
            vstream = next((s for s in container.streams if s.type == "video" and s.disposition.value & 0x0400 == 0), None)
            if vstream is None:
                vstream = next(iter(container.streams.video), None)
            astream = next(iter(container.streams.audio), None)

            dur = float(container.duration / av.time_base) if container.duration else 0.0
            if dur <= 0.0:
                ref_s = vstream or astream
                if ref_s is not None and ref_s.duration and ref_s.time_base:
                    dur = float(ref_s.duration * ref_s.time_base)

            rotation = _display_rotation(vstream) if vstream is not None else 0
            w = int(vstream.width or 0) if vstream is not None else 0
            h = int(vstream.height or 0) if vstream is not None else 0
            if abs(rotation) % 180 == 90:
                w, h = h, w

            fps = 30.0
            if vstream is not None:
                rate = vstream.average_rate or vstream.base_rate
                if rate:
                    fps = float(rate)

            ctx = vstream.codec_context if vstream is not None else (astream.codec_context if astream is not None else None)
            codec = str(getattr(ctx, "name", "") or "")
            pix_fmt = ""
            color_trc = 0
            color_primaries = 0
            color_space = 0
            color_range = 0
            if vstream is not None and vstream.codec_context is not None:
                vctx = vstream.codec_context
                pix_fmt = str(getattr(vctx, "pix_fmt", "") or (vctx.format.name if getattr(vctx, "format", None) else ""))
                color_trc = int(getattr(vctx, "color_trc", 0) or 0)
                color_primaries = int(getattr(vctx, "color_primaries", 0) or 0)
                color_space = int(getattr(vctx, "colorspace", 0) or 0)
                color_range = int(getattr(vctx, "color_range", 0) or 0)

            actx = astream.codec_context if astream is not None else None
            audio_codec = str(getattr(actx, "name", "") or "").lower()
            sample_rate = int(getattr(actx, "sample_rate", 0) or 0)
            is_hdr = (color_trc in (16, 18)) or (("10" in pix_fmt or "p010" in pix_fmt) and color_primaries == 9)
            return _store_and_return({
                "path": str(p),
                "name": p.name,
                "width": w,
                "height": h,
                "duration": round(max(0.0, dur), 4),
                "fps": round(fps if fps > 0 else 30.0, 3),
                "has_audio": astream is not None,
                "audio_codec": audio_codec,
                "sample_rate": sample_rate,
                "codec": codec,
                "pix_fmt": pix_fmt,
                "is_hdr": bool(is_hdr),
                "rotation": rotation,
                "is_image": False,
                "color_primaries": color_primaries,
                "color_trc": color_trc,
                "color_space": color_space,
                "color_range": color_range,
            })
    except Exception:
        return _store_and_return(_probe_via_ffprobe_or_ffmpeg(p))


def cfr_sync_flags(executable: str | Path | None = None) -> list[str]:
    """Return `['-fps_mode', 'cfr']` on FFmpeg 5.1–9.x+ (where `-vsync` was removed in 8.0+), falling back to `['-vsync', 'cfr']` on legacy 4.x."""
    exe = str(executable) if executable else find_ffmpeg()
    key = os.path.normcase(str(Path(exe).resolve())) if Path(exe).exists() else os.path.normcase(exe)
    with _BIN_LOCK:
        cached = _FPS_MODE_MEMO.get(key)
        if cached is not None:
            return list(cached)
        try:
            proc = subprocess.run(
                [
                    exe,
                    "-hide_banner",
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=16x16:r=30:d=0.05",
                    "-frames:v",
                    "1",
                    "-fps_mode",
                    "cfr",
                    "-f",
                    "null",
                    "-",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=6.0,
                creationflags=CREATE_NO_WINDOW,
            )
            chosen = ("-fps_mode", "cfr") if proc.returncode == 0 else ("-vsync", "cfr")
        except Exception:
            chosen = ("-fps_mode", "cfr")
        _FPS_MODE_MEMO[key] = chosen
        return list(chosen)


def detect_hw_encoder(executable: str | Path | None = None) -> dict[str, Any]:
    """Cached real-encode probe across NVIDIA `h264_nvenc`, Intel `h264_qsv`, and AMD `h264_amf` (keyed per FFmpeg binary)."""
    global _HW_ENC_CACHE, _NVENC_CACHE
    exe = str(executable) if executable else find_ffmpeg()
    key = os.path.normcase(str(Path(exe).resolve())) if Path(exe).exists() else os.path.normcase(exe)
    global _HW_ENC_KEY
    with _NVENC_LOCK:
        if _HW_ENC_CACHE is not None and (executable is None or key == _HW_ENC_KEY):
            return dict(_HW_ENC_CACHE)
        if executable is not None and key in _HW_ENC_MEMO:
            return dict(_HW_ENC_MEMO[key])

        candidates = (
            ("h264_nvenc", "NVIDIA NVENC 硬件加速", ["-c:v", "h264_nvenc", "-pix_fmt", "yuv420p"]),
            ("h264_qsv", "Intel QSV 硬件加速", ["-c:v", "h264_qsv", "-pix_fmt", "nv12"]),
            ("h264_amf", "AMD AMF 硬件加速", ["-c:v", "h264_amf", "-pix_fmt", "yuv420p"]),
        )
        chosen = {
            "available": False,
            "nvenc": False,
            "qsv": False,
            "amf": False,
            "encoder": "libx264",
            "label": "CPU 多核编码 (libx264)",
        }
        for enc_name, enc_label, probe_flags in candidates:
            try:
                res = run_ffmpeg(
                    [
                        "-f", "lavfi", "-i", "color=c=black:s=256x256:r=30:d=0.1",
                        "-t", "0.1", "-an",
                        *probe_flags,
                        "-f", "null", "-",
                    ],
                    timeout=8.0,
                    check=False,
                    executable=exe,
                )
                if res.returncode == 0:
                    chosen = {
                        "available": True,
                        "nvenc": enc_name == "h264_nvenc",
                        "qsv": enc_name == "h264_qsv",
                        "amf": enc_name == "h264_amf",
                        "encoder": enc_name,
                        "label": enc_label,
                    }
                    break
            except Exception:
                continue

        _HW_ENC_MEMO[key] = dict(chosen)
        if executable is None:
            if _NVENC_CACHE is None:
                _NVENC_CACHE = bool(chosen["nvenc"])
            _HW_ENC_CACHE = dict(chosen)
            _HW_ENC_KEY = key
        return dict(chosen)


def detect_nvenc(executable: str | Path | None = None) -> bool:
    """Cached probe checking whether `h264_nvenc` is operational on this machine's GPU, driver, and FFmpeg binary."""
    global _NVENC_CACHE
    if executable is not None:
        return bool(detect_hw_encoder(executable=executable).get("nvenc"))
    exe = find_ffmpeg()
    with _NVENC_LOCK:
        if _NVENC_CACHE is not None:
            return _NVENC_CACHE
        try:
            res = run_ffmpeg(
                [
                    "-f", "lavfi", "-i", "color=c=black:s=256x256:r=30:d=0.1",
                    "-t", "0.1", "-an",
                    "-c:v", "h264_nvenc", "-pix_fmt", "yuv420p",
                    "-f", "null", "-",
                ],
                timeout=10.0,
                check=False,
                executable=exe,
            )
            _NVENC_CACHE = (res.returncode == 0)
        except Exception:
            _NVENC_CACHE = False
        return _NVENC_CACHE


def video_encode_args(
    *,
    prefer_gpu: bool = True,
    quality_enhance: bool = True,
    fast_slice: bool = False,
    executable: str | Path | None = None,
) -> list[str]:
    """Return H.264 encoder flags (`h264_nvenc` / `h264_qsv` / `h264_amf` when available, else `libx264`)."""
    if prefer_gpu:
        hw = detect_hw_encoder(executable=executable)
        enc = str(hw.get("encoder") or "libx264")
        if enc == "h264_nvenc":
            preset = "p3" if fast_slice else ("p5" if quality_enhance else "p4")
            cq = "19" if quality_enhance else "21"
            args = ["-c:v", "h264_nvenc", "-preset", preset, "-rc", "vbr", "-cq", cq, "-b:v", "0", "-pix_fmt", "yuv420p"]
            if not fast_slice and quality_enhance:
                args.extend(["-spatial-aq", "1"])
            if fast_slice:
                args.extend(["-bf", "0", "-video_track_timescale", "90000"])
            return args
        if enc == "h264_qsv":
            preset_q = "veryfast" if fast_slice else ("medium" if quality_enhance else "fast")
            gq = "19" if quality_enhance else "21"
            args = ["-c:v", "h264_qsv", "-preset", preset_q, "-global_quality", gq, "-pix_fmt", "nv12"]
            if fast_slice:
                args.extend(["-bf", "0", "-video_track_timescale", "90000"])
            return args
        if enc == "h264_amf":
            qual_a = "speed" if fast_slice else ("quality" if quality_enhance else "balanced")
            qp = "19" if quality_enhance else "21"
            args = ["-c:v", "h264_amf", "-quality", qual_a, "-rc", "cqp", "-qp_i", qp, "-qp_p", qp, "-pix_fmt", "yuv420p"]
            if fast_slice:
                args.extend(["-bf", "0", "-video_track_timescale", "90000"])
            return args

    args = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    if fast_slice:
        args.extend(["-bf", "0", "-video_track_timescale", "90000"])
    return args


def detect_black_bars(
    path: str | Path,
    cache_dir: Path | None = None,
) -> tuple[int, int, int, int] | None:
    """Sample 3 frames via PyAV and detect persistent letterbox/pillarbox `(cw, ch, cx, cy)` without mis-cropping dark scenes."""
    p = Path(path)
    if not p.is_file() or p.suffix.lower() in IMAGE_EXTS:
        return None
    try:
        fp = file_fingerprint(p)
    except OSError:
        return None

    cdir = Path(cache_dir) if cache_dir is not None else (DATA / "media-cache")
    cdir.mkdir(parents=True, exist_ok=True)
    cfile = cdir / "black_bars_v1.json"
    cid = str(cfile.resolve())

    with _BLACKBAR_LOCK:
        memo = _BLACKBAR_MEMO.get(cid)
        if memo is None:
            memo = {}
            if cfile.is_file():
                try:
                    loaded = json.loads(cfile.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        memo.update(loaded)
                except Exception:
                    pass
            _BLACKBAR_MEMO[cid] = memo
        if fp in memo:
            cached_val = memo[fp]
            return tuple(cached_val) if isinstance(cached_val, list) and len(cached_val) == 4 else None  # type: ignore[return-value]

    try:
        info = probe_media(p)
        src_w = int(info.get("width") or 0)
        src_h = int(info.get("height") or 0)
        dur = float(info.get("duration") or 0.0)
        rot_k = int(round(float(info.get("rotation") or 0.0) / 90.0)) % 4
    except Exception:
        return None
    if src_w < 64 or src_h < 64 or dur <= 0.05:
        return None

    sample_times = sorted({round(max(0.0, min(dur - 0.03, dur * r)), 3) for r in (0.15, 0.50, 0.82)})
    x0_list: list[int] = []
    x1_list: list[int] = []
    y0_list: list[int] = []
    y1_list: list[int] = []

    try:
        import av
        import numpy as np

        with av.open(str(p)) as container:
            vstream = next((s for s in container.streams if s.type == "video"), None)
            if vstream is not None:
                tb = float(vstream.time_base) if vstream.time_base else (1.0 / 90000.0)
                for ts in sample_times:
                    if ts > 0.05 and tb > 0:
                        try:
                            container.seek(max(0, int(ts / tb)), stream=vstream, any_frame=False, backward=True)
                        except Exception:
                            pass
                    chosen = None
                    steps = 0
                    for frame in container.decode(vstream):
                        chosen = frame
                        steps += 1
                        ft = float(frame.pts * tb) if (frame.pts is not None and tb > 0) else (float(frame.time) if frame.time is not None else ts)
                        if ft >= ts - 0.05 or steps >= 30:
                            break
                    if chosen is None:
                        continue
                    arr = np.asarray(chosen.to_ndarray(format="rgb24"), dtype=np.float32)
                    if arr.ndim != 3 or arr.shape[0] < 32 or arr.shape[1] < 32:
                        continue
                    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
                    if rot_k:
                        luma = np.rot90(luma, k=rot_k)
                    fh, fw = int(luma.shape[0]), int(luma.shape[1])
                    # Dark-scene guard: true black bars have BOTH near-zero 99th-percentile luma AND near-zero spatial variance
                    row_hi = np.percentile(luma, 99.0, axis=1)
                    row_std = np.std(luma, axis=1)
                    col_hi = np.percentile(luma, 99.0, axis=0)
                    col_std = np.std(luma, axis=0)
                    act_y = np.flatnonzero((row_hi > 20.0) | (row_std > 3.5))
                    act_x = np.flatnonzero((col_hi > 20.0) | (col_std > 3.5))
                    if act_y.size >= 8 and act_x.size >= 8:
                        sx = src_w / float(fw)
                        sy = src_h / float(fh)
                        x0_list.append(int(round(float(act_x[0]) * sx)))
                        x1_list.append(int(round(float(act_x[-1] + 1) * sx)))
                        y0_list.append(int(round(float(act_y[0]) * sy)))
                        y1_list.append(int(round(float(act_y[-1] + 1) * sy)))
    except Exception:
        pass

    crop_box: list[int] | None = None
    if len(x0_list) >= 2 and len(y0_list) >= 2:
        raw_x0 = max(0, min(x0_list))
        raw_y0 = max(0, min(y0_list))
        raw_x1 = min(src_w, max(x1_list))
        raw_y1 = min(src_h, max(y1_list))
        min_trim_x = max(8, int(round(src_w * 0.015)))
        min_trim_y = max(8, int(round(src_h * 0.015)))
        trim_l = raw_x0 if raw_x0 >= min_trim_x else 0
        trim_r = (src_w - raw_x1) if (src_w - raw_x1) >= min_trim_x else 0
        trim_t = raw_y0 if raw_y0 >= min_trim_y else 0
        trim_b = (src_h - raw_y1) if (src_h - raw_y1) >= min_trim_y else 0
        if trim_l > 0 or trim_r > 0 or trim_t > 0 or trim_b > 0:
            cx = ((trim_l + (2 if trim_l > 0 else 0)) // 2) * 2
            cy = ((trim_t + (2 if trim_t > 0 else 0)) // 2) * 2
            ex = src_w - trim_r - (2 if trim_r > 0 else 0)
            ey = src_h - trim_b - (2 if trim_b > 0 else 0)
            cw = max(32, ((ex - cx) // 2) * 2)
            ch = max(32, ((ey - cy) // 2) * 2)
            if cx + cw <= src_w and cy + ch <= src_h:
                wr = cw / float(src_w)
                hr = ch / float(src_h)
                valid_shape = (wr >= 0.86 and hr >= 0.25) or (hr >= 0.86 and wr >= 0.25) or (wr >= 0.55 and hr >= 0.55)
                if valid_shape and (cw < src_w - 4 or ch < src_h - 4):
                    crop_box = [int(cw), int(ch), int(cx), int(cy)]

    with _BLACKBAR_LOCK:
        memo = _BLACKBAR_MEMO.setdefault(cid, {})
        memo[fp] = crop_box
        if len(memo) > 2000:
            for k in list(memo.keys())[:-1600]:
                memo.pop(k, None)
        try:
            atomic_json(cfile, memo)
        except OSError:
            pass
    return tuple(crop_box) if crop_box is not None else None  # type: ignore[return-value]


def detect_scene_cuts(
    video_path: str | Path,
    mad_threshold: float = 25.0,
    min_shot_sec: float = 0.8,
    *,
    max_scan_sec: float = 0.0,
) -> list[tuple[float, float]]:
    """Detect shot intervals `[(start_sec, end_sec), ...]` via fast downscaled grayscale MAD in PyAV."""
    p = Path(video_path).resolve(strict=True)
    info = probe_media(p)
    total_dur = float(info.get("duration") or 0.0)
    fps = float(info.get("fps") or 30.0)
    if total_dur <= 0.05:
        return []
    if total_dur <= float(min_shot_sec) * 1.25:
        return [(0.0, round(total_dur, 3))]

    import av
    import numpy as np

    cut_times: list[float] = [0.0]
    prev_rgb: Any = None
    recent_mads: list[float] = []
    frame_idx = 0

    with av.open(str(p)) as container:
        vstream = next((s for s in container.streams if s.type == "video"), None)
        if vstream is None:
            return [(0.0, round(total_dur, 3))]
        vstream.thread_type = "AUTO"
        tb = float(vstream.time_base) if vstream.time_base else (1.0 / max(1.0, fps))
        sw = 96 if int(info.get("height") or 0) >= int(info.get("width") or 0) else 160
        sh = 160 if sw == 96 else 90

        for frame in container.decode(vstream):
            t_sec = float(frame.pts * tb) if (frame.pts is not None and tb > 0) else (frame_idx / max(1.0, fps))
            if max_scan_sec > 0.0 and t_sec > max_scan_sec:
                break
            small = frame.reformat(width=sw, height=sh, format="rgb24")
            rgb = np.asarray(small.to_ndarray(), dtype=np.float32)
            if prev_rgb is not None:
                diff = np.abs(rgb - prev_rgb)
                mad = float(max(np.mean(diff), np.max(np.mean(diff, axis=(0, 1))) * 0.85))
                baseline = float(np.median(recent_mads[-12:])) if len(recent_mads) >= 4 else 0.0
                is_spike = (mad >= float(mad_threshold)) and (len(recent_mads) < 4 or mad >= max(float(mad_threshold), baseline * 2.1))
                if is_spike and (t_sec - cut_times[-1]) >= float(min_shot_sec) and (total_dur - t_sec) >= float(min_shot_sec):
                    cut_times.append(round(t_sec, 3))
                    recent_mads.clear()
                else:
                    recent_mads.append(mad)
                    if len(recent_mads) > 24:
                        del recent_mads[:-16]
            prev_rgb = rgb
            frame_idx += 1

    shots: list[tuple[float, float]] = []
    boundaries = [*cut_times, round(total_dur, 3)]
    for i in range(len(boundaries) - 1):
        s_t = round(float(boundaries[i]), 3)
        e_t = round(float(boundaries[i + 1]), 3)
        if e_t > s_t + 0.05:
            shots.append((s_t, e_t))
    return shots or [(0.0, round(total_dur, 3))]


def split_video_into_clean_shots(
    video_path: str | Path,
    out_dir: str | Path,
    trim_edge_sec: float = 0.10,
    *,
    mad_threshold: float = 25.0,
    min_shot_sec: float = 0.8,
) -> list[dict[str, Any]]:
    """Split a source video into clean H.264 `.mp4` shots, shaving `trim_edge_sec` (`0.10s`, ~3 frames) off internal cut boundaries."""
    src = Path(video_path).resolve(strict=True)
    dest_dir = Path(out_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    raw_shots = detect_scene_cuts(src, mad_threshold=mad_threshold, min_shot_sec=min_shot_sec)
    n_shots = len(raw_shots)
    trim = max(0.0, float(trim_edge_sec))
    results: list[dict[str, Any]] = []

    info = probe_media(src)
    has_audio = bool(info.get("has_audio", False))
    vf_parts = ["scale='trunc(iw/2)*2':'trunc(ih/2)*2'"]
    if info.get("is_hdr"):
        vf_parts.insert(0, f"{SAFE_HDR_TONEMAP_PREFIX}format=yuv420p")
    vf_str = ",".join(vf_parts)

    for idx, (s_raw, e_raw) in enumerate(raw_shots):
        s_clean = s_raw + (trim if idx > 0 else 0.0)
        e_clean = e_raw - (trim if idx < n_shots - 1 else 0.0)
        dur_clean = round(e_clean - s_clean, 3)
        if dur_clean < max(0.40, min_shot_sec * 0.45):
            continue

        shot_no = len(results) + 1
        out_mp4 = dest_dir / f"shot_{shot_no:03d}.mp4"
        audio_args = ["-c:a", "aac", "-b:a", "160k"] if has_audio else ["-an"]
        encoded = False
        for use_gpu in (True, False) if detect_nvenc() else (False,):
            res = run_ffmpeg(
                [
                    "-y",
                    "-ss", f"{s_clean:.3f}",
                    "-t", f"{dur_clean:.3f}",
                    "-i", str(src),
                    "-vf", vf_str,
                    *video_encode_args(prefer_gpu=use_gpu, quality_enhance=False, fast_slice=True),
                    *audio_args,
                    *SDR_COLOR_TAGS,
                    "-map_metadata", "-1",
                    "-movflags", "+faststart",
                    str(out_mp4),
                ],
                timeout=120.0,
                check=False,
            )
            if res.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 256:
                encoded = True
                break
        if not encoded:
            raise RuntimeError(f"分镜切片导出失败：{out_mp4.name}")

        results.append(
            {
                "index": shot_no,
                "path": str(out_mp4.resolve()),
                "start": round(s_clean, 3),
                "end": round(e_clean, 3),
                "duration": dur_clean,
            }
        )
    return results


def extract_thumbnail(video_path: str | Path, out_jpg: str | Path, at_sec: float = 0.5) -> str:
    """Extract a crisp SDR JPEG thumbnail from a video (or image) at `at_sec`."""
    src = Path(video_path).resolve(strict=True)
    dest = Path(out_jpg)
    dest.parent.mkdir(parents=True, exist_ok=True)

    if src.suffix.lower() in IMAGE_EXTS:
        from PIL import Image, ImageOps
        with Image.open(src) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            rgb.save(dest, format="JPEG", quality=92)
        return str(dest.resolve())

    info = probe_media(src)
    dur = float(info.get("duration") or 0.0)
    seek_t = max(0.0, min(float(at_sec), max(0.0, dur - 0.05)))
    # Fast path (~6ms vs ~180ms subprocess): in-process OpenCV frame grab for standard non-HDR unrotated videos
    if not info.get("is_hdr") and int(info.get("rotation") or 0) == 0:
        try:
            import cv2

            cap = cv2.VideoCapture(str(src))
            try:
                if cap.isOpened():
                    if seek_t > 0.01:
                        cap.set(cv2.CAP_PROP_POS_MSEC, seek_t * 1000.0)
                    ok, bgr = cap.read()
                    if (not ok or bgr is None) and seek_t > 0.01:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ok, bgr = cap.read()
                    if ok and bgr is not None and bgr.size > 0:
                        fh, fw = bgr.shape[:2]
                        ew, eh = max(2, (fw // 2) * 2), max(2, (fh // 2) * 2)
                        if (ew, eh) != (fw, fh):
                            bgr = bgr[:eh, :ew]
                        ok_enc, jpg_buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                        if ok_enc:
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            dest.write_bytes(jpg_buf.tobytes())
                            if dest.is_file() and dest.stat().st_size > 256:
                                return str(dest.resolve())
            finally:
                cap.release()
        except Exception:
            pass

    vf = "scale='max(2,trunc(iw/2)*2)':'max(2,trunc(ih/2)*2)'"
    if info.get("is_hdr"):
        vf = f"{SAFE_HDR_TONEMAP_PREFIX}format=yuv420p,{vf}"
    run_ffmpeg(
        [
            "-y",
            "-ss", f"{seek_t:.3f}",
            "-i", str(src),
            "-frames:v", "1",
            "-vf", vf,
            "-pix_fmt", "yuvj420p",
            "-strict", "-1",
            "-q:v", "2",
            str(dest),
        ],
        timeout=45.0,
    )
    return str(dest.resolve())


def _load_windows_cjk_font(size: int, bold: bool = True):
    from PIL import ImageFont
    candidates = (
        ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/msyh.ttc"]
        if bold
        else ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/Deng.ttf", "C:/Windows/Fonts/simhei.ttf"]
    )
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=max(12, int(size)))
            except Exception:
                continue
    return ImageFont.load_default()


def _split_cover_lines(title_text: str) -> list[str]:
    cleaned = str(title_text or "").strip()
    if not cleaned:
        return []
    raw_lines = [ln.strip() for ln in re.split(r"[\r\n|｜/]+", cleaned) if ln.strip()]
    if len(raw_lines) >= 2:
        return raw_lines[:3]
    single = raw_lines[0]
    parts = [p.strip() for p in re.split(r"[，,！!？?：:；;]+", single) if p.strip()]
    if len(parts) >= 2:
        return parts[:3]
    if len(single) > 10:
        mid = len(single) // 2
        return [single[:mid], single[mid:]]
    return [single]


def render_cover_image(
    frame_or_img: str | Path,
    out_path: str | Path,
    title_text: str = "",
    aspect: str = "9:16",
) -> str:
    """Render a high-converting e-commerce cover (`9:16` or `3:4`) using Pillow + Windows `msyhbd.ttc`."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageOps

    src = Path(frame_or_img).resolve(strict=True)
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    target_w, target_h = ASPECTS.get(str(aspect or "9:16"), (1080, 1920))

    temp_thumb: Path | None = None
    try:
        if src.suffix.lower() in VIDEO_EXTS:
            fd, t_raw = tempfile.mkstemp(prefix=".cover-src-", suffix=".jpg", dir=str(dest.parent))
            os.close(fd)
            temp_thumb = Path(t_raw)
            extract_thumbnail(src, temp_thumb, at_sec=0.5)
            img_source = temp_thumb
        else:
            img_source = src

        with Image.open(img_source) as im:
            base = ImageOps.exif_transpose(im).convert("RGB")
        canvas = ImageOps.fit(base, (target_w, target_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.42))
        canvas = ImageEnhance.Contrast(canvas).enhance(1.04)
        canvas = ImageEnhance.Color(canvas).enhance(1.05)

        lines = _split_cover_lines(title_text)
        if lines:
            rgba = canvas.convert("RGBA")
            grad = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
            gdraw = ImageDraw.Draw(grad)
            band_top = int(target_h * 0.56)
            for y in range(band_top, target_h):
                ratio = (y - band_top) / max(1.0, float(target_h - band_top))
                alpha = int(round(165 * (ratio ** 1.35)))
                gdraw.line([(0, y), (target_w, y)], fill=(10, 10, 14, alpha))
            rgba = Image.alpha_composite(rgba, grad)
            draw = ImageDraw.Draw(rgba)

            palette = [
                ((255, 255, 255, 255), (17, 17, 17, 255), 78),
                ((255, 230, 59, 255), (17, 17, 17, 255), 84),
                ((255, 77, 79, 255), (255, 255, 255, 255), 64),
            ]
            max_text_w = int(target_w * 0.88)
            start_y = int(target_h * (0.66 if len(lines) >= 2 else 0.72))
            cur_y = start_y

            for idx, line in enumerate(lines[:3]):
                fill_c, stroke_c, base_sz = palette[min(idx, len(palette) - 1)]
                sz = int(round(base_sz * (target_w / 1080.0)))
                font = _load_windows_cjk_font(sz, bold=True)
                while sz > 28:
                    bbox = draw.textbbox((0, 0), line, font=font, stroke_width=6)
                    if (bbox[2] - bbox[0]) <= max_text_w:
                        break
                    sz -= 4
                    font = _load_windows_cjk_font(sz, bold=True)

                stroke_w = max(3, int(round(sz * 0.08)))
                bbox = draw.textbbox((0, 0), line, font=font, stroke_width=stroke_w)
                tw = bbox[2] - bbox[0]
                th = bbox[3] - bbox[1]
                tx = (target_w - tw) // 2
                # Soft drop shadow + crisp outlined typography
                draw.text((tx + 4, cur_y + 5), line, font=font, fill=(0, 0, 0, 170), stroke_width=stroke_w, stroke_fill=(0, 0, 0, 170))
                draw.text((tx, cur_y), line, font=font, fill=fill_c, stroke_width=stroke_w, stroke_fill=stroke_c)
                cur_y += th + int(round(target_h * 0.016))

            canvas = rgba.convert("RGB")

        fmt = "PNG" if dest.suffix.lower() == ".png" else "JPEG"
        tmp_out = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp{dest.suffix}")
        try:
            if fmt == "PNG":
                canvas.save(tmp_out, format="PNG", optimize=True)
            else:
                canvas.save(tmp_out, format="JPEG", quality=94, optimize=True)
            os.replace(str(tmp_out), str(dest))
        finally:
            tmp_out.unlink(missing_ok=True)
        return str(dest.resolve())
    finally:
        if temp_thumb is not None:
            temp_thumb.unlink(missing_ok=True)


def strip_metadata_and_embed_cover(
    mp4_path: str | Path,
    cover_img: str | Path | None = None,
) -> str:
    """Strip `-map_metadata -1` and optionally attach `cover_img` cleanly as `attached_pic` with zero audio desync."""
    target = Path(mp4_path).resolve(strict=True)
    tmp_mp4 = target.with_name(f".{target.stem}.{uuid.uuid4().hex[:8]}.clean.mp4")
    tmp_jpg: Path | None = None
    try:
        if cover_img is not None and Path(cover_img).is_file():
            cpath = Path(cover_img).resolve()
            if cpath.suffix.lower() not in (".jpg", ".jpeg"):
                from PIL import Image
                tmp_jpg = target.with_name(f".{target.stem}.{uuid.uuid4().hex[:8]}.cover.jpg")
                with Image.open(cpath) as im:
                    im.convert("RGB").save(tmp_jpg, format="JPEG", quality=93)
                cpath = tmp_jpg
            run_ffmpeg(
                [
                    "-y",
                    "-i", str(target),
                    "-i", str(cpath),
                    "-map", "0:v:0",
                    "-map", "0:a?",
                    "-map", "1:v:0",
                    "-c:v:0", "copy",
                    "-c:a", "copy",
                    "-c:v:1", "mjpeg",
                    "-disposition:v:1", "attached_pic",
                    "-map_metadata", "-1",
                    "-movflags", "+faststart",
                    str(tmp_mp4),
                ],
                timeout=120.0,
            )
        else:
            run_ffmpeg(
                [
                    "-y",
                    "-i", str(target),
                    "-map", "0:v:0",
                    "-map", "0:a?",
                    "-c", "copy",
                    "-map_metadata", "-1",
                    "-movflags", "+faststart",
                    str(tmp_mp4),
                ],
                timeout=120.0,
            )
        os.replace(str(tmp_mp4), str(target))
        return str(target)
    finally:
        tmp_mp4.unlink(missing_ok=True)
        if tmp_jpg is not None:
            tmp_jpg.unlink(missing_ok=True)


def _robust_rmtree(path: Path) -> bool:
    """Delete a directory tree with 5 retries on Windows to handle delayed FFmpeg handle release."""
    def _onexc(func, p_str, _exc):
        try:
            os.chmod(p_str, stat.S_IWRITE)
            func(p_str)
        except OSError:
            pass

    rm_kw = {"onexc": _onexc} if sys.version_info >= (3, 12) else {"onerror": _onexc}
    for delay in (0.0, 0.05, 0.12, 0.25, 0.45):
        if delay > 0:
            time.sleep(delay)
        try:
            if not path.exists() or path.is_symlink():
                return True
            shutil.rmtree(path, **rm_kw)
            if not path.exists():
                return True
        except OSError:
            continue
    shutil.rmtree(path, ignore_errors=True)
    return not path.exists()


def _latest_tree_mtime(folder: Path) -> float:
    latest = folder.stat().st_mtime
    try:
        for entry in os.scandir(folder):
            try:
                latest = max(latest, entry.stat(follow_symlinks=False).st_mtime)
            except OSError:
                continue
    except OSError:
        pass
    return latest


def sweep_stale_workdirs(max_idle_sec: float = 600.0) -> int:
    """Remove inactive render directories under `DATA / 'render-work'` idle for more than `max_idle_sec`."""
    base = DATA / "render-work"
    if not base.is_dir():
        return 0
    now = time.time()
    removed = 0
    with _WORKDIR_LOCK:
        active_snapshot = set(_ACTIVE_WORKDIRS)

    for child in list(base.iterdir()):
        try:
            norm = os.path.normcase(str(child.resolve()))
            if norm in active_snapshot:
                continue
            if child.is_dir() and not child.is_symlink():
                if (now - _latest_tree_mtime(child)) > float(max_idle_sec):
                    if _robust_rmtree(child):
                        removed += 1
            elif child.is_file() and (now - child.stat().st_mtime) > float(max_idle_sec):
                child.unlink(missing_ok=True)
                removed += 1
        except OSError:
            continue
    return removed


@contextmanager
def managed_temp_workdir(prefix: str = "guashop-render-") -> Iterator[Path]:
    """Context manager creating an isolated workdir under `DATA / 'render-work'`, sweeping stale `>600s` dirs and cleaning up on exit."""
    base = DATA / "render-work"
    base.mkdir(parents=True, exist_ok=True)
    sweep_stale_workdirs(max_idle_sec=600.0)

    workdir = Path(tempfile.mkdtemp(prefix=str(prefix or "guashop-render-"), dir=str(base))).resolve()
    norm = os.path.normcase(str(workdir))
    with _WORKDIR_LOCK:
        _ACTIVE_WORKDIRS.add(norm)
    try:
        yield workdir
    finally:
        with _WORKDIR_LOCK:
            _ACTIVE_WORKDIRS.discard(norm)
        _robust_rmtree(workdir)
