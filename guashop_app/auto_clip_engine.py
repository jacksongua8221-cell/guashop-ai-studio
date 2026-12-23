"""AutoClip Dual-Engine Smart Slicer, Dual-Taxonomy Clip Library & Shuffle Remix Engine (`auto_clip_engine.py`).

Combines speech-semantic slicing, portrait C-position face framing, and multi-slot e-commerce clip taxonomy:
  1. Dual-Engine Auto Slicing (`hybrid` visual+ASR / `visual_fast` HSV+Luma cut / `asr_semantic` clause pause):
     - Visual shot-cut detection with `0.08s` transition ghost-frame shaving & black/flash edge trimming;
     - Automatic speech-pause / RMS-valley splitting for long single-shot talking-head videos (`> max_clip_sec`);
     - Platform end-card / watermark tail auto-detection & filtering (`抖音/快手/剪映` tail logos);
     - Optional `AutoClip` 16:9 -> 9:16 speaker C-position portrait tracking crop powered by offline `YuNet`.
  2. Dual-Dimension E-Commerce Auto Classification:
     - 6 E-Commerce Marketing Slots (`hook` / `pain` / `doubt` / `solution` / `proof` / `cta`);
     - 4 Visual Shot Types (`talking_head` / `product_closeup` / `demo_action` / `scene_broll`);
     - Highlight quality scoring (`60..98`) + Product-isolated & Global-shared Clip Library storage.
  3. Intra/Cross-Video Clip Shuffle & Dual-Audio Export:
     - Odd-Even Interleave (`1+2+3+4+5 -> 1+3+5+2+4`), Unique Random Matrix (`1-to-N`), Middle Reverse, & Custom Order;
     - Optional Head/Tail Locks (`lock_first_clip` / `lock_last_clip`) to prevent CTA bloopers;
     - Dual Audio Modes:
         a) `reuse_original` -> `av_sync` (default: audio+video shuffle together) or `keep_master_audio` (continuous original speech + shuffled visuals);
         b) `regenerate_tts` -> AI e-commerce copy generation/sanitization + multi-voice TTS synthesis + aligned ASS subtitles;
     - Optional Qianchuan anti-duplication post-processing (`real_camera_gps`, `dynamic_breath`, `ab_ghost`, `ab_bgm`, `freq_dark_wm`).
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import threading
import time
import uuid
import wave
from typing import Any, Callable

import cv2
import numpy as np

from .compliance import auto_sanitize_script
from .config import (
    ASPECTS,
    DATA,
    OUTPUTS,
    SIX_SLOTS,
    SLOT_IDS,
    SLOT_LABELS,
    VIDEO_EXTS,
    Store,
    atomic_json,
    now_iso,
)
from .media_engine import (
    SDR_COLOR_TAGS,
    extract_thumbnail,
    managed_temp_workdir,
    probe_media,
    run_ffmpeg,
    strip_metadata_and_embed_cover,
    video_encode_args,
)
from .overlays import _get_rapid_ocr, ass_escape_path, build_ass_subtitles_and_overlays
from .product_hub import ProductHub, classify_slot_by_text, extract_selling_keywords
from .sticker_engine import _get_face_cascades, _get_yunet_detector

GLOBAL_POOL_ID = "_global_pool"
DEFAULT_AUTOCLIP_OUTPUT_DIR: Path = (OUTPUTS / "智能切片打乱成片").resolve()

SHOT_TYPES: tuple[dict[str, str], ...] = (
    {"id": "talking_head", "label": "真人口播"},
    {"id": "product_closeup", "label": "产品特写"},
    {"id": "demo_action", "label": "实测演示"},
    {"id": "scene_broll", "label": "场景空镜"},
)
SHOT_TYPE_LABELS: dict[str, str] = {x["id"]: x["label"] for x in SHOT_TYPES}

SHUFFLE_RULES: tuple[dict[str, str], ...] = (
    {"id": "odd_even", "label": "奇偶跳序 (1+2+3+4+5 / 1+3+5+2+4)"},
    {"id": "random_unique", "label": "随机不重复矩阵 (1改N裂变)"},
    {"id": "reverse_mid", "label": "倒序/中段翻转重组"},
    {"id": "custom_order", "label": "按当前手动排列顺序"},
)

_OUTRO_WATERMARK_RE = re.compile(
    r"(抖音号|记录美好生活|快手号|拥抱每一种生活|剪映|CapCut|搜索关注|点赞关注|扫描二维码)",
    re.IGNORECASE,
)
_CTA_STRONG_RE = re.compile(
    r"(左下角|小黄车|购物车|购物袋|下方链接|点链接|去拍|赶紧拍|快去拍|下单|趁活动|库存不多|手慢无|拍一发|买一送|福利价|到手才|到手只要)",
    re.IGNORECASE,
)
_PAIN_STRONG_RE = re.compile(
    r"(以前|普通|传统|踩雷|痛点|发愁|烦人|麻烦|难洗|打滑|冻手|闷热|卡顿|掉色|起球|太贵|冤枉钱|不好用)",
    re.IGNORECASE,
)
_DOUBT_STRONG_RE = re.compile(
    r"(是不是以为|很多人问|别不信|怀疑|担心|智商税|到底好不好|暴力测试|实测对比|看看差距)",
    re.IGNORECASE,
)
_PROOF_STRONG_RE = re.compile(
    r"(好评|回头客|回购|销量|卖爆|质检|专利|源头工厂|检测报告|保修|运费险|售后|正品保障)",
    re.IGNORECASE,
)


def compute_odd_even_indices(n: int) -> list[int]:
    """Map `[0, 1, 2, 3, 4]` (1-based `1..5`) -> `[0, 2, 4, 1, 3]` (1-based `1, 3, 5, 2, 4`)."""
    if n <= 1:
        return list(range(max(0, n)))
    evens = list(range(0, n, 2))
    odds = list(range(1, n, 2))
    return evens + odds


def build_clip_permutations(
    count: int,
    *,
    rule: str = "odd_even",
    variant_count: int = 1,
    lock_first: bool = False,
    lock_last: bool = False,
    seed: int | None = None,
    custom_indices: list[int] | None = None,
) -> list[list[int]]:
    """Generate `variant_count` distinct clip index permutations (`0..count-1`) obeying head/tail locks."""
    n = max(0, int(count))
    v_cnt = max(1, min(100, int(variant_count or 1)))
    if n == 0:
        return []
    if n == 1:
        return [[0] for _ in range(v_cnt)]

    identity = list(range(n))
    clean_rule = str(rule or "odd_even").strip().lower()
    rng = random.Random(seed if seed is not None else int(time.time() * 1000) & 0xFFFFFFFF)

    if clean_rule == "custom_order" and custom_indices:
        valid = [int(i) for i in custom_indices if 0 <= int(i) < n]
        for idx in identity:
            if idx not in valid:
                valid.append(idx)
        base_perm = valid[:n]
        if v_cnt == 1:
            return [base_perm]

    # Determine locked prefix/suffix and movable core
    eff_lock_first = bool(lock_first)
    eff_lock_last = bool(lock_last) and n >= 3

    # Special care for `odd_even`: `[0, 2, 4, 1, 3]` naturally keeps `0` (`#1`) at index 0!
    # Only slice `0` out of odd_even core when `lock_first` is True AND we are generating extra variants (`v > 0`)
    def _apply_locks(perm_core: list[int], prefix: list[int], suffix: list[int]) -> list[int]:
        return [*prefix, *perm_core, *suffix]

    results: list[list[int]] = []
    seen_sigs: set[tuple[int, ...]] = set()

    if clean_rule == "odd_even":
        # Variant 0: canonical odd-even jump (`1+2+3+4+5 -> 1+3+5+2+4`, or `1+3+2+4+5` if `lock_last` is True)
        if eff_lock_last:
            head_pool = identity[:-1]
            p0 = [*compute_odd_even_indices(len(head_pool)), n - 1]
        else:
            p0 = compute_odd_even_indices(n)
        results.append(p0)
        seen_sigs.add(tuple(p0))

        # Additional variants (`v >= 1`): deterministic stride / even-odd / seeded shuffles respecting locks
        prefix = [0] if eff_lock_first else []
        suffix = [n - 1] if eff_lock_last else []
        core = identity[len(prefix) : n - len(suffix)]

        if len(core) >= 2 and len(results) < v_cnt:
            # Candidate A: even-first on core (`[1, 3, 0, 2, 4]` or `[0] + [2, 4, 1, 3]`)
            cand_even_first = _apply_locks([*core[1::2], *core[0::2]], prefix, suffix)
            if tuple(cand_even_first) not in seen_sigs and cand_even_first != identity:
                results.append(cand_even_first)
                seen_sigs.add(tuple(cand_even_first))

            # Candidate B: stride-3 modular jump on core
            for step in (3, 4, 5):
                if len(results) >= v_cnt:
                    break
                picked_c: list[int] = []
                for offset in range(step):
                    picked_c.extend(core[offset::step])
                cand_s = _apply_locks(picked_c, prefix, suffix)
                if tuple(cand_s) not in seen_sigs and cand_s != identity:
                    results.append(cand_s)
                    seen_sigs.add(tuple(cand_s))

    elif clean_rule == "reverse_mid":
        prefix = [0] if eff_lock_first else []
        suffix = [n - 1] if eff_lock_last else []
        core = identity[len(prefix) : n - len(suffix)]
        p0 = _apply_locks(list(reversed(core)), prefix, suffix)
        results.append(p0)
        seen_sigs.add(tuple(p0))

    elif clean_rule == "custom_order" and custom_indices:
        results.append(base_perm)
        seen_sigs.add(tuple(base_perm))

    # Fill remaining variants with unique random permutations obeying locks
    prefix = [0] if eff_lock_first else []
    suffix = [n - 1] if eff_lock_last else []
    core = identity[len(prefix) : n - len(suffix)]
    max_unique = math.factorial(len(core)) if len(core) <= 8 else 10000

    attempts = 0
    while len(results) < v_cnt and attempts < 400:
        attempts += 1
        c_copy = list(core)
        if len(c_copy) == 2:
            c_copy = [c_copy[1], c_copy[0]]
        elif len(c_copy) > 2:
            rng.shuffle(c_copy)
        cand = _apply_locks(c_copy, prefix, suffix)
        sig = tuple(cand)
        if len(core) >= 2 and cand == identity and max_unique > 1:
            continue
        if sig not in seen_sigs or len(seen_sigs) >= max_unique:
            results.append(cand)
            seen_sigs.add(sig)

    while len(results) < v_cnt:
        results.append(list(results[len(results) % max(1, len(results))]))

    return results[:v_cnt]


def _compute_wav_rms_envelope(wav_path: Path, hop_sec: float = 0.05) -> tuple[list[float], float]:
    """Compute fast 50ms RMS energy envelope `(rms_values, sample_duration_sec)` from a 16-bit PCM WAV."""
    if not wav_path.is_file() or wav_path.stat().st_size <= 64:
        return [], 0.0
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr = int(wf.getframerate() or 16000)
            n_ch = max(1, int(wf.getnchannels() or 1))
            sw = int(wf.getsampwidth() or 2)
            n_frames = int(wf.getnframes() or 0)
            if sr <= 0 or n_frames <= 0 or sw != 2:
                return [], 0.0
            raw = wf.readframes(n_frames)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if n_ch > 1:
            samples = samples.reshape(-1, n_ch).mean(axis=1)
        hop = max(160, int(round(sr * hop_sec)))
        n_bins = len(samples) // hop
        if n_bins <= 0:
            rms_single = float(np.sqrt(np.mean(np.square(samples)))) / 32768.0 if samples.size else 0.0
            return [rms_single], round(len(samples) / float(sr), 3)
        trimmed = samples[: n_bins * hop].reshape(n_bins, hop)
        rms = (np.sqrt(np.mean(np.square(trimmed), axis=1)) / 32768.0).tolist()
        return [float(x) for x in rms], round(len(samples) / float(sr), 3)
    except Exception:
        return [], 0.0


def _find_rms_pause_valleys(
    rms: list[float],
    hop_sec: float,
    start_sec: float,
    end_sec: float,
    *,
    min_clip_sec: float,
    max_clip_sec: float,
) -> list[tuple[float, float]]:
    """Split a long continuous shot `[start_sec, end_sec]` at low-energy speech breath valleys."""
    dur = end_sec - start_sec
    if dur <= max_clip_sec or not rms:
        if dur <= max_clip_sec:
            return [(round(start_sec, 3), round(end_sec, 3))]
        # Uniform fallback when no audio envelope exists
        n_parts = max(2, int(math.ceil(dur / max(1.5, max_clip_sec * 0.82))))
        step = dur / float(n_parts)
        return [
            (round(start_sec + i * step, 3), round(start_sec + (i + 1) * step, 3))
            for i in range(n_parts)
        ]

    segments: list[tuple[float, float]] = []
    cur = start_sec
    target_step = max(min_clip_sec + 0.4, min(max_clip_sec * 0.78, 3.8))
    while (end_sec - cur) > max_clip_sec:
        win_lo = cur + max(min_clip_sec, target_step * 0.65)
        win_hi = min(end_sec - min_clip_sec, cur + max_clip_sec)
        if win_hi <= win_lo + 0.08:
            cut_t = min(end_sec - min_clip_sec, cur + target_step)
        else:
            i0 = max(0, min(len(rms) - 1, int(round(win_lo / hop_sec))))
            i1 = max(i0 + 1, min(len(rms), int(round(win_hi / hop_sec))))
            window = rms[i0:i1]
            best_rel = int(np.argmin(window)) if window else 0
            cut_t = (i0 + best_rel) * hop_sec
            cut_t = max(win_lo, min(win_hi, cut_t))
        segments.append((round(cur, 3), round(cut_t, 3)))
        cur = cut_t
    if end_sec - cur >= 0.35:
        segments.append((round(cur, 3), round(end_sec, 3)))
    return segments or [(round(start_sec, 3), round(end_sec, 3))]


def _detect_scene_cuts_enhanced(
    video_path: Path,
    *,
    mad_threshold: float = 24.0,
    min_shot_sec: float = 1.1,
    on_scan_progress: Callable[[float, int], None] | None = None,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Detect visual shot boundaries `(shots, black_or_flash_spans)` via PyAV HSV/RGB diff + luma guard."""
    info = probe_media(video_path)
    total_dur = float(info.get("duration") or 0.0)
    fps = float(info.get("fps") or 30.0)
    if total_dur <= 0.08:
        return [], []
    if total_dur <= float(min_shot_sec) * 1.25:
        return [(0.0, round(total_dur, 3))], []

    import av

    cut_times: list[float] = [0.0]
    bad_spans: list[tuple[float, float]] = []
    bad_open_t: float | None = None
    prev_rgb: np.ndarray | None = None
    prev_hist: np.ndarray | None = None
    recent_scores: list[float] = []
    frame_idx = 0

    with av.open(str(video_path)) as container:
        vstream = next((s for s in container.streams if s.type == "video"), None)
        if vstream is None:
            return [(0.0, round(total_dur, 3))], []
        vstream.thread_type = "AUTO"
        tb = float(vstream.time_base) if vstream.time_base else (1.0 / max(1.0, fps))
        sw = 96 if int(info.get("height") or 0) >= int(info.get("width") or 0) else 160
        sh = 160 if sw == 96 else 90

        next_report_ratio = 0.18
        for frame in container.decode(vstream):
            t_sec = float(frame.pts * tb) if (frame.pts is not None and tb > 0) else (frame_idx / max(1.0, fps))
            if callable(on_scan_progress) and total_dur > 0.5:
                cur_ratio = min(0.99, max(0.0, t_sec / total_dur))
                if cur_ratio >= next_report_ratio:
                    next_report_ratio = cur_ratio + 0.20
                    try:
                        on_scan_progress(cur_ratio, max(0, len(cut_times) - 1))
                    except Exception:
                        pass
            small = frame.reformat(width=sw, height=sh, format="rgb24")
            rgb_u8 = small.to_ndarray()
            rgb = np.asarray(rgb_u8, dtype=np.float32)

            luma = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
            m_luma = float(np.mean(luma))
            s_luma = float(np.std(luma))
            is_black_or_flash = (m_luma < 13.5 and s_luma < 5.2) or (m_luma > 244.0 and s_luma < 6.0)
            if is_black_or_flash:
                if bad_open_t is None:
                    bad_open_t = t_sec
            elif bad_open_t is not None:
                if t_sec - bad_open_t >= 0.03:
                    bad_spans.append((round(bad_open_t, 3), round(t_sec, 3)))
                bad_open_t = None

            hist = cv2.calcHist([rgb_u8], [0, 1], None, [16, 16], [0, 256, 0, 256])
            cv2.normalize(hist, hist)

            if prev_rgb is not None and prev_hist is not None:
                diff = np.abs(rgb - prev_rgb)
                mad = float(max(np.mean(diff), np.max(np.mean(diff, axis=(0, 1))) * 0.85))
                hist_dist = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)) * 42.0
                score = mad * 0.68 + hist_dist * 0.55
                baseline = float(np.median(recent_scores[-12:])) if len(recent_scores) >= 4 else 0.0
                is_spike = (score >= float(mad_threshold)) and (
                    len(recent_scores) < 4 or score >= max(float(mad_threshold), baseline * 2.05)
                )
                if is_spike and (t_sec - cut_times[-1]) >= float(min_shot_sec) and (total_dur - t_sec) >= float(min_shot_sec) * 0.65:
                    cut_times.append(round(t_sec, 3))
                    recent_scores.clear()
                else:
                    recent_scores.append(score)
                    if len(recent_scores) > 24:
                        del recent_scores[:-16]

            prev_rgb = rgb
            prev_hist = hist
            frame_idx += 1

        if bad_open_t is not None and total_dur - bad_open_t >= 0.03:
            bad_spans.append((round(bad_open_t, 3), round(total_dur, 3)))

    shots: list[tuple[float, float]] = []
    boundaries = [*cut_times, round(total_dur, 3)]
    for i in range(len(boundaries) - 1):
        s_t = round(float(boundaries[i]), 3)
        e_t = round(float(boundaries[i + 1]), 3)
        if e_t > s_t + 0.15:
            shots.append((s_t, e_t))
    return shots or [(0.0, round(total_dur, 3))], bad_spans


def _trim_span_against_black_flash(
    s_t: float,
    e_t: float,
    bad_spans: list[tuple[float, float]],
) -> tuple[float, float]:
    """Shave leading/trailing black or white-flash transition frames off `[s_t, e_t]`."""
    cur_s, cur_e = float(s_t), float(e_t)
    for bs, be in bad_spans:
        if bs <= cur_s + 0.06 and be > cur_s and be < cur_e - 0.35:
            cur_s = be + 0.02
        if be >= cur_e - 0.06 and bs < cur_e and bs > cur_s + 0.35:
            cur_e = bs - 0.02
    return round(cur_s, 3), round(max(cur_s, cur_e), 3)


def _detect_face_box_fast(bgr: np.ndarray) -> tuple[bool, float, float]:
    """Detect primary human face via offline YuNet (cascade fallback), returning `(has_face, area_ratio, center_x_norm)`."""
    if bgr is None or bgr.size == 0:
        return False, 0.0, 0.5
    fh, fw = bgr.shape[:2]
    if fh < 32 or fw < 32:
        return False, 0.0, 0.5
    scale = min(1.0, 480.0 / float(max(fw, fh)))
    sw = max(32, int(round(fw * scale)))
    sh = max(32, int(round(fh * scale)))
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA) if scale < 0.99 else bgr

    yunet = _get_yunet_detector()
    if yunet is not None:
        try:
            yunet.setInputSize((sw, sh))
            _, faces = yunet.detect(small)
            if faces is not None and len(faces) > 0:
                best = max(faces, key=lambda r: float(r[2] * r[3]) * float(r[14]))
                if float(best[14]) >= 0.50:
                    bx, by, bw_f, bh_f = float(best[0]), float(best[1]), float(best[2]), float(best[3])
                    area_ratio = max(0.0, min(1.0, (bw_f * bh_f) / float(sw * sh)))
                    cx_norm = max(0.1, min(0.9, (bx + bw_f * 0.5) / float(sw)))
                    if area_ratio >= 0.008:
                        return True, round(area_ratio, 4), round(cx_norm, 4)
        except Exception:
            pass

    frontal, _ = _get_face_cascades()
    if frontal is not None:
        try:
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            rects = frontal.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(24, 24))
            if rects is not None and len(rects) > 0:
                bx, by, bw_f, bh_f = max(rects, key=lambda r: int(r[2]) * int(r[3]))
                area_ratio = max(0.0, min(1.0, float(bw_f * bh_f) / float(sw * sh)))
                cx_norm = max(0.1, min(0.9, (float(bx) + float(bw_f) * 0.5) / float(sw)))
                if area_ratio >= 0.012:
                    return True, round(area_ratio, 4), round(cx_norm, 4)
        except Exception:
            pass
    return False, 0.0, 0.5


def _inspect_segment_frames(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    *,
    run_ocr: bool = True,
) -> dict[str, Any]:
    """Sample 3 frames inside `[start_sec, end_sec]` to compute face stats, motion, sharpness, and RapidOCR text."""
    dur = max(0.1, end_sec - start_sec)
    sample_ts = [
        round(start_sec + dur * 0.20, 3),
        round(start_sec + dur * 0.52, 3),
        round(start_sec + dur * 0.82, 3),
    ]
    frames: list[np.ndarray] = []
    cap = cv2.VideoCapture(str(video_path))
    try:
        if cap.isOpened():
            for ts in sample_ts:
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, ts) * 1000.0)
                ok, bgr = cap.read()
                if ok and bgr is not None and bgr.size > 0:
                    frames.append(bgr)
    finally:
        cap.release()

    if not frames:
        return {
            "has_face": False,
            "face_area_ratio": 0.0,
            "face_center_x": 0.5,
            "motion_score": 0.0,
            "sharpness": 80.0,
            "ocr_text": "",
        }

    face_hits = 0
    max_face_area = 0.0
    face_centers: list[float] = []
    sharp_vals: list[float] = []
    small_grays: list[np.ndarray] = []

    for bgr in frames:
        has_f, f_area, f_cx = _detect_face_box_fast(bgr)
        if has_f:
            face_hits += 1
            max_face_area = max(max_face_area, f_area)
            face_centers.append(f_cx)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        g_small = cv2.resize(gray, (160, 160), interpolation=cv2.INTER_AREA)
        sharp_vals.append(float(cv2.Laplacian(g_small, cv2.CV_64F).var()))
        small_grays.append(g_small.astype(np.float32))

    diffs: list[float] = []
    for i in range(len(small_grays) - 1):
        diffs.append(float(np.mean(np.abs(small_grays[i + 1] - small_grays[i]))))
    motion_score = round(float(np.mean(diffs)) if diffs else 0.0, 2)
    sharpness = round(float(np.mean(sharp_vals)) if sharp_vals else 80.0, 1)

    ocr_text = ""
    if run_ocr:
        mid_frame = frames[len(frames) // 2]
        try:
            ocr = _get_rapid_ocr()
            fh, fw = mid_frame.shape[:2]
            sc = min(1.0, 540.0 / float(max(fw, fh)))
            ocr_img = (
                cv2.resize(mid_frame, (max(32, int(fw * sc)), max(32, int(fh * sc))), interpolation=cv2.INTER_AREA)
                if sc < 0.99
                else mid_frame
            )
            res_ocr, _ = ocr(ocr_img)
            txts = [str(r[1]).strip() for r in (res_ocr or []) if len(str(r[1]).strip()) >= 2]
            ocr_text = " ".join(txts[:6])[:90]
        except Exception:
            ocr_text = ""

    return {
        "has_face": face_hits > 0,
        "face_area_ratio": round(max_face_area, 4),
        "face_center_x": round(float(np.median(face_centers)) if face_centers else 0.5, 4),
        "motion_score": motion_score,
        "sharpness": sharpness,
        "ocr_text": ocr_text,
    }


def classify_ecommerce_clip(
    *,
    clip_idx: int,
    total_clips: int,
    start_sec: float,
    total_video_dur: float,
    duration: float,
    transcript: str,
    ocr_text: str,
    has_speech: bool,
    has_face: bool,
    face_area_ratio: float,
    motion_score: float,
    sharpness: float,
) -> dict[str, Any]:
    """Dual-taxonomy e-commerce clip classifier: `(slot, shot_type, highlight_score, keywords, is_outro_ad)`."""
    combined_txt = f"{transcript} {ocr_text}".strip()
    is_last = (clip_idx == total_clips - 1) and total_clips >= 2
    is_outro_ad = bool(
        is_last
        and duration <= 3.6
        and (_OUTRO_WATERMARK_RE.search(combined_txt) is not None)
    )

    # 1. Visual Shot Type (`talking_head` | `demo_action` | `product_closeup` | `scene_broll`)
    if has_face and (face_area_ratio >= 0.026 or (face_area_ratio >= 0.014 and has_speech)):
        shot_type = "talking_head"
    elif motion_score >= 13.0:
        shot_type = "demo_action"
    elif sharpness >= 85.0 or bool(ocr_text) or motion_score >= 3.2:
        shot_type = "product_closeup"
    else:
        shot_type = "scene_broll"

    # 2. E-Commerce 6-Slot Semantic Classification
    slot = "solution"
    kws = extract_selling_keywords(combined_txt)
    if _CTA_STRONG_RE.search(combined_txt):
        slot = "cta"
    elif clip_idx == 0 and start_sec <= 1.2 and total_clips >= 2:
        slot = "hook"
    elif _PAIN_STRONG_RE.search(combined_txt):
        slot = "pain"
    elif _DOUBT_STRONG_RE.search(combined_txt):
        slot = "doubt"
    elif _PROOF_STRONG_RE.search(combined_txt):
        slot = "proof"
    elif combined_txt:
        guessed_slot, extra_kws = classify_slot_by_text(combined_txt)
        slot = guessed_slot if guessed_slot in SLOT_IDS else "solution"
        for k in extra_kws:
            if k not in kws:
                kws.append(k)
    elif is_last and total_video_dur >= 8.0 and start_sec >= total_video_dur * 0.80:
        slot = "cta"

    # 3. AutoClip Highlight Quality Score (`60..98`)
    dur_bonus = 10.0 if 1.6 <= duration <= 5.8 else (5.0 if duration <= 8.5 else 2.0)
    sharp_bonus = min(12.0, sharpness / 25.0)
    motion_bonus = min(8.0, motion_score * 0.45)
    kw_bonus = min(10.0, len(kws) * 2.5 + (3.5 if slot in ("hook", "solution", "cta") else 1.5))
    raw_score = 58.0 + dur_bonus + sharp_bonus + motion_bonus + kw_bonus
    highlight_score = int(max(60, min(98, round(raw_score))))

    return {
        "slot": slot,
        "slot_label": SLOT_LABELS.get(slot, "04 方案演示"),
        "shot_type": shot_type,
        "shot_type_label": SHOT_TYPE_LABELS.get(shot_type, "产品特写"),
        "highlight_score": highlight_score,
        "keywords": kws[:6],
        "is_outro_ad": is_outro_ad,
    }


class AutoClipEngine:
    """Standalone AutoClip Slicer, Dual-Taxonomy Clip Library & Shuffle Remix Producer."""

    MAX_LOG_ENTRIES = 160

    def __init__(
        self,
        store: Store,
        products: ProductHub,
        voice_hub: Any = None,
        model_hub: Any = None,
        remix_engine: Any = None,
        uncut_fission: Any = None,
        emit_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.store = store
        self.products = products
        self._voice_hub = voice_hub
        self._model_hub = model_hub
        self._remix_engine = remix_engine
        self._uncut_fission = uncut_fission
        self._emit_event = emit_event
        self._lock = threading.RLock()
        self.lib_root: Path = (self.store.root / "auto_clip_library").resolve()
        self.default_output_dir: Path = DEFAULT_AUTOCLIP_OUTPUT_DIR
        self._log_dir: Path = (self.store.root / "logs").resolve()
        self._log_file: Path = (self._log_dir / "auto_clip.log").resolve()

    # -------------------- Scope & Storage Helpers --------------------
    def _resolve_bucket_id(self, scope: str = "product", product_id: str = "") -> tuple[str, str, str]:
        clean_scope = "global" if str(scope or "").strip().lower() == "global" else "product"
        if clean_scope == "global":
            return "global", GLOBAL_POOL_ID, "全局公共切片池"
        pid = str(product_id or "").strip()
        prod = self.products.get_product(pid) if pid else self.products.get_active_product()
        if not prod:
            return "global", GLOBAL_POOL_ID, "全局公共切片池"
        return "product", str(prod["id"]), str(prod.get("name") or prod["id"])

    def _bucket_dir(self, bucket_id: str) -> Path:
        safe = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fa5]", "_", str(bucket_id or GLOBAL_POOL_ID))
        d = self.lib_root / safe
        (d / "clips").mkdir(parents=True, exist_ok=True)
        (d / "thumbs").mkdir(parents=True, exist_ok=True)
        return d

    def _load_library_items(self, bucket_id: str) -> list[dict[str, Any]]:
        bdir = self._bucket_dir(bucket_id)
        lfile = bdir / "library.json"
        if not lfile.is_file():
            return []
        try:
            obj = json.loads(lfile.read_text(encoding="utf-8"))
            rows = obj.get("items") if isinstance(obj, dict) else obj
            if not isinstance(rows, list):
                return []
            kept = [dict(x) for x in rows if isinstance(x, dict) and Path(str(x.get("path") or "")).is_file()]
            return kept
        except Exception:
            return []

    def _save_library_items(self, bucket_id: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        bdir = self._bucket_dir(bucket_id)
        lfile = bdir / "library.json"
        atomic_json(lfile, {"bucket_id": bucket_id, "updated_at": now_iso(), "items": items})
        return items

    def append_log(self, message: str, *, level: str = "INFO", stage: str = "AUTOCLIP") -> dict[str, Any]:
        ts = datetime.now().strftime("%H:%M:%S")
        entry = {
            "id": f"aclog_{uuid.uuid4().hex[:8]}",
            "ts": ts,
            "level": str(level or "INFO").upper(),
            "stage": str(stage or "AUTOCLIP"),
            "message": str(message or "").strip()[:360],
        }
        with self._lock:
            raw = self.store.read("auto-clip-logs", default=[])
            logs = [dict(x) for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []
            logs.append(entry)
            if len(logs) > self.MAX_LOG_ENTRIES:
                logs = logs[-self.MAX_LOG_ENTRIES :]
            self.store.write("auto-clip-logs", logs)
            try:
                self._log_dir.mkdir(parents=True, exist_ok=True)
                lines = [f"[{x.get('ts', '')}] [{x.get('level', 'INFO')}] [{x.get('stage', '')}] {x.get('message', '')}" for x in logs]
                self._log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            except OSError:
                pass
        out_entry = {**entry, "source": "auto_clip"}
        if callable(self._emit_event):
            try:
                self._emit_event({"type": "telemetry_log", "data": out_entry})
            except Exception:
                pass
        return out_entry

    def get_logs(self, limit: int = 150) -> dict[str, Any]:
        with self._lock:
            raw = self.store.read("auto-clip-logs", default=[])
            logs = [dict(x) for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []
        cap = max(1, min(self.MAX_LOG_ENTRIES, int(limit or self.MAX_LOG_ENTRIES)))
        return {
            "ok": True,
            "logs": logs[-cap:],
            "log_count": len(logs),
            "log_file_path": str(self._log_file),
        }

    def clear_logs(self) -> dict[str, Any]:
        with self._lock:
            raw = self.store.read("auto-clip-logs", default=[])
            cleared_cnt = len(raw) if isinstance(raw, list) else 0
            self.store.write("auto-clip-logs", [])
            try:
                if self._log_file.is_file():
                    self._log_file.unlink(missing_ok=True)
            except OSError:
                pass
        if callable(self._emit_event):
            try:
                self._emit_event({"type": "telemetry_logs_cleared", "data": {"source": "auto_clip"}})
            except Exception:
                pass
        return {"ok": True, "cleared_count": cleared_cnt, "logs": []}

    # -------------------- State & Library Management --------------------
    def get_state(
        self,
        *,
        scope: str = "product",
        product_id: str = "",
        slot_filter: str = "all",
        shot_type_filter: str = "all",
        source_filter: str = "all",
        keyword: str = "",
    ) -> dict[str, Any]:
        eff_scope, bucket_id, bucket_label = self._resolve_bucket_id(scope, product_id)
        with self._lock:
            all_items = self._load_library_items(bucket_id)

        slot_counts = {sid: 0 for sid in SLOT_IDS}
        shot_type_counts = {st["id"]: 0 for st in SHOT_TYPES}
        sources_map: dict[str, dict[str, Any]] = {}

        for it in all_items:
            sl = str(it.get("slot") or "solution")
            if sl in slot_counts:
                slot_counts[sl] += 1
            stp = str(it.get("shot_type") or "product_closeup")
            if stp in shot_type_counts:
                shot_type_counts[stp] += 1
            src_key = str(it.get("source_id") or it.get("source_name") or "")
            if src_key:
                rec = sources_map.setdefault(
                    src_key,
                    {
                        "source_id": src_key,
                        "source_name": str(it.get("source_name") or src_key),
                        "source_path": str(it.get("source_path") or ""),
                        "clip_count": 0,
                    },
                )
                rec["clip_count"] += 1

        kw = str(keyword or "").strip().lower()
        filtered: list[dict[str, Any]] = []
        for it in all_items:
            if slot_filter not in ("", "all") and it.get("slot") != slot_filter:
                continue
            if shot_type_filter not in ("", "all") and it.get("shot_type") != shot_type_filter:
                continue
            if source_filter not in ("", "all") and it.get("source_id") != source_filter:
                continue
            if kw:
                hay = f"{it.get('source_name', '')} {it.get('transcript', '')} {it.get('ocr_text', '')} {' '.join(it.get('keywords') or [])} {it.get('slot_label', '')} {it.get('shot_type_label', '')}".lower()
                if kw not in hay:
                    continue
            filtered.append(it)

        raw_logs = self.store.read("auto-clip-logs", default=[])
        logs = [dict(x) for x in raw_logs if isinstance(x, dict)][-60:] if isinstance(raw_logs, list) else []
        raw_batches = self.store.read("auto-clip-outputs", default=[])
        recent_outputs: list[dict[str, Any]] = []
        if isinstance(raw_batches, list):
            for row in raw_batches[:40]:
                if isinstance(row, dict):
                    item_copy = dict(row)
                    op = str(item_copy.get("output_path") or "").strip()
                    item_copy["exists"] = bool(op and Path(op).is_file())
                    recent_outputs.append(item_copy)

        return {
            "ok": True,
            "scope": eff_scope,
            "bucket_id": bucket_id,
            "bucket_label": bucket_label,
            "total_count": len(all_items),
            "filtered_count": len(filtered),
            "items": filtered,
            "all_items": all_items,
            "slot_counts": slot_counts,
            "shot_type_counts": shot_type_counts,
            "sources": list(sources_map.values()),
            "slots_catalog": [{"id": s[0], "label": s[1], "default_weight": round(s[2] * 100)} for s in SIX_SLOTS],
            "shot_types_catalog": list(SHOT_TYPES),
            "shuffle_rules_catalog": list(SHUFFLE_RULES),
            "default_output_dir": str(self.default_output_dir),
            "logs": logs,
            "recent_outputs": recent_outputs,
        }

    def update_clip(
        self,
        clip_id: str,
        *,
        scope: str = "product",
        product_id: str = "",
        slot: str | None = None,
        shot_type: str | None = None,
        transcript: str | None = None,
    ) -> dict[str, Any]:
        _, bucket_id, _ = self._resolve_bucket_id(scope, product_id)
        cid = str(clip_id or "").strip()
        updated_item: dict[str, Any] | None = None
        with self._lock:
            items = self._load_library_items(bucket_id)
            for it in items:
                if it.get("id") == cid:
                    if slot and slot in SLOT_IDS:
                        it["slot"] = slot
                        it["slot_label"] = SLOT_LABELS[slot]
                    if shot_type and shot_type in SHOT_TYPE_LABELS:
                        it["shot_type"] = shot_type
                        it["shot_type_label"] = SHOT_TYPE_LABELS[shot_type]
                    if transcript is not None:
                        it["transcript"] = str(transcript).strip()
                    it["updated_at"] = now_iso()
                    updated_item = dict(it)
                    break
            self._save_library_items(bucket_id, items)
        return {"ok": True, "updated": updated_item, **self.get_state(scope=scope, product_id=product_id)}

    def delete_clips(
        self,
        clip_ids: list[str] | None = None,
        *,
        scope: str = "product",
        product_id: str = "",
        clear_all: bool = False,
    ) -> dict[str, Any]:
        _, bucket_id, _ = self._resolve_bucket_id(scope, product_id)
        bdir = self._bucket_dir(bucket_id)
        id_set = {str(x).strip() for x in (clip_ids or []) if str(x).strip()}
        removed = 0
        with self._lock:
            items = self._load_library_items(bucket_id)
            kept: list[dict[str, Any]] = []
            for it in items:
                if clear_all or (it.get("id") in id_set):
                    removed += 1
                    for pk in ("path", "thumb_path"):
                        fp = Path(str(it.get(pk) or ""))
                        if fp.is_file() and bdir in fp.resolve().parents:
                            fp.unlink(missing_ok=True)
                else:
                    kept.append(it)
            self._save_library_items(bucket_id, kept)
        self.append_log(f"已从切片库清理 {removed} 条切片", stage="LIBRARY")
        return {"ok": True, "removed_count": removed, **self.get_state(scope=scope, product_id=product_id)}

    def clear_outputs(self, *, scope: str = "product", product_id: str = "") -> dict[str, Any]:
        """Clear recent shuffled output history entries without deleting exported MP4 files on disk."""
        with self._lock:
            old_outs = self.store.read("auto-clip-outputs", default=[])
            cleared = len(old_outs) if isinstance(old_outs, list) else 0
            self.store.write("auto-clip-outputs", [])
        return {"ok": True, "cleared_count": cleared, **self.get_state(scope=scope, product_id=product_id)}

    def sync_clips_to_product_shots(
        self,
        clip_ids: list[str] | None = None,
        *,
        scope: str = "product",
        product_id: str = "",
        target_product_id: str = "",
    ) -> dict[str, Any]:
        """Register selected Clip Library slices directly into `ProductHub` 6-slot shot pool for 6-step Smart Remix."""
        _, bucket_id, _ = self._resolve_bucket_id(scope, product_id)
        dst_prod = (
            self.products.get_product(target_product_id)
            if target_product_id
            else (self.products.get_product(product_id) if product_id else self.products.get_active_product())
        )
        if not dst_prod:
            raise ValueError("未找到目标商品档案，请先在顶部选择或创建一个商品")

        with self._lock:
            items = self._load_library_items(bucket_id)
        id_set = {str(x).strip() for x in (clip_ids or []) if str(x).strip()}
        chosen = [it for it in items if (not id_set or it.get("id") in id_set)]
        if not chosen:
            raise ValueError("当前没有可同步的切片，请先导入视频自动切片或勾选切片")

        synced = 0
        for it in chosen:
            cp = str(it.get("path") or "")
            if not cp or not Path(cp).is_file():
                continue
            desc = str(it.get("transcript") or it.get("ocr_text") or it.get("shot_type_label") or "")
            self.products.register_shot(
                dst_prod["id"],
                clip_path=cp,
                duration=float(it.get("duration") or 2.0),
                slot=str(it.get("slot") or "solution"),
                description=desc[:80],
                keywords=list(it.get("keywords") or []),
                has_speech=bool(it.get("has_speech", False)),
                source_kind="manual_real",
            )
            synced += 1

        updated_prod = self.products.get_product(dst_prod["id"])
        self.append_log(f"已将 {synced} 条分类切片同步进商品「{dst_prod.get('name', '')}」6 槽位镜头库", stage="SYNC_REMIX")
        return {
            "ok": True,
            "synced_count": synced,
            "product_id": dst_prod["id"],
            "product": updated_prod,
        }

    # -------------------- Dual-Engine Auto Slicing & Auto Classification --------------------
    def _extract_asr_cues_safe(
        self,
        video_path: Path,
        has_audio: bool,
        work_dir: Path,
        *,
        enable_whisper: bool = True,
    ) -> tuple[list[dict[str, Any]], list[float], float]:
        """Extract 16kHz mono WAV, compute 50ms RMS envelope, and optionally run Whisper ASR cues."""
        if not has_audio:
            return [], [], 0.05
        hop_sec = 0.05
        wav_p = work_dir / f"asr_{uuid.uuid4().hex[:8]}.wav"
        res = run_ffmpeg(
            ["-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_p)],
            timeout=90.0,
            check=False,
        )
        if res.returncode != 0 or not wav_p.is_file():
            return [], [], hop_sec
        rms, _ = _compute_wav_rms_envelope(wav_p, hop_sec=hop_sec)
        mean_rms = float(np.mean(rms)) if rms else 0.0
        cues: list[dict[str, Any]] = []
        if enable_whisper and mean_rms >= 0.004 and self._voice_hub is not None and hasattr(self._voice_hub, "align_subtitles"):
            try:
                cues = self._voice_hub.align_subtitles(wav_p, max_chars=16) or []
            except Exception:
                cues = []
        return cues, rms, hop_sec

    def _plan_hybrid_segments(
        self,
        *,
        total_dur: float,
        visual_shots: list[tuple[float, float]],
        bad_spans: list[tuple[float, float]],
        asr_cues: list[dict[str, Any]],
        rms: list[float],
        hop_sec: float,
        engine_mode: str,
        min_clip_sec: float,
        max_clip_sec: float,
    ) -> list[tuple[float, float]]:
        """Combine visual cut boundaries with AutoClip ASR pause snapping & long-shot breath splitting."""
        mode = str(engine_mode or "hybrid").strip().lower()
        min_s = max(0.6, float(min_clip_sec))
        max_s = max(min_s + 0.8, float(max_clip_sec))

        # Mode 1: Pure AutoClip ASR semantic sentence slicing
        if mode == "asr_semantic" and asr_cues:
            spans: list[tuple[float, float]] = []
            acc_s: float | None = None
            acc_e: float = 0.0
            for cue in asr_cues:
                cs = max(0.0, float(cue.get("start") or 0.0))
                ce = min(total_dur, max(cs + 0.1, float(cue.get("end") or cs)))
                if acc_s is None:
                    acc_s = 0.0 if cs <= 0.45 else cs
                    acc_e = ce
                elif (ce - acc_s) <= max_s and (acc_e - acc_s) < min_s * 1.35:
                    acc_e = ce
                else:
                    spans.append((round(acc_s, 3), round(acc_e, 3)))
                    acc_s = cs
                    acc_e = ce
            if acc_s is not None and acc_e > acc_s + 0.25:
                tail_e = total_dur if (total_dur - acc_e) <= 0.6 else acc_e
                spans.append((round(acc_s, 3), round(tail_e, 3)))
            if spans:
                return spans

        # Mode 2 & 3: `hybrid` (Visual + ASR pause snap + RMS/ASR long-shot split) or `visual_fast`
        pause_points: list[float] = []
        if mode == "hybrid" and asr_cues:
            for i in range(len(asr_cues) - 1):
                e_cur = float(asr_cues[i].get("end") or 0.0)
                s_nxt = float(asr_cues[i + 1].get("start") or e_cur)
                if 0.0 <= e_cur <= s_nxt <= total_dur:
                    pause_points.append(round((e_cur + s_nxt) * 0.5, 3))

        # Snap internal visual boundaries within ±0.24s of a speech pause so syllables aren't clipped
        boundaries = [0.0]
        for idx in range(len(visual_shots) - 1):
            raw_cut = float(visual_shots[idx][1])
            snapped = raw_cut
            if pause_points:
                nearest = min(pause_points, key=lambda pt: abs(pt - raw_cut))
                if abs(nearest - raw_cut) <= 0.24 and (nearest - boundaries[-1]) >= min_s * 0.85:
                    snapped = nearest
            boundaries.append(round(snapped, 3))
        boundaries.append(round(total_dur, 3))

        refined: list[tuple[float, float]] = []
        for i in range(len(boundaries) - 1):
            s_t, e_t = _trim_span_against_black_flash(boundaries[i], boundaries[i + 1], bad_spans)
            seg_dur = e_t - s_t
            if seg_dur < max(0.45, min_s * 0.50):
                continue
            if seg_dur <= max_s:
                refined.append((s_t, e_t))
                continue

            # Split long single-shot segment at ASR pause points first, then RMS valleys
            inner_pauses = [pt for pt in pause_points if (s_t + min_s) <= pt <= (e_t - min_s)]
            if inner_pauses:
                cur = s_t
                for pt in inner_pauses:
                    if (pt - cur) >= min_s and (e_t - cur) > max_s:
                        if (pt - cur) <= max_s * 1.15:
                            refined.append((round(cur, 3), round(pt, 3)))
                            cur = pt
                if (e_t - cur) > max_s:
                    refined.extend(
                        _find_rms_pause_valleys(rms, hop_sec, cur, e_t, min_clip_sec=min_s, max_clip_sec=max_s)
                    )
                elif (e_t - cur) >= 0.45:
                    refined.append((round(cur, 3), round(e_t, 3)))
            else:
                refined.extend(
                    _find_rms_pause_valleys(rms, hop_sec, s_t, e_t, min_clip_sec=min_s, max_clip_sec=max_s)
                )

        return refined or [(0.0, round(total_dur, 3))]

    def probe_sources(
        self,
        *,
        video_paths: list[str] | None = None,
        folder_path: str = "",
        max_items: int = 24,
    ) -> dict[str, Any]:
        """Fast <30ms/video probe + cover extraction so UI immediately shows imported source videos on the left."""
        candidates: list[Path] = []
        seen_src: set[str] = set()

        def _collect(p_obj: Path) -> None:
            if len(candidates) >= max_items:
                return
            if p_obj.is_file() and not p_obj.name.startswith(".") and p_obj.suffix.lower() in VIDEO_EXTS:
                rk = os.path.normcase(str(p_obj.resolve()))
                if rk not in seen_src:
                    seen_src.add(rk)
                    candidates.append(p_obj.resolve())
            elif p_obj.is_dir():
                for child in sorted(p_obj.rglob("*")):
                    if len(candidates) >= max_items:
                        break
                    if child.is_file() and not child.name.startswith(".") and child.suffix.lower() in VIDEO_EXTS:
                        rk = os.path.normcase(str(child.resolve()))
                        if rk not in seen_src:
                            seen_src.add(rk)
                            candidates.append(child.resolve())

        for raw_p in (video_paths or []):
            s_clean_p = str(raw_p or "").strip().strip('"')
            if s_clean_p:
                _collect(Path(s_clean_p))
        if str(folder_path or "").strip():
            _collect(Path(str(folder_path).strip().strip('"')))

        src_thumbs_dir = self.lib_root / "_source_thumbs"
        src_thumbs_dir.mkdir(parents=True, exist_ok=True)
        out_sources: list[dict[str, Any]] = []
        for src_p in candidates:
            try:
                st = src_p.stat()
                sid = "src_" + hashlib.sha1(
                    f"{os.path.normcase(str(src_p))}:{st.st_size}:{int(st.st_mtime)}".encode("utf-8")
                ).hexdigest()[:10]
                info = probe_media(src_p)
                dur = round(float(info.get("duration") or 0.0), 2)
                w = int(info.get("width") or 1080)
                h = int(info.get("height") or 1920)
                t_jpg = src_thumbs_dir / f"{sid}.jpg"
                thumb_str = str(t_jpg) if t_jpg.is_file() and t_jpg.stat().st_size > 256 else ""
                if not thumb_str and dur > 0.1:
                    try:
                        thumb_str = extract_thumbnail(src_p, t_jpg, at_sec=min(0.6, dur * 0.2))
                    except Exception:
                        thumb_str = ""
                out_sources.append(
                    {
                        "source_id": sid,
                        "name": src_p.name,
                        "path": str(src_p),
                        "duration": dur,
                        "width": w,
                        "height": h,
                        "resolution": f"{w}×{h}",
                        "has_audio": bool(info.get("has_audio", False)),
                        "size_mb": round(st.st_size / (1024.0 * 1024.0), 2),
                        "thumb_path": thumb_str,
                    }
                )
            except Exception:
                continue
        return {"ok": True, "sources": out_sources, "count": len(out_sources)}

    def slice_videos(
        self,
        *,
        video_paths: list[str] | None = None,
        folder_path: str = "",
        scope: str = "product",
        product_id: str = "",
        engine_mode: str = "hybrid",  # hybrid | visual_fast | asr_semantic
        min_clip_sec: float = 1.2,
        max_clip_sec: float = 7.5,
        mad_threshold: float = 24.0,
        trim_edge_sec: float = 0.08,
        drop_platform_outro: bool = True,
        smart_portrait_crop: bool = False,
        run_ocr: bool = True,
        on_progress: Callable[[Any, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """Auto-slice 1 or more videos, auto-classify 6 slots × 4 shot types, and save into Clip Library."""
        eff_scope, bucket_id, bucket_label = self._resolve_bucket_id(scope, product_id)
        bdir = self._bucket_dir(bucket_id)
        clips_dir = bdir / "clips"
        thumbs_dir = bdir / "thumbs"

        candidates: list[Path] = []
        seen_src: set[str] = set()

        def _collect_cand(p_obj: Path) -> None:
            if p_obj.is_file() and not p_obj.name.startswith(".") and p_obj.suffix.lower() in VIDEO_EXTS:
                rk = os.path.normcase(str(p_obj.resolve()))
                if rk not in seen_src:
                    seen_src.add(rk)
                    candidates.append(p_obj.resolve())
            elif p_obj.is_dir():
                for child in sorted(p_obj.rglob("*")):
                    if child.is_file() and not child.name.startswith(".") and child.suffix.lower() in VIDEO_EXTS:
                        rk = os.path.normcase(str(child.resolve()))
                        if rk not in seen_src:
                            seen_src.add(rk)
                            candidates.append(child.resolve())

        for raw_p in (video_paths or []):
            s_clean_p = str(raw_p or "").strip().strip('"')
            if s_clean_p:
                _collect_cand(Path(s_clean_p))

        if str(folder_path or "").strip():
            _collect_cand(Path(str(folder_path).strip().strip('"')))

        if not candidates:
            raise ValueError("请选择至少 1 条有效视频文件或包含视频的文件夹")

        def _emit(pct: int, msg: str) -> None:
            if callable(on_progress):
                try:
                    on_progress({"progress": pct, "phase": msg})
                except TypeError:
                    on_progress(pct, msg)

        added_clips: list[dict[str, Any]] = []
        skipped_outros = 0
        with self._lock:
            existing_items = self._load_library_items(bucket_id)
        existing_sigs = {str(x.get("slice_sig") or "") for x in existing_items if x.get("slice_sig")}

        with managed_temp_workdir(prefix="autoclip_slice_") as wdir:
            total_vids = len(candidates)
            for v_idx, src_path in enumerate(candidates):
                if callable(is_cancelled) and is_cancelled():
                    raise RuntimeError("用户已中止自动切片任务")

                vid_span = 90.0 / float(max(1, total_vids))
                base_pct = 4.0 + v_idx * vid_span
                _emit(
                    int(round(base_pct)),
                    f"[1/5 解析原片流] 正在读取第 {v_idx + 1}/{total_vids} 条原片流信息：{src_path.name}",
                )

                info = probe_media(src_path)
                total_dur = float(info.get("duration") or 0.0)
                if total_dur < 0.45:
                    continue
                src_w = max(2, int(info.get("width") or 1080))
                src_h = max(2, int(info.get("height") or 1920))
                has_audio = bool(info.get("has_audio", False))
                is_hdr = bool(info.get("is_hdr", False))
                src_stat = src_path.stat()
                source_id = "src_" + hashlib.sha1(
                    f"{os.path.normcase(str(src_path))}:{src_stat.st_size}:{int(src_stat.st_mtime)}".encode("utf-8")
                ).hexdigest()[:10]
                self.append_log(
                    f"[1/5 原片载入] {src_path.name} ({src_w}×{src_h} · {total_dur:.1f}s · {'含音轨' if has_audio else '静音'})",
                    stage="SLICE_PROBE",
                )

                _emit(
                    int(round(base_pct + vid_span * 0.08)),
                    f"[2/5 视觉切镜扫描] 正在逐帧扫描镜头转场与黑闪残帧：{src_path.name}",
                )

                def _on_vis_scan(ratio: float, cuts_so_far: int) -> None:
                    p_now = int(round(base_pct + vid_span * (0.08 + 0.24 * ratio)))
                    _emit(
                        min(95, max(5, p_now)),
                        f"[2/5 视觉切镜扫描] 已扫描 {int(round(ratio * 100))}%（捕获 {cuts_so_far} 处镜头切点）：{src_path.name}",
                    )

                visual_shots, bad_spans = _detect_scene_cuts_enhanced(
                    src_path,
                    mad_threshold=float(mad_threshold),
                    min_shot_sec=max(0.65, float(min_clip_sec) * 0.8),
                    on_scan_progress=_on_vis_scan,
                )
                asr_cues: list[dict[str, Any]] = []
                rms: list[float] = []
                hop_sec = 0.05
                want_whisper = str(engine_mode).lower() in ("hybrid", "asr_semantic")
                if want_whisper or len(visual_shots) <= 1:
                    _emit(
                        int(round(base_pct + vid_span * 0.35)),
                        f"[3/5 语音气口对齐] 正在提取 16kHz 音轨并执行语音语义气口断句：{src_path.name}",
                    )
                    asr_cues, rms, hop_sec = self._extract_asr_cues_safe(
                        src_path,
                        has_audio,
                        wdir,
                        enable_whisper=want_whisper,
                    )

                planned_spans = self._plan_hybrid_segments(
                    total_dur=total_dur,
                    visual_shots=visual_shots,
                    bad_spans=bad_spans,
                    asr_cues=asr_cues,
                    rms=rms,
                    hop_sec=hop_sec,
                    engine_mode=engine_mode,
                    min_clip_sec=min_clip_sec,
                    max_clip_sec=max_clip_sec,
                )
                _emit(
                    int(round(base_pct + vid_span * 0.46)),
                    f"[3/5 语音气口对齐] 视觉镜头 ({len(visual_shots)}镜) 与气口融合完成，共规划 {len(planned_spans)} 段切片",
                )
                self.append_log(
                    f"[3/5 切点融合] {src_path.name}：视觉 {len(visual_shots)} 镜 + 语音 {len(asr_cues)} 句 / 规划 {len(planned_spans)} 段切片",
                    stage="SLICE_PLAN",
                )

                n_spans = len(planned_spans)
                trim_e = max(0.0, min(0.18, float(trim_edge_sec)))
                seq_for_source = 0

                for s_idx, (s_raw, e_raw) in enumerate(planned_spans):
                    if callable(is_cancelled) and is_cancelled():
                        raise RuntimeError("用户已中止自动切片任务")

                    s_clean = s_raw + (trim_e if s_idx > 0 else 0.0)
                    e_clean = e_raw - (trim_e if s_idx < n_spans - 1 else 0.0)
                    dur_clean = round(e_clean - s_clean, 3)
                    if dur_clean < max(0.45, float(min_clip_sec) * 0.45):
                        continue

                    slice_sig = hashlib.sha1(
                        f"{source_id}:{s_clean:.2f}:{e_clean:.2f}:{int(bool(smart_portrait_crop))}".encode("utf-8")
                    ).hexdigest()[:14]

                    # Gather overlapping ASR transcript & audio energy
                    seg_txts = [
                        str(c.get("text") or "").strip()
                        for c in asr_cues
                        if float(c.get("end") or 0.0) > (s_clean + 0.08) and float(c.get("start") or 0.0) < (e_clean - 0.08)
                    ]
                    transcript = "，".join([t for t in seg_txts if t])[:140]

                    has_speech_seg = bool(transcript)
                    if not has_speech_seg and rms:
                        i0 = max(0, min(len(rms) - 1, int(s_clean / hop_sec)))
                        i1 = max(i0 + 1, min(len(rms), int(e_clean / hop_sec)))
                        seg_rms = float(np.mean(rms[i0:i1])) if i1 > i0 else 0.0
                        has_speech_seg = seg_rms >= 0.012

                    cls_pct = int(round(base_pct + vid_span * (0.48 + 0.46 * (s_idx / float(max(1, n_spans))))))
                    _emit(
                        min(95, max(6, cls_pct)),
                        f"[4/5 人脸与OCR归类] 正在识别片段 #{s_idx + 1}/{n_spans} ({s_clean:.1f}s–{e_clean:.1f}s) 画面景别与营销槽位...",
                    )
                    vis_meta = _inspect_segment_frames(src_path, s_clean, e_clean, run_ocr=bool(run_ocr))
                    cls_meta = classify_ecommerce_clip(
                        clip_idx=s_idx,
                        total_clips=n_spans,
                        start_sec=s_clean,
                        total_video_dur=total_dur,
                        duration=dur_clean,
                        transcript=transcript,
                        ocr_text=vis_meta["ocr_text"],
                        has_speech=has_speech_seg,
                        has_face=vis_meta["has_face"],
                        face_area_ratio=vis_meta["face_area_ratio"],
                        motion_score=vis_meta["motion_score"],
                        sharpness=vis_meta["sharpness"],
                    )

                    if drop_platform_outro and cls_meta["is_outro_ad"]:
                        skipped_outros += 1
                        continue

                    if slice_sig in existing_sigs:
                        seq_for_source += 1
                        continue

                    seq_for_source += 1
                    clip_id = f"ac_{slice_sig}"
                    out_mp4 = clips_dir / f"{cls_meta['slot']}_{seq_for_source:02d}_{slice_sig[:8]}.mp4"
                    out_jpg = thumbs_dir / f"{clip_id}.jpg"

                    vf_chain: list[str] = []
                    if is_hdr:
                        vf_chain.append(
                            "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
                            "zscale=t=bt709:m=bt709:r=limited,format=yuv420p"
                        )
                    # AutoClip 16:9 -> 9:16 Speaker C-Position Portrait Tracking Crop
                    if smart_portrait_crop and src_w > src_h:
                        crop_w = max(64, (int(round(src_h * 9.0 / 16.0)) // 2) * 2)
                        crop_w = min(src_w, crop_w)
                        cx_px = int(round(vis_meta["face_center_x"] * src_w))
                        x0 = max(0, min(src_w - crop_w, cx_px - crop_w // 2))
                        vf_chain.append(f"crop={crop_w}:{(src_h // 2) * 2}:{x0}:0,scale=1080:1920:flags=bicubic,setsar=1")
                    else:
                        vf_chain.append("scale='trunc(iw/2)*2':'trunc(ih/2)*2',setsar=1")

                    af_args: list[str] = ["-an"]
                    if has_audio:
                        fo_st = max(0.0, dur_clean - 0.018)
                        af_args = [
                            "-af",
                            f"afade=t=in:st=0:d=0.015,afade=t=out:st={fo_st:.3f}:d=0.015",
                            "-c:a",
                            "aac",
                            "-b:a",
                            "160k",
                        ]

                    sub_pct = int(round(base_pct + vid_span * (0.48 + 0.48 * ((s_idx + 0.65) / float(max(1, n_spans))))))
                    _emit(
                        min(96, max(8, sub_pct)),
                        f"[5/5 导出切片入库] 正在导出 {src_path.stem} #{seq_for_source}/{n_spans} [{cls_meta['slot_label']} · {cls_meta['shot_type_label']}]",
                    )

                    enc_res = run_ffmpeg(
                        [
                            "-y",
                            "-ss",
                            f"{s_clean:.3f}",
                            "-t",
                            f"{dur_clean:.3f}",
                            "-i",
                            str(src_path),
                            "-vf",
                            ",".join(vf_chain),
                            *video_encode_args(prefer_gpu=True, quality_enhance=False, fast_slice=True),
                            *af_args,
                            *SDR_COLOR_TAGS,
                            "-map_metadata",
                            "-1",
                            "-movflags",
                            "+faststart",
                            str(out_mp4),
                        ],
                        timeout=120.0,
                        check=False,
                    )
                    if enc_res.returncode != 0 or not out_mp4.is_file() or out_mp4.stat().st_size <= 256:
                        # CPU fallback
                        enc_res = run_ffmpeg(
                            [
                                "-y",
                                "-ss",
                                f"{s_clean:.3f}",
                                "-t",
                                f"{dur_clean:.3f}",
                                "-i",
                                str(src_path),
                                "-vf",
                                ",".join(vf_chain),
                                *video_encode_args(prefer_gpu=False, quality_enhance=False, fast_slice=True),
                                *af_args,
                                *SDR_COLOR_TAGS,
                                "-map_metadata",
                                "-1",
                                "-movflags",
                                "+faststart",
                                str(out_mp4),
                            ],
                            timeout=120.0,
                            check=True,
                        )

                    thumb_str = ""
                    try:
                        thumb_str = extract_thumbnail(out_mp4, out_jpg, at_sec=min(0.45, dur_clean * 0.45))
                    except Exception:
                        thumb_str = ""

                    clip_rec = {
                        "id": clip_id,
                        "slice_sig": slice_sig,
                        "source_id": source_id,
                        "source_name": src_path.name,
                        "source_path": str(src_path),
                        "seq_index": seq_for_source,
                        "path": str(out_mp4.resolve()),
                        "thumb_path": thumb_str,
                        "start_sec": round(s_clean, 3),
                        "end_sec": round(e_clean, 3),
                        "duration": dur_clean,
                        "has_audio": has_audio,
                        "has_speech": has_speech_seg,
                        "has_face": vis_meta["has_face"],
                        "face_area_ratio": vis_meta["face_area_ratio"],
                        "motion_score": vis_meta["motion_score"],
                        "sharpness": vis_meta["sharpness"],
                        "transcript": transcript,
                        "ocr_text": vis_meta["ocr_text"],
                        "slot": cls_meta["slot"],
                        "slot_label": cls_meta["slot_label"],
                        "shot_type": cls_meta["shot_type"],
                        "shot_type_label": cls_meta["shot_type_label"],
                        "highlight_score": cls_meta["highlight_score"],
                        "keywords": cls_meta["keywords"],
                        "engine_mode": engine_mode,
                        "created_at": now_iso(),
                    }
                    added_clips.append(clip_rec)
                    existing_sigs.add(slice_sig)

        with self._lock:
            latest = self._load_library_items(bucket_id)
            merged = [*latest, *added_clips]
            self._save_library_items(bucket_id, merged)

        _emit(100, f"自动切片入库完成：新增 {len(added_clips)} 条分类切片（已归入「{bucket_label}」）")
        self.append_log(
            f"自动切片完成（引擎={engine_mode}）：导入 {len(candidates)} 条源视频，新增 {len(added_clips)} 条切片"
            + (f"，自动剔除 {skipped_outros} 条片尾平台贴" if skipped_outros else ""),
            stage="SLICE",
        )
        return {
            "ok": True,
            "added_count": len(added_clips),
            "added_clips": added_clips,
            "skipped_outros": skipped_outros,
            **self.get_state(scope=eff_scope, product_id=product_id),
        }

    # -------------------- AI Selling Copy Generation for `regenerate_tts` --------------------
    def generate_selling_script(
        self,
        *,
        scope: str = "product",
        product_id: str = "",
        clip_ids: list[str] | None = None,
        target_duration_sec: float = 15.0,
        selling_focus: str = "",
    ) -> dict[str, Any]:
        """Generate an ad-law compliant e-commerce voiceover script sized to the selected clips' total duration."""
        _, bucket_id, _ = self._resolve_bucket_id(scope, product_id)
        prod = self.products.get_product(product_id) if product_id else self.products.get_active_product()
        with self._lock:
            items = self._load_library_items(bucket_id)
        id_set = {str(x).strip() for x in (clip_ids or []) if str(x).strip()}
        chosen = [it for it in items if (not id_set or it.get("id") in id_set)] or items

        est_dur = sum(float(x.get("duration") or 0.0) for x in chosen) if chosen else float(target_duration_sec or 15.0)
        est_dur = max(6.0, min(55.0, est_dur if est_dur > 1.0 else float(target_duration_sec or 15.0)))
        target_chars = max(28, min(220, int(round(est_dur * 4.3))))

        orig_lines = [str(x.get("transcript") or x.get("ocr_text") or "").strip() for x in chosen]
        orig_joined = "；".join([t for t in orig_lines if t])[:360]
        pname = str((prod or {}).get("name") or "这款口碑好物").strip()
        pts = [str(x).strip() for x in ((prod or {}).get("selling_points") or []) if str(x).strip()]
        if selling_focus.strip():
            pts = [selling_focus.strip(), *pts]

        script_out = ""
        if self._model_hub is not None and hasattr(self._model_hub, "chat_text"):
            prompt = (
                f"你是高转化抖音/快手带货短视频口播编导。请为商品「{pname}」写一段约 {target_chars} 字（配音时长约 {est_dur:.0f} 秒）的紧凑带货口播文案。\n"
                f"核心卖点：{('、'.join(pts[:5]) if pts else '用料扎实、上手顺手、高性价比')}。\n"
                + (f"原切片识别参考词：{orig_joined}\n" if orig_joined else "")
                + "硬性要求：1) 开头第一句直击痛点或反差吸睛，中段讲清实测体验细节，结尾自然引导点左下角小黄车；"
                "2) 只输出纯口播台词正文，严禁出现镜头号、括号动作提示、角色名或多余解释；3) 严禁使用最、第一、国家级、绝对等广告法极限词。"
            )
            try:
                raw_llm = str(self._model_hub.chat_text(prompt) or "").strip()
                raw_llm = re.sub(r"[\[【(（][^\]】)）]{1,18}[\]】)）]", "", raw_llm)
                raw_llm = re.sub(r"\s+", "，", raw_llm).strip("，。 ")
                if len(raw_llm) >= 18:
                    script_out = raw_llm + "！"
            except Exception:
                script_out = ""

        if not script_out:
            p1 = pts[0] if len(pts) >= 1 else "升级加厚高密材质，上手特别顺手"
            p2 = pts[1] if len(pts) >= 2 else "日常高频使用耐造省心，细节做工处处扎实"
            p3 = pts[2] if len(pts) >= 3 else "全家老小都能轻松用上"
            script_out = (
                f"平时买同类款总怕踩雷不好用？看看这款{pname}，{p1}，而且{p2}，{p3}。"
                f"今天活动福利价特别划算，点左下角小黄车赶紧带回家试试！"
            )

        clean_script, hits = auto_sanitize_script(script_out)
        return {
            "ok": True,
            "script": clean_script,
            "estimated_duration_sec": round(est_dur, 1),
            "char_count": len(clean_script),
            "compliance_hits": hits,
        }

    # -------------------- Shuffled Recomposition & Dual-Audio Export --------------------
    def preview_shuffle_plan(
        self,
        *,
        clip_ids: list[str] | None = None,
        scope: str = "product",
        product_id: str = "",
        shuffle_rule: str = "odd_even",
        variant_count: int = 1,
        lock_first_clip: bool = False,
        lock_last_clip: bool = False,
        seed: int | None = None,
        custom_indices: list[int] | None = None,
    ) -> dict[str, Any]:
        """Return live visual permutation preview (`1+2+3+4+5 -> 1+3+5+2+4`) before rendering."""
        _, bucket_id, _ = self._resolve_bucket_id(scope, product_id)
        with self._lock:
            items = self._load_library_items(bucket_id)
        by_id = {str(it["id"]): it for it in items}
        if clip_ids:
            ordered = [by_id[cid] for cid in clip_ids if cid in by_id]
        else:
            ordered = list(items)

        perms = build_clip_permutations(
            len(ordered),
            rule=shuffle_rule,
            variant_count=variant_count,
            lock_first=lock_first_clip,
            lock_last=lock_last_clip,
            seed=seed,
            custom_indices=custom_indices,
        )
        variants_preview = []
        for v_i, p_idx in enumerate(perms):
            variants_preview.append(
                {
                    "variant_no": v_i + 1,
                    "indices_1based": [idx + 1 for idx in p_idx],
                    "formula_text": " + ".join(str(idx + 1) for idx in p_idx),
                    "clip_ids": [ordered[idx]["id"] for idx in p_idx],
                    "slots": [ordered[idx].get("slot_label", "") for idx in p_idx],
                }
            )
        return {
            "ok": True,
            "clip_count": len(ordered),
            "original_formula": " + ".join(str(i + 1) for i in range(len(ordered))),
            "variants": variants_preview,
        }

    def run_shuffle_produce(
        self,
        *,
        clip_ids: list[str] | None = None,
        video_paths: list[str] | None = None,
        scope: str = "product",
        product_id: str = "",
        shuffle_rule: str = "odd_even",  # odd_even | random_unique | reverse_mid | custom_order
        variant_count: int = 1,
        lock_first_clip: bool = False,
        lock_last_clip: bool = False,
        custom_indices: list[int] | None = None,
        audio_mode: str = "reuse_original",  # reuse_original | regenerate_tts
        reuse_submode: str = "av_sync",  # av_sync | keep_master_audio
        narration_text: str = "",
        voice_provider: str = "auto_qwen_or_edge",
        voice_id: str = "zh-CN-XiaoxiaoNeural",
        rate_pct: int = 15,
        burn_subtitles: bool = True,
        subtitle_preset: str = "ecom_yellow",
        aspect: str = "9:16",
        fit_mode: str = "blur",  # blur | cover
        qianchuan_auto_fit: bool = True,
        dedup_enhanced: bool = False,
        real_camera_gps_enabled: bool = False,
        dynamic_breath_enabled: bool = False,
        wave_feather_frame_enabled: bool = False,
        ab_ghost_enabled: bool = False,
        ab_bgm_enabled: bool = False,
        ab_bgm_volume: float = 0.10,
        output_dir: str = "",
        prefix: str = "切片重组",
        seed: int | None = None,
        on_progress: Callable[[Any, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """Render `variant_count` shuffled videos (`1+2+3+4+5 -> 1+3+5+2+4`) with dual-audio & optional Qianchuan anti-dup."""

        def _emit(pct: int, msg: str) -> None:
            if callable(on_progress):
                try:
                    on_progress({"progress": pct, "phase": msg})
                except TypeError:
                    on_progress(pct, msg)

        eff_scope, bucket_id, _ = self._resolve_bucket_id(scope, product_id)

        # If direct `video_paths` passed without `clip_ids`, auto-slice them into Clip Library first!
        if not clip_ids and video_paths:
            _emit(4, "正在对导入原视频执行双引擎自动切片...")
            sl_res = self.slice_videos(
                video_paths=video_paths,
                scope=eff_scope,
                product_id=product_id,
                engine_mode="hybrid",
                on_progress=on_progress,
                is_cancelled=is_cancelled,
            )
            added = sl_res.get("added_clips") or []
            if added:
                clip_ids = [str(x["id"]) for x in added]
            else:
                src_norms = {os.path.normcase(str(Path(p).resolve())) for p in video_paths if Path(str(p)).is_file()}
                all_now = sl_res.get("all_items") or []
                clip_ids = [
                    str(x["id"])
                    for x in all_now
                    if os.path.normcase(str(x.get("source_path") or "")) in src_norms
                ]

        with self._lock:
            lib_items = self._load_library_items(bucket_id)
        by_id = {str(it["id"]): it for it in lib_items}
        ordered_clips = [by_id[cid] for cid in (clip_ids or []) if cid in by_id] if clip_ids else list(lib_items)
        ordered_clips = [it for it in ordered_clips if Path(str(it.get("path") or "")).is_file()]
        if len(ordered_clips) < 2:
            raise ValueError("参与切片打乱的片段至少需要 2 段（请先导入视频自动切片或在切片库勾选至少 2 段）")

        v_cnt = max(1, min(50, int(variant_count or 1)))
        perms = build_clip_permutations(
            len(ordered_clips),
            rule=shuffle_rule,
            variant_count=v_cnt,
            lock_first=lock_first_clip,
            lock_last=lock_last_clip,
            seed=seed,
            custom_indices=custom_indices,
        )

        asp_key = aspect if aspect in ASPECTS else "9:16"
        target_w, target_h = ASPECTS[asp_key]
        if qianchuan_auto_fit and asp_key == "9:16":
            target_w, target_h = 1080, 1920
        target_w = (int(target_w) // 2) * 2
        target_h = (int(target_h) // 2) * 2

        out_root = Path(str(output_dir).strip()).resolve() if str(output_dir or "").strip() else self.default_output_dir
        out_root.mkdir(parents=True, exist_ok=True)
        clean_prefix = re.sub(r'[<>:"/\\|?*]+', "_", str(prefix or "切片重组").strip()) or "切片重组"
        batch_ts = datetime.now().strftime("%m%d_%H%M%S")

        clean_audio_mode = "regenerate_tts" if str(audio_mode or "").strip().lower() == "regenerate_tts" else "reuse_original"
        clean_reuse_sub = "keep_master_audio" if str(reuse_submode or "").strip().lower() == "keep_master_audio" else "av_sync"
        need_qc_post = any(
            (
                dedup_enhanced,
                real_camera_gps_enabled,
                dynamic_breath_enabled,
                wave_feather_frame_enabled,
                ab_ghost_enabled,
                ab_bgm_enabled,
            )
        )

        outputs: list[dict[str, Any]] = []

        with managed_temp_workdir(prefix="autoclip_shuffle_") as wdir:
            # Step 1: Pre-normalize every unique clip once to uniform `(target_w, target_h, 30fps, stereo 44.1kHz)`
            norm_map: dict[str, dict[str, Any]] = {}
            total_c = len(ordered_clips)
            for idx_c, clip in enumerate(ordered_clips):
                if callable(is_cancelled) and is_cancelled():
                    raise RuntimeError("用户已中止切片打乱导出")
                cid = str(clip["id"])
                if cid in norm_map:
                    continue
                _emit(
                    8 + int(round(((idx_c + 1) / float(total_c)) * 26)),
                    f"标准化切片画幅与音轨 ({idx_c + 1}/{total_c})：{Path(clip['path']).name}",
                )
                src_p = Path(str(clip["path"])).resolve(strict=True)
                c_info = probe_media(src_p)
                c_dur = max(0.25, float(c_info.get("duration") or clip.get("duration") or 1.0))
                c_has_aud = bool(c_info.get("has_audio", False))
                cw = max(2, int(c_info.get("width") or target_w))
                ch = max(2, int(c_info.get("height") or target_h))
                norm_mp4 = wdir / f"norm_{idx_c:03d}_{cid}.mp4"

                same_aspect = abs((cw / float(ch)) - (target_w / float(target_h))) <= 0.06
                if same_aspect or str(fit_mode).lower() == "cover":
                    vf_norm = (
                        f"[0:v:0]scale={target_w}:{target_h}:force_original_aspect_ratio=increase:flags=bicubic,"
                        f"crop={target_w}:{target_h},fps=30,setsar=1,format=yuv420p[vout]"
                    )
                else:
                    vf_norm = (
                        f"[0:v:0]split=2[vbg0][vfg0];"
                        f"[vbg0]scale={target_w}:{target_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                        f"crop={target_w}:{target_h},boxblur=24:2[vbg];"
                        f"[vfg0]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease:flags=bicubic[vfg];"
                        f"[vbg][vfg]overlay=(W-w)/2:(H-h)/2,fps=30,setsar=1,format=yuv420p[vout]"
                    )

                if c_has_aud:
                    fo_t = max(0.0, c_dur - 0.018)
                    fc_norm = (
                        f"{vf_norm};"
                        f"[0:a:0]aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                        f"afade=t=in:st=0:d=0.012,afade=t=out:st={fo_t:.3f}:d=0.012[aout]"
                    )
                    in_args = ["-i", str(src_p)]
                else:
                    fc_norm = (
                        f"{vf_norm};"
                        f"anullsrc=r=44100:cl=stereo,atrim=0:{c_dur:.3f},asetpts=PTS-STARTPTS,"
                        f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
                    )
                    in_args = ["-i", str(src_p)]

                res_n = run_ffmpeg(
                    [
                        "-y",
                        *in_args,
                        "-filter_complex",
                        fc_norm,
                        "-map",
                        "[vout]",
                        "-map",
                        "[aout]",
                        "-t",
                        f"{c_dur:.3f}",
                        *video_encode_args(prefer_gpu=True, quality_enhance=False, fast_slice=True),
                        "-c:a",
                        "aac",
                        "-b:a",
                        "160k",
                        *SDR_COLOR_TAGS,
                        "-movflags",
                        "+faststart",
                        str(norm_mp4),
                    ],
                    timeout=120.0,
                    check=False,
                )
                if res_n.returncode != 0 or not norm_mp4.is_file():
                    run_ffmpeg(
                        [
                            "-y",
                            *in_args,
                            "-filter_complex",
                            fc_norm,
                            "-map",
                            "[vout]",
                            "-map",
                            "[aout]",
                            "-t",
                            f"{c_dur:.3f}",
                            *video_encode_args(prefer_gpu=False, quality_enhance=False, fast_slice=True),
                            "-c:a",
                            "aac",
                            "-b:a",
                            "160k",
                            *SDR_COLOR_TAGS,
                            "-movflags",
                            "+faststart",
                            str(norm_mp4),
                        ],
                        timeout=120.0,
                        check=True,
                    )
                norm_map[cid] = {"path": norm_mp4, "duration": float(probe_media(norm_mp4).get("duration") or c_dur)}

            # Step 2: Prepare Master Audio (if `keep_master_audio` or `regenerate_tts`)
            master_audio_wav: Path | None = None
            tts_ass_path: Path | None = None
            tts_fonts_dir: str = ""
            tts_dur: float = 0.0
            final_script_used: str = ""

            if clean_audio_mode == "reuse_original" and clean_reuse_sub == "keep_master_audio":
                _emit(36, "正在提取原顺序完整连续口播主音轨...")
                master_audio_wav = wdir / "master_original_order.wav"
                total_norm_dur = sum(norm_map[str(c["id"])]["duration"] for c in ordered_clips)

                # Zero-gap continuous master audio path when all clips come monotonically from the same existing source video!
                extracted_continuous = False
                src_paths_set = {
                    os.path.normcase(str(c.get("source_path") or ""))
                    for c in ordered_clips
                    if str(c.get("source_path") or "").strip()
                }
                if len(src_paths_set) == 1:
                    sole_src = Path(str(ordered_clips[0].get("source_path") or ""))
                    starts = [float(c.get("start_sec") or 0.0) for c in ordered_clips]
                    ends = [float(c.get("end_sec") or 0.0) for c in ordered_clips]
                    is_monotonic = all(starts[k] < starts[k + 1] for k in range(len(starts) - 1))
                    is_contiguous = is_monotonic and all(
                        abs(starts[k + 1] - ends[k]) <= 0.36 for k in range(len(starts) - 1)
                    )
                    if sole_src.is_file() and is_contiguous and bool(probe_media(sole_src).get("has_audio")):
                        s_span = max(0.0, starts[0])
                        span_dur = max(0.3, min(total_norm_dur, ends[-1] - s_span))
                        res_cont = run_ffmpeg(
                            [
                                "-y",
                                "-ss",
                                f"{s_span:.3f}",
                                "-t",
                                f"{span_dur:.3f}",
                                "-i",
                                str(sole_src),
                                "-vn",
                                "-ac",
                                "2",
                                "-ar",
                                "44100",
                                "-c:a",
                                "pcm_s16le",
                                str(master_audio_wav),
                            ],
                            timeout=90.0,
                            check=False,
                        )
                        if res_cont.returncode == 0 and master_audio_wav.is_file() and master_audio_wav.stat().st_size > 256:
                            extracted_continuous = True

                if not extracted_continuous:
                    orig_concat_txt = wdir / "orig_audio_list.txt"
                    orig_lines = [
                        "file '" + str(norm_map[str(c["id"])]["path"]).replace("'", "'\\''") + "'"
                        for c in ordered_clips
                    ]
                    orig_concat_txt.write_text("\n".join(orig_lines) + "\n", encoding="utf-8")
                    run_ffmpeg(
                        [
                            "-y",
                            "-f",
                            "concat",
                            "-safe",
                            "0",
                            "-i",
                            str(orig_concat_txt),
                            "-vn",
                            "-ac",
                            "2",
                            "-ar",
                            "44100",
                            "-c:a",
                            "pcm_s16le",
                            str(master_audio_wav),
                        ],
                        timeout=90.0,
                        check=True,
                    )
                tts_dur = float(probe_media(master_audio_wav).get("duration") or total_norm_dur)

            elif clean_audio_mode == "regenerate_tts":
                if self._voice_hub is None:
                    raise ValueError("语音合成中心尚未初始化")
                raw_script = str(narration_text or "").strip()
                if not raw_script:
                    _emit(36, "正在根据商品卖点与切片内容自动生成合规带货口播稿...")
                    gen_s = self.generate_selling_script(
                        scope=eff_scope,
                        product_id=product_id,
                        clip_ids=[str(c["id"]) for c in ordered_clips],
                    )
                    raw_script = str(gen_s.get("script") or "").strip()
                final_script_used, _ = auto_sanitize_script(raw_script)
                _emit(42, f"正在合成全新带货配音（音色：{voice_id or voice_provider}）...")
                master_audio_wav = wdir / "tts_narration.wav"
                tts_res = self._voice_hub.synthesize(
                    final_script_used,
                    master_audio_wav,
                    provider=voice_provider or "auto_qwen_or_edge",
                    voice_id=voice_id or "zh-CN-XiaoxiaoNeural",
                    rate_pct=int(rate_pct),
                    trim_breath_pauses=True,
                )
                tts_dur = max(1.0, float(tts_res.get("duration_sec") or probe_media(master_audio_wav).get("duration") or 8.0))
                if burn_subtitles:
                    _emit(48, "正在对齐新带货音频词级字幕轴...")
                    cues = self._voice_hub.align_subtitles(master_audio_wav, script_text=final_script_used, max_chars=13)
                    tts_ass_path = wdir / "tts_subtitles.ass"
                    ass_meta = build_ass_subtitles_and_overlays(
                        tts_ass_path,
                        width=target_w,
                        height=target_h,
                        total_duration=tts_dur + 0.20,
                        captions=cues,
                        settings={
                            "subtitle_enabled": True,
                            "subtitle_preset": subtitle_preset or "ecom_yellow",
                            "subtitle_y_pct": 74,
                            "auto_highlight_keywords": True,
                            "titles_enabled": False,
                            "selling_badges_enabled": False,
                            "cart_arrow": {"enabled": False},
                            "floating_watermark": {"enabled": False},
                        },
                    )
                    tts_fonts_dir = str(ass_meta.get("fonts_dir") or "")

            # Step 3: Render Each Permutation Variant
            for v_idx, perm in enumerate(perms):
                if callable(is_cancelled) and is_cancelled():
                    raise RuntimeError("用户已中止切片打乱导出")

                formula_tag = "+".join(str(i + 1) for i in perm)
                pct_now = 50 + int(round(((v_idx + 1) / float(len(perms))) * 45))
                _emit(min(96, pct_now), f"正在重组导出第 {v_idx + 1}/{len(perms)} 条成片（序列 {formula_tag}）...")

                seq_entries: list[Path] = [norm_map[str(ordered_clips[i]["id"])]["path"] for i in perm]
                seq_dur = sum(norm_map[str(ordered_clips[i]["id"])]["duration"] for i in perm)

                # If `regenerate_tts` needs longer visual track than 1 pass of clips, extend sequence cleanly without back-to-back repeat
                target_total_dur = (tts_dur + 0.15) if (master_audio_wav is not None and tts_dur > 0.4) else seq_dur
                if clean_audio_mode == "regenerate_tts" and seq_dur < target_total_dur and len(seq_entries) >= 2:
                    acc_d = seq_dur
                    ext_round = 0
                    while acc_d < target_total_dur + 0.35 and ext_round < 12:
                        ext_round += 1
                        extra_perm = list(perm)
                        if seq_entries and norm_map[str(ordered_clips[extra_perm[0]]["id"])]["path"] == seq_entries[-1]:
                            extra_perm = [*extra_perm[1:], extra_perm[0]]
                        for idx_e in extra_perm:
                            p_norm = norm_map[str(ordered_clips[idx_e]["id"])]["path"]
                            seq_entries.append(p_norm)
                            acc_d += norm_map[str(ordered_clips[idx_e]["id"])]["duration"]
                            if acc_d >= target_total_dur + 0.35:
                                break

                concat_list_txt = wdir / f"concat_v{v_idx + 1:02d}.txt"
                concat_lines = ["file '" + str(p).replace("'", "'\\''") + "'" for p in seq_entries]
                concat_list_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

                safe_formula_fn = "-".join(str(i + 1) for i in perm[:8]) + ("_etc" if len(perm) > 8 else "")
                final_out_mp4 = out_root / f"{clean_prefix}_{batch_ts}_V{v_idx + 1:02d}_[{safe_formula_fn}].mp4"
                dup_seq = 2
                while final_out_mp4.exists():
                    final_out_mp4 = out_root / f"{clean_prefix}_{batch_ts}_V{v_idx + 1:02d}_[{safe_formula_fn}]_{dup_seq}.mp4"
                    dup_seq += 1
                composed_mp4 = (wdir / f"composed_raw_v{v_idx + 1:02d}.mp4") if need_qc_post else final_out_mp4

                if clean_audio_mode == "reuse_original" and clean_reuse_sub == "av_sync":
                    # Fast stream-copy concat of pre-normalized uniform H.264/AAC segments!
                    res_c = run_ffmpeg(
                        [
                            "-y",
                            "-f",
                            "concat",
                            "-safe",
                            "0",
                            "-i",
                            str(concat_list_txt),
                            "-c",
                            "copy",
                            "-movflags",
                            "+faststart",
                            str(composed_mp4),
                        ],
                        timeout=120.0,
                        check=False,
                    )
                    if res_c.returncode != 0 or not composed_mp4.is_file():
                        run_ffmpeg(
                            [
                                "-y",
                                "-f",
                                "concat",
                                "-safe",
                                "0",
                                "-i",
                                str(concat_list_txt),
                                *video_encode_args(prefer_gpu=True, quality_enhance=True),
                                "-c:a",
                                "aac",
                                "-b:a",
                                "160k",
                                *SDR_COLOR_TAGS,
                                "-movflags",
                                "+faststart",
                                str(composed_mp4),
                            ],
                            timeout=180.0,
                            check=True,
                        )

                elif clean_audio_mode == "reuse_original" and clean_reuse_sub == "keep_master_audio":
                    assert master_audio_wav is not None
                    run_ffmpeg(
                        [
                            "-y",
                            "-f",
                            "concat",
                            "-safe",
                            "0",
                            "-i",
                            str(concat_list_txt),
                            "-i",
                            str(master_audio_wav),
                            "-map",
                            "0:v:0",
                            "-map",
                            "1:a:0",
                            "-c:v",
                            "copy",
                            "-c:a",
                            "aac",
                            "-b:a",
                            "160k",
                            "-t",
                            f"{min(seq_dur, target_total_dur):.3f}",
                            "-movflags",
                            "+faststart",
                            str(composed_mp4),
                        ],
                        timeout=150.0,
                        check=True,
                    )

                else:
                    # `regenerate_tts`: mux new TTS audio + optional burned ASS subtitles
                    assert master_audio_wav is not None
                    if tts_ass_path is not None and tts_ass_path.is_file():
                        ass_esc = ass_escape_path(tts_ass_path)
                        fdir_clause = f":fontsdir='{ass_escape_path(tts_fonts_dir)}'" if tts_fonts_dir else ""
                        vf_sub = f"ass='{ass_esc}'{fdir_clause},format=yuv420p"
                        res_tts = run_ffmpeg(
                            [
                                "-y",
                                "-f",
                                "concat",
                                "-safe",
                                "0",
                                "-i",
                                str(concat_list_txt),
                                "-i",
                                str(master_audio_wav),
                                "-map",
                                "0:v:0",
                                "-map",
                                "1:a:0",
                                "-vf",
                                vf_sub,
                                *video_encode_args(prefer_gpu=True, quality_enhance=True),
                                "-c:a",
                                "aac",
                                "-b:a",
                                "160k",
                                "-t",
                                f"{target_total_dur:.3f}",
                                *SDR_COLOR_TAGS,
                                "-movflags",
                                "+faststart",
                                str(composed_mp4),
                            ],
                            timeout=180.0,
                            check=False,
                        )
                        if res_tts.returncode != 0 or not composed_mp4.is_file():
                            run_ffmpeg(
                                [
                                    "-y",
                                    "-f",
                                    "concat",
                                    "-safe",
                                    "0",
                                    "-i",
                                    str(concat_list_txt),
                                    "-i",
                                    str(master_audio_wav),
                                    "-map",
                                    "0:v:0",
                                    "-map",
                                    "1:a:0",
                                    "-vf",
                                    vf_sub,
                                    *video_encode_args(prefer_gpu=False, quality_enhance=True),
                                    "-c:a",
                                    "aac",
                                    "-b:a",
                                    "160k",
                                    "-t",
                                    f"{target_total_dur:.3f}",
                                    *SDR_COLOR_TAGS,
                                    "-movflags",
                                    "+faststart",
                                    str(composed_mp4),
                                ],
                                timeout=180.0,
                                check=True,
                            )
                    else:
                        run_ffmpeg(
                            [
                                "-y",
                                "-f",
                                "concat",
                                "-safe",
                                "0",
                                "-i",
                                str(concat_list_txt),
                                "-i",
                                str(master_audio_wav),
                                "-map",
                                "0:v:0",
                                "-map",
                                "1:a:0",
                                "-c:v",
                                "copy",
                                "-c:a",
                                "aac",
                                "-b:a",
                                "160k",
                                "-t",
                                f"{target_total_dur:.3f}",
                                "-movflags",
                                "+faststart",
                                str(composed_mp4),
                            ],
                            timeout=150.0,
                            check=True,
                        )

                # Step 4: Optional Qianchuan Anti-Duplication Post-Processor (`UncutFissionEngine`)
                dedup_summary = ""
                if need_qc_post and self._uncut_fission is not None:
                    fiss_mode = "enhanced" if dedup_enhanced else "gentle"
                    f_res = self._uncut_fission.run_fission_batch(
                        video_paths=[str(composed_mp4)],
                        mode=fiss_mode,
                        strength="medium",
                        target_platform="douyin",
                        variants_per_video=1,
                        export_format="mp4",
                        naming_rule="keep_orig",
                        out_dir=str(wdir / f"qc_out_{v_idx}"),
                        matrix={
                            "freq_dark_wm": bool(dedup_enhanced),
                            "cmos_sensor": bool(dedup_enhanced or dynamic_breath_enabled),
                            "first_frame": True,
                            "acoustic_reshape": bool(dedup_enhanced),
                        },
                        real_camera_gps_enabled=bool(real_camera_gps_enabled),
                        dynamic_breath_enabled=bool(dynamic_breath_enabled),
                        wave_feather_frame_enabled=bool(wave_feather_frame_enabled),
                        ab_ghost_enabled=bool(ab_ghost_enabled),
                        ab_bgm_enabled=bool(ab_bgm_enabled),
                        ab_bgm_volume=float(ab_bgm_volume),
                        qianchuan_auto_fit=bool(qianchuan_auto_fit),
                        qianchuan_fit_mode=fit_mode,
                        batch_subfolder=False,
                    )
                    f_outs = f_res.get("outputs") or []
                    if f_outs and Path(str(f_outs[0].get("output_path") or "")).is_file():
                        shutil.move(str(f_outs[0]["output_path"]), str(final_out_mp4))
                        dedup_summary = str(f_outs[0].get("telemetry") or "千川去重层已注入")
                    else:
                        shutil.move(str(composed_mp4), str(final_out_mp4))
                else:
                    try:
                        strip_metadata_and_embed_cover(final_out_mp4)
                    except Exception:
                        pass

                out_info = probe_media(final_out_mp4)
                out_rec = {
                    "id": f"acout_{uuid.uuid4().hex[:10]}",
                    "variant_no": v_idx + 1,
                    "output_path": str(final_out_mp4.resolve()),
                    "file_name": final_out_mp4.name,
                    "duration": round(float(out_info.get("duration") or 0.0), 2),
                    "width": int(out_info.get("width") or target_w),
                    "height": int(out_info.get("height") or target_h),
                    "size_mb": round(final_out_mp4.stat().st_size / (1024.0 * 1024.0), 2),
                    "formula_text": " + ".join(str(i + 1) for i in perm),
                    "indices_1based": [i + 1 for i in perm],
                    "audio_mode": clean_audio_mode,
                    "reuse_submode": clean_reuse_sub if clean_audio_mode == "reuse_original" else "",
                    "script_text": final_script_used,
                    "dedup_summary": dedup_summary,
                    "created_at": now_iso(),
                }
                outputs.append(out_rec)

        with self._lock:
            old_outs = self.store.read("auto-clip-outputs", default=[])
            hist = [dict(x) for x in old_outs if isinstance(x, dict)] if isinstance(old_outs, list) else []
            merged_outs = [*outputs, *hist][:40]
            self.store.write("auto-clip-outputs", merged_outs)

        _emit(100, f"切片打乱重组完成：成功导出 {len(outputs)} 条成片！")
        self.append_log(
            f"切片打乱导出完成（规则={shuffle_rule} · 音频={clean_audio_mode}"
            + (f"/{clean_reuse_sub}" if clean_audio_mode == "reuse_original" else "")
            + f"）：共 {len(outputs)} 条成片 -> {out_root}",
            stage="SHUFFLE_RENDER",
        )
        return {
            "ok": True,
            "count": len(outputs),
            "outputs": outputs,
            "output_dir": str(out_root),
            "script_text": final_script_used,
        }
