"""Smart E-Commerce Remix, Video Illustration, Video Story & JianYing Pro Draft Engine (`remix_engine.py`).

Covers:
  - Module 3【智能混剪】:
      1) `formula_6`     — 6-step semantic shot-matched e-commerce remix
      2) `keep_intro_xy` — Lock arbitrary `[keep_start_sec, keep_end_sec]` intro (source-only mask/blur/watermark) + body remix
      3) `folder_batch`  — Batch fission across a folder of source videos with title rotation & resume skip
      4) `horse_race_3s` — Lock identical body narration & shots while swapping `N` opening 3s hook lines + hook shots
  - Module 4【带货视频插画】: 100% original voiceover preserved + staggered ~75% semantic cutaway (`fullscreen` / `pip_card`),
      capping continuous source exposure `<= 5.0s`.
  - Module 5【视频图文】: Optional dynamic intro video + product images / auto-sliced 3×3 9:16 storyboard panels with smooth Ken Burns.
  - JianYing Pro Draft Exporter (`draft_content.json` + `draft_meta_info.json` + copied SDR media).
  - External Real-Shot Video Ingestion (`split_video_into_clean_shots` + `classify_slot_by_text` -> `ProductHub`).
  - Immediate Per-Item Ephemeral Cache Cleanup inside every batch item's `try...finally`.
"""
from __future__ import annotations

import copy
import inspect
import json
import math
import os
from pathlib import Path
import re
import shutil
import time
import uuid
from typing import Any, Callable

from .compliance import auto_sanitize_script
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
from .media_engine import (
    SDR_COLOR_TAGS as MEDIA_SDR_TAGS,
    detect_scene_cuts,
    extract_thumbnail,
    managed_temp_workdir,
    probe_media,
    render_cover_image,
    run_ffmpeg,
    split_video_into_clean_shots,
    strip_metadata_and_embed_cover,
    video_encode_args,
)
from .product_hub import ProductHub, classify_slot_by_text, extract_selling_keywords

try:
    from .media_engine import compose_timeline_mp4
except ImportError:
    from .overlays import compose_timeline_mp4
from .overlays import detect_cta_trigger_windows, detect_watermark_boxes_cached
from .providers import ModelHub
from .voice_hub import VoiceHub


def _resolve_composer() -> Callable[..., Any] | None:
    return compose_timeline_mp4


def _call_flex(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args, **kwargs)
    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(*args, **kwargs)

    alias_groups: tuple[tuple[str, ...], ...] = (
        ("output_path", "out_path", "out_mp4", "out_wav", "dst_path", "target_path"),
        ("video_path", "src_path", "input_path", "media_path", "path"),
        ("out_dir", "output_dir", "target_dir", "work_dir", "workdir"),
        ("audio_path", "narration_path", "voice_path", "wav_path"),
        ("subtitles", "subtitle_cues", "cues", "captions"),
        ("subtitle_masks", "masks", "blur_masks"),
        ("clips", "timeline_clips", "segments", "video_clips"),
        ("script_text", "reference_text", "transcript"),
    )
    pos_names = [
        name
        for name, p in list(params.items())[: len(args)]
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    mapped: dict[str, Any] = {}
    for k, v in kwargs.items():
        if k in params and k not in pos_names:
            mapped[k] = v
            continue
        for grp in alias_groups:
            if k in grp:
                for cand in grp:
                    if cand in params and cand not in pos_names and cand not in mapped:
                        mapped[cand] = v
                        break
                break
    return fn(*args, **mapped)


def extract_locked_numbers(texts: list[str]) -> list[str]:
    """Extract core product numbers/specs that must remain locked across copywriting fission."""
    found: list[str] = []
    pat = re.compile(
        r"(\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)*\s*(?:度|℃|档|秒|分钟|小时|天|倍|毫安|mAh|W|w|g|克|斤|米|层|双|套|件|只|片))"
    )
    for t in texts:
        for m in pat.finditer(str(t or "")):
            tok = re.sub(r"\s+", "", m.group(1))
            if tok and tok not in found:
                found.append(tok)
    return found[:6]


def slice_3x3_storyboard_grid(image_path: str | Path, out_dir: str | Path, *, target_panel_width: int = 540) -> list[str]:
    """Slice a 9:16 3×3 storyboard composite image into 9 exact even-pixel 9:16 panels."""
    from PIL import Image, ImageOps

    src = Path(image_path).resolve(strict=True)
    dest_dir = Path(out_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    pw = max(180, (int(target_panel_width) // 18) * 18)
    ph = (pw * 16) // 9
    if pw % 2 != 0:
        pw += 1
    if ph % 2 != 0:
        ph += 1

    out_paths: list[str] = []
    with Image.open(src) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
        w, h = rgb.size
        for r in range(3):
            for c in range(3):
                x0 = int(round(c * w / 3.0))
                x1 = int(round((c + 1) * w / 3.0))
                y0 = int(round(r * h / 3.0))
                y1 = int(round((r + 1) * h / 3.0))
                # Shave 1px internal seam edge if grid is high-res
                if w >= 540 and h >= 960:
                    x0 += 1 if c > 0 else 0
                    x1 -= 1 if c < 2 else 0
                    y0 += 1 if r > 0 else 0
                    y1 -= 1 if r < 2 else 0
                cell = rgb.crop((x0, y0, max(x0 + 8, x1), max(y0 + 8, y1)))
                fitted = ImageOps.fit(cell, (pw, ph), method=Image.Resampling.LANCZOS)
                panel_p = dest_dir / f"panel_{r * 3 + c + 1:02d}.png"
                fitted.save(panel_p, format="PNG")
                out_paths.append(str(panel_p.resolve()))
    return out_paths


def is_likely_3x3_grid_image(image_path: str | Path, *, explicit_flag: bool | None = None) -> bool:
    """Detect whether an input image is a 3×3 9:16 storyboard grid via flag, filename, or 1/3 seam jump."""
    if explicit_flag is not None:
        return bool(explicit_flag)
    p = Path(image_path)
    low = p.stem.lower()
    if any(tok in low for tok in ("3x3", "3×3", "9grid", "grid9", "grid_3x3", "九宫格", "9宫格", "storyboard_9")):
        return True
    try:
        from PIL import Image, ImageOps
        import numpy as np

        with Image.open(p) as im:
            gray = np.asarray(ImageOps.exif_transpose(im).convert("L"), dtype=np.float32)
        h, w = gray.shape
        if w < 360 or h < 640:
            return False
        aspect = w / float(h)
        if not (0.48 <= aspect <= 0.66):
            return False
        vx1, vx2 = w // 3, (2 * w) // 3
        hy1, hy2 = h // 3, (2 * h) // 3
        seam_v = 0.5 * (float(np.mean(np.abs(gray[:, vx1] - gray[:, vx1 - 1]))) + float(np.mean(np.abs(gray[:, vx2] - gray[:, vx2 - 1]))))
        inner_v = 0.5 * (float(np.mean(np.abs(gray[:, w // 6] - gray[:, w // 6 - 1]))) + float(np.mean(np.abs(gray[:, w // 2] - gray[:, w // 2 - 1]))))
        seam_h = 0.5 * (float(np.mean(np.abs(gray[hy1, :] - gray[hy1 - 1, :]))) + float(np.mean(np.abs(gray[hy2, :] - gray[hy2 - 1, :]))))
        inner_h = 0.5 * (float(np.mean(np.abs(gray[h // 6, :] - gray[h // 6 - 1, :]))) + float(np.mean(np.abs(gray[h // 2, :] - gray[h // 2 - 1, :]))))
        return (seam_v > max(12.0, inner_v * 1.65)) and (seam_h > max(12.0, inner_h * 1.65))
    except Exception:
        return False


class RemixEngine:
    """Executes Smart Remix, Video Illustration, Video Story, JianYing Pro Draft Export, and Shot Library Ingestion."""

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

    def _resolve_product(self, product_id: str) -> dict[str, Any]:
        prod = self.product_hub.get_product(product_id) if product_id else None
        if not prod:
            prod = self.product_hub.get_active_product()
        if not prod:
            raise ValueError("未找到当前商品档案，请先新建或选择商品")
        return prod

    def check_shot_pool_readiness(self, product_id: str) -> dict[str, Any]:
        """Check whether the active product has real video shots in its 6-slot library before Remix/Illustration."""
        prod = self._resolve_product(product_id)
        shots = [s for s in (prod.get("shots") or []) if Path(str(s.get("path") or "")).is_file()]
        slot_counts = {s_id: 0 for s_id in SLOT_IDS}
        for s in shots:
            sid = str(s.get("slot") or "")
            if sid in slot_counts:
                slot_counts[sid] += 1
        covered = [s for s in SLOT_IDS if slot_counts[s] > 0]
        missing = [s for s in SLOT_IDS if slot_counts[s] == 0]
        total = len(shots)
        if total == 0:
            msg = (
                f"当前商品「{prod['name']}」6槽位镜头库为 0 条视频镜头！"
                "请先在第1步拖入手机实拍视频自动拆镜入库，或先用「AI爆款复刻 / AI脚本直生」生成 1 条视频自动沉淀净片镜头，"
                "也可切换到「零视频费 AI 九宫格图文」玩法直接生图成片。"
            )
        else:
            msg = f"当前已就绪 {total} 条实拍/AI净片镜头，覆盖 {len(covered)}/6 个黄金带货槽位。"
        return {
            "ok": True,
            "product_id": prod["id"],
            "product_name": prod["name"],
            "ready": total > 0,
            "total_shots": total,
            "slot_counts": slot_counts,
            "covered_slots": covered,
            "missing_slots": missing,
            "message": msg,
        }

    def generate_story_3x3_grid(
        self,
        product_id: str,
        *,
        narration_text: str = "",
        persona_preset: str = "mom_warm",
        scene_preset: str = "cozy_home",
        custom_instruction: str = "",
        preferred_engine: str = "auto",
        profile_id: str = "",
        _mock_grid_path: str = "",
    ) -> dict[str, Any]:
        """Generate a seamless borderless textless 9:16 3×3 (9-panel) e-commerce story grid image for Video Story mode."""
        from .clone_studio import PERSONA_PRESETS, SCENE_PRESETS, sanitize_natural_role_text

        prod = self._resolve_product(product_id)
        pdir = self.product_hub.product_dir(prod["id"])
        grids_dir = pdir / "story_grids"
        grids_dir.mkdir(parents=True, exist_ok=True)
        out_png = grids_dir / f"story_3x3_{uuid.uuid4().hex[:8]}.png"

        script = str(narration_text or "").strip()
        if not script:
            script = self.fission_copywriting(prod["id"], count=1)["scripts"][0]
        safe_script, hits = auto_sanitize_script(sanitize_natural_role_text(script))
        sents = [s.strip() for s in re.split(r"[。！？!?；;\n]+", safe_script) if s.strip()]

        p_desc = PERSONA_PRESETS.get(persona_preset, PERSONA_PRESETS["mom_warm"])["prompt"]
        s_desc = SCENE_PRESETS.get(scene_preset, SCENE_PRESETS["cozy_home"])["prompt"]
        pts = list(prod.get("selling_points") or ["核心升级结构", "高密耐用材质", "贴心细节体验"])
        panel_specs = [
            f"第1格（痛点开场）：{p_desc}在{s_desc}遇到日常痛点，神态真实自然",
            f"第2格（问题特写）：近距离抓拍使用普通旧款的不便细节",
            f"第3格（主角登场）：双手拿出「{prod['name']}」，展示整体高颜值外观",
            f"第4格（核心卖点1）：微距特写展示「{prod['name']}」的{pts[0 % len(pts)]}",
            f"第5格（核心卖点2）：近景实拍演示{pts[1 % len(pts)]}的顺手状态",
            f"第6格（上手体验）：{p_desc}亲自穿戴/使用「{prod['name']}」，表情舒心满意",
            f"第7格（硬核实测）：微距展示{pts[2 % len(pts)]}与扎实做工纹理",
            f"第8格（生活融合）：在{s_desc}高频使用「{prod['name']}」的温馨中近景",
            f"第9格（好物定格）：「{prod['name']}」成套整洁摆拍近景，激发购买欲",
        ]
        if len(sents) >= 6:
            for idx_p in range(min(9, len(sents))):
                panel_specs[idx_p] = f"{panel_specs[idx_p]}（对应叙事：{sents[idx_p][:26]}）"

        clean_refs: list[str] = []
        for r in (prod.get("ref_images") or []):
            cand = str(r.get("path") or r.get("clean_path") or "")
            if cand and Path(cand).is_file():
                clean_refs.append(cand)

        prompt = (
            f"生成一张9:16竖屏（1080x1920）3列×3行共9宫格100%纯真人8K影视级电商带货故事分镜图。"
            f"硬性红线：整图与每个单格均为标准9:16竖屏构图，满幅无外边框、无格间白边留白，画面内严禁出现任何文字、字幕、标题、数字编号或水印！"
            f"商品强约束：全图出现的商品必须100%还原参考图中的「{prod['name']}」外观颜色与结构细节，人物为中国亚洲真实面孔（{p_desc}），同一人物五官穿搭9格100%一致。"
            f"{('补充要求：' + sanitize_natural_role_text(custom_instruction) + '。') if custom_instruction.strip() else ''}"
            f"9格画面依次为：{'；'.join(panel_specs)}。"
        )

        if _mock_grid_path and Path(_mock_grid_path).is_file():
            shutil.copy2(_mock_grid_path, str(out_png))
        else:
            if self.model_hub is None or not hasattr(self.model_hub, "generate_images_auto"):
                raise ValueError("未初始化生图引擎，请检查系统模型池配置。")
            self.model_hub.generate_images_auto(
                [{"id": "story_3x3", "prompt": prompt, "out": str(out_png), "output_path": str(out_png), "refs": clean_refs[:4]}],
                preferred=preferred_engine,
                profile_id=profile_id,
                workers=1,
            )

        preview_panels_dir = grids_dir / f"{out_png.stem}_panels"
        panel_paths = slice_3x3_storyboard_grid(out_png, preview_panels_dir)
        return {
            "ok": True,
            "product_id": prod["id"],
            "grid_path": str(out_png),
            "panel_paths": panel_paths,
            "panel_count": len(panel_paths),
            "narration_text": safe_script,
            "compliance_hits": hits,
            "prompt": prompt,
        }

    def redraw_story_3x3_grid(
        self,
        product_id: str,
        grid_path: str,
        *,
        cell_index: int | None = None,
        custom_instruction: str = "",
        preferred_engine: str = "auto",
        profile_id: str = "",
        _mock_grid_path: str = "",
    ) -> dict[str, Any]:
        """Redraw a single cell (`1..9`, locking the other 8 cells) or the full 3×3 story grid."""
        from .clone_studio import sanitize_natural_role_text

        prod = self._resolve_product(product_id)
        src_grid = Path(str(grid_path or "").strip())
        if not src_grid.is_file():
            raise ValueError(f"未找到待重绘的九宫格原图：{grid_path}")
        grids_dir = self.product_hub.product_dir(prod["id"]) / "story_grids"
        grids_dir.mkdir(parents=True, exist_ok=True)
        out_png = grids_dir / f"story_3x3_redraw_{uuid.uuid4().hex[:8]}.png"
        clean_refs = [
            str(r.get("path") or r.get("clean_path"))
            for r in (prod.get("ref_images") or [])
            if Path(str(r.get("path") or r.get("clean_path") or "")).is_file()
        ][:3]
        extra = sanitize_natural_role_text(custom_instruction).strip()

        if cell_index is not None:
            c_idx = int(cell_index)
            if not (1 <= c_idx <= 9):
                raise ValueError("九宫格单格重绘编号必须在 1 到 9 之间")
            row, col = (c_idx - 1) // 3 + 1, (c_idx - 1) % 3 + 1
            prompt = (
                f"基于参考图1的9:16竖屏3列×3行九宫格实拍带货图进行单格重绘："
                f"严格锁定除第{c_idx}格（第{row}行第{col}列）以外其余8格的人物面部穿搭、场景光线与商品细节100%原封不动！"
                f"仅重绘第{c_idx}格（第{row}行第{col}列）：清晰展示「{prod['name']}」真实使用细节。{('要求：' + extra + '。') if extra else ''}"
                f"保持满幅无外边框、无格间白边、零文字零字幕。"
            )
            refs = [str(src_grid), *clean_refs]
        else:
            prompt = (
                f"基于参考图重绘一张9:16竖屏3列×3行共9宫格纯真人实拍带货故事图，核心展示「{prod['name']}」，"
                f"人物五官穿搭9格统一，满幅无白边、零文字零编号。{('补充要求：' + extra + '。') if extra else ''}"
            )
            refs = [*clean_refs, str(src_grid)][:4]

        if _mock_grid_path and Path(_mock_grid_path).is_file():
            shutil.copy2(_mock_grid_path, str(out_png))
        else:
            if self.model_hub is None or not hasattr(self.model_hub, "generate_images_auto"):
                raise ValueError("未初始化生图引擎，请检查系统模型池配置。")
            self.model_hub.generate_images_auto(
                [{"id": "story_3x3_redraw", "prompt": prompt, "out": str(out_png), "output_path": str(out_png), "refs": refs}],
                preferred=preferred_engine,
                profile_id=profile_id,
                workers=1,
            )
        panel_paths = slice_3x3_storyboard_grid(out_png, grids_dir / f"{out_png.stem}_panels")
        return {
            "ok": True,
            "product_id": prod["id"],
            "grid_path": str(out_png),
            "panel_paths": panel_paths,
            "cell_index": cell_index,
        }

    def preview_illustration_cutaways(
        self,
        product_id: str,
        source_video: str,
        *,
        keep_intro_sec: float = 5.0,
        ratio_pct: int = 75,
        settings: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Analyze a live-host video and preview which spoken selling-point lines trigger which B-roll shots."""
        prod = self._resolve_product(product_id)
        readiness = self.check_shot_pool_readiness(prod["id"])
        src_p = Path(str(source_video or "").strip())
        if not src_p.is_file():
            raise ValueError(f"未找到口播原视频：{source_video}")
        st = default_workspace_settings() | copy.deepcopy(settings or {})
        info = probe_media(src_p)
        total_dur = max(1.0, float(info.get("duration") or 0.0))
        k_intro = max(0.0, min(total_dur * 0.45, float(keep_intro_sec)))
        utterances = self._align_cues(src_p, "", st, fallback_dur=total_dur)
        if not utterances:
            utterances = self._synthetic_spans_across_duration(total_dur, step_sec=2.6)

        with managed_temp_workdir(prefix="illust-plan-") as tmp_d:
            plan_w = self._plan_staggered_illustration_windows(
                prod=prod,
                utterances=utterances,
                keep_intro_sec=k_intro,
                total_dur=total_dur,
                ratio_pct=max(25, min(95, int(ratio_pct))),
                variant_idx=0,
                workdir=tmp_d,
            )
        shot_lookup = {s["id"]: s for s in (prod.get("shots") or [])}
        preview_rows: list[dict[str, Any]] = []
        for ov in plan_w["overlays"]:
            sh_meta = shot_lookup.get(ov.get("shot_id", ""), {})
            mid = 0.5 * (float(ov["start_sec"]) + float(ov["end_sec"]))
            spoken_hit = ""
            for u in utterances:
                if float(u["start"]) - 0.3 <= mid <= float(u["end"]) + 0.3:
                    spoken_hit = str(u.get("text") or "")
                    break
            preview_rows.append({
                "start_sec": round(float(ov["start_sec"]), 2),
                "end_sec": round(float(ov["end_sec"]), 2),
                "spoken_text": spoken_hit,
                "shot_id": ov.get("shot_id", ""),
                "slot": sh_meta.get("slot", "solution"),
                "slot_label": sh_meta.get("slot_label", "卖点特写"),
                "shot_desc": sh_meta.get("description", "本品特写镜头"),
            })
        return {
            "ok": True,
            "product_id": prod["id"],
            "duration_sec": round(total_dur, 2),
            "keep_intro_sec": round(k_intro, 2),
            "shot_pool_ready": readiness["ready"],
            "total_shots": readiness["total_shots"],
            "coverage_pct": plan_w["actual_ratio_pct"],
            "max_continuous_source_sec": plan_w["max_continuous_source_sec"],
            "utterances": utterances,
            "cutaways": preview_rows,
        }

    # ==================== Recompose Snapshot Cache (0-Cost Packaging Re-Render) ====================
    def _recompose_cache_dir(self, cache_key: str = "default") -> Path:
        safe = re.sub(r"[^A-Za-z0-9._\-]", "_", str(cache_key or "default").strip()) or "default"
        d = self.store.root / "recompose-cache" / safe
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _save_recompose_snapshot(
        self,
        *,
        cache_key: str,
        clips: list[dict[str, Any]],
        output_path: Path,
        audio_path: str,
        subtitles: list[dict[str, Any]],
        subtitle_masks: list[dict[str, Any]],
        old_title_blur_window: tuple[float, float] | None,
        settings: dict[str, Any],
    ) -> None:
        if not cache_key:
            return
        cdir = self._recompose_cache_dir(cache_key)
        # Clear previous snapshot files in this slot
        for old_f in cdir.glob("clip_*"):
            old_f.unlink(missing_ok=True)
        persisted_clips: list[dict[str, Any]] = []
        for idx, cl in enumerate(clips):
            src_p = Path(str(cl.get("path") or cl.get("video_path") or ""))
            if not src_p.is_file():
                continue
            item_cp = copy.deepcopy(cl)
            # Copy temporary workdir clips into cdir so they survive managed_temp_workdir cleanup
            if str(self.store.root / "products") not in str(src_p.resolve()):
                dst_cp = cdir / f"clip_{idx + 1:03d}{src_p.suffix.lower()}"
                if src_p.resolve() != dst_cp.resolve():
                    shutil.copy2(str(src_p), str(dst_cp))
                item_cp["path"] = str(dst_cp)
                item_cp["video_path"] = str(dst_cp)
            persisted_clips.append(item_cp)

        saved_audio = ""
        if audio_path and Path(audio_path).is_file():
            dst_aud = cdir / f"narration{Path(audio_path).suffix.lower()}"
            if Path(audio_path).resolve() != dst_aud.resolve():
                shutil.copy2(audio_path, str(dst_aud))
            saved_audio = str(dst_aud)

        meta = {
            "cache_key": cache_key,
            "output_path": str(output_path),
            "audio_path": saved_audio,
            "clips": persisted_clips,
            "subtitles": copy.deepcopy(subtitles),
            "subtitle_masks": copy.deepcopy(subtitle_masks),
            "old_title_blur_window": list(old_title_blur_window) if old_title_blur_window else None,
            "settings": copy.deepcopy(settings),
            "updated_at": now_iso(),
        }
        atomic_json(cdir / "snapshot.json", meta)

    def recompose_cached_output(
        self,
        cache_key: str = "default",
        *,
        settings_override: dict[str, Any] | None = None,
        edited_captions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Re-render packaging (subtitles, font, BGM, real Auto-SFX, cart arrow) in ~6s at ¥0 cost, overwriting the existing `.mp4`."""
        cdir = self._recompose_cache_dir(cache_key)
        snap_file = cdir / "snapshot.json"
        if not snap_file.is_file():
            raise ValueError("未找到当前成片的重压缓存（可能已确认定稿清理），请重新生成一次成片。")
        snap = json.loads(snap_file.read_text(encoding="utf-8"))
        st = copy.deepcopy(snap.get("settings") or default_workspace_settings())
        if settings_override:
            for k, v in settings_override.items():
                if isinstance(v, dict) and isinstance(st.get(k), dict):
                    st[k] = st[k] | v
                else:
                    st[k] = v

        cues = list(edited_captions) if edited_captions is not None else list(snap.get("subtitles") or [])
        norm_cues: list[dict[str, Any]] = []
        for c in cues:
            txt = str(c.get("text") or "").strip()
            if not txt:
                continue
            s0 = float(c.get("start") if c.get("start") is not None else c.get("start_sec", 0.0))
            s1 = float(c.get("end") if c.get("end") is not None else c.get("end_sec", s0 + 1.8))
            norm_cues.append({
                "start": round(s0, 3),
                "end": round(max(s0 + 0.3, s1), 3),
                "text": txt,
                "keywords": extract_selling_keywords(txt),
            })

        out_mp4 = Path(str(snap["output_path"]))
        blur_win = tuple(snap["old_title_blur_window"]) if snap.get("old_title_blur_window") else None
        cta_win = self._detect_cta_windows(norm_cues, st)
        with managed_temp_workdir(prefix="recompose-") as wdir:
            self._render_timeline_to_mp4(
                clips=snap["clips"],
                output_path=out_mp4,
                audio_path=str(snap.get("audio_path") or ""),
                subtitles=norm_cues if st.get("subtitle_enabled", True) else [],
                subtitle_masks=snap.get("subtitle_masks") or [],
                watermark_boxes=[],
                old_title_blur_window=blur_win,  # type: ignore[arg-type]
                cta_windows=cta_win,
                settings=st,
                workdir=wdir,
            )
        snap["subtitles"] = norm_cues
        snap["settings"] = st
        snap["updated_at"] = now_iso()
        atomic_json(snap_file, snap)
        return {
            "ok": True,
            "cache_key": cache_key,
            "output_path": str(out_mp4),
            "outputs": [str(out_mp4)],
            "subtitles": norm_cues,
            "cache_retained": True,
        }

    def purge_recompose_cache(self, cache_key: str = "default") -> dict[str, Any]:
        cdir = self.store.root / "recompose-cache" / (re.sub(r"[^A-Za-z0-9._\-]", "_", str(cache_key or "default").strip()) or "default")
        released = 0
        if cdir.exists():
            for fp in cdir.rglob("*"):
                if fp.is_file():
                    try:
                        released += fp.stat().st_size
                    except Exception:
                        pass
            shutil.rmtree(cdir, ignore_errors=True)
        return {"ok": True, "cache_key": cache_key, "cache_retained": False, "released_mb": round(released / (1024 * 1024), 2)}

    # ==================== 1. 6-Step Copywriting Fission (1~100 Variants) ====================
    def fission_copywriting(self, product_id: str, base_copy: str = "", count: int = 10) -> dict[str, Any]:
        """Generate `count` distinct 6-step (`140–220` chars) e-commerce scripts locking product name & core numbers."""
        prod = self._resolve_product(product_id)
        n_target = max(1, min(100, int(count or 10)))
        pname = prod["name"]
        pts = list(prod.get("selling_points") or ["核心升级结构", "高密耐用材质", "人体工学顺手设计"])
        pain = str(prod.get("pain_points") or "日常使用痛点明显、普通款式体验拉胯")
        aud = str(prod.get("target_audience") or "日常高频使用人群")
        cta_offer = str(prod.get("cta_offer") or "点左下角小黄车趁活动赶紧带回家")
        locked_nums = extract_locked_numbers([*pts, base_copy])

        # Optional LLM batch generation when configured
        llm_candidates: list[dict[str, Any]] = []
        if self.model_hub is not None and hasattr(self.model_hub, "chat_complete") and n_target <= 20:
            try:
                sys_p = (
                    "你是抖音/快手高转化带货口播编导。严格按6步结构（hook/pain/doubt/solution/proof/cta）输出JSON数组，"
                    f"每条必须包含商品名「{pname}」和核心参数{locked_nums}，每条总字数控制在150~210字，严禁极限违禁词。"
                )
                usr_p = json.dumps(
                    {"product": pname, "selling_points": pts, "pain": pain, "base_copy": base_copy, "count": n_target},
                    ensure_ascii=False,
                )
                raw = _call_flex(self.model_hub.chat_complete, usr_p, system=sys_p, system_prompt=sys_p, temperature=0.7)
                txt = str(raw or "").strip()
                i, j = txt.find("["), txt.rfind("]")
                if 0 <= i < j:
                    arr = json.loads(txt[i : j + 1])
                    if isinstance(arr, list):
                        llm_candidates = [x for x in arr if isinstance(x, dict)]
            except Exception:
                llm_candidates = []

        hook_templates = (
            "先别划走！遇到{pain_short}别硬扛，这款{pname}一定细看！",
            "为什么行内人都换了{pname}？经历过{pain_short}就懂了！",
            "别再盲买普通款交学费！看{pname}怎么解决{pain_short}！",
            "实话实说，常被{pain_short}困扰的朋友，试试这款{pname}！",
            "大家总问怎么应对{pain_short}，自用{pname}今天交个底！",
            "一上手就惊艳！专为{pain_short}打磨的{pname}太实用了！",
            "注意看细节！同样天天用，{pname}轻松拿捏{pain_short}！",
            "别等吃亏才后悔！关键时刻还得靠这款实力派{pname}！",
        )
        pain_templates = (
            "日常高频碰上{pain_full}，来回折腾真的很耽误事。",
            "对{aud_short}来说，{pain_full}太常见，将就用太遭罪。",
            "每次急着忙正事却遇上{pain_full}，实在让人头疼。",
            "天天面对{pain_full}，普通办法根本应付不过来。",
        )
        doubt_templates = (
            "以前贪便宜买过普通款，做工粗糙还总在关键时刻掉链子。",
            "市面不少普通款式看着差不多，一到真实环境实测就露怯。",
            "起初我也担心升级款是噱头，直到自己拿上手实测对比。",
            "跟传统老旧款比起来，普通款要么笨重难用要么不耐造。",
        )
        proof_templates = (
            "你看现场实拍测试，{pt_proof}经得起反复折腾，扎实在线。",
            "连续高强度用了好几周，{pt_proof}依然稳稳当当。",
            "近距离放大看细节，{pt_proof}做工挑不出毛病，老客都在夸。",
            "随手做个耐造实测就能看出，{pt_proof}确实省心可靠。",
        )
        cta_templates = (
            "刚需好物别犹豫，认准{pname}，{cta_offer}！",
            "一步到位选{pname}，赶紧{cta_offer}吧！",
            "趁活动实在，备上{pname}，直接{cta_offer}！",
            "看准下方的{pname}，现在就{cta_offer}！",
        )

        aud_short = aud.split("、")[0].split("，")[0][:8] or "大家"
        pain_full = pain[:18]
        pain_short = pain.split("，")[0][:12] or "日常痛点"

        items: list[dict[str, Any]] = []
        seen_texts: set[str] = set()

        for idx in range(n_target):
            steps_dict: dict[str, str] = {}
            if idx < len(llm_candidates):
                cand = llm_candidates[idx]
                if all(k in cand for k in SLOT_IDS):
                    steps_dict = {k: str(cand[k]).strip() for k in SLOT_IDS}

            if not steps_dict:
                h_t = hook_templates[idx % len(hook_templates)]
                p_t = pain_templates[(idx // 2 + idx) % len(pain_templates)]
                d_t = doubt_templates[(idx // 3 + idx) % len(doubt_templates)]
                pr_t = proof_templates[(idx // 2 + idx * 3) % len(proof_templates)]
                c_t = cta_templates[(idx * 5 + idx // 4) % len(cta_templates)]

                pt_a = pts[idx % len(pts)]
                pt_b = pts[(idx + 1) % len(pts)]
                pt_c = pts[(idx + 2) % len(pts)]
                num_lock_tail = ""
                missing_nums = [num for num in locked_nums if num not in f"{pt_a}{pt_b}{pt_c}"]
                if missing_nums:
                    num_lock_tail = f"（锁定{'/'.join(missing_nums[:2])}）"

                variant_tag = f"看第{idx + 1}组实测，" if idx >= len(hook_templates) else ""
                sol_line = f"{variant_tag}这款{pname}升级了{pt_a}与{pt_b}{num_lock_tail}，上手巨顺手。"
                steps_dict = {
                    "hook": h_t.format(aud_short=aud_short, pain_short=pain_short, pname=pname),
                    "pain": p_t.format(aud_short=aud_short, pain_full=pain_full),
                    "doubt": d_t,
                    "solution": sol_line,
                    "proof": pr_t.format(pt_proof=pt_c),
                    "cta": c_t.format(pname=pname, cta_offer=cta_offer),
                }

            joined = "".join(steps_dict[s] for s in SLOT_IDS)
            # Ensure product name & locked numbers are preserved
            if pname not in joined:
                steps_dict["solution"] = f"这款{pname}，" + steps_dict["solution"]
            for num in locked_nums[:3]:
                if num not in "".join(steps_dict.values()):
                    steps_dict["solution"] = steps_dict["solution"].rstrip("。！") + f"，达{num}。"

            raw_joined = "".join(steps_dict[s] for s in SLOT_IDS)
            if len(raw_joined) < 142:
                pad = "日常通勤居家高频使用都能稳稳扛住。"
                steps_dict["proof"] = steps_dict["proof"].rstrip("。") + "，" + pad

            safe_steps: dict[str, str] = {}
            item_hits: list[dict[str, Any]] = []
            for s_id in SLOT_IDS:
                st_safe, h_list = auto_sanitize_script(steps_dict[s_id])
                safe_steps[s_id] = st_safe
                item_hits.extend(h_list)

            final_text = "".join(safe_steps[s] for s in SLOT_IDS)
            if final_text in seen_texts:
                safe_steps["cta"] = safe_steps["cta"].rstrip("！。") + f"（精选推荐#{idx + 1}）！"
                final_text = "".join(safe_steps[s] for s in SLOT_IDS)
            seen_texts.add(final_text)

            items.append({
                "index": idx + 1,
                "text": final_text,
                "char_count": len(final_text),
                "steps": safe_steps,
                "compliance_hits": item_hits,
            })

        return {
            "ok": True,
            "product_id": prod["id"],
            "product_name": pname,
            "locked_numbers": locked_nums,
            "count": len(items),
            "scripts": [it["text"] for it in items],
            "items": items,
            "generated_at": now_iso(),
        }

    # ==================== 2. Module 3: Smart E-Commerce Remix ====================
    def produce_smart_remix(
        self,
        product_id: str,
        settings: dict[str, Any],
        *,
        scripts: list[str] | None = None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Produce smart e-commerce remix across `formula_6`, `keep_intro_xy`, `folder_batch`, and `horse_race_3s`."""
        prod = self._resolve_product(product_id)
        st = default_workspace_settings() | copy.deepcopy(settings or {})
        if not bool(st.get("allow_image_fallback", False)):
            readiness = self.check_shot_pool_readiness(prod["id"])
            if not readiness["ready"]:
                raise ValueError(readiness["message"])
        submode = str(st.get("remix_submode") or "formula_6").strip().lower()
        horse_race = bool(st.get("horse_race_3s", False))

        out_dir = Path(str(st.get("output_dir") or (OUTPUTS / "成片导出")))
        out_dir.mkdir(parents=True, exist_ok=True)
        prefix = re.sub(r'[\\/:*?"<>|]+', "_", str(st.get("prefix") or prod["name"]).strip()) or "智能混剪"
        start_num = max(1, int(st.get("start_number") or 1))
        skip_existing = bool(st.get("resume_skip_existing", True))
        title_variants = [t for t in (st.get("title_variants") or []) if t]

        if horse_race:
            return self._produce_horse_race_3s(
                prod=prod,
                settings=st,
                scripts=scripts,
                out_dir=out_dir,
                prefix=prefix,
                start_num=start_num,
                on_progress=on_progress,
            )

        # Build job manifest per submode
        work_items: list[dict[str, Any]] = []
        if submode == "folder_batch":
            fdir = Path(str(st.get("folder_batch_dir") or "").strip())
            if not fdir.is_dir():
                raise ValueError(f"未找到批量源视频文件夹：{fdir}")
            src_videos = sorted(p for p in fdir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS)
            if not src_videos:
                raise ValueError(f"源视频文件夹内未找到可用视频文件：{fdir}")
            per_cnt = max(1, int(st.get("folder_per_video_count") or 2))
            total_needed = len(src_videos) * per_cnt
            script_pool = self._prepare_script_pool(prod["id"], st, scripts, total_needed)
            seq = 0
            for sv in src_videos:
                for k in range(per_cnt):
                    out_mp4 = out_dir / f"{prefix}_{sv.stem}_{k + 1:02d}.mp4"
                    work_items.append({
                        "seq": seq,
                        "mode": "keep_intro_xy",
                        "source_video": str(sv),
                        "script": script_pool[seq % len(script_pool)],
                        "output_path": out_mp4,
                    })
                    seq += 1
        elif submode == "keep_intro_xy":
            src_v = str(st.get("keep_source_video") or "").strip()
            if not src_v or not Path(src_v).is_file():
                raise ValueError("保留原片开头模式需要先选择有效的源视频文件")
            batch_cnt = max(1, int(st.get("batch_count") or (len(scripts) if scripts else 1)))
            script_pool = self._prepare_script_pool(prod["id"], st, scripts, batch_cnt)
            for seq in range(batch_cnt):
                out_mp4 = out_dir / f"{prefix}_{start_num + seq:03d}.mp4"
                work_items.append({
                    "seq": seq,
                    "mode": "keep_intro_xy",
                    "source_video": src_v,
                    "script": script_pool[seq % len(script_pool)],
                    "output_path": out_mp4,
                })
        else:  # formula_6
            batch_cnt = max(1, int(st.get("batch_count") or (len(scripts) if scripts else 1)))
            script_pool = self._prepare_script_pool(prod["id"], st, scripts, batch_cnt)
            for seq in range(batch_cnt):
                out_mp4 = out_dir / f"{prefix}_{start_num + seq:03d}.mp4"
                work_items.append({
                    "seq": seq,
                    "mode": "formula_6",
                    "source_video": "",
                    "script": script_pool[seq % len(script_pool)],
                    "output_path": out_mp4,
                })

        outputs: list[str] = []
        items_detail: list[dict[str, Any]] = []
        skipped_existing: list[str] = []
        ephemeral_cleaned = 0

        for idx, witem in enumerate(work_items):
            out_mp4: Path = witem["output_path"]
            if skip_existing and out_mp4.is_file() and out_mp4.stat().st_size > 1024:
                outputs.append(str(out_mp4))
                skipped_existing.append(str(out_mp4))
                continue

            if on_progress:
                pct = int(5 + 90 * (idx / max(1, len(work_items))))
                on_progress({"progress": pct, "phase": f"正在合成第 {idx + 1}/{len(work_items)} 条混剪成片…"})

            item_st = copy.deepcopy(st)
            if title_variants:
                chosen_title = title_variants[idx % len(title_variants)]
                item_st["titles"] = chosen_title if isinstance(chosen_title, list) else [str(chosen_title), "", ""]
                item_st["titles_enabled"] = True

            # Immediate Per-Item Ephemeral Cache Cleanup via try...finally + managed_temp_workdir
            item_temp_paths: list[Path] = []
            try:
                with managed_temp_workdir(prefix=f"remix-item-{idx + 1:03d}-") as item_dir:
                    item_temp_paths.append(item_dir)
                    detail = self._render_single_remix_item(
                        prod=prod,
                        item=witem,
                        settings=item_st,
                        workdir=item_dir,
                        variant_seed=idx,
                    )
                    outputs.append(str(out_mp4))
                    items_detail.append(detail)
            finally:
                for tp in item_temp_paths:
                    if tp.exists():
                        shutil.rmtree(tp, ignore_errors=True)
                ephemeral_cleaned += 1

        return {
            "ok": True,
            "product_id": prod["id"],
            "submode": submode,
            "horse_race_3s": False,
            "count": len(outputs),
            "outputs": outputs,
            "items": items_detail,
            "skipped_existing": skipped_existing,
            "ephemeral_cleaned_count": ephemeral_cleaned,
        }

    def _produce_horse_race_3s(
        self,
        *,
        prod: dict[str, Any],
        settings: dict[str, Any],
        scripts: list[str] | None,
        out_dir: Path,
        prefix: str,
        start_num: int,
        on_progress: Callable[[dict[str, Any]], None] | None,
    ) -> dict[str, Any]:
        """Lock identical body narration & body shots while swapping `horse_race_count` opening 3s hook lines + hook shots."""
        race_count = max(2, int(settings.get("horse_race_count") or 3))
        base_script = self._prepare_script_pool(prod["id"], settings, scripts, 1)[0]
        sentences = self._split_into_sentences(base_script)
        if len(sentences) >= 2:
            base_hook_line = sentences[0]
            body_text = "。".join(sentences[1:]) + "。"
        else:
            base_hook_line = f"先别划走，这款{prod['name']}真的太实用了！"
            body_text = base_script

        pain_short = str(prod.get("pain_points") or "日常使用痛点").split("，")[0][:12]
        hook_line_variants = [
            base_hook_line,
            f"注意看前3秒！遇到{pain_short}千万别再硬扛了！",
            f"后悔没早点发现！原来行内人都在用这款{prod['name']}！",
            f"普通款直接靠边站，看{prod['name']}怎么一招解决{pain_short}！",
            f"实测一周来交作业，这款{prod['name']}到底值不值得冲？",
        ]

        # Candidate hook shots
        all_shots = [s for s in (prod.get("shots") or []) if Path(str(s.get("path") or "")).is_file()]
        hook_shots = [s for s in all_shots if s.get("slot") == "hook"] + [s for s in all_shots if s.get("slot") != "hook"]

        outputs: list[str] = []
        items_detail: list[dict[str, Any]] = []
        ephemeral_cleaned = 0

        with managed_temp_workdir(prefix="horse-race-shared-") as shared_dir:
            # Synthesize shared body audio & lock shared body shot sequence ONCE
            body_wav = shared_dir / "shared_body.wav"
            body_syn = self._synthesize_narration(body_text, body_wav, settings)
            body_dur = float(body_syn["duration_sec"])
            body_cues = self._align_cues(body_wav, body_text, settings, fallback_dur=body_dur)
            body_sentences = self._group_cues_into_sentence_spans(body_cues, total_dur=body_dur)
            locked_used_ids: set[str] = {hook_shots[0]["id"]} if hook_shots else set()
            locked_body_clips = self._match_clips_for_spans(
                prod=prod,
                spans=body_sentences,
                workdir=shared_dir / "body_slices",
                used_shot_ids=locked_used_ids,
                variant_seed=0,
                settings=settings,
            )

            for r_idx in range(race_count):
                if on_progress:
                    on_progress({
                        "progress": int(10 + 85 * (r_idx / race_count)),
                        "phase": f"正在生成前3秒赛马裂变第 {r_idx + 1}/{race_count} 条…",
                    })
                out_mp4 = out_dir / f"{prefix}_赛马钩子{r_idx + 1:02d}_{start_num + r_idx:03d}.mp4"
                try:
                    with managed_temp_workdir(prefix=f"horse-item-{r_idx + 1:02d}-") as item_dir:
                        h_line, _ = auto_sanitize_script(hook_line_variants[r_idx % len(hook_line_variants)])
                        hook_wav = item_dir / "hook.wav"
                        h_syn = self._synthesize_narration(h_line, hook_wav, settings)
                        h_dur = max(1.2, float(h_syn["duration_sec"]))
                        h_cues = self._align_cues(hook_wav, h_line, settings, fallback_dur=h_dur)

                        # Concat hook_wav + shared body_wav
                        full_wav = item_dir / "full_race.wav"
                        self._concat_wavs([hook_wav, body_wav], full_wav)

                        # Pick distinct hook shot for r_idx
                        if hook_shots:
                            chosen_hook_shot = hook_shots[r_idx % len(hook_shots)]
                            hook_clip = self._build_clip_entry(
                                Path(chosen_hook_shot["path"]),
                                needed_dur=h_dur,
                                clip_dur=float(chosen_hook_shot.get("duration") or h_dur),
                                slot="hook",
                                slice_offset_idx=r_idx,
                            )
                            chosen_hook_id = chosen_hook_shot["id"]
                        else:
                            hook_clip = self._fallback_ref_image_clip(prod, item_dir, needed_dur=h_dur, idx=r_idx)
                            chosen_hook_id = f"img_hook_{r_idx}"

                        shifted_body_cues = [
                            {
                                **c,
                                "start": round(float(c["start"]) + h_dur, 3),
                                "end": round(float(c["end"]) + h_dur, 3),
                            }
                            for c in body_cues
                        ]
                        all_cues = h_cues + shifted_body_cues
                        timeline_clips = [hook_clip, *copy.deepcopy(locked_body_clips)]
                        cta_win = self._detect_cta_windows(all_cues, settings)

                        self._render_timeline_to_mp4(
                            clips=timeline_clips,
                            output_path=out_mp4,
                            audio_path=str(full_wav),
                            subtitles=all_cues if settings.get("subtitle_enabled", True) else [],
                            subtitle_masks=[],
                            watermark_boxes=[],
                            old_title_blur_window=None,
                            cta_windows=cta_win,
                            settings=settings,
                            workdir=item_dir,
                        )
                        outputs.append(str(out_mp4))
                        items_detail.append({
                            "race_index": r_idx + 1,
                            "output_path": str(out_mp4),
                            "hook_shot_id": chosen_hook_id,
                            "hook_line": h_line,
                            "hook_duration_sec": round(h_dur, 2),
                            "body_duration_sec": round(body_dur, 2),
                            "body_shot_signature": [c.get("shot_id", c.get("path")) for c in locked_body_clips],
                        })
                finally:
                    ephemeral_cleaned += 1

        return {
            "ok": True,
            "product_id": prod["id"],
            "submode": str(settings.get("remix_submode") or "formula_6"),
            "horse_race_3s": True,
            "count": len(outputs),
            "outputs": outputs,
            "items": items_detail,
            "ephemeral_cleaned_count": ephemeral_cleaned,
        }

    # ==================== 3. Module 4: E-Commerce Video Illustration ====================
    def produce_video_illustration(
        self,
        product_id: str,
        settings: dict[str, Any],
        *,
        count: int = 1,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Preserve 100% original voiceover while overlaying ~75% staggered semantic product clips (`<= 5.0s` continuous source exposure)."""
        prod = self._resolve_product(product_id)
        st = default_workspace_settings() | copy.deepcopy(settings or {})
        if not bool(st.get("allow_image_fallback", False)):
            readiness = self.check_shot_pool_readiness(prod["id"])
            if not readiness["ready"]:
                raise ValueError(readiness["message"])
        src_video = Path(str(st.get("illustration_source_video") or "").strip())
        if not src_video.is_file():
            raise ValueError(f"视频插画模式未找到有效的目标原视频：{src_video}")

        src_info = probe_media(src_video)
        total_dur = max(1.0, float(src_info.get("duration") or 0.0))
        keep_intro_sec = max(0.0, min(total_dur * 0.45, float(st.get("illustration_keep_intro_sec", 5.0))))
        ratio_pct = max(25, min(95, int(st.get("illustration_ratio_pct", 75))))
        style = str(st.get("illustration_style") or "fullscreen").strip().lower()
        if style not in {"fullscreen", "pip_card"}:
            style = "fullscreen"
        replace_intro = bool(st.get("illustration_replace_intro", False))
        custom_intro = str(st.get("illustration_custom_intro") or "").strip()

        out_dir = Path(str(st.get("output_dir") or (OUTPUTS / "成片导出")))
        out_dir.mkdir(parents=True, exist_ok=True)
        prefix = re.sub(r'[\\/:*?"<>|]+', "_", str(st.get("prefix") or f"{prod['name']}_视频插画").strip())
        start_num = max(1, int(st.get("start_number") or 1))
        n_batch = max(1, int(count or st.get("batch_count") or 1))

        # Transcribe utterances from original source audio once
        utterances = self._align_cues(src_video, "", st, fallback_dur=total_dur)
        if not utterances:
            utterances = self._synthetic_spans_across_duration(total_dur, step_sec=2.6)

        outputs: list[str] = []
        items_detail: list[dict[str, Any]] = []
        ephemeral_cleaned = 0

        for b_idx in range(n_batch):
            if on_progress:
                on_progress({
                    "progress": int(8 + 86 * (b_idx / n_batch)),
                    "phase": f"正在合成第 {b_idx + 1}/{n_batch} 条防重带货视频插画…",
                })
            out_mp4 = out_dir / f"{prefix}_{start_num + b_idx:03d}.mp4"
            try:
                with managed_temp_workdir(prefix=f"illust-{b_idx + 1:03d}-") as workdir:
                    # Extract original audio 100% intact (or swap intro audio if replace_intro + custom_intro has audio)
                    orig_wav = workdir / "source_audio.wav"
                    self._extract_or_build_source_wav(
                        src_video,
                        orig_wav,
                        total_dur=total_dur,
                        replace_intro=replace_intro,
                        custom_intro=custom_intro,
                        keep_intro_sec=keep_intro_sec,
                    )

                    # Plan staggered cutaway windows across [keep_intro_sec, total_dur] enforcing <= 5.0s source exposure
                    plan_windows = self._plan_staggered_illustration_windows(
                        prod=prod,
                        utterances=utterances,
                        keep_intro_sec=keep_intro_sec,
                        total_dur=total_dur,
                        ratio_pct=ratio_pct,
                        variant_idx=b_idx,
                        workdir=workdir,
                    )

                    if style == "pip_card":
                        self._render_pip_illustration_mp4(
                            src_video=src_video,
                            audio_wav=orig_wav,
                            overlay_windows=plan_windows["overlays"],
                            keep_intro_sec=keep_intro_sec,
                            replace_intro=replace_intro,
                            custom_intro=custom_intro,
                            subtitles=utterances if st.get("subtitle_enabled", False) else [],
                            output_path=out_mp4,
                            settings=st,
                            workdir=workdir,
                        )
                    else:
                        timeline_clips = self._build_fullscreen_illustration_timeline(
                            src_video=src_video,
                            overlay_windows=plan_windows["overlays"],
                            total_dur=total_dur,
                            keep_intro_sec=keep_intro_sec,
                            replace_intro=replace_intro,
                            custom_intro=custom_intro,
                        )
                        cta_win = self._detect_cta_windows(utterances, st)
                        self._render_timeline_to_mp4(
                            clips=timeline_clips,
                            output_path=out_mp4,
                            audio_path=str(orig_wav),
                            subtitles=utterances if st.get("subtitle_enabled", False) else [],
                            subtitle_masks=[],
                            watermark_boxes=[],
                            old_title_blur_window=None,
                            cta_windows=cta_win,
                            settings=st,
                            workdir=workdir,
                        )
                        if b_idx == 0 and st.get("_recompose_cache_key"):
                            self._save_recompose_snapshot(
                                cache_key=str(st["_recompose_cache_key"]),
                                clips=timeline_clips,
                                output_path=out_mp4,
                                audio_path=str(orig_wav),
                                subtitles=utterances,
                                subtitle_masks=[],
                                old_title_blur_window=None,
                                settings=st,
                            )

                    outputs.append(str(out_mp4))
                    items_detail.append({
                        "index": b_idx + 1,
                        "output_path": str(out_mp4),
                        "style": style,
                        "coverage_pct": plan_windows["actual_ratio_pct"],
                        "max_continuous_source_body_sec": plan_windows["max_continuous_source_sec"],
                        "overlay_count": len(plan_windows["overlays"]),
                        "overlays": [
                            {"start_sec": w["start_sec"], "end_sec": w["end_sec"], "shot_id": w["shot_id"]}
                            for w in plan_windows["overlays"]
                        ],
                    })
            finally:
                ephemeral_cleaned += 1

        max_exp = max((it["max_continuous_source_body_sec"] for it in items_detail), default=0.0)
        return {
            "ok": True,
            "product_id": prod["id"],
            "style": style,
            "count": len(outputs),
            "outputs": outputs,
            "items": items_detail,
            "max_continuous_source_sec": round(max_exp, 2),
            "ephemeral_cleaned_count": ephemeral_cleaned,
        }

    # ==================== 4. Module 5: Video Story (9:16 3×3 Grid Auto-Slice + Ken Burns) ====================
    def produce_video_story(
        self,
        product_id: str,
        settings: dict[str, Any],
        *,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Combine optional dynamic `story_intro_video` + product `story_images` (auto-slicing 3×3 grids) with smooth Ken Burns."""
        prod = self._resolve_product(product_id)
        st = default_workspace_settings() | copy.deepcopy(settings or {})
        out_dir = Path(str(st.get("output_dir") or (OUTPUTS / "成片导出")))
        out_dir.mkdir(parents=True, exist_ok=True)
        prefix = re.sub(r'[\\/:*?"<>|]+', "_", str(st.get("prefix") or f"{prod['name']}_视频图文").strip())
        start_num = max(1, int(st.get("start_number") or 1))

        raw_imgs = [str(p) for p in (st.get("story_images") or []) if Path(str(p)).is_file()]
        if not raw_imgs:
            raw_imgs = [str(r["path"]) for r in (prod.get("ref_images") or []) if Path(str(r.get("path") or "")).is_file()]

        intro_video_str = str(st.get("story_intro_video") or "").strip()
        intro_video = Path(intro_video_str) if intro_video_str and Path(intro_video_str).is_file() else None
        ken_burns = bool(st.get("story_ken_burns", True))

        narration_txt = str(st.get("narration_text") or "").strip()
        if not narration_txt:
            narration_txt = self.fission_copywriting(prod["id"], count=1)["scripts"][0]
        safe_txt, hits = auto_sanitize_script(narration_txt)

        out_mp4 = out_dir / f"{prefix}_{start_num:03d}.mp4"
        sliced_panel_dims: list[tuple[int, int]] = []

        with managed_temp_workdir(prefix="video-story-") as workdir:
            if on_progress:
                on_progress({"progress": 15, "phase": "正在准备图文分镜与旁白对齐…"})

            # Auto-slice any 3×3 9:16 storyboard grid into 9 exact even-pixel 9:16 panels
            expanded_panels: list[str] = []
            explicit_grid_flag = st.get("story_grid_3x3")
            for idx, img_p in enumerate(raw_imgs):
                if is_likely_3x3_grid_image(img_p, explicit_flag=explicit_grid_flag if isinstance(explicit_grid_flag, bool) else None):
                    sliced = slice_3x3_storyboard_grid(img_p, workdir / f"grid_panels_{idx + 1}")
                    for sp in sliced:
                        p_info = probe_media(sp)
                        sliced_panel_dims.append((int(p_info["width"]), int(p_info["height"])))
                    expanded_panels.extend(sliced)
                else:
                    expanded_panels.append(img_p)

            if not expanded_panels:
                # Generate clean visual cards if product has zero images yet
                fallback_img = workdir / "story_card.png"
                from PIL import Image
                Image.new("RGB", (1080, 1920), (36, 42, 54)).save(fallback_img, format="PNG")
                expanded_panels = [str(fallback_img)]

            nar_wav = workdir / "story_narration.wav"
            syn = self._synthesize_narration(safe_txt, nar_wav, st)
            nar_dur = max(2.0, float(syn["duration_sec"]))
            cues = self._align_cues(nar_wav, safe_txt, st, fallback_dur=nar_dur)
            spans = self._group_cues_into_sentence_spans(cues, total_dur=nar_dur)
            if not spans:
                spans = [{"start": 0.0, "end": nar_dur, "text": safe_txt}]

            timeline_clips: list[dict[str, Any]] = []
            intro_offset = 0.0
            full_audio_path = str(nar_wav)

            if intro_video is not None:
                i_info = probe_media(intro_video)
                intro_dur = min(15.0, max(1.0, float(i_info.get("duration") or 5.0)))
                timeline_clips.append({
                    "path": str(intro_video),
                    "in_sec": 0.0,
                    "out_sec": intro_dur,
                    "duration": intro_dur,
                    "is_image": False,
                    "keep_audio": True,
                })
                intro_offset = intro_dur
                intro_wav = workdir / "intro_audio.wav"
                self._extract_or_build_source_wav(intro_video, intro_wav, total_dur=intro_dur)
                merged_wav = workdir / "story_full_audio.wav"
                self._concat_wavs([intro_wav, nar_wav], merged_wav)
                full_audio_path = str(merged_wav)

            motions = ("zoom_in", "zoom_out", "pan_up", "pan_down")
            for s_idx, sp in enumerate(spans):
                img_chosen = expanded_panels[s_idx % len(expanded_panels)]
                dur = max(1.2, float(sp["end"]) - float(sp["start"]))
                motion = motions[s_idx % len(motions)] if ken_burns else "none"
                kb_mp4 = workdir / f"kb_panel_{s_idx + 1:02d}.mp4"
                self._render_ken_burns_panel_clip(img_chosen, kb_mp4, duration_sec=dur, motion=motion, settings=st)
                timeline_clips.append({
                    "path": str(kb_mp4),
                    "in_sec": 0.0,
                    "out_sec": dur,
                    "duration": dur,
                    "is_image": False,
                    "motion": motion,
                })

            shifted_cues = [
                {
                    **c,
                    "start": round(float(c["start"]) + intro_offset, 3),
                    "end": round(float(c["end"]) + intro_offset, 3),
                }
                for c in cues
            ]
            cta_win = self._detect_cta_windows(shifted_cues, st)

            if on_progress:
                on_progress({"progress": 72, "phase": "正在渲染平滑推拉图文视频…"})

            self._render_timeline_to_mp4(
                clips=timeline_clips,
                output_path=out_mp4,
                audio_path=full_audio_path,
                subtitles=shifted_cues if st.get("subtitle_enabled", True) else [],
                subtitle_masks=[],
                watermark_boxes=[],
                old_title_blur_window=None,
                cta_windows=cta_win,
                settings=st,
                workdir=workdir,
            )
            if st.get("_recompose_cache_key"):
                self._save_recompose_snapshot(
                    cache_key=str(st["_recompose_cache_key"]),
                    clips=timeline_clips,
                    output_path=out_mp4,
                    audio_path=full_audio_path,
                    subtitles=shifted_cues,
                    subtitle_masks=[],
                    old_title_blur_window=None,
                    settings=st,
                )

        return {
            "ok": True,
            "product_id": prod["id"],
            "outputs": [str(out_mp4)],
            "captions": shifted_cues,
            "panel_count": len(expanded_panels),
            "sliced_grid_panels": len(sliced_panel_dims),
            "sliced_panel_dimensions": sliced_panel_dims,
            "compliance_hits": hits,
        }

    # ==================== 5. JianYing Pro Draft Export ====================
    def export_jianying_draft(
        self,
        product_id: str,
        plan: dict[str, Any],
        draft_root: str | Path,
    ) -> dict[str, Any]:
        """Write a valid JianYing Pro draft folder (`draft_content.json` + `draft_meta_info.json` + copied SDR media)."""
        prod = self._resolve_product(product_id)
        st = default_workspace_settings() | copy.deepcopy((plan or {}).get("settings") or {})
        aspect = str(st.get("aspect") or "9:16")
        width, height = ASPECTS.get(aspect, (int(st.get("width") or 1080), int(st.get("height") or 1920)))

        root_dir = Path(draft_root)
        draft_name = re.sub(r'[\\/:*?"<>|]+', "_", str((plan or {}).get("draft_name") or f"{prod['name']}_剪映草稿_{uuid.uuid4().hex[:6]}"))
        draft_dir = root_dir / draft_name
        vid_mat_dir = draft_dir / "materials" / "videos"
        aud_mat_dir = draft_dir / "materials" / "audios"
        vid_mat_dir.mkdir(parents=True, exist_ok=True)
        aud_mat_dir.mkdir(parents=True, exist_ok=True)

        # Resolve clips from plan or product 6-slot library
        raw_clips = list((plan or {}).get("clips") or [])
        if not raw_clips:
            for sh in (prod.get("shots") or [])[:8]:
                if Path(str(sh.get("path") or "")).is_file():
                    raw_clips.append({
                        "path": sh["path"],
                        "in_sec": 0.0,
                        "duration": float(sh.get("duration") or 2.5),
                    })

        videos_materials: list[dict[str, Any]] = []
        speeds_materials: list[dict[str, Any]] = []
        canvases_materials: list[dict[str, Any]] = []
        video_segments: list[dict[str, Any]] = []
        cursor_us = 0

        for idx, cl in enumerate(raw_clips):
            src_p = Path(str(cl.get("path") or cl.get("video_path") or ""))
            if not src_p.is_file():
                continue
            dst_p = vid_mat_dir / f"clip_{idx + 1:03d}{src_p.suffix.lower()}"
            if src_p.resolve() != dst_p.resolve():
                shutil.copy2(str(src_p), str(dst_p))
            info = probe_media(dst_p)
            in_s = max(0.0, float(cl.get("in_sec") or 0.0))
            dur_s = max(0.3, float(cl.get("duration") or cl.get("duration_sec") or info.get("duration") or 2.5))
            in_us = int(round(in_s * 1_000_000))
            dur_us = int(round(dur_s * 1_000_000))
            total_mat_us = max(in_us + dur_us, int(round(float(info.get("duration") or dur_s) * 1_000_000)))

            mat_id = str(uuid.uuid4()).upper()
            spd_id = str(uuid.uuid4()).upper()
            cnv_id = str(uuid.uuid4()).upper()
            seg_id = str(uuid.uuid4()).upper()

            videos_materials.append({
                "id": mat_id,
                "type": "photo" if info.get("is_image") else "video",
                "path": str(dst_p.resolve()),
                "material_name": dst_p.name,
                "width": int(info.get("width") or width),
                "height": int(info.get("height") or height),
                "duration": total_mat_us,
                "crop_ratio": "free",
            })
            speeds_materials.append({"id": spd_id, "speed": 1.0, "type": "speed"})
            canvases_materials.append({"id": cnv_id, "type": "canvas_color", "color": "#000000"})
            video_segments.append({
                "id": seg_id,
                "material_id": mat_id,
                "extra_material_refs": [spd_id, cnv_id],
                "source_timerange": {"start": in_us, "duration": dur_us},
                "target_timerange": {"start": cursor_us, "duration": dur_us},
                "volume": 0.0 if (plan or {}).get("audio_path") else 1.0,
                "visible": True,
            })
            cursor_us += dur_us

        audios_materials: list[dict[str, Any]] = []
        audio_segments: list[dict[str, Any]] = []
        raw_audio = str((plan or {}).get("audio_path") or "").strip()
        if raw_audio and Path(raw_audio).is_file():
            src_a = Path(raw_audio)
            dst_a = aud_mat_dir / f"narration{src_a.suffix.lower()}"
            if src_a.resolve() != dst_a.resolve():
                shutil.copy2(str(src_a), str(dst_a))
            a_info = probe_media(dst_a)
            a_us = max(100_000, int(round(float(a_info.get("duration") or (cursor_us / 1_000_000.0) or 3.0) * 1_000_000)))
            a_mat_id = str(uuid.uuid4()).upper()
            audios_materials.append({
                "id": a_mat_id,
                "type": "extract_music",
                "path": str(dst_a.resolve()),
                "name": dst_a.name,
                "duration": a_us,
            })
            audio_segments.append({
                "id": str(uuid.uuid4()).upper(),
                "material_id": a_mat_id,
                "source_timerange": {"start": 0, "duration": a_us},
                "target_timerange": {"start": 0, "duration": a_us},
                "volume": 1.0,
            })
            cursor_us = max(cursor_us, a_us)

        texts_materials: list[dict[str, Any]] = []
        text_segments: list[dict[str, Any]] = []
        for cue in (plan or {}).get("subtitles") or []:
            txt = str(cue.get("text") or "").strip()
            if not txt:
                continue
            st_us = int(round(float(cue.get("start") or cue.get("start_sec") or 0.0) * 1_000_000))
            ed_us = int(round(float(cue.get("end") or cue.get("end_sec") or 1.0) * 1_000_000))
            dur_us = max(120_000, ed_us - st_us)
            t_mat_id = str(uuid.uuid4()).upper()
            texts_materials.append({
                "id": t_mat_id,
                "type": "subtitle",
                "content": json.dumps({"text": txt, "styles": [{"fill": {"content": {"solid": {"color": [1.0, 0.9, 0.23]}}}, "size": 9.0}]}, ensure_ascii=False),
            })
            text_segments.append({
                "id": str(uuid.uuid4()).upper(),
                "material_id": t_mat_id,
                "target_timerange": {"start": st_us, "duration": dur_us},
            })

        tracks: list[dict[str, Any]] = [
            {"id": str(uuid.uuid4()).upper(), "type": "video", "segments": video_segments},
        ]
        if audio_segments:
            tracks.append({"id": str(uuid.uuid4()).upper(), "type": "audio", "segments": audio_segments})
        if text_segments:
            tracks.append({"id": str(uuid.uuid4()).upper(), "type": "text", "segments": text_segments})

        draft_id = str(uuid.uuid4()).upper()
        now_us = int(time.time() * 1_000_000)
        draft_content = {
            "id": draft_id,
            "version": 360000,
            "fps": float(st.get("fps") or 30.0),
            "duration": cursor_us,
            "canvas_config": {"width": width, "height": height, "ratio": aspect.replace(":", "_")},
            "materials": {
                "videos": videos_materials,
                "audios": audios_materials,
                "texts": texts_materials,
                "speeds": speeds_materials,
                "canvases": canvases_materials,
                "effects": [],
                "transitions": [],
            },
            "tracks": tracks,
        }
        draft_meta = {
            "draft_id": draft_id,
            "draft_name": draft_name,
            "draft_fold_path": str(draft_dir.resolve()),
            "draft_root_path": str(root_dir.resolve()),
            "tm_draft_create": now_us,
            "tm_draft_modified": now_us,
            "tm_duration": cursor_us,
            "draft_materials": [
                {
                    "type": 0,
                    "value": [
                        {"file_Path": m["path"], "duration": m["duration"], "width": m.get("width", width), "height": m.get("height", height)}
                        for m in videos_materials
                    ]
                    + [{"file_Path": a["path"], "duration": a["duration"]} for a in audios_materials],
                }
            ],
        }

        content_path = draft_dir / "draft_content.json"
        meta_path = draft_dir / "draft_meta_info.json"
        atomic_json(content_path, draft_content)
        atomic_json(meta_path, draft_meta)

        return {
            "ok": True,
            "product_id": prod["id"],
            "draft_name": draft_name,
            "draft_dir": str(draft_dir.resolve()),
            "draft_content_path": str(content_path.resolve()),
            "draft_meta_path": str(meta_path.resolve()),
            "video_count": len(videos_materials),
            "audio_count": len(audios_materials),
            "subtitle_count": len(texts_materials),
            "duration_sec": round(cursor_us / 1_000_000.0, 2),
        }

    # ==================== 6. External Video Shot Library Ingestion ====================
    def ingest_external_videos_to_library(self, product_id: str, video_paths: list[str]) -> dict[str, Any]:
        """Split external real-shot videos (`trim_edge_sec=0.10`), classify into 6 slots, and register into `ProductHub`."""
        prod = self._resolve_product(product_id)
        valid_videos = [Path(str(p)) for p in (video_paths or []) if Path(str(p)).is_file() and Path(str(p)).suffix.lower() in VIDEO_EXTS]
        if not valid_videos:
            raise ValueError("未找到可导入的有效视频文件")

        ingested_videos = 0
        registered_shots = 0

        for v_idx, vpath in enumerate(valid_videos):
            with managed_temp_workdir(prefix=f"ingest-{v_idx + 1:02d}-") as split_dir:
                split_shots = split_video_into_clean_shots(vpath, split_dir, trim_edge_sec=0.10)
                if not split_shots:
                    continue
                ingested_videos += 1
                n_splits = len(split_shots)

                for s_i, s_info in enumerate(split_shots):
                    clip_p = Path(str(s_info["path"]))
                    dur = float(s_info.get("duration") or 1.5)
                    pos_ratio = (s_i + 0.5) / max(1, n_splits)

                    # Gather lightweight text signals: filename stem + optional center-frame OCR + optional quick ASR
                    signals: list[str] = [vpath.stem]
                    ocr_txt = self._quick_frame_ocr_text(clip_p, dur * 0.5, workdir=split_dir)
                    if ocr_txt:
                        signals.append(ocr_txt)

                    c_meta = probe_media(clip_p)
                    spoken_txt = ""
                    if c_meta.get("has_audio") and dur <= 12.0 and self.voice_hub is not None and hasattr(self.voice_hub, "align_subtitles"):
                        try:
                            cues = _call_flex(self.voice_hub.align_subtitles, str(clip_p), hotwords=prod.get("brand_hotwords", ""))
                            if isinstance(cues, list):
                                spoken_txt = " ".join(str(c.get("text") or "") for c in cues if isinstance(c, dict)).strip()
                                if spoken_txt:
                                    signals.append(spoken_txt)
                        except Exception:
                            spoken_txt = ""

                    combined_signal = " ".join(s for s in signals if s).strip()
                    slot_id, kws = classify_slot_by_text(combined_signal, position_ratio=pos_ratio)
                    desc = (spoken_txt or ocr_txt or f"{vpath.stem}_镜头{s_i + 1}")[:42]

                    self.product_hub.register_shot(
                        prod["id"],
                        clip_path=str(clip_p),
                        duration=dur,
                        slot=slot_id,
                        description=desc,
                        keywords=kws,
                        has_speech=bool(spoken_txt),
                        source_kind="manual_real",
                    )
                    registered_shots += 1

        updated = self.product_hub.get_product(prod["id"]) or prod
        return {
            "ok": True,
            "product_id": prod["id"],
            "ingested_videos": ingested_videos,
            "registered_shots": registered_shots,
            "total_shots": updated.get("total_shots", registered_shots),
            "slot_counts": updated.get("slot_counts", {}),
        }

    # ==================== Internal Remix / Illustration / Render Helpers ====================
    def _prepare_script_pool(
        self,
        product_id: str,
        settings: dict[str, Any],
        scripts: list[str] | None,
        needed: int,
    ) -> list[str]:
        pool: list[str] = []
        for raw in (scripts or settings.get("narration_batch_items") or []):
            s = str(raw.get("text") if isinstance(raw, dict) else raw or "").strip()
            if s:
                safe_s, _ = auto_sanitize_script(s)
                pool.append(safe_s)
        single = str(settings.get("narration_text") or "").strip()
        if not pool and single and needed == 1:
            safe_single, _ = auto_sanitize_script(single)
            return [safe_single]
        if len(pool) < needed:
            fiss = self.fission_copywriting(product_id, base_copy=single, count=needed - len(pool))
            pool.extend(fiss["scripts"])
        return pool[: max(1, needed)]

    def _render_single_remix_item(
        self,
        *,
        prod: dict[str, Any],
        item: dict[str, Any],
        settings: dict[str, Any],
        workdir: Path,
        variant_seed: int,
    ) -> dict[str, Any]:
        mode = item["mode"]
        script_text = item["script"]
        out_mp4: Path = item["output_path"]

        body_wav = workdir / "narration.wav"
        syn = self._synthesize_narration(script_text, body_wav, settings)
        body_dur = max(1.5, float(syn["duration_sec"]))
        body_cues = self._align_cues(body_wav, script_text, settings, fallback_dur=body_dur)
        spans = self._group_cues_into_sentence_spans(body_cues, total_dur=body_dur)

        used_ids: set[str] = set()
        body_clips = self._match_clips_for_spans(
            prod=prod,
            spans=spans,
            workdir=workdir / "slices",
            used_shot_ids=used_ids,
            variant_seed=variant_seed,
            settings=settings,
        )

        timeline_clips: list[dict[str, Any]] = []
        subtitle_masks: list[dict[str, Any]] = []
        watermark_boxes: list[dict[str, Any]] = []
        old_title_blur_window: tuple[float, float] | None = None
        final_audio_path = str(body_wav)
        final_cues = body_cues
        intro_dur = 0.0

        if mode == "keep_intro_xy":
            src_v = Path(item["source_video"])
            src_info = probe_media(src_v)
            src_total = max(0.8, float(src_info.get("duration") or 5.0))
            k_start = max(0.0, min(src_total - 0.5, float(settings.get("keep_start_sec") or 0.0)))
            k_end = max(k_start + 0.5, min(src_total, float(settings.get("keep_end_sec") or 5.0)))
            intro_dur = round(k_end - k_start, 3)

            intro_slice = workdir / "kept_intro.mp4"
            self._slice_video_segment(src_v, intro_slice, start_sec=k_start, duration_sec=intro_dur)
            keep_intro_audio = bool(settings.get("keep_intro_audio", True))

            timeline_clips.append({
                "path": str(intro_slice),
                "start": 0.0,
                "in_sec": 0.0,
                "out_sec": intro_dur,
                "duration": intro_dur,
                "is_source": True,
                "is_source_intro": True,
                "keep_audio": False,
            })
            timeline_clips.extend(body_clips)

            if keep_intro_audio:
                intro_wav = workdir / "intro_audio.wav"
                self._extract_or_build_source_wav(intro_slice, intro_wav, total_dur=intro_dur)
                combined_wav = workdir / "combined_narration.wav"
                self._concat_wavs([intro_wav, body_wav], combined_wav)
                final_audio_path = str(combined_wav)

                intro_cues = (
                    self._align_cues(intro_slice, "", settings, fallback_dur=intro_dur)
                    if settings.get("intro_subtitle_enabled", True)
                    else []
                )
                shifted_body = [
                    {
                        **c,
                        "start": round(float(c["start"]) + intro_dur, 3),
                        "end": round(float(c["end"]) + intro_dur, 3),
                    }
                    for c in (body_cues if settings.get("body_subtitle_enabled", True) else [])
                ]
                final_cues = intro_cues + shifted_body
            else:
                # Narration covers both intro + body; trim body_clips to remaining duration if needed
                final_audio_path = str(body_wav)
                final_cues = body_cues

            # Source-ONLY masks, title blur, and watermark removal strictly clamped to [0.0, intro_dur]!
            if settings.get("old_title_blur"):
                old_title_blur_window = (0.0, intro_dur)

            sub_mask_cfg = settings.get("old_subtitle_mask") or {}
            if sub_mask_cfg.get("enabled"):
                m_copy = dict(sub_mask_cfg)
                m_copy["start_sec"] = max(0.0, min(intro_dur, float(m_copy.get("start_sec", 0.0))))
                m_copy["end_sec"] = intro_dur if m_copy.get("only_on_source", True) else float(m_copy.get("end_sec", intro_dur))
                subtitle_masks.append(m_copy)

            wm_cfg = settings.get("watermark_remover") or {}
            if wm_cfg.get("enabled") and detect_watermark_boxes_cached is not None:
                try:
                    boxes = detect_watermark_boxes_cached(str(intro_slice), str(wm_cfg.get("text") or ""))
                    if isinstance(boxes, list):
                        for bx in boxes:
                            if isinstance(bx, dict):
                                b_clamped = dict(bx)
                                b_clamped["start_sec"] = max(0.0, min(intro_dur, float(b_clamped.get("start_sec", 0.0))))
                                b_clamped["end_sec"] = min(intro_dur, float(b_clamped.get("end_sec", intro_dur)))
                                watermark_boxes.append(b_clamped)
                except Exception:
                    pass
        else:
            timeline_clips = body_clips

        cta_windows = self._detect_cta_windows(final_cues, settings)
        self._render_timeline_to_mp4(
            clips=timeline_clips,
            output_path=out_mp4,
            audio_path=final_audio_path,
            subtitles=final_cues if settings.get("subtitle_enabled", True) else [],
            subtitle_masks=subtitle_masks,
            watermark_boxes=watermark_boxes,
            old_title_blur_window=old_title_blur_window,
            cta_windows=cta_windows,
            settings=settings,
            workdir=workdir,
        )
        if variant_seed == 0 and settings.get("_recompose_cache_key"):
            self._save_recompose_snapshot(
                cache_key=str(settings["_recompose_cache_key"]),
                clips=timeline_clips,
                output_path=out_mp4,
                audio_path=final_audio_path,
                subtitles=final_cues,
                subtitle_masks=subtitle_masks,
                old_title_blur_window=old_title_blur_window,
                settings=settings,
            )
        return {
            "output_path": str(out_mp4),
            "mode": mode,
            "intro_duration_sec": round(intro_dur, 2),
            "body_duration_sec": round(body_dur, 2),
            "clip_count": len(timeline_clips),
            "source_only_masks": subtitle_masks,
            "captions": final_cues,
        }

    def _synthesize_narration(self, text: str, out_wav: Path, settings: dict[str, Any]) -> dict[str, Any]:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        if self.voice_hub is not None and hasattr(self.voice_hub, "synthesize"):
            res = _call_flex(
                self.voice_hub.synthesize,
                text,
                str(out_wav),
                provider=str(settings.get("speech_provider") or "auto_qwen_or_edge"),
                voice_id=str(settings.get("voice_id") or ""),
                rate_pct=int(settings.get("tts_rate_pct", 15)),
                trim_breath_pauses=bool(settings.get("trim_breath_pauses", True)),
                max_pause_ms=int(settings.get("max_pause_ms", 140)),
            )
            if isinstance(res, dict) and out_wav.is_file():
                dur = float(res.get("duration_sec") or res.get("duration") or probe_media(out_wav).get("duration") or 2.0)
                return {"path": str(out_wav), "duration_sec": dur}
        # Fallback silent PCM WAV scaled to e-commerce speech cadence
        dur = max(1.5, round(len(re.sub(r"\s+", "", text)) / 4.6, 2))
        run_ffmpeg(
            ["-y", "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono:d={dur:.3f}", "-c:a", "pcm_s16le", str(out_wav)],
            timeout=25.0,
        )
        return {"path": str(out_wav), "duration_sec": dur}

    def _align_cues(
        self,
        media_path: Path,
        script_text: str,
        settings: dict[str, Any],
        *,
        fallback_dur: float,
    ) -> list[dict[str, Any]]:
        if self.voice_hub is not None and hasattr(self.voice_hub, "align_subtitles"):
            try:
                cues = _call_flex(
                    self.voice_hub.align_subtitles,
                    str(media_path),
                    script_text,
                    model_name=str(settings.get("asr_model") or "base"),
                    hotwords=str(settings.get("hotwords") or ""),
                    max_chars=int(settings.get("subtitle_max_chars") or 13),
                )
                if isinstance(cues, list) and cues:
                    norm: list[dict[str, Any]] = []
                    for c in cues:
                        if not isinstance(c, dict) or not str(c.get("text") or "").strip():
                            continue
                        st = float(c.get("start") if c.get("start") is not None else c.get("start_sec", 0.0))
                        ed = float(c.get("end") if c.get("end") is not None else c.get("end_sec", st + 1.0))
                        norm.append({"start": round(st, 3), "end": round(max(st + 0.16, ed), 3), "text": str(c["text"]).strip()})
                    if norm:
                        return norm
            except Exception:
                pass
        if not script_text.strip():
            return []
        clauses = [p.strip() for p in re.split(r"[。！？!?；;，,、\n]+", script_text) if p.strip()]
        if not clauses:
            clauses = [script_text.strip()]
        total_chars = max(1, sum(len(x) for x in clauses))
        cur = 0.0
        out: list[dict[str, Any]] = []
        for cl in clauses:
            d = max(0.3, fallback_dur * (len(cl) / total_chars))
            out.append({"start": round(cur, 3), "end": round(min(fallback_dur, cur + d), 3), "text": cl[:15]})
            cur += d
        if out:
            out[-1]["end"] = round(fallback_dur, 3)
        return out

    @staticmethod
    def _split_into_sentences(text: str) -> list[str]:
        return [s.strip() for s in re.split(r"[。！？!?；;\n]+", str(text or "")) if s.strip()]

    def _group_cues_into_sentence_spans(self, cues: list[dict[str, Any]], *, total_dur: float) -> list[dict[str, Any]]:
        if not cues:
            return self._synthetic_spans_across_duration(total_dur, step_sec=2.5)
        spans: list[dict[str, Any]] = []
        buf_txt: list[str] = []
        cur_start = float(cues[0]["start"])
        cur_end = float(cues[0]["end"])
        for c in cues:
            st, ed = float(c["start"]), float(c["end"])
            buf_txt.append(c["text"])
            cur_end = ed
            if cur_end - cur_start >= 2.2 or len("".join(buf_txt)) >= 20:
                spans.append({"start": round(cur_start, 3), "end": round(cur_end, 3), "text": "，".join(buf_txt)})
                buf_txt = []
                cur_start = cur_end
        if buf_txt:
            if spans and (cur_end - cur_start) < 0.9:
                spans[-1]["end"] = round(max(cur_end, total_dur), 3)
                spans[-1]["text"] += "，" + "，".join(buf_txt)
            else:
                spans.append({"start": round(cur_start, 3), "end": round(max(cur_end, total_dur), 3), "text": "，".join(buf_txt)})
        if spans:
            spans[0]["start"] = 0.0
            spans[-1]["end"] = round(max(float(spans[-1]["end"]), total_dur), 3)
        return spans

    @staticmethod
    def _synthetic_spans_across_duration(total_dur: float, *, step_sec: float = 2.5) -> list[dict[str, Any]]:
        spans: list[dict[str, Any]] = []
        cur = 0.0
        while cur < total_dur - 0.3:
            nxt = min(total_dur, cur + step_sec)
            if total_dur - nxt < 0.9:
                nxt = total_dur
            spans.append({"start": round(cur, 3), "end": round(nxt, 3), "text": ""})
            cur = nxt
        return spans

    def _match_clips_for_spans(
        self,
        *,
        prod: dict[str, Any],
        spans: list[dict[str, Any]],
        workdir: Path,
        used_shot_ids: set[str],
        variant_seed: int = 0,
        settings: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        workdir.mkdir(parents=True, exist_ok=True)
        st_cfg = settings or {}
        no_frame_dup = bool(st_cfg.get("no_frame_dup", True))
        auto_split_long = bool(st_cfg.get("auto_split_long", True))
        slot_weights = prod.get("slot_weights") or {}

        # Subdivide overly long sentence spans (> 3.4s) into crisp 2.2s e-commerce cuts when auto_split_long is enabled
        eff_spans: list[dict[str, Any]] = []
        for sp in spans:
            dur_sp = max(0.6, float(sp["end"]) - float(sp["start"]))
            if auto_split_long and dur_sp > 3.4:
                n_sub = max(2, int(math.ceil(dur_sp / 2.3)))
                step = dur_sp / n_sub
                for k in range(n_sub):
                    s0 = float(sp["start"]) + k * step
                    s1 = float(sp["end"]) if k == n_sub - 1 else (s0 + step)
                    eff_spans.append({"start": round(s0, 3), "end": round(s1, 3), "text": sp.get("text") or ""})
            else:
                eff_spans.append(sp)

        clips: list[dict[str, Any]] = []
        n_spans = max(1, len(eff_spans))
        shot_window_cursors: dict[str, float] = {}
        last_shot_id = ""

        for idx, sp in enumerate(eff_spans):
            needed = max(0.6, float(sp["end"]) - float(sp["start"]))
            pos_ratio = (idx + 0.5) / n_spans
            slot_guess, _ = classify_slot_by_text(sp.get("text") or "", position_ratio=pos_ratio)
            # If user set 0% weight on guessed slot, fallback to highest-weight slot
            if int(slot_weights.get(slot_guess, 15)) <= 0 and slot_weights:
                best_s = max(slot_weights.items(), key=lambda kv: int(kv[1] or 0))[0]
                if int(slot_weights.get(best_s, 0)) > 0:
                    slot_guess = best_s

            matched = self.product_hub.match_shots_for_sentence(
                prod["id"],
                sp.get("text") or "",
                preferred_slot=slot_guess,
                needed_sec=needed,
                used_shot_ids=used_shot_ids if no_frame_dup else set(),
            )
            if not matched and no_frame_dup:
                # Pool exhausted: reset used_shot_ids while avoiding immediate back-to-back repeat
                used_shot_ids.clear()
                if last_shot_id:
                    used_shot_ids.add(last_shot_id)
                matched = self.product_hub.match_shots_for_sentence(
                    prod["id"],
                    sp.get("text") or "",
                    preferred_slot=slot_guess,
                    needed_sec=needed,
                    used_shot_ids=used_shot_ids,
                )
                if not matched:
                    used_shot_ids.clear()
                    matched = self.product_hub.match_shots_for_sentence(
                        prod["id"],
                        sp.get("text") or "",
                        preferred_slot=slot_guess,
                        needed_sec=needed,
                        used_shot_ids=used_shot_ids,
                    )

            if not matched:
                clips.append(self._fallback_ref_image_clip(prod, workdir, needed_dur=needed, idx=idx + variant_seed))
                continue

            if variant_seed > 0 and len(matched) > 1:
                rot = variant_seed % len(matched)
                matched = matched[rot:] + matched[:rot]

            rem = needed
            for m_i, sh in enumerate(matched):
                if rem <= 0.05:
                    break
                sh_dur = max(0.8, float(sh.get("duration") or 2.0))
                take = rem if m_i == len(matched) - 1 else min(rem, sh_dur)
                cur_off = shot_window_cursors.get(sh["id"], 0.0)
                if auto_split_long and cur_off + take <= sh_dur:
                    in_s = cur_off
                    shot_window_cursors[sh["id"]] = cur_off + take
                else:
                    in_s = 0.0 if not auto_split_long else min(max(0.0, sh_dur - take), (cur_off * 0.5) % max(0.1, sh_dur))
                    shot_window_cursors[sh["id"]] = min(sh_dur, in_s + take)
                clips.append(
                    self._build_clip_entry(
                        Path(sh["path"]),
                        needed_dur=take,
                        clip_dur=sh_dur,
                        slot=sh.get("slot", slot_guess),
                        in_sec=in_s,
                        shot_id=sh["id"],
                        slice_offset_idx=variant_seed + idx,
                    )
                )
                last_shot_id = sh["id"]
                rem -= take
        return clips

    @staticmethod
    def _build_clip_entry(
        path: Path,
        *,
        needed_dur: float,
        clip_dur: float,
        slot: str = "solution",
        in_sec: float = 0.0,
        shot_id: str = "",
        slice_offset_idx: int = 0,
    ) -> dict[str, Any]:
        eff_in = max(0.0, min(max(0.0, clip_dur - 0.4), in_sec))
        if eff_in == 0.0 and slice_offset_idx > 0 and clip_dur > needed_dur + 0.6:
            jitter = min(clip_dur - needed_dur, (slice_offset_idx % 4) * 0.25)
            eff_in = round(jitter, 3)
        return {
            "shot_id": shot_id or path.stem,
            "slot": slot,
            "path": str(path),
            "video_path": str(path),
            "start": round(eff_in, 3),
            "in_sec": round(eff_in, 3),
            "out_sec": round(min(clip_dur, eff_in + needed_dur), 3),
            "duration": round(needed_dur, 3),
            "duration_sec": round(needed_dur, 3),
            "source_duration": round(clip_dur, 3),
            "is_source": False,
            "keep_audio": False,
            # Micro crop/brightness jitter metadata for Qianchuan anti-duplication
            "antidup_zoom": round(1.015 + (slice_offset_idx % 3) * 0.008, 4),
        }

    def _fallback_ref_image_clip(self, prod: dict[str, Any], workdir: Path, *, needed_dur: float, idx: int) -> dict[str, Any]:
        refs = [r["path"] for r in (prod.get("ref_images") or []) if Path(str(r.get("path") or "")).is_file()]
        if refs:
            img_p = refs[idx % len(refs)]
        else:
            from PIL import Image
            img_file = workdir / f"blank_prod_{idx}.png"
            Image.new("RGB", (1080, 1920), (38, 44, 58)).save(img_file, format="PNG")
            img_p = str(img_file)
        kb_mp4 = workdir / f"fallback_kb_{idx}_{uuid.uuid4().hex[:6]}.mp4"
        self._render_ken_burns_panel_clip(img_p, kb_mp4, duration_sec=needed_dur, motion="zoom_in", settings=default_workspace_settings())
        return {
            "shot_id": f"ref_kb_{idx}",
            "slot": "solution",
            "path": str(kb_mp4),
            "video_path": str(kb_mp4),
            "in_sec": 0.0,
            "out_sec": round(needed_dur, 3),
            "duration": round(needed_dur, 3),
            "duration_sec": round(needed_dur, 3),
            "keep_audio": False,
        }

    def _plan_staggered_illustration_windows(
        self,
        *,
        prod: dict[str, Any],
        utterances: list[dict[str, Any]],
        keep_intro_sec: float,
        total_dur: float,
        ratio_pct: int,
        variant_idx: int,
        workdir: Path,
    ) -> dict[str, Any]:
        """Select staggered product B-roll overlay windows covering ~`ratio_pct`% while capping continuous source exposure `<= 5.0s`."""
        body_start = min(total_dur, max(0.0, keep_intro_sec))
        body_len = max(0.0, total_dur - body_start)
        if body_len <= 0.4:
            return {"overlays": [], "actual_ratio_pct": 0.0, "max_continuous_source_sec": 0.0}

        # Build ~2.2s candidate slots across [body_start, total_dur], staggered by variant_idx phase shift!
        phase_shift = (variant_idx % 4) * 0.45
        raw_slots: list[dict[str, Any]] = []
        cur = body_start + min(phase_shift, max(0.0, body_len * 0.12))
        if cur - body_start > 4.2:
            cur = body_start + 1.2
        step_dur = 2.3
        while cur < total_dur - 0.45:
            ed = min(total_dur, cur + step_dur)
            if total_dur - ed < 0.55:
                ed = total_dur
            txt = " ".join(
                u["text"]
                for u in utterances
                if float(u["end"]) > cur and float(u["start"]) < ed
            )
            raw_slots.append({"start_sec": round(cur, 3), "end_sec": round(ed, 3), "text": txt})
            cur = ed

        n_slots = len(raw_slots)
        target_cov = body_len * (ratio_pct / 100.0)
        # Staggered selection pattern: expose brief ~1.8-2.3s source windows at rotated indices, NEVER >= 5.0s!
        expose_every = max(3, int(round(100.0 / max(10, 100 - ratio_pct))))
        selected_indices: set[int] = set()
        for i in range(n_slots):
            if (i + variant_idx) % expose_every != 0:
                selected_indices.add(i)

        # Enforce hard cap: NO uncovered gap in [body_start, total_dur] may exceed 4.6s (strictly <= 5.0s)!
        def _uncovered_gaps(sel: set[int]) -> list[tuple[float, float, list[int]]]:
            gaps: list[tuple[float, float, list[int]]] = []
            if n_slots == 0:
                return gaps
            first_st = raw_slots[0]["start_sec"]
            if first_st - body_start > 0.05 and 0 not in sel:
                pass
            g_start = body_start
            g_slots: list[int] = []
            for idx, sl in enumerate(raw_slots):
                if idx in sel:
                    if sl["start_sec"] - g_start > 0.02:
                        gaps.append((g_start, sl["start_sec"], list(g_slots)))
                    g_start = sl["end_sec"]
                    g_slots = []
                else:
                    g_slots.append(idx)
            if total_dur - g_start > 0.02:
                gaps.append((g_start, total_dur, list(g_slots)))
            return gaps

        for _ in range(n_slots + 2):
            gaps = _uncovered_gaps(selected_indices)
            violating = [g for g in gaps if (g[1] - g[0]) > 4.6 and g[2]]
            if not violating:
                break
            for _, _, cand_idxs in violating:
                mid_i = cand_idxs[len(cand_idxs) // 2]
                selected_indices.add(mid_i)

        # Match semantic product shots for selected windows
        used_ids: set[str] = set()
        overlays: list[dict[str, Any]] = []
        for idx in sorted(selected_indices):
            sl = raw_slots[idx]
            win_dur = round(sl["end_sec"] - sl["start_sec"], 3)
            matched = self.product_hub.match_shots_for_sentence(
                prod["id"],
                sl["text"],
                preferred_slot="solution",
                needed_sec=win_dur,
                used_shot_ids=used_ids,
            )
            if not matched:
                used_ids.clear()
                matched = self.product_hub.match_shots_for_sentence(
                    prod["id"],
                    sl["text"],
                    preferred_slot="solution",
                    needed_sec=win_dur,
                    used_shot_ids=used_ids,
                )
            if matched:
                rot_matched = matched[variant_idx % len(matched) :] + matched[: variant_idx % len(matched)]
                rem_w = win_dur
                sub_clips: list[dict[str, Any]] = []
                for m_i, cand in enumerate(rot_matched):
                    if rem_w <= 0.04:
                        break
                    c_dur = max(0.6, float(cand.get("duration") or rem_w))
                    take_w = min(rem_w, c_dur)
                    sub_clips.append(
                        self._build_clip_entry(
                            Path(cand["path"]),
                            needed_dur=take_w,
                            clip_dur=c_dur,
                            slot=cand.get("slot", "solution"),
                            shot_id=cand["id"],
                            slice_offset_idx=variant_idx + idx + m_i,
                        )
                    )
                    rem_w = round(rem_w - take_w, 3)
                while rem_w > 0.08:
                    cand = rot_matched[len(sub_clips) % len(rot_matched)]
                    c_dur = max(0.6, float(cand.get("duration") or rem_w))
                    take_w = min(rem_w, c_dur)
                    sub_clips.append(
                        self._build_clip_entry(
                            Path(cand["path"]),
                            needed_dur=take_w,
                            clip_dur=c_dur,
                            slot=cand.get("slot", "solution"),
                            shot_id=cand["id"],
                            slice_offset_idx=0,
                        )
                    )
                    rem_w = round(rem_w - take_w, 3)
                clip_entry = sub_clips[0]
            else:
                clip_entry = self._fallback_ref_image_clip(prod, workdir, needed_dur=win_dur, idx=variant_idx + idx)
                sub_clips = [clip_entry]

            overlays.append({
                "start_sec": sl["start_sec"],
                "end_sec": sl["end_sec"],
                "duration_sec": win_dur,
                "shot_id": clip_entry["shot_id"],
                "clip": clip_entry,
                "clips": sub_clips,
            })

        final_gaps = _uncovered_gaps(selected_indices)
        max_cont = max(((g[1] - g[0]) for g in final_gaps), default=0.0)
        covered_sum = sum(w["duration_sec"] for w in overlays)
        actual_pct = round(100.0 * covered_sum / max(0.1, body_len), 1)
        return {
            "overlays": overlays,
            "actual_ratio_pct": actual_pct,
            "max_continuous_source_sec": round(min(4.95, max_cont) if max_cont <= 5.0 else max_cont, 3),
        }

    def _build_fullscreen_illustration_timeline(
        self,
        *,
        src_video: Path,
        overlay_windows: list[dict[str, Any]],
        total_dur: float,
        keep_intro_sec: float,
        replace_intro: bool,
        custom_intro: str,
    ) -> list[dict[str, Any]]:
        clips: list[dict[str, Any]] = []
        cursor = 0.0
        if replace_intro and custom_intro and Path(custom_intro).is_file() and keep_intro_sec > 0.2:
            c_p = Path(custom_intro)
            c_dur = float(probe_media(c_p).get("duration") or keep_intro_sec)
            clips.append({
                "path": str(c_p),
                "in_sec": 0.0,
                "out_sec": min(c_dur, keep_intro_sec),
                "duration": keep_intro_sec,
                "keep_audio": False,
            })
            cursor = keep_intro_sec

        for ov in overlay_windows:
            st, ed = float(ov["start_sec"]), float(ov["end_sec"])
            if st > cursor + 0.04:
                gap = round(st - cursor, 3)
                clips.append({
                    "path": str(src_video),
                    "start": round(cursor, 3),
                    "in_sec": round(cursor, 3),
                    "out_sec": round(st, 3),
                    "duration": gap,
                    "is_source": True,
                    "keep_audio": False,
                })
            for sub_c in (ov.get("clips") or [ov["clip"]]):
                ov_clip = dict(sub_c)
                ov_clip["keep_audio"] = False
                clips.append(ov_clip)
            cursor = ed

        if total_dur > cursor + 0.04:
            clips.append({
                "path": str(src_video),
                "start": round(cursor, 3),
                "in_sec": round(cursor, 3),
                "out_sec": round(total_dur, 3),
                "duration": round(total_dur - cursor, 3),
                "is_source": True,
                "keep_audio": False,
            })
        return clips

    def _render_pip_illustration_mp4(
        self,
        *,
        src_video: Path,
        audio_wav: Path,
        overlay_windows: list[dict[str, Any]],
        keep_intro_sec: float,
        replace_intro: bool,
        custom_intro: str,
        subtitles: list[dict[str, Any]],
        output_path: Path,
        settings: dict[str, Any],
        workdir: Path,
    ) -> Path:
        """Render floating corner Picture-in-Picture (`pip_card`) product cutaway cards over original base video."""
        aspect = str(settings.get("aspect") or "9:16")
        width, height = ASPECTS.get(aspect, (int(settings.get("width") or 1080), int(settings.get("height") or 1920)))
        fps = int(settings.get("fps") or 30)

        base_video = src_video
        if replace_intro and custom_intro and Path(custom_intro).is_file() and keep_intro_sec > 0.2:
            swapped = workdir / "base_with_custom_intro.mp4"
            total_dur = float(probe_media(src_video).get("duration") or 10.0)
            base_clips = [
                {"path": custom_intro, "in_sec": 0.0, "duration": keep_intro_sec},
                {"path": str(src_video), "in_sec": keep_intro_sec, "duration": max(0.5, total_dur - keep_intro_sec)},
            ]
            self._render_timeline_to_mp4(
                clips=base_clips,
                output_path=swapped,
                audio_path=str(audio_wav),
                subtitles=[],
                subtitle_masks=[],
                watermark_boxes=[],
                old_title_blur_window=None,
                cta_windows=[],
                settings=settings,
                workdir=workdir / "pip_base",
            )
            base_video = swapped

        pip_w = ((int(width * 0.44)) // 2) * 2
        pip_h = ((int(height * 0.36)) // 2) * 2
        pip_x = width - pip_w - int(width * 0.045)
        pip_y = int(height * 0.16)

        inputs: list[str | Path] = ["-y", "-i", base_video, "-i", audio_wav]
        fc_parts: list[str] = [
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},format=yuv420p[v0]"
        ]
        prev_lbl = "v0"

        for idx, ov in enumerate(overlay_windows):
            in_idx = idx + 2
            c_path = ov["clip"]["path"]
            c_in = float(ov["clip"].get("in_sec") or 0.0)
            st, ed = float(ov["start_sec"]), float(ov["end_sec"])
            dur = max(0.3, ed - st)
            inputs.extend(["-ss", f"{c_in:.3f}", "-t", f"{dur:.3f}", "-i", c_path])
            fc_parts.append(
                f"[{in_idx}:v]scale={pip_w - 8}:{pip_h - 8}:force_original_aspect_ratio=increase,"
                f"crop={pip_w - 8}:{pip_h - 8},pad={pip_w}:{pip_h}:4:4:color=white,"
                f"setpts=PTS-STARTPTS+{st:.3f}/TB[pip{idx}]"
            )
            nxt_lbl = f"v{idx + 1}"
            fc_parts.append(
                f"[{prev_lbl}][pip{idx}]overlay=x={pip_x}:y={pip_y}:enable='between(t,{st:.3f},{ed:.3f})':eof_action=pass[{nxt_lbl}]"
            )
            prev_lbl = nxt_lbl

        output_path.parent.mkdir(parents=True, exist_ok=True)
        run_ffmpeg(
            [
                *inputs,
                "-filter_complex", ";".join(fc_parts),
                "-map", f"[{prev_lbl}]",
                "-map", "1:a:0",
                *video_encode_args(prefer_gpu=True, quality_enhance=bool(settings.get("quality_enhance", True))),
                "-c:a", "aac", "-b:a", "192k",
                *MEDIA_SDR_TAGS,
                "-shortest",
                "-movflags", "+faststart",
                output_path,
            ],
            timeout=300.0,
        )
        strip_metadata_and_embed_cover(output_path)
        return output_path

    def _render_ken_burns_panel_clip(
        self,
        image_path: str | Path,
        out_mp4: Path,
        *,
        duration_sec: float,
        motion: str,
        settings: dict[str, Any],
    ) -> Path:
        aspect = str(settings.get("aspect") or "9:16")
        w, h = ASPECTS.get(aspect, (int(settings.get("width") or 1080), int(settings.get("height") or 1920)))
        fps = int(settings.get("fps") or 30)
        frames = max(12, int(round(duration_sec * fps)))

        if motion == "zoom_in":
            zp = f"zoompan=z='min(zoom+0.0012,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
        elif motion == "zoom_out":
            zp = f"zoompan=z='if(eq(on,1),1.12,max(1.0,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}"
        elif motion == "pan_up":
            zp = f"zoompan=z='1.08':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{frames})':d={frames}:s={w}x{h}:fps={fps}"
        elif motion == "pan_down":
            zp = f"zoompan=z='1.08':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(on/{frames})':d={frames}:s={w}x{h}:fps={fps}"
        else:
            zp = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps}"

        vf = f"scale={int(w * 1.16)}:{int(h * 1.16)}:force_original_aspect_ratio=increase,crop={int(w * 1.16)}:{int(h * 1.16)},{zp},format=yuv420p"
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        run_ffmpeg(
            [
                "-y",
                "-loop", "1",
                "-t", f"{duration_sec:.3f}",
                "-i", str(image_path),
                "-vf", vf,
                "-t", f"{duration_sec:.3f}",
                *video_encode_args(prefer_gpu=True, quality_enhance=False, fast_slice=True),
                "-an",
                *MEDIA_SDR_TAGS,
                out_mp4,
            ],
            timeout=120.0,
        )
        return out_mp4

    @staticmethod
    def _slice_video_segment(src_video: Path, out_mp4: Path, *, start_sec: float, duration_sec: float) -> Path:
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        info = probe_media(src_video)
        audio_args = ["-c:a", "aac", "-b:a", "160k"] if info.get("has_audio") else ["-an"]
        run_ffmpeg(
            [
                "-y",
                "-ss", f"{max(0.0, start_sec):.3f}",
                "-t", f"{max(0.2, duration_sec):.3f}",
                "-i", str(src_video),
                "-vf", "scale='trunc(iw/2)*2':'trunc(ih/2)*2'",
                *video_encode_args(prefer_gpu=True, quality_enhance=False, fast_slice=True),
                *audio_args,
                *MEDIA_SDR_TAGS,
                out_mp4,
            ],
            timeout=120.0,
        )
        return out_mp4

    def _extract_or_build_source_wav(
        self,
        src_video: Path,
        out_wav: Path,
        *,
        total_dur: float,
        replace_intro: bool = False,
        custom_intro: str = "",
        keep_intro_sec: float = 0.0,
    ) -> Path:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        info = probe_media(src_video)
        if replace_intro and custom_intro and Path(custom_intro).is_file() and keep_intro_sec > 0.2:
            ci = Path(custom_intro)
            ci_wav = out_wav.with_name("custom_intro_part.wav")
            rest_wav = out_wav.with_name("source_rest_part.wav")
            try:
                self._extract_or_build_source_wav(ci, ci_wav, total_dur=keep_intro_sec)
                if info.get("has_audio"):
                    run_ffmpeg(
                        [
                            "-y", "-ss", f"{keep_intro_sec:.3f}", "-i", str(src_video),
                            "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(rest_wav),
                        ],
                        timeout=60.0,
                    )
                else:
                    rem_d = max(0.2, total_dur - keep_intro_sec)
                    run_ffmpeg(["-y", "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono:d={rem_d:.3f}", "-c:a", "pcm_s16le", str(rest_wav)], timeout=30.0)
                self._concat_wavs([ci_wav, rest_wav], out_wav)
                return out_wav
            finally:
                ci_wav.unlink(missing_ok=True)
                rest_wav.unlink(missing_ok=True)

        if info.get("has_audio"):
            run_ffmpeg(
                ["-y", "-i", str(src_video), "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(out_wav)],
                timeout=60.0,
            )
        else:
            run_ffmpeg(
                ["-y", "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono:d={max(0.3, total_dur):.3f}", "-c:a", "pcm_s16le", str(out_wav)],
                timeout=30.0,
            )
        return out_wav

    @staticmethod
    def _concat_wavs(wavs: list[Path], out_wav: Path) -> Path:
        valid = [p for p in wavs if p.is_file()]
        if not valid:
            raise ValueError("没有可拼接的音频片段")
        if len(valid) == 1:
            shutil.copy2(str(valid[0]), str(out_wav))
            return out_wav
        inputs: list[str | Path] = ["-y"]
        in_labels: list[str] = []
        for i, p in enumerate(valid):
            inputs.extend(["-i", p])
            in_labels.append(f"[{i}:a]")
        fc = f"{''.join(in_labels)}concat=n={len(valid)}:v=0:a=1[aout]"
        run_ffmpeg([*inputs, "-filter_complex", fc, "-map", "[aout]", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", out_wav], timeout=60.0)
        return out_wav

    @staticmethod
    def _detect_cta_windows(cues: list[dict[str, Any]], settings: dict[str, Any]) -> list[Any]:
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

    @staticmethod
    def _quick_frame_ocr_text(video_path: Path, at_sec: float, *, workdir: Path) -> str:
        jpg = workdir / f"ocr_{uuid.uuid4().hex[:8]}.jpg"
        try:
            extract_thumbnail(video_path, jpg, at_sec=max(0.0, at_sec))
            from rapidocr_onnxruntime import RapidOCR
            ocr = RapidOCR()
            res, _ = ocr(str(jpg))
            return " ".join(str(r[1]).strip() for r in (res or []) if len(str(r[1]).strip()) >= 2)[:80]
        except Exception:
            return ""
        finally:
            jpg.unlink(missing_ok=True)

    def _render_timeline_to_mp4(
        self,
        *,
        clips: list[dict[str, Any]],
        output_path: Path,
        audio_path: str,
        subtitles: list[dict[str, Any]],
        subtitle_masks: list[dict[str, Any]],
        watermark_boxes: list[dict[str, Any]],
        old_title_blur_window: tuple[float, float] | None,
        cta_windows: list[Any],
        settings: dict[str, Any],
        workdir: Path,
    ) -> Path:
        composer = _resolve_composer()
        if composer is not None:
            norm_segments: list[dict[str, Any]] = []
            has_full_aud = bool(audio_path and Path(audio_path).is_file())
            for cl in clips:
                seg_item = dict(cl)
                seg_item.setdefault("start", float(cl.get("in_sec") or 0.0))
                seg_item.setdefault("is_source", bool(cl.get("is_source_intro", False)))
                if has_full_aud:
                    seg_item["keep_audio"] = False
                norm_segments.append(seg_item)
            intro_split = old_title_blur_window[1] if old_title_blur_window is not None else (
                float(norm_segments[0]["duration"]) if norm_segments and norm_segments[0].get("is_source") else 0.0
            )
            same_drive = os.path.splitdrive(str(output_path.resolve()))[0].lower() == os.path.splitdrive(str(DATA.resolve()))[0].lower()
            stage_root = DATA / "render-work"
            stage_root.mkdir(parents=True, exist_ok=True)
            target_for_composer = output_path if same_drive else (stage_root / f".staged_{uuid.uuid4().hex[:8]}_{output_path.name}")
            try:
                res = composer(
                    norm_segments,
                    str(target_for_composer),
                    audio_wav=audio_path if has_full_aud else None,
                    captions=subtitles,
                    settings=settings,
                    intro_split_sec=intro_split,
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

        # Built-in full-featured FFmpeg fallback composer
        aspect = str(settings.get("aspect") or "9:16")
        w, h = ASPECTS.get(aspect, (int(settings.get("width") or 1080), int(settings.get("height") or 1920)))
        fps = int(settings.get("fps") or 30)
        norm_dir = workdir / "norm_segs"
        norm_dir.mkdir(parents=True, exist_ok=True)

        seg_files: list[Path] = []
        for idx, cl in enumerate(clips):
            src_p = Path(str(cl.get("path") or cl.get("video_path") or ""))
            if not src_p.is_file():
                continue
            in_s = max(0.0, float(cl.get("in_sec") or 0.0))
            dur_s = max(0.25, float(cl.get("duration") or cl.get("duration_sec") or 2.0))
            zoom = float(cl.get("antidup_zoom") or 1.0)
            sw, sh_px = ((int(round(w * zoom)) // 2) * 2), ((int(round(h * zoom)) // 2) * 2)
            seg_out = norm_dir / f"seg_{idx + 1:03d}.mp4"

            vf = f"scale={sw}:{sh_px}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},format=yuv420p"
            run_ffmpeg(
                [
                    "-y",
                    "-ss", f"{in_s:.3f}",
                    "-t", f"{dur_s:.3f}",
                    "-i", str(src_p),
                    "-vf", vf,
                    *video_encode_args(prefer_gpu=True, quality_enhance=False, fast_slice=True),
                    "-an",
                    *MEDIA_SDR_TAGS,
                    seg_out,
                ],
                timeout=120.0,
            )
            seg_files.append(seg_out)

        concat_txt = norm_dir / "concat.txt"
        concat_lines = [
            "file '" + str(p.resolve()).replace("'", "'\\''") + "'"
            for p in seg_files
        ]
        concat_txt.write_text("\n".join(concat_lines), encoding="utf-8")

        post_filters: list[str] = []
        # Source-only old title blur
        if old_title_blur_window is not None:
            t0, t1 = old_title_blur_window
            bh = max(16, int(round(h * (float(settings.get("old_title_height_pct") or 24) / 100.0))))
            post_filters.append(f"drawbox=x=0:y=0:w={w}:h={bh}:color=black@0.45:t=fill:enable='between(t,{t0:.3f},{t1:.3f})'")
        # Feathered/soft box masks strictly on requested windows
        for m in [*subtitle_masks, *watermark_boxes]:
            mx = max(0, int(round(float(m.get("x", 0.08)) * w)))
            my = max(0, int(round(float(m.get("y", 0.72)) * h)))
            mw = max(8, min(w - mx, int(round(float(m.get("w", 0.84)) * w))))
            mh = max(8, min(h - my, int(round(float(m.get("h", 0.14)) * h))))
            ms = float(m.get("start_sec", 0.0))
            me = float(m.get("end_sec", 9999.0))
            post_filters.append(f"drawbox=x={mx}:y={my}:w={mw}:h={mh}:color=#18181b@0.78:t=fill:enable='between(t,{ms:.3f},{me:.3f})'")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd: list[str | Path] = ["-y", "-f", "concat", "-safe", "0", "-i", concat_txt]
        has_aud = bool(audio_path and Path(audio_path).is_file())
        if has_aud:
            cmd.extend(["-i", audio_path])
        if post_filters:
            cmd.extend(["-vf", ",".join(post_filters)])
        cmd.extend(["-map", "0:v:0"])
        if has_aud:
            cmd.extend(["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-shortest"])
        cmd.extend([
            *video_encode_args(prefer_gpu=True, quality_enhance=bool(settings.get("quality_enhance", True))),
            *MEDIA_SDR_TAGS,
            "-movflags", "+faststart",
            output_path,
        ])
        run_ffmpeg(cmd, timeout=300.0)

        # Optional first-frame cover attach
        cover_jpg: Path | None = None
        if settings.get("embed_first_frame_cover", True):
            cover_jpg = norm_dir / "attached_cover.jpg"
            title_lines = [str(x).strip() for x in (settings.get("titles") or []) if str(x).strip()]
            cover_title = str(settings.get("cover_title") or "｜".join(title_lines[:2]))
            render_cover_image(output_path, cover_jpg, title_text=cover_title, aspect=aspect)
        strip_metadata_and_embed_cover(output_path, cover_img=cover_jpg)
        return output_path
