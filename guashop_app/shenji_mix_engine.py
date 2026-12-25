"""Shenji Multi-Product Batch Video Mixer, Break-Even ROI Calculator, Box Watermark Remover & Qianchuan Material Inspector (`shenji_mix_engine.py`)."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import io
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image

from .config import ASPECTS, ASSETS, DATA, OUTPUTS, VIDEO_EXTS, Store, atomic_json, now_iso
from .media_engine import (
    CREATE_NO_WINDOW,
    SAFE_HDR_TONEMAP_PREFIX,
    SDR_COLOR_TAGS,
    cfr_sync_flags,
    extract_thumbnail,
    find_ffmpeg,
    managed_temp_workdir,
    probe_media,
    run_ffmpeg,
    strip_metadata_and_embed_cover,
    video_encode_args,
)
from .overlays import find_cjk_font
from .sticker_engine import render_video_with_stickers_and_face_shield

MIX_PROJECT_SCHEMA = "guashop-shenji-mix-recipe"
MIX_PROJECT_VERSION = 1

TRANSITION_POOLS: dict[str, tuple[str, ...]] = {
    "stable": ("fade", "wipeleft", "wiperight"),
    "balanced": (
        "fade", "wipeleft", "wiperight", "wipeup", "wipedown",
        "slideleft", "slideright", "fadeblack", "fadewhite",
        "smoothleft", "smoothright", "smoothup", "smoothdown",
    ),
    "enhanced": (
        "fade", "wipeleft", "wiperight", "wipeup", "wipedown",
        "slideleft", "slideright", "slideup", "slidedown",
        "fadeblack", "fadewhite", "radial", "smoothleft", "smoothright",
        "smoothup", "smoothdown", "circleopen", "circleclose", "dissolve",
    ),
}


# ==================== 1. Dual-Caliber Break-Even ROI Calculator ====================
def calculate_breakeven_roi(payload: dict[str, Any]) -> dict[str, Any]:
    """Calculate e-commerce ad break-even ROI under `normal` (`intercepted`/`returned`) or `conservative` (`resellable`/`full_loss`) caliber."""
    caliber = str(payload.get("caliber") or "normal").strip().lower()
    selling_price = float(payload.get("selling_price") or 0.0)
    product_cost = float(payload.get("product_cost") or 0.0)
    shipping_cost = max(0.0, float(payload.get("shipping_cost") or 0.0))
    shipping_insurance = max(0.0, float(payload.get("shipping_insurance") or 0.0))
    platform_rate = max(0.0, min(100.0, float(payload.get("platform_rate") or 0.0)))
    return_rate = max(0.0, min(99.9, float(payload.get("return_rate") or 0.0)))
    commission_rate = max(0.0, min(100.0, float(payload.get("commission_rate") or 0.0)))
    other_cost = max(0.0, float(payload.get("other_cost") or 0.0))
    refund_cost_mode = str(payload.get("refund_cost_mode") or "intercepted").strip().lower()
    return_loss_rate = max(0.0, min(100.0, float(payload.get("return_product_loss_rate", 100.0))))
    return_shipping_cost = max(0.0, float(payload.get("return_shipping_cost") or 0.0))
    return_product_mode = str(payload.get("return_product_cost_mode") or "resellable").strip().lower()

    if selling_price <= 0:
        raise ValueError("商品售价必须大于 0 元")
    if product_cost < 0:
        raise ValueError("产品成本不能为负数")

    keep_ratio = 1.0 - return_rate / 100.0
    ret_ratio = return_rate / 100.0

    if caliber == "conservative":
        expected_rev = selling_price * keep_ratio
        exp_prod_cost = product_cost * keep_ratio if return_product_mode == "resellable" else product_cost
        exp_ship_cost = shipping_cost + shipping_insurance
        exp_ret_prod_loss = 0.0 if return_product_mode == "resellable" else product_cost * ret_ratio
        exp_ret_ship = 0.0
        fixed_cost = exp_prod_cost + exp_ship_cost
        platform_fee = expected_rev * (platform_rate / 100.0)
        commission_fee = 0.0
        total_cost = fixed_cost + platform_fee
        max_promo = expected_rev - total_cost
        formula_text = (
            "保本 ROI = 商品售价 ÷ [（1 − 退货率）×（商品售价 ×（1 − 平台扣点）− 产品成本）− 产品运费 − 运费险]"
            if return_product_mode == "resellable"
            else "保本 ROI = 商品售价 ÷ [商品售价 ×（1 − 退货率）×（1 − 平台扣点）− 产品成本 − 产品运费 − 运费险]"
        )
    else:
        expected_rev = selling_price * keep_ratio
        exp_ret_prod_loss = product_cost * ret_ratio * (return_loss_rate / 100.0) if refund_cost_mode == "returned" else 0.0
        exp_prod_cost = product_cost * keep_ratio + exp_ret_prod_loss
        exp_ship_cost = (shipping_cost + shipping_insurance) * (1.0 if refund_cost_mode == "returned" else keep_ratio)
        exp_ret_ship = (return_shipping_cost * ret_ratio) if refund_cost_mode == "returned" else 0.0
        fixed_cost = exp_prod_cost + exp_ship_cost + exp_ret_ship + other_cost
        platform_fee = expected_rev * (platform_rate / 100.0)
        commission_fee = expected_rev * (commission_rate / 100.0)
        total_cost = fixed_cost + platform_fee + commission_fee
        max_promo = expected_rev - total_cost
        if refund_cost_mode == "intercepted":
            formula_text = "保本 ROI = 商品售价 ÷ [（1 − 退款率）×（商品售价 ×（1 − 平台扣点 − 达人佣金率）− 产品成本 − 产品运费 − 运费险）− 其他成本]"
        else:
            formula_text = "保本 ROI = 商品售价 ÷（预估未退款收入 − 折算产品成本 − 发货运费/险 − 额外退货费 − 平台扣点 − 达人佣金 − 其他成本）"

    margin_rate = (max_promo / selling_price) * 100.0
    breakeven_roi = math.ceil((selling_price / max_promo) * 100.0) / 100.0 if max_promo > 1e-6 else None

    return {
        "ok": True,
        "caliber": caliber,
        "profitable": breakeven_roi is not None,
        "break_even_roi": round(breakeven_roi, 2) if breakeven_roi is not None else None,
        "selling_price": round(selling_price, 2),
        "expected_revenue": round(expected_rev, 2),
        "expected_product_cost": round(exp_prod_cost, 2),
        "expected_shipping_cost": round(exp_ship_cost, 2),
        "expected_return_loss": round(exp_ret_prod_loss + exp_ret_ship, 2),
        "platform_fee": round(platform_fee, 2),
        "commission_fee": round(commission_fee, 2),
        "other_cost": round(other_cost, 2),
        "total_cost_before_promotion": round(total_cost, 2),
        "max_promotion_spend": round(max_promo, 2),
        "contribution_margin_rate": round(margin_rate, 2),
        "formula": formula_text,
    }


# ==================== 2. Qianchuan Local Material Health Inspector ====================
def _sample_video_sharpness_and_dhash(video_path: Path, sample_count: int = 6) -> tuple[float, int]:
    """Compute Laplacian variance sharpness score and composite 64-bit dHash across sampled frames."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return 0.0, 0
    sharp_vals: list[float] = []
    dhash_acc = 0
    try:
        total = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1))
        indices = [min(total - 1, int(round((i + 0.5) * total / sample_count))) for i in range(sample_count)]
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            small_g = cv2.resize(gray, (320, 320), interpolation=cv2.INTER_AREA)
            sharp_vals.append(float(cv2.Laplacian(small_g, cv2.CV_64F).var()))
            tiny = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
            diff = tiny[:, 1:] > tiny[:, :-1]
            bits = 0
            for bit in diff.flatten():
                bits = (bits << 1) | (1 if bit else 0)
            dhash_acc ^= bits
    finally:
        cap.release()
    mean_sharp = round(float(np.mean(sharp_vals)), 1) if sharp_vals else 0.0
    return mean_sharp, dhash_acc


def inspect_materials_health(paths: list[str]) -> dict[str, Any]:
    """Run local decode, Qianchuan ad spec check, black-frame / freeze / silence scan, and sharpness check on up to 20 videos."""
    candidates: list[Path] = []
    for raw in paths or []:
        if not raw:
            continue
        p = Path(str(raw)).expanduser()
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in VIDEO_EXTS:
                    candidates.append(child)
        elif p.is_file() and p.suffix.lower() in VIDEO_EXTS:
            candidates.append(p)

    unique_files: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        rp = str(p.resolve())
        if rp not in seen:
            seen.add(rp)
            unique_files.append(p.resolve())
        if len(unique_files) >= 20:
            break

    ffmpeg_bin = find_ffmpeg()
    from .uncut_fission_engine import UncutFissionEngine

    def _inspect_single_file(fp: Path) -> dict[str, Any]:
        issues: list[str] = []
        try:
            meta = probe_media(fp)
            w = int(meta.get("width") or 0)
            h = int(meta.get("height") or 0)
            dur = float(meta.get("duration") or 0.0)
            fps = float(meta.get("fps") or 0.0)
            has_audio = bool(meta.get("has_audio"))
            size_mb = round(fp.stat().st_size / (1024 * 1024), 2)

            if min(w, h) < 720:
                issues.append(f"分辨率偏低 ({w}×{h}，千川投流建议 1080×1920 且短边 ≥720p)")
            if abs((w / float(max(1, h))) - (9.0 / 16.0)) > 0.065:
                issues.append(f"非 9:16 千川标准竖屏画幅 ({w}×{h})")
            if dur < 4.0:
                issues.append(f"时长过短 ({dur:.1f}s，千川建议 ≥5s)")
            elif dur > 300.0:
                issues.append(f"时长超 5 分钟 ({dur:.1f}s)")
            if not has_audio:
                issues.append("缺少音轨 (无声素材千川拒审风险高)")

            black_box = UncutFissionEngine.detect_video_black_bars(fp, src_w=w, src_h=h)
            if black_box is not None:
                issues.append(f"画面四周带静态黑边 (有效区 {black_box[2]}×{black_box[3]})")

            # Fast 160p downscaled single-pass blackdetect + freezedetect + silencedetect (~6x faster, identical global luma/freeze detection)
            scan_dur = min(45.0, max(1.0, dur))
            af_args = ["-af", "silencedetect=n=-42dB:d=1.2"] if has_audio else ["-an"]
            cmd = [
                str(ffmpeg_bin),
                "-hide_banner",
                "-nostdin",
                "-t", f"{scan_dur:.2f}",
                "-i", str(fp),
                "-vf", "scale=160:-2:flags=fast_bilinear,blackdetect=d=0.25:pix_th=0.10,freezedetect=n=0.003:d=1.5",
                *af_args,
                "-f", "null",
                "-",
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=35,
                creationflags=CREATE_NO_WINDOW,
            )
            log_txt = (proc.stderr or "") + "\n" + (proc.stdout or "")
            black_hits = len(re.findall(r"black_start:", log_txt))
            freeze_hits = len(re.findall(r"lavfi\.freezedetect\.freeze_start", log_txt))
            silence_hits = len(re.findall(r"silence_start:", log_txt))

            if black_hits > 0:
                issues.append(f"检出 {black_hits} 处黑场片段")
            if freeze_hits > 0:
                issues.append(f"检出 {freeze_hits} 处画面定格 (>1.5s)")
            if silence_hits > 0 and has_audio:
                issues.append(f"检出 {silence_hits} 处长静音段 (>1.2s)")

            sharpness, _ = _sample_video_sharpness_and_dhash(fp, sample_count=5)
            if sharpness < 35.0:
                issues.append(f"画面清晰度偏糊 (锐度分 {sharpness})")

            qc_ok = len(issues) == 0
            non_auto_only = (not qc_ok) and all(("时长过短" in x or "清晰度偏糊" in x) for x in issues)
            return {
                "path": str(fp),
                "name": fp.name,
                "width": w,
                "height": h,
                "duration": round(dur, 2),
                "fps": round(fps, 1),
                "size_mb": size_mb,
                "has_audio": has_audio,
                "black_segments": black_hits,
                "black_bars_box": list(black_box) if black_box else None,
                "freeze_segments": freeze_hits,
                "silence_segments": silence_hits,
                "sharpness": sharpness,
                "qianchuan_ok": qc_ok,
                "fixable": (not qc_ok) and (not non_auto_only),
                "issues": issues,
                "status_text": "千川规格通过" if qc_ok else " · ".join(issues),
            }
        except Exception as exc:
            return {
                "path": str(fp),
                "name": fp.name,
                "qianchuan_ok": False,
                "fixable": False,
                "issues": [f"解码失败: {exc}"],
                "status_text": f"解码异常: {exc}",
            }

    if len(unique_files) <= 1:
        results = [_inspect_single_file(fp) for fp in unique_files]
    else:
        with ThreadPoolExecutor(max_workers=min(4, len(unique_files)), thread_name_prefix="qc-inspect") as pool:
            results = list(pool.map(_inspect_single_file, unique_files))

    passed_cnt = sum(1 for r in results if r.get("qianchuan_ok"))
    warn_cnt = len(results) - passed_cnt

    return {
        "ok": True,
        "total": len(results),
        "passed": passed_cnt,
        "warnings": warn_cnt,
        "items": results,
    }


def fix_materials_for_qianchuan(
    paths: list[str],
    *,
    fit_mode: str = "blur",
    output_dir: str = "",
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """One-click auto-repair non-compliant videos into Qianchuan `1080x1920 @ 30fps CFR` standard spec.

    Automatically trims leading/trailing black or frozen frames, crops permanent black borders, converts
    landscape/square/low-res clips to crisp `1080x1920` (Gaussian blur fill or full-bleed cover), injects
    compliant stereo audio floor when silent, embeds crisp non-black first-frame cover, and re-verifies QC.
    """
    from .uncut_fission_engine import UncutFissionEngine

    candidates: list[Path] = []
    for raw in paths or []:
        if not raw:
            continue
        p = Path(str(raw)).expanduser()
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in VIDEO_EXTS:
                    candidates.append(child.resolve())
        elif p.is_file() and p.suffix.lower() in VIDEO_EXTS:
            candidates.append(p.resolve())

    unique_files: list[Path] = []
    seen: set[str] = set()
    for p in candidates:
        rp = str(p)
        if rp not in seen:
            seen.add(rp)
            unique_files.append(p)
        if len(unique_files) >= 20:
            break

    if not unique_files:
        raise ValueError("请先选择至少 1 条需要修复的视频文件")

    clean_fit = "cover" if str(fit_mode or "blur").strip().lower() == "cover" else "blur"
    out_dir = Path(output_dir).expanduser().resolve() if str(output_dir or "").strip() else (OUTPUTS / "千川体检修复成片").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    total = len(unique_files)
    reserved_dsts: list[Path] = []
    taken_names: set[str] = set()
    for idx_r, src_r in enumerate(unique_files, start=1):
        safe_stem = re.sub(r'[\\/:*?"<>|]+', "_", src_r.stem)[:48] or f"video_{idx_r:02d}"
        dst_cand = out_dir / f"{safe_stem}_千川标准1080P.mp4"
        seq = 2
        while dst_cand.exists() or os.path.normcase(str(dst_cand)) in taken_names:
            dst_cand = out_dir / f"{safe_stem}_千川标准1080P_{seq}.mp4"
            seq += 1
        taken_names.add(os.path.normcase(str(dst_cand)))
        reserved_dsts.append(dst_cand)

    prog_lock = threading.Lock()
    done_fix = 0

    def _fix_single_item(job_pair: tuple[int, Path, Path]) -> dict[str, Any]:
        nonlocal done_fix
        idx, src, dst = job_pair
        meta = probe_media(src)
        raw_w = max(16, (int(meta.get("width") or 1080) // 2) * 2)
        raw_h = max(16, (int(meta.get("height") or 1920) // 2) * 2)
        raw_dur = max(0.2, float(meta.get("duration") or 5.0))
        has_audio = bool(meta.get("has_audio"))
        is_hdr = bool(meta.get("is_hdr"))

        cs, ce, sharp_score = _smart_clean_window_cached(src)
        trim_dur = min(299.0, max(0.5, round(ce - cs, 3)))
        black_box = UncutFissionEngine.detect_video_black_bars(src, src_w=raw_w, src_h=raw_h)

        hdr_prefix = SAFE_HDR_TONEMAP_PREFIX if is_hdr else ""
        fc_parts = UncutFissionEngine._build_qianchuan_canvas_expr(
            "[0:v]",
            "[vq]",
            hdr_prefix=hdr_prefix,
            raw_w=raw_w,
            raw_h=raw_h,
            canvas_w=1080,
            canvas_h=1920,
            target_fps_str="30",
            qianchuan_auto_fit=True,
            qianchuan_fit_mode=clean_fit,
            black_box=black_box,
            tag_suffix=f"fx{idx}",
        )
        extra_sharp = ",unsharp=5:5:0.52:5:5:0.0" if sharp_score < 42.0 else ""
        fc_parts.append(f"[vq]setsar=1{extra_sharp},format=yuv420p[vout]")

        in_args: list[str | Path] = ["-y"]
        if cs > 0.04 or (raw_dur - ce) > 0.08:
            in_args.extend(["-ss", f"{cs:.3f}", "-t", f"{trim_dur:.3f}"])
        in_args.extend(["-i", str(src)])

        bgm_cand = ASSETS / "music" / "温馨居家分享_02.mp3"
        has_long_silence = False
        if has_audio:
            try:
                sil_cmd: list[str] = [find_ffmpeg(), "-hide_banner"]
                if cs > 0.04 or (raw_dur - ce) > 0.08:
                    sil_cmd.extend(["-ss", f"{cs:.3f}", "-t", f"{trim_dur:.3f}"])
                sil_cmd.extend(["-i", str(src), "-vn", "-af", "silencedetect=n=-42dB:d=1.2", "-f", "null", "-"])
                sil_proc = subprocess.run(
                    sil_cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=20,
                    creationflags=CREATE_NO_WINDOW,
                )
                sil_log = (sil_proc.stderr or "") + "\n" + (sil_proc.stdout or "")
                has_long_silence = bool(re.search(r"silence_start:", sil_log))
            except Exception:
                has_long_silence = False

        if has_audio and not has_long_silence:
            fc_parts.append(
                "[0:a:0]aresample=44100,highpass=f=40,loudnorm=I=-16:TP=-1.5:LRA=11,"
                "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
            )
        elif has_audio and has_long_silence:
            if bgm_cand.is_file():
                in_args.extend(["-stream_loop", "-1", "-t", f"{trim_dur + 0.5:.3f}", "-i", str(bgm_cand)])
                fc_parts.append(
                    "[0:a:0]aresample=44100,highpass=f=40,loudnorm=I=-16:TP=-1.5:LRA=11,"
                    "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[avoice];"
                    f"[1:a:0]atrim=0:{trim_dur:.3f},asetpts=PTS-STARTPTS,aresample=44100,volume=0.14,"
                    "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[abgm_pad];"
                    f"anoisesrc=color=pink:r=44100:a=0.015:d={trim_dur:.3f},highpass=f=80,lowpass=f=1200,"
                    "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[afloor];"
                    "[avoice][abgm_pad][afloor]amix=inputs=3:duration=first:normalize=0,"
                    "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
                )
            else:
                fc_parts.append(
                    "[0:a:0]aresample=44100,highpass=f=40,loudnorm=I=-16:TP=-1.5:LRA=11,"
                    "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[avoice];"
                    f"anoisesrc=color=pink:r=44100:a=0.018:d={trim_dur:.3f},highpass=f=80,lowpass=f=1200,"
                    "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[afloor];"
                    "[avoice][afloor]amix=inputs=2:duration=first:normalize=0,"
                    "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
                )
        elif bgm_cand.is_file():
            in_args.extend(["-stream_loop", "-1", "-t", f"{trim_dur + 0.5:.3f}", "-i", str(bgm_cand)])
            fc_parts.append(
                f"[1:a:0]atrim=0:{trim_dur:.3f},asetpts=PTS-STARTPTS,aresample=44100,volume=0.26,"
                "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[abgm_fx];"
                f"anoisesrc=color=pink:r=44100:a=0.024:d={trim_dur:.3f},highpass=f=80,lowpass=f=1400,"
                "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[afloor_fx];"
                "[abgm_fx][afloor_fx]amix=inputs=2:duration=first:normalize=0,"
                "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
            )
        else:
            fc_parts.append(
                f"anoisesrc=color=pink:r=44100:a=0.025:d={trim_dur:.3f},highpass=f=80,lowpass=f=1400,"
                "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[aout]"
            )

        ff_exe = find_ffmpeg()
        cfr_toks = cfr_sync_flags(ff_exe)
        enc_candidates = [
            video_encode_args(prefer_gpu=True, executable=ff_exe),
            video_encode_args(prefer_gpu=False, executable=ff_exe),
        ]
        last_fx_exc: Exception | None = None
        for cur_enc in enc_candidates:
            try:
                run_ffmpeg(
                    [
                        *in_args,
                        "-filter_complex", ";".join(fc_parts),
                        "-map", "[vout]",
                        "-map", "[aout]",
                        *cur_enc,
                        "-r", "30",
                        *cfr_toks,
                        "-maxrate", "4200k",
                        "-bufsize", "8400k",
                        *SDR_COLOR_TAGS,
                        "-c:a", "aac",
                        "-b:a", "160k" if has_audio else "128k",
                        "-ar", "44100",
                        "-shortest",
                        str(dst),
                    ],
                    timeout=360.0,
                    executable=ff_exe,
                )
                last_fx_exc = None
                break
            except Exception as fx_exc:
                last_fx_exc = fx_exc
                dst.unlink(missing_ok=True)
        if last_fx_exc is not None:
            raise last_fx_exc

        # Embed crisp non-black first-frame cover & single-pass faststart mux
        cov_tmp = dst.with_name(f".{dst.stem}.{idx}.cov.jpg")
        try:
            extract_thumbnail(dst, cov_tmp, at_sec=min(0.8, trim_dur * 0.2))
            if cov_tmp.is_file():
                strip_metadata_and_embed_cover(dst, cov_tmp)
        finally:
            cov_tmp.unlink(missing_ok=True)

        out_meta = probe_media(dst)
        with prog_lock:
            done_fix += 1
            cur_done_f = done_fix
        if progress_cb:
            progress_cb(
                int(round((cur_done_f / max(1, total)) * 86)) + 6,
                f"已完成千川 1080×1920 标准规格修复 ({cur_done_f}/{total})：{src.name}",
            )
        return {
            "source_path": str(src),
            "output_path": str(dst),
            "name": dst.name,
            "width": int(out_meta.get("width") or 1080),
            "height": int(out_meta.get("height") or 1920),
            "duration": round(float(out_meta.get("duration") or trim_dur), 2),
            "has_audio": bool(out_meta.get("has_audio", True)),
            "trimmed_head_sec": round(cs, 2),
            "black_bars_cropped": bool(black_box is not None),
            "audio_injected": not has_audio,
        }

    if progress_cb:
        progress_cb(6, f"正在并发修复 {total} 条素材为千川 1080×1920 标准规格...")
    job_pairs = [(i, s, d) for i, (s, d) in enumerate(zip(unique_files, reserved_dsts), start=1)]
    if total <= 1:
        fixed_outputs = [_fix_single_item(jp) for jp in job_pairs]
    else:
        with ThreadPoolExecutor(max_workers=min(3, total), thread_name_prefix="qc-autofix") as pool:
            fixed_outputs = list(pool.map(_fix_single_item, job_pairs))
    fixed_paths = [o["output_path"] for o in fixed_outputs]

    if progress_cb:
        progress_cb(96, "正在对修复后的千川 1080P 成片做复检核验...")
    post_qc = inspect_materials_health(fixed_paths)
    if progress_cb:
        progress_cb(100, f"一键修复完成！共导出 {len(fixed_outputs)} 条 1080×1920 千川过审素材")

    return {
        "ok": True,
        "output_dir": str(out_dir),
        "count": len(fixed_outputs),
        "outputs": fixed_outputs,
        "output_paths": fixed_paths,
        "post_qc_report": post_qc,
    }


# ==================== 3. Visual Multi-Box Watermark / Subtitle Remover ====================
def extract_watermark_preview_frame(video_path: str | Path, time_sec: float = 1.0) -> dict[str, Any]:
    """Extract a JPEG data-URL preview frame + dimensions so UI can render interactive drag-boxes."""
    fp = Path(video_path).resolve()
    if not fp.is_file():
        raise ValueError(f"视频文件不存在: {video_path}")
    meta = probe_media(fp)
    w = int(meta.get("width") or 1080)
    h = int(meta.get("height") or 1920)
    dur = float(meta.get("duration") or 5.0)
    t_pick = max(0.0, min(max(0.0, dur - 0.1), float(time_sec)))

    cap = cv2.VideoCapture(str(fp))
    if not cap.isOpened():
        raise RuntimeError("无法读取视频预览帧")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(round(t_pick * fps))))
        ok, bgr = cap.read()
        if not ok or bgr is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, bgr = cap.read()
        if not ok or bgr is None:
            raise RuntimeError("解码视频帧失败")
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        im = Image.fromarray(rgb)
        im.thumbnail((720, 1280), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=86)
        data_url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    finally:
        cap.release()

    return {
        "ok": True,
        "path": str(fp),
        "name": fp.name,
        "width": w,
        "height": h,
        "duration": round(dur, 2),
        "time_sec": round(t_pick, 2),
        "preview_data_url": data_url,
    }


def remove_box_watermarks_batch(
    payload: dict[str, Any],
    *,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Remove 1–6 user-drawn normalized watermark boxes (`x, y, w, h` in `0..1`) across 1–20 videos."""
    raw_paths = payload.get("video_paths") or []
    boxes = payload.get("boxes") or []
    out_dir_raw = str(payload.get("output_dir") or "").strip()
    out_dir = Path(out_dir_raw).expanduser().resolve() if out_dir_raw else (OUTPUTS / "去水印成片").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    videos = [Path(str(p)).resolve() for p in raw_paths if str(p).strip() and Path(str(p)).is_file()][:20]
    if not videos:
        raise ValueError("请先选择至少 1 条需要去水印的视频")
    if not boxes:
        raise ValueError("请先在预览画面上按住鼠标框选至少 1 个水印或字幕区域")

    total = len(videos)
    wm_dsts: list[Path] = []
    wm_taken: set[str] = set()
    for src_w in videos:
        dst_w = out_dir / f"{src_w.stem}_去水印.mp4"
        seq = 2
        while dst_w.exists() or os.path.normcase(str(dst_w)) in wm_taken:
            dst_w = out_dir / f"{src_w.stem}_去水印_{seq:02d}.mp4"
            seq += 1
        wm_taken.add(os.path.normcase(str(dst_w)))
        wm_dsts.append(dst_w)

    wm_lock = threading.Lock()
    wm_done = 0

    def _wm_single_item(pair: tuple[int, Path, Path]) -> dict[str, Any]:
        nonlocal wm_done
        idx, src, dst = pair
        meta = probe_media(src)
        vw = max(16, int(meta.get("width") or 1080))
        vh = max(16, int(meta.get("height") or 1920))
        has_audio = bool(meta.get("has_audio"))

        delogo_filters: list[str] = []
        for b in boxes[:6]:
            rx = max(0.0, min(0.99, float(b.get("x", 0.0))))
            ry = max(0.0, min(0.99, float(b.get("y", 0.0))))
            rw = max(0.015, min(1.0, float(b.get("w", 0.15))))
            rh = max(0.015, min(0.96, float(b.get("h", 0.08))))

            pw = max(8, min(vw - 4, int(round(rw * vw))))
            ph = max(8, min(vh - 4, int(round(rh * vh))))
            px = max(2, min(vw - pw - 2, int(round(rx * vw))))
            py = max(2, min(vh - ph - 2, int(round(ry * vh))))
            delogo_filters.append(f"delogo=x={px}:y={py}:w={pw}:h={ph}:show=0")

        vf_chain = ",".join(delogo_filters) + ",format=yuv420p"
        cmd: list[str | Path] = ["-y", "-i", str(src), "-vf", vf_chain, "-map", "0:v:0"]
        if has_audio:
            cmd.extend(["-map", "0:a:0", "-c:a", "copy"])
        else:
            cmd.append("-an")
        cmd.extend([*video_encode_args(prefer_gpu=True), *SDR_COLOR_TAGS, str(dst)])
        run_ffmpeg(cmd, timeout=600.0)

        dur_src = max(0.5, float(meta.get("duration") or 3.0))
        cov_tmp = dst.with_name(f".{dst.stem}.{idx}.cov.jpg")
        try:
            extract_thumbnail(dst, cov_tmp, at_sec=min(0.8, dur_src * 0.2))
            if cov_tmp.is_file():
                strip_metadata_and_embed_cover(dst, cov_tmp)
        finally:
            cov_tmp.unlink(missing_ok=True)

        with wm_lock:
            wm_done += 1
            cur_wm = wm_done
        if progress_cb:
            progress_cb(int(round((cur_wm / max(1, total)) * 90)) + 5, f"已完成智能去水印 ({cur_wm}/{total}): {src.name}")
        return {
            "source": str(src),
            "output_path": str(dst),
            "name": dst.name,
            "boxes_applied": len(delogo_filters),
        }

    if progress_cb:
        progress_cb(5, f"正在并发擦除 {total} 条视频水印区域...")
    wm_pairs = [(i, s, d) for i, (s, d) in enumerate(zip(videos, wm_dsts), start=1)]
    if total <= 1:
        outputs = [_wm_single_item(p) for p in wm_pairs]
    else:
        with ThreadPoolExecutor(max_workers=min(3, total), thread_name_prefix="wm-remove") as pool:
            outputs = list(pool.map(_wm_single_item, wm_pairs))

    if progress_cb:
        progress_cb(100, f"框选去水印完成！共导出 {len(outputs)} 条干净视频")
    return {
        "ok": True,
        "output_dir": str(out_dir),
        "count": len(outputs),
        "outputs": outputs,
    }


# ==================== 4. Shenji Multi-Product Batch Video Mixer ====================
_SMART_TRIM_CACHE_LOCK = None


def _smart_clean_window_cached(video_path: Path, store: Store | None = None) -> tuple[float, float, float]:
    """Content-addressed local smart trim: skips leading/trailing black or ultra-blurry transition frames."""
    meta = probe_media(video_path)
    dur = max(0.2, float(meta.get("duration") or 0.0))
    if dur <= 1.2:
        return 0.0, dur, 80.0

    st = video_path.stat()
    cache_key = hashlib.sha256(f"{video_path.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()[:24]
    cache_dir = DATA / "shenji_smart_trim_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_fp = cache_dir / f"{cache_key}.json"
    if cache_fp.is_file():
        try:
            rec = json.loads(cache_fp.read_text(encoding="utf-8"))
            return float(rec["start"]), float(rec["end"]), float(rec.get("sharpness", 80.0))
        except Exception:
            pass

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return 0.0, dur, 60.0

    clean_start = 0.0
    clean_end = dur
    sharp_list: list[float] = []
    try:
        fps = max(12.0, float(cap.get(cv2.CAP_PROP_FPS) or 25.0))
        total_f = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or int(dur * fps)))
        # Probe first 1.2s and last 1.2s at 0.15s steps
        head_steps = [min(total_f - 1, int(round(t * fps))) for t in (0.05, 0.20, 0.35, 0.50, 0.70, 0.90) if t < dur * 0.4]
        for f_idx in head_steps:
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            gray = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (160, 160))
            luma = float(np.mean(gray))
            sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if luma > 16.0 and sharp > 18.0:
                clean_start = round(f_idx / fps, 3)
                sharp_list.append(sharp)
                break

        tail_steps = [max(0, int(round((dur - t) * fps))) for t in (0.08, 0.25, 0.45, 0.65, 0.85) if t < dur * 0.4]
        for f_idx in tail_steps:
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            gray = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (160, 160))
            luma = float(np.mean(gray))
            sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if luma > 16.0 and sharp > 18.0:
                clean_end = round(max(clean_start + 0.6, f_idx / fps), 3)
                sharp_list.append(sharp)
                break
    finally:
        cap.release()

    if clean_end - clean_start < 0.8:
        clean_start, clean_end = 0.0, dur
    avg_sharp = round(float(np.mean(sharp_list)) if sharp_list else 80.0, 1)
    try:
        atomic_json(cache_fp, {"start": clean_start, "end": clean_end, "sharpness": avg_sharp})
    except Exception:
        pass
    return clean_start, clean_end, avg_sharp


def _render_normalized_segment(
    src_path: Path,
    dst_path: Path,
    *,
    is_image: bool,
    start_sec: float,
    seg_dur: float,
    target_w: int,
    target_h: int,
    fit_mode: str = "blur",        # "blur" (完整画面+模糊背景) | "cover" (居中铺满裁切)
    motion_preset: str = "ken_burns",
    intensity: str = "balanced",
    rng: random.Random,
) -> None:
    """Render either a video clip or a product real-shot image into an exact `target_w x target_h @ 30fps` SDR MP4 segment."""
    fps = 30
    frames = max(15, int(round(seg_dur * fps)))

    if is_image:
        # Smooth Ken Burns / slow push-in product real-shot clip with silent stereo track
        sw = int(round(target_w * 1.18 / 2.0) * 2)
        sh = int(round(target_h * 1.18 / 2.0) * 2)
        zoom_expr = (
            f"1.0+0.10*(on/{frames})"
            if motion_preset != "zoom_out"
            else f"1.10-0.09*(on/{frames})"
        )
        if fit_mode == "blur":
            vf = (
                f"[0:v]split=2[bg][fg];"
                f"[bg]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},boxblur=24:4[bgb];"
                f"[fg]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,scale={sw}:{sh},"
                f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s={target_w}x{target_h}:fps={fps},format=yuv420p[vout]"
            )
        else:
            vf = (
                f"[0:v]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},"
                f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s={target_w}x{target_h}:fps={fps},format=yuv420p[vout]"
            )
        cmd: list[str | Path] = [
            "-y",
            "-loop", "1",
            "-t", f"{seg_dur:.3f}",
            "-i", str(src_path),
            "-f", "lavfi",
            "-t", f"{seg_dur:.3f}",
            "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-filter_complex", vf,
            "-map", "[vout]",
            "-map", "1:a:0",
            *video_encode_args(prefer_gpu=True),
            *SDR_COLOR_TAGS,
            "-c:a", "aac",
            "-b:a", "128k",
            "-shortest",
            str(dst_path),
        ]
        run_ffmpeg(cmd, timeout=180.0)
        return

    meta = probe_media(src_path)
    has_audio = bool(meta.get("has_audio"))
    # Subtle color/zoom perturbation when intensity == "enhanced"
    eq_tail = ""
    if intensity == "enhanced":
        sat = round(1.0 + rng.uniform(-0.04, 0.06), 3)
        cont = round(1.0 + rng.uniform(-0.03, 0.05), 3)
        eq_tail = f",eq=saturation={sat}:contrast={cont}"

    if fit_mode == "blur":
        sw_src = int(meta.get("width") or target_w)
        sh_src = int(meta.get("height") or target_h)
        same_ratio = abs((sw_src / max(1, sh_src)) - (target_w / max(1, target_h))) < 0.06
        if same_ratio:
            vf_core = (
                f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},fps={fps}{eq_tail},format=yuv420p[vout]"
            )
        else:
            vf_core = (
                f"[0:v]fps={fps},split=2[bg][fg];"
                f"[bg]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},boxblur=26:4[bgb];"
                f"[fg]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2{eq_tail},format=yuv420p[vout]"
            )
    else:
        vf_core = (
            f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},fps={fps}{eq_tail},format=yuv420p[vout]"
        )

    if has_audio:
        cmd = [
            "-y",
            "-ss", f"{max(0.0, start_sec):.3f}",
            "-t", f"{seg_dur:.3f}",
            "-i", str(src_path),
            "-filter_complex", f"{vf_core};[0:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[aout]",
            "-map", "[vout]",
            "-map", "[aout]",
            *video_encode_args(prefer_gpu=True),
            *SDR_COLOR_TAGS,
            "-c:a", "aac",
            "-b:a", "160k",
            "-shortest",
            str(dst_path),
        ]
    else:
        cmd = [
            "-y",
            "-ss", f"{max(0.0, start_sec):.3f}",
            "-t", f"{seg_dur:.3f}",
            "-i", str(src_path),
            "-f", "lavfi",
            "-t", f"{seg_dur:.3f}",
            "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-filter_complex", vf_core,
            "-map", "[vout]",
            "-map", "1:a:0",
            *video_encode_args(prefer_gpu=True),
            *SDR_COLOR_TAGS,
            "-c:a", "aac",
            "-b:a", "128k",
            "-shortest",
            str(dst_path),
        ]
    run_ffmpeg(cmd, timeout=240.0)


def save_shenji_mix_project(project_data: dict[str, Any], target_path: str = "") -> dict[str, Any]:
    """Save multi-product mix project configuration to `.json` for 1-click reload."""
    proj_dir = DATA / "shenji_projects"
    proj_dir.mkdir(parents=True, exist_ok=True)
    name = str(project_data.get("project_name") or "神机多商品混剪工程").strip()
    safe_name = re.sub(r'[\\/:*?"<>|]+', "_", name)[:36] or "mix_project"
    dst = Path(target_path).expanduser().resolve() if target_path else (proj_dir / f"{safe_name}.json").resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema": MIX_PROJECT_SCHEMA,
        "version": MIX_PROJECT_VERSION,
        "saved_at": now_iso(),
        "project_name": name,
        "tasks": project_data.get("tasks") or [],
        "global_options": project_data.get("global_options") or {},
    }
    atomic_json(dst, doc)
    return {"ok": True, "path": str(dst), "project_name": name}


def load_shenji_mix_project(file_path: str) -> dict[str, Any]:
    """Load saved `.json` mix project and report any missing source paths."""
    fp = Path(str(file_path or "")).expanduser().resolve()
    if not fp.is_file():
        raise ValueError(f"工程文件不存在: {file_path}")
    doc = json.loads(fp.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != MIX_PROJECT_SCHEMA:
        raise ValueError("不是有效的神机多商品混剪工程文件 (.json)")

    missing: list[str] = []
    for task in doc.get("tasks") or []:
        for key in ("video_paths", "product_images"):
            for p in task.get(key) or []:
                if p and not Path(str(p)).is_file():
                    missing.append(str(p))
        for single_k in ("golden_intro_path", "bgm_path"):
            sp = str(task.get(single_k) or "").strip()
            if sp and not Path(sp).is_file():
                missing.append(sp)

    return {
        "ok": True,
        "path": str(fp),
        "project": doc,
        "missing_files": missing,
    }


def run_shenji_multi_product_mix(
    payload: dict[str, Any],
    *,
    store: Store | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Execute 1–20 product remix tasks with golden intro, product real-shot Ken Burns tail/overlay,
    local smart black-frame trimming, smart-corner ambient stickers, local face-tracking cartoon avatar shield,
    floating watermark, BGM voice ducking, EBU R128 loudness polish, and post-render dHash/QC inspection."""
    tasks = payload.get("tasks") or []
    if not tasks and (payload.get("video_paths") or payload.get("product_images")):
        tasks = [payload]
    if not tasks:
        raise ValueError("请先添加至少 1 个商品混剪任务及视频/商品图片素材")

    tasks = tasks[:20]
    base_out_raw = str(payload.get("output_dir") or "").strip()
    base_out_dir = Path(base_out_raw).expanduser().resolve() if base_out_raw else (OUTPUTS / "多商品混剪成片").resolve()
    base_out_dir.mkdir(parents=True, exist_ok=True)

    all_outputs: list[dict[str, Any]] = []
    total_planned = sum(max(1, min(50, int(t.get("count") or 1))) for t in tasks)
    done_so_far = 0
    t_boot = time.monotonic()

    for t_idx, task in enumerate(tasks, start=1):
        if is_cancelled and is_cancelled():
            break

        prod_name = re.sub(r'[\\/:*?"<>|]+', "_", str(task.get("product_name") or f"商品{t_idx}").strip()) or f"商品{t_idx}"
        raw_vids = task.get("video_paths") or []
        videos: list[Path] = []
        for rv in raw_vids:
            p = Path(str(rv)).expanduser()
            if p.is_dir():
                for child in sorted(p.rglob("*")):
                    if child.is_file() and child.suffix.lower() in VIDEO_EXTS:
                        videos.append(child.resolve())
            elif p.is_file() and p.suffix.lower() in VIDEO_EXTS:
                videos.append(p.resolve())
        videos = videos[:20]

        prod_imgs = [
            Path(str(ip)).expanduser().resolve()
            for ip in (task.get("product_images") or [])
            if str(ip).strip() and Path(str(ip)).expanduser().is_file()
        ][:5]

        if len(videos) < 2 and not (len(videos) == 1 and len(prod_imgs) >= 2) and len(prod_imgs) < 2:
            raise ValueError(f"任务「{prod_name}」素材不足：请选择 2–20 个视频，或 1 个视频搭配 2–5 张商品实拍图")

        count = max(1, min(50, int(task.get("count") or 3)))
        aspect_key = str(task.get("aspect") or "9:16").strip()
        if aspect_key == "auto" and videos:
            m0 = probe_media(videos[0])
            aspect_key = "16:9" if int(m0.get("width") or 1080) > int(m0.get("height") or 1920) else "9:16"
        target_w, target_h = ASPECTS.get(aspect_key, (1080, 1920))
        fit_mode = str(task.get("fit_mode") or "blur").strip()
        order_mode = str(task.get("order") or "shuffle").strip()
        duration_mode = str(task.get("duration_mode") or "custom").strip()  # custom | fixed_clip | full
        target_dur = max(4.0, min(300.0, float(task.get("target_duration_sec") or 25.0)))
        fixed_clip_sec = max(1.2, min(60.0, float(task.get("fixed_clip_sec") or 3.5)))
        intensity = str(task.get("intensity") or "balanced").strip()
        local_smart = bool(task.get("local_smart_selection", True))
        prod_img_mode = str(task.get("product_image_mode") or "tail").strip()  # tail | overlay | mixed

        golden_intro_raw = str(task.get("golden_intro_path") or "").strip()
        golden_intro = Path(golden_intro_raw).expanduser().resolve() if golden_intro_raw and Path(golden_intro_raw).expanduser().is_file() else None
        golden_intro_max_sec = max(0.5, min(30.0, float(task.get("golden_intro_sec") or 4.0)))

        bgm_raw = str(task.get("bgm_path") or "").strip()
        bgm_path = Path(bgm_raw).expanduser().resolve() if bgm_raw and Path(bgm_raw).expanduser().is_file() else None
        bgm_vol = max(0.0, min(1.5, float(task.get("bgm_volume", 0.25))))
        bgm_skip = max(0.0, float(task.get("bgm_skip_intro_sec") or 0.0))
        bgm_duck = bool(task.get("bgm_ducking", True))
        loudnorm_on = bool(task.get("loudnorm_enabled", True))
        write_cover = bool(task.get("write_cover", True))

        wm_text = str(task.get("watermark_text") or "").strip()[:16]
        wm_opacity = max(0.08, min(0.95, float(task.get("watermark_opacity", 0.30))))
        wm_size = max(18, min(72, int(task.get("watermark_size") or 30)))

        ambient_on = bool(task.get("ambient_sticker_enabled", False))
        ambient_freq = str(task.get("ambient_frequency") or "advanced")
        ambient_cnt = max(1, min(8, int(task.get("ambient_count") or 3)))
        ambient_pick = str(task.get("ambient_pick_mode") or "smart")
        ambient_place = str(task.get("ambient_place_mode") or "smart")
        ambient_ids = task.get("ambient_selected_ids") or None

        face_on = bool(task.get("face_shield_enabled", False))
        face_style = str(task.get("face_shield_style") or "avatar")
        face_av_id = str(task.get("face_avatar_id") or "av_shorthair_cat")
        face_cov = str(task.get("face_shield_coverage") or "full")

        base_seed = int(task.get("seed") or random.randint(100000, 99999999))
        task_out_dir = (base_out_dir / prod_name) if len(tasks) > 1 else base_out_dir
        task_out_dir.mkdir(parents=True, exist_ok=True)

        # Pre-analyze clean windows once per source video (reusing SHA256 disk cache!)
        clip_Windows: list[dict[str, Any]] = []
        for vp in videos:
            if local_smart:
                cs, ce, sharp = _smart_clean_window_cached(vp, store=store)
            else:
                m = probe_media(vp)
                cs, ce, sharp = 0.0, max(0.5, float(m.get("duration") or 5.0)), 80.0
            clip_Windows.append({
                "path": vp,
                "clean_start": cs,
                "clean_end": ce,
                "avail_dur": max(0.5, ce - cs),
                "sharpness": sharp,
            })

        produced_hashes: list[int] = []

        for v_idx in range(1, count + 1):
            if is_cancelled and is_cancelled():
                break

            variant_seed = (base_seed ^ (v_idx * 0x9E3779B9)) & 0xFFFFFFFF
            rng = random.Random(variant_seed)
            pct_base = int(round((done_so_far / max(1, total_planned)) * 90)) + 4
            if progress_cb:
                progress_cb(pct_base, f"[{prod_name}] 正在编排第 {v_idx}/{count} 条混剪时间线与去黑帧选材...")

            ordered_pool = list(clip_Windows)
            if order_mode == "shuffle" and len(ordered_pool) > 1:
                rng.shuffle(ordered_pool)

            tail_imgs = list(prod_imgs) if prod_img_mode in ("tail", "mixed") else []
            overlay_imgs = list(prod_imgs) if prod_img_mode == "overlay" else (prod_imgs[:-1] if prod_img_mode == "mixed" and len(prod_imgs) > 1 else [])
            if prod_img_mode == "mixed" and tail_imgs:
                tail_imgs = tail_imgs[-1:]

            tail_img_dur = 1.8
            reserved_tail = len(tail_imgs) * tail_img_dur
            reserved_intro = 0.0
            intro_spec: dict[str, Any] | None = None
            if golden_intro is not None:
                imeta = probe_media(golden_intro)
                idur = min(golden_intro_max_sec, max(0.5, float(imeta.get("duration") or golden_intro_max_sec)))
                if duration_mode == "custom":
                    idur = min(idur, max(1.0, target_dur * 0.45))
                reserved_intro = idur
                intro_spec = {"path": golden_intro, "is_image": False, "start": 0.0, "dur": idur}

            selected_Timeline: list[dict[str, Any]] = []
            if intro_spec:
                selected_Timeline.append(intro_spec)

            rem_budget = max(2.0, target_dur - reserved_intro - reserved_tail)
            acc_body = 0.0
            for cw in ordered_pool:
                avail = float(cw["avail_dur"])
                if duration_mode == "full":
                    take = avail
                    st_off = float(cw["clean_start"])
                elif duration_mode == "fixed_clip":
                    take = min(avail, fixed_clip_sec)
                    max_jitter = max(0.0, avail - take)
                    st_off = float(cw["clean_start"]) + (rng.uniform(0.0, max_jitter) if max_jitter > 0.1 else 0.0)
                else:
                    if acc_body >= rem_budget and len(selected_Timeline) >= 2:
                        break
                    ideal_seg = max(1.8, min(5.5, rem_budget / max(1, min(5, len(ordered_pool)))))
                    take = min(avail, ideal_seg, max(1.4, rem_budget - acc_body + 0.35))
                    max_jitter = max(0.0, avail - take)
                    st_off = float(cw["clean_start"]) + (rng.uniform(0.0, max_jitter) if max_jitter > 0.1 else 0.0)
                selected_Timeline.append({
                    "path": cw["path"],
                    "is_image": False,
                    "start": round(st_off, 3),
                    "dur": round(take, 3),
                })
                acc_body += take
                if len(selected_Timeline) >= 12:
                    break

            for idx_img, img_p in enumerate(tail_imgs):
                selected_Timeline.append({
                    "path": img_p,
                    "is_image": True,
                    "start": 0.0,
                    "dur": tail_img_dur,
                    "motion": "zoom_in" if idx_img % 2 == 0 else "zoom_out",
                })

            with managed_temp_workdir(f"shenji_mix_{t_idx}_{v_idx}") as work:
                seg_files: list[Path] = []
                seg_durs: list[float] = []
                for s_i, seg in enumerate(selected_Timeline):
                    seg_out = work / f"seg_{s_i:02d}.mp4"
                    _render_normalized_segment(
                        seg["path"],
                        seg_out,
                        is_image=bool(seg.get("is_image")),
                        start_sec=float(seg["start"]),
                        seg_dur=float(seg["dur"]),
                        target_w=target_w,
                        target_h=target_h,
                        fit_mode=fit_mode,
                        motion_preset=str(seg.get("motion") or "zoom_in"),
                        intensity=intensity,
                        rng=rng,
                    )
                    seg_files.append(seg_out)
                    seg_durs.append(float(seg["dur"]))

                joined_mp4 = work / "joined_raw.mp4"
                if len(seg_files) == 1:
                    shutil.copy2(seg_files[0], joined_mp4)
                else:
                    # Smooth xfade transitions across normalized 30fps SDR segments
                    tr_pool = TRANSITION_POOLS.get(intensity, TRANSITION_POOLS["balanced"])
                    tr_dur = 0.25 if intensity == "stable" else 0.30
                    can_xfade = len(seg_files) <= 8 and all(d > tr_dur * 2.4 for d in seg_durs)
                    if can_xfade:
                        in_args: list[str | Path] = ["-y"]
                        for sf in seg_files:
                            in_args.extend(["-i", str(sf)])
                        vf_parts: list[str] = []
                        af_parts: list[str] = []
                        cur_v = "0:v"
                        cur_a = "0:a"
                        offset = seg_durs[0] - tr_dur
                        last_tr = ""
                        for i in range(1, len(seg_files)):
                            choices = [t for t in tr_pool if t != last_tr] or list(tr_pool)
                            tr_name = rng.choice(choices)
                            last_tr = tr_name
                            nxt_v = f"vx{i}"
                            nxt_a = f"ax{i}"
                            vf_parts.append(
                                f"[{cur_v}][{i}:v]xfade=transition={tr_name}:duration={tr_dur:.2f}:offset={max(0.1, offset):.3f}[{nxt_v}]"
                            )
                            af_parts.append(f"[{cur_a}][{i}:a]acrossfade=d={tr_dur:.2f}[{nxt_a}]")
                            cur_v = nxt_v
                            cur_a = nxt_a
                            if i < len(seg_files) - 1:
                                offset += seg_durs[i] - tr_dur
                        fc = ";".join([*vf_parts, *af_parts, f"[{cur_v}]format=yuv420p[vfinal]"])
                        run_ffmpeg([
                            *in_args,
                            "-filter_complex", fc,
                            "-map", "[vfinal]",
                            "-map", f"[{cur_a}]",
                            *video_encode_args(prefer_gpu=True),
                            *SDR_COLOR_TAGS,
                            "-c:a", "aac",
                            "-b:a", "160k",
                            str(joined_mp4),
                        ], timeout=360.0)
                    else:
                        concat_txt = work / "concat.txt"
                        concat_txt.write_text(
                            "\n".join(f"file '{sf.as_posix()}'" for sf in seg_files),
                            encoding="utf-8",
                        )
                        run_ffmpeg([
                            "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                            "-c", "copy", str(joined_mp4),
                        ], timeout=180.0)

                current_mp4 = joined_mp4

                # Optional corner product image cards + floating anti-theft watermark + BGM ducking + loudnorm
                needs_post_av = bool(overlay_imgs or wm_text or bgm_path or loudnorm_on)
                if needs_post_av:
                    post_mp4 = work / "post_av.mp4"
                    j_meta = probe_media(current_mp4)
                    j_dur = max(1.0, float(j_meta.get("duration") or sum(seg_durs)))

                    in_args = ["-y", "-i", str(current_mp4)]
                    fc_parts: list[str] = []
                    v_lbl = "0:v"
                    next_input_idx = 1

                    if overlay_imgs:
                        card_w = max(120, (int(round(target_w * 0.26)) // 2) * 2)
                        span = max(1.6, min(3.0, (j_dur - 0.8) / max(1, len(overlay_imgs))))
                        for oi, oimg in enumerate(overlay_imgs):
                            in_args.extend(["-i", str(oimg)])
                            st_t = round(0.5 + oi * span, 2)
                            ed_t = round(min(j_dur - 0.15, st_t + span * 0.82), 2)
                            ov_lbl = f"pcard{oi}"
                            nxt_lbl = f"vp{oi}"
                            fc_parts.append(f"[{next_input_idx}:v]scale={card_w}:-2[ {ov_lbl} ]".replace(" ", ""))
                            pos_x = int(round(target_w * 0.04)) if oi % 2 == 1 else f"W-w-{int(round(target_w * 0.04))}"
                            pos_y = int(round(target_h * 0.14))
                            fc_parts.append(
                                f"[{v_lbl}][{ov_lbl}]overlay=x={pos_x}:y={pos_y}:enable='between(t,{st_t},{ed_t})'[{nxt_lbl}]"
                            )
                            v_lbl = nxt_lbl
                            next_input_idx += 1

                    if wm_text:
                        font_esc = find_cjk_font(bold=True)
                        safe_wm = (
                            wm_text.replace("\\", "")
                            .replace(":", "：")
                            .replace("'", "")
                            .replace("%", "％")
                        )
                        fc_parts.append(
                            f"[{v_lbl}]drawtext=fontfile='{font_esc}':text='{safe_wm}':"
                            f"fontsize={wm_size}:fontcolor=white@{wm_opacity:.2f}:shadowcolor=black@0.35:shadowx=2:shadowy=2:"
                            f"x='(w-text_w)*(0.12+0.76*abs(sin(t*0.23+{v_idx})))':"
                            f"y='(h-text_h)*(0.14+0.68*abs(cos(t*0.19+{v_idx})))'[vwm]"
                        )
                        v_lbl = "vwm"

                    fc_parts.append(f"[{v_lbl}]format=yuv420p[vout]")

                    a_lbl = "0:a"
                    if bgm_path is not None:
                        in_args.extend(["-stream_loop", "-1", "-ss", f"{bgm_skip:.2f}", "-i", str(bgm_path)])
                        bgm_idx = next_input_idx
                        next_input_idx += 1
                        effective_vol = bgm_vol * (0.58 if bgm_duck else 1.0)
                        fade_st = max(0.2, j_dur - 1.5)
                        fc_parts.append(
                            f"[{bgm_idx}:a]atrim=0:{j_dur:.3f},asetpts=PTS-STARTPTS,"
                            f"volume={effective_vol:.3f},afade=t=out:st={fade_st:.2f}:d=1.3[abgm]"
                        )
                        fc_parts.append(f"[{a_lbl}][abgm]amix=inputs=2:duration=first:dropout_transition=2[amixed]")
                        a_lbl = "amixed"

                    if loudnorm_on:
                        fc_parts.append(f"[{a_lbl}]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
                        a_lbl = "aout"

                    run_ffmpeg([
                        *in_args,
                        "-filter_complex", ";".join(fc_parts),
                        "-map", "[vout]",
                        "-map", f"[{a_lbl}]" if a_lbl != "0:a" else "0:a:0",
                        *video_encode_args(prefer_gpu=True),
                        *SDR_COLOR_TAGS,
                        "-c:a", "aac",
                        "-b:a", "160k",
                        "-shortest",
                        str(post_mp4),
                    ], timeout=360.0)
                    current_mp4 = post_mp4

                # Apply Smart-Corner Ambient Stickers & Local Face-Tracking Cartoon Avatar Shield
                final_mp4 = task_out_dir / f"{prod_name}_混剪_{v_idx:02d}.mp4"
                seq_n = 2
                while final_mp4.exists():
                    final_mp4 = task_out_dir / f"{prod_name}_混剪_{v_idx:02d}_{seq_n}.mp4"
                    seq_n += 1

                def _on_mix_shield_prog(pct_s: int, msg_s: str) -> None:
                    if progress_cb:
                        progress_cb(
                            min(98, pct_base + int(round((pct_s / 100.0) * max(2, int(90 / max(1, total_planned)))))),
                            f"[{prod_name} · 第{v_idx}/{count}条] {msg_s}",
                        )

                sticker_report = render_video_with_stickers_and_face_shield(
                    current_mp4,
                    final_mp4,
                    ambient_enabled=ambient_on,
                    ambient_frequency=ambient_freq,
                    ambient_count=ambient_cnt,
                    ambient_pick_mode=ambient_pick,
                    ambient_place_mode=ambient_place,
                    ambient_selected_ids=ambient_ids,
                    face_shield_enabled=face_on,
                    face_shield_style=face_style,
                    face_avatar_id=face_av_id,
                    face_shield_coverage=face_cov,
                    seed=variant_seed,
                    progress_cb=_on_mix_shield_prog if (face_on or ambient_on) else None,
                    is_cancelled=is_cancelled,
                )

                # Write high-sharpness player cover & strip container fingerprint
                if write_cover:
                    cover_jpg = work / "auto_cover.jpg"
                    fmeta = probe_media(final_mp4)
                    fdur = max(0.5, float(fmeta.get("duration") or 3.0))
                    extract_thumbnail(final_mp4, cover_jpg, at_sec=min(1.2, fdur * 0.25))
                    if cover_jpg.is_file():
                        strip_metadata_and_embed_cover(final_mp4, cover_jpg)

                # Post-render QC: sharpness + 64-bit dHash similarity against sibling outputs
                out_meta = probe_media(final_mp4)
                sharp_val, dhash_val = _sample_video_sharpness_and_dhash(final_mp4, sample_count=5)
                max_sim = 0.0
                for prev_h in produced_hashes:
                    hamming = bin(dhash_val ^ prev_h).count("1")
                    sim = round((1.0 - hamming / 64.0) * 100.0, 1)
                    if sim > max_sim:
                        max_sim = sim
                produced_hashes.append(dhash_val)

                done_so_far += 1
                all_outputs.append({
                    "product_name": prod_name,
                    "variant_index": v_idx,
                    "output_path": str(final_mp4),
                    "name": final_mp4.name,
                    "duration": round(float(out_meta.get("duration") or 0.0), 2),
                    "width": int(out_meta.get("width") or target_w),
                    "height": int(out_meta.get("height") or target_h),
                    "seed": variant_seed,
                    "stickers_applied": int(sticker_report.get("stickers_applied") or 0),
                    "face_frames_shielded": int(sticker_report.get("face_frames_shielded") or 0),
                    "sharpness": sharp_val,
                    "sibling_similarity_pct": max_sim,
                    "qc_passed": sharp_val >= 25.0 and float(out_meta.get("duration") or 0.0) >= 1.5,
                })

    elapsed = round(time.monotonic() - t_boot, 2)
    if progress_cb:
        progress_cb(100, f"多商品混剪全部完成！共导出 {len(all_outputs)} 条成片（耗时 {elapsed}s）")

    return {
        "ok": True,
        "output_dir": str(base_out_dir),
        "count": len(all_outputs),
        "elapsed_seconds": elapsed,
        "outputs": all_outputs,
    }
