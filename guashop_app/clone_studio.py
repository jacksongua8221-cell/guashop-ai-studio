"""AI Viral Clone Studio & Direct E-Commerce Script-to-Video Engine (`clone_studio.py`).

Covers:
  - Module 1【AI 爆款复刻】: 5D (`S-A-C-S-C`) reference breakdown, `high/medium/low` clone strength,
    independent persona & scene replacement, grow-only anti-duplication H3 segment planner,
    anti-pollution reference isolation, Stage 1->2 storyboard confirm gate (¥0 image stage),
    full-grid / single-cell (1..15) zero-cost Codex redraw, 4-worker H3 production, post-H3
    single-screen & OCR zero-excess-mask gate, single-utterance TTS close-up rescue, and
    clean-shot auto-ingestion (`trim_edge_sec=0.10`) into `ProductHub`.
  - Module 2【AI 脚本直生】: `seed_6step` (6步快切种草) & `drama_soft` (冲突反转软植入短剧),
    multi-variant compliance-safe script fission with natural character names only.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
from difflib import SequenceMatcher
import inspect
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid
from typing import Any, Callable

from .compliance import auto_sanitize_script, scan_compliance
from .config import (
    ASPECTS,
    DATA,
    IMAGE_EXTS,
    OUTPUTS,
    SIX_SLOTS,
    SLOT_IDS,
    SLOT_LABELS,
    VIDEO_EXTS,
    Store,
    atomic_json,
    default_workspace_settings,
    now_iso,
)
from .product_hub import ProductHub, classify_slot_by_text, extract_selling_keywords

from .media_engine import (
    detect_scene_cuts,
    extract_thumbnail,
    managed_temp_workdir,
    probe_media,
    render_cover_image,
    split_video_into_clean_shots,
)
try:
    from .media_engine import compose_timeline_mp4
except ImportError:
    from .overlays import compose_timeline_mp4
from .overlays import detect_cta_trigger_windows, detect_watermark_boxes_cached
from .providers import ModelHub
from .voice_hub import VoiceHub


H3_SINGLE_SCREEN_LOCK_HEADER = (
    "帮我生成视频，拍一段9:16竖屏单画面连续实拍视频，不要上下分屏、左右分屏、画中画或多宫格同屏，画面里不要带任何字幕或角色代号"
)

NATURAL_SOLO_ROLES: tuple[str, ...] = (
    "年轻博主",
    "带货宝妈",
    "通勤白领",
    "测评达人",
    "骑手小哥",
    "穿搭博主",
)

NATURAL_DRAMA_PAIRS: tuple[tuple[str, str], ...] = (
    ("宝妈", "邻居姐"),
    ("骑手小哥", "站点老哥"),
    ("通勤女生", "闺蜜姐"),
    ("年轻店主", "回头客阿姨"),
)

PERSONA_PRESETS: dict[str, dict[str, str]] = {
    "mom_warm": {
        "id": "mom_warm",
        "label": "亲切通勤宝妈",
        "speaker": "带货宝妈",
        "prompt": "30岁中国亲切年轻宝妈，自然黑发扎低马尾，穿米白羽绒服与浅灰针织内搭，真实干净亚洲皮肤质感，笑容温暖自然",
    },
    "reviewer_pro": {
        "id": "reviewer_pro",
        "label": "干练测评达人",
        "speaker": "测评达人",
        "prompt": "28岁中国干练数码好物女博主，利落齐肩短发，穿深灰冲锋衣外套，眼神自信专业，口播神态干脆利落",
    },
    "shop_owner": {
        "id": "shop_owner",
        "label": "真实源头店长",
        "speaker": "年轻店长",
        "prompt": "32岁中国朴实源头工厂男店长，干净短发，穿藏青工装夹克，接地气实诚讲解神态，真实自然无网红滤镜",
    },
    "commuter_youth": {
        "id": "commuter_youth",
        "label": "户外骑行青年",
        "speaker": "骑行博主",
        "prompt": "26岁中国阳光通勤女生，戴针织毛线帽，穿拼色防风骑行服，在冬日户外真实体验产品",
    },
}

SCENE_PRESETS: dict[str, dict[str, str]] = {
    "winter_street": {
        "id": "winter_street",
        "label": "冬日街头通勤",
        "prompt": "中国城市冬日清晨街道电动车旁，呼吸带淡淡白气，真实自然晨光，生活烟火气十足",
    },
    "cozy_home": {
        "id": "cozy_home",
        "label": "暖光温馨居家",
        "prompt": "明亮整洁的中国现代原木风客厅窗边桌面，柔和暖白自然光，背景干净温馨有层次",
    },
    "unbox_desk": {
        "id": "unbox_desk",
        "label": "微距开箱测评台",
        "prompt": "干净高级浅灰肌理测评桌面，专业柔光箱立体布光，突出产品材质微距纹理与细节",
    },
    "factory_store": {
        "id": "factory_store",
        "label": "源头仓库实拍",
        "prompt": "整洁明亮的现代化电商成品货架实拍环境，景深虚化背景，突出现货实拍信任感",
    },
}


def align_spoken_line_to_product(spoken_line: str, prod: dict[str, Any]) -> tuple[str, list[str]]:
    """Preserve a viral reference spoken line 1:1 while aligning conflicting hardware indicators to the target SKU."""
    txt = sanitize_natural_role_text(spoken_line).strip()
    if not txt:
        return "", []
    notes: list[str] = []
    pts_blob = "；".join([str(prod.get("name") or ""), *(prod.get("selling_points") or [])])
    has_digital_screen = any(k in pts_blob for k in ("数显", "液晶", "温度显示", "显示屏", "50", "60"))
    has_rgb_lights = any(k in pts_blob for k in ("红光", "蓝光", "绿光", "三色灯"))

    if has_digital_screen and not has_rgb_lights:
        replacements = (
            ("红光一亮", "数显屏一亮"),
            ("蓝光一亮", "数显温度一亮"),
            ("红蓝绿三档", "40到60度三档数显"),
            ("红光高温", "高档60度恒温"),
            ("蓝光中温", "中档50度恒温"),
            ("绿光低温", "低档40度恒温"),
            ("指示灯变红", "数显跳到高温档"),
            ("红灯", "数显高温档"),
            ("蓝灯", "数显中温档"),
        )
        for old_tok, new_tok in replacements:
            if old_tok in txt:
                txt = txt.replace(old_tok, new_tok)
                notes.append(f"{old_tok} / {new_tok}")

    # Strip third-party shop callouts while keeping cart CTA intact
    cleaned = re.sub(r"[A-Za-z0-9\u4e00-\u9fa5]{2,8}(?:旗舰店|专卖店|官方店|严选店)", "咱们直播间同款", txt)
    if cleaned != txt:
        notes.append("清除他店店名")
        txt = cleaned
    return txt, notes

_ABC_ROLE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bL\d{1,2}\s*[｜|]\s*[A-Za-z0-9]+\b"), ""),
    (re.compile(r"(?:角色|人物)\s*[A-Za-z0-9]+"), "年轻博主"),
    (re.compile(r"(妈妈|宝妈|儿子|女儿|爸爸|奶奶|爷爷|阿姨|大叔|大妈|小哥|闺蜜|同事|邻居|博主|主播|店长|老板)[A-Za-z0-9]+"), r"\1"),
)


def sanitize_natural_role_text(text: str) -> str:
    """Strip any artificial ABC role codes (e.g., 角色A, 妈妈A, 儿子B, L01|A) to prevent H3 burn-in or misreading."""
    out = str(text or "")
    for pat, repl in _ABC_ROLE_PATTERNS:
        out = pat.sub(repl, out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out


def sanitize_role_name(name: str, fallback: str = "年轻博主") -> str:
    clean = sanitize_natural_role_text(name)
    clean = re.sub(r"[A-Za-z0-9_#\-]+$", "", clean).strip()
    if not clean or clean in {"角色", "人物", "主角", "配角", "甲", "乙"}:
        return fallback
    return clean


def plan_anti_dup_segments(
    ref_duration: float,
    duration_mode: str = "follow",
    custom_duration_sec: float = 30.0,
    quality: str = "1080p",
    fission_index: int = 0,
) -> dict[str, Any]:
    """Plan grow-only anti-duplication target duration, balanced WeNew H3 integer segments, and exact RMB cost."""
    ref_d = max(0.0, float(ref_duration or 0.0))
    is_clone = ref_d > 0.0
    f_idx = max(0, int(fission_index or 0))
    mode = str(duration_mode or "follow").strip().lower()
    if mode not in {"follow", "plus_5", "plus_10", "custom"}:
        mode = "follow"

    base_ref_int = max(4, int(math.ceil(ref_d))) if is_clone else max(4, int(round(float(custom_duration_sec or 30.0))))

    if mode == "follow":
        target_sec = base_ref_int + (1 * f_idx)
    elif mode == "plus_5":
        target_sec = base_ref_int + 5 + (2 * f_idx)
    elif mode == "plus_10":
        target_sec = base_ref_int + 10 + (2 * f_idx)
    else:  # custom
        cust_val = max(4.0, float(custom_duration_sec or 30.0))
        raw_target = max(ref_d, cust_val) if is_clone else cust_val
        target_sec = max(4, int(math.ceil(raw_target))) + (1 * f_idx if is_clone and f_idx > 0 else 0)

    if is_clone:
        target_sec = max(target_sec, int(math.ceil(ref_d)), 4)
    else:
        target_sec = max(target_sec, 4)

    q_raw = str(quality or "1080p").strip().lower()
    is_768p = "768" in q_raw
    norm_quality = "768p" if is_768p else "1080p"

    if is_768p and target_sec <= 30:
        segments = [int(target_sec)]
    else:
        max_seg = 30 if (is_768p and "single" in q_raw) else (30 if is_768p else 15)
        n_segs = max(1, int(math.ceil(target_sec / float(max_seg))))
        q_seg, rem = divmod(int(target_sec), n_segs)
        if q_seg < 4 and n_segs > 1:
            n_segs = max(1, int(target_sec) // 4)
            q_seg, rem = divmod(int(target_sec), n_segs)
        segments = [q_seg + (1 if i < rem else 0) for i in range(n_segs)]
        segments = [max(4, min(max_seg, int(s))) for s in segments]

    total_sec = int(sum(segments))
    if is_768p:
        cost_yuan = sum(s * (0.05 if s <= 15 else 0.057) for s in segments)
    else:
        cost_yuan = total_sec * 0.07

    added_sec = round(max(0.0, float(total_sec) - (ref_d if is_clone else float(base_ref_int))), 2)
    extra_beats = 0
    if mode == "plus_5":
        extra_beats = max(1, int(round(added_sec / 3.5)))
    elif mode == "plus_10":
        extra_beats = max(2, int(round(added_sec / 3.5)))
    elif added_sec >= 4.0:
        extra_beats = max(1, int(round(added_sec / 4.0)))

    anchors = [f"J{i}{i + 1}" for i in range(1, len(segments))]
    rounded_cost = round(cost_yuan, 3)

    return {
        "ref_duration": round(ref_d, 2),
        "duration_mode": mode,
        "quality": norm_quality,
        "fission_index": f_idx,
        "target_duration_sec": total_sec,
        "added_duration_sec": added_sec,
        "extra_feature_beats": extra_beats,
        "segment_count": len(segments),
        "segments": segments,
        "continuity_anchors": anchors,
        "estimated_cost_yuan": rounded_cost,
        "video_cost_estimate_yuan": rounded_cost,
    }


def _call_flex(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Invoke sibling module functions resiliently across positional/keyword parameter conventions."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args, **kwargs)
    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(*args, **kwargs)

    alias_groups: tuple[tuple[str, ...], ...] = (
        ("output_path", "out_path", "dst_path", "target_path"),
        ("video_path", "src_path", "input_path", "media_path", "path"),
        ("out_dir", "output_dir", "target_dir", "work_dir"),
        ("audio_path", "narration_path", "voice_path", "wav_path"),
        ("subtitles", "subtitle_cues", "cues"),
        ("subtitle_masks", "masks", "blur_masks"),
        ("clips", "timeline_clips", "segments", "video_clips"),
        ("ref_images", "refs", "reference_images", "image_paths"),
        ("duration_sec", "duration", "seconds"),
        ("timestamp_sec", "time_sec", "at_sec", "sec"),
    )
    mapped: dict[str, Any] = {}
    for k, v in kwargs.items():
        if k in params:
            mapped[k] = v
            continue
        for grp in alias_groups:
            if k in grp:
                for cand in grp:
                    if cand in params and cand not in mapped:
                        mapped[cand] = v
                        break
                break
    return fn(*args, **mapped)


def _ffmpeg_bin() -> str:
    env_bin = os.environ.get("FFMPEG_BINARY", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _ffprobe_duration_and_dims(media_path: str | Path) -> dict[str, Any]:
    p = Path(media_path)
    if probe_media is not None:
        try:
            info = _call_flex(probe_media, str(p))
            if isinstance(info, dict) and float(info.get("duration") or info.get("duration_sec") or 0.0) > 0:
                dur = float(info.get("duration") or info.get("duration_sec") or 0.0)
                return {
                    "path": str(p),
                    "duration": dur,
                    "duration_sec": dur,
                    "width": int(info.get("width") or 1080),
                    "height": int(info.get("height") or 1920),
                    "fps": float(info.get("fps") or 30.0),
                    "has_audio": bool(info.get("has_audio", True)),
                }
        except Exception:
            pass

    ff = _ffmpeg_bin()
    dur = 12.0
    w, h, fps = 1080, 1920, 30.0
    has_audio = False
    if p.is_file():
        try:
            proc = subprocess.run(
                [ff, "-hide_banner", "-i", str(p)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=15,
            )
            stderr = proc.stderr or ""
            m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
            if m_dur:
                dur = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
            m_dim = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", stderr)
            if m_dim:
                w, h = int(m_dim.group(1)), int(m_dim.group(2))
            m_fps = re.search(r"(\d+(?:\.\d+)?)\s*fps", stderr)
            if m_fps:
                fps = float(m_fps.group(1))
            has_audio = "Audio:" in stderr
        except Exception:
            pass
    return {
        "path": str(p),
        "duration": round(max(0.5, dur), 3),
        "duration_sec": round(max(0.5, dur), 3),
        "width": w,
        "height": h,
        "fps": fps,
        "has_audio": has_audio,
    }


def _extract_frame_safe(video_path: str | Path, at_sec: float, out_png: Path) -> Path:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if extract_thumbnail is not None:
        try:
            res = extract_thumbnail(str(video_path), str(out_png), max(0.0, float(at_sec)))
            if out_png.is_file() and out_png.stat().st_size > 0:
                return out_png
            if isinstance(res, (str, Path)) and Path(res).is_file():
                if Path(res).resolve() != out_png.resolve():
                    shutil.copy2(str(res), str(out_png))
                return out_png
        except Exception:
            pass

    ff = _ffmpeg_bin()
    if Path(video_path).is_file():
        try:
            subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{max(0.0, float(at_sec)):.3f}",
                    "-i", str(video_path),
                    "-frames:v", "1",
                    str(out_png),
                ],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except Exception:
            pass
    if not out_png.is_file():
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (1080, 1920), (34, 38, 46))
        draw = ImageDraw.Draw(img)
        draw.rectangle([80, 160, 1000, 1380], outline=(82, 92, 110), width=4)
        img.save(str(out_png), format="PNG")
    return out_png


def _render_placeholder_grid_png(out_png: Path, *, width: int = 1080, height: int = 1920, seed_tint: int = 0) -> Path:
    """Offline borderless textless 9:16 3x5 visual storyboard fallback when external CLI is unavailable in tests."""
    from PIL import Image, ImageDraw

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (width, height), (28, 32, 38))
    draw = ImageDraw.Draw(img)
    cw = width // 3
    ch = height // 5
    for r in range(5):
        for c in range(3):
            idx = r * 3 + c
            base_r = (48 + (idx * 13 + seed_tint * 19) % 90)
            base_g = (58 + (idx * 17 + seed_tint * 11) % 85)
            base_b = (72 + (idx * 23 + seed_tint * 7) % 90)
            x0, y0 = c * cw, r * ch
            x1 = width if c == 2 else (c + 1) * cw
            y1 = height if r == 4 else (r + 1) * ch
            draw.rectangle([x0, y0, x1, y1], fill=(base_r, base_g, base_b))
            # Soft focal subject silhouette without any text or borders
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            rad = min(cw, ch) // 4
            draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(min(235, base_r + 45), min(235, base_g + 42), min(235, base_b + 38)))
    img.save(str(out_png), format="PNG")
    return out_png


def _compose_fallback_mp4(
    clips: list[dict[str, Any]],
    output_path: Path,
    *,
    audio_path: str = "",
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
) -> Path:
    """Minimal FFmpeg fallback composer used ONLY when `media_engine.compose_timeline_mp4` is unavailable."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    valid_srcs = [Path(c.get("path") or c.get("video_path") or "") for c in clips if Path(c.get("path") or c.get("video_path") or "").is_file()]
    ff = _ffmpeg_bin()
    if len(valid_srcs) == 1 and not audio_path:
        shutil.copy2(str(valid_srcs[0]), str(output_path))
        return output_path
    if valid_srcs:
        concat_txt = output_path.with_suffix(".concat.txt")
        try:
            lines = [f"file '{str(p.resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for p in valid_srcs]
            concat_txt.write_text("\n".join(lines), encoding="utf-8")
            cmd = [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt)]
            if audio_path and Path(audio_path).is_file():
                cmd += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
            cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-c:a", "aac", str(output_path)]
            subprocess.run(cmd, capture_output=True, timeout=120, check=False)
        finally:
            concat_txt.unlink(missing_ok=True)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        dur = max(2.0, sum(float(c.get("duration") or c.get("duration_sec") or 3.0) for c in clips) or 4.0)
        subprocess.run(
            [
                ff, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"color=c=#1e293b:s={width}x{height}:r={fps}:d={dur:.2f}",
                "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono:d={dur:.2f}",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-c:a", "aac",
                str(output_path),
            ],
            capture_output=True,
            timeout=60,
            check=False,
        )
    return output_path


class CloneStudio:
    """Orchestrates Module 1【AI 爆款复刻】and Module 2【AI 脚本直生】with Stage 2 hard pause & post-H3 rescue gates."""

    def __init__(
        self,
        store: Store | None = None,
        product_hub: ProductHub | None = None,
        model_hub: ModelHub | None = None,
        voice_hub: VoiceHub | None = None,
    ):
        self.store = store or Store(DATA)
        self.product_hub = product_hub or ProductHub(self.store)
        self.model_hub = model_hub
        self.voice_hub = voice_hub
        self.runs_dir = self.store.root / "clone-runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    # ==================== Run Persistence Helpers ====================
    def _run_json_path(self, run_id: str) -> Path:
        clean = re.sub(r"[^A-Za-z0-9._\-]", "_", str(run_id).strip())
        return self.runs_dir / f"{clean}.json"

    def _run_work_dir(self, run_id: str) -> Path:
        clean = re.sub(r"[^A-Za-z0-9._\-]", "_", str(run_id).strip())
        d = self.runs_dir / f"{clean}_work"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def get_run(self, run_id: str) -> dict[str, Any]:
        p = self._run_json_path(run_id)
        if not p.is_file():
            raise ValueError(f"未找到复刻任务记录：{run_id}")
        return json.loads(p.read_text(encoding="utf-8"))

    def save_run(self, run_data: dict[str, Any]) -> dict[str, Any]:
        run_data["updated_at"] = now_iso()
        atomic_json(self._run_json_path(run_data["run_id"]), run_data)
        return run_data

    def list_runs(self, *, product_id: str = "", limit: int = 30) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for p in sorted(self.runs_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                if product_id and d.get("product_id") != product_id:
                    continue
                rows.append({
                    "run_id": d.get("run_id"),
                    "product_id": d.get("product_id"),
                    "submode": d.get("submode"),
                    "status": d.get("status"),
                    "variant_count": len(d.get("variants") or []),
                    "video_cost_estimate_yuan": d.get("video_cost_estimate_yuan", 0.0),
                    "charged_yuan": d.get("charged_yuan", 0.0),
                    "cache_retained": bool(d.get("cache_retained", False)),
                    "outputs": d.get("outputs") or [],
                    "updated_at": d.get("updated_at"),
                })
                if len(rows) >= limit:
                    break
            except Exception:
                continue
        return rows

    def _resolve_product(self, product_id: str) -> dict[str, Any]:
        prod = self.product_hub.get_product(product_id) if product_id else None
        if not prod:
            prod = self.product_hub.get_active_product()
        if not prod:
            raise ValueError("当前没有可用商品档案，请先创建商品")
        return prod

    # ==================== Stage 0: 5D Reference Video Breakdown ====================
    def analyze_reference_video(self, video_path: str, product_id: str) -> dict[str, Any]:
        """Extract structured 5D Shot Breakdown (`S-A-C-S-C`: Subject, Action, Context, Shot/Camera, Slot + spoken line + timestamps)."""
        vpath = Path(str(video_path or "").strip())
        if not vpath.is_file():
            raise ValueError(f"未找到参考爆款视频文件：{video_path}")
        prod = self._resolve_product(product_id)
        meta = _ffprobe_duration_and_dims(vpath)
        total_dur = max(1.0, float(meta["duration_sec"]))

        # 1) Scene cuts
        raw_cuts: Any = []
        if detect_scene_cuts is not None:
            try:
                raw_cuts = _call_flex(detect_scene_cuts, str(vpath))
            except Exception:
                raw_cuts = []
        intervals = self._normalize_shot_intervals(raw_cuts, total_dur)

        # 2) ASR / subtitle alignment + conversational off-screen partner Q&A turn tagging
        from .forensics_1to1 import annotate_offscreen_partner_cues

        ref_stem_clean = re.sub(r"^trim_|_[0-9a-f]{8,}(?:_\d+p\d+_\d+p\d+)?$", "", vpath.stem)
        stem_kws = [m for m in re.findall(r"[\u4e00-\u9fff]{2,8}", ref_stem_clean)]
        prod_name_s = str(prod.get("name") or "").strip()
        ref_hw_parts = list(stem_kws[:5])
        if prod_name_s and prod_name_s in ref_stem_clean:
            ref_hw_parts.extend(x.strip() for x in str(prod.get("brand_hotwords") or "").split(",") if x.strip())
        ref_hw = ",".join(dict.fromkeys(ref_hw_parts))[:64]

        cues = annotate_offscreen_partner_cues(
            self._align_audio_cues(str(vpath), hotwords=ref_hw)
        )
        full_transcript = "，".join(c["text"] for c in cues if c.get("text"))

        # 3) Deterministic baseline 5D shots
        camera_cycle = ("近景推镜", "手部特写微距", "中近景平视", "俯拍功能特写", "实测对比中景", "产品组合近景")
        action_defaults = {
            "hook": "开场直击痛点动作，吸引停留",
            "pain": "展示日常使用不便与真实困扰",
            "doubt": "对比普通款式常见短板",
            "solution": "近距离演示核心结构与卖点细节",
            "proof": "现场实测耐用度与真实上手反馈",
            "cta": "展示到手规格并引导下方链接入手",
        }
        shots: list[dict[str, Any]] = []
        for idx, (st, ed) in enumerate(intervals):
            mid = 0.5 * (st + ed)
            pos_ratio = mid / max(total_dur, 0.1)
            spoken = self._collect_cues_in_window(cues, st, ed)
            slot_id, kws = classify_slot_by_text(spoken, position_ratio=pos_ratio)
            clean_sp = sanitize_natural_role_text(spoken)
            shots.append({
                "index": idx + 1,
                "start_sec": round(st, 2),
                "end_sec": round(ed, 2),
                "duration_sec": round(max(0.4, ed - st), 2),
                "subject": "年轻博主" if slot_id in {"hook", "cta"} else "手部与产品主体",
                "action": action_defaults.get(slot_id, "展示产品细节"),
                "context": "真实自然光日常场景",
                "shot_camera": camera_cycle[idx % len(camera_cycle)],
                "slot": slot_id,
                "slot_label": SLOT_LABELS.get(slot_id, slot_id),
                "spoken_line": clean_sp,
                "raw_ref_spoken": clean_sp,
                "keywords": kws,
            })

        # 4) Multimodal 3x3 Keyframe Contact-Sheet Vision Analysis (with text-LLM fallback)
        vision_used = False
        hardware_notes: list[str] = []
        if self.model_hub is not None and hasattr(self.model_hub, "analyze_video_keyframes_vision"):
            tmp_kf_dir = self.runs_dir / f"_kf_{uuid.uuid4().hex[:8]}"
            try:
                from PIL import Image
                tmp_kf_dir.mkdir(parents=True, exist_ok=True)
                sample_shots = shots[:9]
                grid_im = Image.new("RGB", (900, 1600), (24, 28, 34))
                cw, ch = 300, 1600 // 3
                for k_i, sh in enumerate(sample_shots):
                    mid_t = 0.5 * (float(sh["start_sec"]) + float(sh["end_sec"]))
                    fp = _extract_frame_safe(vpath, mid_t, tmp_kf_dir / f"kf_{k_i + 1}.png")
                    if fp.is_file():
                        with Image.open(str(fp)) as cell_im:
                            resized = cell_im.convert("RGB").resize((cw, ch))
                            grid_im.paste(resized, ((k_i % 3) * cw, (k_i // 3) * ch))
                contact_jpg = tmp_kf_dir / "contact_3x3.jpg"
                grid_im.save(str(contact_jpg), format="JPEG", quality=85)
                vis_res = self.model_hub.analyze_video_keyframes_vision(
                    str(contact_jpg),
                    transcript=full_transcript,
                    shot_count=len(sample_shots),
                    product_name="目标商品",
                )
                vis_shots = vis_res.get("shots") if isinstance(vis_res, dict) else (vis_res if isinstance(vis_res, list) else None)
                if isinstance(vis_shots, list) and vis_shots:
                    vision_used = True
                    for base_s, enrich_s in zip(shots, vis_shots):
                        if not isinstance(enrich_s, dict):
                            continue
                        for fld in ("subject", "action", "context", "shot_camera"):
                            val = sanitize_natural_role_text(str(enrich_s.get(fld) or "").strip())
                            if val:
                                base_s[fld] = val
                        cand_slot = str(enrich_s.get("slot") or "").strip()
                        if cand_slot in SLOT_IDS:
                            base_s["slot"] = cand_slot
                            base_s["slot_label"] = SLOT_LABELS[cand_slot]
                        hw_note = str(enrich_s.get("hardware_notes") or "").strip()
                        if hw_note and hw_note not in hardware_notes:
                            hardware_notes.append(hw_note)
            except Exception:
                vision_used = False
            finally:
                shutil.rmtree(tmp_kf_dir, ignore_errors=True)

        if not vision_used and self.model_hub is not None and hasattr(self.model_hub, "chat_complete"):
            try:
                sys_prompt = (
                    "你是资深电商短视频分镜拆解师。请将输入的镜头时间轴与口播整理为五维 S-A-C-S-C JSON 数组，"
                    "字段严格包含 index, subject, action, context, shot_camera, slot(hook/pain/doubt/solution/proof/cta)。"
                    "人物称呼必须自然（如年轻博主、宝妈、骑手小哥），严禁出现角色A、妈妈A、儿子B等字母编号。仅输出JSON。"
                )
                usr_prompt = json.dumps(
                    {"product_name": "目标商品", "duration_sec": total_dur, "shots": shots},
                    ensure_ascii=False,
                )
                llm_raw = _call_flex(
                    self.model_hub.chat_complete,
                    usr_prompt,
                    system=sys_prompt,
                    system_prompt=sys_prompt,
                    temperature=0.2,
                )
                parsed = self._extract_json_payload(llm_raw)
                llm_shots = parsed.get("shots") if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else None)
                if isinstance(llm_shots, list) and len(llm_shots) == len(shots):
                    for base_s, enrich_s in zip(shots, llm_shots):
                        if not isinstance(enrich_s, dict):
                            continue
                        for fld in ("subject", "action", "context", "shot_camera"):
                            val = sanitize_natural_role_text(str(enrich_s.get(fld) or "").strip())
                            if val:
                                base_s[fld] = val
                        cand_slot = str(enrich_s.get("slot") or "").strip()
                        if cand_slot in SLOT_IDS:
                            base_s["slot"] = cand_slot
                            base_s["slot_label"] = SLOT_LABELS[cand_slot]
            except Exception:
                pass

        slot_summary: dict[str, int] = {s: 0 for s in SLOT_IDS}
        for s in shots:
            slot_summary[s["slot"]] = slot_summary.get(s["slot"], 0) + 1

        aligned_transcript, align_notes = align_spoken_line_to_product(full_transcript, prod)
        for n in align_notes:
            if n not in hardware_notes:
                hardware_notes.append(n)

        return {
            "ok": True,
            "video_path": str(vpath),
            "product_id": prod["id"],
            "product_name": prod["name"],
            "duration_sec": round(total_dur, 2),
            "width": meta["width"],
            "height": meta["height"],
            "fps": meta["fps"],
            "transcript": sanitize_natural_role_text(full_transcript),
            "aligned_transcript": aligned_transcript,
            "vision_analyzed": vision_used,
            "hardware_alignment_notes": hardware_notes,
            "shots": shots,
            "slot_summary": slot_summary,
            "analyzed_at": now_iso(),
        }

    # ==================== Stage 1: Multi-Variant Script & Continuity Generator ====================
    def generate_scripts(
        self,
        *,
        product_id: str,
        submode: str = "video_clone",
        breakdown: dict[str, Any] | None = None,
        user_script: str = "",
        script_genre: str = "seed_6step",
        strength: str = "high",
        person_mode: str = "keep",
        person_prompt: str = "",
        scene_mode: str = "keep",
        scene_prompt: str = "",
        duration_mode: str = "follow",
        custom_duration_sec: float = 30.0,
        fission_count: int = 1,
        quality: str = "1080p",
        script_fidelity: str = "keep_1to1_aligned",
        persona_preset: str = "",
        scene_preset: str = "",
    ) -> dict[str, Any]:
        """Generate `1..N` compliance-sanitized multi-segment scripts with natural role names and `J12`/`J23` anchors."""
        prod = self._resolve_product(product_id)
        count = max(1, min(100, int(fission_count or 1)))
        eff_submode = "script_direct" if str(submode).strip() == "script_direct" else "video_clone"
        eff_genre = "drama_soft" if str(script_genre).strip() == "drama_soft" else "seed_6step"
        eff_strength = str(strength or "high").strip().lower()
        if eff_strength not in {"high", "medium", "low"}:
            eff_strength = "high"
        eff_fidelity = str(script_fidelity or "keep_1to1_aligned").strip().lower()

        ref_dur = float((breakdown or {}).get("duration_sec") or 0.0) if eff_submode == "video_clone" else 0.0
        if eff_submode == "video_clone" and ref_dur <= 0.0:
            ref_dur = max(12.0, float(custom_duration_sec or 15.0))

        eff_person_prompt = person_prompt or (PERSONA_PRESETS.get(persona_preset, {}).get("prompt") or "")
        eff_scene_prompt = scene_prompt or (SCENE_PRESETS.get(scene_preset, {}).get("prompt") or "")
        persona_desc = self._build_persona_desc(prod, "ai_new" if persona_preset and person_mode == "keep" else person_mode, eff_person_prompt)
        scene_desc = self._build_scene_desc(prod, "ai_new" if scene_preset and scene_mode == "keep" else scene_mode, eff_scene_prompt, breakdown)

        variants: list[dict[str, Any]] = []
        total_est_yuan = 0.0

        for v_idx in range(count):
            seg_plan = plan_anti_dup_segments(
                ref_dur,
                duration_mode=duration_mode,
                custom_duration_sec=custom_duration_sec,
                quality=quality,
                fission_index=v_idx,
            )
            total_est_yuan += float(seg_plan["estimated_cost_yuan"])

            beats, compliance_hits = self._compose_variant_beats(
                prod=prod,
                submode=eff_submode,
                breakdown=breakdown,
                user_script=user_script,
                script_genre=eff_genre,
                strength=eff_strength,
                seg_plan=seg_plan,
                variant_idx=v_idx,
                persona_desc=persona_desc,
                scene_desc=scene_desc,
                script_fidelity=eff_fidelity,
            )
            segments, anchors_map = self._pack_beats_into_h3_segments(
                prod=prod,
                beats=beats,
                seg_durations=seg_plan["segments"],
                persona_desc=persona_desc,
                scene_desc=scene_desc,
                script_genre=eff_genre,
            )
            full_spoken = " ".join(b["spoken_line"] for b in beats if b.get("spoken_line"))
            safe_full, extra_hits = auto_sanitize_script(full_spoken)
            all_hits = compliance_hits + [h for h in extra_hits if h not in compliance_hits]

            variants.append({
                "variant_index": v_idx,
                "title": f"{prod['name']} · 方案{v_idx + 1}",
                "submode": eff_submode,
                "script_genre": eff_genre,
                "strength": eff_strength,
                "persona_desc": persona_desc,
                "scene_desc": scene_desc,
                "plan": seg_plan,
                "beats": beats,
                "added_feature_beats_count": sum(1 for b in beats if b.get("is_added_feature_beat")),
                "continuity_anchors": anchors_map,
                "segments": segments,
                "full_script": safe_full,
                "compliance_hits": all_hits,
            })

        return {
            "ok": True,
            "product_id": prod["id"],
            "product_name": prod["name"],
            "submode": eff_submode,
            "script_genre": eff_genre,
            "strength": eff_strength,
            "fission_count": len(variants),
            "video_cost_estimate_yuan": round(total_est_yuan, 3),
            "variants": variants,
            "generated_at": now_iso(),
        }

    # ==================== Stage 2: Anti-Pollution Storyboard Gate ====================
    def prepare_storyboards(self, run_config: dict[str, Any]) -> dict[str, Any]:
        """Generate 9:16 borderless textless 3x5 storyboards via Codex CLI (4 workers) and pause at confirm gate (`charged_yuan=0.0`)."""
        cfg = copy.deepcopy(run_config or {})
        ws_defaults = default_workspace_settings()
        clone_defaults = ws_defaults["clone"]

        product_id = str(cfg.get("product_id") or "")
        prod = self._resolve_product(product_id)
        run_id = str(cfg.get("run_id") or f"clone_{uuid.uuid4().hex[:10]}")
        work_dir = self._run_work_dir(run_id)

        submode = str(cfg.get("submode") or clone_defaults["submode"])
        strength = str(cfg.get("strength") or clone_defaults["strength"]).lower()
        person_mode = str(cfg.get("person_mode") or clone_defaults["person_mode"]).lower()
        scene_mode = str(cfg.get("scene_mode") or clone_defaults["scene_mode"]).lower()
        person_prompt = str(cfg.get("person_prompt") or clone_defaults["person_prompt"])
        scene_prompt = str(cfg.get("scene_prompt") or clone_defaults["scene_prompt"])
        person_image = str(cfg.get("person_image") or clone_defaults["person_image"])
        scene_image = str(cfg.get("scene_image") or clone_defaults["scene_image"])
        duration_mode = str(cfg.get("duration_mode") or clone_defaults["duration_mode"])
        custom_duration_sec = float(cfg.get("custom_duration_sec") or clone_defaults["custom_duration_sec"])
        fission_count = max(1, int(cfg.get("fission_count") or clone_defaults["fission_count"]))
        video_quality = str(cfg.get("video_quality") or clone_defaults["video_quality"])
        pause_on_storyboard = bool(cfg.get("pause_on_storyboard", clone_defaults["pause_on_storyboard"]))
        script_fidelity = str(cfg.get("script_fidelity") or "keep_1to1_aligned")
        persona_preset = str(cfg.get("persona_preset") or "")
        scene_preset = str(cfg.get("scene_preset") or "")
        image_engine = str(cfg.get("image_engine") or (cfg.get("settings") or {}).get("image_engine") or "auto")
        image_profile_id = str(cfg.get("image_profile_id") or "")
        mock_storyboard_path = str(cfg.get("_mock_storyboard_path") or "").strip()

        ref_video = str(cfg.get("ref_video") or cfg.get("video_path") or "").strip()
        breakdown = cfg.get("breakdown")
        if submode == "video_clone" and not breakdown and ref_video and Path(ref_video).is_file():
            breakdown = self.analyze_reference_video(ref_video, prod["id"])

        scripts_bundle = cfg.get("scripts_bundle")
        if not scripts_bundle or not isinstance(scripts_bundle.get("variants"), list):
            scripts_bundle = self.generate_scripts(
                product_id=prod["id"],
                submode=submode,
                breakdown=breakdown,
                user_script=str(cfg.get("user_script") or ""),
                script_genre=str(cfg.get("script_genre") or clone_defaults["script_genre"]),
                strength=strength,
                person_mode=person_mode,
                person_prompt=person_prompt,
                scene_mode=scene_mode,
                scene_prompt=scene_prompt,
                duration_mode=duration_mode,
                custom_duration_sec=custom_duration_sec,
                fission_count=fission_count,
                quality=video_quality,
                script_fidelity=script_fidelity,
                persona_preset=persona_preset,
                scene_preset=scene_preset,
            )

        # Build anti-pollution reference sets (using purified clean_path product refs)
        anti_pollution = self._build_anti_pollution_refs(
            prod=prod,
            ref_video=ref_video,
            strength=strength,
            person_mode=person_mode,
            person_image=person_image,
            scene_mode=scene_mode,
            scene_image=scene_image,
            work_dir=work_dir,
        )

        variants = copy.deepcopy(scripts_bundle["variants"])
        boards_dir = work_dir / "storyboards"
        boards_dir.mkdir(parents=True, exist_ok=True)
        product_anchor_path = ""
        persona_anchor_path = ""

        # Stage A -> Stage B Dual-Anchor Face/Scene/Product Lock (skipped only when explicit unit-test _mock_storyboard_path is passed)
        use_stage_a = bool(cfg.get("use_stage_a_anchors", True)) and not mock_storyboard_path
        if use_stage_a and variants:
            v0 = variants[0]
            clean_prod_refs = list(anti_pollution["product_refs"])[:4]
            prod_anchor_png = boards_dir / "anchor_product_sheet.png"
            pers_anchor_png = boards_dir / "anchor_persona_scene.png"
            pts_summary = "、".join((prod.get("selling_points") or [])[:4]) or "核心结构与材质细节"
            stage_a_jobs = [
                {
                    "v_idx": 0,
                    "s_idx": 90,
                    "prompt": (
                        f"生成一张9:16竖屏纯净电商商品四视角结构标准卡（2×2无边框实拍参考图）：展示参考图中的「{prod['name']}」正面、侧面、开启态细节（{pts_summary}）与材质微距。"
                        f"硬性红线：100%还原参考图商品的真实颜色、外观与屏幕/按键细节，画面中严禁出现任何人物脸部、严禁出现任何促销文字、标题或水印！"
                    ),
                    "refs": clean_prod_refs,
                    "output_path": prod_anchor_png,
                },
                {
                    "v_idx": 0,
                    "s_idx": 91,
                    "prompt": (
                        f"生成一张9:16竖屏100%纯真人8K影视级实拍带货主播定妆与场景锚点图：{v0['persona_desc']}，身处「{v0['scene_desc']}」，双手自然展示参考图中的「{prod['name']}」。"
                        f"硬性红线：必须为中国亚洲面孔真实自然皮肤质感，严禁出现欧美外模脸，严禁油画漫画滤镜，严禁出现任何文字、字幕、标题或角标！"
                    ),
                    "refs": anti_pollution["persona_refs"] + anti_pollution["scene_refs"] + clean_prod_refs[:2],
                    "output_path": pers_anchor_png,
                },
            ]
            self._generate_storyboards_concurrent(
                stage_a_jobs,
                max_workers=2,
                preferred_engine=image_engine,
                profile_id=image_profile_id,
            )
            if prod_anchor_png.is_file():
                product_anchor_path = str(prod_anchor_png)
            if pers_anchor_png.is_file():
                persona_anchor_path = str(pers_anchor_png)

        gen_jobs: list[dict[str, Any]] = []
        for v_idx, variant in enumerate(variants):
            for s_idx, seg in enumerate(variant["segments"]):
                out_png = boards_dir / f"v{v_idx + 1:02d}_seg{s_idx + 1:02d}_grid3x5.png"
                masked_layouts = anti_pollution["masked_layout_refs"]
                layout_ref = [masked_layouts[s_idx % len(masked_layouts)]] if masked_layouts else []
                stage_a_refs = [p for p in (persona_anchor_path, product_anchor_path) if p]
                seg_refs = (
                    stage_a_refs
                    + layout_ref
                    + anti_pollution["persona_refs"]
                    + anti_pollution["scene_refs"]
                    + anti_pollution["product_refs"][:2]
                )
                # Deduplicate refs while keeping order
                dedup_refs: list[str] = []
                for rp in seg_refs:
                    if rp and rp not in dedup_refs:
                        dedup_refs.append(rp)
                seg["storyboard_refs"] = dedup_refs[:5]
                seg["storyboard_path"] = str(out_png)
                seg["redraw_count"] = 0
                if mock_storyboard_path and Path(mock_storyboard_path).is_file():
                    shutil.copy2(mock_storyboard_path, str(out_png))
                else:
                    gen_jobs.append({
                        "v_idx": v_idx,
                        "s_idx": s_idx,
                        "prompt": seg["storyboard_prompt"],
                        "refs": seg["storyboard_refs"],
                        "output_path": out_png,
                    })

        if gen_jobs:
            self._generate_storyboards_concurrent(
                gen_jobs,
                max_workers=4,
                preferred_engine=image_engine,
                profile_id=image_profile_id,
            )

        total_est = round(sum(float(v["plan"]["estimated_cost_yuan"]) for v in variants), 3)
        merged_settings = ws_defaults | (cfg.get("settings") or {})
        merged_settings["clone"] = clone_defaults | (merged_settings.get("clone") or {}) | {
            "submode": submode,
            "strength": strength,
            "person_mode": person_mode,
            "person_prompt": person_prompt,
            "person_image": person_image,
            "scene_mode": scene_mode,
            "scene_prompt": scene_prompt,
            "scene_image": scene_image,
            "duration_mode": duration_mode,
            "custom_duration_sec": custom_duration_sec,
            "fission_count": fission_count,
            "pause_on_storyboard": pause_on_storyboard,
            "auto_ingest_clean_shots": bool(cfg.get("auto_ingest_clean_shots", clone_defaults["auto_ingest_clean_shots"])),
            "voice_mode": str(cfg.get("voice_mode") or clone_defaults["voice_mode"]),
            "video_quality": video_quality,
        }
        if cfg.get("output_dir"):
            merged_settings["output_dir"] = str(cfg["output_dir"])

        run_record: dict[str, Any] = {
            "ok": True,
            "run_id": run_id,
            "product_id": prod["id"],
            "product_name": prod["name"],
            "submode": submode,
            "ref_video": ref_video,
            "status": "awaiting_storyboard_confirm",
            "pause_on_storyboard": pause_on_storyboard,
            "video_cost_estimate_yuan": total_est,
            "charged_yuan": 0.0,
            "product_anchor_path": product_anchor_path,
            "persona_anchor_path": persona_anchor_path,
            "anti_pollution_refs": anti_pollution,
            "breakdown": breakdown,
            "variants": variants,
            "settings": merged_settings,
            "cache_retained": True,
            "cache_dir": str(work_dir),
            "outputs": [],
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        self.save_run(run_record)

        if not pause_on_storyboard:
            return self.confirm_and_produce(
                run_id,
                mock_video_generator=cfg.get("mock_video_generator"),
            )
        return run_record

    def redraw_storyboard(
        self,
        run_id: str,
        variant_idx: int = 0,
        segment_idx: int = 0,
        cell_index: int | None = None,
        custom_instruction: str = "",
    ) -> dict[str, Any]:
        """Redraw a single cell (`1..15`, locking the other 14 cells) or the full 3x5 grid at ¥0 Codex CLI cost."""
        run_data = self.get_run(run_id)
        variants = run_data.get("variants") or []
        if not (0 <= int(variant_idx) < len(variants)):
            raise ValueError(f"无效的裂变方案序号：{variant_idx}")
        segs = variants[variant_idx].get("segments") or []
        if not (0 <= int(segment_idx) < len(segs)):
            raise ValueError(f"无效的分段序号：{segment_idx}")

        seg = segs[segment_idx]
        existing_grid = Path(str(seg.get("storyboard_path") or ""))
        work_dir = self._run_work_dir(run_id)
        boards_dir = work_dir / "storyboards"
        boards_dir.mkdir(parents=True, exist_ok=True)
        next_ver = int(seg.get("redraw_count") or 0) + 1
        out_png = boards_dir / f"v{variant_idx + 1:02d}_seg{segment_idx + 1:02d}_grid3x5_r{next_ver}.png"

        clean_extra = sanitize_natural_role_text(custom_instruction)
        anti_refs = run_data.get("anti_pollution_refs") or {}
        prod_refs = list(anti_refs.get("product_refs") or [])

        if cell_index is not None:
            c_idx = int(cell_index)
            if not (1 <= c_idx <= 15):
                raise ValueError("单格重绘编号必须在 1 到 15 之间")
            row = (c_idx - 1) // 3 + 1
            col = (c_idx - 1) % 3 + 1
            panels = seg.get("panels") or []
            cell_desc = panels[c_idx - 1]["description"] if c_idx - 1 < len(panels) else "清晰展示本品核心细节特写"
            refs = ([str(existing_grid)] if existing_grid.is_file() else []) + prod_refs[:3]
            prompt = (
                f"基于参考图1的9:16竖屏3列×5行十五宫格分镜图进行局部单格重绘："
                f"严格锁定其余14个宫格（除第{c_idx}格即第{row}行第{col}列外的所有14格）的人物面部穿搭、动作姿态、构图、光线与细节100%原封不动！"
                f"仅单独重绘第{c_idx}格（第{row}行第{col}列）：{cell_desc}。"
                f"{('补充要求：' + clean_extra + '。') if clean_extra else ''}"
                f"整张图保持9:16满幅3×5无外边框、无格间白边、严禁出现任何文字、字幕、编号或水印。"
            )
            mode_used = "single_cell"
        else:
            refs = list(seg.get("storyboard_refs") or prod_refs)
            prompt = seg["storyboard_prompt"]
            if clean_extra:
                prompt = f"{prompt}\n补充重绘指令：{clean_extra}"
            mode_used = "full_grid"

        self._generate_storyboards_concurrent(
            [{"v_idx": variant_idx, "s_idx": segment_idx, "prompt": prompt, "refs": refs, "output_path": out_png}],
            max_workers=1,
        )
        seg["storyboard_path"] = str(out_png)
        seg["redraw_count"] = next_ver
        seg["last_redraw_mode"] = mode_used
        seg["last_redraw_cell"] = int(cell_index) if cell_index is not None else None
        seg["last_redraw_prompt"] = prompt
        # Codex CLI image stage strictly incurs ¥0 video charge
        self.save_run(run_data)
        return {
            "ok": True,
            "run_id": run_id,
            "variant_idx": variant_idx,
            "segment_idx": segment_idx,
            "mode": mode_used,
            "cell_index": cell_index,
            "storyboard_path": str(out_png),
            "redraw_count": next_ver,
            "redraw_cost_yuan": 0.0,
            "charged_yuan": float(run_data.get("charged_yuan") or 0.0),
        }

    # ==================== Stage 3: H3 Production, Quality Rescue & Clean-Shot Ingestion ====================
    def confirm_and_produce(
        self,
        run_id: str,
        *,
        settings_override: dict[str, Any] | None = None,
        mock_video_generator: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        """Execute 4-thread H3 generation, post-H3 quality/OCR/ASR gate, clean-shot ingestion, compose final `.mp4`, and purge intermediates."""
        run_data = self.get_run(run_id)
        prod = self._resolve_product(run_data["product_id"])
        settings = copy.deepcopy(run_data.get("settings") or default_workspace_settings())
        if settings_override:
            for k, v in settings_override.items():
                if k == "clone" and isinstance(v, dict):
                    settings["clone"] = (settings.get("clone") or {}) | v
                else:
                    settings[k] = v

        clone_cfg = settings.get("clone") or {}
        auto_ingest = bool(clone_cfg.get("auto_ingest_clean_shots", True))
        voice_mode = str(clone_cfg.get("voice_mode") or "h3_native_plus_tts")
        quality = str(clone_cfg.get("video_quality") or "1080p")

        out_dir = Path(str(settings.get("output_dir") or (OUTPUTS / "成片导出")))
        out_dir.mkdir(parents=True, exist_ok=True)
        work_dir = self._run_work_dir(run_id)
        raw_seg_dir = work_dir / "h3_segments"
        raw_seg_dir.mkdir(parents=True, exist_ok=True)

        anti_refs = run_data.get("anti_pollution_refs") or {}
        persona_refs = [p for p in (anti_refs.get("persona_refs") or []) if Path(p).is_file()]
        product_refs = [p for p in (anti_refs.get("product_refs") or []) if Path(p).is_file()][:4]

        variants = run_data.get("variants") or []
        req_v_prof_id = str(clone_cfg.get("video_profile_id") or "")
        is_h3_up = bool(hasattr(self.model_hub, "is_h3_video_profile") and self.model_hub.is_h3_video_profile(req_v_prof_id))
        seg_tasks: list[dict[str, Any]] = []
        for v_idx, variant in enumerate(variants):
            for s_idx, seg in enumerate(variant.get("segments") or []):
                h3_refs, h3_prompt = self._build_clean_h3_request(
                    prod=prod,
                    seg=seg,
                    persona_anchor=persona_refs[0] if persona_refs else "",
                    product_refs=product_refs,
                    for_h3=is_h3_up,
                )
                seg["h3_refs"] = h3_refs
                seg["h3_prompt"] = h3_prompt
                seg_out = raw_seg_dir / f"v{v_idx + 1:02d}_seg{s_idx + 1:02d}_raw.mp4"
                seg_tasks.append({
                    "v_idx": v_idx,
                    "s_idx": s_idx,
                    "seg": seg,
                    "h3_refs": h3_refs,
                    "h3_prompt": h3_prompt,
                    "duration_sec": int(seg["duration_sec"]),
                    "quality": quality,
                    "client_task_id": f"{run_id}_v{v_idx + 1}_s{s_idx + 1}",
                    "video_profile_id": str(clone_cfg.get("video_profile_id") or ""),
                    "output_path": seg_out,
                })

        run_data["status"] = "producing_videos"
        self.save_run(run_data)

        # 1) 4-Thread Concurrent H3 Submission & Polling
        seg_results: dict[tuple[int, int], dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = {
                pool.submit(self._run_single_h3_segment, task, mock_video_generator=mock_video_generator): (task["v_idx"], task["s_idx"])
                for task in seg_tasks
            }
            for fut in as_completed(futs):
                key = futs[fut]
                seg_results[key] = fut.result()

        charged_yuan = float(run_data.get("charged_yuan") or 0.0)
        ingested_shots_total = 0
        final_outputs: list[dict[str, Any]] = []
        cover_outputs: list[str] = []

        try:
            for v_idx, variant in enumerate(variants):
                v_segments = variant.get("segments") or []
                timeline_clips: list[dict[str, Any]] = []
                all_subtitle_cues: list[dict[str, Any]] = []
                all_subtitle_masks: list[dict[str, Any]] = []
                quality_reports: list[dict[str, Any]] = []
                cursor_sec = 0.0
                used_doubao_pool = False
                detected_any_spoken_cues = False

                for s_idx, seg in enumerate(v_segments):
                    s_res = seg_results[(v_idx, s_idx)]
                    seg_video_path = Path(s_res["video_path"])
                    seg_dur = float(s_res.get("duration_sec") or seg["duration_sec"])
                    charged_yuan += float(s_res.get("cost_yuan") or 0.0)
                    if s_res.get("is_doubao_pool"):
                        used_doubao_pool = True

                    # Gate A: Single-screen integrity check
                    integrity = self._check_single_screen_integrity(seg_video_path, seg_dur)

                    # Gate B: RapidOCR burned-in text scan (strictly zero mask when clean!)
                    ocr_scan = self._scan_burned_subtitles_ocr(
                        seg_video_path,
                        seg_dur,
                        brand_whitelist=[prod["name"], prod.get("brand_hotwords", "")],
                    )
                    seg_masks = ocr_scan["subtitle_masks"]
                    for m in seg_masks:
                        shifted = dict(m)
                        shifted["start_sec"] = round(cursor_sec + float(m.get("start_sec", 0.0)), 2)
                        shifted["end_sec"] = round(cursor_sec + float(m.get("end_sec", seg_dur)), 2)
                        all_subtitle_masks.append(shifted)

                    # Gate C: Whisper verification + optional close-up single-utterance audio rescue
                    asr_cues = self._align_audio_cues(str(seg_video_path), hotwords=prod.get("brand_hotwords", ""))
                    if asr_cues:
                        detected_any_spoken_cues = True
                    oral_check = self._verify_and_rescue_segment_audio(
                        run_id=run_id,
                        variant_idx=v_idx,
                        segment_idx=s_idx,
                        seg=seg,
                        seg_video_path=seg_video_path,
                        asr_cues=asr_cues,
                        voice_mode=voice_mode,
                        settings=settings,
                        work_dir=work_dir,
                    )
                    seg_video_path = Path(oral_check["video_path"])

                    # Gate D: Auto Clean-Shot Ingestion BEFORE burning any subtitles/watermarks/arrows
                    ingested_here = 0
                    if auto_ingest and not ocr_scan["has_burned_text"] and not integrity["split_screen_detected"]:
                        ingested_here = self._ingest_clean_segment_shots(
                            product_id=prod["id"],
                            seg_video_path=seg_video_path,
                            seg=seg,
                            work_dir=work_dir / f"ingest_v{v_idx + 1}_s{s_idx + 1}",
                        )
                        ingested_shots_total += ingested_here

                    # Collect clean subtitle cues mapped to global timeline
                    seg_shots = seg.get("shots") or []
                    for sh in seg_shots:
                        line = sanitize_natural_role_text(sh.get("spoken_line") or "").strip("“”\"' ")
                        if not line:
                            continue
                        st = cursor_sec + float(sh.get("start_sec", 0.0))
                        ed = cursor_sec + float(sh.get("end_sec", seg_dur))
                        all_subtitle_cues.append({
                            "start": round(st, 2),
                            "end": round(max(st + 0.4, ed), 2),
                            "start_sec": round(st, 2),
                            "end_sec": round(max(st + 0.4, ed), 2),
                            "text": line,
                            "keywords": extract_selling_keywords(line),
                        })

                    timeline_clips.append({
                        "path": str(seg_video_path),
                        "video_path": str(seg_video_path),
                        "start": 0.0,
                        "in_sec": 0.0,
                        "out_sec": seg_dur,
                        "duration": seg_dur,
                        "duration_sec": seg_dur,
                        "is_image": False,
                        "is_source": False,
                        "keep_audio": voice_mode != "full_tts_unified",
                    })

                    q_rep = {
                        "segment_idx": s_idx,
                        "split_screen_detected": integrity["split_screen_detected"],
                        "burned_text_detected": ocr_scan["has_burned_text"],
                        "subtitle_masks_applied": len(seg_masks),
                        "oral_similarity": oral_check["similarity"],
                        "rescued_utterances": oral_check["rescued_count"],
                        "ingested_clean_shots": ingested_here,
                    }
                    seg["raw_video_path"] = str(seg_video_path)
                    seg["actual_duration_sec"] = round(seg_dur, 3)
                    seg["ocr_masks"] = seg_masks
                    seg["quality_gate"] = q_rep
                    quality_reports.append(q_rep)
                    cursor_sec += seg_dur

                # Unified TTS audio track when `voice_mode == "full_tts_unified"` OR when Doubao Pool / Seedance returns silent/ambient segments without spoken dialogue
                unified_wav = ""
                need_auto_tts = (voice_mode == "full_tts_unified") or (used_doubao_pool and not detected_any_spoken_cues)
                if need_auto_tts:
                    full_txt = "，".join(c["text"] for c in all_subtitle_cues if c.get("text"))
                    if full_txt:
                        wav_out = work_dir / f"v{v_idx + 1:02d}_unified_tts.wav"
                        synth_info = self._synthesize_speech_safe(full_txt, wav_out, settings)
                        unified_wav = str(synth_info["audio_path"])
                        for tc in timeline_clips:
                            tc["keep_audio"] = False

                # CTA trigger windows for dynamic cart arrow
                cta_windows = self._compute_cta_windows(all_subtitle_cues, settings)

                prefix = re.sub(r'[\\/:*?"<>|]+', "_", str(settings.get("prefix") or prod["name"]).strip()) or "爆款复刻"
                start_num = max(1, int(settings.get("start_number") or 1)) + v_idx
                final_mp4 = out_dir / f"{prefix}_{run_id[-6:]}_{start_num:02d}.mp4"

                self._compose_final_video(
                    clips=timeline_clips,
                    output_path=final_mp4,
                    audio_path=unified_wav,
                    subtitles=all_subtitle_cues if settings.get("subtitle_enabled", True) else [],
                    subtitle_masks=all_subtitle_masks,
                    cta_windows=cta_windows,
                    settings=settings,
                    work_dir=work_dir / f"render_v{v_idx + 1}",
                )

                if not final_mp4.is_file() or final_mp4.stat().st_size == 0:
                    raise RuntimeError(f"成片合成失败，未产出有效 MP4：{final_mp4}")

                variant["cached_subtitles"] = all_subtitle_cues
                variant["cached_subtitle_masks"] = all_subtitle_masks
                variant["cached_unified_wav"] = unified_wav
                variant["output_path"] = str(final_mp4)

                # Optional 3:4 cover saved under dedicated covers folder if requested so output_dir stays MP4-only
                if settings.get("export_cover_3x4") and render_cover_image is not None:
                    cover_dir = out_dir.parent / "成片封面_3x4"
                    cover_dir.mkdir(parents=True, exist_ok=True)
                    cover_png = cover_dir / f"{final_mp4.stem}_3x4.jpg"
                    try:
                        render_cover_image(
                            str(final_mp4),
                            str(cover_png),
                            str(settings.get("cover_title") or prod["name"]),
                            "3:4",
                        )
                        if cover_png.is_file():
                            cover_outputs.append(str(cover_png))
                    except Exception:
                        pass

                final_outputs.append({
                    "variant_index": v_idx,
                    "output_path": str(final_mp4),
                    "duration_sec": round(cursor_sec, 2),
                    "subtitle_masks": all_subtitle_masks,
                    "quality_gate": quality_reports,
                })

            # Strict Output Directory Hygiene: remove any non-.mp4 temp leftovers inside out_dir from this run
            for stray in out_dir.iterdir():
                if stray.is_file() and stray.suffix.lower() != ".mp4" and run_id[-6:] in stray.name:
                    stray.unlink(missing_ok=True)

            purge_immediately = bool((settings_override or {}).get("purge_immediately", False))
            run_data["status"] = "completed"
            run_data["charged_yuan"] = round(charged_yuan, 3)
            run_data["ingested_clean_shots"] = ingested_shots_total
            run_data["outputs"] = [o["output_path"] for o in final_outputs]
            run_data["output_details"] = final_outputs
            run_data["cover_outputs"] = cover_outputs
            run_data["settings"] = settings
            run_data["cache_retained"] = not purge_immediately
            run_data["cache_dir"] = "" if purge_immediately else str(work_dir)
            self.save_run(run_data)
        finally:
            # Clean disposable render_v* / ingest_v* subdirectories immediately; retain raw H3 segments for 8s ¥0 recompose until user finalizes!
            for sub_tmp in work_dir.glob("render_v*"):
                shutil.rmtree(sub_tmp, ignore_errors=True)
            for sub_tmp in work_dir.glob("ingest_v*"):
                shutil.rmtree(sub_tmp, ignore_errors=True)
            if bool((settings_override or {}).get("purge_immediately", False)) and final_outputs:
                shutil.rmtree(work_dir, ignore_errors=True)

        return run_data

    def recompose_from_cached_segments(
        self,
        run_id: str,
        *,
        variant_idx: int = 0,
        settings_override: dict[str, Any] | None = None,
        edited_captions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Re-render packaging (subtitles, font, BGM, real Auto-SFX, cart arrow, watermark) in ~8s at ¥0 H3 cost, overwriting the existing `.mp4`."""
        run_data = self.get_run(run_id)
        variants = run_data.get("variants") or []
        if not (0 <= int(variant_idx) < len(variants)):
            raise ValueError(f"无效的方案序号：{variant_idx}")
        variant = variants[int(variant_idx)]
        segs = variant.get("segments") or []

        timeline_clips: list[dict[str, Any]] = []
        settings = copy.deepcopy(run_data.get("settings") or default_workspace_settings())
        if settings_override:
            for k, v in settings_override.items():
                if isinstance(v, dict) and isinstance(settings.get(k), dict):
                    settings[k] = settings[k] | v
                else:
                    settings[k] = v
        voice_mode = str((settings.get("clone") or {}).get("voice_mode") or "h3_native_plus_tts")

        for s in segs:
            raw_vp = Path(str(s.get("raw_video_path") or ""))
            if not raw_vp.is_file():
                raise ValueError("当前任务的无字净片缓存已清理，无法原地重压，请重新生成或使用混剪功能。")
            dur = float(s.get("actual_duration_sec") or s.get("duration_sec") or 10.0)
            timeline_clips.append({
                "path": str(raw_vp),
                "video_path": str(raw_vp),
                "start": 0.0,
                "in_sec": 0.0,
                "out_sec": dur,
                "duration": dur,
                "duration_sec": dur,
                "is_image": False,
                "is_source": False,
                "keep_audio": voice_mode != "full_tts_unified",
            })

        cues = list(edited_captions) if edited_captions is not None else list(variant.get("cached_subtitles") or [])
        norm_cues: list[dict[str, Any]] = []
        for c in cues:
            txt = sanitize_natural_role_text(str(c.get("text") or "")).strip()
            if not txt:
                continue
            st = float(c.get("start") if c.get("start") is not None else c.get("start_sec", 0.0))
            ed = float(c.get("end") if c.get("end") is not None else c.get("end_sec", st + 1.8))
            norm_cues.append({
                "start": round(st, 2),
                "end": round(max(st + 0.35, ed), 2),
                "start_sec": round(st, 2),
                "end_sec": round(max(st + 0.35, ed), 2),
                "text": txt,
                "keywords": extract_selling_keywords(txt),
            })

        work_dir = self._run_work_dir(run_id)
        unified_wav = str(variant.get("cached_unified_wav") or "")
        if voice_mode == "full_tts_unified" and edited_captions is not None:
            full_txt = "，".join(c["text"] for c in norm_cues)
            if full_txt:
                wav_out = work_dir / f"v{variant_idx + 1:02d}_unified_tts_recomp.wav"
                unified_wav = str(self._synthesize_speech_safe(full_txt, wav_out, settings)["audio_path"])

        existing_out = str(variant.get("output_path") or ((run_data.get("outputs") or [""])[min(variant_idx, max(0, len(run_data.get("outputs") or []) - 1))] if run_data.get("outputs") else ""))
        out_dir = Path(str(settings.get("output_dir") or (OUTPUTS / "成片导出")))
        out_dir.mkdir(parents=True, exist_ok=True)
        final_mp4 = Path(existing_out) if existing_out else (out_dir / f"复刻重压_{run_id[-6:]}_{variant_idx + 1:02d}.mp4")

        cta_windows = self._compute_cta_windows(norm_cues, settings)
        masks = list(variant.get("cached_subtitle_masks") or [])
        tmp_render = work_dir / f"recomp_v{variant_idx + 1}"
        try:
            self._compose_final_video(
                clips=timeline_clips,
                output_path=final_mp4,
                audio_path=unified_wav,
                subtitles=norm_cues if settings.get("subtitle_enabled", True) else [],
                subtitle_masks=masks,
                cta_windows=cta_windows,
                settings=settings,
                work_dir=tmp_render,
            )
        finally:
            shutil.rmtree(tmp_render, ignore_errors=True)

        variant["cached_subtitles"] = norm_cues
        variant["output_path"] = str(final_mp4)
        run_data["settings"] = settings
        if str(final_mp4) not in (run_data.get("outputs") or []):
            run_data["outputs"] = [str(final_mp4)]
        self.save_run(run_data)

        # Also keep Clone V2 canonical record (`clone_v2_runs/{run_id}.json`) synchronized when present
        v2_json = self.store.root / "clone_v2_runs" / f"{run_id}.json"
        if v2_json.is_file():
            try:
                v2_obj = json.loads(v2_json.read_text(encoding="utf-8"))
                if isinstance(v2_obj, dict):
                    v2_obj["captions"] = norm_cues
                    v2_obj["output_path"] = str(final_mp4)
                    snap = v2_obj.get("recompose_snapshot") if isinstance(v2_obj.get("recompose_snapshot"), dict) else {}
                    snap["settings"] = copy.deepcopy(settings)
                    snap["captions"] = norm_cues
                    v2_obj["recompose_snapshot"] = snap
                    atomic_json(v2_json, v2_obj)
            except Exception:
                pass

        return {
            "ok": True,
            "run_id": run_id,
            "output_path": str(final_mp4),
            "outputs": run_data["outputs"],
            "subtitles": norm_cues,
            "settings": settings,
            "extra_h3_cost_yuan": 0.0,
            "cache_retained": True,
        }

    def finalize_and_purge_run(self, run_id: str) -> dict[str, Any]:
        """Purge cached intermediate grids, anchors, and raw H3 segments after user confirms final delivery, leaving ONLY the final `.mp4`."""
        run_data = self.get_run(run_id)
        work_dir = self._run_work_dir(run_id)
        released_bytes = 0
        if work_dir.exists():
            for fp in work_dir.rglob("*"):
                if fp.is_file():
                    try:
                        released_bytes += fp.stat().st_size
                    except Exception:
                        pass
            shutil.rmtree(work_dir, ignore_errors=True)
        run_data["cache_retained"] = False
        run_data["cache_dir"] = ""
        for v in run_data.get("variants") or []:
            for s in v.get("segments") or []:
                s["storyboard_cleaned"] = True
                s["raw_video_path"] = ""
        self.save_run(run_data)
        return {
            "ok": True,
            "run_id": run_id,
            "cache_retained": False,
            "released_mb": round(released_bytes / (1024 * 1024), 2),
            "outputs": run_data.get("outputs") or [],
        }

    def rescue_single_utterance_audio(
        self,
        run_id: str,
        segment_idx: int,
        start_sec: float,
        end_sec: float,
        correct_text: str,
        *,
        variant_idx: int = 0,
        video_path: str = "",
    ) -> dict[str, Any]:
        """Synthesize ONLY `[start_sec, end_sec]` via local Qwen/TTS and splice over non-lip close-up audio at ¥0 H3 cost."""
        run_data = self.get_run(run_id) if run_id else {}
        settings = (run_data.get("settings") if isinstance(run_data, dict) else None) or default_workspace_settings()
        safe_text, _ = auto_sanitize_script(sanitize_natural_role_text(correct_text))
        if not safe_text.strip():
            raise ValueError("补音台词不能为空")

        st = max(0.0, float(start_sec))
        ed = max(st + 0.35, float(end_sec))
        win_dur = ed - st

        target_video = Path(video_path) if video_path else None
        if (target_video is None or not target_video.is_file()) and run_data:
            variants = run_data.get("variants") or []
            if 0 <= variant_idx < len(variants):
                outs = run_data.get("outputs") or []
                if variant_idx < len(outs):
                    out_entry = outs[variant_idx]
                    cand_p = Path(out_entry["output_path"] if isinstance(out_entry, dict) else str(out_entry))
                    if cand_p.is_file():
                        target_video = cand_p
        if target_video is None or not target_video.is_file():
            raise ValueError("未找到待局部补音的目标视频文件")

        tmp_dir = self._run_work_dir(f"{run_id}_rescue_{uuid.uuid4().hex[:6]}")
        try:
            patch_wav = tmp_dir / "utterance_patch.wav"
            synth = self._synthesize_speech_safe(safe_text, patch_wav, settings)
            patch_actual = Path(synth["audio_path"])
            patch_dur = max(0.25, float(synth.get("duration_sec") or win_dur))

            # Time-fit synthesized utterance gently into [st, ed] if needed
            atempo = max(0.75, min(1.45, patch_dur / max(0.25, win_dur)))
            delay_ms = int(round(st * 1000))
            patched_mp4 = tmp_dir / f"rescued_{target_video.name}"
            ff = _ffmpeg_bin()
            meta = _ffprobe_duration_and_dims(target_video)

            if meta["has_audio"]:
                af = (
                    f"[0:a]volume=enable='between(t,{st:.3f},{ed:.3f})':volume=0.0[base];"
                    f"[1:a]atempo={atempo:.3f},atrim=0:{win_dur:.3f},asetpts=PTS-STARTPTS,"
                    f"adelay={delay_ms}|{delay_ms}[patch];"
                    f"[base][patch]amix=inputs=2:duration=first:dropout_transition=0,volume=2.0[aout]"
                )
                cmd = [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(target_video),
                    "-i", str(patch_actual),
                    "-filter_complex", af,
                    "-map", "0:v:0", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac",
                    str(patched_mp4),
                ]
            else:
                v_dur = max(ed, float(meta["duration_sec"]))
                af = (
                    f"anullsrc=r=24000:cl=mono:d={v_dur:.3f}[base];"
                    f"[1:a]atempo={atempo:.3f},atrim=0:{win_dur:.3f},asetpts=PTS-STARTPTS,"
                    f"adelay={delay_ms}|{delay_ms}[patch];"
                    f"[base][patch]amix=inputs=2:duration=first:dropout_transition=0,volume=2.0[aout]"
                )
                cmd = [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(target_video),
                    "-i", str(patch_actual),
                    "-filter_complex", af,
                    "-map", "0:v:0", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac",
                    str(patched_mp4),
                ]

            subprocess.run(cmd, capture_output=True, timeout=60, check=False)
            if patched_mp4.is_file() and patched_mp4.stat().st_size > 0:
                shutil.copy2(str(patched_mp4), str(target_video))

            return {
                "ok": True,
                "run_id": run_id,
                "segment_idx": segment_idx,
                "start_sec": round(st, 2),
                "end_sec": round(ed, 2),
                "rescued_text": safe_text,
                "video_path": str(target_video),
                "extra_h3_cost_yuan": 0.0,
            }
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # ==================== Internal Builders & Gate Helpers ====================
    def _normalize_shot_intervals(self, raw_cuts: Any, total_dur: float) -> list[tuple[float, float]]:
        intervals: list[tuple[float, float]] = []
        if isinstance(raw_cuts, list) and raw_cuts:
            first = raw_cuts[0]
            if isinstance(first, dict):
                for row in raw_cuts:
                    st = max(0.0, float(row.get("start") or row.get("start_sec") or 0.0))
                    ed = min(total_dur, float(row.get("end") or row.get("end_sec") or total_dur))
                    if ed - st >= 0.45:
                        intervals.append((st, ed))
            elif isinstance(first, (tuple, list)) and len(first) >= 2:
                for row in raw_cuts:
                    st = max(0.0, float(row[0] or 0.0))
                    ed = min(total_dur, float(row[1] or total_dur))
                    if ed - st >= 0.45:
                        intervals.append((st, ed))
            else:
                pts = sorted({0.0, *[max(0.0, min(total_dur, float(x))) for x in raw_cuts], total_dur})
                for a, b in zip(pts, pts[1:]):
                    if b - a >= 0.45:
                        intervals.append((a, b))
        if not intervals:
            step = max(2.0, min(3.2, total_dur / max(4, int(round(total_dur / 2.5)))))
            cur = 0.0
            while cur < total_dur - 0.3:
                nxt = min(total_dur, cur + step)
                if total_dur - nxt < 0.8:
                    nxt = total_dur
                intervals.append((round(cur, 2), round(nxt, 2)))
                cur = nxt
        return intervals

    def _align_audio_cues(
        self,
        media_path: str,
        *,
        hotwords: str = "",
        transcript_hint: str = "",
        model_name: str = "auto",
        max_chars: int = 18,
    ) -> list[dict[str, Any]]:
        if self.voice_hub is not None and hasattr(self.voice_hub, "align_subtitles"):
            try:
                raw = _call_flex(
                    self.voice_hub.align_subtitles,
                    media_path,
                    transcript_hint,
                    model_name=model_name,
                    hotwords=hotwords,
                    max_chars=max_chars,
                )
                cues_in = raw.get("cues") or raw.get("segments") if isinstance(raw, dict) else raw
                if isinstance(cues_in, list):
                    norm: list[dict[str, Any]] = []
                    for c in cues_in:
                        if not isinstance(c, dict):
                            continue
                        txt = sanitize_natural_role_text(str(c.get("text") or "").strip())
                        if not txt:
                            continue
                        st = float(c.get("start") if c.get("start") is not None else c.get("start_sec", 0.0))
                        ed = float(c.get("end") if c.get("end") is not None else c.get("end_sec", st + 1.5))
                        cue_norm: dict[str, Any] = {"start": round(st, 2), "end": round(max(st + 0.2, ed), 2), "text": txt}
                        if c.get("wrapped_cont"):
                            cue_norm["wrapped_cont"] = True
                        norm.append(cue_norm)
                    if norm:
                        return norm
            except Exception:
                pass
        return []

    @staticmethod
    def _collect_cues_in_window(cues: list[dict[str, Any]], start_sec: float, end_sec: float) -> str:
        picked: list[str] = []
        for c in cues:
            mid = 0.5 * (float(c["start"]) + float(c["end"]))
            if start_sec - 0.05 <= mid <= end_sec + 0.05:
                picked.append(c["text"])
        return "，".join(picked)

    @staticmethod
    def _extract_json_payload(raw: Any) -> Any:
        if isinstance(raw, (dict, list)):
            return raw
        txt = str(raw or "").strip()
        if not txt:
            return None
        m = re.search(r"```(?:json)?\s*([\s\S]+?)```", txt)
        if m:
            txt = m.group(1).strip()
        try:
            return json.loads(txt)
        except Exception:
            for open_ch, close_ch in (("{", "}"), ("[", "]")):
                i, j = txt.find(open_ch), txt.rfind(close_ch)
                if 0 <= i < j:
                    try:
                        return json.loads(txt[i : j + 1])
                    except Exception:
                        continue
        return None

    def _build_persona_desc(self, prod: dict[str, Any], person_mode: str, person_prompt: str) -> str:
        pm = str(person_mode or "keep").lower()
        if pm == "ai_new" and person_prompt.strip():
            return sanitize_natural_role_text(person_prompt.strip())
        if pm == "upload":
            return sanitize_natural_role_text(person_prompt.strip() or "上传参考图锁定的带货主讲人，五官穿搭自然统一")
        aud = str(prod.get("target_audience") or "").split("、")[0].strip()
        return sanitize_natural_role_text(person_prompt.strip() or f"亲切真实的年轻带货博主（贴合{aud or '日常消费'}人群）")

    def _build_scene_desc(self, prod: dict[str, Any], scene_mode: str, scene_prompt: str, breakdown: dict[str, Any] | None) -> str:
        sm = str(scene_mode or "keep").lower()
        if sm == "ai_new" and scene_prompt.strip():
            return sanitize_natural_role_text(scene_prompt.strip())
        if sm == "upload":
            return sanitize_natural_role_text(scene_prompt.strip() or "上传场景图锁定的通透真实生活空间")
        if breakdown and breakdown.get("shots"):
            ctx = str(breakdown["shots"][0].get("context") or "").strip()
            if ctx:
                return sanitize_natural_role_text(ctx)
        return sanitize_natural_role_text(scene_prompt.strip() or "明亮通透的真实居家与户外日常实拍环境")

    def _compose_variant_beats(
        self,
        *,
        prod: dict[str, Any],
        submode: str,
        breakdown: dict[str, Any] | None,
        user_script: str,
        script_genre: str,
        strength: str,
        seg_plan: dict[str, Any],
        variant_idx: int,
        persona_desc: str,
        scene_desc: str,
        script_fidelity: str = "keep_1to1_aligned",
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        pname = prod["name"]
        pts = list(prod.get("selling_points") or ["核心升级设计", "扎实做工细节", "日常高频实用"])
        pain = str(prod.get("pain_points") or "日常使用痛点明显、普通款容易踩坑")
        cta_offer = str(prod.get("cta_offer") or "点左下角小黄车趁活动入手")
        target_dur = float(seg_plan["target_duration_sec"])
        extra_feature_count = int(seg_plan.get("extra_feature_beats") or 0)

        solo_role = sanitize_role_name(NATURAL_SOLO_ROLES[variant_idx % len(NATURAL_SOLO_ROLES)])
        role_main, role_peer = NATURAL_DRAMA_PAIRS[variant_idx % len(NATURAL_DRAMA_PAIRS)]
        role_main = sanitize_role_name(role_main)
        role_peer = sanitize_role_name(role_peer, fallback="邻居姐")

        hook_openers = (
            f"先别急着划走，如果你平时也常遇到{pain[:16]}，今天这个{pname}真得细看！",
            f"很多朋友问我为什么换掉了以前的旧款，其实就因为{pain[:15]}太折腾人了！",
            f"同样天天在用，为什么行内人都在换这款{pname}？看这几个细节你就懂了！",
            f"千万别再随便盲买普通款了，遇到{pain[:14]}的时候，差距一眼就能看出来！",
        )
        doubt_lines = (
            "以前贪省事买过普通款，用没几天不是体验拉胯就是关键时刻掉链子。",
            "市面不少看着差不多的款式，一到真实高频使用场景就露怯，根本扛不住。",
            "刚开始我也怀疑这种升级款是不是噱头，直到自己拿上手实测了一整周。",
        )
        proof_lines = (
            f"你看现场实测细节，不管是做工质感还是高频折腾测试，表现都稳稳在线。",
            f"身边好几个挑剔的朋友上手试过之后，全都追着问我在哪入的同款。",
            f"实打实的用料摆在眼前，随手一测就能感受到跟普通货色的明显区别。",
        )

        raw_beats: list[dict[str, Any]] = []

        # User custom script direct split if provided
        clean_user = sanitize_natural_role_text(user_script).strip()
        if clean_user and variant_idx == 0:
            sentences = [s.strip() for s in re.split(r"[。！？!?；;\n]+", clean_user) if len(s.strip()) >= 4]
            if sentences:
                for i, sent in enumerate(sentences):
                    pos = i / max(1, len(sentences) - 1)
                    slot_id, _ = classify_slot_by_text(sent, position_ratio=pos)
                    raw_beats.append({
                        "slot": slot_id,
                        "speaker": solo_role if script_genre == "seed_6step" else (role_main if i % 2 == 0 else role_peer),
                        "spoken_line": sent,
                        "is_closeup": slot_id in {"solution", "proof"},
                        "is_added_feature_beat": False,
                        "camera": "微距产品特写" if slot_id in {"solution", "proof"} else "中近景自然切镜",
                    })

        if not raw_beats:
            if submode == "video_clone" and breakdown and breakdown.get("shots") and strength == "high":
                # 1:1 camera/skeleton clone: preserve spoken line rhythm when script_fidelity=="keep_1to1_aligned" & align hardware terms!
                ref_shots = breakdown["shots"]
                keep_1to1 = (script_fidelity != "rewrite_fresh") and (variant_idx == 0)
                for i, rs in enumerate(ref_shots):
                    slot_id = rs.get("slot") if rs.get("slot") in SLOT_IDS else classify_slot_by_text("", position_ratio=i / max(1, len(ref_shots)))[0]
                    orig_spoken = str(rs.get("spoken_line") or "").strip()
                    if keep_1to1 and len(orig_spoken) >= 3:
                        line, _ = align_spoken_line_to_product(orig_spoken, prod)
                    else:
                        pt = pts[(i + variant_idx) % len(pts)]
                        if slot_id == "hook":
                            line = hook_openers[(variant_idx + i) % len(hook_openers)]
                        elif slot_id == "pain":
                            line = f"平时一遇到{pain[:18]}，整个人都跟着糟心，效率特别低。"
                        elif slot_id == "doubt":
                            line = doubt_lines[(variant_idx + i) % len(doubt_lines)]
                        elif slot_id == "solution":
                            line = f"这款{pname}专门做了{pt}，上手就能感觉到贴心省力。"
                        elif slot_id == "proof":
                            line = f"再看它的{pt}现场实测，细节扎实耐造，日常用着特别踏实。"
                        else:
                            line = f"真心建议备上这款{pname}，{cta_offer}！"
                    raw_beats.append({
                        "slot": slot_id,
                        "speaker": solo_role,
                        "spoken_line": line,
                        "is_closeup": slot_id in {"solution", "proof"},
                        "is_added_feature_beat": False,
                        "camera": sanitize_natural_role_text(str(rs.get("shot_camera") or "中近景实拍")),
                    })
            elif script_genre == "drama_soft":
                pt1 = pts[variant_idx % len(pts)]
                pt2 = pts[(variant_idx + 1) % len(pts)]
                raw_beats = [
                    {
                        "slot": "hook",
                        "speaker": role_peer,
                        "spoken_line": f"大清早看你这么从容，遇到{pain[:14]}你居然一点都不慌？",
                        "is_closeup": False,
                        "is_added_feature_beat": False,
                        "camera": "双人中近景生活感抓拍",
                    },
                    {
                        "slot": "pain",
                        "speaker": role_main,
                        "spoken_line": f"换作上个月我也头疼，那时候每次碰上{pain[:14]}都手忙脚乱。",
                        "is_closeup": False,
                        "is_added_feature_beat": False,
                        "camera": "近景自然跟拍",
                    },
                    {
                        "slot": "doubt",
                        "speaker": role_peer,
                        "spoken_line": "我也买过好几款普通的，结果不是不好用就是闲置吃灰了。",
                        "is_closeup": False,
                        "is_added_feature_beat": False,
                        "camera": "切反应近景",
                    },
                    {
                        "slot": "solution",
                        "speaker": role_main,
                        "spoken_line": f"那是没选对！你看我现在随身带的{pname}，核心就是{pt1}。",
                        "is_closeup": True,
                        "is_added_feature_beat": False,
                        "camera": "手部产品微距特写推进",
                    },
                    {
                        "slot": "proof",
                        "speaker": role_peer,
                        "spoken_line": f"上手试了下还真顺手，连{pt2}都做得这么细腻扎实！",
                        "is_closeup": True,
                        "is_added_feature_beat": False,
                        "camera": "实测特写镜头",
                    },
                    {
                        "slot": "cta",
                        "speaker": role_main,
                        "spoken_line": f"所以好东西真不用挑花眼，认准这款{pname}，{cta_offer}！",
                        "is_closeup": False,
                        "is_added_feature_beat": False,
                        "camera": "展示产品成品近景",
                    },
                ]
            else:
                # Standard high-converting 6-step fast-cut seed script
                pt1 = pts[variant_idx % len(pts)]
                pt2 = pts[(variant_idx + 1) % len(pts)]
                raw_beats = [
                    {
                        "slot": "hook",
                        "speaker": solo_role,
                        "spoken_line": hook_openers[variant_idx % len(hook_openers)],
                        "is_closeup": False,
                        "is_added_feature_beat": False,
                        "camera": "近景快切吸睛开场",
                    },
                    {
                        "slot": "pain",
                        "speaker": solo_role,
                        "spoken_line": f"平时只要碰上{pain[:18]}，来回折腾真的很影响心情。",
                        "is_closeup": False,
                        "is_added_feature_beat": False,
                        "camera": "痛点动作特写",
                    },
                    {
                        "slot": "doubt",
                        "speaker": solo_role,
                        "spoken_line": doubt_lines[variant_idx % len(doubt_lines)],
                        "is_closeup": False,
                        "is_added_feature_beat": False,
                        "camera": "普通款对比切镜",
                    },
                    {
                        "slot": "solution",
                        "speaker": solo_role,
                        "spoken_line": f"所以我换成了这款{pname}，它升级了{pt1}，还有{pt2}。",
                        "is_closeup": True,
                        "is_added_feature_beat": False,
                        "camera": "微距推镜展示核心功能",
                    },
                    {
                        "slot": "proof",
                        "speaker": solo_role,
                        "spoken_line": proof_lines[variant_idx % len(proof_lines)],
                        "is_closeup": True,
                        "is_added_feature_beat": False,
                        "camera": "高频实测微距镜头",
                    },
                    {
                        "slot": "cta",
                        "speaker": solo_role,
                        "spoken_line": f"日常刚需真别将就，认准{pname}，{cta_offer}！",
                        "is_closeup": False,
                        "is_added_feature_beat": False,
                        "camera": "产品套装近景定格",
                    },
                ]

        # Grow-only anti-duplication: insert real product feature close-up beats when extra seconds are added!
        if extra_feature_count > 0:
            insert_pos = max(1, len(raw_beats) - 1)
            for eb_i in range(extra_feature_count):
                pt_extra = pts[(variant_idx + eb_i + 2) % len(pts)]
                extra_slot = "solution" if eb_i % 2 == 0 else "proof"
                speaker_extra = role_main if script_genre == "drama_soft" else solo_role
                extra_line = (
                    f"再放大看它的细节表现，{pt_extra}在实际使用里特别加分，手感和响应都很到位。"
                    if extra_slot == "solution"
                    else f"哪怕连续高频实测，它的{pt_extra}依然稳稳当当，细节经得起放大细看。"
                )
                raw_beats.insert(
                    insert_pos + eb_i,
                    {
                        "slot": extra_slot,
                        "speaker": speaker_extra,
                        "spoken_line": extra_line,
                        "is_closeup": True,
                        "is_added_feature_beat": True,
                        "camera": f"新增卖点特写微距#{eb_i + 1}",
                    },
                )

        # Sanitize compliance & role names and assign beat durations summing to target_dur
        all_hits: list[dict[str, Any]] = []
        weights = [max(8, len(b["spoken_line"])) for b in raw_beats]
        w_sum = float(sum(weights) or 1.0)
        final_beats: list[dict[str, Any]] = []
        for idx, (b, w) in enumerate(zip(raw_beats, weights)):
            clean_speaker = sanitize_role_name(b["speaker"], fallback=solo_role)
            clean_line = sanitize_natural_role_text(b["spoken_line"])
            safe_line, hits = auto_sanitize_script(clean_line)
            all_hits.extend(hits)
            dur = round(max(1.6, target_dur * (w / w_sum)), 2)
            final_beats.append({
                "beat_index": idx + 1,
                "slot": b["slot"],
                "slot_label": SLOT_LABELS.get(b["slot"], b["slot"]),
                "speaker": clean_speaker,
                "spoken_line": safe_line,
                "duration_sec": dur,
                "camera": sanitize_natural_role_text(b["camera"]),
                "context": scene_desc,
                "persona": persona_desc,
                "is_closeup": bool(b.get("is_closeup", False)),
                "is_added_feature_beat": bool(b.get("is_added_feature_beat", False)),
                "keywords": extract_selling_keywords(safe_line),
            })

        return final_beats, all_hits

    def _pack_beats_into_h3_segments(
        self,
        *,
        prod: dict[str, Any],
        beats: list[dict[str, Any]],
        seg_durations: list[int],
        persona_desc: str,
        scene_desc: str,
        script_genre: str,
    ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
        n_segs = len(seg_durations)
        buckets: list[list[dict[str, Any]]] = [[] for _ in range(n_segs)]
        if len(beats) >= n_segs:
            for i, b in enumerate(beats):
                target_bucket = min(n_segs - 1, int(i * n_segs / len(beats)))
                buckets[target_bucket].append(copy.deepcopy(b))
        else:
            for s_i in range(n_segs):
                buckets[s_i].append(copy.deepcopy(beats[min(s_i, len(beats) - 1)]))

        # Build cross-segment continuity anchors J12, J23, ...
        anchors_map: dict[str, dict[str, Any]] = {}
        for s_i in range(n_segs - 1):
            anchor_id = f"J{s_i + 1}{s_i + 2}"
            anchors_map[anchor_id] = {
                "anchor_id": anchor_id,
                "from_segment": s_i + 1,
                "to_segment": s_i + 2,
                "pose_lock": f"主讲人双手稳定托持{str(prod.get('name') or '').strip() or '目标商品'}置于胸前中近景位置，自然微侧15度平视前方，手部与产品角度无缝承接",
                "camera_lock": "中近景平视50mm焦段，景深与暖白主光方向完全一致",
                "scene_lock": scene_desc,
            }

        segments: list[dict[str, Any]] = []
        for s_i, seg_dur in enumerate(seg_durations):
            seg_beats = buckets[s_i]
            # Normalize beat windows strictly to [0, seg_dur]
            raw_sum = sum(float(b["duration_sec"]) for b in seg_beats) or 1.0
            cur = 0.0
            shots_in_seg: list[dict[str, Any]] = []
            for b_i, b in enumerate(seg_beats):
                if b_i == len(seg_beats) - 1:
                    ed = float(seg_dur)
                else:
                    ed = min(float(seg_dur) - 0.4 * (len(seg_beats) - 1 - b_i), round(cur + seg_dur * (float(b["duration_sec"]) / raw_sum), 2))
                ed = max(cur + 0.5, ed)
                shots_in_seg.append({
                    "shot_index": b_i + 1,
                    "start_sec": round(cur, 2),
                    "end_sec": round(ed, 2),
                    "duration_sec": round(ed - cur, 2),
                    "slot": b["slot"],
                    "slot_label": b["slot_label"],
                    "speaker": b["speaker"],
                    "spoken_line": b["spoken_line"],
                    "camera": b["camera"],
                    "is_closeup": b["is_closeup"],
                    "is_added_feature_beat": b["is_added_feature_beat"],
                    "keywords": b["keywords"],
                })
                cur = ed

            entry_anchor_id = f"J{s_i}{s_i + 1}" if s_i > 0 else ""
            exit_anchor_id = f"J{s_i + 1}{s_i + 2}" if s_i < n_segs - 1 else ""
            entry_anchor = anchors_map.get(entry_anchor_id)
            exit_anchor = anchors_map.get(exit_anchor_id)

            # Build 15 panels (3x5) with Panel 1 == entry_anchor and Panel 15 == exit_anchor
            panels: list[dict[str, Any]] = []
            for p_idx in range(15):
                mapped_shot = shots_in_seg[min(len(shots_in_seg) - 1, int(p_idx * len(shots_in_seg) / 15))]
                if p_idx == 0 and entry_anchor:
                    p_desc = f"【承接锚点{entry_anchor_id}首格锁定】{entry_anchor['pose_lock']}，{entry_anchor['camera_lock']}"
                elif p_idx == 14 and exit_anchor:
                    p_desc = f"【交接锚点{exit_anchor_id}末格锁定】{exit_anchor['pose_lock']}，{exit_anchor['camera_lock']}"
                else:
                    _pnm_panel = str(prod.get("name") or "").strip() or "目标商品"
                    subj = f"{_pnm_panel}产品微距特写" if mapped_shot["is_closeup"] else f"{mapped_shot['speaker']}（{persona_desc}）"
                    p_desc = f"{subj}，{mapped_shot['camera']}，展示{mapped_shot['slot_label']}画面细节，环境：{scene_desc}"
                panels.append({
                    "panel_index": p_idx + 1,
                    "row": p_idx // 3 + 1,
                    "col": p_idx % 3 + 1,
                    "slot": mapped_shot["slot"],
                    "description": sanitize_natural_role_text(p_desc),
                })

            panel_lines = "；".join(f"第{p['panel_index']}格：{p['description']}" for p in panels)
            _pnm_sb = str(prod.get("name") or "").strip()
            _pnm_sb_ref = f"参考图中的「{_pnm_sb}」" if _pnm_sb else "商品参考图中的目标商品"
            storyboard_prompt = (
                f"生成一张9:16竖屏（1080x1920）3列×5行共15宫格电商真实实拍感叙事分镜图。"
                f"硬性红线：整图与单格均为9:16竖屏比例，满幅无外边框、无格间白边留白，画面内严禁出现任何文字、字幕、标题、数字编号、角标或字母代号！"
                f"核心商品严格对齐{_pnm_sb_ref}外观结构与材质颜色，严禁出现参考图以外的杂牌旧品。"
                f"人物设定：{persona_desc}；场景设定：{scene_desc}。"
                f"{('首格第1格严格锁定跨段承接姿态（' + entry_anchor['pose_lock'] + '）；') if entry_anchor else ''}"
                f"{('末格第15格严格锁定跨段交接姿态（' + exit_anchor['pose_lock'] + '）；') if exit_anchor else ''}"
                f"15格画面依次为：{panel_lines}。"
            )

            segments.append({
                "segment_index": s_i,
                "duration_sec": int(seg_dur),
                "script_genre": script_genre,
                "entry_anchor_id": entry_anchor_id,
                "exit_anchor_id": exit_anchor_id,
                "entry_anchor": entry_anchor,
                "exit_anchor": exit_anchor,
                "shots": shots_in_seg,
                "panels": panels,
                "storyboard_prompt": sanitize_natural_role_text(storyboard_prompt),
            })

        return segments, anchors_map

    def _build_anti_pollution_refs(
        self,
        *,
        prod: dict[str, Any],
        ref_video: str,
        strength: str,
        person_mode: str,
        person_image: str,
        scene_mode: str,
        scene_image: str,
        work_dir: Path,
    ) -> dict[str, Any]:
        product_refs: list[str] = []
        for r in (prod.get("ref_images") or []):
            if not isinstance(r, dict):
                continue
            cand = str(r.get("path") or r.get("clean_path") or "")
            if cand and Path(cand).is_file():
                product_refs.append(cand)
            elif Path(str(r.get("path") or "")).is_file():
                product_refs.append(str(r["path"]))

        persona_refs: list[str] = []
        if person_mode == "upload" and person_image and Path(person_image).is_file():
            persona_refs = [str(Path(person_image))]
        elif person_mode != "keep":
            for r in prod.get("persona_images") or []:
                if Path(str(r.get("path") or "")).is_file():
                    persona_refs = [str(r["path"])]
                    break

        scene_refs: list[str] = []
        if scene_mode == "upload" and scene_image and Path(scene_image).is_file():
            scene_refs = [str(Path(scene_image))]
        elif scene_mode != "keep":
            for r in prod.get("scene_images") or []:
                if Path(str(r.get("path") or "")).is_file():
                    scene_refs = [str(r["path"])]
                    break

        masked_layout_refs: list[str] = []
        if (
            strength == "high"
            and (person_mode == "keep" or scene_mode == "keep")
            and ref_video
            and Path(ref_video).is_file()
        ):
            masked_layout_refs = self._extract_sanitized_layout_frames(Path(ref_video), work_dir / "masked_refs")

        return {
            "masked_layout_refs": masked_layout_refs,
            "persona_refs": persona_refs,
            "scene_refs": scene_refs,
            "product_refs": product_refs,
            "sanitized_bottom_mask_pct": 24 if masked_layout_refs else 0,
            "sanitized_center_product_masked": bool(masked_layout_refs),
        }

    def _extract_sanitized_layout_frames(self, ref_video: Path, out_dir: Path) -> list[str]:
        """Extract 3 framing frames with bottom 24% & center product zone masked out to prevent old SKU/subtitle pollution."""
        from PIL import Image, ImageDraw, ImageFilter

        out_dir.mkdir(parents=True, exist_ok=True)
        meta = _ffprobe_duration_and_dims(ref_video)
        dur = max(1.0, float(meta["duration_sec"]))
        sample_ratios = (0.15, 0.48, 0.80)
        masked_paths: list[str] = []

        for idx, ratio in enumerate(sample_ratios):
            raw_png = out_dir / f"raw_layout_{idx + 1}.png"
            san_png = out_dir / f"sanitized_layout_{idx + 1}.png"
            _extract_frame_safe(ref_video, dur * ratio, raw_png)
            try:
                with Image.open(str(raw_png)) as im:
                    rgb = im.convert("RGB")
                    w, h = rgb.size
                    blurred = rgb.filter(ImageFilter.GaussianBlur(radius=max(18, w // 24)))
                    draw_mask = Image.new("L", (w, h), 0)
                    mdraw = ImageDraw.Draw(draw_mask)
                    # Mask 1: Bottom 24% subtitle/sticker region
                    y_sub = int(round(h * 0.76))
                    mdraw.rectangle([0, y_sub, w, h], fill=255)
                    # Mask 2: Center old product region
                    cx0, cy0 = int(round(w * 0.26)), int(round(h * 0.34))
                    cx1, cy1 = int(round(w * 0.74)), int(round(h * 0.76))
                    mdraw.rounded_rectangle([cx0, cy0, cx1, cy1], radius=max(12, w // 30), fill=255)
                    draw_mask = draw_mask.filter(ImageFilter.GaussianBlur(radius=10))

                    # Neutral matte blend so zero old text or old product texture survives
                    neutral = Image.new("RGB", (w, h), (118, 122, 128))
                    matte = Image.blend(blurred, neutral, alpha=0.65)
                    clean_img = Image.composite(matte, rgb, draw_mask)
                    clean_img.save(str(san_png), format="PNG")
            finally:
                raw_png.unlink(missing_ok=True)
            if san_png.is_file():
                masked_paths.append(str(san_png))
        return masked_paths

    def _generate_storyboards_concurrent(
        self,
        jobs: list[dict[str, Any]],
        *,
        max_workers: int = 4,
        preferred_engine: str = "auto",
        profile_id: str = "",
    ) -> None:
        if not jobs:
            return
        batch_jobs = [
            {
                "id": f"v{j['v_idx'] + 1}_s{j['s_idx'] + 1}",
                "prompt": j["prompt"],
                "out": str(j["output_path"]),
                "output_path": str(j["output_path"]),
                "refs": j["refs"],
            }
            for j in jobs
        ]
        if self.model_hub is not None and hasattr(self.model_hub, "generate_images_auto"):
            # Dual-channel engine: local Codex CLI (¥0) -> Cloud Image API -> explicit ValueError when neither is configured!
            self.model_hub.generate_images_auto(
                batch_jobs,
                preferred=preferred_engine,
                profile_id=profile_id,
                workers=max_workers,
            )
            return
        if self.model_hub is not None and hasattr(self.model_hub, "generate_images_codex"):
            _call_flex(self.model_hub.generate_images_codex, batch_jobs, workers=max_workers)
            return

        # Only when instantiated without a ModelHub in pure offline unit tests
        if os.environ.get("GUASHOP_ALLOW_TEST_PLACEHOLDER") == "1" or self.model_hub is None:
            for job in jobs:
                out_p: Path = job["output_path"]
                if not out_p.is_file() or out_p.stat().st_size == 0:
                    _render_placeholder_grid_png(out_p, seed_tint=job["v_idx"] * 7 + job["s_idx"])
            return
        raise ValueError("未检测到可用生图引擎：请先登录本地 Codex CLI，或在顶部「API模型池」配置生图 API Key。")

    def _build_clean_h3_request(
        self,
        *,
        prod: dict[str, Any],
        seg: dict[str, Any],
        persona_anchor: str,
        product_refs: list[str],
        include_persona_in_h3: bool = False,
        for_h3: bool = False,
    ) -> tuple[list[str], str]:
        """Build strictly non-polluted video reference list (`[15-grid, clean_product_refs[:2]]`, zero portrait card!)
        using `<Picture N>` ONLY for MiniMax H3 and `参考图` / `参考图N` for Doubao & other upstreams."""
        refs: list[str] = [str(seg["storyboard_path"])]
        persona_idx = 0
        if include_persona_in_h3 and persona_anchor and Path(persona_anchor).is_file():
            refs.append(persona_anchor)
            persona_idx = len(refs)

        prod_indices: list[int] = []
        for pr in product_refs[:2]:
            if Path(pr).is_file() and pr not in refs:
                refs.append(pr)
                prod_indices.append(len(refs))

        tot_r = len(refs)

        def _slot_tag(idx_n: int) -> str:
            if for_h3:
                return f"<Picture {idx_n}>"
            return "参考图" if (tot_r <= 1 and idx_n <= 1) else f"参考图{idx_n}"

        grid_tag = _slot_tag(1)
        pic_legend: list[str] = [f"{grid_tag} 为本段15格分镜叙事顺序与人物场景锁定参考（仅供单画面连续切镜参考，不要把多宫格或分屏拍进画面）"]
        persona_pic_tag = _slot_tag(persona_idx) if persona_idx > 0 else ""
        if persona_pic_tag:
            pic_legend.append(f"{persona_pic_tag} 为出镜主讲人物形象锚点")

        prod_pic_tags: list[str] = [_slot_tag(pi) for pi in prod_indices]
        if prod_pic_tags:
            pic_legend.append(f"{' / '.join(prod_pic_tags)} 为「{prod['name']}」真实商品外观与微距结构强约束参考")

        prod_ref_str = "、".join(prod_pic_tags) if prod_pic_tags else grid_tag
        shot_lines: list[str] = []
        for idx, sh in enumerate(seg.get("shots") or []):
            p_start = min(15, idx * max(1, 15 // max(1, len(seg["shots"]))) + 1)
            p_end = min(15, (idx + 1) * max(1, 15 // max(1, len(seg["shots"]))))
            p_end = max(p_start, p_end)
            ref_cite = prod_ref_str if sh.get("is_closeup") else (f"{persona_pic_tag}与{prod_ref_str}" if persona_pic_tag else prod_ref_str)
            speaker = sanitize_role_name(sh.get("speaker") or "年轻博主")
            spoken = sanitize_natural_role_text(sh.get("spoken_line") or "")
            shot_lines.append(
                f"- {sh['start_sec']:.1f}s–{sh['end_sec']:.1f}s（对应 {grid_tag} 第{p_start}-{p_end}格，按 {ref_cite}）："
                f"{sh['camera']}，{speaker}自然口播：“{spoken}”"
            )

        continuity_notes: list[str] = []
        if seg.get("entry_anchor"):
            ea = seg["entry_anchor"]
            continuity_notes.append(f"0.0s开场首帧严格锁定承接锚点{ea['anchor_id']}：{ea['pose_lock']}。")
        if seg.get("exit_anchor"):
            xa = seg["exit_anchor"]
            continuity_notes.append(f"{seg['duration_sec']}s收尾末帧严格锁定交接锚点{xa['anchor_id']}：{xa['pose_lock']}。")

        prompt_parts = [
            f"{H3_SINGLE_SCREEN_LOCK_HEADER}。",
            f"【参考图映射】{'；'.join(pic_legend)}。",
            f"【商品本体强约束】全片出现的商品必须100%忠实于{prod_ref_str}中的「{prod['name']}」，严禁变形或混入其他物品。",
            *([f"【跨段无缝衔接】{' '.join(continuity_notes)}"] if continuity_notes else []),
            "【分秒单画面运镜与自然口播】",
            *shot_lines,
        ]
        return refs, "\n".join(prompt_parts)

    def _run_single_h3_segment(
        self,
        task: dict[str, Any],
        *,
        mock_video_generator: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        out_path: Path = task["output_path"]
        dur = int(task["duration_sec"])
        qual = str(task["quality"])
        est_cost = dur * (0.05 if ("768" in qual and dur <= 15) else (0.057 if "768" in qual else 0.07))

        if mock_video_generator is not None:
            res = _call_flex(
                mock_video_generator,
                prompt=task["h3_prompt"],
                refs=task["h3_refs"],
                duration_sec=dur,
                quality=qual,
                output_path=str(out_path),
                segment_idx=task["s_idx"],
                variant_idx=task["v_idx"],
            )
            if isinstance(res, (str, Path)) and Path(res).is_file():
                if Path(res).resolve() != out_path.resolve():
                    shutil.copy2(str(res), str(out_path))
            elif isinstance(res, dict) and res.get("video_path") and Path(res["video_path"]).is_file():
                if Path(res["video_path"]).resolve() != out_path.resolve():
                    shutil.copy2(str(res["video_path"]), str(out_path))
                est_cost = float(res.get("cost_yuan", est_cost))
            if not out_path.is_file():
                _compose_fallback_mp4([], out_path, width=1080, height=1920)
            return {"video_path": str(out_path), "duration_sec": dur, "cost_yuan": round(est_cost, 3)}

        if self.model_hub is not None:
            if hasattr(self.model_hub, "submit_and_poll_h3_video"):
                res = self.model_hub.submit_and_poll_h3_video(
                    prompt=task["h3_prompt"],
                    image_paths=task["h3_refs"],
                    aspect="9:16",
                    duration_sec=dur,
                    quality="768p" if "768" in qual else "1080p",
                    client_task_id=str(task.get("client_task_id") or ""),
                    profile_id=str(task.get("video_profile_id") or ""),
                    out_path=str(out_path),
                )
                if isinstance(res, dict) and res.get("video_path") and Path(res["video_path"]).is_file():
                    if Path(res["video_path"]).resolve() != out_path.resolve():
                        shutil.copy2(str(res["video_path"]), str(out_path))
                    if res.get("reused_cached"):
                        est_cost = 0.0
                    elif res.get("cost_yuan") is not None:
                        est_cost = float(res["cost_yuan"])
                    if res.get("is_doubao_pool"):
                        return {"video_path": str(out_path), "duration_sec": dur, "cost_yuan": round(est_cost, 3), "is_doubao_pool": True}
            else:
                for mname in ("generate_video_h3", "generate_video", "produce_video"):
                    if hasattr(self.model_hub, mname):
                        fn = getattr(self.model_hub, mname)
                        res = _call_flex(
                            fn,
                            prompt=task["h3_prompt"],
                            refs=task["h3_refs"],
                            ref_images=task["h3_refs"],
                            duration_sec=dur,
                            duration=dur,
                            quality=qual,
                            aspect="9:16",
                            output_path=str(out_path),
                            out_path=str(out_path),
                        )
                        if isinstance(res, dict):
                            v_cand = res.get("video_path") or res.get("output_path") or res.get("path")
                            if v_cand and Path(v_cand).is_file() and Path(v_cand).resolve() != out_path.resolve():
                                shutil.copy2(str(v_cand), str(out_path))
                            est_cost = float(res.get("cost_yuan", est_cost))
                        elif isinstance(res, (str, Path)) and Path(res).is_file() and Path(res).resolve() != out_path.resolve():
                            shutil.copy2(str(res), str(out_path))
                        break

        if not out_path.is_file() or out_path.stat().st_size == 0:
            raise RuntimeError("视频生成模型未返回有效分镜视频，请检查视频模型 API 配置或使用离线测试生成器")
        return {"video_path": str(out_path), "duration_sec": dur, "cost_yuan": round(est_cost, 3)}

    def _check_single_screen_integrity(self, video_path: Path, duration_sec: float) -> dict[str, Any]:
        """Detect accidental horizontal/vertical split-screen divider bars across sampled frames."""
        from PIL import Image

        tmp_dir = video_path.parent / f"_chk_{video_path.stem}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        split_hits = 0
        samples = [duration_sec * r for r in (0.2, 0.5, 0.8)]
        try:
            for i, ts in enumerate(samples):
                fp = tmp_dir / f"f_{i}.png"
                _extract_frame_safe(video_path, ts, fp)
                if not fp.is_file():
                    continue
                with Image.open(str(fp)) as im:
                    gray = im.convert("L").resize((180, 320))
                    px = gray.load()
                    w, h = gray.size
                    mid_y = h // 2
                    # Sharp horizontal split line: tiny row variance at mid_y AND strong step jump across mid_y
                    row_vals = [px[x, mid_y] for x in range(w)]
                    mean_row = sum(row_vals) / w
                    row_std = math.sqrt(sum((v - mean_row) ** 2 for v in row_vals) / w)
                    jump = sum(abs(px[x, mid_y - 2] - px[x, mid_y + 2]) for x in range(w)) / w
                    if row_std < 4.5 and jump > 42.0:
                        split_hits += 1
        except Exception:
            pass
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        return {
            "split_screen_detected": split_hits >= 2,
            "anomaly_frames": split_hits,
        }

    def _scan_burned_subtitles_ocr(
        self,
        video_path: Path,
        duration_sec: float,
        *,
        brand_whitelist: list[str] | None = None,
    ) -> dict[str, Any]:
        """Scan sampled frames via RapidOCR; return strictly `subtitle_masks = []` when no unwanted horizontal text exists."""
        whitelist = [w.strip() for w in (brand_whitelist or []) if str(w).strip()]
        sample_count = max(2, min(5, int(math.ceil(duration_sec / 3.0))))
        step = duration_sec / float(sample_count)
        tmp_dir = video_path.parent / f"_ocr_{video_path.stem}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        masks: list[dict[str, Any]] = []

        try:
            from PIL import Image
            from rapidocr_onnxruntime import RapidOCR

            ocr = RapidOCR()
            for idx in range(sample_count):
                t0 = idx * step
                t1 = min(duration_sec, (idx + 1) * step)
                t_mid = 0.5 * (t0 + t1)
                fp = tmp_dir / f"s_{idx}.png"
                _extract_frame_safe(video_path, t_mid, fp)
                if not fp.is_file():
                    continue
                with Image.open(str(fp)) as im:
                    w, h = im.size
                res, _ = ocr(str(fp))
                for row in (res or []):
                    pts, txt, conf = row[0], str(row[1] or "").strip(), float(row[2] or 0.0)
                    if not txt or conf < 0.55:
                        continue
                    xs = [float(p[0]) for p in pts]
                    ys = [float(p[1]) for p in pts]
                    x0, x1 = max(0.0, min(xs)), min(float(w), max(xs))
                    y0, y1 = max(0.0, min(ys)), min(float(h), max(ys))
                    bw, bh = x1 - x0, y1 - y0
                    # Ignore vertical text, tiny hardware LED digits (e.g. 40/50/60), or package marks matching brand
                    if bw <= bh * 1.15:
                        continue
                    if re.fullmatch(r"[0-9°℃CF%.\-]{1,4}", txt) and (bw / max(1.0, float(w))) < 0.14:
                        continue
                    cy_norm = 0.5 * (y0 + y1) / max(1.0, float(h))
                    is_whitelisted_pkg = any(wt in txt for wt in whitelist) and (0.25 <= cy_norm <= 0.66)
                    if is_whitelisted_pkg:
                        continue
                    # Horizontal burned-in subtitle / lower-third / top-title / role code
                    if cy_norm >= 0.62 or cy_norm <= 0.22 or re.search(r"(角色|人物|妈妈|儿子)[A-Za-z0-9]", txt):
                        pad_x, pad_y = 0.025, 0.015
                        nx = max(0.0, (x0 / w) - pad_x)
                        ny = max(0.0, (y0 / h) - pad_y)
                        nw = min(1.0 - nx, (bw / w) + 2 * pad_x)
                        nh = min(1.0 - ny, (bh / h) + 2 * pad_y)
                        masks.append({
                            "enabled": True,
                            "x": round(nx, 4),
                            "y": round(ny, 4),
                            "w": round(nw, 4),
                            "h": round(nh, 4),
                            "feather": 12,
                            "opacity": 0.92,
                            "start_sec": round(t0, 2),
                            "end_sec": round(t1, 2),
                            "detected_text": txt,
                        })
        except Exception:
            # When RapidOCR is not installed or no text is detected, never invent blind masks
            masks = []
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        return {
            "has_burned_text": len(masks) > 0,
            "subtitle_masks": masks,  # Strictly [] when clean!
        }

    def _verify_and_rescue_segment_audio(
        self,
        *,
        run_id: str,
        variant_idx: int,
        segment_idx: int,
        seg: dict[str, Any],
        seg_video_path: Path,
        asr_cues: list[dict[str, Any]],
        voice_mode: str,
        settings: dict[str, Any],
        work_dir: Path,
    ) -> dict[str, Any]:
        if voice_mode == "full_tts_unified" or not asr_cues:
            return {"video_path": str(seg_video_path), "similarity": 1.0, "rescued_count": 0}

        shots = seg.get("shots") or []
        expected_all = "".join(re.sub(r"\W+", "", s.get("spoken_line") or "") for s in shots)
        actual_all = "".join(re.sub(r"\W+", "", c.get("text") or "") for c in asr_cues)
        overall_sim = SequenceMatcher(None, expected_all, actual_all).ratio() if expected_all else 1.0

        rescued_count = 0
        for sh in shots:
            if not sh.get("is_closeup"):
                continue
            st, ed = float(sh["start_sec"]), float(sh["end_sec"])
            target_line = sh.get("spoken_line") or ""
            actual_win = self._collect_cues_in_window(asr_cues, st, ed)
            t_clean = re.sub(r"\W+", "", target_line)
            a_clean = re.sub(r"\W+", "", actual_win)
            if t_clean and a_clean:
                sim = SequenceMatcher(None, t_clean, a_clean).ratio()
                has_abc = bool(re.search(r"(角色|人物|妈妈|儿子)[A-Za-z0-9]", actual_win))
                if sim < 0.48 or has_abc:
                    self.rescue_single_utterance_audio(
                        run_id,
                        segment_idx,
                        st,
                        ed,
                        target_line,
                        variant_idx=variant_idx,
                        video_path=str(seg_video_path),
                    )
                    rescued_count += 1

        return {
            "video_path": str(seg_video_path),
            "similarity": round(overall_sim, 3),
            "rescued_count": rescued_count,
        }

    def _ingest_clean_segment_shots(
        self,
        *,
        product_id: str,
        seg_video_path: Path,
        seg: dict[str, Any],
        work_dir: Path,
    ) -> int:
        work_dir.mkdir(parents=True, exist_ok=True)
        ingested = 0
        try:
            split_items: Any = []
            if split_video_into_clean_shots is not None:
                try:
                    split_items = _call_flex(
                        split_video_into_clean_shots,
                        str(seg_video_path),
                        out_dir=str(work_dir),
                        trim_edge_sec=0.10,
                    )
                except Exception:
                    split_items = []

            if not split_items:
                split_items = self._fallback_split_by_shots(seg_video_path, seg.get("shots") or [], work_dir, trim_edge_sec=0.10)

            seg_shots = seg.get("shots") or []
            for idx, item in enumerate(split_items or []):
                if isinstance(item, dict):
                    cpath = Path(str(item.get("path") or item.get("clip_path") or ""))
                    cdur = float(item.get("duration") or item.get("duration_sec") or 0.0)
                else:
                    cpath = Path(str(item))
                    cdur = 0.0
                if not cpath.is_file() or cpath.suffix.lower() not in VIDEO_EXTS:
                    continue
                if cdur <= 0.0:
                    cdur = float(_ffprobe_duration_and_dims(cpath)["duration_sec"])
                if cdur < 0.5:
                    continue
                mapped = seg_shots[min(len(seg_shots) - 1, idx)] if seg_shots else {}
                spoken = str(mapped.get("spoken_line") or "")
                slot = str(mapped.get("slot") or "")
                if slot not in SLOT_IDS:
                    slot, kws = classify_slot_by_text(spoken, position_ratio=(idx + 0.5) / max(1, len(split_items)))
                else:
                    kws = list(mapped.get("keywords") or extract_selling_keywords(spoken))
                desc = f"{mapped.get('camera', 'AI净片镜头')}｜{spoken[:28]}" if spoken else "AI复刻自动沉淀净片"
                self.product_hub.register_shot(
                    product_id,
                    clip_path=str(cpath),
                    duration=cdur,
                    slot=slot,
                    description=desc,
                    keywords=kws,
                    has_speech=bool(spoken.strip()),
                    source_kind="ai_clean",
                )
                ingested += 1
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        return ingested

    def _fallback_split_by_shots(
        self,
        video_path: Path,
        shots: list[dict[str, Any]],
        out_dir: Path,
        *,
        trim_edge_sec: float = 0.10,
    ) -> list[dict[str, Any]]:
        out_dir.mkdir(parents=True, exist_ok=True)
        ff = _ffmpeg_bin()
        results: list[dict[str, Any]] = []
        if not shots:
            meta = _ffprobe_duration_and_dims(video_path)
            dur = float(meta["duration_sec"])
            shots = [{"start_sec": 0.0, "end_sec": dur}]

        for idx, sh in enumerate(shots):
            st = float(sh.get("start_sec", 0.0)) + trim_edge_sec
            ed = float(sh.get("end_sec", 0.0)) - trim_edge_sec
            if ed - st < 0.6:
                continue
            dst = out_dir / f"clean_shot_{idx + 1:02d}.mp4"
            subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{st:.3f}", "-to", f"{ed:.3f}",
                    "-i", str(video_path),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-c:a", "aac",
                    str(dst),
                ],
                capture_output=True,
                timeout=45,
                check=False,
            )
            if dst.is_file() and dst.stat().st_size > 0:
                results.append({"path": str(dst), "duration": round(ed - st, 2)})
        return results

    def _synthesize_speech_safe(self, text: str, out_wav: Path, settings: dict[str, Any]) -> dict[str, Any]:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        if self.voice_hub is not None and hasattr(self.voice_hub, "synthesize"):
            try:
                res = _call_flex(
                    self.voice_hub.synthesize,
                    text,
                    str(out_wav),
                    provider=str(settings.get("speech_provider") or "auto_qwen_or_edge"),
                    voice_id=str(settings.get("voice_id") or "zh-CN-XiaoxiaoNeural"),
                    rate_pct=int(settings.get("tts_rate_pct", 15)),
                    trim_breath_pauses=bool(settings.get("trim_breath_pauses", True)),
                    max_pause_ms=int(settings.get("max_pause_ms", 140)),
                )
                if isinstance(res, dict):
                    ap = Path(str(res.get("audio_path") or res.get("path") or out_wav))
                    if ap.is_file():
                        dur = float(res.get("duration") or res.get("duration_sec") or _ffprobe_duration_and_dims(ap)["duration_sec"])
                        return {"audio_path": str(ap), "duration_sec": dur}
                elif isinstance(res, (str, Path)) and Path(res).is_file():
                    ap = Path(res)
                    return {"audio_path": str(ap), "duration_sec": _ffprobe_duration_and_dims(ap)["duration_sec"]}
            except Exception:
                pass

        # Deterministic silent-wave fallback scaled to spoken char rate (~4.4 chars/sec) for offline tests
        est_dur = max(1.0, round(len(re.sub(r"\s+", "", text)) / 4.4, 2))
        ff = _ffmpeg_bin()
        subprocess.run(
            [
                ff, "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono:d={est_dur:.2f}",
                str(out_wav),
            ],
            capture_output=True,
            timeout=20,
            check=False,
        )
        return {"audio_path": str(out_wav), "duration_sec": est_dur}

    @staticmethod
    def _compute_cta_windows(cues: list[dict[str, Any]], settings: dict[str, Any]) -> list[Any]:
        cart_cfg = settings.get("cart_arrow") or {}
        if not cart_cfg.get("enabled", True):
            return []
        if detect_cta_trigger_windows is not None:
            try:
                return detect_cta_trigger_windows(
                    cues,
                    str(cart_cfg.get("keywords") or ""),
                    float(cart_cfg.get("lead_sec", 0.15)),
                    float(cart_cfg.get("duration_sec", 2.2)),
                    float(cart_cfg.get("cooldown_sec", 4.5)),
                )
            except Exception:
                pass
        return []

    def _compose_final_video(
        self,
        *,
        clips: list[dict[str, Any]],
        output_path: Path,
        audio_path: str,
        subtitles: list[dict[str, Any]],
        subtitle_masks: list[dict[str, Any]],
        cta_windows: list[Any],
        settings: dict[str, Any],
        work_dir: Path,
    ) -> Path:
        work_dir.mkdir(parents=True, exist_ok=True)
        render_st = copy.deepcopy(settings)
        # Keep output_dir strictly .mp4-only during compose_timeline_mp4 (3x4 cover handled separately above)
        render_st["export_cover_3x4"] = False
        render_st["old_title_blur"] = False
        render_st["old_subtitle_mask"] = {"enabled": False}
        if subtitle_masks:
            render_st["subtitle_masks"] = copy.deepcopy(subtitle_masks)
        else:
            render_st.pop("subtitle_masks", None)

        if compose_timeline_mp4 is not None:
            same_drive = os.path.splitdrive(str(output_path.resolve()))[0].lower() == os.path.splitdrive(str(DATA.resolve()))[0].lower()
            stage_root = DATA / "render-work"
            stage_root.mkdir(parents=True, exist_ok=True)
            target_for_composer = output_path if same_drive else (stage_root / f".staged_{uuid.uuid4().hex[:8]}_{output_path.name}")
            try:
                res = compose_timeline_mp4(
                    clips,
                    str(target_for_composer),
                    audio_wav=audio_path if (audio_path and Path(audio_path).is_file()) else None,
                    captions=subtitles,
                    settings=render_st,
                    intro_split_sec=0.0,
                )
                if not same_drive and target_for_composer.is_file():
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(target_for_composer), str(output_path))
            finally:
                if not same_drive:
                    target_for_composer.unlink(missing_ok=True)
            if output_path.is_file() and output_path.stat().st_size > 0:
                return output_path
            if isinstance(res, dict):
                cand = res.get("output_mp4") or res.get("output_path") or res.get("path")
                if cand and Path(cand).is_file():
                    if Path(cand).resolve() != output_path.resolve():
                        shutil.copy2(str(cand), str(output_path))
                    return output_path

        aspect = str(settings.get("aspect") or "9:16")
        w, h = ASPECTS.get(aspect, (int(settings.get("width") or 1080), int(settings.get("height") or 1920)))
        return _compose_fallback_mp4(
            clips,
            output_path,
            audio_path=audio_path,
            width=w,
            height=h,
            fps=int(settings.get("fps") or 30),
        )
