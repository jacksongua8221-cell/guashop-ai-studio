"""System readiness diagnostics, peer environment auto-adaptation & non-C: multi-channel installer (`system_diagnostics.py`).

Checks & adapts:
1. Physical RAM & Windows virtual memory (pagefile)
2. NVIDIA GPU / CUDA / NVENC hardware H.264 encoder readiness
3. Non-C: storage root selection (never pollutes `C:` when any non-`C:` drive exists)
4. Core Python libraries (`PySide6`, `pyJianYingDraft`, `edge_tts`, `faster_whisper`, `imageio_ffmpeg`, `rapidocr_onnxruntime`, `cv2`, `PIL`, `numpy`, `requests`)
5. FFmpeg high-definition media engine & Windows CJK fonts
6. `Faster-Whisper` subtitle alignment models (auto-reuses optional local `models/hub` if configured, or one-click downloads `base`)
7. `Qwen3-TTS` `.voice-venv` runtime & `Qwen3-TTS-12Hz-0.6B-Base` model weights (auto-reuses optional local `127.0.0.1:18629` service if present, or one-click installs via ModelScope / HF-Mirror / HuggingFace)
8. Local `Codex CLI` zero-cost 4-worker image generation readiness
"""
from __future__ import annotations

import ctypes
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import string
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import quote

import requests

from .config import DATA, GUAGUA_PEER_ROOT, ROOT, atomic_json

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000 if os.name == "nt" else 0)
RUNTIME_PATHS_FILE = DATA / "local-runtime-paths.json"
QWEN3_MODEL_REPO = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
QWEN3_SHORT_NAME = "Qwen3-TTS-12Hz-0.6B-Base"
WHISPER_BASE_REPO = "Systran/faster-whisper-base"

DOWNLOAD_CHANNELS: list[dict[str, str]] = [
    {"id": "auto", "label": "智能多源自动切换（推荐：国内魔搭 / HF镜像 / 官方源）"},
    {"id": "modelscope", "label": "通道 1：阿里云魔搭 ModelScope 国内直连源"},
    {"id": "hf_mirror", "label": "通道 2：HF-Mirror 国内高速镜像源"},
    {"id": "huggingface", "label": "通道 3：HuggingFace 国际官方源"},
]

PYPI_MIRRORS: list[tuple[str, str]] = [
    ("清华镜像源", "https://pypi.tuna.tsinghua.edu.cn/simple"),
    ("阿里云镜像源", "https://mirrors.aliyun.com/pypi/simple/"),
    ("腾讯云镜像源", "https://mirrors.cloud.tencent.com/pypi/simple"),
    ("官方 PyPI 源", "https://pypi.org/simple"),
]

PYTORCH_CU128_URLS: list[tuple[str, str]] = [
    ("南京大学镜像源", "https://mirror.nju.edu.cn/pytorch/whl/cu128"),
    ("上海交大镜像源", "https://mirror.sjtu.edu.cn/pytorch-wheels/cu128"),
    ("PyTorch 官方源", "https://download.pytorch.org/whl/cu128"),
]

_INSTALL_LOCK = threading.RLock()
_CANCEL_EVENT = threading.Event()
_INSTALL_STATE: dict[str, Any] = {
    "running": False,
    "target": "",
    "channel": "auto",
    "install_root": "",
    "percent": 0.0,
    "phase": "闲置",
    "speed_mbps": 0.0,
    "downloaded_mb": 0.0,
    "total_mb": 0.0,
    "error": "",
    "completed": False,
    "updated_at": 0.0,
    "logs": [],
}


def _append_install_log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {str(msg).strip()}"
    with _INSTALL_LOCK:
        logs = list(_INSTALL_STATE.get("logs") or [])
        logs.append(line)
        _INSTALL_STATE["logs"] = logs[-30:]
        _INSTALL_STATE["updated_at"] = time.time()


def _update_install_state(**kwargs: Any) -> None:
    with _INSTALL_LOCK:
        _INSTALL_STATE.update(kwargs)
        _INSTALL_STATE["updated_at"] = time.time()


def read_runtime_paths_config() -> dict[str, Any]:
    if RUNTIME_PATHS_FILE.is_file():
        try:
            obj = json.loads(RUNTIME_PATHS_FILE.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return {}


def save_runtime_paths_config(patch: dict[str, Any]) -> dict[str, Any]:
    cur = read_runtime_paths_config()
    cur.update({k: v for k, v in (patch or {}).items() if v is not None})
    RUNTIME_PATHS_FILE.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(RUNTIME_PATHS_FILE, cur)
    return cur


def _peer_root() -> Path:
    env_p = os.environ.get("GUAGUA_PEER_ROOT", "").strip()
    return Path(env_p) if env_p else GUAGUA_PEER_ROOT


def list_candidate_install_roots() -> list[dict[str, Any]]:
    roots: list[dict[str, Any]] = []
    seen_drives: set[str] = set()

    app_drive = ROOT.drive.upper().rstrip("\\")
    if app_drive and app_drive != "C:":
        try:
            usage = shutil.disk_usage(str(ROOT))
            free_gb = round(usage.free / (1024 ** 3), 1)
            total_gb = round(usage.total / (1024 ** 3), 1)
        except OSError:
            free_gb, total_gb = 0.0, 0.0
        roots.append({
            "path": str(ROOT.resolve()),
            "drive": app_drive,
            "free_gb": free_gb,
            "total_gb": total_gb,
            "is_app_root": True,
            "label": f"程序根目录（{ROOT.resolve()} · 剩余 {free_gb} GB）",
        })
        seen_drives.add(app_drive)

    if os.name == "nt":
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        other_drives: list[dict[str, Any]] = []
        for idx, letter in enumerate(string.ascii_uppercase):
            if not (bitmask & (1 << idx)):
                continue
            drv = f"{letter}:"
            if drv == "C:" or drv in seen_drives:
                continue
            dtype = ctypes.windll.kernel32.GetDriveTypeW(f"{drv}\\")
            if dtype not in (2, 3):
                continue
            try:
                usage = shutil.disk_usage(f"{drv}\\")
                free_gb = round(usage.free / (1024 ** 3), 1)
                total_gb = round(usage.total / (1024 ** 3), 1)
            except OSError:
                continue
            target_dir = Path(f"{drv}\\瓜瓜带货大师运行库")
            other_drives.append({
                "path": str(target_dir),
                "drive": drv,
                "free_gb": free_gb,
                "total_gb": total_gb,
                "is_app_root": False,
                "label": f"{drv} 盘独立目录（{target_dir} · 剩余 {free_gb} GB）",
            })
        other_drives.sort(key=lambda x: x["free_gb"], reverse=True)
        roots.extend(other_drives)

    if not roots:
        try:
            usage = shutil.disk_usage(str(ROOT))
            free_gb = round(usage.free / (1024 ** 3), 1)
            total_gb = round(usage.total / (1024 ** 3), 1)
        except OSError:
            free_gb, total_gb = 0.0, 0.0
        roots.append({
            "path": str(ROOT.resolve()),
            "drive": app_drive or "C:",
            "free_gb": free_gb,
            "total_gb": total_gb,
            "is_app_root": True,
            "label": f"程序根目录（单盘模式 {ROOT.resolve()} · 剩余 {free_gb} GB）",
        })
    return roots


def resolve_preferred_install_root(explicit_root: str = "") -> Path:
    candidates = list_candidate_install_roots()
    has_non_c = any(str(c.get("drive") or "").upper() != "C:" for c in candidates)
    for raw in (explicit_root, read_runtime_paths_config().get("install_root") or ""):
        s = str(raw or "").strip()
        if not s:
            continue
        p = Path(s)
        drv = p.drive.upper().rstrip("\\")
        if has_non_c and drv == "C:":
            continue
        return p
    return Path(candidates[0]["path"])


def _probe_memory() -> dict[str, Any]:
    if os.name == "nt":
        try:
            class _MemStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (k, ctypes.c_ulonglong)
                    for k in ("total_phys", "avail_phys", "total_page", "avail_page", "total_virtual", "avail_virtual", "extended")
                ]

            st = _MemStatus()
            st.length = ctypes.sizeof(st)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                total_gb = round(st.total_phys / (1024 ** 3), 1)
                avail_gb = round(st.avail_phys / (1024 ** 3), 1)
                commit_avail_gb = round(st.avail_page / (1024 ** 3), 1)
                status = "ok" if (total_gb >= 14.0 and commit_avail_gb >= 4.0) else ("warn" if total_gb >= 7.5 else "missing")
                return {
                    "id": "memory",
                    "title": "系统物理内存与虚拟内存",
                    "status": status,
                    "summary": f"总内存 {total_gb} GB · 当前可用 {avail_gb} GB · 可用虚拟内存 {commit_avail_gb} GB",
                    "detail": "满足高清视频批量混剪、OCR 与本地语音克隆运行需求" if status == "ok" else "建议保持至少 4 GB 可用虚拟内存",
                    "can_install": False,
                }
        except Exception:
            pass
    return {
        "id": "memory",
        "title": "系统物理内存与虚拟内存",
        "status": "ok",
        "summary": "内存状态正常",
        "detail": "",
        "can_install": False,
    }


def _probe_gpu() -> dict[str, Any]:
    nvidia_smi = shutil.which("nvidia-smi") or (
        r"C:\Windows\System32\nvidia-smi.exe" if Path(r"C:\Windows\System32\nvidia-smi.exe").is_file() else ""
    )
    if nvidia_smi:
        try:
            res = subprocess.run(
                [nvidia_smi, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=4.0,
                creationflags=CREATE_NO_WINDOW,
            )
            out = (res.stdout or b"").decode("utf-8", errors="replace").strip()
            if res.returncode == 0 and out:
                first = [x.strip() for x in out.splitlines()[0].split(",")]
                g_name = first[0] if len(first) > 0 else "NVIDIA GPU"
                vram_mb = int(float(first[1])) if len(first) > 1 and first[1].replace(".", "", 1).isdigit() else 0
                drv = first[2] if len(first) > 2 else ""
                vram_gb = round(vram_mb / 1024.0, 1) if vram_mb else 0.0
                return {
                    "id": "gpu",
                    "title": "显卡硬件加速与驱动（NVIDIA CUDA / NVENC）",
                    "status": "ok" if vram_mb >= 4000 else "warn",
                    "has_nvidia": True,
                    "gpu_name": g_name,
                    "vram_gb": vram_gb,
                    "summary": f"{g_name}（显存 {vram_gb} GB · 驱动 {drv}）",
                    "detail": "已适配 h264_nvenc 硬件极速编码与 Qwen3 / Whisper GPU 推理加速",
                    "can_install": False,
                }
        except Exception:
            pass
    return {
        "id": "gpu",
        "title": "显卡硬件加速与驱动",
        "status": "warn",
        "has_nvidia": False,
        "gpu_name": "CPU 模式",
        "vram_gb": 0.0,
        "summary": "未检测到 NVIDIA 独显（已自动切换 libx264 CPU 兼容模式）",
        "detail": "软件支持纯 CPU 导出；若配有 N 卡安装官方驱动后自动开启 NVENC 极速编码",
        "can_install": False,
    }


def _has_python_module(mod_name: str) -> bool:
    try:
        return importlib.util.find_spec(mod_name) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def _check_core_python_deps() -> dict[str, Any]:
    importlib.invalidate_caches()
    required = [
        ("PySide6", "桌面窗口引擎"),
        ("pyJianYingDraft", "剪映草稿导出"),
        ("edge_tts", "极速带货配音"),
        ("faster_whisper", "语音字幕时间轴对齐"),
        ("imageio_ffmpeg", "内置 FFmpeg 编解码"),
        ("rapidocr_onnxruntime", "商品详情页与画面 OCR"),
        ("cv2", "视频帧视觉分析"),
        ("PIL", "高清封面合成"),
        ("numpy", "音频气口修剪矩阵"),
        ("requests", "云端网络传输"),
    ]
    missing = [f"{mod}({desc})" for mod, desc in required if not _has_python_module(mod)]
    if not missing:
        return {
            "id": "core_deps",
            "title": "主程序核心 Python 运行库",
            "status": "ok",
            "summary": f"全部 {len(required)} 项核心依赖已就绪",
            "detail": "PySide6 · Faster-Whisper · RapidOCR · 剪映草稿 · 视觉与音频引擎完整",
            "can_install": False,
            "install_target": "core_deps",
        }
    return {
        "id": "core_deps",
        "title": "主程序核心 Python 运行库",
        "status": "missing",
        "summary": f"缺失 {len(missing)} 项运行库：{'、'.join(missing[:4])}",
        "detail": "点击右侧按钮即可通过国内高速镜像自动补齐",
        "can_install": True,
        "install_target": "core_deps",
    }


def _check_ffmpeg_engine() -> dict[str, Any]:
    try:
        from .voice_hub import resolve_ffmpeg_exe
        ff_exe = resolve_ffmpeg_exe()
    except Exception:
        ff_exe = ""
    if ff_exe and Path(ff_exe).is_file():
        return {
            "id": "ffmpeg",
            "title": "FFmpeg 高清音视频合成与编码引擎",
            "status": "ok",
            "summary": f"已就绪（{Path(ff_exe).name}）",
            "detail": str(ff_exe),
            "can_install": False,
            "install_target": "core_deps",
        }
    return {
        "id": "ffmpeg",
        "title": "FFmpeg 高清音视频合成与编码引擎",
        "status": "missing",
        "summary": "未检测到可用 FFmpeg 可执行文件",
        "detail": "点击一键下载安装内置 imageio-ffmpeg 组件",
        "can_install": True,
        "install_target": "core_deps",
    }


def _check_cjk_fonts() -> dict[str, Any]:
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    found: list[str] = []
    for fname, label in (
        ("msyhbd.ttc", "微软雅黑粗体"),
        ("msyh.ttc", "微软雅黑"),
        ("simhei.ttf", "黑体"),
    ):
        if (win_fonts / fname).is_file():
            found.append(label)
    if found:
        return {
            "id": "cjk_fonts",
            "title": "带货花字字幕与主图封面中文字体",
            "status": "ok",
            "summary": f"已适配系统字体：{' · '.join(found[:2])}",
            "detail": "ASS 125% 划重点字幕、顶部标题与 3:4/9:16 封面渲染正常",
            "can_install": False,
        }
    return {
        "id": "cjk_fonts",
        "title": "带货花字字幕与主图封面中文字体",
        "status": "warn",
        "summary": "未检测到微软雅黑/黑体标准字体文件，将使用系统默认字体回退",
        "detail": "",
        "can_install": False,
    }


def _check_whisper_model(install_root: Path) -> dict[str, Any]:
    cfg_paths = read_runtime_paths_config()
    pr = _peer_root()
    search_roots = [
        ROOT / "models",
        install_root / "models",
        pr / "models",
    ]
    custom_w = str(cfg_paths.get("whisper_models_dir") or "").strip()
    if custom_w:
        search_roots.insert(0, Path(custom_w))

    found_models: list[str] = []
    found_dir = ""
    for base in search_roots:
        if not base.is_dir():
            continue
        for tag, folder in (
            ("base", "models--Systran--faster-whisper-base"),
            ("small", "models--Systran--faster-whisper-small"),
            ("large-v3-turbo", "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"),
        ):
            p1 = base / folder
            p2 = base / f"faster-whisper-{tag}"
            if (p1.is_dir() and any(p1.rglob("model.bin"))) or (p2.is_dir() and (p2 / "model.bin").is_file()):
                if tag not in found_models:
                    found_models.append(tag)
                    if not found_dir:
                        found_dir = str(base)
    if found_models:
        is_peer = bool(found_dir and str(pr) in found_dir and str(ROOT) not in found_dir)
        return {
            "id": "whisper_asr",
            "title": "本地语音识别与热词字幕对齐模型（Faster-Whisper）",
            "status": "ok",
            "summary": f"已就绪（{', '.join(found_models)}）" + (" · 已零拷贝复用本机现有模型缓存" if is_peer else ""),
            "detail": found_dir,
            "can_install": False,
            "install_target": "whisper_base",
        }
    return {
        "id": "whisper_asr",
        "title": "本地语音识别与热词字幕对齐模型（Faster-Whisper）",
        "status": "warn",
        "summary": "本地尚未预下载离线字幕对齐模型（约 145 MB）",
        "detail": "点击可提前高速下载至非 C 盘 models 目录，避免首次对齐等待",
        "can_install": True,
        "install_target": "whisper_base",
    }


def _is_valid_qwen_model_dir(d: Path) -> bool:
    if not d.is_dir():
        return False
    if not (d / "config.json").is_file():
        return False
    has_main_weight = any(d.glob("*.safetensors")) or any(d.glob("*.bin"))
    tok_dir = d / "speech_tokenizer"
    has_tok = tok_dir.is_dir() and (any(tok_dir.glob("*.safetensors")) or any(tok_dir.glob("*.bin")))
    return bool(has_main_weight and has_tok)


def check_qwen3_status(install_root: Path | None = None) -> dict[str, Any]:
    eff_root = install_root or resolve_preferred_install_root()
    pr = _peer_root()
    cfg = read_runtime_paths_config()

    # 1. Check `.voice-venv` Python runtime across self, custom root, and peer Guagua root
    py_candidates: list[Path] = []
    if cfg.get("qwen_venv_python"):
        py_candidates.append(Path(str(cfg["qwen_venv_python"])))
    py_candidates.extend([
        ROOT / ".voice-venv" / "Scripts" / "python.exe",
        eff_root / ".voice-venv" / "Scripts" / "python.exe",
        pr / ".voice-venv" / "Scripts" / "python.exe",
    ])
    peer_rt_cfg = pr / "data" / "local-runtime-paths.json"
    if peer_rt_cfg.is_file():
        try:
            p_obj = json.loads(peer_rt_cfg.read_text(encoding="utf-8"))
            if isinstance(p_obj, dict) and p_obj.get("qwen_venv_python"):
                py_candidates.append(Path(str(p_obj["qwen_venv_python"])))
        except Exception:
            pass

    venv_py = py_candidates[0]
    runtime_ready = False
    runtime_detail = "未检测到独立语音环境 (.voice-venv)"
    reused_peer_runtime = False

    for cand in py_candidates:
        if not cand.is_file():
            continue
        venv_py = cand
        site_pkgs = cand.parent.parent / "Lib" / "site-packages"
        has_torch = (site_pkgs / "torch").is_dir()
        has_qwen_tts = (site_pkgs / "qwen_tts").is_dir() or any(site_pkgs.glob("qwen_tts*"))
        has_fastapi = (site_pkgs / "fastapi").is_dir()
        has_sf = (
            (site_pkgs / "soundfile.py").is_file()
            or (site_pkgs / "_soundfile.py").is_file()
            or any(site_pkgs.glob("soundfile*"))
        )
        if has_torch and has_qwen_tts and has_fastapi and has_sf:
            runtime_ready = True
            reused_peer_runtime = str(pr) in str(cand) and str(ROOT) not in str(cand)
            runtime_detail = (
                f"已自动适配复用本机已有语音运行库（{cand}）"
                if reused_peer_runtime
                else f"运行库已就绪（{cand}）"
            )
            break
        miss_parts = [
            name
            for ok, name in (
                (has_torch, "PyTorch"),
                (has_qwen_tts, "qwen-tts"),
                (has_fastapi, "FastAPI"),
                (has_sf, "SoundFile"),
            )
            if not ok
        ]
        runtime_detail = f"语音环境缺少组件：{', '.join(miss_parts)}（{cand}）"

    # 2. Check `Qwen3-TTS-12Hz-0.6B-Base` model weights across self, custom root, and peer root
    hf_cache_folder = "models--" + QWEN3_MODEL_REPO.replace("/", "--")
    search_bases: list[Path] = []
    for raw_b in (
        cfg.get("qwen_model_dir"),
        cfg.get("qwen_hf_home"),
        ROOT / "models" / "voice-hub",
        eff_root / "models" / "voice-hub",
        pr / "models" / "voice-hub",
    ):
        if raw_b:
            bp = Path(str(raw_b))
            if bp not in search_bases:
                search_bases.append(bp)
    if peer_rt_cfg.is_file():
        try:
            p_obj = json.loads(peer_rt_cfg.read_text(encoding="utf-8"))
            if isinstance(p_obj, dict):
                for k in ("qwen_model_dir", "qwen_hf_home"):
                    if p_obj.get(k):
                        bp = Path(str(p_obj[k]))
                        if bp not in search_bases:
                            search_bases.append(bp)
        except Exception:
            pass

    model_dir_found = ""
    for base in search_bases:
        if _is_valid_qwen_model_dir(base):
            model_dir_found = str(base)
            break
        for sub in (base / QWEN3_SHORT_NAME, base / QWEN3_MODEL_REPO):
            if _is_valid_qwen_model_dir(sub):
                model_dir_found = str(sub)
                break
        if model_dir_found:
            break
        for hub_r in (base / "hub" / hf_cache_folder / "snapshots", base / hf_cache_folder / "snapshots"):
            if hub_r.is_dir():
                snaps = [s for s in hub_r.iterdir() if _is_valid_qwen_model_dir(s)]
                if snaps:
                    model_dir_found = str(snaps[0])
                    break
        if model_dir_found:
            break

    reused_peer_model = bool(model_dir_found and str(pr) in model_dir_found and str(ROOT) not in model_dir_found)
    return {
        "runtime_ready": runtime_ready,
        "reused_peer_runtime": reused_peer_runtime,
        "venv_python": str(venv_py),
        "runtime_detail": runtime_detail,
        "model_ready": bool(model_dir_found),
        "reused_peer_model": reused_peer_model,
        "model_path": model_dir_found,
        "all_ready": bool(runtime_ready and model_dir_found),
    }


def _check_codex_cli() -> dict[str, Any]:
    codex_bin = shutil.which("codex") or ""
    if not codex_bin and os.name == "nt":
        npm_codex = Path(os.environ.get("APPDATA", "")) / "npm" / "codex.cmd"
        if npm_codex.is_file():
            codex_bin = str(npm_codex)
    if codex_bin:
        return {
            "id": "codex_cli",
            "title": "本机 Codex CLI 4 并发 15 宫格生图通道",
            "status": "ok",
            "summary": f"已就绪（{Path(codex_bin).name}）",
            "detail": f"支持 4 并发极速绘制 15 宫格与单格重绘（{codex_bin}）",
            "can_install": False,
        }
    return {
        "id": "codex_cli",
        "title": "本机 Codex CLI 4 并发 15 宫格生图通道",
        "status": "warn",
        "summary": "未检测到本机 Codex CLI（可在工作台切换使用云端生图接口）",
        "detail": "如需启用本地 Codex 生图，安装 @openai/codex 并执行 codex login 即可自动启用",
        "can_install": False,
    }


def run_system_check(preferred_root: str = "") -> dict[str, Any]:
    candidates = list_candidate_install_roots()
    eff_root = resolve_preferred_install_root(preferred_root)
    drv = eff_root.drive.upper().rstrip("\\")
    try:
        usage = shutil.disk_usage(str(eff_root if eff_root.exists() else Path(f"{drv}\\")))
        free_gb = round(usage.free / (1024 ** 3), 1)
    except OSError:
        free_gb = 0.0

    mem_item = _probe_memory()
    gpu_item = _probe_gpu()
    storage_item = {
        "id": "storage",
        "title": "非 C 盘运行与缓存存储空间",
        "status": "ok" if (drv != "C:" and free_gb >= 8.0) else ("warn" if free_gb >= 4.0 else "missing"),
        "summary": f"目标路径：{eff_root}（{drv} 盘剩余 {free_gb} GB）",
        "detail": "默认优先存储于程序所在非 C 盘，单条成片落盘即清理中间缓存",
        "can_install": False,
    }
    core_item = _check_core_python_deps()
    ff_item = _check_ffmpeg_engine()
    font_item = _check_cjk_fonts()
    whisper_item = _check_whisper_model(eff_root)
    qwen = check_qwen3_status(eff_root)

    qwen_rt_item = {
        "id": "qwen3_runtime",
        "title": "Qwen3-TTS 本地 5 秒克隆语音运行库（.voice-venv）",
        "status": "ok" if qwen["runtime_ready"] else "missing",
        "summary": (
            "已自动适配复用本机瓜瓜 Qwen3-TTS 语音运行库"
            if qwen["reused_peer_runtime"]
            else ("PyTorch + Qwen3-TTS 独立语音运行库已就绪" if qwen["runtime_ready"] else "未安装 Qwen3 本地克隆语音运行库")
        ),
        "detail": qwen["runtime_detail"],
        "can_install": not qwen["runtime_ready"],
        "install_target": "qwen3_runtime",
    }
    qwen_model_item = {
        "id": "qwen3_model",
        "title": f"Qwen3-TTS 零样本语音大模型（{QWEN3_SHORT_NAME}）",
        "status": "ok" if qwen["model_ready"] else "missing",
        "summary": (
            "已自动适配复用本机瓜瓜 Qwen3-TTS 语音大模型（零重复占用磁盘）"
            if qwen["reused_peer_model"]
            else ("语音大模型权重已就绪" if qwen["model_ready"] else "本地尚未下载 Qwen3-TTS 语音大模型（约 1.5 GB，可多源高速下载）")
        ),
        "detail": qwen["model_path"] if qwen["model_ready"] else "支持魔搭 ModelScope 国内直连 / HF-Mirror / 官方源断点续传下载",
        "can_install": not qwen["model_ready"],
        "install_target": "qwen3_model",
    }
    codex_item = _check_codex_cli()

    items = [
        mem_item,
        gpu_item,
        storage_item,
        core_item,
        ff_item,
        font_item,
        whisper_item,
        qwen_rt_item,
        qwen_model_item,
        codex_item,
    ]
    missing_targets = list(dict.fromkeys(
        it["install_target"] for it in items if it.get("can_install") and it.get("install_target")
    ))
    hard_missing = [it for it in items if it["status"] == "missing"]
    return {
        "ok": True,
        "all_satisfied": len(hard_missing) == 0,
        "missing_count": len(hard_missing),
        "installable_targets": missing_targets,
        "qwen3": qwen,
        "selected_install_root": str(eff_root),
        "candidate_roots": candidates,
        "channels": DOWNLOAD_CHANNELS,
        "items": items,
        "installer": get_env_install_status(),
    }


def get_env_install_status() -> dict[str, Any]:
    with _INSTALL_LOCK:
        return json.loads(json.dumps(_INSTALL_STATE, ensure_ascii=False))


def cancel_env_install_task() -> dict[str, Any]:
    _CANCEL_EVENT.set()
    _append_install_log("收到取消指令，正在安全中止当前下载/安装步骤…")
    return get_env_install_status()


def _check_not_cancelled() -> None:
    if _CANCEL_EVENT.is_set():
        raise InterruptedError("已暂停下载安装")


def _resolve_app_console_python() -> Path:
    exe_cur = Path(sys.executable)
    if exe_cur.name.lower() == "pythonw.exe":
        alt_console = exe_cur.with_name("python.exe")
        if alt_console.is_file():
            exe_cur = alt_console
    candidates = [
        ROOT / "python" / "python.exe",
        ROOT / ".venv" / "Scripts" / "python.exe",
        exe_cur,
    ]
    which_py = shutil.which("python")
    if which_py:
        candidates.append(Path(which_py))
    for c in candidates:
        if c.is_file() and c.name.lower().startswith("python"):
            return c
    raise RuntimeError("未找到本机 Python 解释器")


def _run_pip_with_mirrors(
    python_exe: Path,
    pip_args: list[str],
    temp_dir: Path,
    *,
    progress_start: float,
    progress_end: float,
    phase_label: str,
    custom_index_urls: list[tuple[str, str]] | None = None,
) -> None:
    mirrors = custom_index_urls or PYPI_MIRRORS
    temp_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TEMP"] = str(temp_dir)
    env["TMP"] = str(temp_dir)
    env["PIP_CACHE_DIR"] = str(temp_dir / "pip-cache")
    env["PYTHONUTF8"] = "1"

    last_err = ""
    for m_name, idx_url in mirrors:
        _check_not_cancelled()
        _update_install_state(
            percent=round(progress_start + (progress_end - progress_start) * 0.08, 1),
            phase=f"{phase_label}（正在连接 {m_name}）…",
        )
        _append_install_log(f"{phase_label}：尝试 {m_name} ({idx_url})")
        cmd = [
            str(python_exe), "-m", "pip", "install",
            "--disable-pip-version-check", "--no-cache-dir",
            *pip_args,
            "-i", idx_url,
        ]
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
        )
        line_cnt = 0
        tail_lines: list[str] = []
        try:
            assert proc.stdout is not None
            for raw_ln in proc.stdout:
                if _CANCEL_EVENT.is_set():
                    proc.terminate()
                    raise InterruptedError("已暂停下载安装")
                ln = raw_ln.strip()
                if not ln:
                    continue
                tail_lines.append(ln)
                tail_lines = tail_lines[-12:]
                if any(ln.startswith(k) for k in ("Collecting ", "Downloading ", "Installing collected", "Successfully installed")):
                    line_cnt += 1
                    frac = min(0.95, line_cnt / 14.0)
                    cur_pct = round(progress_start + (progress_end - progress_start) * frac, 1)
                    short_ln = ln[:72]
                    _update_install_state(percent=cur_pct, phase=f"{phase_label}（{m_name}）：{short_ln}")
                    _append_install_log(short_ln)
            rc = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = -1
        if rc == 0:
            _update_install_state(percent=round(progress_end, 1), phase=f"{phase_label}完成")
            _append_install_log(f"{phase_label}（{m_name}）安装成功")
            return
        last_err = " | ".join(tail_lines[-3:]) if tail_lines else f"退出码 {rc}"
        _append_install_log(f"{m_name} 未成功（{last_err[:120]}），切换下一镜像…")

    raise RuntimeError(f"{phase_label}所有镜像源均未完成：{last_err[:220]}")


def _list_repo_files_via_channel(repo_id: str, channel_id: str) -> list[dict[str, Any]]:
    headers = {"User-Agent": "GuashopMaster/1.0"}
    if channel_id == "modelscope":
        api_url = f"https://modelscope.cn/api/v1/models/{repo_id}/repo/files?Recursive=true"
        r = requests.get(api_url, headers=headers, timeout=(10, 25))
        r.raise_for_status()
        body = r.json()
        raw_files = ((body.get("Data") or body.get("data") or {}).get("Files") or [])
        out: list[dict[str, Any]] = []
        for item in raw_files:
            if not isinstance(item, dict) or item.get("Type") == "tree":
                continue
            rel_p = str(item.get("Path") or item.get("Name") or "").strip().lstrip("/")
            if not rel_p or rel_p.startswith(".git") or rel_p.lower().endswith(".md"):
                continue
            dl_url = f"https://modelscope.cn/api/v1/models/{repo_id}/repo?Revision=master&FilePath={quote(rel_p, safe='')}"
            out.append({"path": rel_p, "size": int(item.get("Size") or 0), "url": dl_url})
        if not out:
            raise RuntimeError("ModelScope 未返回有效模型文件清单")
        return out

    host = "https://hf-mirror.com" if channel_id == "hf_mirror" else "https://huggingface.co"
    out_hf: list[dict[str, Any]] = []
    pending_dirs: list[str] = [""]
    visited_dirs: set[str] = set()
    while pending_dirs:
        cur_sub = pending_dirs.pop(0)
        if cur_sub in visited_dirs:
            continue
        visited_dirs.add(cur_sub)
        tree_url = (
            f"{host}/api/models/{repo_id}/tree/main"
            if not cur_sub
            else f"{host}/api/models/{repo_id}/tree/main/{quote(cur_sub, safe='/')}"
        )
        r = requests.get(tree_url, headers=headers, timeout=(10, 25))
        r.raise_for_status()
        rows = r.json()
        if not isinstance(rows, list):
            if not cur_sub:
                raise RuntimeError(f"{host} 未返回模型文件树")
            continue
        for item in rows:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "directory":
                sub_p = str(item.get("path") or "").strip("/")
                if sub_p and not sub_p.startswith(".") and not any(seg.startswith(".") for seg in sub_p.split("/")):
                    pending_dirs.append(sub_p)
                continue
            if item.get("type") != "file":
                continue
            rel_p = str(item.get("path") or "").strip().lstrip("/")
            if not rel_p or rel_p.startswith(".git") or rel_p.lower().endswith(".md"):
                continue
            sz = int((item.get("lfs") or {}).get("size") or item.get("size") or 0)
            out_hf.append({"path": rel_p, "size": sz, "url": f"{host}/{repo_id}/resolve/main/{quote(rel_p, safe='/')}"})
    if not out_hf:
        raise RuntimeError(f"{host} 模型文件清单为空")
    return out_hf


def _download_repo_with_progress(
    repo_id: str,
    dest_dir: Path,
    *,
    preferred_channel: str = "auto",
    progress_start: float = 10.0,
    progress_end: float = 98.0,
    label: str = "Qwen3-TTS 语音模型",
) -> Path:
    base_channels = (
        ["hf_mirror", "huggingface"]
        if repo_id.lower().startswith("systran/")
        else ["modelscope", "hf_mirror", "huggingface"]
    )
    order = (
        base_channels
        if preferred_channel in ("", "auto") or preferred_channel not in base_channels
        else [preferred_channel, *[c for c in base_channels if c != preferred_channel]]
    )
    channel_names = {
        "modelscope": "阿里云魔搭国内源",
        "hf_mirror": "HF-Mirror 国内镜像",
        "huggingface": "HuggingFace 官方源",
    }
    dest_dir.mkdir(parents=True, exist_ok=True)
    last_exc = ""

    for ch in order:
        _check_not_cancelled()
        ch_label = channel_names.get(ch, ch)
        try:
            _update_install_state(phase=f"正在从【{ch_label}】获取 {label} 清单…")
            _append_install_log(f"连接 {ch_label} 获取 {repo_id} 文件清单…")
            files = _list_repo_files_via_channel(repo_id, ch)
            total_bytes = sum(max(0, int(f.get("size") or 0)) for f in files)
            done_bytes = 0
            for f in files:
                fp = dest_dir / f["path"]
                exp_sz = int(f.get("size") or 0)
                if fp.is_file() and exp_sz > 0 and fp.stat().st_size == exp_sz:
                    done_bytes += exp_sz

            t_start_clock = time.monotonic()
            session_dl = 0
            for idx_f, f in enumerate(files, 1):
                _check_not_cancelled()
                rel_p = f["path"]
                exp_sz = int(f.get("size") or 0)
                target_file = dest_dir / rel_p
                target_file.parent.mkdir(parents=True, exist_ok=True)
                if target_file.is_file() and exp_sz > 0 and target_file.stat().st_size == exp_sz:
                    continue

                part_file = target_file.with_suffix(target_file.suffix + ".part")
                existing_part = part_file.stat().st_size if part_file.is_file() else 0
                req_headers = {"User-Agent": "GuashopMaster/1.0"}
                if existing_part > 0 and exp_sz > existing_part:
                    req_headers["Range"] = f"bytes={existing_part}-"
                else:
                    existing_part = 0

                with requests.get(f["url"], headers=req_headers, stream=True, timeout=(15, 60), allow_redirects=True) as resp:
                    if resp.status_code == 416:
                        existing_part = 0
                    elif resp.status_code not in (200, 206):
                        raise RuntimeError(f"HTTP {resp.status_code} ({rel_p})")
                    mode_open = "ab" if (resp.status_code == 206 and existing_part > 0) else "wb"
                    if mode_open == "wb":
                        existing_part = 0
                    done_in_file = existing_part
                    cl_hdr = int(resp.headers.get("Content-Length") or 0)
                    if exp_sz <= 0 and cl_hdr > 0:
                        exp_sz = existing_part + cl_hdr
                        total_bytes += exp_sz

                    last_ui_ts = 0.0
                    with part_file.open(mode_open) as out_fh:
                        for chunk in resp.iter_content(chunk_size=262144):
                            _check_not_cancelled()
                            if not chunk:
                                continue
                            out_fh.write(chunk)
                            c_len = len(chunk)
                            done_in_file += c_len
                            session_dl += c_len
                            now_m = time.monotonic()
                            if now_m - last_ui_ts >= 0.20:
                                last_ui_ts = now_m
                                elapsed = max(0.2, now_m - t_start_clock)
                                spd = (session_dl / (1024 * 1024)) / elapsed
                                cur_total_done = done_bytes + done_in_file
                                frac = (cur_total_done / total_bytes) if total_bytes > 0 else (idx_f / max(1, len(files)))
                                frac = max(0.0, min(1.0, frac))
                                pct = round(progress_start + (progress_end - progress_start) * frac, 1)
                                dl_mb = round(cur_total_done / (1024 * 1024), 1)
                                tot_mb = round(total_bytes / (1024 * 1024), 1) if total_bytes > 0 else 0.0
                                _update_install_state(
                                    percent=pct,
                                    speed_mbps=round(spd, 2),
                                    downloaded_mb=dl_mb,
                                    total_mb=tot_mb,
                                    phase=(
                                        f"【{ch_label}】正在下载 {label}（{rel_p}）· {dl_mb}/{tot_mb} MB · {spd:.1f} MB/s"
                                        if tot_mb > 0
                                        else f"【{ch_label}】正在下载 {rel_p} · {spd:.1f} MB/s"
                                    ),
                                )
                if exp_sz > 0 and part_file.stat().st_size < exp_sz * 0.98:
                    raise RuntimeError(f"文件大小不完整：{rel_p}")
                part_file.replace(target_file)
                done_bytes += target_file.stat().st_size
                _append_install_log(f"已下载 {rel_p} ({round(target_file.stat().st_size / (1024 * 1024), 1)} MB)")

            _update_install_state(percent=round(progress_end, 1), speed_mbps=0.0, phase=f"{label} 下载完成")
            return dest_dir
        except InterruptedError:
            raise
        except Exception as exc:
            last_exc = f"{ch_label}: {exc}"
            _append_install_log(f"{ch_label} 中断（{exc}），自动切换下一源续传…")

    raise RuntimeError(f"{label}多渠道下载未完成（支持再次点击断点续传）：{last_exc}")


def _install_qwen3_runtime(install_root: Path, temp_dir: Path, p0: float, p1: float) -> Path:
    venv_dir = install_root / ".voice-venv"
    venv_py = venv_dir / "Scripts" / "python.exe"
    if not venv_py.is_file():
        _check_not_cancelled()
        base_py = _resolve_app_console_python()
        _update_install_state(percent=round(p0 + 2, 1), phase=f"正在 {install_root} 创建独立语音环境 .voice-venv…")
        _append_install_log(f"创建虚拟环境：{venv_dir}")
        venv_dir.parent.mkdir(parents=True, exist_ok=True)
        res = subprocess.run(
            [str(base_py), "-m", "venv", str(venv_dir)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=180,
            creationflags=CREATE_NO_WINDOW,
        )
        if res.returncode != 0 or not venv_py.is_file():
            raise RuntimeError(f"创建独立语音环境失败：{(res.stderr or res.stdout or '')[:200]}")

    gpu_info = _probe_gpu()
    mid_p = p0 + (p1 - p0) * 0.58
    site_pkgs = venv_dir / "Lib" / "site-packages"
    if not (site_pkgs / "torch").is_dir():
        if gpu_info.get("has_nvidia"):
            try:
                _run_pip_with_mirrors(
                    venv_py,
                    ["torch==2.9.1", "torchaudio==2.9.1"],
                    temp_dir,
                    progress_start=p0 + 4,
                    progress_end=mid_p,
                    phase_label="安装 PyTorch GPU (CUDA) 加速引擎",
                    custom_index_urls=PYTORCH_CU128_URLS,
                )
            except InterruptedError:
                raise
            except Exception as cuda_exc:
                _append_install_log(f"CUDA 源受限（{cuda_exc}），回退通用 PyTorch 源…")
                _run_pip_with_mirrors(
                    venv_py,
                    ["torch", "torchaudio"],
                    temp_dir,
                    progress_start=p0 + 4,
                    progress_end=mid_p,
                    phase_label="安装 PyTorch 语音推理引擎",
                )
        else:
            _run_pip_with_mirrors(
                venv_py,
                ["torch", "torchaudio"],
                temp_dir,
                progress_start=p0 + 4,
                progress_end=mid_p,
                phase_label="安装 PyTorch (CPU) 语音推理引擎",
            )

    pip_req_args = [
        "qwen-tts==0.1.1", "faster-qwen3-tts==0.3.2", "transformers==4.57.3",
        "fastapi", "uvicorn", "soundfile", "python-multipart", "requests>=2.32", "huggingface_hub",
    ]
    _run_pip_with_mirrors(
        venv_py,
        pip_req_args,
        temp_dir,
        progress_start=mid_p,
        progress_end=p1,
        phase_label="安装 Qwen3-TTS 语音克隆运行库",
    )
    save_runtime_paths_config({
        "install_root": str(install_root),
        "qwen_venv_python": str(venv_py),
    })
    return venv_py


def start_env_install_task(
    *,
    target: str = "qwen3_full",
    channel: str = "auto",
    install_root: str = "",
) -> dict[str, Any]:
    with _INSTALL_LOCK:
        if _INSTALL_STATE.get("running"):
            return get_env_install_status()
        eff_root = resolve_preferred_install_root(install_root)
        drv = eff_root.drive.upper().rstrip("\\")
        candidates = list_candidate_install_roots()
        if drv == "C:" and any(str(c.get("drive") or "").upper() != "C:" for c in candidates):
            eff_root = Path(next(c["path"] for c in candidates if str(c.get("drive") or "").upper() != "C:"))
        _CANCEL_EVENT.clear()
        _INSTALL_STATE.update({
            "running": True,
            "target": str(target or "qwen3_full"),
            "channel": str(channel or "auto"),
            "install_root": str(eff_root),
            "percent": 1.0,
            "phase": f"准备安装目录：{eff_root}…",
            "speed_mbps": 0.0,
            "downloaded_mb": 0.0,
            "total_mb": 0.0,
            "error": "",
            "completed": False,
            "logs": [],
        })
    _append_install_log(f"开始任务 [{target}] · 目录：{eff_root} · 下载通道：{channel}")

    def _worker() -> None:
        try:
            temp_dir = eff_root / "install-temp"
            temp_dir.mkdir(parents=True, exist_ok=True)
            save_runtime_paths_config({"install_root": str(eff_root)})

            steps: list[str] = []
            if target == "all_missing":
                chk = run_system_check(str(eff_root))
                steps = list(chk.get("installable_targets") or [])
                if not steps:
                    steps = ["qwen3_full"]
            elif target == "qwen3_full":
                q_stat = check_qwen3_status(eff_root)
                if not q_stat["runtime_ready"]:
                    steps.append("qwen3_runtime")
                if not q_stat["model_ready"]:
                    steps.append("qwen3_model")
                if not steps:
                    steps = ["qwen3_model"]
            else:
                steps = [target]

            span = 96.0 / max(1, len(steps))
            for idx_s, step_id in enumerate(steps):
                _check_not_cancelled()
                s0 = 2.0 + idx_s * span
                s1 = 2.0 + (idx_s + 1) * span

                if step_id == "core_deps":
                    app_py = _resolve_app_console_python()
                    pkg_specs = [
                        ("pyJianYingDraft", "pyJianYingDraft==0.3.1"),
                        ("edge_tts", "edge-tts==7.3.1"),
                        ("faster_whisper", "faster-whisper==1.2.1"),
                        ("imageio_ffmpeg", "imageio-ffmpeg==0.8.1"),
                        ("rapidocr_onnxruntime", "rapidocr-onnxruntime>=1.4.0"),
                        ("cv2", "opencv-python-headless>=4.8"),
                        ("numpy", "numpy>=1.26"),
                        ("PIL", "Pillow>=10"),
                        ("requests", "requests>=2.32"),
                    ]
                    if not _has_python_module("PySide6"):
                        pkg_specs.insert(0, ("PySide6", "PySide6==6.11.1"))
                    importlib.invalidate_caches()
                    args = [spec for mod_n, spec in pkg_specs if not _has_python_module(mod_n)]
                    if not args:
                        args = ["imageio-ffmpeg==0.8.1"]
                    _run_pip_with_mirrors(
                        app_py,
                        args,
                        temp_dir,
                        progress_start=s0,
                        progress_end=s1,
                        phase_label="补齐主程序核心剪辑、OCR 与 FFmpeg 运行库",
                    )
                    importlib.invalidate_caches()

                elif step_id == "whisper_base":
                    whisper_models_root = eff_root / "models"
                    whisper_dest = whisper_models_root / "faster-whisper-base"
                    _download_repo_with_progress(
                        WHISPER_BASE_REPO,
                        whisper_dest,
                        preferred_channel=(channel if channel != "modelscope" else "hf_mirror"),
                        progress_start=s0,
                        progress_end=s1,
                        label="Faster-Whisper 字幕对齐模型 (base)",
                    )
                    if not ((whisper_dest / "model.bin").is_file() and (whisper_dest / "config.json").is_file()):
                        raise RuntimeError("Faster-Whisper 模型文件校验不完整")
                    save_runtime_paths_config({
                        "install_root": str(eff_root),
                        "whisper_models_dir": str(whisper_models_root),
                    })

                elif step_id == "qwen3_runtime":
                    _install_qwen3_runtime(eff_root, temp_dir, s0, s1)

                elif step_id == "qwen3_model":
                    hf_home = eff_root / "models" / "voice-hub"
                    model_dest = hf_home / QWEN3_SHORT_NAME
                    _download_repo_with_progress(
                        QWEN3_MODEL_REPO,
                        model_dest,
                        preferred_channel=channel,
                        progress_start=s0,
                        progress_end=s1,
                        label=f"Qwen3-TTS 语音大模型 ({QWEN3_SHORT_NAME})",
                    )
                    if not _is_valid_qwen_model_dir(model_dest):
                        raise RuntimeError("Qwen3-TTS 模型校验未通过（需包含主权重与 speech_tokenizer），请重试续传")
                    save_runtime_paths_config({
                        "install_root": str(eff_root),
                        "qwen_hf_home": str(hf_home),
                        "qwen_model_dir": str(model_dest),
                    })

            shutil.rmtree(temp_dir, ignore_errors=True)
            _update_install_state(
                running=False,
                percent=100.0,
                speed_mbps=0.0,
                completed=True,
                phase="全部所选组件下载与适配已完成！",
            )
            _append_install_log("全部下载与安装流程完成")
        except InterruptedError as cancel_exc:
            _update_install_state(
                running=False,
                speed_mbps=0.0,
                error=str(cancel_exc),
                phase="已暂停下载安装（下次点击可自动断点续传）",
            )
        except Exception as exc:
            _append_install_log(f"错误：{exc}")
            _update_install_state(
                running=False,
                speed_mbps=0.0,
                error=str(exc),
                phase=f"安装未完成：{str(exc)[:120]}",
            )

    threading.Thread(target=_worker, name="guashop-env-installer", daemon=True).start()
    return get_env_install_status()
