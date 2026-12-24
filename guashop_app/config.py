"""Core constants, atomic JSON Store, Windows DPAPI credential vault, and task/product defaults."""
from __future__ import annotations

import base64
import copy
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUTPUTS = ROOT / "outputs"
ASSETS = ROOT / "assets"
REPORTS = ROOT / "reports"

APP_ID = "guashop"
APP_NAME = "瓜瓜带货大师"
APP_CREDIT = "By微信：Jack775555"
APP_VERSION = "1.0.0"
MCP_HOST = "127.0.0.1"
MCP_PORT = 18790

# Optional peer local voice/model runtime directory (only active when explicitly set via env var)
_ENV_PEER_ROOT = os.environ.get("GUAGUA_PEER_ROOT", "").strip()
GUAGUA_PEER_ROOT = Path(_ENV_PEER_ROOT) if _ENV_PEER_ROOT else (ROOT / "_optional_peer_runtime")

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mts"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}

ASPECTS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "3:4": (1080, 1440),
    "4:3": (1440, 1080),
    "1:1": (1080, 1080),
}

SIX_SLOTS: tuple[tuple[str, str, float], ...] = (
    ("hook", "01 开头钩子", 0.12),
    ("pain", "02 痛点放大", 0.13),
    ("doubt", "03 反面质疑", 0.12),
    ("solution", "04 方案演示", 0.40),
    ("proof", "05 信任背书", 0.13),
    ("cta", "06 结尾CTA", 0.10),
)
SLOT_IDS = tuple(s[0] for s in SIX_SLOTS)
SLOT_LABELS = {s[0]: s[1] for s in SIX_SLOTS}

DEFAULT_CTA_KEYWORDS = (
    "左下角,小黄车,购物车,购物袋,下方链接,点链接,去拍,下单,"
    "带一套,带两双,带两件,带回去,带回家,拍一发,趁活动,赶紧冲,立减"
)

SUBTITLE_PRESETS: dict[str, dict[str, Any]] = {
    "ecom_yellow": dict(
        id="ecom_yellow", name="黄字黑边种草体（默认）", category="高转化种草",
        font="Microsoft YaHei", size=54, color="#FFE63B", outline="#111111", outline_width=4.2,
        bold=True, y=0.72, highlight_enabled=True, highlight_color="#FF3B30", highlight_scale=1.24,
        bg_opacity=0.0, bg_color="#000000", sample="三档速热 · 领券立减30元",
    ),
    "huangyou_pop": dict(
        id="huangyou_pop", name="庆科黄油爆款综艺体", category="高转化种草",
        font="ZCOOL QingKe HuangYou", size=56, color="#FFF04D", outline="#141414", outline_width=4.5,
        bold=True, y=0.72, highlight_enabled=True, highlight_color="#FF2D55", highlight_scale=1.24,
        bg_opacity=0.0, bg_color="#000000", sample="零下10度骑车也不冻手",
    ),
    "neon_green_punch": dict(
        id="neon_green_punch", name="荧光绿黑边破圈种草体", category="高转化种草",
        font="Source Han Sans SC", size=54, color="#4ADE80", outline="#090D16", outline_width=4.4,
        bold=True, y=0.72, highlight_enabled=True, highlight_color="#FACC15", highlight_scale=1.24,
        bg_opacity=0.0, bg_color="#000000", sample="实测5秒速热 · 出门不冻手",
    ),
    "ecom_white": dict(
        id="ecom_white", name="清透白字细黑边（原生分享）", category="极简高净值",
        font="Source Han Sans SC", size=50, color="#FFFFFF", outline="#18181B", outline_width=3.6,
        bold=True, y=0.73, highlight_enabled=True, highlight_color="#FACC15", highlight_scale=1.22,
        bg_opacity=0.0, bg_color="#000000", sample="连续用3周依然稳稳当当",
    ),
    "promo_red_tag": dict(
        id="promo_red_tag", name="红底金字大促签", category="大促促销签",
        font="Microsoft YaHei", size=52, color="#FFF3B0", outline="#7F1D1D", outline_width=1.8,
        bold=True, y=0.72, highlight_enabled=True, highlight_color="#FFFFFF", highlight_scale=1.22,
        bg_opacity=0.86, bg_color="#B91C1C", sample="拍1发2 · 趁活动带回家",
    ),
    "yellow_box_black": dict(
        id="yellow_box_black", name="明黄底框黑字（醒目促销）", category="大促促销签",
        font="ZCOOL QingKe HuangYou", size=52, color="#111827", outline="#FFFFFF", outline_width=0.0,
        bold=True, y=0.72, highlight_enabled=True, highlight_color="#DC2626", highlight_scale=1.22,
        bg_opacity=0.92, bg_color="#FACC15", sample="触屏免摘 · 5秒整片速热",
    ),
    "black_gold_vip": dict(
        id="black_gold_vip", name="黑金奢品高客单背书签", category="极简高净值",
        font="Source Han Sans SC", size=50, color="#FDE68A", outline="#000000", outline_width=1.2,
        bold=True, y=0.73, highlight_enabled=True, highlight_color="#FB923C", highlight_scale=1.22,
        bg_opacity=0.82, bg_color="#0F172A", sample="严选品质 · 领券立减30元",
    ),
    "dark_glass": dict(
        id="dark_glass", name="深色磨砂白字（稳重清晰）", category="极简高净值",
        font="Source Han Sans SC", size=50, color="#FFFFFF", outline="#000000", outline_width=1.4,
        bold=True, y=0.73, highlight_enabled=True, highlight_color="#38BDF8", highlight_scale=1.22,
        bg_opacity=0.74, bg_color="#111827", sample="高密耐磨内胆 · 细节拉满",
    ),
    "wenkai_story": dict(
        id="wenkai_story", name="霞鹜文楷温润种草体", category="极简高净值",
        font="LXGW WenKai", size=54, color="#FEFCE8", outline="#1C1917", outline_width=3.6,
        bold=True, y=0.73, highlight_enabled=True, highlight_color="#FB923C", highlight_scale=1.22,
        bg_opacity=0.0, bg_color="#000000", sample="每天通勤戴它 · 暖手省心",
    ),
    "cyan_tech": dict(
        id="cyan_tech", name="数码冰蓝极客测评体", category="数码测评",
        font="Source Han Sans SC", size=50, color="#ECFEFF", outline="#0E7490", outline_width=3.8,
        bold=True, y=0.73, highlight_enabled=True, highlight_color="#FDE047", highlight_scale=1.24,
        bg_opacity=0.0, bg_color="#000000", sample="5000毫安 · 实测60℃恒温",
    ),
}

TITLE_STYLE_PRESETS: dict[str, dict[str, Any]] = {
    "bold_pain_gold": dict(
        id="bold_pain_gold", name="上白下黄爆款双行（默认）", category="高转化种草",
        font="ZCOOL QingKe HuangYou",
        line1=dict(size=64, color="#FFFFFF", outline="#111111", outline_width=5.0, y=0.095, bold=True, sample="冬天骑车手冻僵？"),
        line2=dict(size=68, color="#FFE63B", outline="#111111", outline_width=5.2, y=0.150, bold=True, sample="三档速热防风手套"),
        line3=dict(size=50, color="#FFF1F2", outline="#9F1239", outline_width=2.0, y=0.204, bold=True, bg="#E11D48", bg_opacity=0.92, sample="触屏免摘 · 到手超值"),
    ),
    "variety_3d_pop": dict(
        id="variety_3d_pop", name="橙黄综艺高点击种草头", category="高转化种草",
        font="ZCOOL QingKe HuangYou",
        line1=dict(size=62, color="#FEF08A", outline="#18181B", outline_width=5.0, y=0.095, bold=True, sample="怕冷星人通勤救星！"),
        line2=dict(size=66, color="#FFFFFF", outline="#C2410C", outline_width=5.2, y=0.150, bold=True, sample="五指速热 · 锁温不冻手"),
        line3=dict(size=48, color="#18181B", outline="#FFFFFF", outline_width=0.0, y=0.204, bold=True, bg="#FACC15", bg_opacity=0.94, sample="工厂直供 · 闭眼入"),
    ),
    "red_banner_shock": dict(
        id="red_banner_shock", name="红底白字痛点暴击", category="大促促销签",
        font="Source Han Sans SC",
        line1=dict(size=58, color="#FFFFFF", outline="#991B1B", outline_width=2.0, y=0.095, bold=True, bg="#DC2626", bg_opacity=0.92, sample="别再盲买普通款交学费"),
        line2=dict(size=64, color="#FACC15", outline="#111111", outline_width=4.8, y=0.152, bold=True, sample="防泼水+五指整片速热"),
        line3=dict(size=50, color="#FFFFFF", outline="#111111", outline_width=3.8, y=0.204, bold=True, sample="趁活动拍一发二"),
    ),
    "black_yellow_alert": dict(
        id="black_yellow_alert", name="黑黄警戒避坑实测头", category="大促促销签",
        font="Source Han Sans SC",
        line1=dict(size=58, color="#FACC15", outline="#000000", outline_width=1.5, y=0.095, bold=True, bg="#111827", bg_opacity=0.92, sample="买前必看 · 真实横评"),
        line2=dict(size=64, color="#FFFFFF", outline="#111827", outline_width=4.8, y=0.152, bold=True, sample="三档数显 · 握把防滑"),
        line3=dict(size=48, color="#FEF08A", outline="#111827", outline_width=3.6, y=0.202, bold=True, sample="同价位真的没对手"),
    ),
    "yellow_tag_kuaile": dict(
        id="yellow_tag_kuaile", name="明黄招牌快乐种草头", category="大促促销签",
        font="ZCOOL KuaiLe",
        line1=dict(size=60, color="#111827", outline="#FFFFFF", outline_width=0.0, y=0.095, bold=True, bg="#FACC15", bg_opacity=0.94, sample="宝妈通勤必入好物"),
        line2=dict(size=62, color="#FFFFFF", outline="#111827", outline_width=4.6, y=0.152, bold=True, sample="一戴即暖 · 防滑抓把稳"),
        line3=dict(size=48, color="#FDE047", outline="#111827", outline_width=3.6, y=0.202, bold=True, sample="左下角小黄车立抢"),
    ),
    "clean_minimal": dict(
        id="clean_minimal", name="极简高净值品质头", category="极简高净值",
        font="LXGW WenKai",
        line1=dict(size=58, color="#FFFFFF", outline="#1F2937", outline_width=3.4, y=0.100, bold=True, sample="真正耐用的随身细节"),
        line2=dict(size=54, color="#FEF08A", outline="#1F2937", outline_width=3.2, y=0.152, bold=True, sample="高密锁温 · 柔软亲肤"),
        line3=dict(size=46, color="#E5E7EB", outline="#1F2937", outline_width=2.6, y=0.198, bold=True, sample="自用实测推荐"),
    ),
    "brush_guochao": dict(
        id="brush_guochao", name="国潮书法大气背书头", category="极简高净值",
        font="Ma Shan Zheng",
        line1=dict(size=66, color="#FFFBEB", outline="#451A03", outline_width=4.6, y=0.095, bold=True, sample="匠心严选 · 真材实料"),
        line2=dict(size=60, color="#FBBF24", outline="#1C1917", outline_width=4.4, y=0.152, bold=True, sample="经得起反复实测考验"),
        line3=dict(size=48, color="#FFFFFF", outline="#1C1917", outline_width=3.4, y=0.202, bold=True, sample="老客口碑复购款"),
    ),
    "tech_cyan_header": dict(
        id="tech_cyan_header", name="硬核数码测评双行头", category="数码测评",
        font="Source Han Sans SC",
        line1=dict(size=58, color="#67E8F9", outline="#083344", outline_width=4.5, y=0.095, bold=True, sample="硬核横评 · 数据说话"),
        line2=dict(size=64, color="#FFFFFF", outline="#0F172A", outline_width=4.8, y=0.150, bold=True, sample="三档恒温 · 秒速响应"),
        line3=dict(size=48, color="#FDE047", outline="#0F172A", outline_width=3.4, y=0.200, bold=True, sample="高性价比闭眼入"),
    ),
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_json(path: Path, payload: Any) -> None:
    """Crash-safe UTF-8 JSON write with Windows file-lock retry backoff."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    raw = json.dumps(payload, ensure_ascii=False, indent=2)
    tmp.write_text(raw, encoding="utf-8")
    last_err: Exception | None = None
    for delay in (0.0, 0.03, 0.08, 0.18, 0.35):
        if delay:
            time.sleep(delay)
        try:
            os.replace(str(tmp), str(target))
            return
        except OSError as exc:
            last_err = exc
    try:
        if tmp.exists():
            tmp.unlink()
    except OSError:
        pass
    if last_err is not None:
        raise last_err


# ==================== Windows DPAPI Secret Vault ====================
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_protect(raw: bytes) -> str:
    if os.name != "nt":
        return "b64:" + base64.b64encode(raw).decode("ascii")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), "guashop", None, None, None, 0, ctypes.byref(out_blob)):
        return "b64:" + base64.b64encode(raw).decode("ascii")
    try:
        enc = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return "dpapi:" + base64.b64encode(enc).decode("ascii")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(token: str) -> bytes:
    if token.startswith("b64:"):
        return base64.b64decode(token[4:])
    if not token.startswith("dpapi:") or os.name != "nt":
        return b""
    raw = base64.b64decode(token[6:])
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        return b""
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


_VAULT_LOCK = threading.RLock()


def vault_secret(key: str, value: str | None = None, *, data_dir: Path | None = None) -> str:
    """Read (`value=None`) or write/clear (`value=...`) an encrypted secret in `secrets.vault.json`."""
    vpath = (Path(data_dir) if data_dir else DATA) / "secrets.vault.json"
    with _VAULT_LOCK:
        data: dict[str, str] = {}
        if vpath.is_file():
            try:
                loaded = json.loads(vpath.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                data = {}
        if value is None:
            tok = data.get(key, "")
            if not tok:
                return ""
            try:
                return _dpapi_unprotect(tok).decode("utf-8")
            except Exception:
                return ""
        clean = str(value).strip()
        if not clean:
            data.pop(key, None)
        else:
            data[key] = _dpapi_protect(clean.encode("utf-8"))
        atomic_json(vpath, data)
        return clean


def default_workspace_settings() -> dict[str, Any]:
    """Default global production & packaging configuration for 瓜瓜带货大师."""
    return {
        "active_mode": "clone",  # clone | radar_uncut | uncut_fission | shop_monitor | library
        "aspect": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "fit": "cover",  # cover | blur | contain
        "auto_crop_black_bars": True,
        "quality_enhance": True,
        "hdr_to_sdr": True,
        "output_dir": str(OUTPUTS / "成片导出"),
        "draft_output_dir": str(OUTPUTS / "剪映草稿"),
        "prefix": "带货成片",
        "batch_count": 1,
        "start_number": 1,
        "resume_skip_existing": True,
        # Remix & Source Clean
        "remix_submode": "formula_6",  # formula_6 | keep_intro_xy | folder_batch
        "keep_source_video": "",
        "keep_start_sec": 0.0,
        "keep_end_sec": 5.0,
        "keep_intro_audio": True,
        "horse_race_3s": False,
        "horse_race_count": 3,
        "folder_batch_dir": "",
        "folder_per_video_count": 2,
        "antidup_intro": True,
        "antidup_body": True,
        "old_title_blur": False,
        "old_title_height_pct": 28,
        "old_subtitle_mask": {
            "enabled": False,
            "x": 0.08,
            "y": 0.72,
            "w": 0.84,
            "h": 0.14,
            "feather": 12,
            "opacity": 0.92,
            "only_on_source": True,
            "start_sec": 0.0,
            "end_sec": 9999.0,
        },
        "watermark_remover": {
            "enabled": False,
            "text": "",
            "reuse_cache": True,
        },
        # Video Illustration (视频插画)
        "illustration_source_video": "",
        "illustration_keep_intro_sec": 5.0,
        "illustration_ratio_pct": 75,
        "illustration_style": "fullscreen",  # fullscreen | pip_card
        "illustration_replace_intro": False,
        "illustration_custom_intro": "",
        # Video Story (视频图文)
        "story_intro_video": "",
        "story_images": [],
        "story_ken_burns": True,
        # Voice & ASR (04 旁白与克隆配音)
        "speech_provider": "auto_qwen_or_edge",  # auto_qwen_or_edge | qwen_local | edge | minimax | volcengine | aliyun | cosyvoice | gptsovits | import_audio
        "voice_id": "zh-CN-XiaoxiaoNeural",
        "tts_rate_pct": 15,  # +15% crisp e-commerce pace
        "trim_breath_pauses": True,
        "max_pause_ms": 140,
        "intro_volume_pct": 100,
        "narration_volume_pct": 105,
        "bgm_volume_pct": 30,
        "duck_bgm": True,
        "asr_model": "base",
        "hotwords": "",
        # Subtitles & Highlights (05 字幕样式与划重点)
        "subtitle_enabled": True,
        "intro_subtitle_enabled": True,
        "body_subtitle_enabled": True,
        "subtitle_preset": "ecom_yellow",
        "subtitle_random_preset": False,
        "subtitle_font": "Microsoft YaHei",
        "subtitle_size": 54,
        "subtitle_color": "",
        "subtitle_outline_color": "",
        "subtitle_outline_width": 0.0,
        "subtitle_bg_color": "",
        "subtitle_bg_opacity": -1.0,
        "subtitle_highlight_color": "",
        "subtitle_y_pct": 79,
        "subtitle_max_chars": 13,
        "auto_highlight_keywords": True,
        "custom_highlight_words": "",
        # Top Titles, Layout, Cover, BGM, Cart Arrow & Watermark (06)
        "titles_enabled": False,
        "title_preset": "bold_pain_gold",
        "title_random_preset": False,
        "title_font": "ZCOOL QingKe HuangYou",
        "title_scope": "all",  # all | after_intro
        "titles": ["", "", ""],
        "title_variants": [],
        "text_layout": {
            "letter_spacing": 1.0,
            "line_gap": 0.055,
            "side_margin": 0.08,
            "center_x": 0.50,
            "top_y": 0.095,
            "subtitle_y": 0.79,
        },
        "no_frame_dup": True,
        "auto_split_long": True,
        "preview_res": "540p",
        "embed_first_frame_cover": True,
        "export_cover_3x4": False,
        "cover_title": "",
        "bgm_enabled": True,
        "bgm_path": "",
        "bgm_lock_single": True,
        "bgm_start_sec": 0.0,
        "bgm_after_pain_hook": True,
        "sfx_enabled": True,
        "sfx_preset": "full_4layer",  # full_4layer | asmr_focus | rhythm_punch
        "sfx_volume_pct": 90,
        "visual_ecom_grade": True,
        "selling_badges_enabled": True,
        "ecom_pace_pct": 100,
        "cart_arrow": {
            "enabled": True,
            "style": "red_3d_arrow",  # red_3d_arrow | gold_finger | pill_soft | double_arrow
            "keywords": DEFAULT_CTA_KEYWORDS,
            "x": 0.06,
            "y": 0.90,
            "lead_sec": 0.15,
            "duration_sec": 2.6,
            "cooldown_sec": 4.5,
        },
        "floating_watermark": {
            "enabled": True,
            "text": "正品严选",
            "mode": "random_drift",  # random_drift | fixed_top_right | fixed_top_left
            "opacity": 0.42,
            "size": 28,
        },
        # Clone Studio Defaults
        "clone": {
            "submode": "video_clone",  # video_clone | script_direct
            "script_genre": "seed_6step",  # seed_6step | drama_soft
            "strength": "high",  # high | medium | low
            "person_mode": "keep",  # keep | ai_new | upload
            "person_prompt": "28岁干练亲切的年轻带货博主，自然生活感穿搭",
            "person_image": "",
            "scene_mode": "keep",  # keep | ai_new | upload
            "scene_prompt": "明亮通透的真实居家与日常户外场景",
            "scene_image": "",
            "duration_mode": "follow",  # follow | plus_5 | plus_10 | custom
            "custom_duration_sec": 30,
            "fission_count": 1,
            "pause_on_storyboard": True,
            "auto_ingest_clean_shots": True,
            "voice_mode": "h3_native_plus_tts",  # h3_native_plus_tts | full_tts_unified
            "video_quality": "768p",  # Default 768p fast path (~3.5m); optional 1080p upscale below
            "auto_15grid_1to1": True,  # Zero-agent automatic 15-grid lock-face/lock-scene 1:1 pipeline
            "upscale_enabled": False,  # Checkbox: super-resolve 768p video to 1080p before vector ASS subtitles
            "upscale_mode": "local_cas",  # local_cas (¥0 GPU Lanczos+CAS) | external_api (cloud SR API)
            "upscale_profile_id": "",
            "dance_motion_channel": "grid_beat",  # grid_beat (Doubao/WeNew dense dance grid + original music) | external_motion_api
            "motion_profile_id": "",
            "dance_keep_music": True,
            "vision_profile_id": "",
            "rewrite_profile_id": "",
            "image_engine": "codex_cli",  # codex_cli | cloud_image
            "video_profile_id": "",
            "text_profile_id": "",
            "image_profile_id": "",
            "strip_quotes": True,
        },
        "timeline_cuts": [],  # list of [start_sec, end_sec] trimmed out
        "narration_text": "",
        "narration_batch_items": [],
        "last_clone_v2_run_id": "",
        "resume_stage2_run_id": "",
    }


class Store:
    """Thread-safe atomic JSON state repository rooted at `data_dir`."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else DATA
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def path_of(self, name: str) -> Path:
        clean = re.sub(r"[^A-Za-z0-9._\-]", "_", str(name).strip())
        return self.root / f"{clean}.json"

    def read(self, name: str, default: Any = None) -> Any:
        p = self.path_of(name)
        with self.lock:
            if not p.is_file():
                return copy.deepcopy(default)
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                return copy.deepcopy(default)

    def write(self, name: str, data: Any) -> Any:
        p = self.path_of(name)
        with self.lock:
            atomic_json(p, data)
        return data

    def secret(self, key: str, value: str | None = None) -> str:
        return vault_secret(key, value, data_dir=self.root)
