"""Unified Cloud & Local Codex Providers (`providers.py`) for 瓜瓜带货大师.

Provides `ModelHub(store)`:
1. Isolated DPAPI-backed profile registry (`text`, `image`, `video`) with zero secret leakage in JSON
   and one-click read-only peer key import from 《瓜瓜剪辑大师》 (`sync_keys_from_peer_guagua`).
2. Read-only WeNew connectivity & balance check (`check_wenew_balance`: `GET /models` + `GET /balance`).
3. Fast LLM `chat_complete` (DeepSeek / OpenAI-compatible / Gemini Flash-Lite with thinking disabled
   + deterministic offline fallback for unconfigured unit tests).
4. Concurrent `generate_images_codex` via `codex_imagegen.py --batch` (strictly ChatGPT subscription
   `image_gen`, `OPENAI_API_KEY` stripped) + `generate_image_cloud` (Seedream / Gemini Image / GPT-Image).
5. Pre-validated, idempotent `submit_and_poll_h3_video` (WeNew Upload V2 `POST /upload/sign` + `PUT` +
   `POST /tasks` with `client_task_id`, Metaso H3 / MiniMax V2, and Seedance `ark_video`) persisted in
   `paid-video-jobs` with crash-safe `recover_pending_video_jobs()` so runs NEVER double-charge.
"""
from __future__ import annotations

import base64
import copy
import hashlib
from http.cookiejar import DefaultCookiePolicy
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import threading
import time
from typing import Any, Callable
from urllib.parse import quote, urlsplit
import uuid

import requests
from requests.adapters import HTTPAdapter

from .config import DATA, GUAGUA_PEER_ROOT, OUTPUTS, Store, atomic_json, now_iso
from .voice_hub import read_peer_secret_readonly

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000 if os.name == "nt" else 0)
CODEX_IMAGEGEN_SCRIPT = Path.home() / ".gemini" / "config" / "skills" / "codex-cli-imagegen" / "scripts" / "codex_imagegen.py"

WENEW_DEFAULT_BASE = ""
WENEW_HOSTS: set[str] = set()
DOUBAO_POOL_DEFAULT_GATEWAY = "https://web.008.chat"
DOUBAO_POOL_PROFILE_IDS: dict[str, str] = {
    "text": "doubao-pool-text",
    "image": "doubao-pool-image",
    "video": "doubao-pool-video",
}
WENEW_H3_QUALITIES = ("768p", "1080p")
WENEW_H3_RATIOS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")
WENEW_RETRY_BACKOFFS: tuple[float, ...] = (0.6, 1.4, 3.0)
WENEW_TRANSIENT_STATUSES: frozenset[int] = frozenset({429, 502, 503, 504})
_PUT_RETRY_STATUSES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})
TERMINAL_FAILURE_STATUSES: frozenset[str] = frozenset({
    "failed", "fail", "error", "canceled", "cancelled", "expired", "rejected", "deleted",
})
PENDING_VIDEO_JOB_STATUSES: frozenset[str] = frozenset({
    "submitting", "queued", "running", "pending", "processing", "unknown", "succeeded_download_pending",
})

MODEL_PRESETS: list[dict[str, Any]] = [
    {"id": "doubao-pool-text", "name": "豆包账号池 · 对话与多模态识图", "kind": "text", "protocol": "chat", "base": "https://web.008.chat/v1", "model": "doubao-seed-2-1-lite-260915", "vision": True},
    {"id": "doubao-pool-image", "name": "豆包账号池 · Seedream 2K 无水印生图", "kind": "image", "protocol": "ark_image", "base": "https://web.008.chat/v1", "model": "doubao-seedream-5-0-flash-260915"},
    {"id": "doubao-pool-video", "name": "豆包账号池 · Seedance 2.0 无水印视频", "kind": "video", "protocol": "doubao_pool_video", "base": "https://web.008.chat/v1", "model": "doubao-seedance-2.0-fast"},
    {"id": "qwen-vl", "name": "通义千问 VL · 多模态10%网格定位", "kind": "text", "protocol": "chat", "base": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-vl-max", "vision": True},
    {"id": "qwen-plus", "name": "通义千问 Plus · 跨品文案改写", "kind": "text", "protocol": "chat", "base": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus", "vision": False},
    {"id": "deepseek", "name": "DeepSeek V3 · 极速文案拆解改写", "kind": "text", "protocol": "chat", "base": "https://api.deepseek.com", "model": "deepseek-chat", "vision": False},
    {"id": "deepseek-official-vl", "name": "DeepSeek · 官方多模态识图", "kind": "text", "protocol": "chat", "base": "https://api.deepseek.com", "model": "deepseek-flash", "vision": True},
    {"id": "deepseek-vl", "name": "DeepSeek VL2 · 多模态视觉 (硅基流动)", "kind": "text", "protocol": "chat", "base": "https://api.siliconflow.cn/v1", "model": "deepseek-ai/deepseek-vl2", "vision": True},
    {"id": "gemini", "name": "Gemini Flash-Lite · 多模态识图/文案", "kind": "text", "protocol": "gemini", "base": "https://generativelanguage.googleapis.com/v1beta", "model": "gemini-2.5-flash-lite", "vision": True},
    {"id": "doubao", "name": "豆包方舟 · 多模态与极速文字", "kind": "text", "protocol": "chat", "base": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seed-2-0-lite", "vision": True},
    {"id": "compatible", "name": "通用 OpenAI 兼容多模态/文字", "kind": "text", "protocol": "chat", "base": "https://api.openai.com/v1", "model": "gpt-4o-mini", "vision": True},
    {"id": "manus-text", "name": "Manus · 文字任务", "kind": "text", "protocol": "manus", "base": "https://api.manus.ai/v2", "model": "lite", "vision": False},
    {"id": "seedream", "name": "豆包 Seedream · 商品图生成", "kind": "image", "protocol": "ark_image", "base": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seedream-5-0-flash-260915"},
    {"id": "sraiapi-image", "name": "SRAPI · 多图参考生图 (Gemini / GPT)", "kind": "image", "protocol": "gemini", "base": "https://sraiapi.com/v1beta", "model": "gemini-2.5-flash-image"},
    {"id": "gemini-image", "name": "Gemini · 多图参考生图", "kind": "image", "protocol": "gemini", "base": "https://generativelanguage.googleapis.com/v1beta", "model": "gemini-3.1-flash-image"},
    {"id": "gpt-image", "name": "GPT-Image · 云端生图", "kind": "image", "protocol": "images", "base": "https://api.openai.com/v1", "model": "gpt-image-1"},
    {"id": "manus", "name": "Manus · 图片任务", "kind": "image", "protocol": "manus", "base": "https://api.manus.ai/v2", "model": "lite"},
    {"id": "wenew-h3", "name": "自定义 MiniMax H3 兼容视频网关", "kind": "video", "protocol": "minimax_video", "base": "", "model": "h3_video"},
    {"id": "metaso-h3", "name": "Metaso · MiniMax H3 视频", "kind": "video", "protocol": "minimax_video", "base": "https://metaso.cn/api/minimax/v2", "model": "MiniMax-H3"},
    {"id": "seedance", "name": "火山 Seedance 2.0 视频", "kind": "video", "protocol": "ark_video", "base": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seedance-2-0-260128"},
    {"id": "fal-esrgan-video", "name": "Fal.ai · Real-ESRGAN 视频超分", "kind": "upscale", "protocol": "video_upscale", "base": "https://queue.fal.run/fal-ai/video-upscaler", "model": "RealESRGAN_x2plus"},
    {"id": "replicate-video-sr", "name": "Replicate · Real-ESRGAN 视频超分", "kind": "upscale", "protocol": "video_upscale", "base": "https://api.replicate.com/v1", "model": "lucataco/real-esrgan-video"},
    {"id": "custom-video-upscale", "name": "通用 REST · 外接视频超分 API", "kind": "upscale", "protocol": "video_upscale", "base": "https://api.openai.com/v1/videos/upscale", "model": "video-sr-1080p"},
    {"id": "dashscope-wan-animate-move", "name": "阿里云百炼 · Wan2.2 动作复刻(换人+换景)", "kind": "motion", "protocol": "video_motion", "base": "https://dashscope.aliyuncs.com/api/v1/services/aigc/image2video/video-synthesis", "model": "wan2.2-animate-move"},
    {"id": "dashscope-wan-animate-mix", "name": "阿里云百炼 · Wan2.2 原景1:1换人跳舞", "kind": "motion", "protocol": "video_motion", "base": "https://dashscope.aliyuncs.com/api/v1/services/aigc/image2video/video-synthesis", "model": "wan2.2-animate-mix"},
    {"id": "fal-kling-motion", "name": "Fal.ai · 可灵/Wan 骨骼动作驱动 API", "kind": "motion", "protocol": "video_motion", "base": "https://queue.fal.run/fal-ai/kling-video/v2.6/standard/motion-control", "model": "kling-motion-control"},
    {"id": "custom-video-motion", "name": "通用 REST · 外接跳舞动作驱动 API", "kind": "motion", "protocol": "video_motion", "base": "https://api.openai.com/v1/videos/motion", "model": "video-motion-1to1"},
]

PROTOCOL_KINDS: dict[str, set[str]] = {
    "chat": {"text"},
    "gemini": {"text", "image"},
    "images": {"image"},
    "ark_image": {"image"},
    "manus": {"text", "image", "video"},
    "ark_video": {"video"},
    "minimax_video": {"video"},
    "doubao_pool_video": {"video"},
    "video_upscale": {"upscale"},
    "video_motion": {"motion"},
}


def is_vision_capable_profile(prof: dict[str, Any] | None) -> bool:
    """Return True if `prof` supports multimodal `image_url` / `inlineData` visual inputs."""
    if not isinstance(prof, dict):
        return False
    if prof.get("vision") is True:
        return True
    if prof.get("vision") is False:
        return False
    proto = str(prof.get("protocol") or "").strip().lower()
    if proto == "gemini":
        return True
    if proto != "chat":
        return False
    mod = str(prof.get("model") or "").strip().lower()
    base = str(prof.get("base") or "").strip().lower()
    # Explicitly exclude pure-text LLM identifiers and official api.deepseek.com (which rejects image_url)
    if "deepseek.com" in base:
        return False
    if mod in {"deepseek-chat", "deepseek-v3", "deepseek-reasoner", "deepseek-r1", "qwen-plus", "qwen-turbo", "qwen-max", "qwen-long"}:
        return False
    if any(tok in mod for tok in ("vl", "vision", "qvq", "janus", "deepseek-flash", "4o", "gpt-4.1", "gpt-5", "claude-3", "claude-4", "gemini", "doubao-seed", "omni", "pixtral")):
        return True
    if "008.chat" in base:
        return True
    return False

STAGE_LABELS_CN: dict[str, str] = {
    "importing": "正在导入源素材",
    "waiting_gpu": "云端排队分配 GPU 算力",
    "downloading": "正在读取并校验参考图",
    "detecting": "正在检测画面字幕与水印",
    "removing": "正在无痕清理画面叠加层",
    "generating": "MiniMax H3 正在生成带货音画视频",
    "uploading": "正在封装并生成高清下载链接",
    "merging": "正在合并视频分段",
}

_MASKED_SECRET_RE = re.compile(r"^\*{6,64}$")
_PICTURE_TAG_RE = re.compile(r"<Picture\s*(\d+)\s*>", re.IGNORECASE)
_TOOL_VIDEO_CALL_RE = re.compile(
    r"(?:(?:立即直接|请?直接|立即|请)?(?:调用|使用)视频(?:生成)?(?:工具|功能|插件)(?:出片|生成视频|生成)?|(?:立即直接|请?直接|立即|请)?调用工具生成视频)(?:[（(][^）)\n]*[）)])?\s*[：:，,。!]?\s*",
    re.IGNORECASE,
)
_PLAIN_VIDEO_HEAD_RE = re.compile(r"^\s*请?帮我生成(?:一段|一条|个)?视频")
_ANY_UPSTREAM_VID_REF_RE = re.compile(
    r"(?:<<<\s*video_\d+\s*>>>|@\s*(?:视频|video|vid)\s*\d*)",
    re.IGNORECASE,
)
_ANY_UPSTREAM_IMG_REF_RE = re.compile(
    r"(?:"
    r"`?[ \t]*<\s*(?:picture|image|ref(?:erence)?(?:[\s_-]*image)?|参考图片?|图片?)\s*[-_#]?\s*([1-9]|1[0-2])\s*>[ \t]*`?"
    r"|"
    r"`?[ \t]*\[\s*(?:picture|image|ref(?:erence)?(?:[\s_-]*image)?)\s*[-_#]?\s*([1-9]|1[0-2])\s*\][ \t]*`?"
    r"|"
    r"<<<\s*image_([1-9]|1[0-2])\s*>>>"
    r"|"
    r"@\s*(?:参考图片?|图片?|picture|image|img|ref)\s*[-_#]?\s*([1-9]|1[0-2])(?![0-9])"
    r"|"
    r"@\s*(?:参考图片?|图片)(?![0-9A-Za-z])"
    r"|"
    r"(?<![A-Za-z0-9])(?:Picture|Ref(?:erence)?\s+Image)\s*[-_#]?\s*([1-9]|1[0-2])(?![0-9])"
    r")",
    re.IGNORECASE,
)
_CN_NUMBERED_REF_FOR_H3_RE = re.compile(
    r"(?:第\s*([1-9])\s*张参考图片?|参考图片?\s*([1-9])(?![0-9]|\s*(?:格|秒|帧|分钟|倍)))"
)
_GRID_MARKER_CN_MAP: dict[str, str] = {"十五": "15", "十六": "16", "九": "9"}


def is_h3_picture_upstream(prof: dict[str, Any] | None) -> bool:
    """Return True ONLY when upstream is MiniMax H3 (`protocol == 'minimax_video'`), which binds `<Picture N>`.
    Doubao (`doubao_pool_video` / `doubao-pool-image`) and all other models (Seedance, Seedream, Gemini, OpenAI,
    Sub2API, Codex, Motion APIs) use plain Chinese `参考图` / `参考图1` with zero `<Picture N>` and zero `@参考图`."""
    if not isinstance(prof, dict):
        return False
    return str(prof.get("protocol") or "").strip().lower() == "minimax_video"


def adapt_prompt_for_upstream(
    prompt_text: str,
    *,
    for_h3: bool = False,
    ref_count: int = 0,
    is_video: bool = False,
    duration_sec: int = 15,
    ratio: str = "9:16",
) -> str:
    """Adapt reference-image mentions and video headers strictly to the target upstream:
    - MiniMax H3 (`for_h3=True`): `<Picture 1>`, `<Picture 2>`, ...
    - Doubao & all other models (`for_h3=False`): plain `参考图` (when 1 ref) or `参考图1`、`参考图2` (when 2+ refs),
      stripping all `<Picture N>` and `@参考图` / `@图片` / `@视频` symbols."""
    text = _TOOL_VIDEO_CALL_RE.sub("", str(prompt_text or "")).strip()
    text = text.replace("AI原片严禁", "画面里不要")
    text = _ANY_UPSTREAM_VID_REF_RE.sub("原参考视频", text)
    eff_refs = max(0, int(ref_count or 0))

    if for_h3:
        def _h3_repl(m: re.Match[str]) -> str:
            raw_n = next((g for g in m.groups() if g), "1")
            idx = max(1, int(raw_n))
            if eff_refs > 0:
                idx = min(eff_refs, idx)
            return f"<Picture {idx}>"

        text = _ANY_UPSTREAM_IMG_REF_RE.sub(_h3_repl, text)

        def _cn_to_h3_repl(m: re.Match[str]) -> str:
            raw_n = m.group(1) or m.group(2) or "1"
            idx = max(1, int(raw_n))
            if eff_refs > 0 and idx > eff_refs:
                return m.group(0)
            return f"<Picture {idx}>"

        text = _CN_NUMBERED_REF_FOR_H3_RE.sub(_cn_to_h3_repl, text)
    else:
        mentioned_slots: list[int] = []
        for m_scan in _ANY_UPSTREAM_IMG_REF_RE.finditer(text):
            g_val = next((g for g in m_scan.groups() if g), "1")
            mentioned_slots.append(max(1, int(g_val)))
        for m_cn in re.finditer(r"参考图片?\s*([1-9])(?![0-9])", text):
            mentioned_slots.append(int(m_cn.group(1)))
        max_slot = max(mentioned_slots) if mentioned_slots else (1 if eff_refs <= 1 else eff_refs)
        use_numbered = (eff_refs >= 2) or (max_slot >= 2)

        def _plain_ref_repl(m: re.Match[str]) -> str:
            raw_n = next((g for g in m.groups() if g), "1")
            idx = max(1, int(raw_n))
            if eff_refs > 0:
                idx = min(eff_refs, idx)
            tok = f"参考图{idx}" if use_numbered else "参考图"
            end_pos = m.end()
            need_space = end_pos < len(text) and text[end_pos].isdigit()
            return f"{tok} " if need_space else tok

        text = _ANY_UPSTREAM_IMG_REF_RE.sub(_plain_ref_repl, text)
        text = re.sub(r"(参考图\d*)\s*[（(]\s*\1\s*[)）]", r"\1", text)
        text = re.sub(r"(?<![A-Za-z0-9])参考\s+(参考图\d*)", r"按\1", text)

        if is_video:
            text = re.sub(
                r"【完整口播正文[｜|]唯一朗读依据】[\s\S]*?(?:正文[：:]\s*)([\s\S]+?)\s*$",
                lambda m: (
                    "人物对着镜头自然清晰说出以下台词（只说一遍，不重读不漏字）：“"
                    + " ".join(ln.strip() for ln in (m.group(1) or "").strip().splitlines() if ln.strip()).strip("“”\"")
                    + "”"
                )
                if (m.group(1) or "").strip()
                else "",
                text,
            )
            text = text.replace("【完整口播正文", "【完整台词")
            text = re.sub(r"(?m)^[ \t]*口播定位[：:][^\n]*不额外朗读[^\n]*\n?", "", text)
            text = text.replace("口播定位：", "台词对应：").replace("口播定位:", "台词对应：")
            text = re.sub(
                r"(15|16|9|十五|十六|九)宫格(?:分镜)?",
                lambda m: f"{_GRID_MARKER_CN_MAP.get(m.group(1), m.group(1))}格分镜",
                text,
            )

    if is_video:
        if not text:
            text = f"帮我生成视频，拍一段{int(duration_sec)}秒{ratio}真人实拍视频。"
        elif not _PLAIN_VIDEO_HEAD_RE.search(text):
            text = re.sub(r"^\s*请?生成视频\s*[：:，,。!]?\s*", "", text).strip()
            if not text:
                text = f"帮我生成视频，拍一段{int(duration_sec)}秒{ratio}真人实拍视频。"
            elif text.startswith("【"):
                text = f"帮我生成视频，拍一段{int(duration_sec)}秒{ratio}真人实拍视频。\n{text}"
            else:
                text = f"帮我生成视频，{text}"

        if eff_refs > 0:
            if for_h3:
                if "<Picture " not in text and "<picture " not in text.lower():
                    tags = "、".join(f"<Picture {i + 1}>" for i in range(eff_refs))
                    text = f"{text}\n参考图片说明：{tags} 为本次提供的参考图片，请保持产品外观与画面主体一致。"
            else:
                if "参考图" not in text and not re.search(r"第[一二三四五1-9]张.*图", text):
                    if eff_refs == 1:
                        text = f"{text}\n补充说明：请严格按上传的参考图保持商品外观与画面主体一致。"
                    else:
                        text = f"{text}\n补充说明：参考图1至参考图{eff_refs}为本次上传的参考图片，请严格保持商品外观与画面主体一致。"

    return text


def _normalize_plain_video_prompt(
    prompt_text: str,
    *,
    duration_sec: int = 15,
    ratio: str = "9:16",
    for_doubao: bool = False,
    ref_count: int = 0,
) -> str:
    """Backward-compatible helper delegating to `adapt_prompt_for_upstream`."""
    return adapt_prompt_for_upstream(
        prompt_text,
        for_h3=(not for_doubao),
        ref_count=ref_count,
        is_video=True,
        duration_sec=duration_sec,
        ratio=ratio,
    )

UPLOAD_ID_TTL_SECONDS = 30 * 60.0
_UPLOAD_CACHE_LOCK = threading.RLock()
_UPLOAD_ID_CACHE: dict[tuple[str, str, str], tuple[str, float]] = {}
_FILE_SHA256_CACHE: dict[str, str] = {}
_CODEX_STATUS_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_HTTP_SESSION_LOCK = threading.Lock()
_HTTP_SESSION: requests.Session | None = None
_HTTP_DIRECT_SESSION: requests.Session | None = None

_DOMESTIC_DIRECT_HOST_KEYWORDS: tuple[str, ...] = (
    "008.chat",
    "sraiapi.com",
    "deepseek.com",
    "volces.com",
    "aliyuncs.com",
    "wenew.tv",
    "metaso.cn",
    "siliconflow.cn",
    "bigmodel.cn",
    "doubao.com",
    "byteimg.com",
    "tos-cn-",
    "feishu.cn",
    "qq.com",
    "jinritemai.com",
    "douyin.com",
    "kuaishou.com",
    "1688.com",
    "chanmama.com",
)


class _RelaxedTlsAdapter(HTTPAdapter):
    """Enable `OP_IGNORE_UNEXPECTED_EOF` so domestic gateways/CDNs & TLS 1.3 close-notify quirks never abort mid-read."""

    def init_poolmanager(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        try:
            from urllib3.util.ssl_ import create_urllib3_context

            ctx = create_urllib3_context()
            ctx.options |= getattr(ssl, "OP_IGNORE_UNEXPECTED_EOF", 0)
            kwargs["ssl_context"] = ctx
        except Exception:
            pass
        return super().init_poolmanager(*args, **kwargs)

    def proxy_manager_for(self, proxy, **proxy_kwargs):  # type: ignore[no-untyped-def]
        try:
            from urllib3.util.ssl_ import create_urllib3_context

            ctx = create_urllib3_context()
            ctx.options |= getattr(ssl, "OP_IGNORE_UNEXPECTED_EOF", 0)
            proxy_kwargs["ssl_context"] = ctx
        except Exception:
            pass
        return super().proxy_manager_for(proxy, **proxy_kwargs)


def _is_domestic_direct_host(host_low: str) -> bool:
    if not host_low:
        return False
    if host_low in {"127.0.0.1", "localhost", "::1"}:
        return True
    return any(k in host_low for k in _DOMESTIC_DIRECT_HOST_KEYWORDS)


def _prepare_compact_ref_bytes(rf_p: Path, *, max_edge: int = 1536, quality: int = 88) -> tuple[bytes, str, str]:
    """Compress oversized or opaque PNG reference images in memory to fast high-clarity JPEG (`<=1536px`, `quality=88`),
    preventing multi-MB Base64/multipart gateway timeouts (`HTTP 413/502/524` & `REFERENCE_IMAGES_TOO_LARGE`)."""
    raw_b = rf_p.read_bytes()
    sfx = rf_p.suffix.lower()
    mime_t = mimetypes.guess_type(rf_p.name)[0] or "image/png"
    ext_t = sfx if sfx in {".jpg", ".jpeg", ".png", ".webp"} else ".png"
    try:
        import io
        from PIL import Image as _PILImage, ImageOps as _PILOps

        with _PILImage.open(rf_p) as im_r:
            im_tr = _PILOps.exif_transpose(im_r)
            mw, mh = im_tr.size
            has_alpha = ("A" in im_tr.getbands()) and (im_tr.getextrema()[im_tr.getbands().index("A")][0] < 250)
            need_resize = max_edge > 0 and max(mw, mh) > max_edge
            if (not need_resize) and len(raw_b) <= 380_000 and (sfx in {".jpg", ".jpeg"} or has_alpha):
                return raw_b, mime_t, ext_t
            if need_resize:
                sc_r = float(max_edge) / float(max(mw, mh))
                im_tr = im_tr.resize(
                    (max(64, int(round(mw * sc_r))), max(64, int(round(mh * sc_r)))),
                    _PILImage.Resampling.LANCZOS,
                )
            buf = io.BytesIO()
            if has_alpha:
                bg = _PILImage.new("RGB", im_tr.size, (255, 255, 255))
                rgba = im_tr.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[3])
                im_rgb = bg
            else:
                im_rgb = im_tr.convert("RGB")
            im_rgb.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue(), "image/jpeg", ".jpg"
    except Exception:
        return raw_b, mime_t, ext_t


def _encode_image_ref_data_uri(rf_p: Path, *, max_edge: int = 1536, quality: int = 88) -> str:
    """Encode a reference image to a compact high-quality JPEG data URI (`<=1536px`, `quality=88`)."""
    raw_b, mime_t, _ = _prepare_compact_ref_bytes(rf_p, max_edge=max_edge, quality=quality)
    return f"data:{mime_t};base64,{base64.b64encode(raw_b).decode('ascii')}"


def _get_session() -> requests.Session:
    global _HTTP_SESSION
    if _HTTP_SESSION is not None:
        return _HTTP_SESSION
    with _HTTP_SESSION_LOCK:
        if _HTTP_SESSION is None:
            sess = requests.Session()
            sess.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
            adapter = _RelaxedTlsAdapter(pool_connections=16, pool_maxsize=16)
            sess.mount("https://", adapter)
            sess.mount("http://", adapter)
            _HTTP_SESSION = sess
        return _HTTP_SESSION


def _get_direct_session() -> requests.Session:
    global _HTTP_DIRECT_SESSION
    if _HTTP_DIRECT_SESSION is not None:
        return _HTTP_DIRECT_SESSION
    with _HTTP_SESSION_LOCK:
        if _HTTP_DIRECT_SESSION is None:
            sess = requests.Session()
            sess.trust_env = False
            sess.proxies = {"http": None, "https": None}
            sess.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
            adapter = _RelaxedTlsAdapter(pool_connections=16, pool_maxsize=16)
            sess.mount("https://", adapter)
            sess.mount("http://", adapter)
            _HTTP_DIRECT_SESSION = sess
        return _HTTP_DIRECT_SESSION


def _send_http(method: str, url: str, **kwargs) -> requests.Response:
    """Delegate to `requests.<method>` if monkeypatched in unit tests; otherwise route domestic China
    endpoints direct-first (`trust_env=False`, bypassing local v2rayN `10808` `ConnectionResetError(10054)` resets)
    with automatic fresh-socket & dual-path failover."""
    m_up = str(method or "GET").strip().upper()
    m_low = m_up.lower()
    raw_hdrs = kwargs.get("headers")
    if isinstance(raw_hdrs, dict):
        safe_hdrs: dict[str, str] = {}
        for hk, hv in raw_hdrs.items():
            if hv is None:
                continue
            hk_str = str(hk)
            hv_str = str(hv).strip()
            try:
                hv_str.encode("latin-1")
            except UnicodeEncodeError:
                if hk_str.lower() in {"authorization", "x-api-key", "api-key", "x-goog-api-key"}:
                    raise ValueError("API Key 包含非法中文、空格或全角字符，请在「模型」配置中重新粘贴纯英文数字密钥") from None
                hv_str = quote(hv_str, safe=" ,;:-_./")
            safe_hdrs[hk_str] = hv_str
        kwargs["headers"] = safe_hdrs
    parsed_u = urlsplit(str(url or ""))
    host_low = (parsed_u.hostname or "").lower()
    path_low = (parsed_u.path or "").lower()
    is_loopback = host_low in {"127.0.0.1", "localhost", "::1"}
    if is_loopback:
        kwargs.setdefault("proxies", {"http": None, "https": None})
    fn = getattr(requests, m_low, None)
    if callable(fn) and getattr(fn, "__module__", "") != "requests.api":
        return fn(url, **kwargs)
    req_fn = getattr(requests, "request", None)
    if callable(req_fn) and getattr(req_fn, "__module__", "") != "requests.api":
        return req_fn(m_up, url, **kwargs)

    if is_loopback:
        return _get_direct_session().request(m_up, url, **kwargs)

    is_video_create_post = m_up == "POST" and any(
        seg in path_low for seg in ("/videos/generations", "/video_generation", "/contents/generations/tasks")
    )
    if _is_domestic_direct_host(host_low):
        modes = ("direct_pool", "direct_fresh") if is_video_create_post else ("direct_pool", "direct_fresh", "env_fresh")
    else:
        modes = ("env_pool", "env_fresh") if is_video_create_post else ("env_pool", "env_fresh", "direct_fresh")

    backoffs = (0.35, 0.85, 0.0)
    last_exc: BaseException | None = None
    for idx_m, mode in enumerate(modes):
        call_kw = dict(kwargs)
        if mode == "direct_pool":
            try:
                return _get_direct_session().request(m_up, url, **call_kw)
            except (
                requests.exceptions.ConnectionError,
                requests.exceptions.ChunkedEncodingError,
                requests.exceptions.SSLError,
                ssl.SSLError,
            ) as exc_dp:
                last_exc = exc_dp
        elif mode == "env_pool":
            try:
                return _get_session().request(m_up, url, **call_kw)
            except (
                requests.exceptions.ConnectionError,
                requests.exceptions.ChunkedEncodingError,
                requests.exceptions.SSLError,
                ssl.SSLError,
            ) as exc_ep:
                last_exc = exc_ep
        else:
            fresh_sess = requests.Session()
            fresh_adapter = _RelaxedTlsAdapter(pool_connections=2, pool_maxsize=2)
            fresh_sess.mount("https://", fresh_adapter)
            fresh_sess.mount("http://", fresh_adapter)
            fresh_sess.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
            if mode == "direct_fresh":
                fresh_sess.trust_env = False
                fresh_sess.proxies = {"http": None, "https": None}
                call_kw["proxies"] = {"http": None, "https": None}
            hdrs_copy = dict(call_kw.get("headers") or {})
            hdrs_copy.setdefault("Connection", "close")
            call_kw["headers"] = hdrs_copy
            is_streaming = bool(call_kw.get("stream"))
            try:
                resp = fresh_sess.request(m_up, url, **call_kw)
                if not is_streaming:
                    # Materialize body into `resp._content` before closing one-shot session
                    _ = resp.content
                    fresh_sess.close()
                return resp
            except (
                requests.exceptions.ConnectionError,
                requests.exceptions.ChunkedEncodingError,
                requests.exceptions.SSLError,
                ssl.SSLError,
            ) as exc_fr:
                fresh_sess.close()
                last_exc = exc_fr

        if idx_m + 1 < len(modes) and backoffs[idx_m] > 0:
            time.sleep(backoffs[idx_m])

    if last_exc is not None:
        raise last_exc
    return _get_session().request(m_up, url, **kwargs)


def normalize_wenew_base(raw_url: str) -> str:
    val = str(raw_url or "").strip().rstrip("/")
    if not val:
        return val
    parsed = urlsplit(val)
    host = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/")
    if host in WENEW_HOSTS or (path in {"/docs", "/en/docs"} and parsed.scheme == "https"):
        if path in {"", "/docs", "/en/docs", "/v1", "/api"}:
            port_sfx = f":{parsed.port}" if parsed.port and parsed.port != 443 else ""
            return f"{parsed.scheme}://{parsed.hostname}{port_sfx}/api/v1"
    return val


def is_wenew_base(base: str) -> bool:
    parsed = urlsplit(str(base or "").strip())
    host = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/")
    if parsed.scheme not in {"https", "http"}:
        return False
    if host in WENEW_HOSTS:
        return True
    return path == "/api/v1" and ("wenew" in host)


def is_metaso_base(base: str) -> bool:
    parsed = urlsplit(str(base or "").strip())
    host = (parsed.hostname or "").lower()
    return host == "metaso.cn" and parsed.path.rstrip("/") == "/api/minimax/v2"


def _is_same_host(url_a: str, url_b: str) -> bool:
    ha = (urlsplit(str(url_a or "")).hostname or "").strip().lower()
    hb = (urlsplit(str(url_b or "")).hostname or "").strip().lower()
    return bool(ha and ha == hb)


def _sanitize_api_key(raw_key: str) -> str:
    """Clean invisible zero-width chars, accidental quotes, or duplicate `Bearer ` prefixes, and reject non-ASCII keys
    with a clear Chinese error instead of raw `latin-1 codec can't encode characters` crashes."""
    val = str(raw_key or "").strip()
    val = re.sub(r"[\u200b-\u200f\ufeff\u3000]+", "", val).strip().strip("\"'“”‘’")
    val = re.sub(r"^bearer\s+", "", val, flags=re.IGNORECASE).strip()
    if not val:
        return ""
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in val):
        raise ValueError("API Key 包含非法中文、空格或全角字符，请在「模型」配置中重新粘贴纯英文数字密钥")
    return val


def normalize_base_url(raw_url: str) -> str:
    cleaned = re.sub(r"[\u200b-\u200f\ufeff\u3000]+", "", str(raw_url or "")).strip()
    cleaned = re.sub(r"^(https?)：//", r"\1://", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.rstrip("/")
    for accidental_tail in (
        "/chat/completions",
        "/images/generations",
        "/images/edits",
        "/images/batches",
        "/responses",
    ):
        if cleaned.lower().endswith(accidental_tail):
            cleaned = cleaned[: -len(accidental_tail)].rstrip("/")
            break
    val = normalize_wenew_base(cleaned)
    if not val or re.search(r"[\x00-\x20\\]", val):
        raise ValueError("接口 Base URL 格式无效")
    u = urlsplit(val)
    if u.username or u.password or u.query or u.fragment or not u.hostname:
        raise ValueError("接口地址不能包含账号、密钥、查询参数或片段")
    if u.scheme != "https" and not (u.scheme == "http" and u.hostname in {"127.0.0.1", "localhost", "::1"}):
        raise ValueError("云端模型接口必须使用 HTTPS（本机测试地址允许 HTTP）")
    return val


def _openai_v1_base(base: str) -> str:
    """Resolve OpenAI-compatible `/v1` base when user enters a bare root domain such as `https://sraiapi.com/`."""
    b = str(base or "").strip().rstrip("/")
    if not b:
        return b
    u = urlsplit(b)
    host_l = (u.hostname or "").lower()
    path_c = u.path.rstrip("/")
    if path_c == "":
        if "deepseek.com" in host_l:
            return b
        return f"{b}/v1"
    if path_c.lower().endswith("/v1beta"):
        return f"{b[: -len('/v1beta')].rstrip('/')}/v1"
    return b


def _gemini_v1beta_base(base: str) -> str:
    """Resolve Gemini `:generateContent` `/v1beta` base when user enters `https://sraiapi.com` or `https://sraiapi.com/v1`."""
    b = str(base or "").strip().rstrip("/")
    if not b:
        return b
    u = urlsplit(b)
    path_c = u.path.rstrip("/")
    if path_c in {"", "/v1"}:
        return f"{u.scheme}://{u.netloc}/v1beta"
    return b


def _extract_image_from_any_json(rj: Any) -> tuple[bytes | None, str]:
    """Universal image extractor across Gemini (`candidates[].content.parts[].inlineData`), OpenAI Images (`data[].b64_json`/`url`),
    OpenAI Chat Multimodal (`choices[].message.content` markdown/data-URI/`images[]`), and OpenAI Responses (`output[].result`)."""
    if not isinstance(rj, dict):
        return None, ""

    cands = rj.get("candidates")
    if isinstance(cands, list) and cands:
        parts = ((cands[0] if isinstance(cands[0], dict) else {}).get("content") or {}).get("parts") or []
        for cp in parts:
            if not isinstance(cp, dict):
                continue
            inline = cp.get("inlineData") or cp.get("inline_data") or {}
            if isinstance(inline, dict) and inline.get("data"):
                raw_d = re.sub(r"\s+", "", str(inline["data"]))
                return base64.b64decode(raw_d), ""
            f_data = cp.get("fileData") or cp.get("file_data") or {}
            if isinstance(f_data, dict) and str(f_data.get("fileUri") or f_data.get("file_uri") or "").startswith("http"):
                return None, str(f_data.get("fileUri") or f_data.get("file_uri"))

    data_arr = rj.get("data")
    if isinstance(data_arr, list) and data_arr:
        first = data_arr[0] if isinstance(data_arr[0], dict) else {}
        b64_s = first.get("b64_json") or first.get("b64") or first.get("base64")
        if isinstance(b64_s, str) and len(b64_s) > 64:
            if b64_s.startswith("data:image/") and "," in b64_s:
                b64_s = b64_s.split(",", 1)[1]
            return base64.b64decode(re.sub(r"\s+", "", b64_s)), ""
        u_cand = first.get("download_url") or first.get("url") or first.get("image_url")
        if isinstance(u_cand, dict):
            u_cand = u_cand.get("url")
        if isinstance(u_cand, str) and u_cand.strip():
            u_s = u_cand.strip()
            if u_s.startswith("data:image/") and "," in u_s:
                return base64.b64decode(re.sub(r"\s+", "", u_s.split(",", 1)[1])), ""
            if u_s.startswith(("http://", "https://")):
                return None, u_s

    out_arr = rj.get("output")
    if isinstance(out_arr, list):
        for out_it in out_arr:
            if not isinstance(out_it, dict):
                continue
            res_b64 = out_it.get("result")
            if isinstance(res_b64, str) and len(res_b64) > 128:
                if res_b64.startswith("data:image/") and "," in res_b64:
                    res_b64 = res_b64.split(",", 1)[1]
                try:
                    return base64.b64decode(re.sub(r"\s+", "", res_b64)), ""
                except Exception:
                    pass

    choices = rj.get("choices")
    if isinstance(choices, list) and choices:
        msg = (choices[0] if isinstance(choices[0], dict) else {}).get("message") or {}
        if isinstance(msg, dict):
            msg_imgs = msg.get("images")
            if isinstance(msg_imgs, list) and msg_imgs:
                im0 = msg_imgs[0]
                if isinstance(im0, str):
                    if im0.startswith("data:image/") and "," in im0:
                        return base64.b64decode(re.sub(r"\s+", "", im0.split(",", 1)[1])), ""
                    if im0.startswith(("http://", "https://")):
                        return None, im0
                elif isinstance(im0, dict):
                    iu = (im0.get("image_url") or {}).get("url") if isinstance(im0.get("image_url"), dict) else (im0.get("url") or im0.get("b64_json") or "")
                    if isinstance(iu, str) and iu.startswith("data:image/") and "," in iu:
                        return base64.b64decode(re.sub(r"\s+", "", iu.split(",", 1)[1])), ""
                    if isinstance(iu, str) and iu.startswith(("http://", "https://")):
                        return None, iu
                    if isinstance(im0.get("b64_json"), str) and len(im0["b64_json"]) > 64:
                        return base64.b64decode(re.sub(r"\s+", "", im0["b64_json"])), ""

            content = msg.get("content")
            text_blobs: list[str] = []
            if isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    inl = part.get("inlineData") or part.get("inline_data") or {}
                    if isinstance(inl, dict) and inl.get("data"):
                        return base64.b64decode(re.sub(r"\s+", "", str(inl["data"]))), ""
                    iu_obj = part.get("image_url")
                    iu_str = iu_obj.get("url") if isinstance(iu_obj, dict) else (iu_obj if isinstance(iu_obj, str) else "")
                    if isinstance(iu_str, str) and iu_str:
                        if iu_str.startswith("data:image/") and "," in iu_str:
                            return base64.b64decode(re.sub(r"\s+", "", iu_str.split(",", 1)[1])), ""
                        if iu_str.startswith(("http://", "https://")):
                            return None, iu_str
                    if isinstance(part.get("b64_json"), str) and len(part["b64_json"]) > 64:
                        return base64.b64decode(re.sub(r"\s+", "", part["b64_json"])), ""
                    if isinstance(part.get("text"), str):
                        text_blobs.append(part["text"])
            elif isinstance(content, str):
                text_blobs.append(content)

            joined_txt = "\n".join(text_blobs)
            if joined_txt:
                m_b64 = re.search(r"data:image/[a-zA-Z0-9.+-]+;base64,([A-Za-z0-9+/=\r\n]+)", joined_txt)
                if m_b64:
                    return base64.b64decode(re.sub(r"\s+", "", m_b64.group(1))), ""
                m_md = re.search(r"!\[[^\]]*\]\((https?://[^\s)]+)\)", joined_txt)
                if m_md:
                    return None, m_md.group(1).strip()
                m_url = re.search(r"(https?://[^\s\"'<>)\]]+\.(?:png|jpg|jpeg|webp)(?:\?[^\s\"'<>)\]]*)?)", joined_txt, flags=re.IGNORECASE)
                if m_url:
                    return None, m_url.group(1).strip()
                m_any_u = re.search(r"!\[[^\]]*\]\(([^\s)]+)\)", joined_txt)
                if m_any_u and m_any_u.group(1).startswith(("http://", "https://")):
                    return None, m_any_u.group(1).strip()

    return None, ""


def normalize_doubao_pool_gateway(raw_url: str = "") -> str:
    """Normalize a Doubao Account Pool root gateway URL (stripping trailing `/v1` or `/api/v3`)."""
    val = str(raw_url or "").strip().rstrip("/")
    if not val:
        val = DOUBAO_POOL_DEFAULT_GATEWAY
    for sfx in ("/api/v3", "/v1"):
        if val.lower().endswith(sfx):
            val = val[: -len(sfx)].rstrip("/")
    return normalize_base_url(val)


def is_doubao_pool_profile(prof: dict[str, Any] | None) -> bool:
    if not isinstance(prof, dict):
        return False
    pid = str(prof.get("id") or "").strip()
    if pid in DOUBAO_POOL_PROFILE_IDS.values():
        return True
    if str(prof.get("protocol") or "") == "doubao_pool_video":
        return True
    return "008.chat" in str(prof.get("base") or "").lower()


def _validation_error(message: str) -> ValueError:
    err = ValueError(message)
    err.error_kind = "validation_error"  # type: ignore[attr-defined]
    err.rejected = True  # type: ignore[attr-defined]
    err.request_sent = False  # type: ignore[attr-defined]
    return err


def _file_sha256(path: Path) -> str:
    st = path.stat()
    fp = f"{path.resolve()}:{st.st_size}:{st.st_mtime_ns}"
    with _UPLOAD_CACHE_LOCK:
        hit = _FILE_SHA256_CACHE.get(fp)
        if hit:
            return hit
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    with _UPLOAD_CACHE_LOCK:
        if len(_FILE_SHA256_CACHE) >= 512:
            _FILE_SHA256_CACHE.pop(next(iter(_FILE_SHA256_CACHE)), None)
        _FILE_SHA256_CACHE[fp] = digest
    return digest


def _probe_codex_cli_status(force: bool = False) -> dict[str, Any]:
    """Fast check for local ChatGPT-authenticated Codex CLI `image_gen` readiness."""
    now_t = time.monotonic()
    cached = _CODEX_STATUS_CACHE.get("data")
    if not force and cached is not None and (now_t - float(_CODEX_STATUS_CACHE.get("ts") or 0.0)) < 60.0:
        return dict(cached)

    if not CODEX_IMAGEGEN_SCRIPT.is_file():
        res = {"ready": False, "script_exists": False, "reason": "未找到 codex_imagegen.py 脚本"}
        _CODEX_STATUS_CACHE.update(ts=now_t, data=res)
        return dict(res)

    env = os.environ.copy()
    for k in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"):
        env.pop(k, None)
    env["PYTHONIOENCODING"] = "utf-8"

    py_exe = Path(sys.executable)
    if py_exe.name.lower() == "pythonw.exe":
        py_exe = py_exe.with_name("python.exe")

    try:
        proc = subprocess.run(
            [str(py_exe), str(CODEX_IMAGEGEN_SCRIPT), "--check"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=5.5,
            creationflags=CREATE_NO_WINDOW,
        )
        raw_out = (proc.stdout or proc.stderr or "").strip()
        parsed = json.loads(raw_out) if raw_out.startswith("{") else {}
        ok = bool(proc.returncode == 0 and parsed.get("ok"))
        res = {
            "ready": ok,
            "script_exists": True,
            "codex_bin": parsed.get("codex_bin", ""),
            "login_status": parsed.get("login_status", ""),
            "version": parsed.get("version", ""),
            "error": "" if ok else str(parsed.get("error") or raw_out[:200]),
        }
    except Exception as exc:
        res = {"ready": False, "script_exists": True, "error": str(exc)[:200]}

    _CODEX_STATUS_CACHE.update(ts=now_t, data=res)
    return dict(res)


def _deterministic_offline_chat_fallback(prompt: str, system: str = "") -> str:
    """Deterministic offline template generator used ONLY when no LLM API key is configured."""
    combined = f"{system}\n{prompt}"
    low = combined.lower()

    # Extract product name hint if present in prompt
    prod_match = re.search(r"(?:商品名称|产品名称|单品|产品|商品)[：:\s]*([^\n，,。；;]{2,28})", combined)
    prod_name = prod_match.group(1).strip() if prod_match else "本款严选好物"

    wants_json = (
        "json" in low
        or "返回json" in combined
        or "输出json" in combined
        or bool(re.search(r"\{\s*\"(?:shots|segments|scripts|items|selling_points|title|hook)\"", combined))
    )
    if wants_json:
        if "selling_points" in low and "pain_points" in low:
            return json.dumps({
                "name": prod_name,
                "selling_points": ["核心卖点直观可见", "做工扎实上手顺滑", "日常高频实用耐用"],
                "target_audience": "注重品质与实用性的日常家庭与上班族",
                "pain_points": "普通款式不好用、费时费力还容易踩坑",
                "cta_offer": "趁活动赶紧去左下角小黄车带回家试试",
            }, ensure_ascii=False, indent=2)
        if "shots" in low or "storyboard" in low or "分镜" in combined:
            return json.dumps({
                "product_name": prod_name,
                "shots": [
                    {"index": 1, "slot": "hook", "duration_sec": 2.5, "visual": f"近景快切展示{prod_name}使用痛点对比", "line": f"平时最怕踩坑的朋友先别划走，看看这款{prod_name}！"},
                    {"index": 2, "slot": "pain", "duration_sec": 2.5, "visual": "特写传统普通款不便之处", "line": "以前用的普通款不仅麻烦，关键时候还总掉链子。"},
                    {"index": 3, "slot": "doubt", "duration_sec": 2.5, "visual": "双手对比材质细节特写", "line": "很多人问这么小巧真的好用吗？咱们直接看实测细节。"},
                    {"index": 4, "slot": "solution", "duration_sec": 3.0, "visual": f"微距特写演示{prod_name}核心功能与顺滑质感", "line": f"你看{prod_name}升级了核心结构，上手一秒就能感受到差别。"},
                    {"index": 5, "slot": "proof", "duration_sec": 2.5, "visual": "真实生活场景实测耐受表现", "line": "不管是日常高频用还是外出带着，稳稳当当特别省心。"},
                    {"index": 6, "slot": "cta", "duration_sec": 2.0, "visual": f"手持{prod_name}展示套装与左下角引导", "line": "趁现在活动划算，点左下角小黄车赶紧带一套回去！"},
                ],
            }, ensure_ascii=False, indent=2)
        return json.dumps({
            "ok": True,
            "product_name": prod_name,
            "titles": [f"别再乱买普通款了", f"试试这款{prod_name}", "实用省心真香"],
            "script": (
                f"还在为日常不好用发愁的朋友先停一下！以前踩过不少普通款的坑，"
                f"直到换了这款{prod_name}，上手细节扎实、核心体验一眼可见，"
                f"日常实测省心又耐用，趁活动赶紧去左下角小黄车带回去试试！"
            ),
        }, ensure_ascii=False, indent=2)

    return (
        f"平时总怕买错踩坑的朋友先别划走！以前用的普通款费劲又不耐用，"
        f"直到换上这款{prod_name}，核心细节升级特别直观，上手顺滑省心，"
        f"日常实测稳定靠谱，趁现在活动划算，赶紧去左下角小黄车带一套回家！"
    )


def _classify_peer_preset_family(p: dict[str, Any]) -> str:
    """Identify whether a peer Guagua profile belongs to `doubao_pool`, `deepseek`, `wenew-h3`, `metaso-h3`, `manus`, `gemini`, `qwen`, etc."""
    pid = str(p.get("id") or "").strip().lower()
    proto = str(p.get("protocol") or "").strip().lower()
    base = str(p.get("base") or "").strip().lower()
    pool_grp = str(p.get("pool_group") or "").strip().lower()
    if "008.chat" in base or pool_grp.startswith("doubao_pool") or pid in DOUBAO_POOL_PROFILE_IDS.values() or proto == "doubao_pool_video":
        return "doubao_pool"
    if pid in {"deepseek", "wenew-h3", "metaso-h3", "manus", "manus-text", "manus-video", "gemini", "gemini-image", "doubao", "seedream", "seedance", "gpt-image", "qwen-vl", "qwen-plus"}:
        return pid
    if "deepseek.com" in base:
        return "deepseek"
    if "aliyuncs.com" in base or "dashscope" in base:
        return "qwen-vl" if is_vision_capable_profile(p) else "qwen-plus"
    if "wenew" in base:
        return "wenew-h3"
    if "metaso.cn" in base:
        return "metaso-h3"
    if proto == "manus" or "manus.ai" in base:
        return "manus"
    if proto == "gemini" or "googleapis.com" in base:
        return "gemini"
    if proto in {"ark_image", "ark_video"} or "volces.com" in base:
        return proto
    if proto == "images" or "openai.com" in base:
        return "gpt-image"
    return ""


class ModelHub:
    """Unified Model Registry, Peer Key Importer, LLM Client, Codex Image Batch Runner & Resumable H3 Video Engine."""

    def __init__(self, store: Store | None = None):
        self.store = store or Store(DATA)
        self.telemetry_cb: Callable[[str, str, str], None] | None = None
        self._dp_pool_lock = threading.Lock()
        self._dp_stats_cache: tuple[float, dict[str, Any]] | None = None
        self._dp_failed_accounts: dict[str, tuple[float, str]] = {}
        self._dp_rr_idx: int = 0

    def _emit_pool_log(self, message: str, level: str = "INFO", stage: str = "DOUBAO_POOL") -> None:
        cb = getattr(self, "telemetry_cb", None)
        if callable(cb):
            try:
                cb(str(message), str(level), str(stage))
            except Exception:
                pass

    def _get_cached_doubao_pool_accounts(self, *, gateway: str = "", api_key: str = "") -> tuple[int, list[str]]:
        now_m = time.monotonic()
        with self._dp_pool_lock:
            cached = self._dp_stats_cache
            if cached is not None and (now_m - cached[0]) < 20.0:
                st = cached[1]
            else:
                st = None
        if st is None:
            try:
                st = self.fetch_doubao_pool_stats(
                    gateway=gateway,
                    api_key=api_key,
                    include_accounts=True,
                    timeout=(4.0, 8.0),
                )
                with self._dp_pool_lock:
                    self._dp_stats_cache = (time.monotonic(), st)
            except Exception:
                st = {}
        avail = max(1, int(st.get("available_accounts") or 1))
        items = ((st.get("accounts") or {}).get("items") or []) if isinstance(st.get("accounts"), dict) else []
        acct_ids: list[str] = []
        now_chk = time.monotonic()
        with self._dp_pool_lock:
            expired = [k for k, (until_t, _) in self._dp_failed_accounts.items() if until_t <= now_chk]
            for ek in expired:
                self._dp_failed_accounts.pop(ek, None)
            bad_set = set(self._dp_failed_accounts.keys())
        for it in items:
            if not isinstance(it, dict):
                continue
            st_s = str(it.get("status") or "available").lower()
            if st_s in {"abnormal", "disabled", "paused", "banned", "error", "expired"} or bool(it.get("quota_limited")):
                continue
            raw_cands = [it.get("id"), it.get("account_id"), it.get("uid"), it.get("name")]
            aid = ""
            for rc in raw_cands:
                s_rc = str(rc or "").strip()
                if s_rc:
                    aid = s_rc
                    break
            if aid and aid not in bad_set and aid not in acct_ids:
                acct_ids.append(aid)
        return avail, acct_ids

    @staticmethod
    def _safe_ascii_header_val(raw: str) -> str:
        """Return `raw` only if it encodes cleanly as latin-1/ASCII (preventing http.client UnicodeEncodeError on Chinese account labels)."""
        s = str(raw or "").strip()
        if not s:
            return ""
        try:
            s.encode("latin-1")
            return s
        except UnicodeEncodeError:
            return ""

    def record_doubao_account_failure(self, account_id: str, reason: str, *, cooldown_sec: float = 180.0) -> None:
        aid = str(account_id or "").strip()
        clean_reason = str(reason or "未知错误").strip()[:160]
        if aid:
            with self._dp_pool_lock:
                self._dp_failed_accounts[aid] = (time.monotonic() + max(15.0, float(cooldown_sec)), clean_reason)

    def get_doubao_failed_accounts_snapshot(self) -> dict[str, str]:
        now_m = time.monotonic()
        with self._dp_pool_lock:
            return {
                aid: rsn
                for aid, (until_t, rsn) in self._dp_failed_accounts.items()
                if until_t > now_m
            }

    def _lease_doubao_account_hint(self, acct_ids: list[str], excluded: set[str]) -> str:
        if not acct_ids:
            return ""
        with self._dp_pool_lock:
            n = len(acct_ids)
            for offset in range(n):
                cand = acct_ids[(self._dp_rr_idx + offset) % n]
                if cand not in excluded and cand not in self._dp_failed_accounts:
                    self._dp_rr_idx = (self._dp_rr_idx + offset + 1) % n
                    return cand
            # Fallback if all candidates were tried once: pick next round-robin
            cand_fb = acct_ids[self._dp_rr_idx % n]
            self._dp_rr_idx = (self._dp_rr_idx + 1) % n
            return cand_fb

    def recommend_image_concurrency(
        self,
        total_jobs: int,
        *,
        preferred: str = "auto",
        profile_id: str = "",
    ) -> dict[str, Any]:
        n_jobs = max(1, int(total_jobs or 1))
        try:
            eng = self.ensure_image_engine_ready(preferred=preferred, profile_id=profile_id)
        except Exception:
            return {"workers": min(n_jobs, 4), "available_accounts": 0, "is_doubao_pool": False, "engine_name": "自动"}
        if eng.get("mode") == "codex_cli":
            return {"workers": min(n_jobs, 4), "available_accounts": 4, "is_doubao_pool": False, "engine_name": "Codex CLI"}
        is_dp = bool(eng.get("is_doubao_pool"))
        if is_dp:
            avail, _ = self._get_cached_doubao_pool_accounts()
            workers = max(1, min(n_jobs, min(8, max(2, avail))))
            return {
                "workers": workers,
                "available_accounts": avail,
                "is_doubao_pool": True,
                "engine_name": f"豆包账号池 ({avail}号可用)",
            }
        return {
            "workers": min(n_jobs, 4),
            "available_accounts": 1,
            "is_doubao_pool": False,
            "engine_name": str(eng.get("profile_name") or "云端生图"),
        }

    def recommend_video_concurrency(self, total_jobs: int, *, profile_id: str = "") -> dict[str, Any]:
        """Choose optimal multi-threaded video worker count for multi-segment long videos."""
        n_jobs = max(1, int(total_jobs or 1))
        pid = str(profile_id or "").strip()
        if pid == "local_kenburns_fast":
            return {"workers": min(n_jobs, 4), "available_accounts": 4, "is_doubao_pool": False, "engine_name": "本地动态运镜"}
        try:
            prof, _ = self._resolve_profile("video", pid)
        except Exception:
            return {"workers": min(n_jobs, 2), "available_accounts": 1, "is_doubao_pool": False, "engine_name": "视频通道"}
        if is_doubao_pool_profile(prof):
            avail, _ = self._get_cached_doubao_pool_accounts()
            workers = max(1, min(n_jobs, min(4, max(2, avail))))
            return {
                "workers": workers,
                "available_accounts": avail,
                "is_doubao_pool": True,
                "engine_name": f"豆包账号池 ({avail}号可用)",
            }
        return {
            "workers": min(n_jobs, 3),
            "available_accounts": 1,
            "is_doubao_pool": False,
            "engine_name": str(prof.get("name") or prof.get("id") or "云端视频"),
        }

    def _raw_library(self) -> dict[str, Any]:
        lib = self.store.read("model-library", {"profiles": []})
        if not isinstance(lib, dict):
            lib = {"profiles": []}
        if not isinstance(lib.get("profiles"), list):
            lib["profiles"] = []
        return lib

    def _mask_profile(self, p: dict[str, Any]) -> dict[str, Any]:
        pid = str(p.get("id") or "").strip()
        has_key = bool(self.store.secret(f"model:{pid}")) if pid else False
        out = {
            "id": pid,
            "name": str(p.get("name") or pid),
            "kind": str(p.get("kind") or "text"),
            "protocol": str(p.get("protocol") or "chat"),
            "base": str(p.get("base") or ""),
            "model": str(p.get("model") or ""),
            "vision_capable": is_vision_capable_profile(p),
            "has_key": has_key,
            "masked_key": "************" if has_key else "",
        }
        return out

    def _pending_profile_ids(self) -> set[str]:
        jobs = self.store.read("paid-video-jobs", {})
        locked: set[str] = set()
        if isinstance(jobs, dict):
            for j in jobs.values():
                if isinstance(j, dict) and str(j.get("status") or "").lower() in PENDING_VIDEO_JOB_STATUSES:
                    pid = str(j.get("profile_id") or "").strip()
                    if pid:
                        locked.add(pid)
        return locked

    def _doubao_pool_meta(self) -> dict[str, Any]:
        lib = self._raw_library()
        meta = lib.get("doubao_pool")
        if not isinstance(meta, dict):
            meta = {}
        return {
            "enabled": bool(meta.get("enabled", False)),
            "takeover_all": bool(meta.get("takeover_all", True)),
            "gateway": str(meta.get("gateway") or DOUBAO_POOL_DEFAULT_GATEWAY),
            "chat_model": str(meta.get("chat_model") or "doubao-seed-2-1-lite-260915"),
            "image_model": str(meta.get("image_model") or "doubao-seedream-5-0-flash-260915"),
            "video_model": str(meta.get("video_model") or "doubao-seedance-2.0-fast"),
            "updated_at": str(meta.get("updated_at") or ""),
        }

    def fetch_doubao_pool_stats(
        self,
        *,
        gateway: str = "",
        api_key: str = "",
        include_accounts: bool = True,
        timeout: tuple[float, float] = (6.0, 15.0),
    ) -> dict[str, Any]:
        """Query `GET /v1/stats` on the Doubao Account Pool gateway to inspect available accounts & today's yield."""
        meta = self._doubao_pool_meta()
        gw_root = normalize_doubao_pool_gateway(gateway or meta["gateway"])
        eff_key = str(api_key or "").strip()
        if not eff_key or _MASKED_SECRET_RE.fullmatch(eff_key):
            eff_key = self.store.secret("doubao_pool:api_key") or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['video']}")
        if not eff_key:
            raise ValueError("尚未配置豆包账号池 API 密钥（sk-...）")

        url = f"{gw_root}/v1/stats"
        headers = {"Authorization": f"Bearer {eff_key}", "Accept": "application/json"}
        params = {"include_accounts": "true" if include_accounts else "false"}
        try:
            resp = _send_http("GET", url, headers=headers, params=params, timeout=timeout)
        except (requests.RequestException, ssl.SSLError) as exc:
            raise ValueError(f"无法连接豆包账号池网关（{gw_root}）：{exc}") from None

        try:
            if resp.status_code in (401, 403):
                raise ValueError("豆包账号池密钥无效、已过期或无访问权限，请核对 sk-... 密钥")
            if resp.status_code >= 400:
                detail = ""
                try:
                    detail = str((resp.json() or {}).get("detail") or "")
                except Exception:
                    detail = (resp.text or "")[:160]
                raise ValueError(f"豆包账号池统计接口返回异常（HTTP {resp.status_code}）：{detail}")
            data = resp.json() if resp.content else {}
        finally:
            resp.close()

        if not isinstance(data, dict):
            raise ValueError("豆包账号池未返回有效 JSON 统计结构")

        accs_obj = data.get("accounts") if isinstance(data.get("accounts"), dict) else {}
        avail = int(data.get("available_accounts") if data.get("available_accounts") is not None else accs_obj.get("available", 0))
        idle_avail = int(data.get("idle_available_accounts") if data.get("idle_available_accounts") is not None else accs_obj.get("idle_available", avail))
        total = int(data.get("total_accounts") if data.get("total_accounts") is not None else accs_obj.get("total", 0))
        busy = int(data.get("busy_accounts") if data.get("busy_accounts") is not None else accs_obj.get("busy", 0))
        vid_today = int(data.get("today_video_count") or 0)
        img_today = int(data.get("today_image_count") or 0)
        tot_today = int(data.get("today_total_generations") or (vid_today + img_today))
        masked_tail = eff_key[:7] + "****" + eff_key[-4:] if len(eff_key) >= 12 else "************"

        return {
            "ok": True,
            "configured": True,
            "online": True,
            "enabled": meta["enabled"],
            "takeover_all": meta["takeover_all"],
            "gateway": gw_root,
            "masked_key": masked_tail,
            "scope": str(data.get("scope") or "user_pool"),
            "key_name": str(data.get("key_name") or ""),
            "date": str(data.get("date") or ""),
            "available_accounts": avail,
            "idle_available_accounts": idle_avail,
            "total_accounts": total,
            "busy_accounts": busy,
            "today_video_count": vid_today,
            "today_image_count": img_today,
            "today_total_generations": tot_today,
            "accounts": {
                "total": total,
                "available": avail,
                "idle_available": idle_avail,
                "busy": busy,
                "quota_limited": int(accs_obj.get("quota_limited") or 0),
                "abnormal": int(accs_obj.get("abnormal") or 0),
                "paused_or_pending": int(accs_obj.get("paused_or_pending") or 0),
                "bound_proxy": int(accs_obj.get("bound_proxy") or 0),
                "items": list(accs_obj.get("items") or []) if include_accounts else [],
            },
            "summary_badge": f"豆包池 {avail}/{total} 可用",
        }

    def get_doubao_pool_status(self, *, refresh_remote: bool = True, include_accounts: bool = True) -> dict[str, Any]:
        """Return safe Doubao Account Pool status for bootstrap & topbar pill without throwing on offline network."""
        meta = self._doubao_pool_meta()
        saved_key = self.store.secret("doubao_pool:api_key") or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['video']}")
        if not saved_key:
            return {
                "ok": True,
                "configured": False,
                "online": False,
                "enabled": False,
                "takeover_all": True,
                "gateway": meta["gateway"],
                "masked_key": "",
                "available_accounts": 0,
                "idle_available_accounts": 0,
                "total_accounts": 0,
                "busy_accounts": 0,
                "today_video_count": 0,
                "today_image_count": 0,
                "accounts": {"total": 0, "available": 0, "idle_available": 0, "busy": 0, "items": []},
                "summary_badge": "豆包账号池",
            }
        masked_tail = saved_key[:7] + "****" + saved_key[-4:] if len(saved_key) >= 12 else "************"
        if not refresh_remote:
            return {
                "ok": True,
                "configured": True,
                "online": True,
                "enabled": meta["enabled"],
                "takeover_all": meta["takeover_all"],
                "gateway": meta["gateway"],
                "masked_key": masked_tail,
                "available_accounts": 0,
                "idle_available_accounts": 0,
                "total_accounts": 0,
                "busy_accounts": 0,
                "today_video_count": 0,
                "today_image_count": 0,
                "accounts": {"total": 0, "available": 0, "idle_available": 0, "busy": 0, "items": []},
                "summary_badge": "豆包池已接入" if meta["enabled"] else "豆包池已停用",
            }
        try:
            st = self.fetch_doubao_pool_stats(gateway=meta["gateway"], api_key=saved_key, include_accounts=include_accounts)
            st["enabled"] = meta["enabled"]
            st["takeover_all"] = meta["takeover_all"]
            if not meta["enabled"]:
                st["summary_badge"] = f"豆包池已暂停 ({st['available_accounts']}/{st['total_accounts']})"
            return st
        except Exception as exc:
            return {
                "ok": True,
                "configured": True,
                "online": False,
                "enabled": meta["enabled"],
                "takeover_all": meta["takeover_all"],
                "gateway": meta["gateway"],
                "masked_key": masked_tail,
                "error": str(exc),
                "available_accounts": 0,
                "idle_available_accounts": 0,
                "total_accounts": 0,
                "busy_accounts": 0,
                "today_video_count": 0,
                "today_image_count": 0,
                "accounts": {"total": 0, "available": 0, "idle_available": 0, "busy": 0, "items": []},
                "summary_badge": "豆包池离线",
            }

    def save_doubao_pool_config(
        self,
        *,
        api_key: str = "",
        gateway: str = "",
        takeover_all: bool = True,
        chat_model: str = "doubao-seed-2-1-lite-260915",
        image_model: str = "doubao-seedream-5-0-flash-260915",
        video_model: str = "doubao-seedance-2.0-fast",
        verify_online: bool = True,
    ) -> dict[str, Any]:
        """Validate a single Doubao Pool API key against `/v1/stats`, encrypt in DPAPI, and bind Chat + 2K Image + Seedance Video."""
        meta = self._doubao_pool_meta()
        gw_root = normalize_doubao_pool_gateway(gateway or meta["gateway"])
        raw_key = str(api_key or "").strip()
        if not raw_key or _MASKED_SECRET_RE.fullmatch(raw_key) or "****" in raw_key:
            raw_key = self.store.secret("doubao_pool:api_key") or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['video']}")
        if not raw_key:
            raise ValueError("请粘贴有效的豆包账号池 API 密钥（如 sk-u... 或 sk-adm-...）")

        stats: dict[str, Any] = {}
        if verify_online:
            stats = self.fetch_doubao_pool_stats(gateway=gw_root, api_key=raw_key, include_accounts=True)

        v1_base = f"{gw_root}/v1"
        c_mod = str(chat_model or meta["chat_model"]).strip() or "doubao-seed-2-1-lite-260915"
        i_mod_raw = str(image_model or meta["image_model"]).strip() or "doubao-seedream-5.0-flash"
        if i_mod_raw == "doubao-seedream-5-0-flash-260915":
            i_mod = "doubao-seedream-5.0-flash"
        elif i_mod_raw == "doubao-seedream-5-0-pro-260915":
            i_mod = "doubao-seedream-5.0-pro"
        else:
            i_mod = i_mod_raw
        v_mod_raw = str(video_model or meta["video_model"]).strip() or "doubao-seedance-2.0-fast"
        if v_mod_raw in {"doubao-seedance-2-0-260128", "doubao-seedance-2-0-fast-260128"}:
            v_mod = "doubao-seedance-2.0-fast"
        elif v_mod_raw.startswith("doubao-seedance-2-5"):
            v_mod = "doubao-seedance-2.5"
        else:
            v_mod = v_mod_raw

        pool_records = [
            {
                "id": DOUBAO_POOL_PROFILE_IDS["text"],
                "name": "豆包账号池 · 对话与多模态识图",
                "kind": "text",
                "protocol": "chat",
                "base": v1_base,
                "model": c_mod,
                "vision": True,
                "updated_at": now_iso(),
            },
            {
                "id": DOUBAO_POOL_PROFILE_IDS["image"],
                "name": "豆包账号池 · Seedream 2K 无水印生图",
                "kind": "image",
                "protocol": "ark_image",
                "base": v1_base,
                "model": i_mod,
                "updated_at": now_iso(),
            },
            {
                "id": DOUBAO_POOL_PROFILE_IDS["video"],
                "name": "豆包账号池 · Seedance 2.0 无水印视频",
                "kind": "video",
                "protocol": "doubao_pool_video",
                "base": v1_base,
                "model": v_mod,
                "updated_at": now_iso(),
            },
        ]

        with self.store.lock:
            self.store.secret("doubao_pool:api_key", raw_key)
            for rec in pool_records:
                self.store.secret(f"model:{rec['id']}", raw_key)
            lib = self._raw_library()
            pool_ids = set(DOUBAO_POOL_PROFILE_IDS.values())
            others = [x for x in lib["profiles"] if isinstance(x, dict) and x.get("id") not in pool_ids]
            # Place Doubao Pool profiles at the very top so default resolution picks them first
            lib["profiles"] = pool_records + others
            lib["doubao_pool"] = {
                "enabled": True,
                "takeover_all": bool(takeover_all),
                "gateway": gw_root,
                "chat_model": c_mod,
                "image_model": i_mod,
                "video_model": v_mod,
                "updated_at": now_iso(),
            }
            self.store.write("model-library", lib)

        if not stats:
            stats = self.get_doubao_pool_status(refresh_remote=False)
        stats["enabled"] = True
        stats["takeover_all"] = bool(takeover_all)
        stats["gateway"] = gw_root
        stats["summary_badge"] = f"豆包池 {stats.get('available_accounts', 0)}/{stats.get('total_accounts', 0)} 可用"
        return stats | {"models_state": self.list_profiles(probe_codex=False)}

    def disconnect_doubao_pool(self, *, clear_key: bool = False) -> dict[str, Any]:
        """Pause Doubao Pool 3-channel takeover or completely wipe its stored DPAPI key."""
        with self.store.lock:
            lib = self._raw_library()
            meta = lib.get("doubao_pool") if isinstance(lib.get("doubao_pool"), dict) else {}
            meta["enabled"] = False
            meta["updated_at"] = now_iso()
            lib["doubao_pool"] = meta
            if clear_key:
                locked = self._pending_profile_ids()
                removable = {pid for pid in DOUBAO_POOL_PROFILE_IDS.values() if pid not in locked}
                lib["profiles"] = [x for x in lib["profiles"] if not (isinstance(x, dict) and x.get("id") in removable)]
                self.store.secret("doubao_pool:api_key", "")
                for pid in removable:
                    self.store.secret(f"model:{pid}", "")
            self.store.write("model-library", lib)
        return self.get_doubao_pool_status(refresh_remote=False) | {"models_state": self.list_profiles(probe_codex=False)}

    def _try_auto_sync_live_peer_doubao_pool(self) -> bool:
        """Open-source edition never silently imports local peer secrets unless explicitly enabled via env var."""
        if os.environ.get("GUAGUA_ENABLE_PEER_AUTOSYNC", "").strip() != "1":
            return bool(self.store.secret("doubao_pool:api_key") or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['image']}"))
        if getattr(self, "_peer_dp_checked", False):
            return bool(self.store.secret("doubao_pool:api_key") or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['image']}"))
        try:
            if os.environ.get("GUAGUA_DISABLE_PEER_AUTOSYNC", "").strip() == "1":
                return False
            if self.store.root.resolve() != DATA.resolve():
                return False
            has_local_dp = bool(
                self.store.secret("doubao_pool:api_key")
                or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['image']}")
                or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['video']}")
            )
            self._peer_dp_checked = True
            if has_local_dp:
                return True
            self.sync_keys_from_peer_guagua()
            return bool(self.store.secret("doubao_pool:api_key") or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['image']}"))
        except Exception:
            self._peer_dp_checked = True
            return False

    def list_profiles(self, *, probe_codex: bool = True) -> dict[str, Any]:
        """Return masked `text`, `image`, `video` profiles plus live Codex CLI & Doubao Pool metadata."""
        self._try_auto_sync_live_peer_doubao_pool()
        lib = self._raw_library()
        masked = [self._mask_profile(p) for p in lib["profiles"] if isinstance(p, dict) and p.get("id")]
        if probe_codex or _CODEX_STATUS_CACHE.get("data") is not None:
            codex_info = _probe_codex_cli_status()
        else:
            has_script = CODEX_IMAGEGEN_SCRIPT.is_file()
            codex_info = {"ready": has_script, "script_exists": has_script, "deferred": True}
        dp_meta = self._doubao_pool_meta()
        has_dp_key = bool(self.store.secret("doubao_pool:api_key") or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['video']}"))
        return {
            "profiles": masked,
            "text": [p for p in masked if p["kind"] == "text"],
            "vision": [p for p in masked if p["kind"] == "text" and p.get("vision_capable")],
            "image": [p for p in masked if p["kind"] == "image"],
            "video": [p for p in masked if p["kind"] == "video"],
            "upscale": [p for p in masked if p["kind"] == "upscale"],
            "motion": [p for p in masked if p["kind"] == "motion"],
            "presets": copy.deepcopy(MODEL_PRESETS),
            "codex_cli_ready": bool(codex_info.get("ready")),
            "codex_cli": codex_info,
            "doubao_pool": dp_meta | {"configured": has_dp_key},
        }

    def save_profile(self, profile: dict[str, Any], api_key: str = "") -> dict[str, Any]:
        if not isinstance(profile, dict):
            raise ValueError("模型配置格式无效")
        pid = str(profile.get("id") or "").strip() or uuid.uuid4().hex
        if not re.fullmatch(r"[A-Za-z0-9._\-]{2,64}", pid):
            raise ValueError("模型配置 ID 格式无效")

        preset = next((x for x in MODEL_PRESETS if x["id"] == pid), None)
        kind = str(profile.get("kind") or (preset["kind"] if preset else "text")).strip()
        raw_base = str(profile.get("base") or profile.get("base_url") or (preset["base"] if preset else "")).strip()
        base_low = raw_base.lower()

        raw_proto = str(profile.get("protocol") or (preset["protocol"] if preset else "")).strip()
        model_low = str(profile.get("model") or "").strip().lower()
        if not raw_proto:
            if kind == "video":
                if "008.chat" in base_low or "doubao-seedance" in model_low and "/v1" in base_low:
                    raw_proto = "doubao_pool_video"
                elif "volces.com" in base_low:
                    raw_proto = "ark_video"
                elif "manus.ai" in base_low:
                    raw_proto = "manus"
                else:
                    raw_proto = "minimax_video"
            elif kind == "image":
                if "volces.com" in base_low or "008.chat" in base_low:
                    raw_proto = "ark_image"
                elif "googleapis.com" in base_low or "/v1beta" in base_low or any(k in model_low for k in ("gemini", "imagen")):
                    raw_proto = "gemini"
                elif "manus.ai" in base_low:
                    raw_proto = "manus"
                else:
                    raw_proto = "images"
            elif kind == "upscale":
                raw_proto = "video_upscale"
            elif kind == "motion":
                raw_proto = "video_motion"
            else:
                if "googleapis.com" in base_low or "/v1beta" in base_low:
                    raw_proto = "gemini"
                elif "manus.ai" in base_low:
                    raw_proto = "manus"
                else:
                    raw_proto = "chat"
        elif kind == "image" and raw_proto == "images" and ("googleapis.com" in base_low or "/v1beta" in base_low or model_low.startswith(("gemini-", "imagen-"))):
            raw_proto = "gemini"
        protocol = raw_proto
        if protocol not in PROTOCOL_KINDS or kind not in PROTOCOL_KINDS[protocol]:
            raise ValueError(f"模型类型 ({kind}) 与协议 ({protocol}) 不匹配")

        name = str(profile.get("name") or (preset["name"] if preset else pid)).strip()[:100]
        base = normalize_base_url(raw_base)
        model = str(profile.get("model") or "").strip()
        if is_wenew_base(base) and (not model or model.lower() == "minimax-h3"):
            model = "h3_video"
        if not model:
            hit_preset = preset or next((x for x in MODEL_PRESETS if x["kind"] == kind and x["protocol"] == protocol and x["base"] == base), None)
            if hit_preset:
                model = hit_preset["model"]

        raw_clean_key = str(api_key or "").strip()
        is_masked = bool(_MASKED_SECRET_RE.fullmatch(raw_clean_key))
        clean_key = raw_clean_key if is_masked else _sanitize_api_key(raw_clean_key)

        with self.store.lock:
            lib = self._raw_library()
            existing = next((x for x in lib["profiles"] if isinstance(x, dict) and x.get("id") == pid), None)
            existing_key = self.store.secret(f"model:{pid}")
            if is_masked:
                if not existing_key:
                    raise ValueError("请粘贴真实的 API Key，不要填入星号掩码")
                clean_key = ""
            if existing and pid in self._pending_profile_ids():
                changed = any(existing.get(k) != v for k, v in (("kind", kind), ("protocol", protocol), ("base", base), ("model", model)))
                if changed or (clean_key and clean_key != existing_key):
                    raise ValueError("该视频模型仍有未完成的付费云任务，请先执行恢复续查后再修改凭证或地址")
            if existing and existing.get("base") != base and not clean_key and existing_key:
                raise ValueError("更换接口 Base URL 时必须重新输入对应 API Key，防止旧密钥发往新地址")

            record: dict[str, Any] = {
                "id": pid,
                "name": name,
                "kind": kind,
                "protocol": protocol,
                "base": base,
                "model": model,
                "updated_at": now_iso(),
            }
            if "vision" in profile and profile["vision"] is not None:
                record["vision"] = bool(profile["vision"])
            elif preset and "vision" in preset:
                record["vision"] = bool(preset["vision"])
            if clean_key:
                self.store.secret(f"model:{pid}", clean_key)
            lib["profiles"] = [x for x in lib["profiles"] if not (isinstance(x, dict) and x.get("id") == pid)] + [record]
            self.store.write("model-library", lib)

        return self._mask_profile(record)

    def delete_profile(self, profile_id: str) -> dict[str, Any]:
        pid = str(profile_id or "").strip()
        if not pid:
            raise ValueError("请提供要删除的模型配置 ID")
        with self.store.lock:
            if pid in self._pending_profile_ids():
                raise ValueError("该模型仍有关联的未完成付费视频任务，请先执行恢复续查后再删除")
            lib = self._raw_library()
            before = len(lib["profiles"])
            lib["profiles"] = [x for x in lib["profiles"] if not (isinstance(x, dict) and x.get("id") == pid)]
            self.store.write("model-library", lib)
            self.store.secret(f"model:{pid}", "")
        return {"ok": True, "deleted_id": pid, "removed": len(lib["profiles"]) < before}

    def test_model_profile(self, profile_id: str) -> dict[str, Any]:
        """Fast online connectivity & image/text probe for a saved model profile (verifying real API auth & output)."""
        pid = str(profile_id or "").strip()
        if not pid:
            raise ValueError("请先保存并选择要测试的模型配置")
        lib = self._raw_library()
        prof = next((x for x in lib["profiles"] if isinstance(x, dict) and x.get("id") == pid), None)
        if not prof:
            raise ValueError(f"未找到模型配置：{pid}")
        kind = str(prof.get("kind") or "text").strip()
        t0 = time.monotonic()
        if kind == "image":
            import tempfile
            from PIL import Image as _PILImage

            with tempfile.TemporaryDirectory(prefix="guashop_imgtest_") as td:
                td_p = Path(td)
                ref_jpg = td_p / "ref_probe.jpg"
                out_png = td_p / "out_probe.png"
                _PILImage.new("RGB", (360, 640), (245, 240, 232)).save(str(ref_jpg), format="JPEG", quality=85)
                self.generate_image_cloud(
                    "根据参考图生成一张干净极简米白色商品陈列桌面实拍图，无文字无水印",
                    out_png,
                    refs=[str(ref_jpg)],
                    profile_id=pid,
                    size="1024x1536",
                )
                if not out_png.is_file() or out_png.stat().st_size < 256:
                    raise RuntimeError("生图接口连通但未输出有效图片文件")
                kb = round(out_png.stat().st_size / 1024.0, 1)
                sec = round(time.monotonic() - t0, 1)
                return {
                    "ok": True,
                    "profile_id": pid,
                    "kind": kind,
                    "elapsed_sec": sec,
                    "message": f"生图实测通过（带参考图生成成功 · {kb} KB · 耗时 {sec}s）",
                }
        if kind == "text":
            reply = self.chat_complete("请仅回复两个字：连通", profile_id=pid, temperature=0.0)
            sec = round(time.monotonic() - t0, 1)
            return {
                "ok": True,
                "profile_id": pid,
                "kind": kind,
                "elapsed_sec": sec,
                "message": f"语言模型连通正常（回复：{str(reply)[:24]} · 耗时 {sec}s）",
            }
        if kind == "video" and is_wenew_base(str(prof.get("base") or "")):
            return self.check_wenew_balance(pid)
        _p, key_v = self._resolve_profile(kind, pid)
        _sanitize_api_key(key_v)
        v1_b = _openai_v1_base(str(prof.get("base") or ""))
        r_m = _send_http("GET", f"{v1_b}/models", headers={"Authorization": f"Bearer {_sanitize_api_key(key_v)}"}, timeout=(6.0, 15.0))
        try:
            sec = round(time.monotonic() - t0, 1)
            if r_m.status_code == 401:
                raise ValueError("接口返回 HTTP 401，API Key 无效或已过期")
            return {
                "ok": True,
                "profile_id": pid,
                "kind": kind,
                "elapsed_sec": sec,
                "message": f"接口鉴权校验通过（HTTP {r_m.status_code} · 耗时 {sec}s）",
            }
        finally:
            r_m.close()

    def sync_keys_from_peer_guagua(self) -> dict[str, Any]:
        """Read-only import of non-duplicate `deepseek`, `wenew-h3`, `metaso-h3`, `manus`, `gemini`
        profiles & DPAPI keys from peer 《瓜瓜剪辑大师》 into `guashop`'s isolated vault."""
        env_pr = os.environ.get("GUAGUA_PEER_ROOT", "").strip()
        peer_root = Path(env_pr) if env_pr else Path(GUAGUA_PEER_ROOT)
        peer_ml = peer_root / "data" / "model-library.json"
        if not peer_ml.is_file():
            return {"ok": False, "peer_found": False, "imported_count": 0, "skipped_count": 0, "imported": []}

        try:
            peer_data = json.loads(peer_ml.read_text(encoding="utf-8"))
        except Exception as exc:
            return {"ok": False, "peer_found": True, "error": f"读取同机模型库失败：{exc}", "imported_count": 0, "skipped_count": 0, "imported": []}

        peer_profiles = peer_data.get("profiles") if isinstance(peer_data, dict) else []
        if not isinstance(peer_profiles, list):
            peer_profiles = []

        allowed_families = {
            "deepseek", "wenew-h3", "metaso-h3", "manus", "manus-text", "manus-video",
            "gemini", "gemini-image", "doubao", "seedream", "seedance", "ark_image", "ark_video",
            "gpt-image", "qwen-vl", "qwen-plus",
        }
        imported: list[dict[str, Any]] = []
        skipped = 0

        peer_dp_key = ""
        peer_dp_gw = DOUBAO_POOL_DEFAULT_GATEWAY
        peer_dp_chat_mod = "doubao-seed-2-1-lite-260915"
        peer_dp_img_mod = "doubao-seedream-5-0-flash-260915"
        peer_dp_vid_mod = "doubao-seedance-2.0-fast"

        with self.store.lock:
            lib = self._raw_library()
            existing_profiles = [x for x in lib["profiles"] if isinstance(x, dict) and x.get("id")]

            for pp in peer_profiles:
                if not isinstance(pp, dict) or not pp.get("id"):
                    continue
                if str(pp.get("route") or "direct") == "relay":
                    skipped += 1
                    continue
                family = _classify_peer_preset_family(pp)
                if family == "doubao_pool":
                    peer_id_dp = str(pp["id"]).strip()
                    cand_dp_key = read_peer_secret_readonly(f"model:{peer_id_dp}", peer_root)
                    if cand_dp_key:
                        peer_dp_key = peer_dp_key or cand_dp_key
                        try:
                            peer_dp_gw = normalize_doubao_pool_gateway(str(pp.get("base") or peer_dp_gw))
                        except Exception:
                            pass
                        p_kind = str(pp.get("kind") or "").strip()
                        p_mod = str(pp.get("model") or "").strip()
                        if p_kind == "text" and p_mod:
                            peer_dp_chat_mod = p_mod
                        elif p_kind == "image" and p_mod:
                            peer_dp_img_mod = p_mod
                        elif p_kind == "video" and p_mod:
                            peer_dp_vid_mod = p_mod
                    else:
                        skipped += 1
                    continue
                if family not in allowed_families:
                    skipped += 1
                    continue
                peer_id = str(pp["id"]).strip()
                plain_key = read_peer_secret_readonly(f"model:{peer_id}", peer_root)
                if not plain_key:
                    skipped += 1
                    continue

                try:
                    norm_base = normalize_base_url(str(pp.get("base") or ""))
                except ValueError:
                    skipped += 1
                    continue

                kind = str(pp.get("kind") or "text").strip()
                protocol = str(pp.get("protocol") or "chat").strip()
                model = str(pp.get("model") or "").strip()
                if is_wenew_base(norm_base) and (not model or model.lower() == "minimax-h3"):
                    model = "h3_video"

                # Check duplicate by ID or by (kind, protocol, base, model) with an existing key
                dup = next(
                    (
                        ex for ex in existing_profiles
                        if ex["id"] == peer_id
                        or (
                            ex.get("kind") == kind
                            and ex.get("protocol") == protocol
                            and normalize_wenew_base(str(ex.get("base") or "")) == norm_base
                            and str(ex.get("model") or "") == model
                            and bool(self.store.secret(f"model:{ex['id']}"))
                        )
                    ),
                    None,
                )
                if dup is not None and bool(self.store.secret(f"model:{dup['id']}")):
                    skipped += 1
                    continue

                saved_masked = self.save_profile(
                    {
                        "id": peer_id,
                        "name": str(pp.get("name") or family).strip(),
                        "kind": kind,
                        "protocol": protocol,
                        "base": norm_base,
                        "model": model,
                    },
                    api_key=plain_key,
                )
                existing_profiles = [x for x in self._raw_library()["profiles"] if isinstance(x, dict) and x.get("id")]
                imported.append(saved_masked)

            # Bind peer Doubao Account Pool (`008.chat`) into canonical `doubao-pool-*` profiles if not yet configured locally
            has_local_dp_key = bool(
                self.store.secret("doubao_pool:api_key")
                or self.store.secret(f"model:{DOUBAO_POOL_PROFILE_IDS['image']}")
            )
            if not peer_dp_key:
                peer_dp_key = read_peer_secret_readonly("doubao_pool:api_key", peer_root)
            if peer_dp_key and not has_local_dp_key:
                self.save_doubao_pool_config(
                    api_key=peer_dp_key,
                    gateway=peer_dp_gw,
                    takeover_all=True,
                    chat_model=peer_dp_chat_mod,
                    image_model=peer_dp_img_mod,
                    video_model=peer_dp_vid_mod,
                    verify_online=False,
                )
                for dp_pid in DOUBAO_POOL_PROFILE_IDS.values():
                    hit_dp = next((x for x in self._raw_library()["profiles"] if isinstance(x, dict) and x.get("id") == dp_pid), None)
                    if hit_dp:
                        imported.append(self._mask_profile(hit_dp))

        return {
            "ok": True,
            "peer_found": True,
            "imported_count": len(imported),
            "skipped_count": skipped,
            "imported": imported,
        }

    def _resolve_profile(self, kind: str, profile_id: str = "", *, prefer_vision: bool = False, prefer_wenew: bool = False) -> tuple[dict[str, Any], str]:
        pid = str(profile_id or "").strip()
        if pid in DOUBAO_POOL_PROFILE_IDS.values():
            self._try_auto_sync_live_peer_doubao_pool()
        lib = self._raw_library()
        profiles = [x for x in lib["profiles"] if isinstance(x, dict) and x.get("id") and x.get("kind") == kind]
        if pid:
            hit = next((x for x in profiles if x["id"] == pid), None)
            if hit is None:
                if pid in DOUBAO_POOL_PROFILE_IDS.values():
                    raise ValueError(
                        "豆包账号池尚未配置 API 密钥：请点击右上角「模型」填写豆包账号池密钥（sk-...），"
                        "或在下方模型下拉框切换为其他已配置模型。"
                    )
                raise ValueError(f"未找到指定的 {kind} 模型配置：{pid}")
            key = self.store.secret(f"model:{hit['id']}") or (
                self.store.secret("doubao_pool:api_key") if pid in DOUBAO_POOL_PROFILE_IDS.values() else ""
            )
            if not key:
                if pid in DOUBAO_POOL_PROFILE_IDS.values():
                    raise ValueError(
                        "豆包账号池尚未保存有效 API 密钥：请点击右上角「模型」填写豆包账号池密钥（sk-...），"
                        "或在下方模型下拉框切换为其他已配置模型。"
                    )
                raise ValueError(f"模型「{hit.get('name') or pid}」尚未保存 API Key")
            return hit, key

        with_keys = [(x, self.store.secret(f"model:{x['id']}")) for x in profiles]
        with_keys = [(x, k) for x, k in with_keys if k]
        if not with_keys:
            raise LookupError(f"当前尚未配置带有效密钥的 {kind} 模型")

        # Doubao Account Pool 3-channel takeover priority when enabled AND `takeover_all` is True:
        # - Image, Video, and Multimodal Vision calls route directly to Doubao Pool (`008.chat`).
        # - Pure text-only calls (`kind == 'text'` and `not prefer_vision`) prefer a dedicated fast chat API
        #   (e.g. DeepSeek / Qwen / Gemini) when configured so copy rewriting finishes in ~1s without occupying
        #   a Doubao browser slot, while still routing to `doubao-pool-text` when Doubao Pool is the sole text model.
        dp_meta = self._doubao_pool_meta()
        dp_takeover = bool(dp_meta.get("enabled") and dp_meta.get("takeover_all", True))
        if not prefer_wenew and dp_takeover:
            dp_target_id = DOUBAO_POOL_PROFILE_IDS.get(kind, "")
            dp_hit = next(((x, k) for x, k in with_keys if x.get("id") == dp_target_id), None)
            if dp_hit is not None:
                if kind == "text" and not prefer_vision:
                    fast_dedicated_text = next(
                        (
                            (x, k)
                            for x, k in with_keys
                            if not is_doubao_pool_profile(x) and x.get("protocol") in {"chat", "gemini"}
                        ),
                        None,
                    )
                    if fast_dedicated_text is not None:
                        return fast_dedicated_text
                return dp_hit

        # When `takeover_all` is False, prefer dedicated API profiles (e.g. DeepSeek / Qwen / WeNew) before Doubao Pool
        dedicated = [(x, k) for x, k in with_keys if not is_doubao_pool_profile(x)]
        ordered_cands = dedicated + [item for item in with_keys if is_doubao_pool_profile(item[0])] if not dp_takeover else with_keys

        if prefer_wenew:
            wn = next(((x, k) for x, k in ordered_cands if is_wenew_base(str(x.get("base") or ""))), None)
            if wn is not None:
                return wn
        if prefer_vision:
            vis = next(((x, k) for x, k in ordered_cands if is_vision_capable_profile(x)), None)
            if vis is not None:
                return vis
        if kind == "text":
            non_manus = next(((x, k) for x, k in ordered_cands if x.get("protocol") in {"chat", "gemini"}), None)
            if non_manus is not None:
                return non_manus
        return ordered_cands[0]

    def has_configured_vision_model(self, profile_id: str = "") -> bool:
        """Return True if at least one multimodal vision model has an API key configured."""
        lib = self._raw_library()
        profiles = [x for x in lib["profiles"] if isinstance(x, dict) and x.get("id") and x.get("kind") == "text"]
        if profile_id:
            hit = next((x for x in profiles if x["id"] == profile_id), None)
            return bool(hit and is_vision_capable_profile(hit) and self.store.secret(f"model:{hit['id']}"))
        return any(is_vision_capable_profile(x) and bool(self.store.secret(f"model:{x['id']}")) for x in profiles)

    def _wenew_request(
        self,
        base: str,
        api_key: str,
        method: str,
        route: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        timeout: tuple[float, float] = (10.0, 90.0),
    ) -> Any:
        norm_base = normalize_wenew_base(base)
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        m_up = method.upper()
        norm_route = "/" + route.lstrip("/")
        is_task_create = m_up == "POST" and norm_route.rstrip("/") == "/tasks"
        has_cid = isinstance(body, dict) and bool(str(body.get("client_task_id") or "").strip())

        if is_task_create:
            max_attempts = (1 + len(WENEW_RETRY_BACKOFFS)) if has_cid else 1
            retry_statuses: frozenset[int] = frozenset()
            retry_excs: tuple[type[BaseException], ...] = (
                (requests.exceptions.SSLError, requests.exceptions.ConnectionError, ssl.SSLError) if has_cid else ()
            )
        else:
            max_attempts = 1 + len(WENEW_RETRY_BACKOFFS)
            retry_statuses = WENEW_TRANSIENT_STATUSES
            retry_excs = (
                requests.exceptions.SSLError,
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                ssl.SSLError,
            )

        for attempt in range(max_attempts):
            try:
                resp = _send_http(
                    m_up,
                    norm_base + norm_route,
                    headers=headers,
                    json=body,
                    params=params,
                    timeout=timeout,
                    allow_redirects=False,
                )
                try:
                    ct = str((resp.headers or {}).get("Content-Type", "") or "")
                    if not (200 <= resp.status_code < 300):
                        if resp.status_code in retry_statuses and attempt + 1 < max_attempts:
                            time.sleep(WENEW_RETRY_BACKOFFS[attempt])
                            continue
                        try:
                            payload = resp.json() if "json" in ct.lower() else {}
                        except ValueError:
                            payload = {}
                        err_obj = (payload.get("error") if isinstance(payload, dict) else None) or {}
                        code = str(err_obj.get("code") or f"http_{resp.status_code}")
                        msg = str(err_obj.get("message") or f"HTTP {resp.status_code}")
                        exc = ValueError(f"WeNew 接口返回错误 [{code}]：{msg}")
                        exc.http_status = resp.status_code  # type: ignore[attr-defined]
                        exc.wenew_code = code  # type: ignore[attr-defined]
                        exc.rejected = 400 <= resp.status_code < 500 and resp.status_code not in {408, 409}  # type: ignore[attr-defined]
                        if resp.status_code in {400, 401, 402, 403, 422, 429} and not (m_up == "GET" and norm_route.startswith("/tasks/")):
                            exc.request_sent = False  # type: ignore[attr-defined]
                        raise exc
                    if resp.status_code == 204 or "json" not in ct.lower():
                        return None
                    try:
                        return resp.json()
                    except ValueError:
                        return None
                finally:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()
            except ValueError:
                raise
            except (requests.RequestException, ssl.SSLError) as net_exc:
                if retry_excs and isinstance(net_exc, retry_excs) and attempt + 1 < max_attempts:
                    time.sleep(WENEW_RETRY_BACKOFFS[attempt])
                    continue
                err = ValueError(f"WeNew 网络连接异常：{net_exc}")
                err.network_error = True  # type: ignore[attr-defined]
                raise err from None
        raise AssertionError("unreachable")

    def check_wenew_balance(self, profile_id: str = "") -> dict[str, Any]:
        """Read-only `GET /models` + `GET /balance` check against WeNew API."""
        prof, key = self._resolve_profile("video", profile_id, prefer_wenew=True)
        base = str(prof.get("base") or WENEW_DEFAULT_BASE)
        if not is_wenew_base(base):
            raise ValueError(f"模型「{prof.get('name')}」不是 WeNew 接口地址（当前：{base}）")

        models_raw = self._wenew_request(base, key, "GET", "/models", timeout=(8.0, 20.0))
        if not isinstance(models_raw, list):
            raise ValueError("WeNew 未返回有效模型列表")
        model_ids = [str(m.get("id") or "") for m in models_raw if isinstance(m, dict) and m.get("id")]

        bal = self._wenew_request(base, key, "GET", "/balance", timeout=(8.0, 20.0))
        if not isinstance(bal, dict) or "spendable_li" not in bal:
            raise ValueError("WeNew 未返回有效账户余额字段 spendable_li")
        spendable_li = int(bal.get("spendable_li") or 0)
        yuan = round(spendable_li / 1000.0, 3)
        return {
            "ok": True,
            "profile_id": prof["id"],
            "balance_yuan": yuan,
            "spendable_li": spendable_li,
            "models": model_ids,
            "message": f"凭证连接检查通过 · WeNew 可用余额 ¥{yuan:.3f}（只读校验未扣费）",
        }

    def chat_complete(
        self,
        prompt: str,
        *,
        system: str = "",
        image_paths: list[str] | None = None,
        images: list[str] | None = None,
        profile_id: str = "",
        temperature: float = 0.6,
    ) -> str:
        """Invoke configured fast LLM (Doubao Account Pool / DeepSeek / OpenAI-compatible / Gemini Flash-Lite),
        falling back deterministically in offline unit tests when no API key is configured."""
        clean_prompt = str(prompt or "").strip()
        if not clean_prompt:
            raise ValueError("LLM 提示词不能为空")

        raw_imgs = image_paths if image_paths is not None else images
        imgs = [Path(p) for p in (raw_imgs or []) if p and Path(p).is_file()]
        if imgs:
            clean_prompt = adapt_prompt_for_upstream(clean_prompt, for_h3=False, ref_count=len(imgs), is_video=False)
        try:
            prof, key = self._resolve_profile("text", profile_id, prefer_vision=bool(imgs))
        except LookupError:
            return _deterministic_offline_chat_fallback(clean_prompt, system=system)

        protocol = prof["protocol"]
        base = str(prof["base"]).rstrip("/")
        model = str(prof.get("model") or "").strip()
        key = _sanitize_api_key(key)

        if protocol == "gemini":
            parts: list[dict[str, Any]] = []
            for im_p in imgs[:6]:
                im_b, mime, _ = _prepare_compact_ref_bytes(im_p, max_edge=1536, quality=88)
                b64 = base64.b64encode(im_b).decode("ascii")
                parts.append({"inlineData": {"mimeType": mime, "data": b64}})
            parts.append({"text": clean_prompt})
            body: dict[str, Any] = {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"thinkingConfig": {"thinkingBudget": 0}, "temperature": float(temperature)},
            }
            if system.strip():
                body["systemInstruction"] = {"parts": [{"text": system.strip()}]}
            headers: dict[str, str] = {"x-goog-api-key": key, "Content-Type": "application/json"}
            if "googleapis.com" not in base.lower():
                headers["Authorization"] = f"Bearer {key}"
            gem_base = _gemini_v1beta_base(base)
            route = f"{gem_base}/models/{quote(model or 'gemini-2.5-flash-lite', safe='-._')}:generateContent"
            resp = _send_http("POST", route, headers=headers, json=body, timeout=(10.0, 90.0))
            if resp.status_code in (400, 422) and "generationConfig" in body:
                resp.close()
                body["generationConfig"] = {"temperature": float(temperature)}
                resp = _send_http("POST", route, headers=headers, json=body, timeout=(10.0, 90.0))
            try:
                resp.raise_for_status()
                data = resp.json()
            finally:
                resp.close()
            cands = data.get("candidates") or [{}]
            out_txt = "".join(
                p.get("text", "")
                for p in ((cands[0].get("content") or {}).get("parts") or [])
                if isinstance(p, dict) and not p.get("thought")
            )

        elif protocol == "manus":
            headers = {"x-manus-api-key": key, "Content-Type": "application/json"}
            full_txt = f"{system.strip()}\n\n{clean_prompt}".strip() if system.strip() else clean_prompt
            cr = _send_http(
                "POST",
                f"{base}/task.create",
                headers=headers,
                json={"message": {"content": [{"type": "text", "text": full_txt, "visibility": "visible"}]}, "share_visibility": "private", "agent_profile": model or "lite"},
                timeout=(10.0, 60.0),
            )
            try:
                cr.raise_for_status()
                tid = cr.json().get("task_id")
            finally:
                cr.close()
            if not tid:
                raise RuntimeError("Manus 未返回有效 task_id")
            deadline = time.monotonic() + 300.0
            out_txt = ""
            while time.monotonic() < deadline:
                det_r = _send_http("GET", f"{base}/task.detail", headers=headers, params={"task_id": tid}, timeout=(10.0, 30.0))
                try:
                    det_r.raise_for_status()
                    task_obj = det_r.json().get("task") or {}
                finally:
                    det_r.close()
                st = str(task_obj.get("status") or "").lower()
                if st == "stopped" and not task_obj.get("has_running_background_jobs"):
                    msg_r = _send_http("GET", f"{base}/task.listMessages", headers=headers, params={"task_id": tid, "limit": 20, "order": "desc"}, timeout=(10.0, 30.0))
                    try:
                        msg_r.raise_for_status()
                        msgs = msg_r.json().get("messages") or []
                    finally:
                        msg_r.close()
                    for m in msgs:
                        am = m.get("assistant_message") or {}
                        if m.get("type") == "assistant_message" and am.get("content"):
                            out_txt = str(am["content"]).strip()
                            break
                    break
                if st in TERMINAL_FAILURE_STATUSES:
                    raise RuntimeError(f"Manus 文字任务失败：{st}")
                time.sleep(1.5)

        else:
            host = base.lower()
            req_model = model or "deepseek-chat"
            if "deepseek.com" in host and req_model.lower() in {"deepseek-v3"}:
                req_model = "deepseek-chat"

            can_send_images = bool(imgs) and is_vision_capable_profile(prof)
            messages: list[dict[str, Any]] = []
            if system.strip():
                messages.append({"role": "system", "content": system.strip()})
            if can_send_images:
                user_content: list[dict[str, Any]] = [{"type": "text", "text": clean_prompt}]
                for im_p in imgs[:6]:
                    user_content.append({"type": "image_url", "image_url": {"url": _encode_image_ref_data_uri(im_p)}})
                messages.append({"role": "user", "content": user_content})
            else:
                img_note = ("\n[附参考图文件：" + "、".join(p.name for p in imgs) + "]" if imgs else "")
                messages.append({"role": "user", "content": clean_prompt + img_note})

            body = {"model": req_model, "messages": messages, "stream": False, "temperature": float(temperature)}
            if any(d in host for d in ("deepseek.com", "volces.com", "bigmodel.cn")):
                body["thinking"] = {"type": "disabled"}
            elif "aliyuncs.com" in host or "dashscope" in host:
                body["enable_thinking"] = False

            chat_base = _openai_v1_base(base)
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            resp = _send_http("POST", f"{chat_base}/chat/completions", headers=headers, json=body, timeout=(10.0, 90.0))
            if resp.status_code in (400, 404, 422) and ("thinking" in body or "enable_thinking" in body):
                resp.close()
                body.pop("thinking", None)
                body.pop("enable_thinking", None)
                resp = _send_http("POST", f"{chat_base}/chat/completions", headers=headers, json=body, timeout=(10.0, 90.0))
            if resp.status_code in (400, 422) and can_send_images:
                # If selected endpoint rejects `image_url`, retry on another configured vision model if available
                resp.close()
                alt_prof = None
                for cand_p in self._raw_library().get("profiles") or []:
                    if (
                        isinstance(cand_p, dict)
                        and cand_p.get("kind") == "text"
                        and cand_p.get("id") != prof.get("id")
                        and is_vision_capable_profile(cand_p)
                        and self.store.secret(f"model:{cand_p['id']}")
                    ):
                        alt_prof = cand_p
                        break
                if alt_prof is not None:
                    return self.chat_complete(
                        clean_prompt,
                        system=system,
                        image_paths=[str(p) for p in imgs],
                        profile_id=str(alt_prof["id"]),
                        temperature=temperature,
                    )
                # Final graceful fallback to text-only prompt on same endpoint
                fallback_msgs: list[dict[str, Any]] = []
                if system.strip():
                    fallback_msgs.append({"role": "system", "content": system.strip()})
                fallback_msgs.append({"role": "user", "content": clean_prompt + "\n[附参考图文件：" + "、".join(p.name for p in imgs) + "]"})
                body["messages"] = fallback_msgs
                if "deepseek.com" in host:
                    body["model"] = "deepseek-chat"
                resp = _send_http("POST", f"{chat_base}/chat/completions", headers=headers, json=body, timeout=(10.0, 90.0))
            try:
                resp.raise_for_status()
                data = resp.json()
            finally:
                resp.close()
            out_txt = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")

        if "<think>" in out_txt:
            out_txt = re.sub(r"^\s*<think>.*?</think>\s*", "", out_txt, flags=re.DOTALL)
        out_txt = out_txt.strip()
        if not out_txt:
            raise RuntimeError("模型未返回有效文本内容")
        return out_txt

    def generate_images_codex(self, jobs: list[dict[str, Any]], workers: int = 4) -> list[dict[str, Any]]:
        """Run concurrent batch image generation/editing via local ChatGPT-authenticated Codex CLI (`image_gen`)."""
        if not isinstance(jobs, list) or not jobs:
            raise ValueError("生图任务列表 jobs 不能为空")
        if not CODEX_IMAGEGEN_SCRIPT.is_file():
            raise FileNotFoundError(f"未找到 Codex CLI 生图脚本：{CODEX_IMAGEGEN_SCRIPT}")

        normalized_jobs: list[dict[str, Any]] = []
        for idx, item in enumerate(jobs):
            if not isinstance(item, dict):
                raise ValueError(f"第 {idx + 1} 个生图任务格式无效")
            prompt = str(item.get("prompt") or "").strip()
            out_raw = str(item.get("out") or item.get("out_path") or item.get("output_path") or "").strip()
            if not prompt or not out_raw:
                raise ValueError(f"第 {idx + 1} 个生图任务缺少 prompt 或 out 路径")
            out_p = Path(out_raw).resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            raw_refs = item.get("refs") or item.get("ref_images") or item.get("ref") or []
            if isinstance(raw_refs, (str, Path)):
                raw_refs = [str(raw_refs)]
            refs = [str(Path(r).resolve()) for r in raw_refs if r and Path(r).is_file()]
            prompt = adapt_prompt_for_upstream(prompt, for_h3=False, ref_count=len(refs), is_video=False)
            job_entry: dict[str, Any] = {
                "id": str(item.get("id") or f"job_{idx}"),
                "prompt": prompt,
                "out": str(out_p),
                "refs": refs,
            }
            for opt_k in ("transparent", "normalize_alpha", "raw_prompt", "wait_finish", "timeout_sec"):
                if opt_k in item:
                    job_entry[opt_k] = item[opt_k]
            normalized_jobs.append(job_entry)

        batch_dir = self.store.root / "tmp-codex-batches"
        batch_dir.mkdir(parents=True, exist_ok=True)
        tag = uuid.uuid4().hex[:12]
        batch_json = batch_dir / f"jobs_{tag}.json"
        report_json = batch_dir / f"report_{tag}.json"
        atomic_json(batch_json, {"jobs": normalized_jobs})

        env = os.environ.copy()
        for k in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"):
            env.pop(k, None)
        env["PYTHONIOENCODING"] = "utf-8"

        py_exe = Path(sys.executable)
        if py_exe.name.lower() == "pythonw.exe":
            py_exe = py_exe.with_name("python.exe")

        try:
            eff_workers = max(1, min(int(workers), len(normalized_jobs)))
            proc = subprocess.run(
                [
                    str(py_exe),
                    str(CODEX_IMAGEGEN_SCRIPT),
                    "--batch",
                    str(batch_json),
                    "--workers",
                    str(eff_workers),
                    "--report-json",
                    str(report_json),
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=max(300.0, 260.0 * math.ceil(len(normalized_jobs) / eff_workers)),
                creationflags=CREATE_NO_WINDOW,
            )
            if report_json.is_file():
                report = json.loads(report_json.read_text(encoding="utf-8"))
            else:
                raw_txt = (proc.stdout or proc.stderr or "").strip()
                report = json.loads(raw_txt) if raw_txt.startswith("{") else {"ok": False, "error": raw_txt[:300]}
            if "results" in report and isinstance(report["results"], list):
                return report["results"]
            raise RuntimeError(f"Codex CLI 批量生图失败：{report.get('error') or proc.stderr[:280]}")
        finally:
            batch_json.unlink(missing_ok=True)
            report_json.unlink(missing_ok=True)

    def generate_image_cloud(
        self,
        prompt: str,
        out_path: str | Path,
        *,
        refs: list[str] | None = None,
        profile_id: str = "",
        size: str = "1024x1536",
        resolution: str = "",
    ) -> dict[str, Any]:
        """Generate an image via configured cloud provider (Seedream `ark_image`, Gemini Image, or GPT-Image)."""
        clean_prompt = str(prompt or "").strip()
        if not clean_prompt:
            raise ValueError("云端生图提示词不能为空")
        prof, key = self._resolve_profile("image", profile_id)
        key = _sanitize_api_key(key)
        protocol = prof["protocol"]
        base = str(prof["base"]).rstrip("/")
        base_low = base.lower()
        model = str(prof.get("model") or "").strip()
        model_low = model.lower()
        is_dp_pool = is_doubao_pool_profile(prof)
        out_p = Path(out_path).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        part_p = out_p.with_suffix(out_p.suffix + ".part")
        raw_ref_files = [Path(r) for r in (refs or []) if r and Path(r).is_file()]
        # Sub2API (`sraiapi.com`) / Gemini Flash-Image strictly limits `flash-image` to <= 3 reference images
        max_refs_cap = 3 if ("flash-image" in model_low and not is_dp_pool) else (6 if protocol == "gemini" else 5)
        ref_files = raw_ref_files[:max_refs_cap]
        clean_prompt = adapt_prompt_for_upstream(clean_prompt, for_h3=False, ref_count=len(ref_files), is_video=False)
        packed_refs: list[tuple[Path, bytes, str, str, str, str]] = []
        for rf in ref_files:
            r_bytes, r_mime, r_ext = _prepare_compact_ref_bytes(rf, max_edge=1536, quality=88)
            r_b64 = base64.b64encode(r_bytes).decode("ascii")
            packed_refs.append((rf, r_bytes, r_mime, r_ext, r_b64, f"data:{r_mime};base64,{r_b64}"))
        b64_refs = [item[5] for item in packed_refs]

        img_bytes: bytes | None = None
        img_url: str = ""

        def _try_gemini_native() -> tuple[bytes | None, str, int, str]:
            parts_g: list[dict[str, Any]] = []
            for _rf, _rb, r_mime, _rext, r_b64, _ruri in packed_refs:
                parts_g.append({"inlineData": {"mimeType": r_mime, "data": r_b64}})
            parts_g.append({"text": clean_prompt})
            body_g: dict[str, Any] = {
                "contents": [{"role": "user", "parts": parts_g}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
            }
            if resolution or size:
                img_cfg: dict[str, Any] = {}
                if resolution in {"1K", "2K", "4K"}:
                    img_cfg["imageSize"] = resolution
                if size in {"1080x1920", "720x1280", "1024x1536", "1440x2560"}:
                    img_cfg["aspectRatio"] = "9:16"
                elif size in {"1920x1080", "1280x720", "1536x1024"}:
                    img_cfg["aspectRatio"] = "16:9"
                if img_cfg:
                    body_g["generationConfig"]["imageConfig"] = img_cfg
            hdrs_g: dict[str, str] = {"x-goog-api-key": key, "Content-Type": "application/json"}
            if "googleapis.com" not in base_low:
                hdrs_g["Authorization"] = f"Bearer {key}"
            gem_bases = [_gemini_v1beta_base(base)]
            if base not in gem_bases and "/v1" in base_low:
                gem_bases.append(base)
            last_st_g = 0
            last_err_g = ""
            eff_g_mod = model or "gemini-2.5-flash-image"
            for gb in gem_bases:
                url_g = f"{gb}/models/{quote(eff_g_mod, safe='-._')}:generateContent"
                rg = _send_http("POST", url_g, headers=hdrs_g, json=body_g, timeout=(15.0, 165.0))
                try:
                    last_st_g = rg.status_code
                    if rg.status_code in {400, 422} and "imageConfig" in (body_g.get("generationConfig") or {}):
                        rg.close()
                        body_no_cfg = copy.deepcopy(body_g)
                        body_no_cfg["generationConfig"].pop("imageConfig", None)
                        rg = _send_http("POST", url_g, headers=hdrs_g, json=body_no_cfg, timeout=(15.0, 165.0))
                        last_st_g = rg.status_code
                    if 200 <= rg.status_code < 300:
                        ib, iu = _extract_image_from_any_json(rg.json() or {})
                        if ib or iu:
                            return ib, iu, rg.status_code, ""
                        last_err_g = "Gemini 接口未返回图像内容"
                    else:
                        try:
                            rj_e = rg.json() or {}
                            last_err_g = str((rj_e.get("error") or {}).get("message") or rj_e.get("message") or rj_e.get("detail") or "")
                        except Exception:
                            last_err_g = (rg.text or "").strip()[:180]
                        if rg.status_code == 404 and len(gem_bases) > 1:
                            continue
                finally:
                    rg.close()
                break
            return None, "", last_st_g, last_err_g

        def _try_openai_chat_image() -> tuple[bytes | None, str, int, str]:
            v1_b = _openai_v1_base(base)
            hdrs_c = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            aspect_hint = "（输出比例 9:16 竖屏高清图，直接输出生成图像）" if size in {"1080x1920", "720x1280", "1024x1536", "1440x2560"} else ""
            if b64_refs:
                u_content: Any = [{"type": "text", "text": clean_prompt + aspect_hint}]
                for uri_c in b64_refs:
                    u_content.append({"type": "image_url", "image_url": {"url": uri_c}})
            else:
                u_content = clean_prompt + aspect_hint
            body_c = {
                "model": model or "gpt-4o-image",
                "messages": [{"role": "user", "content": u_content}],
                "stream": False,
            }
            rc = _send_http("POST", f"{v1_b}/chat/completions", headers=hdrs_c, json=body_c, timeout=(15.0, 180.0))
            try:
                if 200 <= rc.status_code < 300:
                    ib, iu = _extract_image_from_any_json(rc.json() or {})
                    if ib or iu:
                        return ib, iu, rc.status_code, ""
                    return None, "", rc.status_code, "对话生图接口未在回复中返回图像数据"
                try:
                    rj_c = rc.json() or {}
                    err_c = str((rj_c.get("error") or {}).get("message") or rj_c.get("message") or rj_c.get("detail") or "")
                except Exception:
                    err_c = (rc.text or "").strip()[:180]
                return None, "", rc.status_code, err_c
            finally:
                rc.close()

        def _try_sub2api_batch_image() -> tuple[bytes | None, str, int, str]:
            v1_b = _openai_v1_base(base)
            hdrs_sb = {
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Idempotency-Key": f"guashop-{uuid.uuid4().hex[:16]}",
            }
            ref_objs = [
                {
                    "id": f"ref_{idx_r + 1}",
                    "type": "reference",
                    "mime_type": r_mime,
                    "data": r_b64,
                }
                for idx_r, (_rf, _rb, r_mime, _rext, r_b64, _ruri) in enumerate(packed_refs)
            ]
            item_obj: dict[str, Any] = {
                "custom_id": "img_001",
                "prompt": clean_prompt,
                "output_count": 1,
            }
            if ref_objs:
                item_obj["reference_images"] = ref_objs
            body_sb = {
                "model": model or "gemini-2.5-flash-image",
                "task_name": f"guashop_{int(time.time())}",
                "image_size": "2K" if resolution == "2K" else "1K",
                "response_mime_type": "image/png",
                "items": [item_obj],
            }
            rsb = _send_http("POST", f"{v1_b}/images/batches", headers=hdrs_sb, json=body_sb, timeout=(15.0, 90.0))
            try:
                if not (200 <= rsb.status_code < 300):
                    try:
                        rj_sb = rsb.json() or {}
                        err_sb = str((rj_sb.get("error") or {}).get("message") or rj_sb.get("message") or rj_sb.get("detail") or "")
                    except Exception:
                        err_sb = (rsb.text or "").strip()[:180]
                    return None, "", rsb.status_code, err_sb
                b_info = rsb.json() or {}
            finally:
                rsb.close()
            batch_id = str(b_info.get("id") or "").strip()
            if not batch_id:
                return None, "", 500, "批量生图接口未返回批次 ID"
            poll_hdrs = {"Authorization": f"Bearer {key}"}
            deadline_sb = time.monotonic() + 175.0
            while time.monotonic() < deadline_sb:
                time.sleep(1.8)
                pr_sb = _send_http("GET", f"{v1_b}/images/batches/{quote(batch_id)}", headers=poll_hdrs, timeout=(10.0, 30.0))
                try:
                    if not (200 <= pr_sb.status_code < 300):
                        continue
                    st_obj = pr_sb.json() or {}
                finally:
                    pr_sb.close()
                st_s = str(st_obj.get("status") or "").lower()
                if st_s in {"completed", "succeeded", "done", "partial_completed", "partially_completed"}:
                    ir_sb = _send_http("GET", f"{v1_b}/images/batches/{quote(batch_id)}/items", headers=poll_hdrs, timeout=(10.0, 30.0))
                    try:
                        ir_sb.raise_for_status()
                        items_json = ir_sb.json() or {}
                    finally:
                        ir_sb.close()
                    items_list = items_json.get("items") if isinstance(items_json, dict) else (items_json if isinstance(items_json, list) else [])
                    if items_list and isinstance(items_list[0], dict):
                        it0 = items_list[0]
                        ib_direct, iu_direct = _extract_image_from_any_json(it0)
                        if ib_direct or iu_direct:
                            return ib_direct, iu_direct, 200, ""
                        item_id = str(it0.get("id") or it0.get("item_id") or "img_001")
                        cr_sb = _send_http(
                            "GET",
                            f"{v1_b}/images/batches/{quote(batch_id)}/items/{quote(item_id)}/content?image_index=0",
                            headers=poll_hdrs,
                            timeout=(15.0, 90.0),
                        )
                        try:
                            if 200 <= cr_sb.status_code < 300 and len(cr_sb.content) > 256:
                                return cr_sb.content, "", 200, ""
                        finally:
                            cr_sb.close()
                    dl_sb = _send_http("GET", f"{v1_b}/images/batches/{quote(batch_id)}/download", headers=poll_hdrs, timeout=(15.0, 90.0))
                    try:
                        if 200 <= dl_sb.status_code < 300 and len(dl_sb.content) > 256:
                            raw_dl = dl_sb.content
                            if raw_dl[:2] == b"PK":
                                import io
                                import zipfile

                                with zipfile.ZipFile(io.BytesIO(raw_dl)) as zf:
                                    for zname in zf.namelist():
                                        if zname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                                            return zf.read(zname), "", 200, ""
                            else:
                                return raw_dl, "", 200, ""
                    finally:
                        dl_sb.close()
                    return None, "", 500, "批次已完成但未读取到图像内容"
                if st_s in TERMINAL_FAILURE_STATUSES:
                    return None, "", 500, str(st_obj.get("error") or st_obj.get("message") or f"批量生图失败 ({st_s})")
            return None, "", 504, "批量生图轮询超时"

        is_gemini_like = (not is_dp_pool) and (
            protocol == "gemini"
            or (protocol == "images" and any(k in model_low for k in ("gemini", "imagen", "nano-banana")))
        )
        is_chat_img_like = (not is_dp_pool) and (protocol == "images") and any(
            k in model_low for k in ("gpt-4o-image", "gpt-4o-all", "sora_image", "sora-image", "grok-2-image", "grok-image")
        )

        if is_gemini_like:
            ib_g, iu_g, st_g, err_g = _try_gemini_native()
            if ib_g or iu_g:
                img_bytes, img_url = ib_g, iu_g
            elif st_g == 401:
                raise ValueError(f"云端生图密钥鉴权失败（HTTP 401）：{err_g or '请检查 API Key 是否有效'}")
            elif "googleapis.com" not in base_low:
                ib_c, iu_c, st_c, err_c = _try_openai_chat_image()
                if ib_c or iu_c:
                    img_bytes, img_url = ib_c, iu_c
                elif "sraiapi" in base_low or st_g in {400, 403, 404, 405} or st_c in {400, 403, 404, 405}:
                    ib_sb, iu_sb, st_sb, err_sb = _try_sub2api_batch_image()
                    if ib_sb or iu_sb:
                        img_bytes, img_url = ib_sb, iu_sb
                    else:
                        protocol = "images"
                        is_gemini_like = False
                if not img_bytes and not img_url and is_gemini_like:
                    raise ValueError(f"云端生图接口返回异常（HTTP {st_g or st_c}）：{err_g or err_c or '未返回图像数据'}")
            else:
                if st_g >= 400:
                    raise ValueError(f"Gemini 生图接口返回异常（HTTP {st_g}）：{err_g}")

        if (not is_gemini_like) and (not img_bytes) and (not img_url) and protocol in {"ark_image", "images"}:
            if is_chat_img_like:
                ib_cm, iu_cm, st_cm, err_cm = _try_openai_chat_image()
                if ib_cm or iu_cm:
                    img_bytes, img_url = ib_cm, iu_cm
                elif st_cm == 401:
                    raise ValueError(f"云端生图密钥鉴权失败（HTTP 401）：{err_cm or '请检查 API Key'}")

            if (not img_bytes) and (not img_url):
                eff_base = base if (is_dp_pool or protocol == "ark_image") else _openai_v1_base(base)
                headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
                eff_im_mod = model
                if is_dp_pool:
                    if eff_im_mod in {"", "doubao-seedream-5-0-flash-260915"}:
                        eff_im_mod = "doubao-seedream-5.0-flash"
                    elif eff_im_mod == "doubao-seedream-5-0-pro-260915":
                        eff_im_mod = "doubao-seedream-5.0-pro"
                req_size = resolution or size or ("1080x1920" if is_dp_pool else "1024x1536")
                if is_dp_pool and req_size == "1024x1536":
                    req_size = "1080x1920"
                eff_im_prompt = clean_prompt
                body = {"model": eff_im_mod, "prompt": eff_im_prompt, "size": req_size}

                use_openai_edits = (protocol == "images") and (not is_dp_pool) and bool(packed_refs)
                if is_dp_pool:
                    body["ratio"] = "9:16" if req_size in {"1080x1920", "720x1280", "1440x2560"} else "1:1"
                    body["response_format"] = "url"
                    if b64_refs:
                        body["reference_images"] = b64_refs
                elif protocol == "ark_image":
                    body["response_format"] = "b64_json"
                    if len(b64_refs) > 1:
                        body["image"] = b64_refs
                    elif len(b64_refs) == 1:
                        body["image"] = b64_refs[0]
                else:
                    body["n"] = 1
                    if b64_refs:
                        body["image"] = b64_refs[0] if len(b64_refs) == 1 else b64_refs
                        body["reference_images"] = b64_refs

                _TRANSIENT_IMG_GATEWAY_CODES = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
                _NON_RETRY_CLIENT_CODES = {400, 401, 403, 404, 413, 422}
                avail_dp_cnt = 1
                pool_acct_ids: list[str] = []
                if is_dp_pool:
                    avail_dp_cnt, pool_acct_ids = self._get_cached_doubao_pool_accounts(gateway=eff_base, api_key=key)
                max_im_tries = min(5, max(3, avail_dp_cnt)) if is_dp_pool else 2
                local_excluded_accts: set[str] = set()
                last_im_exc: Exception | None = None
                last_http_status = 0
                last_http_err_msg = ""

                for _im_try in range(max_im_tries):
                    req_headers = dict(headers)
                    leased_acct = ""
                    if is_dp_pool:
                        leased_acct = self._lease_doubao_account_hint(pool_acct_ids, local_excluded_accts)
                        safe_leased = self._safe_ascii_header_val(leased_acct)
                        if safe_leased:
                            req_headers["X-Doubao-Account-Id"] = safe_leased
                        all_excl = sorted(local_excluded_accts | set(self.get_doubao_failed_accounts_snapshot().keys()))
                        safe_excl = [self._safe_ascii_header_val(a) for a in all_excl]
                        safe_excl = [a for a in safe_excl if a]
                        if safe_excl:
                            req_headers["X-Exclude-Accounts"] = ",".join(safe_excl[:16])
                        if _im_try > 0:
                            req_headers["Connection"] = "close"
                            req_headers["X-Pool-Retry"] = str(_im_try)
                    req_timeout = (12.0, 165.0) if is_dp_pool else (15.0, 180.0)
                    resp = None
                    try:
                        if use_openai_edits:
                            edit_headers = {"Authorization": f"Bearer {key}"}
                            form_data = {
                                "model": eff_im_mod,
                                "prompt": eff_im_prompt,
                                "size": req_size,
                                "n": "1",
                            }
                            if _im_try > 0:
                                edit_headers["Connection"] = "close"
                            files_payload: list[tuple[str, tuple[str, bytes, str]]] = []
                            for idx_rf, (_rf, r_bytes, r_mime, r_ext, _rb64, _ruri) in enumerate(packed_refs):
                                files_payload.append(("image", (f"ref_{idx_rf + 1}{r_ext}", r_bytes, r_mime)))
                            resp = _send_http(
                                "POST",
                                f"{eff_base}/images/edits",
                                headers=edit_headers,
                                data=form_data,
                                files=files_payload,
                                timeout=req_timeout,
                            )
                            if resp.status_code in {400, 404, 405, 415, 422, 500, 501}:
                                resp.close()
                                use_openai_edits = False
                                resp = _send_http("POST", f"{eff_base}/images/generations", headers=req_headers, json=body, timeout=req_timeout)
                        else:
                            resp = _send_http("POST", f"{eff_base}/images/generations", headers=req_headers, json=body, timeout=req_timeout)
                        resp_hdrs = getattr(resp, "headers", None) or {}
                        used_acct = str(
                            resp_hdrs.get("X-Doubao-Account-Id")
                            or resp_hdrs.get("X-Account-Id")
                            or leased_acct
                            or ""
                        ).strip()
                        if resp.status_code >= 400:
                            last_http_status = resp.status_code
                            err_msg = ""
                            try:
                                rj = resp.json() or {}
                                if not used_acct and isinstance(rj, dict):
                                    used_acct = str(rj.get("account_id") or rj.get("account") or "").strip()
                                err_msg = str(rj.get("detail") or (rj.get("error") or {}).get("message") or rj.get("message") or "")
                            except Exception:
                                raw_err_txt = (resp.text or "").strip()
                                if "<!doctype html" in raw_err_txt.lower() or "<html" in raw_err_txt.lower():
                                    err_msg = (
                                        "豆包池网关等待超时 (HTTP 524)"
                                        if resp.status_code == 524
                                        else f"上游网关临时繁忙 (HTTP {resp.status_code})"
                                    )
                                else:
                                    err_msg = raw_err_txt[:180]
                            last_http_err_msg = err_msg
                            non_retry_fatal = (
                                resp.status_code in _NON_RETRY_CLIENT_CODES
                                or any(tok in err_msg for tok in ("内容审核", "敏感内容", "违规", "尚未绑定", "无效密钥", "无可用账号"))
                            )
                            can_switch_pool_acct = is_dp_pool and (not non_retry_fatal) and (_im_try < max_im_tries - 1)
                            if (not non_retry_fatal) and (
                                can_switch_pool_acct or (resp.status_code in _TRANSIENT_IMG_GATEWAY_CODES and _im_try < max_im_tries - 1)
                            ):
                                bad_tag = used_acct or f"slot_{_im_try + 1}"
                                local_excluded_accts.add(bad_tag)
                                if is_dp_pool:
                                    self.record_doubao_account_failure(bad_tag, f"HTTP {resp.status_code}: {err_msg}")
                                    self._emit_pool_log(
                                        f"[豆包池换号补齐] 图片 {out_p.name} 账号({bad_tag})异常(HTTP {resp.status_code})，已记录并切换其他空闲账号重试 ({_im_try + 1}/{max_im_tries - 1})",
                                        level="WARN",
                                    )
                                time.sleep(0.5 + 0.35 * _im_try)
                                continue
                            break

                        rj_ok = resp.json() or {}
                        if not used_acct and isinstance(rj_ok, dict):
                            used_acct = str(rj_ok.get("account_id") or rj_ok.get("account") or "").strip()
                        ib_ext, iu_ext = _extract_image_from_any_json(rj_ok)
                        if not ib_ext and not iu_ext:
                            if is_dp_pool and _im_try < max_im_tries - 1:
                                bad_tag = used_acct or f"empty_{_im_try + 1}"
                                local_excluded_accts.add(bad_tag)
                                self.record_doubao_account_failure(bad_tag, "返回空图片结果")
                                self._emit_pool_log(
                                    f"[豆包池换号补齐] 图片 {out_p.name} 账号({bad_tag})返回空数据，已记录并切换其他账号补生 ({_im_try + 1}/{max_im_tries - 1})",
                                    level="WARN",
                                )
                                time.sleep(0.5)
                                continue
                            last_http_status = 200
                            last_http_err_msg = "云端图片接口未返回有效图像数据"
                            break
                        img_bytes, img_url = ib_ext, iu_ext
                        last_im_exc = None
                        break
                    except (requests.RequestException, ssl.SSLError) as net_im_exc:
                        last_im_exc = net_im_exc
                        if _im_try < max_im_tries - 1:
                            bad_tag = leased_acct or f"timeout_{_im_try + 1}"
                            local_excluded_accts.add(bad_tag)
                            if is_dp_pool:
                                self.record_doubao_account_failure(bad_tag, f"网络/超时: {net_im_exc}")
                                self._emit_pool_log(
                                    f"[豆包池换号补齐] 图片 {out_p.name} 账号({bad_tag})响应超时，已记录隔离并换号补生 ({_im_try + 1}/{max_im_tries - 1})",
                                    level="WARN",
                                )
                            time.sleep(0.6 + 0.4 * _im_try)
                            continue
                        raise ValueError(f"云端生图请求超时或连接中断：{net_im_exc}") from None
                    finally:
                        if resp is not None:
                            try:
                                resp.close()
                            except Exception:
                                pass

                if (not img_bytes) and (not img_url) and (not is_dp_pool) and protocol == "images" and last_http_status != 401:
                    if not is_chat_img_like:
                        ib_fb, iu_fb, _st_fb, err_fb = _try_openai_chat_image()
                        if ib_fb or iu_fb:
                            img_bytes, img_url = ib_fb, iu_fb
                        elif err_fb and not last_http_err_msg:
                            last_http_err_msg = err_fb
                    if (not img_bytes) and (not img_url) and ("sraiapi" in base_low or last_http_status in {400, 403, 404, 405}):
                        ib_sb2, iu_sb2, _st_sb2, err_sb2 = _try_sub2api_batch_image()
                        if ib_sb2 or iu_sb2:
                            img_bytes, img_url = ib_sb2, iu_sb2
                        elif err_sb2 and not last_http_err_msg:
                            last_http_err_msg = err_sb2

                if (not img_bytes) and (not img_url):
                    if last_im_exc is not None:
                        raise ValueError(f"云端生图多次换号重试后仍失败：{last_im_exc}") from None
                    if last_http_status >= 400:
                        raise ValueError(f"云端生图接口返回异常（HTTP {last_http_status}）：{last_http_err_msg or '请求失败'}")
                    raise RuntimeError(last_http_err_msg or "云端图片接口未返回有效图像数据")
        elif protocol not in {"gemini", "ark_image", "images"}:
            raise ValueError(f"暂不支持该云端图片协议直接调用：{protocol}")

        try:
            if img_bytes:
                part_p.write_bytes(img_bytes)
            elif img_url:
                dl_headers: dict[str, str] = {"User-Agent": "Mozilla/5.0"}
                if is_dp_pool or any(d in img_url.lower() for d in ("doubao.com", "byteimg.com", "volces.com")):
                    dl_headers["Referer"] = "https://www.doubao.com/"
                if _is_same_host(base, img_url):
                    dl_headers["Authorization"] = f"Bearer {key}"
                dl_last_err: Exception | None = None
                for _dl_attempt in range(3):
                    part_p.unlink(missing_ok=True)
                    try:
                        with _send_http("GET", img_url, headers=dl_headers, stream=True, timeout=(15.0, 120.0)) as dl:
                            dl.raise_for_status()
                            hdrs_im = getattr(dl, "headers", None) or {}
                            exp_im = int(str(hdrs_im.get("Content-Length") or "0").split(",")[0].strip() or 0)
                            has_ce_im = bool(hdrs_im.get("Content-Encoding"))
                            written_im = 0
                            with part_p.open("wb") as fh:
                                for chunk in dl.iter_content(256 * 1024):
                                    if chunk:
                                        written_im += len(chunk)
                                        fh.write(chunk)
                            if written_im <= 0 or (exp_im > 0 and not has_ce_im and written_im < exp_im):
                                raise requests.exceptions.ConnectionError(f"云端图片下载流提前中断 ({written_im}/{exp_im})")
                        dl_last_err = None
                        break
                    except (requests.RequestException, ssl.SSLError, OSError) as im_dl_exc:
                        dl_last_err = im_dl_exc
                        if _dl_attempt < 2:
                            time.sleep(0.8 * (_dl_attempt + 1))
                            continue
                        raise
                if dl_last_err is not None:
                    raise dl_last_err
            else:
                raise RuntimeError("云端图片接口未返回有效图像数据")
            os.replace(str(part_p), str(out_p))
        finally:
            part_p.unlink(missing_ok=True)

        return {"ok": True, "out": str(out_p), "profile_id": prof["id"], "protocol": protocol}

    def ensure_image_engine_ready(self, preferred: str = "auto", profile_id: str = "") -> dict[str, Any]:
        """Select explicit `profile_id` / `preferred` (`codex_cli`, `doubao_pool`, `profile:<id>`, or `auto`),
        with automatic fallback when `preferred == 'auto'`; fail loud when an explicit choice is unavailable."""
        raw_pref = str(preferred or "auto").strip()
        pref = raw_pref.lower()
        explicit_pid = str(profile_id or "").strip()
        if pref.startswith("profile:") and not explicit_pid:
            explicit_pid = raw_pref.split(":", 1)[1].strip()
            pref = "cloud_image"

        if pref == "doubao_pool" or explicit_pid == DOUBAO_POOL_PROFILE_IDS["image"]:
            self._try_auto_sync_live_peer_doubao_pool()
            explicit_pid = ""
            pref = "doubao_pool"

        dp_meta = self._doubao_pool_meta()
        dp_img_id = DOUBAO_POOL_PROFILE_IDS["image"]

        # 1. Explicit non-pool cloud image profile selected by user in UI (`seedream`, `gemini-image`, `gpt-image`, etc.)
        if explicit_pid:
            prof_ex, _key_ex = self._resolve_profile("image", explicit_pid)
            if str(prof_ex.get("protocol") or "").lower() not in {"ark_image", "images", "gemini"}:
                raise ValueError(
                    f"所选模型「{prof_ex.get('name') or explicit_pid}」不支持多参考图 1:1 复刻生图，"
                    "请切换为「本机 Codex CLI」、「豆包账号池 Seedream 2K」或火山/Gemini/GPT-Image 生图模型。"
                )
            is_dp = prof_ex["id"] == dp_img_id or "008.chat" in str(prof_ex.get("base") or "").lower()
            return {
                "ok": True,
                "mode": "cloud_image",
                "is_doubao_pool": is_dp,
                "profile_id": prof_ex["id"],
                "profile_name": prof_ex.get("name") or prof_ex["id"],
                "cost_hint": "豆包账号池 (2K无水印)" if is_dp else f"云端生图 ({prof_ex.get('name') or prof_ex['id']})",
            }

        # 2. Explicit Codex CLI choice (`codex_cli_manual` strict; `codex_cli` prefers Codex CLI BEFORE Doubao takeover)
        codex_info = _probe_codex_cli_status()
        if pref in {"codex_cli", "codex_cli_manual"}:
            if codex_info.get("ready"):
                return {
                    "ok": True,
                    "mode": "codex_cli",
                    "profile_id": "",
                    "profile_name": "本机 Codex CLI",
                    "cost_hint": "本机通道",
                }
            if pref == "codex_cli_manual":
                raise ValueError("本机未检测到已登录的 Codex CLI，请先在终端执行 codex login，或在生图模型下拉框切换其他生图模型。")

        # 3. Explicit Doubao Pool or automatic 3-channel takeover (only when `pref` is `auto` / `doubao_pool`)
        if pref == "doubao_pool" or (pref in {"", "auto"} and dp_meta.get("enabled") and dp_meta.get("takeover_all", True)):
            try:
                prof_dp, _key_dp = self._resolve_profile("image", dp_img_id)
                return {
                    "ok": True,
                    "mode": "cloud_image",
                    "is_doubao_pool": True,
                    "profile_id": prof_dp["id"],
                    "profile_name": prof_dp.get("name") or "豆包账号池 · 2K 无水印",
                    "cost_hint": "豆包账号池 (2K无水印)",
                }
            except Exception:
                if pref == "doubao_pool":
                    raise ValueError("豆包账号池尚未配置有效密钥，请点击右上角「模型」填入豆包账号池密钥，或切换其他生图模型。") from None

        # 4. Automatic Codex CLI when `pref` is `auto`
        if pref not in {"cloud_image", "doubao_pool"} and codex_info.get("ready"):
            return {
                "ok": True,
                "mode": "codex_cli",
                "profile_id": "",
                "profile_name": "本机 Codex CLI",
                "cost_hint": "本机通道",
            }

        # 5. Fallback or generic cloud image profile
        try:
            prof, _key = self._resolve_profile("image", "")
            return {
                "ok": True,
                "mode": "cloud_image",
                "profile_id": prof["id"],
                "profile_name": prof.get("name") or prof["id"],
                "cost_hint": f"云端生图 ({prof.get('name') or prof['id']})",
            }
        except Exception:
            if pref == "cloud_image" and codex_info.get("ready"):
                return {
                    "ok": True,
                    "mode": "codex_cli",
                    "profile_id": "",
                    "profile_name": "本机 Codex CLI (自动兜底)",
                    "cost_hint": "本机通道",
                }
            raise ValueError(
                "尚未配置可用的生图引擎：本机未检测到已登录的 Codex CLI，且「模型」中尚未填写云端生图密钥"
                "（支持豆包账号池 / 火山 Seedream / Gemini / GPT-Image）。请点击右上角「模型」添加生图密钥后再试。"
            ) from None

    def generate_images_auto(
        self,
        jobs: list[dict[str, Any]],
        *,
        preferred: str = "codex_cli",
        profile_id: str = "",
        workers: int = 0,
        on_job_done: Callable[[int, int, dict[str, Any]], None] | None = None,
        image_semaphore: Any = None,
    ) -> list[dict[str, Any]]:
        """Dual-channel multi-threaded batch image generator with Doubao Pool multi-account dispatch & automatic failover."""
        if not jobs:
            return []
        eng = self.ensure_image_engine_ready(preferred=preferred, profile_id=profile_id)
        if eng["mode"] == "codex_cli":
            eff_codex_w = max(1, min(int(workers or 4), len(jobs), 4))
            if image_semaphore is not None:
                res_cdx: list[dict[str, Any]] = []
                for idx_c, jb_c in enumerate(jobs, 1):
                    with image_semaphore:
                        one_r = self.generate_images_codex([jb_c], workers=1)
                    r_item = one_r[0] if one_r and isinstance(one_r[0], dict) else {}
                    res_cdx.append(r_item)
                    if callable(on_job_done):
                        on_job_done(idx_c, len(jobs), r_item)
                return res_cdx
            res_cdx = self.generate_images_codex(jobs, workers=eff_codex_w)
            if callable(on_job_done):
                for idx_c, r_c in enumerate(res_cdx, 1):
                    on_job_done(idx_c, len(jobs), r_c if isinstance(r_c, dict) else {})
            return res_cdx

        from concurrent.futures import ThreadPoolExecutor, as_completed

        if int(workers or 0) <= 0:
            rec_w = self.recommend_image_concurrency(len(jobs), preferred=preferred, profile_id=profile_id)
            eff_workers = max(1, min(int(rec_w.get("workers") or 4), len(jobs)))
        else:
            eff_workers = max(1, min(int(workers), len(jobs)))

        if len(jobs) >= 2 and bool(eng.get("is_doubao_pool")):
            self._emit_pool_log(
                f"[豆包池多线程并发] 已启动 {eff_workers} 线程同时调用豆包账号池多账号并发生成 {len(jobs)} 张图片（异常账号自动换号补齐）",
                level="INFO",
            )

        results: list[dict[str, Any]] = [{}] * len(jobs)
        done_counter = 0
        done_lock = threading.Lock()

        def _one(idx: int, jb: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            out_p = str(jb.get("out") or jb.get("output_path") or jb.get("out_path") or "")
            raw_refs = jb.get("refs") or jb.get("ref_images") or []
            if isinstance(raw_refs, (str, Path)):
                raw_refs = [str(raw_refs)]
            if image_semaphore is not None:
                with image_semaphore:
                    res = self.generate_image_cloud(
                        str(jb.get("prompt") or ""),
                        out_p,
                        refs=[str(r) for r in raw_refs if r],
                        profile_id=eng["profile_id"],
                        size=str(jb.get("size") or "1024x1536"),
                    )
            else:
                res = self.generate_image_cloud(
                    str(jb.get("prompt") or ""),
                    out_p,
                    refs=[str(r) for r in raw_refs if r],
                    profile_id=eng["profile_id"],
                    size=str(jb.get("size") or "1024x1536"),
                )
            return idx, res

        with ThreadPoolExecutor(max_workers=eff_workers, thread_name_prefix="guashop-imgpool") as pool:
            futs = [pool.submit(_one, i, j) for i, j in enumerate(jobs)]
            for fut in as_completed(futs):
                idx, r = fut.result()
                results[idx] = r
                with done_lock:
                    done_counter += 1
                    cur_done = done_counter
                if callable(on_job_done):
                    try:
                        on_job_done(cur_done, len(jobs), r if isinstance(r, dict) else {})
                    except Exception:
                        pass
        return results

    def analyze_video_keyframes_vision(
        self,
        contact_grid_path: str | Path,
        *,
        transcript: str = "",
        shot_count: int = 8,
        product_name: str = "",
    ) -> list[dict[str, Any]]:
        """Inspect stitched reference-video keyframes via multimodal Vision/LLM to recover concrete visual actions per shot."""
        grid_p = Path(contact_grid_path)
        sys_p = (
            "你是资深短视频分镜拆解导演。请结合参考视频关键帧拼图与口播台词，按顺序还原每个分镜的真实画面动作与景别，"
            "严禁编造角色字母代号（如角色A/妈妈B），必须使用自然称谓（如年轻宝妈/测评达人），仅输出 JSON 数组。"
        )
        usr_p = (
            f"目标替换商品：{product_name or '本品'}\n"
            f"原视频完整口播：{transcript or '（无口播或纯画面）'}\n"
            f"请输出长度为 {max(1, int(shot_count))} 的 JSON 数组，每项格式为："
            '{"subject":"出镜主体","action":"具体手部与身体动作","context":"真实环境背景","shot_camera":"景别与运镜","slot":"hook|pain|doubt|solution|proof|cta"}'
        )
        imgs = [str(grid_p)] if grid_p.is_file() else None
        raw = self.chat_complete(usr_p, system=sys_p, images=imgs, temperature=0.2)
        i, j = raw.find("["), raw.rfind("]")
        if 0 <= i < j:
            arr = json.loads(raw[i : j + 1])
            if isinstance(arr, list):
                return [x for x in arr if isinstance(x, dict)]
        return []

    def _upload_wenew_file(self, base: str, api_key: str, file_path: Path) -> str:
        """WeNew Upload V2 (`POST /upload/sign` + `PUT` without API Key) with 30-min SHA-256 `upload_id` cache."""
        p = file_path.resolve(strict=True)
        size_bytes = p.stat().st_size
        if size_bytes <= 0:
            raise _validation_error(f"参考文件为空：{p.name}")

        norm_base = normalize_wenew_base(base)
        key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
        cache_key = (norm_base, key_hash, _file_sha256(p))

        with _UPLOAD_CACHE_LOCK:
            cached = _UPLOAD_ID_CACHE.get(cache_key)
            if cached is not None and time.monotonic() < cached[1] and cached[0]:
                return cached[0]

        sign_body: dict[str, Any] = {"filename": p.name}
        if size_bytes > 48 * 1024 * 1024:
            sign_body["size_bytes"] = size_bytes
        ticket = self._wenew_request(norm_base, api_key, "POST", "/upload/sign", body=sign_body, timeout=(10.0, 30.0))
        if not isinstance(ticket, dict) or not ticket.get("upload_id"):
            raise ValueError("WeNew 未返回有效上传凭证 upload_id")

        upload_id = str(ticket["upload_id"])
        put_headers = dict(ticket.get("upload_headers") or {})
        mime_type = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if not any(k.lower() == "content-type" for k in put_headers):
            put_headers["Content-Type"] = mime_type

        def _put_bytes(url: str, blob: bytes, label: str) -> None:
            for attempt in range(1 + len(WENEW_RETRY_BACKOFFS)):
                try:
                    put_resp = _send_http("PUT", url, headers=put_headers, data=blob, timeout=(15.0, 180.0))
                    try:
                        if 200 <= put_resp.status_code < 300:
                            return
                        if (put_resp.status_code in _PUT_RETRY_STATUSES or put_resp.status_code >= 500) and attempt < len(WENEW_RETRY_BACKOFFS):
                            time.sleep(WENEW_RETRY_BACKOFFS[attempt])
                            continue
                        raise ValueError(f"上传参考素材至云存储失败 ({label})：HTTP {put_resp.status_code}")
                    finally:
                        close_fn = getattr(put_resp, "close", None)
                        if callable(close_fn):
                            close_fn()
                except ValueError:
                    raise
                except (requests.RequestException, ssl.SSLError) as net_exc:
                    if attempt < len(WENEW_RETRY_BACKOFFS):
                        time.sleep(WENEW_RETRY_BACKOFFS[attempt])
                        continue
                    raise ValueError(f"上传参考素材网络超时 ({label})：{net_exc}") from None

        parts = ticket.get("parts")
        if isinstance(parts, list) and parts:
            part_sz = int(ticket.get("part_size_bytes") or (16 * 1024 * 1024))
            with p.open("rb") as fh:
                for p_info in sorted(parts, key=lambda x: int(x.get("part_number", 1))):
                    p_num = int(p_info["part_number"])
                    fh.seek((p_num - 1) * part_sz)
                    _put_bytes(p_info["upload_url"], fh.read(part_sz), f"{p.name}#part{p_num}")
        else:
            upload_url = ticket.get("upload_url")
            if not upload_url:
                raise ValueError("WeNew 上传票据缺少 upload_url")
            _put_bytes(str(upload_url), p.read_bytes(), p.name)

        with _UPLOAD_CACHE_LOCK:
            _UPLOAD_ID_CACHE[cache_key] = (upload_id, time.monotonic() + UPLOAD_ID_TTL_SECONDS)
        return upload_id

    def _persist_paid_video_job(self, client_id: str, record: dict[str, Any]) -> dict[str, Any]:
        with self.store.lock:
            jobs = self.store.read("paid-video-jobs", {})
            if not isinstance(jobs, dict):
                jobs = {}
            record["updated_at"] = now_iso()
            jobs[client_id] = record
            self.store.write("paid-video-jobs", jobs)
        return record

    def _download_video_stream(
        self,
        url: str,
        target_path: Path,
        *,
        headers: dict[str, str] | None = None,
        refresh_url_fn: Callable[[], str] | None = None,
    ) -> Path:
        """Download upstream MP4 (`pan.wenew.tv`, Seedance CDN, etc.) with 3-tier resilience against
        OpenSSL 3 `SSLEOFError(UNEXPECTED_EOF_WHILE_READING)` and local proxy drops:
        Tier 1: `requests.Session` with `ssl.OP_IGNORE_UNEXPECTED_EOF` + `Connection: close`;
        Tier 2: Direct NIC bypass (`trust_env=False`, no proxy) with `ssl.OP_IGNORE_UNEXPECTED_EOF`;
        Tier 3: Windows native Schannel `curl.exe` fallback."""
        from requests.adapters import HTTPAdapter
        from urllib3.util.ssl_ import create_urllib3_context

        class _IgnoreUnexpectedEofAdapter(HTTPAdapter):
            def init_poolmanager(self, *args: Any, **kwargs: Any) -> Any:
                ctx = create_urllib3_context()
                ctx.options |= getattr(ssl, "OP_IGNORE_UNEXPECTED_EOF", 0)
                kwargs["ssl_context"] = ctx
                return super().init_poolmanager(*args, **kwargs)

            def proxy_manager_for(self, proxy: Any, **proxy_kwargs: Any) -> Any:
                ctx = create_urllib3_context()
                ctx.options |= getattr(ssl, "OP_IGNORE_UNEXPECTED_EOF", 0)
                proxy_kwargs["ssl_context"] = ctx
                return super().proxy_manager_for(proxy, **proxy_kwargs)

        target_path.parent.mkdir(parents=True, exist_ok=True)
        part_p = target_path.with_suffix(".part")
        cur_url = url
        refreshed = False
        dl_host = (urlsplit(str(url or "")).hostname or "").lower()
        # Domestic & loopback endpoints bypass local 10808 proxy on Attempt 0 to avoid immediate 10054 reset
        if _is_domestic_direct_host(dl_host):
            modes = ("relaxed_direct", "native_curl", "relaxed_direct", "relaxed_env")
        else:
            modes = ("relaxed_env", "relaxed_direct", "native_curl", "relaxed_direct")
        backoffs = (0.8, 1.5, 2.5, 0.0)
        last_err: Exception | None = None

        try:
            for attempt, mode in enumerate(modes):
                part_p.unlink(missing_ok=True)
                try:
                    req_hdrs = {"Connection": "close", "User-Agent": "Mozilla/5.0"}
                    if headers:
                        req_hdrs.update(headers)

                    if mode == "native_curl":
                        curl_exe = Path(r"C:\Windows\System32\curl.exe")
                        if not curl_exe.is_file():
                            curl_exe = Path(shutil.which("curl") or "")
                        if not curl_exe.is_file():
                            raise requests.exceptions.ConnectionError("未找到系统 curl.exe")
                        cmd = [
                            str(curl_exe),
                            "-sS",
                            "-L",
                            "--fail",
                            "--ssl-no-revoke",
                            "--connect-timeout", "20",
                            "--max-time", "240",
                            "--retry", "2",
                            "-o", str(part_p),
                        ]
                        for hk, hv in req_hdrs.items():
                            if hk.lower() != "connection":
                                cmd.extend(["-H", f"{hk}: {hv}"])
                        cmd.append(cur_url)
                        c_res = subprocess.run(
                            cmd,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=260.0,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        )
                        if c_res.returncode != 0 or not part_p.is_file() or part_p.stat().st_size < 1024:
                            if ("401" in (c_res.stderr or "") or "403" in (c_res.stderr or "")) and refresh_url_fn is not None and not refreshed:
                                refreshed = True
                                fresh = refresh_url_fn()
                                if fresh:
                                    cur_url = fresh
                            raise requests.exceptions.ConnectionError(
                                f"curl 下载失败 (code={c_res.returncode}): {(c_res.stderr or '').strip()[:180]}"
                            )
                        os.replace(str(part_p), str(target_path))
                        return target_path

                    sess = requests.Session()
                    adapter = _IgnoreUnexpectedEofAdapter(max_retries=1)
                    sess.mount("https://", adapter)
                    sess.mount("http://", adapter)
                    if mode == "relaxed_direct":
                        sess.trust_env = False
                        sess.proxies = {"http": None, "https": None}

                    try:
                        resp = sess.get(cur_url, headers=req_hdrs, stream=True, timeout=(15.0, 180.0))
                        try:
                            if resp.status_code in (401, 403) and refresh_url_fn is not None and not refreshed:
                                refreshed = True
                                fresh = refresh_url_fn()
                                if fresh:
                                    cur_url = fresh
                                    continue
                            if resp.status_code in WENEW_TRANSIENT_STATUSES and attempt < len(modes) - 1:
                                time.sleep(backoffs[attempt])
                                continue
                            resp.raise_for_status()
                            hdrs = getattr(resp, "headers", None) or {}
                            expected_len = int(str(hdrs.get("Content-Length") or "0").split(",")[0].strip() or 0)
                            has_ce = bool(hdrs.get("Content-Encoding"))
                            written = 0
                            with part_p.open("wb") as fh:
                                for chunk in resp.iter_content(256 * 1024):
                                    if chunk:
                                        written += len(chunk)
                                        fh.write(chunk)
                            if written <= 0 or (expected_len > 0 and not has_ce and written < expected_len):
                                raise requests.exceptions.ConnectionError(f"视频下载流提前中断 ({written}/{expected_len})")
                        finally:
                            resp.close()
                    finally:
                        sess.close()

                    os.replace(str(part_p), str(target_path))
                    return target_path
                except (requests.RequestException, ssl.SSLError, subprocess.SubprocessError, OSError) as exc:
                    last_err = exc
                    part_p.unlink(missing_ok=True)
                    if attempt == 1 and refresh_url_fn is not None and not refreshed:
                        try:
                            fresh = refresh_url_fn()
                            if fresh:
                                cur_url = fresh
                                refreshed = True
                        except Exception:
                            pass
                    if attempt < len(modes) - 1:
                        if backoffs[attempt] > 0:
                            time.sleep(backoffs[attempt])
                        continue
                    raise
            if last_err is not None:
                raise last_err
        finally:
            part_p.unlink(missing_ok=True)
        return target_path

    def _poll_and_finalize_video_job(
        self,
        job_rec: dict[str, Any],
        prof: dict[str, Any],
        api_key: str,
        *,
        on_progress: Callable[[float, str], None] | None = None,
    ) -> dict[str, Any]:
        cid = str(job_rec["client_task_id"])
        remote_id = str(job_rec.get("remote_task_id") or "").strip()
        if not remote_id:
            raise ValueError(f"视频任务 {cid} 缺少云端 remote_task_id，无法轮询")

        protocol = prof["protocol"]
        base = str(prof["base"]).rstrip("/")
        out_file = Path(job_rec["target_path"]).resolve()
        started = time.monotonic()
        dl_url = str(job_rec.get("download_url") or "")
        poll_transient_errs = 0

        while not dl_url:
            if time.monotonic() - started > 2400.0:
                raise TimeoutError(f"云端视频任务等待超时（任务 ID：{remote_id}），已保留记录可随时恢复续查")

            try:
                if protocol == "minimax_video" and is_wenew_base(base):
                    task = self._wenew_request(base, api_key, "GET", f"/tasks/{quote(remote_id, safe='-._')}", timeout=(10.0, 30.0))
                    poll_transient_errs = 0
                    raw_st = str((task or {}).get("status") or "").strip().lower()
                    stage = str((task or {}).get("stage") or "").strip().lower()
                    prog = (task or {}).get("progress")
                    pct = round(18.0 + float(prog) * 74.0, 1) if isinstance(prog, (int, float)) and not isinstance(prog, bool) else 35.0
                    if on_progress:
                        on_progress(min(92.0, pct), STAGE_LABELS_CN.get(stage, "WeNew H3 云端生成中"))
                    if raw_st in {"succeeded", "completed", "complete", "success"}:
                        dl_url = str(((task or {}).get("result") or {}).get("download_url") or "")
                        if not dl_url:
                            raise RuntimeError("WeNew 任务已完成但未返回 download_url")
                        break
                    if raw_st in TERMINAL_FAILURE_STATUSES:
                        err_info = (task or {}).get("error") or {}
                        msg = err_info.get("message") if isinstance(err_info, dict) else str(err_info)
                        job_rec.update(status="failed", error=f"WeNew 任务失败：{msg or raw_st}")
                        self._persist_paid_video_job(cid, job_rec)
                        raise RuntimeError(job_rec["error"])

                elif protocol == "minimax_video":
                    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
                    r = _send_http("GET", f"{base}/query/video_generation/{quote(remote_id, safe='-._')}", headers=headers, timeout=(10.0, 30.0))
                    try:
                        if r.status_code in WENEW_TRANSIENT_STATUSES or r.status_code >= 500:
                            raise requests.exceptions.ConnectionError(f"HTTP {r.status_code}")
                        r.raise_for_status()
                        payload = r.json()
                    finally:
                        r.close()
                    poll_transient_errs = 0
                    t_obj = payload.get("task") if isinstance(payload.get("task"), dict) else payload
                    raw_st = str(t_obj.get("status") or "").strip().lower()
                    if on_progress:
                        on_progress(45.0, f"MiniMax H3 云端生成中（{raw_st or 'queued'}）")
                    if raw_st in {"succeeded", "completed", "complete", "success"}:
                        dl_url = str(t_obj.get("url") or t_obj.get("download_url") or (t_obj.get("content") or {}).get("video_url") or "")
                        if not dl_url and t_obj.get("file_id"):
                            fr = _send_http("GET", f"{base}/files/retrieve", headers=headers, params={"file_id": t_obj["file_id"]}, timeout=(10.0, 30.0))
                            try:
                                fr.raise_for_status()
                                dl_url = str(((fr.json().get("file") or {}).get("download_url")) or "")
                            finally:
                                fr.close()
                        if not dl_url:
                            raise RuntimeError("MiniMax H3 任务已完成但未返回视频下载链接")
                        break
                    if raw_st in TERMINAL_FAILURE_STATUSES:
                        job_rec.update(status="failed", error=f"MiniMax H3 任务失败：{raw_st}")
                        self._persist_paid_video_job(cid, job_rec)
                        raise RuntimeError(job_rec["error"])

                elif protocol == "ark_video":
                    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
                    r = _send_http("GET", f"{base}/contents/generations/tasks/{quote(remote_id, safe='-._')}", headers=headers, timeout=(10.0, 30.0))
                    try:
                        if r.status_code in WENEW_TRANSIENT_STATUSES or r.status_code >= 500:
                            raise requests.exceptions.ConnectionError(f"HTTP {r.status_code}")
                        r.raise_for_status()
                        t_obj = r.json()
                    finally:
                        r.close()
                    poll_transient_errs = 0
                    raw_st = str(t_obj.get("status") or "").strip().lower()
                    if on_progress:
                        on_progress(45.0, f"Seedance 视频云端生成中（{raw_st or 'running'}）")
                    if raw_st in {"succeeded", "completed", "complete", "success"}:
                        content_obj = t_obj.get("content") or {}
                        dl_url = str(content_obj.get("download_url") or t_obj.get("download_url") or content_obj.get("direct_url") or content_obj.get("video_url") or t_obj.get("url") or "")
                        if not dl_url:
                            raise RuntimeError("Seedance 任务已完成但未返回 video_url")
                        break
                    if raw_st in TERMINAL_FAILURE_STATUSES:
                        job_rec.update(status="failed", error=f"Seedance 任务失败：{t_obj.get('error') or raw_st}")
                        self._persist_paid_video_job(cid, job_rec)
                        raise RuntimeError(job_rec["error"])

                elif protocol == "doubao_pool_video":
                    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
                    r = _send_http("GET", f"{base}/videos/{quote(remote_id, safe='-._')}", headers=headers, timeout=(10.0, 30.0))
                    try:
                        if r.status_code in WENEW_TRANSIENT_STATUSES or r.status_code >= 500:
                            raise requests.exceptions.ConnectionError(f"HTTP {r.status_code}")
                        r.raise_for_status()
                        t_obj = r.json()
                    finally:
                        r.close()
                    poll_transient_errs = 0
                    raw_st = str(t_obj.get("status") or "").strip().lower()
                    prog_obj = t_obj.get("progress") if isinstance(t_obj.get("progress"), dict) else {}
                    prog_msg = str(prog_obj.get("message") or f"豆包账号池 Seedance 生成中（{raw_st or 'processing'}）")
                    if on_progress:
                        on_progress(48.0, prog_msg)
                    if raw_st in {"succeeded", "completed", "complete", "success"}:
                        want_hd = str(job_rec.get("quality") or "").lower() == "1080p"
                        dl_url = str(
                            (t_obj.get("video_url_hd") if want_hd and t_obj.get("video_url_hd") else "")
                            or t_obj.get("download_url")
                            or (t_obj.get("content") or {}).get("download_url")
                            or t_obj.get("direct_url")
                            or t_obj.get("video_url")
                            or ""
                        )
                        if not dl_url:
                            raise RuntimeError("豆包账号池视频任务已完成但未返回下载地址")
                        break
                    if raw_st in TERMINAL_FAILURE_STATUSES:
                        err_txt = str(t_obj.get("error") or raw_st)
                        job_rec.update(status="failed", error=f"豆包账号池视频生成失败：{err_txt}")
                        self._persist_paid_video_job(cid, job_rec)
                        raise RuntimeError(job_rec["error"])
            except (requests.RequestException, ssl.SSLError, ValueError) as poll_exc:
                if isinstance(poll_exc, ValueError) and not (
                    getattr(poll_exc, "network_error", False) or int(getattr(poll_exc, "http_status", 0) or 0) >= 500
                ):
                    raise
                poll_transient_errs += 1
                if poll_transient_errs <= 12:
                    if on_progress:
                        on_progress(46.0, f"云端轮询网络瞬断，正在自动重连续查（第 {poll_transient_errs}/12 次）…")
                    time.sleep(3.0)
                    continue
                raise

            time.sleep(3.5)

        job_rec.update(status="succeeded_download_pending", download_url=dl_url)
        self._persist_paid_video_job(cid, job_rec)
        if on_progress:
            on_progress(95.0, "云端视频已生成，正在零代理无损下载高清 MP4 到本地…")

        def _refresh_wenew_dl() -> str:
            if protocol == "minimax_video" and is_wenew_base(base):
                t_fresh = self._wenew_request(base, api_key, "GET", f"/tasks/{quote(remote_id, safe='-._')}", timeout=(10.0, 30.0))
                return str(((t_fresh or {}).get("result") or {}).get("download_url") or "")
            if protocol == "doubao_pool_video":
                r_f = _send_http("GET", f"{base}/videos/{quote(remote_id, safe='-._')}", headers={"Authorization": f"Bearer {api_key}"}, timeout=(10.0, 25.0))
                try:
                    if r_f.status_code == 200:
                        fj = r_f.json() or {}
                        return str(fj.get("direct_url") or fj.get("video_url") or fj.get("download_url") or "")
                finally:
                    r_f.close()
            return ""

        dl_hdrs: dict[str, str] | None = None
        if protocol == "doubao_pool_video" or is_doubao_pool_profile(prof):
            gw_prefix = normalize_doubao_pool_gateway(base)
            dl_hdrs = {"Referer": "https://www.doubao.com/"}
            if dl_url.startswith(gw_prefix):
                dl_hdrs["Authorization"] = f"Bearer {api_key}"

        self._download_video_stream(dl_url, out_file, headers=dl_hdrs, refresh_url_fn=_refresh_wenew_dl)
        job_rec.update(status="succeeded", video_path=str(out_file))
        self._persist_paid_video_job(cid, job_rec)
        if on_progress:
            on_progress(100.0, f"视频已下载保存：{out_file.name}")
        is_dp = protocol == "doubao_pool_video" or is_doubao_pool_profile(prof)
        return {
            "ok": True,
            "client_task_id": cid,
            "task_id": remote_id,
            "video_path": str(out_file),
            "profile_id": prof["id"],
            "is_doubao_pool": is_dp,
            "cost_yuan": 0.0 if is_dp else None,
            "reused_cached": False,
        }

    def is_h3_video_profile(self, profile_id: str = "") -> bool:
        """Return True ONLY when the active/requested video profile resolves to MiniMax H3 (`minimax_video`)."""
        try:
            dp_meta = self._doubao_pool_meta()
            prefer_wn = not bool(dp_meta.get("enabled") and dp_meta.get("takeover_all", True))
            prof, _ = self._resolve_profile("video", str(profile_id or "").strip(), prefer_wenew=prefer_wn)
            return is_h3_picture_upstream(prof)
        except Exception:
            return False

    def submit_and_poll_h3_video(
        self,
        *,
        prompt: str,
        image_paths: list[str],
        aspect: str = "9:16",
        duration_sec: int = 15,
        quality: str = "1080p",
        client_task_id: str = "",
        profile_id: str = "",
        out_path: str | Path | None = None,
        on_progress: Callable[[float, str], None] | None = None,
    ) -> dict[str, Any]:
        """Pre-validate bounds & balance, upload refs, submit idempotent paid video task, and poll/download."""
        # 1. Strict offline parameter pre-validation BEFORE any network upload or charge
        raw_paths = list(image_paths or [])
        if len(raw_paths) > 9:
            raise _validation_error(f"参数校验失败：H3 视频最多支持 9 张参考图片（当前传入 {len(raw_paths)} 张，未上传、未扣费）")
        resolved_imgs: list[Path] = []
        for idx, rp in enumerate(raw_paths):
            p = Path(str(rp)).resolve()
            if not p.is_file() or p.stat().st_size <= 0:
                raise _validation_error(f"参数校验失败：第 {idx + 1} 张参考图片不存在或为空（{rp}，未上传、未扣费）")
            resolved_imgs.append(p)

        eff_quality = str(quality or "1080p").strip().lower()
        if eff_quality not in WENEW_H3_QUALITIES:
            raise _validation_error(f"参数校验失败：画质仅支持 768p 或 1080p（当前为 {quality!r}，未上传、未扣费）")

        ratio = str(aspect or "9:16").strip()
        if ratio not in WENEW_H3_RATIOS:
            raise _validation_error(f"参数校验失败：画面比例不支持 {aspect!r}，可选 {', '.join(WENEW_H3_RATIOS)}（未上传、未扣费）")

        if isinstance(duration_sec, bool) or not isinstance(duration_sec, (int, float)):
            raise _validation_error("参数校验失败：视频时长须为整数或浮点数秒（未上传、未扣费）")
        seconds = int(round(float(duration_sec)))
        max_sec = 15 if eff_quality == "1080p" else 30
        if seconds < 4 or seconds > max_sec:
            raise _validation_error(
                f"参数校验失败：{eff_quality} 画质下视频时长须在 4–{max_sec} 秒之间（当前为 {duration_sec} 秒，未上传、未扣费）"
            )

        raw_prompt = str(prompt or "").strip()
        if not raw_prompt:
            raise _validation_error("参数校验失败：视频生成提示词不能为空（未上传、未扣费）")

        # Validate `<Picture N>` bounds strictly against `len(resolved_imgs)`
        pic_nums = [int(m.group(1)) for m in _PICTURE_TAG_RE.finditer(raw_prompt)]
        for n in pic_nums:
            if n < 1 or n > len(resolved_imgs):
                raise _validation_error(
                    f"参数校验失败：提示词引用了 <Picture {n}>，但当前仅提供了 {len(resolved_imgs)} 张参考图（未上传、未扣费）"
                )

        # 2. Resolve target upstream profile first so H3 uses `<Picture N>` while Doubao & other models use `参考图` / `参考图N`
        dp_meta = self._doubao_pool_meta()
        prefer_wn = not bool(dp_meta.get("enabled") and dp_meta.get("takeover_all", True))
        prof_preview_id = str(profile_id or "").strip()
        prof_cand: dict[str, Any] | None = None
        try:
            prof_cand, _ = self._resolve_profile("video", prof_preview_id, prefer_wenew=prefer_wn)
            eff_prof_sig = str(prof_cand.get("id") or prof_preview_id)
        except Exception:
            eff_prof_sig = prof_preview_id

        eff_prompt = adapt_prompt_for_upstream(
            raw_prompt,
            for_h3=is_h3_picture_upstream(prof_cand),
            ref_count=len(resolved_imgs),
            is_video=True,
            duration_sec=seconds,
            ratio=ratio,
        )
        if len(eff_prompt) > 20000:
            raise _validation_error(f"参数校验失败：视频提示词长度（{len(eff_prompt)} 字符）超过 20000 上限（未上传、未扣费）")

        sig_hasher = hashlib.sha1()
        sig_hasher.update(f"{eff_prof_sig}|{eff_quality}|{seconds}|{ratio}|".encode("utf-8"))
        sig_hasher.update(eff_prompt.encode("utf-8", errors="ignore"))
        for img_p in resolved_imgs:
            st_im = img_p.stat()
            sig_hasher.update(f"|{img_p.name}:{st_im.st_size}:".encode("utf-8"))
            with img_p.open("rb") as fh_sig:
                sig_hasher.update(fh_sig.read(65536))
                if st_im.st_size > 65536:
                    fh_sig.seek(max(0, st_im.st_size - 65536))
                    sig_hasher.update(fh_sig.read(65536))
        input_sig = sig_hasher.hexdigest()[:12]

        safe_cid = re.sub(r"[^A-Za-z0-9._\-]", "", str(client_task_id or ""))[:120] or ("gs_h3_" + uuid.uuid4().hex[:24])
        existing_jobs = self.store.read("paid-video-jobs", {})
        existing = existing_jobs.get(safe_cid) if isinstance(existing_jobs, dict) else None

        if isinstance(existing, dict) and str(existing.get("input_sig") or input_sig) == input_sig:
            ex_status = str(existing.get("status") or "").lower()
            ex_video = str(existing.get("video_path") or "")
            if ex_status == "succeeded" and ex_video and Path(ex_video).is_file():
                if out_path and Path(out_path).resolve() != Path(ex_video).resolve():
                    dest = Path(out_path).resolve()
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(Path(ex_video).read_bytes())
                    ex_video = str(dest)
                return {
                    "ok": True,
                    "client_task_id": safe_cid,
                    "task_id": existing.get("remote_task_id", ""),
                    "video_path": ex_video,
                    "profile_id": existing.get("profile_id", ""),
                    "reused_cached": True,
                }
            if existing.get("remote_task_id") and ex_status in PENDING_VIDEO_JOB_STATUSES:
                prof_resume, key_resume = self._resolve_profile("video", existing.get("profile_id") or profile_id)
                return self._poll_and_finalize_video_job(existing, prof_resume, key_resume, on_progress=on_progress)

        prof, api_key = self._resolve_profile("video", profile_id, prefer_wenew=prefer_wn)
        protocol = prof["protocol"]
        base = str(prof["base"]).rstrip("/")
        eff_prompt = adapt_prompt_for_upstream(
            raw_prompt,
            for_h3=is_h3_picture_upstream(prof),
            ref_count=len(resolved_imgs),
            is_video=True,
            duration_sec=seconds,
            ratio=ratio,
        )

        default_dir = OUTPUTS / "AI视频缓存"
        default_dir.mkdir(parents=True, exist_ok=True)
        target_file = Path(out_path).resolve() if out_path else (default_dir / f"{safe_cid}.mp4")

        # 3. Pre-flight read-only balance / pool availability verification BEFORE uploading files
        if protocol == "doubao_pool_video":
            st_pool = self.fetch_doubao_pool_stats(gateway=base, api_key=api_key, include_accounts=False, timeout=(6.0, 12.0))
            if int(st_pool.get("available_accounts") or 0) <= 0:
                raise _validation_error(
                    f"豆包账号池当前可用账号为 0（总账号 {st_pool.get('total_accounts', 0)} 个），本次未提交视频任务，请检查豆包账号池后再试"
                )
        elif protocol == "minimax_video" and is_wenew_base(base):
            try:
                bal = self._wenew_request(base, api_key, "GET", "/balance", timeout=(6.0, 12.0))
                if isinstance(bal, dict) and "spendable_li" in bal and int(bal.get("spendable_li") or 0) <= 0:
                    raise _validation_error("WeNew 账户可用余额为 ¥0，本次未上传素材、未扣费，请充值后重试")
            except ValueError as b_exc:
                if getattr(b_exc, "request_sent", True) is False:
                    raise
        elif protocol == "minimax_video" and is_metaso_base(base):
            r_bal = _send_http("GET", f"{base}/credits/balance", headers={"Authorization": f"Bearer {api_key}"}, timeout=(6.0, 12.0))
            try:
                if r_bal.status_code == 200:
                    credits = (r_bal.json() or {}).get("balance")
                    if isinstance(credits, (int, float)) and credits <= 0:
                        raise _validation_error("Metaso 账户可用积分为 0，本次未提交任务、未扣费")
            finally:
                r_bal.close()

        job_rec: dict[str, Any] = {
            "client_task_id": safe_cid,
            "input_sig": input_sig,
            "profile_id": prof["id"],
            "protocol": protocol,
            "base": base,
            "aspect": ratio,
            "duration_sec": seconds,
            "quality": eff_quality,
            "target_path": str(target_file),
            "status": "submitting",
            "remote_task_id": "",
            "created_at": now_iso(),
        }
        self._persist_paid_video_job(safe_cid, job_rec)

        # 4. Upload references & create remote task
        try:
            if protocol == "minimax_video" and is_wenew_base(base):
                upload_ids: list[str] = []
                for idx, img_p in enumerate(resolved_imgs):
                    if on_progress:
                        on_progress(round(4.0 + idx * (10.0 / max(1, len(resolved_imgs))), 1), f"正在上传参考图 ({idx + 1}/{len(resolved_imgs)})：{img_p.name}")
                    upload_ids.append(self._upload_wenew_file(base, api_key, img_p))

                body: dict[str, Any] = {
                    "product": "h3_video",
                    "client_task_id": safe_cid,
                    "params": {"prompt": eff_prompt, "quality": eff_quality, "ratio": ratio, "seconds": seconds},
                }
                if upload_ids:
                    body["inputs"] = {"images": [{"upload_id": uid} for uid in upload_ids]}

                if on_progress:
                    on_progress(15.0, f"正在提交 WeNew H3 视频任务（{eff_quality} · {ratio} · {seconds}s）…")

                stale_retried = False
                remote_id = ""
                for attempt in range(15):
                    try:
                        task_resp = self._wenew_request(base, api_key, "POST", "/tasks", body=body, timeout=(10.0, 60.0))
                        if not isinstance(task_resp, dict) or not task_resp.get("id"):
                            raise ValueError("WeNew 未返回有效任务 ID")
                        remote_id = str(task_resp["id"])
                        break
                    except ValueError as exc:
                        code = str(getattr(exc, "wenew_code", "") or "").lower()
                        if code == "upload_not_ready" and attempt < 14:
                            time.sleep(3.0)
                            continue
                        if not stale_retried and upload_ids and "upload" in code and getattr(exc, "http_status", 0) in (400, 404, 410, 422):
                            stale_retried = True
                            with _UPLOAD_CACHE_LOCK:
                                _UPLOAD_ID_CACHE.clear()
                            upload_ids = [self._upload_wenew_file(base, api_key, p) for p in resolved_imgs]
                            body["inputs"] = {"images": [{"upload_id": uid} for uid in upload_ids]}
                            continue
                        raise
                if not remote_id:
                    raise RuntimeError("WeNew 上传素材长时间未就绪，本次未扣费")

            elif protocol == "minimax_video":
                content_list: list[dict[str, Any]] = [{"type": "text", "text": eff_prompt}]
                for idx, img_p in enumerate(resolved_imgs):
                    uri = _encode_image_ref_data_uri(img_p)
                    content_list.append({"type": "image_url", "image_url": {"url": uri}, "role": "first_frame" if idx == 0 else "reference"})
                body = {
                    "model": prof.get("model") or "MiniMax-H3",
                    "content": content_list,
                    "duration": seconds,
                    "ratio": ratio,
                    "resolution": eff_quality.upper(),
                }
                if is_metaso_base(base):
                    body["fast_mode"] = False
                r = _send_http("POST", f"{base}/video_generation", headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, json=body, timeout=(15.0, 90.0))
                try:
                    r.raise_for_status()
                    resp_j = r.json()
                finally:
                    r.close()
                remote_id = str(resp_j.get("task_id") or resp_j.get("id") or "")
                if not remote_id:
                    raise RuntimeError("MiniMax H3 未返回有效 task_id")

            elif protocol == "ark_video":
                ark_prompt = adapt_prompt_for_upstream(
                    raw_prompt,
                    for_h3=False,
                    ref_count=min(5, len(resolved_imgs)),
                    is_video=True,
                    duration_sec=seconds,
                    ratio=ratio,
                )
                content_list = [{"type": "text", "text": ark_prompt}]
                prompt_head_no_ban = re.sub(r"(?:严禁|不要|禁止|切勿|不得)[^！!。\n]*", "", ark_prompt[:240])
                for idx_im, img_p in enumerate(resolved_imgs[:5]):
                    uri = _encode_image_ref_data_uri(img_p)
                    stem_l = img_p.stem.lower()
                    is_collage_grid = (
                        any(gk in stem_l for gk in ("15grid", "16grid", "9grid", "clean_layout"))
                        or bool(re.search(r"(?:15|16|9|九|十五|十六)(?:宫格|格分镜)", prompt_head_no_ban))
                    )
                    img_role = "reference_image" if (idx_im > 0 or is_collage_grid) else "first_frame"
                    content_list.append({"type": "image_url", "image_url": {"url": uri}, "role": img_role})
                body = {
                    "model": prof.get("model") or "doubao-seedance-2-0-260128",
                    "content": content_list,
                    "duration": seconds,
                    "ratio": ratio,
                    "resolution": "1080p" if eff_quality == "1080p" else "720p",
                }
                r = _send_http("POST", f"{base}/contents/generations/tasks", headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, json=body, timeout=(15.0, 90.0))
                try:
                    r.raise_for_status()
                    resp_j = r.json()
                finally:
                    r.close()
                remote_id = str(resp_j.get("id") or resp_j.get("task_id") or "")
                if not remote_id:
                    raise RuntimeError("Seedance 未返回有效任务 ID")

            elif protocol == "doubao_pool_video":
                ref_data_urls: list[str] = [_encode_image_ref_data_uri(img_p) for img_p in resolved_imgs[:5]]
                v_mod_raw = str(prof.get("model") or "doubao-seedance-2.0-fast").strip()
                # Ensure native Doubao account routing on dola-pool (`doubao-seedance-2-0-260128` falls back to Dola; `doubao-seedance-2.0-fast` dispatches to Doubao accounts!)
                if v_mod_raw in {"", "doubao-seedance-2-0-260128", "doubao-seedance-2-0-fast-260128"}:
                    v_mod = "doubao-seedance-2.0-fast"
                elif v_mod_raw == "doubao-seedance-2-0-mini-260615":
                    v_mod = "doubao-seedance-2.0-mini"
                elif v_mod_raw.startswith("doubao-seedance-2-5"):
                    v_mod = "doubao-seedance-2.5"
                else:
                    v_mod = v_mod_raw
                eff_sec = min(30 if "2.5" in v_mod else 15, max(4, seconds))
                dp_res = "1080p" if eff_quality == "1080p" else "720p"
                dp_size_table = {
                    ("9:16", "720p"): "720x1280",
                    ("9:16", "1080p"): "1080x1920",
                    ("16:9", "720p"): "1280x720",
                    ("16:9", "1080p"): "1920x1080",
                    ("1:1", "720p"): "1024x1024",
                    ("1:1", "1080p"): "1024x1024",
                    ("3:4", "720p"): "1080x1440",
                    ("3:4", "1080p"): "1080x1440",
                    ("4:3", "720p"): "1440x1080",
                    ("4:3", "1080p"): "1440x1080",
                    ("21:9", "720p"): "1680x720",
                    ("21:9", "1080p"): "2520x1080",
                }
                dp_prompt = adapt_prompt_for_upstream(
                    raw_prompt,
                    for_h3=False,
                    ref_count=min(5, len(resolved_imgs)),
                    is_video=True,
                    duration_sec=eff_sec,
                    ratio=ratio,
                )
                body = {
                    "model": v_mod,
                    "prompt": dp_prompt,
                    "duration": eff_sec,
                    "ratio": ratio,
                    "size": dp_size_table.get((ratio, dp_res), "720x1280"),
                    "resolution": dp_res,
                }
                if ref_data_urls:
                    body["reference_images"] = ref_data_urls
                    body["reference_source"] = "unspecified"
                if on_progress:
                    on_progress(15.0, f"正在提交豆包账号池无水印视频任务（{v_mod} · {ratio} · {eff_sec}s）…")
                avail_v_cnt, pool_v_accts = self._get_cached_doubao_pool_accounts(gateway=base, api_key=api_key)
                max_v_tries = min(3, max(2, avail_v_cnt))
                excl_v_accts: set[str] = set()
                dp_final_res: dict[str, Any] | None = None
                for _v_try in range(max_v_tries):
                    v_hdrs = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
                    leased_v = self._lease_doubao_account_hint(pool_v_accts, excl_v_accts)
                    safe_leased_v = self._safe_ascii_header_val(leased_v)
                    if safe_leased_v:
                        v_hdrs["X-Doubao-Account-Id"] = safe_leased_v
                    all_v_excl = sorted(excl_v_accts | set(self.get_doubao_failed_accounts_snapshot().keys()))
                    safe_v_excl = [self._safe_ascii_header_val(a) for a in all_v_excl]
                    safe_v_excl = [a for a in safe_v_excl if a]
                    if safe_v_excl:
                        v_hdrs["X-Exclude-Accounts"] = ",".join(safe_v_excl[:16])
                    if _v_try > 0:
                        v_hdrs["Connection"] = "close"
                        v_hdrs["X-Pool-Retry"] = str(_v_try)
                    r = None
                    try:
                        r = _send_http("POST", f"{base}/videos/generations", headers=v_hdrs, json=body, timeout=(15.0, 90.0))
                        if r.status_code >= 400:
                            err_detail = ""
                            try:
                                err_detail = str((r.json() or {}).get("detail") or "")
                            except Exception:
                                err_detail = (r.text or "")[:200]
                            raise ValueError(f"豆包账号池创建视频任务失败（HTTP {r.status_code}）：{err_detail}")
                        resp_j = r.json() or {}
                        remote_id = str(resp_j.get("id") or resp_j.get("task_id") or "")
                        if not remote_id:
                            raise RuntimeError("豆包账号池未返回有效视频任务 ID")
                        job_rec.update(remote_task_id=remote_id, status="running", error="")
                        self._persist_paid_video_job(safe_cid, job_rec)
                        dp_final_res = self._poll_and_finalize_video_job(job_rec, prof, api_key, on_progress=on_progress)
                        break
                    except Exception as v_exc:
                        v_err_s = str(v_exc)
                        non_retry_vid = any(
                            tok in v_err_s
                            for tok in (
                                "HTTP 400",
                                "HTTP 401",
                                "HTTP 403",
                                "HTTP 404",
                                "HTTP 413",
                                "HTTP 422",
                                "内容审核",
                                "敏感内容",
                                "违规",
                                "尚未绑定",
                                "无效密钥",
                                "无可用账号",
                            )
                        )
                        if _v_try < max_v_tries - 1 and not non_retry_vid:
                            bad_v = leased_v or f"vid_slot_{_v_try + 1}"
                            excl_v_accts.add(bad_v)
                            self.record_doubao_account_failure(bad_v, f"视频失败: {v_exc}")
                            self._emit_pool_log(
                                f"[豆包池视频换号补齐] 视频片段 {target_file.name} 当前账号({bad_v})失败({v_err_s[:72]})，已记录并切换池内其他账号补生 ({_v_try + 1}/{max_v_tries - 1})",
                                level="WARN",
                            )
                            time.sleep(1.0 + 0.5 * _v_try)
                            continue
                        raise
                    finally:
                        if r is not None:
                            try:
                                r.close()
                            except Exception:
                                pass
                if dp_final_res is not None:
                    return dp_final_res
            else:
                raise ValueError(f"不支持的视频生成协议：{protocol}")

            job_rec.update(remote_task_id=remote_id, status="running")
            self._persist_paid_video_job(safe_cid, job_rec)
        except Exception as sub_exc:
            rejected = bool(getattr(sub_exc, "rejected", False) or getattr(sub_exc, "request_sent", True) is False)
            job_rec.update(status="failed" if rejected else "unknown", error=str(sub_exc)[:400])
            self._persist_paid_video_job(safe_cid, job_rec)
            raise

        # 5. Poll & download
        return self._poll_and_finalize_video_job(job_rec, prof, api_key, on_progress=on_progress)

    def generate_video_h3(
        self,
        *,
        prompt: str,
        image_paths: list[str] | None = None,
        refs: list[str] | None = None,
        ref_images: list[str] | None = None,
        aspect: str = "9:16",
        duration_sec: int = 15,
        quality: str = "1080p",
        client_task_id: str = "",
        profile_id: str = "",
        out_path: str | Path | None = None,
        output_path: str | Path | None = None,
        on_progress: Callable[[float, str], None] | None = None,
    ) -> dict[str, Any]:
        """Compatibility alias forwarding `CloneStudio` H3 calls to `submit_and_poll_h3_video`."""
        eff_imgs = list(image_paths if image_paths is not None else (refs if refs is not None else (ref_images or [])))
        return self.submit_and_poll_h3_video(
            prompt=prompt,
            image_paths=eff_imgs,
            aspect=aspect,
            duration_sec=duration_sec,
            quality=quality,
            client_task_id=client_task_id,
            profile_id=profile_id,
            out_path=out_path or output_path,
            on_progress=on_progress,
        )

    def recover_pending_video_jobs(self, on_progress: Callable[[float, str], None] | None = None) -> list[dict[str, Any]]:
        """Resume any interrupted/crashed video jobs in `paid-video-jobs` without ever double-charging."""
        jobs = self.store.read("paid-video-jobs", {})
        if not isinstance(jobs, dict) or not jobs:
            return []

        results: list[dict[str, Any]] = []
        for cid, rec in list(jobs.items()):
            if not isinstance(rec, dict):
                continue
            st = str(rec.get("status") or "").lower()
            if st not in PENDING_VIDEO_JOB_STATUSES:
                continue
            remote_id = str(rec.get("remote_task_id") or "").strip()
            if not remote_id:
                continue
            try:
                prof, key = self._resolve_profile("video", str(rec.get("profile_id") or ""))
                out = self._poll_and_finalize_video_job(rec, prof, key, on_progress=on_progress)
                results.append(out)
            except Exception as exc:
                results.append({"ok": False, "client_task_id": cid, "task_id": remote_id, "error": str(exc)})
        return results

    def run_wenew_cleanup(
        self,
        *,
        product: str,
        source_video: str,
        output_dir: str | Path,
        profile_id: str = "",
        mode: str = "auto",
        regions: list[dict[str, Any]] | None = None,
        on_progress: Callable[[float, str], None] | None = None,
    ) -> dict[str, Any]:
        """Execute WeNew `remove_subtitles` or `remove_watermark` and save cleaned MP4 locally."""
        if product not in {"remove_subtitles", "remove_watermark"}:
            raise ValueError(f"不支持的视频清理类型：{product}")
        prof, api_key = self._resolve_profile("video", profile_id, prefer_wenew=True)
        base = str(prof["base"])
        if not is_wenew_base(base):
            raise ValueError("AI 去字幕/去水印需要配置 WeNew 接口凭证")

        src_p = Path(source_video).resolve(strict=True)
        uid = self._upload_wenew_file(base, api_key, src_p)
        cid = f"clean_{uuid.uuid4().hex[:20]}"
        body: dict[str, Any] = {"product": product, "client_task_id": cid, "upload_id": uid}
        if regions:
            body["params"] = {"mode": "regions", "regions": regions}
        elif mode == "regions":
            body["params"] = {"mode": "regions"}

        task_resp = None
        for attempt in range(15):
            try:
                task_resp = self._wenew_request(base, api_key, "POST", "/tasks", body=body, timeout=(10.0, 60.0))
                break
            except ValueError as exc:
                if getattr(exc, "wenew_code", "") == "upload_not_ready" and attempt < 14:
                    time.sleep(3.0)
                    continue
                raise
        tid = str((task_resp or {}).get("id") or "")
        if not tid:
            raise RuntimeError("WeNew 清理任务未返回 ID")

        out_dir = Path(output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{src_p.stem}_{product}_{tid[:8]}.mp4"
        rec = {
            "client_task_id": cid,
            "profile_id": prof["id"],
            "protocol": "minimax_video",
            "base": base,
            "target_path": str(out_file),
            "status": "running",
            "remote_task_id": tid,
            "created_at": now_iso(),
        }
        self._persist_paid_video_job(cid, rec)
        return self._poll_and_finalize_video_job(rec, prof, api_key, on_progress=on_progress)

    @staticmethod
    def _parse_compact_vlm_grid_rows(raw_text: str) -> list[dict[str, Any]]:
        """Parse `<90`-char compact Doubao-Pool-safe vision codes:
        `S1:人脸数,景别,有品(1/0),尾露(1/0),摆法(持/桌/穿/饮/无),赠盒(1/0),头Y;S2:...`
        """
        txt = re.sub(r"<think>[\s\S]*?</think>", "", str(raw_text or ""), flags=re.IGNORECASE)
        txt = txt.replace("；", ";").replace("：", ":").replace("，", ",").strip()
        place_map = {
            "持": "handheld",
            "手": "handheld",
            "桌": "tabletop",
            "摆": "tabletop",
            "穿": "worn",
            "戴": "worn",
            "饮": "food_close",
            "食": "food_close",
            "无": "none",
        }
        rows: list[dict[str, Any]] = []
        for m in re.finditer(r"S0*(\d+)\s*:\s*([^;\n]+)", txt, flags=re.IGNORECASE):
            idx = int(m.group(1))
            parts = [p.strip() for p in m.group(2).split(",") if p.strip() != ""]
            if len(parts) < 3:
                continue
            try:
                faces = max(0, min(5, int(re.sub(r"[^\d]", "", parts[0]) or "0")))
            except ValueError:
                faces = 0
            sc_tok = parts[1]
            if faces == 0 or "特写" in sc_tok or "微距" in sc_tok:
                shot_scale = "桌面/手部微距特写" if ("特写" in sc_tok or "微距" in sc_tok or faces == 0) else "手部与商品近景特写"
                if faces == 0 and "近景" in sc_tok:
                    shot_scale = "手部与商品近景特写"
                faces = 0
            elif faces >= 3 or "多人" in sc_tok:
                shot_scale = "中景多人同框"
            elif faces == 2 or "双人" in sc_tok:
                shot_scale = "双人半身中景"
            elif "全景" in sc_tok or "立" in sc_tok or "全身" in sc_tok:
                shot_scale = "单人全景/大半身立姿"
            elif "近景" in sc_tok:
                shot_scale = "胸口以上半身中近景"
            else:
                shot_scale = "单人桌后半身中景"

            p_in = parts[2] in {"1", "true", "True", "是", "有"}
            p_end = (parts[3] in {"1", "true", "True", "是"}) if len(parts) >= 4 else False
            pl_raw = parts[4][:1] if len(parts) >= 5 and parts[4] else ("持" if p_in else "无")
            placement = place_map.get(pl_raw, "handheld" if p_in else "none")
            freebie = (parts[5] in {"1", "true", "True", "是"}) if len(parts) >= 6 else False
            head_y: float | None = None
            if faces >= 1 and len(parts) >= 7:
                try:
                    hy = float(re.sub(r"[^\d.]", "", parts[6]) or "0")
                    if 6.0 <= hy <= 68.0:
                        head_y = round(hy, 1)
                except ValueError:
                    head_y = None
            rows.append(
                {
                    "index": idx,
                    "faces_count_est": faces,
                    "head_top_y_pct": head_y,
                    "shot_scale": shot_scale,
                    "product_in_frame": p_in,
                    "product_reveal_at_end_only": p_end,
                    "placement": placement if (p_in or p_end) else "none",
                    "shows_freebie_or_gift_box": freebie,
                    "orig_action_skeleton": parts[7].strip()[:26] if len(parts) >= 8 and parts[7].strip() else "",
                }
            )
        return rows

    def _locate_10pct_grid_compact_batches(
        self,
        sheet_p: Path,
        shots: list[dict[str, Any]],
        *,
        vision_profile_id: str = "",
    ) -> list[dict[str, Any]]:
        """Concurrent `<82`-char micro-batch protocol immune to Doubao Pool SSE `msg_finish_attr.brief` ~96-char cap,
        recovering BOTH 10% coordinates AND rich `subject_desc`, `scene_and_props_desc`, `orig_action_skeleton`, `old_brand_terms`."""
        from concurrent.futures import ThreadPoolExecutor

        batch_size = 2
        tasks_spec: list[tuple[str, list[int], str]] = []
        hdr_prompt = (
            f"读图（共{len(shots)}格实拍分镜），严格仅输出1行极简摘要（总长严控65字内，禁解释，用|分隔3项）：\n"
            "主角年龄性别与穿搭(不写旧商品名)|核心场景与保留环境道具(如书桌练字本文具盒或居家桌面摆件)|原片旧包装品牌词(逗号隔开，无填无)"
        )
        tasks_spec.append(("header", [], hdr_prompt))

        for b0 in range(0, len(shots), batch_size):
            idxs = [b0 + k + 1 for k in range(min(batch_size, len(shots) - b0))]
            idx_str = ",".join(f"镜{i:02d}" for i in idxs)
            ex_items = [
                f"S{idxs[0]}:1,半身,1,0,持,0,16,桌后站立手持展示目标商品",
                *([f"S{idxs[1]}:0,特写,1,0,桌,0,0,俯拍手部近景演示目标商品"] if len(idxs) > 1 else []),
            ]
            prompt_c = (
                f"读参考图中的{idx_str}（共{len(shots)}格，按左上到右下编号1..{len(shots)}）。"
                f"仅输出这{len(idxs)}镜紧凑码，总长严控78字内，禁解释！旧商品统称“目标商品”。\n"
                "格式：S镜号:人脸数(无脸0),景别(全景/半身/近景/特写),有品(1/0),仅尾露(1/0),摆法(持/桌/穿/饮/无),拆赠礼盒(1/0),头顶Y整数(无脸0),10字内动作骨架\n"
                f"示例：{';'.join(ex_items)}"
            )
            tasks_spec.append(("batch", idxs, prompt_c))

        def _run_vlm_piece(item: tuple[str, list[int], str]) -> tuple[str, str]:
            kind_k, _ix, prm = item
            try:
                out_s = self.chat_complete(
                    prm,
                    image_paths=[str(sheet_p)],
                    profile_id=vision_profile_id,
                    temperature=0.1,
                )
                return kind_k, str(out_s or "").strip()
            except Exception:
                return kind_k, ""

        max_w = min(3, len(tasks_spec))
        with ThreadPoolExecutor(max_workers=max_w) as pool_v:
            piece_results = list(pool_v.map(_run_vlm_piece, tasks_spec))

        global_subj = ""
        global_scene = ""
        global_brands: list[str] = []
        all_rows: list[dict[str, Any]] = []

        for kind_k, txt_out in piece_results:
            if not txt_out:
                continue
            if kind_k == "header":
                clean_h = txt_out.splitlines()[0].replace("｜", "|").strip()
                h_parts = [x.strip() for x in clean_h.split("|")]
                if len(h_parts) >= 1 and h_parts[0] and not h_parts[0].startswith("主角"):
                    global_subj = h_parts[0][:38]
                if len(h_parts) >= 2 and h_parts[1]:
                    global_scene = h_parts[1][:42]
                if len(h_parts) >= 3 and h_parts[2] and h_parts[2] not in {"无", "空", "none", "None", "-"}:
                    global_brands = [
                        b.strip()[:14]
                        for b in re.split(r"[,，、/;\s]+", h_parts[2])
                        if len(b.strip()) >= 2 and b.strip() not in {"无", "目标商品"}
                    ][:6]
            else:
                all_rows.extend(self._parse_compact_vlm_grid_rows(txt_out))

        all_rows.sort(key=lambda d: int(d.get("index") or 0))
        for r_item in all_rows:
            is_nf = int(r_item.get("faces_count_est") or 0) == 0
            pl_r = str(r_item.get("placement") or "")
            if is_nf:
                r_item["subject_desc"] = "桌面与目标商品微距特写" if pl_r == "food_close" else "手部与目标商品微距特写"
            elif global_subj:
                r_item["subject_desc"] = global_subj
            if global_scene:
                r_item["scene_and_props_desc"] = global_scene
            if not r_item.get("orig_action_skeleton"):
                if is_nf and pl_r == "food_close":
                    r_item["orig_action_skeleton"] = "俯拍微距展示桌面道具与目标商品"
                elif is_nf:
                    r_item["orig_action_skeleton"] = "手部近景展示目标商品真实外观细节"
                elif "全景" in str(r_item.get("shot_scale") or ""):
                    r_item["orig_action_skeleton"] = "站立全身手持并展示目标商品"
                else:
                    r_item["orig_action_skeleton"] = "桌后半身手持并展示目标商品"
            if global_brands:
                r_item["old_brand_terms"] = list(global_brands)
        return all_rows

    def locate_10pct_grid_via_vision(
        self,
        grid_contact_sheet_path: str | Path,
        shots: list[dict[str, Any]],
        *,
        product_name: str = "",
        vision_profile_id: str = "",
    ) -> list[dict[str, Any]]:
        """Read the `X10%..90% / Y10%..90%` calibrated forensic contact sheet via configured multimodal VLM
        (Qwen-VL / Doubao Pool Vision / DeepSeek-VL2 / Gemini / GPT-4o) to return zero-agent 10% coordinates
        for ANY product category (white cups, black gloves, sweet potatoes, skincare, books, apparel)."""
        sheet_p = Path(grid_contact_sheet_path)
        if not sheet_p.is_file() or not shots or not self.has_configured_vision_model(vision_profile_id):
            return []

        try:
            vis_prof, _ = self._resolve_profile("text", vision_profile_id, prefer_vision=True)
        except LookupError:
            return []

        # Remote Doubao Account Pool (`008.chat`) caps non-streaming `/v1/chat/completions` replies at ~96 chars
        # via `SSE_REPLY_END.msg_finish_attr.brief`; use our `<88`-char compact batch protocol directly for 100% reliability!
        base_low = str(vis_prof.get("base") or "").lower()
        if is_doubao_pool_profile(vis_prof) and not base_low.startswith(("http://127.0.0.1:", "http://localhost:")):
            compact_rows = self._locate_10pct_grid_compact_batches(sheet_p, shots, vision_profile_id=vision_profile_id)
            if compact_rows:
                return compact_rows

        shot_briefs = [
            {
                "index": idx + 1,
                "start_sec": sh.get("start_sec", 0.0),
                "end_sec": sh.get("end_sec", 0.0),
                "camera_motion": sh.get("camera_motion", ""),
                "local_head_top_y_pct": (sh.get("coords_10pct") or {}).get("head_top_y_pct", 24.0),
            }
            for idx, sh in enumerate(shots)
        ]
        sys_p = (
            "你是短视频1:1构图坐标取证专家。输入图片已叠加精准的 X20%..X80% 与 Y10%..Y90% 百分比坐标网格刻度线。\n"
            "请按图片中的网格刻度直接读数（所有左右方位均以观看者视角为准），为每个镜头输出精确构图 JSON 数组：\n"
            "1. faces_count_est：画面中真实可见的人物脸部数量（0、1、2…）；注意：纯桌面饮品/杯具花纹/手部拿取商品特写若没有拍到人物脸部，必须填 0，严禁把杯身图案或背景误判为多人同框！\n"
            "2. head_top_y_pct：若 faces_count_est >= 1，填主要人物头顶发顶所在的 Y% 刻度（0-100）；若 faces_count_est == 0（无人物脸部），必须填 null；\n"
            "3. eye_y_pct：若 faces_count_est >= 1 填人物双眼 Y% 刻度，否则填 null；\n"
            "4. shot_scale：景别（若无人物脸部必须填“桌面/手部微距特写”；单人若拍到大腿/裤装或全身填“单人全景/大半身立姿”，拍到腰部及前景桌面填“单人桌后半身中景”，仅胸口以上填“胸口以上半身中近景”；仅真实出现 2 张以上人脸时才允许填“双人半身中景”或“多人同框”）；\n"
            "5. product_in_frame：布尔值！本镜画面中是否真实出现了售卖商品/杯具/展示主体？若本镜只是胸口以上纯人物说话近景、商品在画框外，必须填 false！\n"
            "6. product_reveal_at_end_only：布尔值，是否前半段近景无商品、后半段拉远才露出商品；\n"
            "7. product_box_pct：若 product_in_frame 为 true，按网格刻度读出商品所在矩形 [x0_pct, y0_pct, x1_pct, y1_pct]，否则填 null；\n"
            "8. placement：商品呈现方式（tabletop=桌面局部摆放 / handheld=手持展示 / worn=穿戴上身 / food_close=饮品冲泡或美食微距特写 / none=无商品入画）；\n"
            "9. subject_desc：若无人物脸部填“手部与商品微距特写”或“桌面饮品与商品特写”；有人物则只描写人物自身年龄性别、发型、上衣裤装与配饰（如“短发男子，穿深棕皮马甲内搭黑色高领衫与白色长裤，胸前挂金色吊牌，手腕戴珠串”——严禁在 subject_desc 中写出原片旧商品名称、旧品牌Logo如瑞幸/星巴克或旧包装图案，严禁写角色A/妈妈B代号！）；\n"
            "10. scene_and_props_desc：一句话精准描述本镜真实环境背景与非售卖品环境道具（如“书桌桌面铺放方格练字本与文具收纳盒”或“居家客厅原木桌面自然光环境”）；\n"
            "11. orig_action_skeleton：一句话客观描述本镜原片的机位远近与人物/手部动作骨架，将原片旧商品统一代称为“目标商品”（如“桌后大半身站立双手展示目标商品，镜头向前推进”或“俯拍微距手部在纸面演示目标商品功能”或“双手近景平稳展示目标商品外观细节”）；\n"
            "12. old_brand_terms：字符串数组，列出本镜原片旧商品包装上你肉眼看到的旧品牌名或旧品名关键词（如 [\"瑞幸\", \"luckin\", \"生椰拿铁\"] 或 [\"海飞丝\"] 或 [\"三只松鼠\"]；若无明显旧品牌字填 []）；\n"
            "13. shows_freebie_or_gift_box：布尔值！本镜画面（或镜头末尾）是否正在展示/拆开非主售商品的额外赠品或礼盒（如赠品白瓷杯礼盒、赠品勺盒、赠品袋等；若仅展示主售商品本体填 false）。\n"
            "仅输出纯 JSON 数组，不要任何多余解释。"
        )
        usr_p = json.dumps(
            {
                "target_swap_product": "目标商品",
                "shot_count": len(shots),
                "shots_to_measure": shot_briefs,
            },
            ensure_ascii=False,
        )
        raw = self.chat_complete(
            usr_p,
            system=sys_p,
            image_paths=[str(sheet_p)],
            profile_id=vision_profile_id,
            temperature=0.1,
        )
        cleaned_raw = re.sub(r"<think>[\s\S]*?</think>", "", str(raw or ""), flags=re.IGNORECASE).strip()
        fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned_raw, flags=re.IGNORECASE)
        candidates = ([fenced.group(1).strip()] if fenced else []) + [cleaned_raw]
        for cand_str in candidates:
            for opener, closer in (("[", "]"), ("{", "}")):
                s_pos = cand_str.find(opener)
                e_pos = cand_str.rfind(closer)
                if not (0 <= s_pos < e_pos):
                    continue
                snippet = re.sub(r",\s*([\]}])", r"\1", cand_str[s_pos : e_pos + 1])
                try:
                    parsed = json.loads(snippet)
                except Exception:
                    continue
                if isinstance(parsed, dict):
                    for k_arr in ("shots", "shots_to_measure", "results", "items", "data"):
                        if isinstance(parsed.get(k_arr), list):
                            parsed = parsed[k_arr]
                            break
                if isinstance(parsed, list):
                    rows = [x for x in parsed if isinstance(x, dict)]
                    if rows:
                        return rows
        return self._locate_10pct_grid_compact_batches(sheet_p, shots, vision_profile_id=vision_profile_id)

    def upscale_video(
        self,
        src_video: str | Path,
        out_video: str | Path,
        *,
        mode: str = "local_cas",
        target_width: int = 1080,
        target_height: int = 1920,
        profile_id: str = "",
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Super-resolve a 768p video to 1080p via either:
        - `local_cas` (`¥0`, ~6-8s GPU/CPU FFmpeg Lanczos + Contrast-Adaptive Sharpening `cas=0.38`)
        - `external_api` (configured `kind='upscale'` REST / Fal.ai / Replicate video super-resolution API)
        Note: Runs BEFORE burning 1080p vector ASS titles/subtitles so text stays 100% razor-sharp!
        """
        from .media_engine import SDR_COLOR_TAGS, detect_nvenc, probe_media, run_ffmpeg, video_encode_args

        src_p = Path(src_video).resolve(strict=True)
        dst_p = Path(out_video).resolve()
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        tw = max(360, (int(target_width) // 2) * 2)
        th = max(360, (int(target_height) // 2) * 2)
        eff_mode = str(mode or "local_cas").strip().lower()

        if eff_mode == "external_api":
            prof, api_key = self._resolve_profile("upscale", profile_id)
            base = str(prof["base"]).rstrip("/")
            model_name = str(prof.get("model") or "RealESRGAN_x2plus").strip()
            host_low = base.lower()
            if on_progress:
                on_progress({"progress": 76, "phase": f"正在调用外接超分 API（{prof.get('name')}）提升至 {tw}×{th}…"})

            b64_mp4 = base64.b64encode(src_p.read_bytes()).decode("ascii")
            data_uri = f"data:video/mp4;base64,{b64_mp4}"

            # Protocol A: Replicate `/v1/predictions`
            if "replicate.com" in host_low:
                headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "Prefer": "wait=55"}
                route = f"{base}/models/{model_name}/predictions" if "/" in model_name and ":" not in model_name else f"{base}/predictions"
                req_body: dict[str, Any] = {"input": {"video": data_uri, "scale": 2}}
                if ":" in model_name:
                    req_body["version"] = model_name.split(":", 1)[1]
                cr = _send_http("POST", route, headers=headers, json=req_body, timeout=(15.0, 90.0))
                try:
                    cr.raise_for_status()
                    job = cr.json()
                finally:
                    cr.close()
                poll_url = str(((job.get("urls") or {}).get("get")) or f"{base}/predictions/{job.get('id')}")
                deadline = time.monotonic() + 600.0
                while str(job.get("status") or "").lower() not in {"succeeded", "failed", "canceled"} and time.monotonic() < deadline:
                    time.sleep(2.5)
                    pr = _send_http("GET", poll_url, headers={"Authorization": f"Bearer {api_key}"}, timeout=(10.0, 30.0))
                    try:
                        pr.raise_for_status()
                        job = pr.json()
                    finally:
                        pr.close()
                if str(job.get("status") or "").lower() != "succeeded":
                    raise RuntimeError(f"Replicate 视频超分失败：{job.get('error') or job.get('status')}")
                out_url = job.get("output")
                if isinstance(out_url, list) and out_url:
                    out_url = out_url[0]
                if not isinstance(out_url, str) or not out_url.startswith("http"):
                    raise RuntimeError("Replicate 超分未返回有效下载链接")
                self._download_video_stream(out_url, dst_p)

            # Protocol B: Fal.ai Queue (`queue.fal.run/...`)
            elif "fal.run" in host_low:
                auth_val = api_key if api_key.lower().startswith(("key ", "bearer ")) else f"Key {api_key}"
                headers = {"Authorization": auth_val, "Content-Type": "application/json"}
                cr = _send_http("POST", base, headers=headers, json={"video_url": data_uri, "scale": 2}, timeout=(15.0, 90.0))
                try:
                    cr.raise_for_status()
                    job = cr.json()
                finally:
                    cr.close()
                direct_v = (job.get("video") or {}).get("url") if isinstance(job.get("video"), dict) else job.get("video_url")
                if isinstance(direct_v, str) and direct_v.startswith("http"):
                    self._download_video_stream(direct_v, dst_p)
                else:
                    st_url = str(job.get("status_url") or "")
                    res_url = str(job.get("response_url") or "")
                    deadline = time.monotonic() + 600.0
                    while st_url and time.monotonic() < deadline:
                        time.sleep(2.5)
                        sr = _send_http("GET", st_url, headers={"Authorization": auth_val}, timeout=(10.0, 30.0))
                        try:
                            sr.raise_for_status()
                            st_obj = sr.json()
                        finally:
                            sr.close()
                        st_code = str(st_obj.get("status") or "").upper()
                        if st_code == "COMPLETED":
                            break
                        if st_code in {"FAILED", "ERROR", "CANCELLED"}:
                            raise RuntimeError(f"Fal.ai 视频超分失败：{st_obj}")
                    rr = _send_http("GET", res_url, headers={"Authorization": auth_val}, timeout=(10.0, 60.0))
                    try:
                        rr.raise_for_status()
                        res_obj = rr.json()
                    finally:
                        rr.close()
                    dl_u = ((res_obj.get("video") or {}).get("url") if isinstance(res_obj.get("video"), dict) else None) or res_obj.get("video_url") or res_obj.get("url")
                    if not isinstance(dl_u, str) or not dl_u.startswith("http"):
                        raise RuntimeError("Fal.ai 视频超分未返回有效下载链接")
                    self._download_video_stream(dl_u, dst_p)

            # Protocol C: Generic REST / OpenAI-compatible Video Super-Resolution Gateway
            else:
                headers_b = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
                endpoint = base if base.lower().endswith(("/upscale", "/super-resolution", "/generations", "/predictions")) else f"{base}/videos/upscale"
                payload = {
                    "model": model_name,
                    "target_width": tw,
                    "target_height": th,
                    "scale": 2,
                    "video_url": data_uri,
                }
                cr = _send_http("POST", endpoint, headers=headers_b, json=payload, timeout=(15.0, 180.0))
                try:
                    cr.raise_for_status()
                    ct = str((cr.headers or {}).get("Content-Type") or "").lower()
                    if "video/" in ct or "octet-stream" in ct:
                        dst_p.write_bytes(cr.content)
                        info_d = probe_media(dst_p)
                        return {"ok": True, "mode": "external_api", "profile_id": prof["id"], "video_path": str(dst_p), "width": info_d.get("width", tw), "height": info_d.get("height", th)}
                    job = cr.json()
                finally:
                    cr.close()

                dl_u = job.get("download_url") or job.get("video_url") or job.get("output_url") or job.get("url")
                if not dl_u and isinstance(job.get("data"), list) and job["data"]:
                    dl_u = job["data"][0].get("url") or job["data"][0].get("download_url")
                if not dl_u and job.get("id"):
                    jid = str(job["id"])
                    poll_base = endpoint.rsplit("/", 1)[0]
                    deadline = time.monotonic() + 600.0
                    while time.monotonic() < deadline:
                        st_low = str(job.get("status") or "").lower()
                        if st_low in {"completed", "succeeded", "done", "success"}:
                            dl_u = job.get("download_url") or job.get("video_url") or job.get("url") or f"{poll_base}/{jid}/content"
                            break
                        if st_low in TERMINAL_FAILURE_STATUSES:
                            raise RuntimeError(f"外接视频超分任务失败：{job.get('error') or st_low}")
                        time.sleep(2.0)
                        pr = _send_http("GET", f"{poll_base}/{jid}", headers={"Authorization": f"Bearer {api_key}"}, timeout=(10.0, 30.0))
                        try:
                            pr.raise_for_status()
                            job = pr.json()
                        finally:
                            pr.close()
                if not isinstance(dl_u, str) or not dl_u.startswith("http"):
                    raise RuntimeError("外接视频超分接口未返回有效的视频流或下载 URL")
                dl_hdrs = {"Authorization": f"Bearer {api_key}"} if _is_same_host(endpoint, dl_u) else None
                self._download_video_stream(dl_u, dst_p, headers=dl_hdrs)

            info_ext = probe_media(dst_p)
            return {
                "ok": True,
                "mode": "external_api",
                "profile_id": prof["id"],
                "video_path": str(dst_p),
                "width": int(info_ext.get("width") or tw),
                "height": int(info_ext.get("height") or th),
            }

        # Default Mode: `local_cas` (¥0 GPU/CPU FFmpeg Lanczos + Contrast-Adaptive Sharpening)
        if on_progress:
            on_progress({"progress": 78, "phase": f"正在执行本地显卡 {tw}×{th} Lanczos+CAS 锐化超分…"})

        src_info = probe_media(src_p)
        has_aud = bool(src_info.get("has_audio"))
        use_gpu = detect_nvenc()
        vf_cas = f"scale={tw}:{th}:force_original_aspect_ratio=increase:flags=lanczos,crop={tw}:{th},cas=0.38,setsar=1,format=yuv420p"
        vf_unsharp = f"scale={tw}:{th}:force_original_aspect_ratio=increase:flags=lanczos,crop={tw}:{th},unsharp=5:5:0.55:3:3:0.0,setsar=1,format=yuv420p"

        encoded_ok = False
        for vf_cand in (vf_cas, vf_unsharp):
            for gpu_try in ((True, False) if use_gpu else (False,)):
                cmd = [
                    "-y",
                    "-i", str(src_p),
                    "-vf", vf_cand,
                    *video_encode_args(prefer_gpu=gpu_try, quality_enhance=True, fast_slice=False),
                    *(["-c:a", "copy"] if has_aud else ["-an"]),
                    *SDR_COLOR_TAGS,
                    "-movflags", "+faststart",
                    str(dst_p),
                ]
                res = run_ffmpeg(cmd, timeout=180.0, check=False)
                if res.returncode == 0 and dst_p.is_file() and dst_p.stat().st_size > 512:
                    encoded_ok = True
                    break
            if encoded_ok:
                break

        if not encoded_ok:
            raise RuntimeError(f"本地视频超分渲染失败：{src_p.name}")
        info_loc = probe_media(dst_p)
        return {
            "ok": True,
            "mode": "local_cas",
            "profile_id": "",
            "video_path": str(dst_p),
            "width": int(info_loc.get("width") or tw),
            "height": int(info_loc.get("height") or th),
        }

    def generate_motion_video(
        self,
        reference_video_path: str | Path,
        person_image_path: str | Path,
        output_path: str | Path,
        *,
        scene_image_path: str | Path | None = None,
        prompt: str = "",
        profile_id: str = "",
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Drive a full-body person image with a reference dance/motion video via external Motion API
        (DashScope `wan2.2-animate-move/mix`, Fal.ai `kling-motion-control`, or generic Video-Motion REST)."""
        from .media_engine import probe_media

        ref_vid = Path(reference_video_path)
        per_img = Path(person_image_path)
        dst_p = Path(output_path)
        if not ref_vid.is_file():
            raise ValueError(f"找不到跳舞参考视频：{ref_vid}")
        if not per_img.is_file():
            raise ValueError(f"动作复刻需提供清晰的人物参考照：{per_img}")
        dst_p.parent.mkdir(parents=True, exist_ok=True)

        try:
            prof, api_key = self._resolve_profile("motion", profile_id)
        except LookupError as exc:
            raise ValueError("尚未配置外接动作驱动 API（请在右上角  模型 -> 模型密钥与余额 中添加阿里云百炼 Wan2.2-Animate 或可灵动作控制密钥，或切回默认豆包/WeNew通道）") from exc

        base = normalize_base_url(prof["base"])
        host_low = base.lower()
        model_name = str(prof.get("model") or "wan2.2-animate-move").strip()
        if prompt:
            has_sc = bool(scene_image_path and Path(scene_image_path).is_file())
            prompt = adapt_prompt_for_upstream(prompt, for_h3=False, ref_count=(2 if has_sc else 1), is_video=False)
        if on_progress:
            on_progress({"progress": 30, "phase": f"正在提交外接逐帧动作驱动 API（{prof['name']}）…"})

        img_mime = mimetypes.guess_type(per_img.name)[0] or "image/png"
        img_uri = f"data:{img_mime};base64,{base64.b64encode(per_img.read_bytes()).decode('ascii')}"
        vid_uri = f"data:video/mp4;base64,{base64.b64encode(ref_vid.read_bytes()).decode('ascii')}"
        scene_uri = ""
        if scene_image_path and Path(scene_image_path).is_file():
            sp = Path(scene_image_path)
            smime = mimetypes.guess_type(sp.name)[0] or "image/png"
            scene_uri = f"data:{smime};base64,{base64.b64encode(sp.read_bytes()).decode('ascii')}"

        # Protocol A: Alibaba DashScope Bailian (`dashscope*.aliyuncs.com` -> wan2.2-animate-move / wan2.2-animate-mix)
        # Official DashScope requirement: local driving video & character image must be staged via
        # `GET /api/v1/uploads?action=getPolicy&model=...` -> `oss://...` + `X-DashScope-OssResourceResolve: enable`.
        if "aliyuncs.com" in host_low and ("dashscope" in host_low or "wan2" in model_name.lower()):
            origin = "https://dashscope-intl.aliyuncs.com" if "dashscope-intl" in host_low else "https://dashscope.aliyuncs.com"
            if host_low.startswith(("http://127.0.0.1:", "http://localhost:")):
                m_orig = re.match(r"^(https?://[^/]+)", base)
                if m_orig:
                    origin = m_orig.group(1)

            def _stage_dashscope_oss(local_file: Path, fallback_uri: str, ascii_stem: str) -> tuple[str, bool]:
                pol_r = _send_http(
                    "GET",
                    f"{origin}/api/v1/uploads",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    params={"action": "getPolicy", "model": model_name},
                    timeout=(10.0, 30.0),
                )
                try:
                    if pol_r.status_code >= 400:
                        return fallback_uri, False
                    pol = (pol_r.json() or {}).get("data") or {}
                finally:
                    pol_r.close()
                up_host = str(pol.get("upload_host") or "").strip()
                up_dir = str(pol.get("upload_dir") or "").strip().strip("/")
                if not up_host or not up_dir:
                    return fallback_uri, False
                ext = local_file.suffix.lower() or ".bin"
                ascii_name = f"{ascii_stem}_{uuid.uuid4().hex[:8]}{ext}"
                obj_key = f"{up_dir}/{ascii_name}"
                mime_t = mimetypes.guess_type(ascii_name)[0] or "application/octet-stream"
                form_fields: dict[str, Any] = {
                    "OSSAccessKeyId": (None, str(pol.get("oss_access_key_id") or "")),
                    "Signature": (None, str(pol.get("signature") or "")),
                    "policy": (None, str(pol.get("policy") or "")),
                    "key": (None, obj_key),
                    "success_action_status": (None, "200"),
                }
                if pol.get("x_oss_object_acl"):
                    form_fields["x-oss-object-acl"] = (None, str(pol["x_oss_object_acl"]))
                if pol.get("x_oss_forbid_overwrite"):
                    form_fields["x-oss-forbid-overwrite"] = (None, str(pol["x_oss_forbid_overwrite"]))
                with local_file.open("rb") as fh:
                    form_fields["file"] = (ascii_name, fh, mime_t)
                    up_r = requests.post(up_host, files=form_fields, timeout=(15.0, 240.0))
                try:
                    if up_r.status_code >= 400:
                        raise RuntimeError(f"百炼临时 OSS 上传失败 ({up_r.status_code})：{up_r.text[:180]}")
                finally:
                    up_r.close()
                return f"oss://{obj_key}", True

            if on_progress:
                on_progress({"progress": 34, "phase": f"正在上传跳舞原视频与人物图至百炼临时通道（{model_name}）…"})
            ds_img_u, img_oss = _stage_dashscope_oss(per_img, img_uri, "dancer_ref")
            ds_vid_u, vid_oss = _stage_dashscope_oss(ref_vid, vid_uri, "dance_motion")
            ds_scene_u = ""
            scene_oss = False
            if scene_image_path and Path(scene_image_path).is_file():
                ds_scene_u, scene_oss = _stage_dashscope_oss(Path(scene_image_path), scene_uri, "scene_bg")

            endpoint = (
                base
                if "/services/aigc/" in base
                else f"{origin}/api/v1/services/aigc/image2video/video-synthesis"
            )
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "X-DashScope-Async": "enable",
            }
            if img_oss or vid_oss or scene_oss:
                headers["X-DashScope-OssResourceResolve"] = "enable"
            inp_obj: dict[str, Any] = {"image_url": ds_img_u, "video_url": ds_vid_u}
            if ds_scene_u:
                inp_obj["background_image_url"] = ds_scene_u
            if prompt:
                inp_obj["prompt"] = str(prompt)[:600]
            payload_ds = {
                "model": model_name,
                "input": inp_obj,
                "parameters": {"mode": "wan-std"},
            }
            cr = _send_http("POST", endpoint, headers=headers, json=payload_ds, timeout=(15.0, 120.0))
            try:
                cr.raise_for_status()
                resp_obj = cr.json()
            finally:
                cr.close()
            out_block = resp_obj.get("output") or {}
            task_id = str(out_block.get("task_id") or resp_obj.get("id") or "").strip()
            direct_u = (out_block.get("results") or {}).get("video_url") or out_block.get("video_url")
            if isinstance(direct_u, str) and direct_u.startswith("http"):
                self._download_video_stream(direct_u, dst_p)
            else:
                if not task_id:
                    raise RuntimeError(f"百炼 Wan2.2 动作复刻未返回 task_id：{resp_obj}")
                task_url = f"{origin}/api/v1/tasks/{task_id}"
                deadline = time.monotonic() + 900.0
                dl_u = ""
                while time.monotonic() < deadline:
                    time.sleep(3.0)
                    pr = _send_http("GET", task_url, headers={"Authorization": f"Bearer {api_key}"}, timeout=(10.0, 30.0))
                    try:
                        pr.raise_for_status()
                        p_obj = pr.json()
                    finally:
                        pr.close()
                    p_out = p_obj.get("output") or {}
                    st_up = str(p_out.get("task_status") or p_obj.get("status") or "").upper()
                    if on_progress:
                        on_progress({"progress": 62, "phase": f"百炼 {model_name} 正在逐帧骨骼驱动生成中（{st_up or 'RUNNING'}）…"})
                    if st_up in {"SUCCEEDED", "COMPLETED", "SUCCESS"}:
                        dl_u = (p_out.get("results") or {}).get("video_url") or p_out.get("video_url") or ""
                        break
                    if st_up in {"FAILED", "CANCELED", "CANCELLED", "UNKNOWN"}:
                        raise RuntimeError(f"百炼动作复刻失败：{p_out.get('message') or p_out.get('code') or st_up}")
                if not dl_u.startswith("http"):
                    raise RuntimeError("百炼动作复刻超时或未返回有效视频链接")
                self._download_video_stream(dl_u, dst_p)

        # Protocol B: Fal.ai Queue (`queue.fal.run/...`)
        elif "fal.run" in host_low:
            auth_val = api_key if api_key.lower().startswith(("key ", "bearer ")) else f"Key {api_key}"
            headers_f = {"Authorization": auth_val, "Content-Type": "application/json"}
            body_f: dict[str, Any] = {"image_url": img_uri, "video_url": vid_uri}
            if prompt:
                body_f["prompt"] = str(prompt)[:600]
            if scene_uri:
                body_f["background_url"] = scene_uri
            cr = _send_http("POST", base, headers=headers_f, json=body_f, timeout=(15.0, 120.0))
            try:
                cr.raise_for_status()
                job = cr.json()
            finally:
                cr.close()
            direct_v = (job.get("video") or {}).get("url") if isinstance(job.get("video"), dict) else job.get("video_url")
            if isinstance(direct_v, str) and direct_v.startswith("http"):
                self._download_video_stream(direct_v, dst_p)
            else:
                st_url = str(job.get("status_url") or "")
                res_url = str(job.get("response_url") or "")
                deadline = time.monotonic() + 900.0
                while st_url and time.monotonic() < deadline:
                    time.sleep(3.0)
                    sr = _send_http("GET", st_url, headers={"Authorization": auth_val}, timeout=(10.0, 30.0))
                    try:
                        sr.raise_for_status()
                        st_obj = sr.json()
                    finally:
                        sr.close()
                    st_code = str(st_obj.get("status") or "").upper()
                    if st_code == "COMPLETED":
                        break
                    if st_code in {"FAILED", "ERROR", "CANCELLED"}:
                        raise RuntimeError(f"Fal.ai 动作复刻失败：{st_obj}")
                rr = _send_http("GET", res_url, headers={"Authorization": auth_val}, timeout=(10.0, 60.0))
                try:
                    rr.raise_for_status()
                    res_obj = rr.json()
                finally:
                    rr.close()
                dl_u = ((res_obj.get("video") or {}).get("url") if isinstance(res_obj.get("video"), dict) else None) or res_obj.get("video_url") or res_obj.get("url")
                if not isinstance(dl_u, str) or not dl_u.startswith("http"):
                    raise RuntimeError("Fal.ai 动作复刻未返回有效下载链接")
                self._download_video_stream(dl_u, dst_p)

        # Protocol C: Generic REST Video-Motion Gateway
        else:
            headers_g = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
            endpoint = base if base.lower().endswith(("/motion", "/animate", "/generations", "/predictions", "/video-synthesis")) else f"{base}/videos/motion"
            payload_g: dict[str, Any] = {
                "model": model_name,
                "image_url": img_uri,
                "video_url": vid_uri,
                "prompt": str(prompt or "严格复刻参考视频的人物舞蹈肢体动作与节奏，保持人物面部与服装一致。"),
            }
            if scene_uri:
                payload_g["background_url"] = scene_uri
            cr = _send_http("POST", endpoint, headers=headers_g, json=payload_g, timeout=(15.0, 240.0))
            try:
                cr.raise_for_status()
                ct = str((cr.headers or {}).get("Content-Type") or "").lower()
                if "video/" in ct or "octet-stream" in ct:
                    dst_p.write_bytes(cr.content)
                    info_b = probe_media(dst_p)
                    return {"ok": True, "channel": "external_motion_api", "profile_id": prof["id"], "video_path": str(dst_p), "duration": info_b.get("duration", 0.0)}
                job = cr.json()
            finally:
                cr.close()
            dl_u = job.get("download_url") or job.get("video_url") or job.get("output_url") or job.get("url")
            if not dl_u and isinstance(job.get("data"), list) and job["data"]:
                dl_u = job["data"][0].get("url") or job["data"][0].get("download_url")
            if not dl_u and job.get("id"):
                jid = str(job["id"])
                poll_base = endpoint.rsplit("/", 1)[0]
                deadline = time.monotonic() + 900.0
                while time.monotonic() < deadline:
                    st_low = str(job.get("status") or "").lower()
                    if st_low in {"completed", "succeeded", "done", "success"}:
                        dl_u = job.get("download_url") or job.get("video_url") or job.get("url") or f"{poll_base}/{jid}/content"
                        break
                    if st_low in TERMINAL_FAILURE_STATUSES:
                        raise RuntimeError(f"外接动作驱动任务失败：{job.get('error') or st_low}")
                    time.sleep(2.5)
                    pr = _send_http("GET", f"{poll_base}/{jid}", headers={"Authorization": f"Bearer {api_key}"}, timeout=(10.0, 30.0))
                    try:
                        pr.raise_for_status()
                        job = pr.json()
                    finally:
                        pr.close()
            if not isinstance(dl_u, str) or not dl_u.startswith("http"):
                raise RuntimeError("外接动作驱动接口未返回有效视频流或下载 URL")
            dl_hdrs = {"Authorization": f"Bearer {api_key}"} if _is_same_host(endpoint, dl_u) else None
            self._download_video_stream(dl_u, dst_p, headers=dl_hdrs)

        info_out = probe_media(dst_p)
        return {
            "ok": True,
            "channel": "external_motion_api",
            "profile_id": prof["id"],
            "video_path": str(dst_p),
            "duration": float(info_out.get("duration") or 0.0),
        }
