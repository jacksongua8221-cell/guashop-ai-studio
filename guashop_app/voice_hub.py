"""Voice Hub (`voice_hub.py`) for 瓜瓜带货大师.

Provides:
1. 3-tier flexible detection & zero-touch reuse of peer 《瓜瓜剪辑大师》 Qwen3-TTS (`127.0.0.1:18629`
   or `GUAGUA_PEER_ROOT / "voice_service" / "server.py"`) with 300s idle auto-shutdown for spawned servers.
2. Unified 9-provider TTS synthesis (`auto_qwen_or_edge`, `qwen_local`, `cosyvoice`, `gptsovits`,
   `minimax`, `volcengine`, `aliyun`, `edge`, `import_audio`) with zero-shot cloned voice management.
3. E-commerce pace speedup (`rate_pct`) & sample-accurate RMS Breath-Pause Trimming (`trim_breath_pauses`).
4. Isolated-subprocess `faster_whisper` ASR alignment (`align_subtitles`) with peer model cache reuse,
   classic silence hallucination filtering, and typo-free ground-truth `script_text` character alignment.
"""
from __future__ import annotations

import asyncio
import atexit
import base64
import ctypes
from difflib import SequenceMatcher
import hashlib
import inspect
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import urlparse
import uuid
import wave

import requests

from .config import DATA, GUAGUA_PEER_ROOT, ROOT, Store, atomic_json, now_iso

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000 if os.name == "nt" else 0)
QWEN_LOCAL_PORT = int(os.environ.get("GUAGUA_VOICE_PORT", "18629"))
QWEN_LOCAL_ENDPOINT = f"http://127.0.0.1:{QWEN_LOCAL_PORT}"
LOCAL_QWEN_IDLE_TIMEOUT_SEC = 300.0
PEER_BUILTIN_GUOFENG_ID = "f5a8f63b910f462e8fd1a59fa131f5d3"

_MASKED_SECRET_RE = re.compile(r"^\*{6,64}$")

SPEECH_PROVIDERS: dict[str, dict[str, Any]] = {
    "auto_qwen_or_edge": {
        "id": "auto_qwen_or_edge",
        "label": "智能路由（克隆优先Qwen / 常规极速Edge）",
        "endpoint": "",
        "model": "auto",
        "voice_id": "zh-CN-XiaoxiaoNeural",
        "rate": True,
        "clone": True,
        "requires_key": False,
    },
    "qwen_local": {
        "id": "qwen_local",
        "label": "Qwen3-TTS 本地零样本克隆",
        "endpoint": QWEN_LOCAL_ENDPOINT,
        "model": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        "voice_id": "",
        "rate": False,
        "clone": True,
        "requires_key": False,
    },
    "cosyvoice": {
        "id": "cosyvoice",
        "label": "CosyVoice 本地零样本服务",
        "endpoint": "http://127.0.0.1:50000",
        "model": "Fun-CosyVoice3-0.5B-2512",
        "voice_id": "",
        "sample_rate": 24000,
        "rate": False,
        "clone": True,
        "requires_key": False,
    },
    "gptsovits": {
        "id": "gptsovits",
        "label": "GPT-SoVITS 本地 api_v2",
        "endpoint": "http://127.0.0.1:9880",
        "model": "api_v2",
        "voice_id": "",
        "rate": True,
        "clone": True,
        "requires_key": False,
    },
    "minimax": {
        "id": "minimax",
        "label": "MiniMax 语音合成 API",
        "endpoint": "https://api.minimax.cn",
        "model": "speech-2.8-hd",
        "voice_id": "male-qn-qingse",
        "rate": True,
        "clone": True,
        "requires_key": True,
    },
    "volcengine": {
        "id": "volcengine",
        "label": "火山 / 豆包语音 API",
        "endpoint": "https://openspeech.bytedance.com",
        "model": "seed-tts-2.0",
        "resource_id": "seed-tts-2.0",
        "voice_id": "zh_female_vv_uranus_bigtts",
        "app_id": "",
        "auth_mode": "api_key",
        "rate": True,
        "clone": False,
        "requires_key": True,
    },
    "aliyun": {
        "id": "aliyun",
        "label": "阿里百炼语音 API",
        "endpoint": "https://dashscope.aliyuncs.com",
        "model": "qwen-audio-3.1-tts-flash",
        "voice_id": "longanhuan_v3.1",
        "workspace": "",
        "rate": True,
        "clone": True,
        "requires_key": True,
    },
    "edge": {
        "id": "edge",
        "label": "Edge 极速带货在线朗读",
        "endpoint": "",
        "model": "edge-tts",
        "voice_id": "zh-CN-XiaoxiaoNeural",
        "rate": True,
        "clone": False,
        "requires_key": False,
    },
    "import_audio": {
        "id": "import_audio",
        "label": "导入已有配音音频",
        "endpoint": "",
        "model": "import_audio",
        "voice_id": "",
        "rate": False,
        "clone": False,
        "requires_key": False,
    },
}

BUILTIN_EDGE_VOICES: list[dict[str, Any]] = [
    {"id": "zh-CN-XiaoxiaoNeural", "name": "晓晓 · 亲切自然带货女声（默认）", "provider": "edge", "gender": "female", "clone": False, "builtin": True},
    {"id": "zh-CN-YunxiNeural", "name": "云希 · 阳光干练种草男声", "provider": "edge", "gender": "male", "clone": False, "builtin": True},
    {"id": "zh-CN-XiaoyiNeural", "name": "晓伊 · 活力甜美导购女声", "provider": "edge", "gender": "female", "clone": False, "builtin": True},
    {"id": "zh-CN-YunjianNeural", "name": "云健 · 沉稳硬核测评男声", "provider": "edge", "gender": "male", "clone": False, "builtin": True},
    {"id": "zh-CN-liaoning-XiaobeiNeural", "name": "晓北 · 东北爽朗接地气女声", "provider": "edge", "gender": "female", "clone": False, "builtin": True},
    {"id": "zh-CN-shaanxi-XiaoniNeural", "name": "晓妮 · 陕西方言亲和女声", "provider": "edge", "gender": "female", "clone": False, "builtin": True},
]

WHISPER_HALLUCINATION_SUBSTRINGS: tuple[str, ...] = (
    "字幕志愿者",
    "杨茜茜",
    "amara.org",
    "优优独播剧场",
    "字幕由",
    "明镜与点点",
    "请不吝点赞",
    "点赞订阅",
    "订阅频道",
    "感谢观看",
    "谢谢观看",
    "以下是普通话短视频口播文案",
    "使用标准简体中文",
)

_QWEN_LOCK = threading.RLock()
_QWEN_ACTIVITY_LOCK = threading.Lock()
_SPAWNED_QWEN_PROC: subprocess.Popen | None = None
_LAST_QWEN_ACTIVITY_MONO: float = time.monotonic()
_ACTIVE_QWEN_CALLS: int = 0
_QWEN_WATCHDOG_THREAD: threading.Thread | None = None
_FFMPEG_CACHED: str | None = None


def _current_peer_root() -> Path:
    env_override = os.environ.get("GUAGUA_PEER_ROOT", "").strip()
    if env_override:
        return Path(env_override)
    return Path(GUAGUA_PEER_ROOT)


def _decrypt_peer_dpapi_blob(raw_token: str) -> str:
    """Read-only decrypt a DPAPI secret stored by peer 《瓜瓜剪辑大师》 (`data/private/secrets.json`)."""
    tok = str(raw_token or "").strip()
    if not tok:
        return ""
    if tok.startswith("b64:"):
        try:
            return base64.b64decode(tok[4:]).decode("utf-8")
        except Exception:
            return ""
    if tok.startswith("dpapi:"):
        tok = tok[6:]
    if os.name != "nt":
        return ""
    try:
        raw = base64.b64decode(tok)
    except Exception:
        return ""

    class _Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    buf = ctypes.create_string_buffer(raw, len(raw))
    src = _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    dst = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        return ""
    try:
        return ctypes.string_at(dst.data, dst.size).decode("utf-8")
    except Exception:
        return ""
    finally:
        ctypes.windll.kernel32.LocalFree(dst.data)


def read_peer_secret_readonly(secret_name: str, peer_root: Path | None = None) -> str:
    """Read-only lookup of a peer DPAPI secret without ever modifying the peer directory."""
    pr = Path(peer_root) if peer_root is not None else _current_peer_root()
    sec_file = pr / "data" / "private" / "secrets.json"
    if not sec_file.is_file():
        return ""
    try:
        obj = json.loads(sec_file.read_text(encoding="utf-8"))
        if not isinstance(obj, dict):
            return ""
        enc = obj.get(secret_name, "")
        return _decrypt_peer_dpapi_blob(enc) if enc else ""
    except Exception:
        return ""


def _qwen_auth_headers(peer_root: Path | None = None) -> dict[str, str]:
    tok = os.environ.get("GUAGUA_QWEN_TOKEN", "").strip() or read_peer_secret_readonly("qwen_local", peer_root)
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def _resolve_peer_qwen_python(peer_root: Path) -> Path | None:
    """Resolve the Python executable capable of running `voice_service/server.py` (checks local `DATA` first, then peer)."""
    for rt_cfg in (DATA / "local-runtime-paths.json", peer_root / "data" / "local-runtime-paths.json"):
        if rt_cfg.is_file():
            try:
                cfg = json.loads(rt_cfg.read_text(encoding="utf-8"))
                if isinstance(cfg, dict):
                    custom_py = str(cfg.get("qwen_venv_python") or "").strip()
                    if custom_py and Path(custom_py).is_file():
                        return Path(custom_py)
            except Exception:
                pass
    for venv_py in (
        ROOT / ".voice-venv" / "Scripts" / "python.exe",
        peer_root / ".voice-venv" / "Scripts" / "python.exe",
        peer_root / ".venv" / "Scripts" / "python.exe",
    ):
        if venv_py.is_file():
            return venv_py
    return None


def _resolve_peer_qwen_hf_home(peer_root: Path) -> Path:
    for rt_cfg in (DATA / "local-runtime-paths.json", peer_root / "data" / "local-runtime-paths.json"):
        if rt_cfg.is_file():
            try:
                cfg = json.loads(rt_cfg.read_text(encoding="utf-8"))
                if isinstance(cfg, dict):
                    custom_hf = str(cfg.get("qwen_hf_home") or "").strip()
                    if custom_hf and Path(custom_hf).exists():
                        return Path(custom_hf)
            except Exception:
                pass
    self_hub = ROOT / "models" / "voice-hub"
    if self_hub.is_dir():
        return self_hub
    return peer_root / "models" / "voice-hub"


def resolve_ffmpeg_exe() -> str:
    """Locate a working `ffmpeg` executable across env, PATH, peer runtime, or `imageio_ffmpeg`."""
    global _FFMPEG_CACHED
    if _FFMPEG_CACHED and Path(_FFMPEG_CACHED).is_file():
        return _FFMPEG_CACHED
    env_bin = os.environ.get("FFMPEG_BINARY", "").strip()
    if env_bin and Path(env_bin).is_file():
        _FFMPEG_CACHED = env_bin
        return env_bin
    which_hit = shutil.which("ffmpeg")
    if which_hit:
        _FFMPEG_CACHED = which_hit
        return which_hit
    pr = _current_peer_root()
    rt_dir = pr / "runtime"
    if rt_dir.is_dir():
        for exe in rt_dir.rglob("ffmpeg.exe" if os.name == "nt" else "ffmpeg"):
            if exe.is_file():
                _FFMPEG_CACHED = str(exe)
                return _FFMPEG_CACHED
    try:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        if ff and Path(ff).is_file():
            _FFMPEG_CACHED = ff
            return ff
    except Exception:
        pass
    raise RuntimeError("未找到可用的 FFmpeg 可执行文件，请检查运行环境")


def _run_ffmpeg(args: list[Any], *, timeout: float = 120.0) -> None:
    cmd = [resolve_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", *[str(a) for a in args]]
    res = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )
    if res.returncode != 0:
        err_tail = (res.stderr or res.stdout or "").strip()[-320:]
        raise RuntimeError(f"音频处理失败（FFmpeg 退出码 {res.returncode}）：{err_tail}")


def _probe_audio_duration_sec(audio_path: str | Path) -> float:
    p = Path(audio_path)
    if not p.is_file() or p.stat().st_size == 0:
        raise ValueError(f"音频文件不存在或为空：{p}")
    if p.suffix.lower() == ".wav":
        try:
            with wave.open(str(p), "rb") as wf:
                rate = wf.getframerate()
                if rate > 0:
                    return round(wf.getnframes() / float(rate), 4)
        except Exception:
            pass
    try:
        import av
        with av.open(str(p)) as container:
            if container.duration:
                return round(float(container.duration) / 1_000_000.0, 4)
            for stream in container.streams.audio:
                if stream.duration and stream.time_base:
                    return round(float(stream.duration * stream.time_base), 4)
    except Exception:
        pass
    res = subprocess.run(
        [resolve_ffmpeg_exe(), "-hide_banner", "-i", str(p)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15.0,
        creationflags=CREATE_NO_WINDOW,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", (res.stderr or "") + "\n" + (res.stdout or ""))
    if m:
        return round(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)), 4)
    raise ValueError(f"无法读取音频时长：{p.name}")


def _touch_qwen_activity() -> None:
    global _LAST_QWEN_ACTIVITY_MONO
    with _QWEN_ACTIVITY_LOCK:
        _LAST_QWEN_ACTIVITY_MONO = time.monotonic()


def _kill_process_tree(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    creationflags=CREATE_NO_WINDOW,
                )
            if proc.poll() is None:
                proc.kill()
        proc.wait(timeout=3)
    except Exception:
        pass


def stop_spawned_local_qwen() -> bool:
    """Terminate ONLY a `voice_service/server.py` child process spawned by `guashop`."""
    global _SPAWNED_QWEN_PROC
    with _QWEN_LOCK:
        proc = _SPAWNED_QWEN_PROC
        _SPAWNED_QWEN_PROC = None
    if proc is not None and proc.poll() is None:
        _kill_process_tree(proc)
        return True
    return False


atexit.register(stop_spawned_local_qwen)


def _ensure_qwen_idle_watchdog() -> None:
    global _QWEN_WATCHDOG_THREAD
    with _QWEN_ACTIVITY_LOCK:
        if _QWEN_WATCHDOG_THREAD is not None and _QWEN_WATCHDOG_THREAD.is_alive():
            return

        def _loop() -> None:
            while True:
                time.sleep(15.0)
                with _QWEN_LOCK:
                    proc = _SPAWNED_QWEN_PROC
                if proc is None or proc.poll() is not None:
                    return
                with _QWEN_ACTIVITY_LOCK:
                    busy = _ACTIVE_QWEN_CALLS > 0
                    idle_sec = time.monotonic() - _LAST_QWEN_ACTIVITY_MONO
                if not busy and idle_sec >= LOCAL_QWEN_IDLE_TIMEOUT_SEC:
                    stop_spawned_local_qwen()
                    return

        _QWEN_WATCHDOG_THREAD = threading.Thread(
            target=_loop,
            name="guashop-qwen-idle-watchdog",
            daemon=True,
        )
        _QWEN_WATCHDOG_THREAD.start()


def probe_local_qwen_status() -> dict[str, Any]:
    """3-tier flexible detection of local Qwen3-TTS service:
    Tier 1: Live `http://127.0.0.1:18629/health` (1.2s timeout) -> `reused_live_18629`
    Tier 2: `GUAGUA_PEER_ROOT/voice_service/server.py` + peer venv Python exist -> `reusable_peer_install`
    Tier 3: Not installed on this PC -> `cloud_fallback`
    """
    peer_root = _current_peer_root()
    endpoint = os.environ.get("GUAGUA_QWEN_ENDPOINT", QWEN_LOCAL_ENDPOINT).strip().rstrip("/")
    headers = _qwen_auth_headers(peer_root)
    try:
        resp = requests.get(f"{endpoint}/health", headers=headers, timeout=1.2, allow_redirects=False)
        try:
            if 200 <= resp.status_code < 300:
                detail = resp.json() if "json" in str(resp.headers.get("Content-Type", "")).lower() else {}
                return {
                    "available": True,
                    "running": True,
                    "mode": "reused_live_18629",
                    "endpoint": endpoint,
                    "detail": detail if isinstance(detail, dict) else {},
                }
        finally:
            resp.close()
    except Exception:
        pass

    server_py = peer_root / "voice_service" / "server.py"
    peer_venv_py = peer_root / ".venv" / "Scripts" / "python.exe"
    peer_voice_py = peer_root / ".voice-venv" / "Scripts" / "python.exe"
    if server_py.is_file() and (peer_venv_py.is_file() or peer_voice_py.is_file()):
        return {
            "available": True,
            "running": False,
            "mode": "reusable_peer_install",
            "peer_root": str(peer_root),
            "endpoint": endpoint,
        }

    return {
        "available": False,
        "running": False,
        "mode": "cloud_fallback",
    }


def ensure_local_qwen_started(timeout: float = 45.0) -> dict[str, Any]:
    """Ensure `127.0.0.1:18629` is online: return immediately on Tier 1, or spawn detached on Tier 2."""
    global _SPAWNED_QWEN_PROC
    with _QWEN_LOCK:
        status = probe_local_qwen_status()
        if status.get("running"):
            _touch_qwen_activity()
            return {**status, "ok": True, "already_running": True}
        if not status.get("available"):
            return {**status, "ok": False, "error": "本机未安装 Qwen3-TTS 本地语音环境，已自动启用云端/基础配音回退"}

        peer_root = Path(status.get("peer_root") or _current_peer_root())
        server_py = peer_root / "voice_service" / "server.py"
        py_exe = _resolve_peer_qwen_python(peer_root)
        if py_exe is None or not server_py.is_file():
            return {"available": False, "running": False, "mode": "cloud_fallback", "ok": False}

        spawned_now = False
        if _SPAWNED_QWEN_PROC is None or _SPAWNED_QWEN_PROC.poll() is not None:
            env = os.environ.copy()
            env.update(
                HF_HOME=str(_resolve_peer_qwen_hf_home(peer_root)),
                HF_HUB_DISABLE_SYMLINKS_WARNING="1",
                PYTHONUTF8="1",
                OPENBLAS_NUM_THREADS="1",
                OMP_NUM_THREADS="2",
                MKL_NUM_THREADS="2",
                PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True",
                GUAGUA_VOICE_PORT=str(QWEN_LOCAL_PORT),
            )
            flags = CREATE_NO_WINDOW | (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0)
            _SPAWNED_QWEN_PROC = subprocess.Popen(
                [str(py_exe), str(server_py)],
                cwd=str(peer_root),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            spawned_now = True
            _touch_qwen_activity()
            _ensure_qwen_idle_watchdog()

        deadline = time.monotonic() + max(1.0, float(timeout))
        while time.monotonic() < deadline:
            cur = probe_local_qwen_status()
            if cur.get("running"):
                _touch_qwen_activity()
                return {**cur, "ok": True, "spawned": spawned_now}
            if _SPAWNED_QWEN_PROC is not None and _SPAWNED_QWEN_PROC.poll() is not None:
                rc = _SPAWNED_QWEN_PROC.returncode
                _SPAWNED_QWEN_PROC = None
                raise RuntimeError(f"本地 Qwen3-TTS 服务启动异常退出（退出码 {rc}）")
            time.sleep(0.25)

        raise TimeoutError(f"本地 Qwen3-TTS 服务在 {timeout:g} 秒内未就绪")


def _atempo_filter_chain(speed_ratio: float) -> str:
    """Build valid FFmpeg `atempo` chain (`0.5`..`2.0` per stage) for any positive `speed_ratio`."""
    ratio = max(0.35, min(3.5, float(speed_ratio)))
    stages: list[str] = []
    while ratio > 2.0 + 1e-6:
        stages.append("atempo=2.0")
        ratio /= 2.0
    while ratio < 0.5 - 1e-6:
        stages.append("atempo=0.5")
        ratio /= 0.5
    if abs(ratio - 1.0) >= 0.005 or not stages:
        stages.append(f"atempo={ratio:.4f}")
    return ",".join(stages)


def trim_audio_breath_pauses(wav_path: str | Path, *, max_pause_ms: int = 140) -> dict[str, Any]:
    """Compress internal dead-air / breath pauses exceeding `max_pause_ms` using a 10ms NumPy RMS
    envelope with smooth cosine crossfades so e-commerce narration sounds snappy without clicks."""
    p = Path(wav_path)
    cap_ms = max(40, int(max_pause_ms))
    try:
        import numpy as np
        with wave.open(str(p), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            n_frames = wf.getnframes()
            raw_bytes = wf.readframes(n_frames)
        if sampwidth != 2 or sr <= 0 or n_frames == 0:
            raise ValueError("non-s16le wav")

        samples = np.frombuffer(raw_bytes, dtype="<i2")
        if n_channels > 1:
            mono = samples.reshape(-1, n_channels).astype(np.float32).mean(axis=1)
        else:
            mono = samples.astype(np.float32)

        orig_dur = len(mono) / float(sr)
        win = max(1, sr // 100)  # 10ms window
        n_wins = len(mono) // win
        if n_wins < 8:
            return {"duration_sec": round(orig_dur, 4), "trimmed_ms": 0.0}

        framed = mono[: n_wins * win].reshape(n_wins, win)
        rms = np.sqrt(np.mean(framed * framed, axis=1))
        p90 = float(np.percentile(rms, 90))
        if p90 < 60.0:
            return {"duration_sec": round(orig_dur, 4), "trimmed_ms": 0.0}

        silence_thresh = max(110.0, min(520.0, p90 * 0.065))
        is_silent = rms < silence_thresh

        # Locate first and last voiced 10ms windows
        voiced_idx = np.flatnonzero(~is_silent)
        if len(voiced_idx) == 0:
            return {"duration_sec": round(orig_dur, 4), "trimmed_ms": 0.0}

        lead_keep_wins = max(1, min(4, cap_ms // 30))   # ~30-40ms leading pad
        trail_keep_wins = max(2, min(6, cap_ms // 20))  # ~50-60ms trailing pad
        cap_wins = max(4, int(round(cap_ms / 10.0)))

        start_win = max(0, int(voiced_idx[0]) - lead_keep_wins)
        end_win = min(n_wins, int(voiced_idx[-1]) + 1 + trail_keep_wins)

        fade_samples = min(win, max(16, sr // 125))  # ~8ms smooth splice crossfade
        fade_out = np.linspace(1.0, 0.0, fade_samples, dtype=np.float32)
        fade_in = 1.0 - fade_out

        chunks: list[np.ndarray] = []
        idx = start_win
        while idx < end_win:
            if not is_silent[idx]:
                j = idx + 1
                while j < end_win and not is_silent[j]:
                    j += 1
                chunks.append(mono[idx * win : j * win])
                idx = j
            else:
                j = idx + 1
                while j < end_win and is_silent[j]:
                    j += 1
                run_wins = j - idx
                if run_wins <= cap_wins:
                    chunks.append(mono[idx * win : j * win])
                else:
                    half_a = cap_wins // 2
                    half_b = cap_wins - half_a
                    seg_a = mono[idx * win : (idx + half_a) * win].copy()
                    seg_b = mono[(j - half_b) * win : j * win].copy()
                    if len(seg_a) >= fade_samples and len(seg_b) >= fade_samples:
                        tail_a = seg_a[-fade_samples:] * fade_out + seg_b[:fade_samples] * fade_in
                        seg_a[-fade_samples:] = tail_a
                        seg_b = seg_b[fade_samples:]
                    chunks.append(seg_a)
                    if len(seg_b) > 0:
                        chunks.append(seg_b)
                idx = j

        if end_win >= n_wins and len(mono) > n_wins * win and (len(voiced_idx) and int(voiced_idx[-1]) >= n_wins - 2):
            chunks.append(mono[n_wins * win :])

        out_arr = np.concatenate(chunks) if chunks else mono
        out_i16 = np.clip(np.round(out_arr), -32768, 32767).astype("<i2")
        new_dur = len(out_i16) / float(sr)
        trimmed_ms = max(0.0, (orig_dur - new_dur) * 1000.0)

        tmp_wav = p.with_name(f".{p.name}.{uuid.uuid4().hex[:8]}.trim.wav")
        with wave.open(str(tmp_wav), "wb") as wf_out:
            wf_out.setnchannels(1)
            wf_out.setsampwidth(2)
            wf_out.setframerate(sr)
            wf_out.writeframes(out_i16.tobytes())
        os.replace(str(tmp_wav), str(p))
        return {"duration_sec": round(new_dur, 4), "trimmed_ms": round(trimmed_ms, 1)}
    except Exception:
        # Fallback to FFmpeg silenceremove if wave/numpy could not parse input directly
        tmp_ff = p.with_name(f".{p.name}.{uuid.uuid4().hex[:8]}.fftrim.wav")
        stop_dur = f"{max(0.05, cap_ms / 1000.0):.3f}"
        try:
            orig_dur = _probe_audio_duration_sec(p)
            _run_ffmpeg([
                "-i", p,
                "-af", f"silenceremove=start_periods=1:start_duration=0.03:start_threshold=-45dB:stop_periods=-1:stop_duration={stop_dur}:stop_threshold=-45dB",
                "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", "-y", tmp_ff,
            ])
            os.replace(str(tmp_ff), str(p))
            new_dur = _probe_audio_duration_sec(p)
            return {"duration_sec": round(new_dur, 4), "trimmed_ms": round(max(0.0, (orig_dur - new_dur) * 1000.0), 1)}
        finally:
            tmp_ff.unlink(missing_ok=True)


def _synthesize_deterministic_tone_wav(text: str, out_wav: Path, *, rate_pct: int = 15) -> None:
    """Offline fallback generator producing a clean multi-syllable speech-like harmonic WAV."""
    sr = 24000
    clean = re.sub(r"\s+", "", str(text or "")) or "测试语音"
    speed = max(0.6, min(2.0, 1.0 + float(rate_pct) / 100.0))
    char_dur = 0.165 / speed
    pause_chars = set("，,。！？!?；;：:、\n")

    frames = bytearray()
    phase = 0.0
    for idx, ch in enumerate(clean):
        if ch in pause_chars:
            n_sil = int(sr * 0.12)
            frames.extend(b"\x00\x00" * n_sil)
            continue
        n_samp = max(480, int(sr * char_dur))
        f0 = 185.0 + ((ord(ch) + idx * 17) % 55)
        for i in range(n_samp):
            env = 1.0
            attack = min(240, n_samp // 5)
            release = min(360, n_samp // 4)
            if i < attack:
                env = i / float(max(1, attack))
            elif i > n_samp - release:
                env = (n_samp - i) / float(max(1, release))
            phase += 2.0 * math.pi * f0 / sr
            val = (0.62 * math.sin(phase) + 0.25 * math.sin(2.0 * phase) + 0.13 * math.sin(3.0 * phase)) * env
            s16 = max(-32000, min(32000, int(val * 9500)))
            frames.extend(struct.pack("<h", s16))
        frames.extend(b"\x00\x00" * int(sr * 0.015))

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


def _synthesize_windows_sapi_wav(text: str, out_wav: Path, *, rate_pct: int = 15) -> bool:
    """Offline Windows SAPI SpeechSynthesizer fallback before synthetic harmonic tone."""
    if os.name != "nt":
        return False
    sapi_rate = max(-5, min(8, int(round(rate_pct / 12.0))))
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
        tf.write(text)
        txt_file = Path(tf.name)
    try:
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {sapi_rate}; "
            "$zh = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'zh*' } | Select-Object -First 1; "
            "if ($zh) { $s.SelectVoice($zh.VoiceInfo.Name) }; "
            f"$txt = [System.IO.File]::ReadAllText('{str(txt_file).replace(chr(39), chr(39)*2)}', [System.Text.Encoding]::UTF8); "
            f"$s.SetOutputToWaveFile('{str(out_wav).replace(chr(39), chr(39)*2)}'); "
            "$s.Speak($txt); $s.Dispose()"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30.0,
            creationflags=CREATE_NO_WINDOW,
        )
        return res.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 256
    except Exception:
        return False
    finally:
        txt_file.unlink(missing_ok=True)


def _is_hallucinated_segment(text: str) -> bool:
    clean = re.sub(r"\s+", "", str(text or "")).strip()
    if not clean:
        return True
    low = clean.lower()
    if any(pat in low for pat in WHISPER_HALLUCINATION_SUBSTRINGS):
        return True
    if re.search(r"(.)\1{5,}", clean):
        return True
    return False


def _split_script_into_clauses(script_text: str, max_chars: int = 13) -> list[str]:
    """Split ground-truth `script_text` into crisp e-commerce subtitle cues (`<= max_chars` chars)."""
    cap = max(4, int(max_chars))
    raw = str(script_text or "").strip()
    if not raw:
        return []

    major_parts = [
        p.strip()
        for p in re.split(r"[。！？!?；;，,、：\r\n]+", raw)
        if p and p.strip()
    ]
    cues: list[str] = []
    break_tokens = ("但是", "而且", "所以", "不仅", "关键是", "尤其是", "只要", "直接", "其实", "哪怕", "现在", "因为", "或者")

    def _chunk_clause(clause: str) -> None:
        s = re.sub(r"^[“”\"'‘’（）()【】\[\]—\-·\s]+|[“”\"'‘’（）()【】\[\]—\-·\s]+$", "", clause).strip()
        if not s:
            return
        while len(s) > cap:
            best_pos = -1
            # Prefer natural conjunction/particle breaks inside [3, cap]
            for tok in break_tokens:
                pos = s.find(tok, 3, cap + 1)
                if pos != -1 and abs(pos - cap // 2) < abs(best_pos - cap // 2):
                    best_pos = pos
            if best_pos == -1:
                for p_ch in ("的", "了", "着", "呢", "啊", "呀", "吧"):
                    pos = s.rfind(p_ch, 3, cap)
                    if pos != -1 and (len(s) - (pos + 1)) >= 3:
                        best_pos = pos + 1
                        break
            if best_pos == -1:
                for adv_ch in ("都", "把", "就", "还", "也", "给", "和", "跟", "在", "才", "更"):
                    pos = s.rfind(adv_ch, 4, cap + 1)
                    if pos != -1 and (len(s) - pos) >= 4:
                        best_pos = pos
                        break
            if best_pos <= 0:
                best_pos = cap
                # Avoid splitting ASCII numbers/units (e.g. `40度`, `5000mAh`) in half
                while best_pos > 3 and s[best_pos - 1].isascii() and s[best_pos - 1].isalnum() and s[best_pos].isascii() and s[best_pos].isalnum():
                    best_pos -= 1
            head = s[:best_pos].strip()
            if head:
                cues.append(head)
            s = s[best_pos:].strip()
        if s:
            cues.append(s)

    for part in major_parts:
        _chunk_clause(part)
    return cues


def _align_script_clauses_to_words(
    clauses: list[str],
    words: list[dict[str, Any]],
    total_duration: float,
) -> list[dict[str, Any]]:
    """Map exact characters of `clauses` onto detected Whisper word timestamps with zero typos."""
    if not clauses:
        return []
    dur = max(0.2, float(total_duration or 0.0))

    # Build flat script character list with clause membership
    script_chars: list[str] = []
    clause_ranges: list[tuple[int, int, str]] = []
    for cl in clauses:
        c0 = len(script_chars)
        for ch in cl:
            script_chars.append(ch.lower())
        c1 = len(script_chars)
        if c1 > c0:
            clause_ranges.append((c0, c1, cl))

    total_chars = len(script_chars)
    if total_chars == 0:
        return []

    # Expand Whisper words into per-character acoustic time intervals
    asr_chars: list[str] = []
    asr_times: list[tuple[float, float]] = []
    for w in words:
        w_txt = re.sub(r"[\s，,。！？!?；;：:、“”\"'‘’（）()【】\[\]—\-·]+", "", str(w.get("text") or ""))
        if not w_txt:
            continue
        ws = max(0.0, float(w["start"]))
        we = max(ws + 0.02, float(w["end"]))
        step = (we - ws) / len(w_txt)
        for i, ch in enumerate(w_txt):
            asr_chars.append(ch.lower())
            asr_times.append((ws + i * step, ws + (i + 1) * step))

    char_times: list[tuple[float, float] | None] = [None] * total_chars

    if asr_chars:
        matcher = SequenceMatcher(None, script_chars, asr_chars, autojunk=False)
        blocks = [b for b in matcher.get_matching_blocks() if b.size > 0]

        for b in blocks:
            for k in range(b.size):
                char_times[b.a + k] = asr_times[b.b + k]

        speech_start = asr_times[0][0]
        speech_end = max(speech_start + 0.15, min(dur, asr_times[-1][1]))

        # Interpolate unmatched runs smoothly between matched acoustic anchors
        i = 0
        while i < total_chars:
            if char_times[i] is not None:
                i += 1
                continue
            j = i + 1
            while j < total_chars and char_times[j] is None:
                j += 1
            left_t = char_times[i - 1][1] if i > 0 and char_times[i - 1] is not None else speech_start
            if j < total_chars and char_times[j] is not None:
                right_t = char_times[j][0]
            else:
                right_t = speech_end
            if right_t <= left_t + 0.02 * (j - i):
                right_t = min(dur, left_t + max(0.06, 0.08 * (j - i)))
            span = max(0.02, right_t - left_t)
            step = span / (j - i)
            for k in range(i, j):
                s_t = left_t + (k - i) * step
                e_t = left_t + (k - i + 1) * step
                char_times[k] = (s_t, e_t)
            i = j
    else:
        # Fallback proportional distribution across audio duration
        step = dur / total_chars
        for idx in range(total_chars):
            char_times[idx] = (idx * step, (idx + 1) * step)

    cues_out: list[dict[str, Any]] = []
    prev_end = 0.0
    for c0, c1, cl_text in clause_ranges:
        t_first = char_times[c0] or (prev_end, prev_end + 0.2)
        t_last = char_times[c1 - 1] or t_first
        start_s = max(prev_end, float(t_first[0]))
        end_s = max(start_s + 0.16, float(t_last[1]))
        if end_s > dur and dur > 0.2:
            end_s = dur
            start_s = min(start_s, max(0.0, dur - 0.12))
        prev_end = end_s
        cues_out.append({
            "start": round(start_s, 3),
            "end": round(end_s, 3),
            "text": cl_text,
        })
    return cues_out


def _group_asr_words_into_cues(words: list[dict[str, Any]], max_chars: int = 13) -> list[dict[str, Any]]:
    """Group raw Whisper word timestamps into crisp `<= max_chars` subtitle cues when `script_text` is omitted."""
    cap = max(4, int(max_chars))
    punct_break_re = re.compile(r"[。！？!?；;，,、：\r\n]")
    strip_punct_re = re.compile(r"^[\s，,。！？!?；;：:、“”\"'‘’]+|[\s，,。！？!?；;：:、“”\"'‘’]+$")

    cues: list[dict[str, Any]] = []
    buf_text = ""
    buf_start: float | None = None
    buf_end: float = 0.0

    def _flush(wrapped_cont: bool = False) -> None:
        nonlocal buf_text, buf_start, buf_end
        clean = strip_punct_re.sub("", buf_text).strip()
        if clean and buf_start is not None and not _is_hallucinated_segment(clean):
            # Enforce hard cap even if a single Whisper token was multi-char
            if len(clean) <= cap:
                cue_d: dict[str, Any] = {
                    "start": round(buf_start, 3),
                    "end": round(max(buf_start + 0.15, buf_end), 3),
                    "text": clean,
                }
                if wrapped_cont:
                    cue_d["wrapped_cont"] = True
                cues.append(cue_d)
            else:
                parts = _split_script_into_clauses(clean, max_chars=cap)
                span = max(0.15, buf_end - buf_start)
                total_len = sum(len(p) for p in parts) or 1
                cur_t = buf_start
                for idx_p, p in enumerate(parts):
                    p_dur = span * (len(p) / total_len)
                    cue_d = {"start": round(cur_t, 3), "end": round(cur_t + p_dur, 3), "text": p}
                    if idx_p < len(parts) - 1 or wrapped_cont:
                        cue_d["wrapped_cont"] = True
                    cues.append(cue_d)
                    cur_t += p_dur
        buf_text = ""
        buf_start = None

    for w in words:
        raw_tok = str(w.get("text") or "")
        ws = max(0.0, float(w.get("start") or 0.0))
        we = max(ws + 0.04, float(w.get("end") or ws + 0.04))
        gap_s = (ws - buf_end) if buf_start is not None else 0.0
        cur_clean = strip_punct_re.sub("", buf_text).strip() if buf_start is not None else ""
        clean_tok = strip_punct_re.sub("", raw_tok)
        if buf_start is not None and (
            gap_s >= 0.22
            or (gap_s >= 0.06 and cur_clean in {"为什么", "为啥", "怎么了", "怎么说", "真的吗", "真的假的"})
            or (len(cur_clean) >= 4 and cur_clean.endswith(("了吧", "了吗", "多少钱", "贵不贵", "好不好", "是不是")) and (gap_s >= 0.04 or clean_tok in {"为什么", "为啥", "为", "哎呦", "哎哟"}))
            or (gap_s >= 0.04 and len(cur_clean) >= 4 and clean_tok in {"为什么", "为啥", "哎呦", "哎哟"})
            or (
                gap_s >= 0.06
                and len(cur_clean) >= 6
                and clean_tok.startswith(("而且", "但是", "所以", "不过", "关键是", "关键它", "不仅", "哪怕", "即使", "就不像", "现在活动"))
            )
        ):
            _flush(wrapped_cont=False)
        if not clean_tok:
            if punct_break_re.search(raw_tok):
                _flush(wrapped_cont=False)
            continue
        candidate = strip_punct_re.sub("", buf_text + raw_tok)
        if buf_start is not None and len(candidate) > cap:
            _flush(wrapped_cont=True)
        if buf_start is None:
            buf_start = ws
        buf_text += raw_tok
        buf_end = we
        if punct_break_re.search(raw_tok):
            _flush(wrapped_cont=False)

    _flush(wrapped_cont=False)
    return cues


class VoiceHub:
    """Unified Speech Synthesis, Cloned Voice Registry, and Isolated Whisper Subtitle Aligner."""

    def __init__(self, store: Store | None = None):
        self.store = store or Store(DATA)
        self.voices_dir = self.store.root / "voices"
        self.voices_dir.mkdir(parents=True, exist_ok=True)

    def get_provider_config(self, provider: str) -> dict[str, Any]:
        pid = "import_audio" if provider == "import" else str(provider or "").strip()
        if pid not in SPEECH_PROVIDERS:
            raise ValueError(f"未知语音服务提供商：{provider}")
        saved_all = self.store.read("voice-providers", {})
        saved = saved_all.get(pid, {}) if isinstance(saved_all, dict) else {}
        cfg = dict(SPEECH_PROVIDERS[pid], **(saved if isinstance(saved, dict) else {}))
        has_key = bool(self.store.secret(f"voice:{pid}")) if cfg.get("requires_key") else True
        cfg["has_key"] = has_key
        return cfg

    def save_provider_config(self, provider: str, config: dict[str, Any] | None = None, api_key: str = "") -> dict[str, Any]:
        pid = "import_audio" if provider == "import" else str(provider or "").strip()
        if pid not in SPEECH_PROVIDERS:
            raise ValueError(f"未知语音服务提供商：{provider}")
        allowed = {"endpoint", "model", "voice_id", "resource_id", "app_id", "workspace", "sample_rate", "auth_mode"}
        clean = {k: v for k, v in (config or {}).items() if k in allowed}
        if "endpoint" in clean:
            clean["endpoint"] = str(clean["endpoint"] or "").strip().rstrip("/")
        raw_key = str(api_key or "").strip()
        if raw_key and not _MASKED_SECRET_RE.fullmatch(raw_key):
            self.store.secret(f"voice:{pid}", raw_key)
        with self.store.lock:
            saved_all = self.store.read("voice-providers", {})
            if not isinstance(saved_all, dict):
                saved_all = {}
            saved_all[pid] = {**(saved_all.get(pid) or {}), **clean}
            self.store.write("voice-providers", saved_all)
        return self.get_provider_config(pid)

    def _discover_peer_cloned_voices(self) -> list[dict[str, Any]]:
        """Read-only discovery of cloned voices in peer 《瓜瓜剪辑大师》 (`assets/voices` + `data/voices`)."""
        pr = _current_peer_root()
        if not pr.is_dir():
            return []
        found: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for root_sub in (pr / "assets" / "voices", pr / "data" / "voices"):
            if not root_sub.is_dir():
                continue
            try:
                subdirs = sorted(
                    root_sub.iterdir(),
                    key=lambda p: (0 if p.name == PEER_BUILTIN_GUOFENG_ID else 1, p.name.casefold()),
                )
            except OSError:
                continue
            for sub in subdirs:
                vj = sub / "voice.json"
                if not sub.is_dir() or not vj.is_file():
                    continue
                try:
                    item = json.loads(vj.read_text(encoding="utf-8"))
                    if not isinstance(item, dict) or not item.get("id"):
                        continue
                    vid = str(item["id"]).strip()
                    if vid in seen_ids:
                        continue
                    raw_aud = str(item.get("audio") or "").strip()
                    aud_p = Path(raw_aud) if raw_aud else (sub / "reference.wav")
                    if not aud_p.is_absolute():
                        aud_p = pr / aud_p
                    if not aud_p.is_file() and (sub / "reference.wav").is_file():
                        aud_p = sub / "reference.wav"
                    if not aud_p.is_file():
                        continue
                    seen_ids.add(vid)
                    transcript = str(item.get("transcript") or item.get("prompt_text") or "").strip()
                    found.append({
                        "id": vid,
                        "name": str(item.get("name") or vid).strip(),
                        "audio": str(aud_p.resolve()),
                        "transcript": transcript,
                        "prompt_text": transcript,
                        "provider": "qwen_local",
                        "source": "peer_guagua",
                        "clone": True,
                        "readonly": True,
                        "remote": dict(item.get("remote") or {}),
                    })
                except Exception:
                    continue
        return found

    def _load_guashop_cloned_voices(self) -> list[dict[str, Any]]:
        saved = self.store.read("voices", [])
        if not isinstance(saved, list):
            saved = []
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for v in saved:
            if not isinstance(v, dict) or not v.get("id"):
                continue
            vid = str(v["id"]).strip()
            aud = Path(str(v.get("audio") or (self.voices_dir / vid / "reference.wav")))
            if not aud.is_file():
                alt = self.voices_dir / vid / "reference.wav"
                if alt.is_file():
                    aud = alt
                else:
                    continue
            seen.add(vid)
            transcript = str(v.get("prompt_text") or v.get("transcript") or "").strip()
            out.append({
                **v,
                "id": vid,
                "audio": str(aud.resolve()),
                "transcript": transcript,
                "prompt_text": transcript,
                "provider": "qwen_local",
                "source": "guashop",
                "clone": True,
                "readonly": False,
                "remote": dict(v.get("remote") or {}),
            })
        # Also pick up any `voices/<id>/voice.json` present on disk
        if self.voices_dir.is_dir():
            for sub in sorted(self.voices_dir.iterdir(), key=lambda p: p.name.casefold()):
                vj = sub / "voice.json"
                if not sub.is_dir() or sub.name in seen or not vj.is_file():
                    continue
                try:
                    v = json.loads(vj.read_text(encoding="utf-8"))
                    aud = Path(str(v.get("audio") or (sub / "reference.wav")))
                    if not aud.is_file() and (sub / "reference.wav").is_file():
                        aud = sub / "reference.wav"
                    if not aud.is_file():
                        continue
                    vid = str(v.get("id") or sub.name).strip()
                    transcript = str(v.get("prompt_text") or v.get("transcript") or "").strip()
                    out.append({
                        **v,
                        "id": vid,
                        "audio": str(aud.resolve()),
                        "transcript": transcript,
                        "prompt_text": transcript,
                        "provider": "qwen_local",
                        "source": "guashop",
                        "clone": True,
                        "readonly": False,
                        "remote": dict(v.get("remote") or {}),
                    })
                except Exception:
                    continue
        return out

    def list_voices_and_providers(self) -> dict[str, Any]:
        """Return all speech providers, built-in Edge presets, custom + peer cloned voices, and live Qwen status."""
        providers_list = [self.get_provider_config(pid) for pid in SPEECH_PROVIDERS]
        provider_map = {p["id"]: p for p in providers_list}
        guashop_clones = self._load_guashop_cloned_voices()
        guashop_ids = {v["id"] for v in guashop_clones}
        peer_clones = [v for v in self._discover_peer_cloned_voices() if v["id"] not in guashop_ids]
        cloned_voices = guashop_clones + peer_clones
        all_voices = list(BUILTIN_EDGE_VOICES) + cloned_voices
        return {
            "providers": providers_list,
            "provider_map": provider_map,
            "voices": all_voices,
            "edge_voices": list(BUILTIN_EDGE_VOICES),
            "cloned_voices": cloned_voices,
            "qwen_status": probe_local_qwen_status(),
        }

    def create_cloned_voice(self, name: str, sample_audio_path: str, prompt_text: str = "") -> dict[str, Any]:
        """Register a reference audio sample into `voices/<id>/reference.wav` (auto-transcribing `prompt_text` via Whisper if omitted)."""
        clean_name = str(name or "").strip()[:60]
        if not clean_name:
            raise ValueError("请填写克隆音色名称")
        src = Path(str(sample_audio_path or "").strip())
        if not src.is_file() or src.stat().st_size == 0:
            raise ValueError(f"参考样音文件不存在或为空：{src}")

        dur = _probe_audio_duration_sec(src)
        if dur < 1.0:
            raise ValueError(f"参考样音时长过短（{dur:.1f}s），请提供 5–15 秒清晰单人语音样音")

        vid = "v_" + uuid.uuid4().hex[:24]
        vdir = self.voices_dir / vid
        vdir.mkdir(parents=True, exist_ok=True)
        ref_wav = vdir / "reference.wav"

        # Normalize to 24kHz mono pcm_s16le WAV, capping >15s samples cleanly at 15.0s
        ff_args: list[Any] = ["-i", src]
        if dur > 15.0:
            ff_args += ["-t", "15.0"]
        ff_args += ["-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", "-y", ref_wav]
        _run_ffmpeg(ff_args)
        norm_dur = _probe_audio_duration_sec(ref_wav)

        transcript = str(prompt_text or "").strip()
        if not transcript:
            try:
                cues = self.align_subtitles(ref_wav, script_text="", model_name="base", max_chars=40)
                transcript = "，".join(c["text"] for c in cues if c.get("text")).strip()
            except Exception:
                transcript = ""
            if not transcript:
                transcript = "大家好，今天给大家分享一款非常好用的日常好物。"

        st = ref_wav.stat()
        profile = {
            "id": vid,
            "name": clean_name,
            "audio": str(ref_wav.resolve()),
            "transcript": transcript,
            "prompt_text": transcript,
            "duration_sec": round(norm_dur, 2),
            "version": f"{st.st_size}:{st.st_mtime_ns}",
            "source": "guashop",
            "clone": True,
            "readonly": False,
            "authorized": True,
            "remote": {},
            "created_at": now_iso(),
        }
        atomic_json(vdir / "voice.json", profile)
        with self.store.lock:
            voices = self.store.read("voices", [])
            if not isinstance(voices, list):
                voices = []
            voices.append(profile)
            self.store.write("voices", voices)
        return profile

    def delete_cloned_voice(self, voice_id: str) -> dict[str, Any]:
        vid = str(voice_id or "").strip()
        if not vid or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", vid):
            raise ValueError("音色 ID 格式无效")
        if any(v["id"] == vid for v in BUILTIN_EDGE_VOICES):
            raise ValueError("内置在线音色不可删除")
        if any(v["id"] == vid for v in self._discover_peer_cloned_voices()) and not (self.voices_dir / vid).exists():
            raise ValueError("《瓜瓜剪辑大师》共享只读克隆音色不可在带货大师中删除")

        removed = False
        with self.store.lock:
            voices = self.store.read("voices", [])
            if isinstance(voices, list):
                kept = [v for v in voices if not (isinstance(v, dict) and v.get("id") == vid)]
                if len(kept) != len(voices):
                    removed = True
                    self.store.write("voices", kept)
            ws = self.store.read("workspace-settings", None)
            if isinstance(ws, dict) and ws.get("voice_id") == vid:
                ws["voice_id"] = "zh-CN-XiaoxiaoNeural"
                self.store.write("workspace-settings", ws)

        target_dir = (self.voices_dir / vid).resolve()
        if target_dir.parent == self.voices_dir.resolve() and target_dir.is_dir():
            shutil.rmtree(target_dir, ignore_errors=True)
            removed = True

        if not removed:
            raise ValueError(f"未找到可删除的自定义克隆音色：{vid}")
        return {"ok": True, "deleted_id": vid, "cloned_voices": self._load_guashop_cloned_voices()}

    def _resolve_cloned_profile(self, voice_id: str) -> dict[str, Any] | None:
        vid = str(voice_id or "").strip()
        if vid in ("国风", "builtin_guofeng", "Qwen3-TTS本地克隆-国风"):
            vid = PEER_BUILTIN_GUOFENG_ID
        clones = self._load_guashop_cloned_voices() + self._discover_peer_cloned_voices()
        if vid:
            hit = next((v for v in clones if v["id"] == vid or v.get("name") == vid), None)
            if hit is not None:
                return hit
        return None

    def _synthesize_qwen_zeroshot_subprocess(self, text: str, profile: dict[str, Any], out_wav: Path) -> None:
        """Synthesize a custom `guashop` cloned voice via isolated read-only peer `.voice-venv` worker
        without writing a single byte into `GUAGUA_PEER_ROOT`."""
        peer_root = _current_peer_root()
        py_exe = _resolve_peer_qwen_python(peer_root)
        if py_exe is None:
            raise RuntimeError("未找到可用的本地 Qwen3-TTS Python 运行环境")
        work_dir = self.store.root / "tmp-voice-work"
        work_dir.mkdir(parents=True, exist_ok=True)
        req_file = work_dir / f"qwen_zs_{uuid.uuid4().hex[:12]}.json"
        atomic_json(req_file, {
            "text": text,
            "audio": profile["audio"],
            "transcript": profile.get("transcript") or profile.get("prompt_text") or "",
            "version": profile.get("version") or "1",
            "out_wav": str(out_wav),
            "peer_root": str(peer_root),
        })
        env = os.environ.copy()
        env.update(
            HF_HOME=str(_resolve_peer_qwen_hf_home(peer_root)),
            HF_HUB_DISABLE_SYMLINKS_WARNING="1",
            PYTHONUTF8="1",
            PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT), str(peer_root), env.get("PYTHONPATH", "")])),
        )
        try:
            res = subprocess.run(
                [str(py_exe), "-m", "guashop_app.voice_hub", "--qwen-zeroshot-worker", str(req_file)],
                cwd=str(ROOT),
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300.0,
                creationflags=CREATE_NO_WINDOW,
            )
            if res.returncode != 0 or not out_wav.is_file():
                detail = (res.stderr or res.stdout or "").strip()[-320:]
                raise RuntimeError(f"Qwen3-TTS 自定义样音克隆失败：{detail}")
        finally:
            req_file.unlink(missing_ok=True)

    def _synthesize_qwen_local(self, text: str, voice_id: str, out_wav: Path) -> str:
        global _ACTIVE_QWEN_CALLS
        profile = self._resolve_cloned_profile(voice_id)
        if profile is None:
            all_clones = self._load_guashop_cloned_voices() + self._discover_peer_cloned_voices()
            if all_clones:
                profile = all_clones[0]
        target_vid = profile["id"] if profile else (voice_id or PEER_BUILTIN_GUOFENG_ID)

        st = ensure_local_qwen_started(timeout=45.0)
        if not st.get("running"):
            raise RuntimeError(st.get("error") or "本地 Qwen3-TTS 服务未启动")

        endpoint = str(st.get("endpoint") or QWEN_LOCAL_ENDPOINT).rstrip("/")
        headers = _qwen_auth_headers(_current_peer_root())
        payload = {
            "text": text,
            "voice_id": target_vid,
            "language": "Chinese",
            "request_id": uuid.uuid4().hex,
            "preview_audio": False,
        }
        with _QWEN_ACTIVITY_LOCK:
            _ACTIVE_QWEN_CALLS += 1
            _touch_qwen_activity()
        try:
            resp = requests.post(f"{endpoint}/synthesize", headers=headers, json=payload, timeout=(15.0, 600.0))
            try:
                if resp.status_code == 404 and profile is not None and profile.get("source") == "guashop":
                    self._synthesize_qwen_zeroshot_subprocess(text, profile, out_wav)
                    return target_vid
                if not (200 <= resp.status_code < 300):
                    raise RuntimeError(f"本地 Qwen3-TTS 合成返回 HTTP {resp.status_code}：{resp.text[:240]}")
                out_wav.write_bytes(resp.content)
                return target_vid
            finally:
                resp.close()
        finally:
            with _QWEN_ACTIVITY_LOCK:
                _ACTIVE_QWEN_CALLS = max(0, _ACTIVE_QWEN_CALLS - 1)
                _touch_qwen_activity()

    def _synthesize_edge(self, text: str, voice_id: str, rate_pct: int, out_wav: Path) -> tuple[str, bool, str]:
        """Synthesize via `edge_tts` with deterministic local SAPI / tone fallback when offline."""
        edge_voice = str(voice_id or "").strip()
        if not edge_voice or not re.match(r"^[a-z]{2}-[A-Z]{2}-", edge_voice):
            edge_voice = "zh-CN-XiaoxiaoNeural"
        rate_str = f"{int(rate_pct):+d}%"
        tmp_mp3 = out_wav.with_name(f".{out_wav.name}.{uuid.uuid4().hex[:8]}.edge.mp3")
        try:
            import edge_tts

            async def _save() -> None:
                comm = edge_tts.Communicate(text, voice=edge_voice, rate=rate_str)
                await comm.save(str(tmp_mp3))

            asyncio.run(_save())
            if tmp_mp3.is_file() and tmp_mp3.stat().st_size > 128:
                _run_ffmpeg(["-i", tmp_mp3, "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", "-y", out_wav])
                return edge_voice, True, "edge_tts"
        except Exception:
            pass
        finally:
            tmp_mp3.unlink(missing_ok=True)

        # Offline fallback 1: Windows built-in SAPI SpeechSynthesizer
        tmp_sapi = out_wav.with_name(f".{out_wav.name}.{uuid.uuid4().hex[:8]}.sapi.wav")
        try:
            if _synthesize_windows_sapi_wav(text, tmp_sapi, rate_pct=rate_pct):
                _run_ffmpeg(["-i", tmp_sapi, "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", "-y", out_wav])
                return edge_voice, True, "windows_sapi_fallback"
        except Exception:
            pass
        finally:
            tmp_sapi.unlink(missing_ok=True)

        # Offline fallback 2: Deterministic speech-cadence harmonic tone
        _synthesize_deterministic_tone_wav(text, out_wav, rate_pct=rate_pct)
        return edge_voice, True, "tone_fallback"

    def _ensure_remote_clone(self, provider: str, profile: dict[str, Any], cfg: dict[str, Any], key: str) -> str:
        remote_entry = (profile.get("remote") or {}).get(provider) or {}
        if remote_entry.get("voice_id"):
            return str(remote_entry["voice_id"])
        base = str(cfg.get("endpoint") or "").rstrip("/")
        headers = {"Authorization": f"Bearer {key}"}
        if provider == "minimax":
            with Path(profile["audio"]).open("rb") as fh:
                up = requests.post(
                    f"{base}/v1/files/upload",
                    headers=headers,
                    data={"purpose": "voice_clone"},
                    files={"file": ("reference.wav", fh, "audio/wav")},
                    timeout=(15.0, 90.0),
                )
                up.raise_for_status()
                file_id = up.json()["file"]["file_id"]
            remote_id = "guashop" + uuid.uuid4().hex[:18]
            cl = requests.post(
                f"{base}/v1/voice_clone",
                headers=headers,
                json={"file_id": file_id, "voice_id": remote_id, "text_validation": profile.get("transcript", ""), "model": cfg["model"]},
                timeout=(15.0, 90.0),
            )
            cl.raise_for_status()
        elif provider == "aliyun":
            b64_aud = "data:audio/wav;base64," + base64.b64encode(Path(profile["audio"]).read_bytes()).decode("ascii")
            payload = {
                "model": "voice-enrollment",
                "input": {"action": "create_voice", "target_model": cfg["model"], "prefix": "guashop", "audio": b64_aud, "language_hints": ["zh"]},
            }
            cl = requests.post(f"{base}/api/v1/services/audio/tts/customization", headers=headers, json=payload, timeout=(15.0, 90.0))
            cl.raise_for_status()
            remote_id = cl.json()["output"]["voice_id"]
        else:
            raise ValueError(f"{provider} 不支持自动上传参考音频克隆")

        if profile.get("source") == "guashop":
            with self.store.lock:
                voices = self.store.read("voices", [])
                for v in voices if isinstance(voices, list) else []:
                    if isinstance(v, dict) and v.get("id") == profile["id"]:
                        v.setdefault("remote", {})[provider] = {"voice_id": remote_id, "model": cfg["model"]}
                        vjson = self.voices_dir / profile["id"] / "voice.json"
                        if vjson.parent.is_dir():
                            atomic_json(vjson, v)
                self.store.write("voices", voices)
        return remote_id

    def synthesize(
        self,
        text: str,
        out_wav: str | Path,
        *,
        provider: str = "auto_qwen_or_edge",
        voice_id: str = "",
        rate_pct: int = 15,
        trim_breath_pauses: bool = True,
        max_pause_ms: int = 140,
    ) -> dict[str, Any]:
        """Synthesize e-commerce narration into `out_wav` with speedup + breath-pause trimming."""
        clean_text = str(text or "").strip()
        if not clean_text:
            raise ValueError("配音文案不能为空")

        out_p = Path(out_wav).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        tmp_raw = out_p.with_name(f".{out_p.name}.{uuid.uuid4().hex[:8]}.raw.wav")

        req_provider = "import_audio" if provider == "import" else str(provider or "auto_qwen_or_edge").strip()
        if req_provider not in SPEECH_PROVIDERS:
            raise ValueError(f"不支持的语音合成来源：{provider}")

        cloned_profile = self._resolve_cloned_profile(voice_id)
        eff_provider = req_provider
        fallback_note = ""
        if req_provider == "auto_qwen_or_edge":
            q_stat = probe_local_qwen_status()
            if cloned_profile is not None and q_stat.get("available"):
                eff_provider = "qwen_local"
            else:
                eff_provider = "edge"

        native_rate_applied = False
        engine_detail = eff_provider
        used_voice_id = voice_id

        try:
            if eff_provider == "qwen_local":
                try:
                    used_voice_id = self._synthesize_qwen_local(clean_text, voice_id, tmp_raw)
                    native_rate_applied = False
                except Exception as q_exc:
                    if req_provider == "auto_qwen_or_edge":
                        eff_provider = "edge"
                        fallback_note = str(q_exc)
                        used_voice_id, native_rate_applied, engine_detail = self._synthesize_edge(clean_text, "", rate_pct, tmp_raw)
                    else:
                        raise

            elif eff_provider == "edge":
                used_voice_id, native_rate_applied, engine_detail = self._synthesize_edge(clean_text, voice_id, rate_pct, tmp_raw)

            elif eff_provider == "import_audio":
                src_aud = Path(str(voice_id or "").strip())
                if not src_aud.is_file():
                    raise ValueError("导入配音模式请在 voice_id 中传入有效的本地音频文件路径")
                _run_ffmpeg(["-i", src_aud, "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", "-y", tmp_raw])
                used_voice_id = str(src_aud)
                native_rate_applied = True

            elif eff_provider == "cosyvoice":
                if cloned_profile is None:
                    raise ValueError("CosyVoice 零样本克隆需要先选择一个克隆样音")
                cfg = self.get_provider_config("cosyvoice")
                base = str(cfg["endpoint"]).rstrip("/")
                with Path(cloned_profile["audio"]).open("rb") as fh:
                    resp = requests.post(
                        f"{base}/inference_zero_shot",
                        data={"tts_text": clean_text, "prompt_text": cloned_profile.get("transcript", "")},
                        files={"prompt_wav": ("reference.wav", fh, "audio/wav")},
                        timeout=(15.0, 300.0),
                    )
                    resp.raise_for_status()
                    raw_content = resp.content
                if raw_content[:4] == b"RIFF":
                    tmp_raw.write_bytes(raw_content)
                else:
                    with wave.open(str(tmp_raw), "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(2)
                        wf.setframerate(int(cfg.get("sample_rate") or 24000))
                        wf.writeframes(raw_content)
                used_voice_id = cloned_profile["id"]

            elif eff_provider == "gptsovits":
                if cloned_profile is None:
                    raise ValueError("GPT-SoVITS 需要先选择一个克隆样音")
                cfg = self.get_provider_config("gptsovits")
                base = str(cfg["endpoint"]).rstrip("/")
                payload = {
                    "text": clean_text,
                    "text_lang": "zh",
                    "ref_audio_path": cloned_profile["audio"],
                    "prompt_text": cloned_profile.get("transcript", ""),
                    "prompt_lang": "zh",
                    "text_split_method": "cut5",
                    "batch_size": 1,
                    "media_type": "wav",
                    "streaming_mode": False,
                    "speed_factor": round(max(0.5, min(2.0, 1.0 + float(rate_pct) / 100.0)), 3),
                }
                resp = requests.post(f"{base}/tts", json=payload, timeout=(15.0, 300.0))
                resp.raise_for_status()
                tmp_raw.write_bytes(resp.content)
                used_voice_id = cloned_profile["id"]
                native_rate_applied = True

            elif eff_provider == "minimax":
                cfg = self.get_provider_config("minimax")
                key = self.store.secret("voice:minimax") or read_peer_secret_readonly("minimax")
                if not key:
                    raise ValueError("请先配置 MiniMax 语音 API Key")
                vid = self._ensure_remote_clone("minimax", cloned_profile, cfg, key) if cloned_profile else (voice_id or cfg["voice_id"])
                base = str(cfg["endpoint"]).rstrip("/")
                payload = {
                    "model": cfg["model"],
                    "text": clean_text,
                    "stream": False,
                    "voice_setting": {"voice_id": vid, "speed": round(max(0.5, min(2.0, 1.0 + float(rate_pct) / 100.0)), 3), "vol": 1, "pitch": 0},
                    "audio_setting": {"sample_rate": 32000, "format": "wav", "channel": 1},
                    "output_format": "hex",
                }
                resp = requests.post(f"{base}/v1/t2a_v2", headers={"Authorization": f"Bearer {key}"}, json=payload, timeout=(15.0, 120.0))
                resp.raise_for_status()
                body = resp.json()
                hex_aud = (body.get("data") or {}).get("audio")
                if not hex_aud:
                    raise RuntimeError(f"MiniMax 未返回音频数据：{str(body)[:240]}")
                tmp_raw.write_bytes(bytes.fromhex(hex_aud))
                used_voice_id = vid
                native_rate_applied = True

            elif eff_provider == "volcengine":
                cfg = self.get_provider_config("volcengine")
                key = self.store.secret("voice:volcengine") or read_peer_secret_readonly("volcengine")
                if not key:
                    raise ValueError("请先配置火山/豆包语音 API Key")
                vid = voice_id or cfg.get("voice_id") or "zh_female_vv_uranus_bigtts"
                base = str(cfg["endpoint"]).rstrip("/")
                mode = cfg.get("auth_mode") or ("legacy_token" if cfg.get("app_id") else "api_key")
                headers = {"X-Api-Resource-Id": cfg.get("resource_id") or "seed-tts-2.0", "X-Api-Request-Id": str(uuid.uuid4())}
                if mode == "legacy_token":
                    headers.update({"X-Api-App-Id": str(cfg.get("app_id") or ""), "X-Api-Access-Key": key})
                else:
                    headers["X-Api-Key"] = key
                route = "/api/v3/plan/tts/unidirectional" if mode == "ark_plan" else "/api/v3/tts/unidirectional"
                payload = {
                    "user": {"uid": "guashop-local"},
                    "req_params": {"text": clean_text, "speaker": vid, "audio_params": {"format": "mp3", "sample_rate": 24000, "speech_rate": int(rate_pct)}},
                }
                tmp_mp3 = out_p.with_name(f".{out_p.name}.{uuid.uuid4().hex[:8]}.volc.mp3")
                try:
                    with requests.post(f"{base}{route}", headers=headers, json=payload, stream=True, timeout=(15.0, 120.0)) as resp:
                        resp.raise_for_status()
                        finished = False
                        with tmp_mp3.open("wb") as fh:
                            for raw_ln in resp.iter_lines():
                                ln = raw_ln.decode("utf-8", errors="replace").strip() if isinstance(raw_ln, bytes) else str(raw_ln).strip()
                                if not ln or ln.startswith((":", "event:", "id:")):
                                    continue
                                ln = ln.removeprefix("data:").strip()
                                if ln == "[DONE]":
                                    continue
                                row = json.loads(ln)
                                if row.get("code") == 20000000:
                                    finished = True
                                    continue
                                if row.get("code", 0):
                                    raise RuntimeError(f"火山语音合成错误：{row.get('message') or row.get('code')}")
                                if row.get("data"):
                                    fh.write(base64.b64decode(row["data"]))
                        if not finished:
                            raise RuntimeError("火山流式语音响应未正常结束")
                    _run_ffmpeg(["-i", tmp_mp3, "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", "-y", tmp_raw])
                finally:
                    tmp_mp3.unlink(missing_ok=True)
                used_voice_id = vid
                native_rate_applied = True

            elif eff_provider == "aliyun":
                cfg = self.get_provider_config("aliyun")
                key = self.store.secret("voice:aliyun") or read_peer_secret_readonly("aliyun")
                if not key:
                    raise ValueError("请先配置阿里百炼语音 API Key")
                vid = self._ensure_remote_clone("aliyun", cloned_profile, cfg, key) if cloned_profile else (voice_id or cfg["voice_id"])
                base = str(cfg["endpoint"]).rstrip("/")
                headers = {"Authorization": f"Bearer {key}"}
                if str(cfg["model"]).startswith("qwen3-tts"):
                    resp = requests.post(
                        f"{base}/api/v1/services/aigc/multimodal-generation/generation",
                        headers=headers,
                        json={"model": cfg["model"], "input": {"text": clean_text, "voice": vid, "language_type": "Chinese"}},
                        timeout=(15.0, 120.0),
                    )
                    resp.raise_for_status()
                    aud_obj = (resp.json().get("output") or {}).get("audio") or {}
                    if aud_obj.get("data"):
                        tmp_raw.write_bytes(base64.b64decode(aud_obj["data"]))
                    elif aud_obj.get("url"):
                        dl = requests.get(aud_obj["url"], timeout=(15.0, 120.0))
                        dl.raise_for_status()
                        tmp_raw.write_bytes(dl.content)
                    else:
                        raise RuntimeError("阿里百炼未返回音频内容")
                else:
                    headers["X-DashScope-SSE"] = "enable"
                    inp = {"text": clean_text, "voice": vid, "format": "wav", "sample_rate": 24000, "rate": round(1.0 + float(rate_pct) / 100.0, 3)}
                    chunks: list[bytes] = []
                    final_url = ""
                    with requests.post(
                        f"{base}/api/v1/services/audio/tts/SpeechSynthesizer",
                        headers=headers,
                        json={"model": cfg["model"], "input": inp},
                        stream=True,
                        timeout=(15.0, 120.0),
                    ) as resp:
                        resp.raise_for_status()
                        for raw_ln in resp.iter_lines():
                            ln = raw_ln.decode("utf-8", errors="replace").strip() if isinstance(raw_ln, bytes) else str(raw_ln).strip()
                            if not ln or not ln.startswith("data:"):
                                continue
                            payload_txt = ln[5:].strip()
                            if not payload_txt or payload_txt == "[DONE]":
                                continue
                            row = json.loads(payload_txt)
                            aud = ((row.get("output") or {}).get("audio") or {})
                            if aud.get("url"):
                                final_url = aud["url"]
                            if aud.get("data"):
                                chunks.append(base64.b64decode(aud["data"]))
                    if final_url:
                        dl = requests.get(final_url, timeout=(15.0, 120.0))
                        dl.raise_for_status()
                        tmp_raw.write_bytes(dl.content)
                    elif chunks:
                        tmp_raw.write_bytes(b"".join(chunks))
                    else:
                        raise RuntimeError("阿里百炼流式合成未返回音频")
                    native_rate_applied = True
                used_voice_id = vid

            # Normalize to standard 24kHz mono pcm_s16le WAV & apply FFmpeg `atempo` if provider didn't apply `rate_pct`
            speed_ratio = max(0.4, min(3.0, 1.0 + float(rate_pct) / 100.0))
            need_atempo = (not native_rate_applied) and abs(speed_ratio - 1.0) >= 0.01
            ff_norm_args: list[Any] = ["-i", tmp_raw, "-vn"]
            if need_atempo:
                ff_norm_args += ["-af", _atempo_filter_chain(speed_ratio)]
            ff_norm_args += ["-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", "-y", out_p]
            _run_ffmpeg(ff_norm_args)

            trimmed_ms = 0.0
            if trim_breath_pauses:
                trim_res = trim_audio_breath_pauses(out_p, max_pause_ms=max_pause_ms)
                duration_sec = float(trim_res["duration_sec"])
                trimmed_ms = float(trim_res["trimmed_ms"])
            else:
                duration_sec = _probe_audio_duration_sec(out_p)

            result = {
                "ok": True,
                "path": str(out_p),
                "audio_path": str(out_p),
                "provider_requested": req_provider,
                "provider_used": eff_provider,
                "engine": engine_detail,
                "voice_id": used_voice_id,
                "rate_pct": int(rate_pct),
                "trim_breath_pauses": bool(trim_breath_pauses),
                "trimmed_ms": trimmed_ms,
                "duration_sec": round(duration_sec, 3),
                "duration": round(duration_sec, 3),
            }
            if fallback_note:
                result["fallback_reason"] = fallback_note
            return result
        finally:
            tmp_raw.unlink(missing_ok=True)

    def _resolve_whisper_python(self) -> Path:
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe":
            exe = exe.with_name("python.exe")
        if exe.is_file():
            return exe
        peer_py = _current_peer_root() / ".venv" / "Scripts" / "python.exe"
        if peer_py.is_file():
            return peer_py
        return exe

    def align_subtitles(
        self,
        audio_path: str | Path,
        script_text: str = "",
        *,
        model_name: str = "auto",
        hotwords: str = "",
        max_chars: int = 13,
    ) -> list[dict[str, Any]]:
        """Run `faster_whisper` in an isolated subprocess (reusing peer model cache & freeing VRAM/RAM
        immediately on exit), strip classic silence hallucinations, and align crisp `<= max_chars` cues."""
        aud_p = Path(audio_path).resolve()
        if not aud_p.is_file() or aud_p.stat().st_size == 0:
            raise ValueError(f"待对齐字幕的音频文件不存在或为空：{aud_p}")

        total_dur = _probe_audio_duration_sec(aud_p)
        work_dir = self.store.root / "tmp-asr-work" / f"asr_{uuid.uuid4().hex[:12]}"
        work_dir.mkdir(parents=True, exist_ok=True)
        req_file = work_dir / "request.json"
        res_file = work_dir / "result.json"

        peer_root = _current_peer_root()
        peer_hub = peer_root / "models" / "hub"
        hf_home = peer_hub if peer_hub.is_dir() else (self.store.root / "models" / "hub")

        req_model = str(model_name or "auto").strip() or "auto"
        atomic_json(req_file, {
            "audio_path": str(aud_p),
            "model_name": req_model,
            "hotwords": str(hotwords or "").strip(),
            "script_hint": str(script_text or "").strip()[:120],
            "peer_root": str(peer_root),
            "result_path": str(res_file),
        })

        threads = max(2, min(8, (os.cpu_count() or 4) // 2))
        env = os.environ.copy()
        env.update(
            HF_HOME=str(hf_home),
            HF_HUB_DISABLE_SYMLINKS_WARNING="1",
            HF_HUB_ETAG_TIMEOUT="4",
            HF_HUB_DOWNLOAD_TIMEOUT="20",
            HF_ENDPOINT="https://hf-mirror.com",
            MKL_DISABLE_FAST_MM="1",
            OMP_NUM_THREADS=str(threads),
            MKL_NUM_THREADS=str(threads),
            OPENBLAS_NUM_THREADS="1",
            PYTHONUTF8="1",
            CT2_VERBOSE="-1",
            PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT), env.get("PYTHONPATH", "")])),
        )

        raw_words: list[dict[str, Any]] = []
        try:
            py_exe = self._resolve_whisper_python()
            proc = subprocess.run(
                [str(py_exe), "-m", "guashop_app.voice_hub", "--whisper-worker", str(req_file)],
                cwd=str(ROOT),
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600.0,
                creationflags=CREATE_NO_WINDOW,
            )
            if res_file.is_file():
                payload = json.loads(res_file.read_text(encoding="utf-8"))
                if payload.get("error"):
                    if not str(script_text or "").strip():
                        raise RuntimeError(f"Whisper 字幕识别失败：{payload['error']}")
                else:
                    raw_words = payload.get("words") or []
            elif proc.returncode != 0 and not str(script_text or "").strip():
                tail = (proc.stderr or proc.stdout or "").strip()[-280:]
                raise RuntimeError(f"Whisper 子进程异常退出（{proc.returncode}）：{tail}")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

        # Filter classic Whisper silence hallucinations & degenerate tokens
        filtered_words: list[dict[str, Any]] = []
        for w in raw_words:
            if not isinstance(w, dict):
                continue
            txt = str(w.get("text") or "")
            if _is_hallucinated_segment(txt):
                continue
            ws = max(0.0, float(w.get("start") or 0.0))
            we = max(ws, float(w.get("end") or ws))
            compact = re.sub(r"\s+", "", txt)
            if (we - ws) > 2.8 and sum(1 for c in compact if c.isalnum()) <= 2:
                continue
            filtered_words.append({"start": ws, "end": we, "text": txt})

        clean_script = str(script_text or "").strip()
        heard_compact = "".join(
            re.sub(r"[\s，,。！？!?；;：:、“”\"'‘’（）()【】\[\]—\-·]+", "", str(w.get("text") or ""))
            for w in filtered_words
        )
        sp_st = float(filtered_words[0]["start"]) if filtered_words else 0.0
        sp_ed = float(filtered_words[-1]["end"]) if filtered_words else 0.0
        sp_span = max(0.25, sp_ed - sp_st) if filtered_words else 0.0
        expected_compact = re.sub(r"[\s，,。！？!?；;：:、“”\"'‘’（）()【】\[\]—\-·]+", "", clean_script)
        cov_ratio = 1.0
        tail_truncated = False
        if expected_compact and heard_compact:
            sm_chk = SequenceMatcher(None, expected_compact.lower(), heard_compact.lower(), autojunk=False)
            matched_n = sum(b.size for b in sm_chk.get_matching_blocks())
            cov_ratio = round(min(1.0, matched_n / max(1.0, float(len(expected_compact)))), 3)
            if len(expected_compact) >= 12:
                tail_slice = expected_compact[-6:].lower()
                tail_sm = SequenceMatcher(None, tail_slice, heard_compact[-14:].lower(), autojunk=False)
                tail_truncated = sum(b.size for b in tail_sm.get_matching_blocks()) <= 1
        elif expected_compact and not heard_compact:
            cov_ratio = 0.0
        role_leaked = any(rk in heard_compact for rk in ("主讲人", "画外同伴", "画外搭腔", "角色A", "角色B"))
        self.last_align_meta = {
            "heard_text": heard_compact,
            "expected_chars": len(expected_compact),
            "heard_chars": len(heard_compact),
            "coverage_ratio": cov_ratio,
            "measured_cps": round(len(heard_compact) / sp_span, 2) if (heard_compact and sp_span >= 0.8) else 0.0,
            "speech_start_sec": round(sp_st, 3),
            "speech_end_sec": round(sp_ed, 3),
            "role_leaked": role_leaked,
            "tail_truncated": tail_truncated,
        }
        if clean_script:
            clauses = _split_script_into_clauses(clean_script, max_chars=max_chars)
            return _align_script_clauses_to_words(clauses, filtered_words, total_dur)

        return _group_asr_words_into_cues(filtered_words, max_chars=max_chars)


# ==================== Isolated Subprocess Workers ====================
def _child_register_cuda_dlls(peer_root: Path) -> None:
    if os.name != "nt":
        return
    venv_roots = [peer_root / ".voice-venv", Path(sys.prefix)]
    candidates = [vr / "Lib" / "site-packages" / "torch" / "lib" for vr in venv_roots]
    for vr in venv_roots:
        nv = vr / "Lib" / "site-packages" / "nvidia"
        if nv.is_dir():
            candidates.extend(p for p in nv.glob("*/bin") if p.is_dir())
    path_parts = os.environ.get("PATH", "").split(os.pathsep)
    added: list[str] = []
    for d in candidates:
        if d.is_dir():
            s = str(d)
            if s not in path_parts and s not in added:
                added.append(s)
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(s)
                except OSError:
                    pass
    if added:
        os.environ["PATH"] = os.pathsep.join([*added, *path_parts])


def _child_ensure_pyav_compat() -> None:
    try:
        import functools
        import av
        orig_open = getattr(av, "open", None)
        if not callable(orig_open) or getattr(av, "_guashop_compat", False):
            return

        @functools.wraps(orig_open)
        def _compat_open(*args, **kwargs):
            if "metadata_errors" in kwargs:
                ver_major = str(getattr(av, "__version__", "0")).split(".", 1)[0]
                if ver_major.isdigit() and int(ver_major) >= 15:
                    kwargs = dict(kwargs)
                    kwargs.pop("metadata_errors", None)
                    return orig_open(*args, **kwargs)
            return orig_open(*args, **kwargs)

        av.open = _compat_open
        av._guashop_compat = True
    except Exception:
        pass


def _child_resolve_whisper_snapshot(model_name: str, peer_root: Path) -> tuple[str, str]:
    p = Path(model_name)
    if p.is_dir():
        return str(p), str(p.parent)
    raw_slug = (model_name or "auto").strip().lower()
    search_roots = [
        peer_root / "models",
        peer_root / "models" / "hub",
        DATA / "models",
        DATA / "models" / "hub",
        Path.home() / ".cache" / "huggingface" / "hub",
    ]

    def _find_cached_slug(cand_slug: str) -> tuple[str, str] | None:
        for base_dir in search_roots:
            if not base_dir.is_dir():
                continue
            try:
                for repo_dir in sorted(base_dir.iterdir()):
                    if not repo_dir.is_dir():
                        continue
                    rname = repo_dir.name.lower()
                    if rname.endswith(f"faster-whisper-{cand_slug}") or rname == cand_slug:
                        snaps = repo_dir / "snapshots"
                        if snaps.is_dir():
                            for snap in sorted(snaps.iterdir(), key=lambda s: s.stat().st_mtime, reverse=True):
                                if (snap / "model.bin").is_file() and (snap / "config.json").is_file():
                                    return str(snap), str(base_dir)
                        if (repo_dir / "model.bin").is_file() and (repo_dir / "config.json").is_file():
                            return str(repo_dir), str(base_dir)
            except OSError:
                continue
        return None

    if raw_slug in ("", "auto", "best"):
        for tier_slug in ("large-v3-turbo", "large-v3", "medium", "small", "base"):
            hit = _find_cached_slug(tier_slug)
            if hit is not None:
                return hit
        dl_root = DATA / "models"
        dl_root.mkdir(parents=True, exist_ok=True)
        return "base", str(dl_root)

    hit_explicit = _find_cached_slug(raw_slug)
    if hit_explicit is not None:
        return hit_explicit
    dl_root = DATA / "models"
    dl_root.mkdir(parents=True, exist_ok=True)
    return model_name, str(dl_root)


def _run_whisper_worker_cli(req_path_str: str) -> int:
    req_path = Path(req_path_str)
    req = json.loads(req_path.read_text(encoding="utf-8"))
    res_path = Path(req["result_path"])
    peer_root = Path(req.get("peer_root") or str(GUAGUA_PEER_ROOT))
    loaded_device = "cpu"
    try:
        _child_register_cuda_dlls(peer_root)
        _child_ensure_pyav_compat()
        from faster_whisper import WhisperModel
        import numpy as np

        target_model, dl_root = _child_resolve_whisper_snapshot(req["model_name"], peer_root)
        is_local_dir = Path(target_model).is_dir()
        threads = max(2, min(8, (os.cpu_count() or 4) // 2))

        model = None
        if os.environ.get("GUASHOP_ASR_FORCE_CPU") != "1":
            try:
                import ctranslate2
                if ctranslate2.get_cuda_device_count() > 0:
                    kw_gpu = {"device": "cuda", "compute_type": "float16", "download_root": dl_root}
                    model = WhisperModel(target_model, **kw_gpu)
                    segs_test, _ = model.transcribe(np.zeros(800, dtype=np.float32), vad_filter=False)
                    list(segs_test)
                    loaded_device = "cuda"
            except Exception:
                model = None
                loaded_device = "cpu"

        if model is None:
            kw_cpu = {"device": "cpu", "compute_type": "int8", "download_root": dl_root, "cpu_threads": threads, "num_workers": 1}
            if not is_local_dir:
                try:
                    model = WhisperModel(target_model, local_files_only=True, **kw_cpu)
                except Exception:
                    model = WhisperModel(target_model, **kw_cpu)
            else:
                model = WhisperModel(target_model, **kw_cpu)
            loaded_device = "cpu"

        hw = re.sub(r"[^\w\u4e00-\u9fff、,，]+", " ", str(req.get("hotwords") or "")).strip()[:36]
        init_prompt = f"以下是普通话电商带货短视频口播文案，使用标准简体中文（常见词：{hw}）：" if hw else "以下是普通话电商带货短视频口播文案，使用标准简体中文："

        transcribe_kwargs: dict[str, Any] = {
            "language": "zh",
            "word_timestamps": True,
            "vad_filter": True,
            "vad_parameters": {"min_silence_duration_ms": 150, "speech_pad_ms": 140},
            "beam_size": 3,
            "condition_on_previous_text": False,
            "initial_prompt": init_prompt,
        }
        sig = inspect.signature(model.transcribe)
        if not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            transcribe_kwargs = {k: v for k, v in transcribe_kwargs.items() if k in sig.parameters}

        def _collect(m) -> list[dict[str, Any]]:
            segments, _ = m.transcribe(req["audio_path"], **transcribe_kwargs)
            out_words: list[dict[str, Any]] = []
            for seg in segments:
                seg_txt = str(getattr(seg, "text", "") or "")
                if _is_hallucinated_segment(seg_txt):
                    continue
                seg_w = getattr(seg, "words", None) or []
                if seg_w:
                    for w in seg_w:
                        wt = str(getattr(w, "word", "") or "")
                        if _is_hallucinated_segment(wt):
                            continue
                        ws = max(0.0, float(w.start))
                        we = max(ws + 0.02, float(w.end))
                        out_words.append({"start": round(ws, 3), "end": round(we, 3), "text": wt})
                elif seg_txt.strip():
                    ws = max(0.0, float(seg.start))
                    we = max(ws + 0.05, float(seg.end))
                    out_words.append({"start": round(ws, 3), "end": round(we, 3), "text": seg_txt.strip()})
            return out_words

        try:
            words = _collect(model)
        except Exception as exc:
            if loaded_device == "cuda":
                model = WhisperModel(target_model, device="cpu", compute_type="int8", download_root=dl_root, cpu_threads=threads, num_workers=1)
                loaded_device = "cpu"
                words = _collect(model)
            else:
                raise exc

        atomic_json(res_path, {"ok": True, "device": loaded_device, "words": words})
        sys.stdout.flush()
        if loaded_device == "cuda":
            os._exit(0)
        return 0
    except Exception as exc:
        atomic_json(res_path, {"ok": False, "error": str(exc)[:400], "words": []})
        return 1


def _run_qwen_zeroshot_worker_cli(req_path_str: str) -> int:
    req = json.loads(Path(req_path_str).read_text(encoding="utf-8"))
    peer_root = Path(req["peer_root"])
    if str(peer_root) not in sys.path:
        sys.path.insert(0, str(peer_root))
    import numpy as np
    import soundfile as sf
    import torch
    from voice_service.engine import VoiceEngine
    from voice_service.model_path import installed_model_path
    from voice_service.queue_state import split_text

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device.startswith("cuda") and torch.cuda.is_bf16_supported() else torch.float32
    engine = VoiceEngine.load(installed_model_path("Qwen/Qwen3-TTS-12Hz-0.6B-Base"), device, dtype)
    prompt_obj = engine.create_prompt({"audio": req["audio"], "transcript": req["transcript"], "version": req.get("version", "1")})
    cancel = threading.Event()
    waves = []
    sr = 24000
    for part in split_text(req["text"], maximum=140):
        for audio, sr in engine.chunks(part, "Chinese", prompt_obj, cancel, fast_batch=True):
            waves.append(audio)
    out_p = Path(req["out_wav"])
    out_p.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_p), np.concatenate(waves), sr, format="WAV")
    sys.stdout.flush()
    if device.startswith("cuda"):
        os._exit(0)
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--whisper-worker":
        raise SystemExit(_run_whisper_worker_cli(sys.argv[2]))
    if len(sys.argv) >= 3 and sys.argv[1] == "--qwen-zeroshot-worker":
        raise SystemExit(_run_qwen_zeroshot_worker_cli(sys.argv[2]))
