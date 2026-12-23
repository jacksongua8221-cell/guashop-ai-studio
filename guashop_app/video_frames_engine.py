"""Smart E-Commerce Video Keyframe Extractor (`video_frames_engine.py`).

Extracts non-duplicate, maximum-sharpness product images from 1..32 videos with optional
RapidOCR-guided corner-watermark & bottom-subtitle neural/Telea seamless inpainting, ready
for Douyin AI Graphic (`抖音图文`), Product Cards (`商品卡`), and `1:1 爆款复刻` SKU reference import.
"""
from __future__ import annotations

from pathlib import Path
import re
import time
from typing import Any, Callable
import uuid

import cv2
import numpy as np

from .config import OUTPUTS
from .media_engine import probe_media
from .product_hub import _get_rapid_ocr

DEFAULT_FRAMES_OUTPUT_DIR = (OUTPUTS / "视频智能抽图").resolve()


def _safe_folder_name(raw: str, fallback: str = "视频抽图") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(raw or "")).strip(" ._")
    cleaned = cleaned[:64].strip(" ._") or fallback
    if re.match(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", cleaned, re.I):
        cleaned = "_" + cleaned
    return cleaned


def _format_ts_label(sec: float) -> str:
    s = max(0, int(round(sec)))
    return f"{s // 60:02d}:{s % 60:02d}"


def _compute_dhash64(gray_small: np.ndarray) -> int:
    resized = cv2.resize(gray_small, (9, 8), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return bits


def _hamming64(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _inpaint_watermark_and_subtitles(
    bgr: np.ndarray,
    *,
    remove_watermark: bool,
    remove_subtitles: bool,
) -> tuple[np.ndarray, int]:
    """Detect corner watermarks and/or bottom subtitles via RapidOCR and seamlessly inpaint them."""
    if not remove_watermark and not remove_subtitles:
        return bgr, 0

    h, w = bgr.shape[:2]
    if h < 120 or w < 120:
        return bgr, 0

    max_side = max(h, w)
    scale = min(1.0, 960.0 / float(max_side))
    det_img = (
        cv2.resize(bgr, (max(64, int(round(w * scale))), max(64, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
        if scale < 0.999
        else bgr
    )

    try:
        ocr = _get_rapid_ocr()
        ocr_res, _ = ocr(det_img)
    except Exception:
        return bgr, 0

    if not ocr_res:
        return bgr, 0

    inv_scale = 1.0 / scale
    mask = np.zeros((h, w), dtype=np.uint8)
    repaired_cnt = 0
    wm_keywords = ("抖音", "快手", "小红书", "视频号", "douyin", "kuaishou", "@", "号:", "号：")

    for row in ocr_res:
        if not row or len(row) < 3:
            continue
        pts_raw, txt_raw, conf_raw = row[0], str(row[1] or "").strip(), float(row[2] or 0.0)
        if conf_raw < 0.38 or not pts_raw:
            continue
        pts = np.array(pts_raw, dtype=np.float32) * inv_scale
        xs = pts[:, 0]
        ys = pts[:, 1]
        x0, x1 = float(np.min(xs)) / w, float(np.max(xs)) / w
        y0, y1 = float(np.min(ys)) / h, float(np.max(ys)) / h
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        bw, bh = x1 - x0, y1 - y0
        if bh > 0.22 or bw * bh > 0.20:
            # Skip giant product packaging / hero poster typography in the middle of frame
            continue

        should_erase = False
        low_txt = txt_raw.lower()
        if remove_watermark:
            in_corner = ((cx <= 0.30 or cx >= 0.70) and (cy <= 0.20 or cy >= 0.80))
            has_wm_tok = any(k in low_txt for k in wm_keywords) and (cy <= 0.24 or cy >= 0.76)
            if in_corner or has_wm_tok:
                should_erase = True

        if not should_erase and remove_subtitles:
            # Standard e-commerce spoken subtitle band in lower half of 9:16 / 16:9 frame
            if 0.58 <= cy <= 0.96 and bh <= 0.11:
                should_erase = True

        if should_erase:
            poly = np.round(pts).astype(np.int32)
            cv2.fillPoly(mask, [poly], 255)
            repaired_cnt += 1

    if repaired_cnt == 0:
        return bgr, 0

    k_px = max(7, int(round(min(w, h) * 0.014)) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_px, k_px))
    dilated = cv2.dilate(mask, kernel, iterations=1)
    radius = max(4, min(9, int(round(min(w, h) * 0.006))))
    repaired = cv2.inpaint(bgr, dilated, inpaintRadius=radius, flags=cv2.INPAINT_TELEA)
    return repaired, repaired_cnt


def _encode_jpeg_utf8(bgr: np.ndarray, out_path: Path, quality: int = 95) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise RuntimeError(f"JPEG 编码失败: {out_path.name}")
    data = buf.tobytes()
    out_path.write_bytes(data)
    return len(data)


def extract_smart_video_frames(
    video_paths: list[str],
    *,
    frames_per_video: int = 9,
    remove_watermark: bool = True,
    remove_subtitles: bool = False,
    out_dir: str | Path | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Extract sharp, visually distinct keyframes across 1..32 videos."""
    t0 = time.time()
    clean_paths: list[Path] = []
    for rp in (video_paths or []):
        s = str(rp or "").strip()
        if s and Path(s).is_file():
            p = Path(s).resolve()
            if p not in clean_paths:
                clean_paths.append(p)
    if not clean_paths:
        raise ValueError("请先添加至少 1 条本地视频素材")
    clean_paths = clean_paths[:32]

    root_out = Path(str(out_dir)).expanduser().resolve() if (out_dir and str(out_dir).strip()) else DEFAULT_FRAMES_OUTPUT_DIR
    root_out.mkdir(parents=True, exist_ok=True)

    videos_report: list[dict[str, Any]] = []
    all_frames: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    total_vids = len(clean_paths)

    for v_idx, vp in enumerate(clean_paths, start=1):
        if callable(progress_cb):
            progress_cb(
                5 + int(round(88 * (v_idx - 1) / max(1, total_vids))),
                f"正在智能扫描去重抽帧 ({v_idx}/{total_vids})：{vp.name}...",
            )
        try:
            info = probe_media(vp)
            dur = max(0.2, float(info.get("duration") or 0.0))
            fps = max(1.0, float(info.get("fps") or 30.0))
            target_n = int(frames_per_video or 0)
            if target_n <= 0:
                # Auto mode: ~1 frame per 2.2s, clamped to 6..18
                target_n = max(6, min(18, int(round(dur / 2.2))))
            else:
                target_n = max(1, min(36, target_n))

            cap = cv2.VideoCapture(str(vp))
            if not cap.isOpened():
                raise RuntimeError(f"无法解码视频流: {vp.name}")

            candidates: list[dict[str, Any]] = []
            try:
                total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or int(dur * fps))
                # Sample ~45..90 candidate points evenly across active content (avoiding tail platform end-card)
                eff_end_ratio = 0.94 if dur >= 6.0 else 0.99
                sample_cnt = max(target_n * 4, min(96, max(18, int(dur * 3.2))))
                max_f_idx = max(1, int(total_f * eff_end_ratio))
                step_f = max(1, max_f_idx // sample_cnt)

                f_indices = list(range(0, max_f_idx, step_f))[:110]
                cur_f = 0
                eof_reached = False
                for f_i in f_indices:
                    if eof_reached or f_i < cur_f:
                        continue
                    while cur_f < f_i:
                        if not cap.grab():
                            eof_reached = True
                            break
                        cur_f += 1
                    if eof_reached:
                        break
                    ok, frame = cap.read()
                    cur_f += 1
                    if not ok or frame is None or frame.size == 0:
                        continue
                    fh, fw = frame.shape[:2]
                    small_w = 240
                    small_h = max(64, int(round(fh * small_w / max(1, fw))))
                    small = cv2.resize(frame, (small_w, small_h), interpolation=cv2.INTER_AREA)
                    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                    mean_l = float(np.mean(gray))
                    if mean_l < 13.0 or mean_l > 246.0:
                        continue
                    sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                    dh = _compute_dhash64(gray)
                    t_sec = round(f_i / max(1.0, fps), 2)
                    candidates.append({
                        "frame_idx": f_i,
                        "time_sec": t_sec,
                        "sharpness": sharp,
                        "dhash": dh,
                    })

                if not candidates:
                    cap.release()
                    cap = cv2.VideoCapture(str(vp))
                    ok, frame0 = cap.read()
                    if not ok or frame0 is None:
                        raise RuntimeError(f"未读取到有效画面帧: {vp.name}")
                    candidates.append({"frame_idx": 0, "time_sec": 0.0, "sharpness": 100.0, "dhash": 0})

                # Divide candidates into `target_n` temporal buckets and pick sharpest non-duplicate frame per bucket
                picked: list[dict[str, Any]] = []
                n_cand = len(candidates)
                for min_ham in (9, 5, 2, 0):
                    for b_i in range(target_n):
                        if len(picked) >= target_n:
                            break
                        s_i = int(round(b_i * n_cand / target_n))
                        e_i = max(s_i + 1, int(round((b_i + 1) * n_cand / target_n)))
                        bucket = sorted(candidates[s_i:e_i], key=lambda c: c["sharpness"], reverse=True)
                        for cand in bucket:
                            if any(p["frame_idx"] == cand["frame_idx"] for p in picked):
                                continue
                            if all(_hamming64(cand["dhash"], p["dhash"]) >= min_ham for p in picked):
                                picked.append(cand)
                                break
                    if len(picked) >= min(target_n, n_cand):
                        break

                picked.sort(key=lambda x: x["frame_idx"])

                vid_folder = root_out / _safe_folder_name(vp.stem)
                if vid_folder.exists():
                    vid_folder = root_out / f"{_safe_folder_name(vp.stem)}_{uuid.uuid4().hex[:4]}"
                vid_folder.mkdir(parents=True, exist_ok=True)

                vid_frames: list[dict[str, Any]] = []
                repaired_total = 0
                cap.release()
                cap = cv2.VideoCapture(str(vp))
                cur_out_f = 0
                eof_out = False
                for seq_i, pk in enumerate(picked, start=1):
                    target_f = max(0, int(pk["frame_idx"]))
                    while cur_out_f < target_f:
                        if not cap.grab():
                            eof_out = True
                            break
                        cur_out_f += 1
                    if eof_out:
                        break
                    ok, full_bgr = cap.read()
                    cur_out_f += 1
                    if not ok or full_bgr is None:
                        continue
                    if remove_watermark or remove_subtitles:
                        full_bgr, rep_n = _inpaint_watermark_and_subtitles(
                            full_bgr,
                            remove_watermark=remove_watermark,
                            remove_subtitles=remove_subtitles,
                        )
                        repaired_total += rep_n
                    else:
                        rep_n = 0

                    ts_lbl = _format_ts_label(float(pk["time_sec"]))
                    fname = f"{seq_i:02d}_{ts_lbl.replace(':', 'm')}s.jpg"
                    out_jpg = (vid_folder / fname).resolve()
                    n_bytes = _encode_jpeg_utf8(full_bgr, out_jpg, quality=95)
                    fh_out, fw_out = full_bgr.shape[:2]
                    f_rec = {
                        "id": f"vf_{uuid.uuid4().hex[:10]}",
                        "seq": seq_i,
                        "video_path": str(vp),
                        "video_name": vp.name,
                        "image_path": str(out_jpg),
                        "filename": fname,
                        "timestamp_sec": float(pk["time_sec"]),
                        "timestamp_label": f"{seq_i:02d} · {ts_lbl}",
                        "width": int(fw_out),
                        "height": int(fh_out),
                        "sharpness": round(float(pk["sharpness"]), 1),
                        "repaired_regions": int(rep_n),
                        "size_kb": round(n_bytes / 1024.0, 1),
                    }
                    vid_frames.append(f_rec)
                    all_frames.append(f_rec)
            finally:
                cap.release()

            videos_report.append({
                "video_path": str(vp),
                "video_name": vp.name,
                "duration": round(dur, 1),
                "folder": str(vid_folder),
                "frame_count": len(vid_frames),
                "repaired_regions": repaired_total,
                "frames": vid_frames,
            })
        except Exception as exc:
            failed.append({"video_path": str(vp), "video_name": vp.name, "error": str(exc)})

    if callable(progress_cb):
        progress_cb(100, f"抽图完成：{len(videos_report)} 条视频共提取 {len(all_frames)} 张高清不重样关键帧")

    return {
        "ok": len(all_frames) > 0 or len(failed) == 0,
        "video_count": len(videos_report),
        "total_frames": len(all_frames),
        "out_dir": str(root_out),
        "remove_watermark": bool(remove_watermark),
        "remove_subtitles": bool(remove_subtitles),
        "videos": videos_report,
        "frames": all_frames,
        "failed": failed,
        "elapsed_sec": round(time.time() - t0, 2),
    }
