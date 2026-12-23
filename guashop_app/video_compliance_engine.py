"""Dual-Track Video Compliance Scanner & One-Click Mute/Beep/Blur Exporter (`video_compliance_engine.py`).

Scans 1..50 MP4/MOV videos across:
  1. Speech track (`track="speech"`): Whisper ASR timed clauses -> sub-second character-interpolated word spans
  2. Screen OCR track (`track="screen"`): 500ms frame-diff-deduplicated RapidOCR -> merged time spans & bounding boxes

Supports one-click compliant video export (`export_compliance_repaired_video`) with per-hit actions:
  - Speech: `mute` (局部静音) | `beep` (1000Hz 哔声消音) | `cut` (剪除违规词片段) | `ignore`
  - Screen: `blur` (局部高斯模糊打码) | `cover` (黑底贴条遮盖) | `ignore`
"""
from __future__ import annotations

from pathlib import Path
import re
import tempfile
import time
from typing import Any, Callable
import uuid

import cv2
import numpy as np

from .compliance import BUILTIN_RULES
from .config import DATA, OUTPUTS, Store
from .media_engine import probe_media, run_ffmpeg
from .product_hub import _get_rapid_ocr

DEFAULT_COMPLIANCE_OUT_DIR = (OUTPUTS / "违规词修复成片").resolve()
STORE_CUSTOM_BANNED = "custom-banned-words"

HOMOPHONE_RULES: dict[str, tuple[str, str]] = {
    "全网第1": ("极限谐音词", "口碑爆款"),
    "全国第1": ("极限谐音词", "人气热销款"),
    "销量第1": ("极限谐音词", "回头客都在囤"),
    "行业第1": ("极限谐音词", "高配实力款"),
    "醉便宜": ("极限谐音词", "巨划算"),
    "最便谊": ("极限谐音词", "巨划算"),
    "加薇信": ("导流谐音词", "看下方详情"),
    "加威信": ("导流谐音词", "看下方详情"),
    "加v信": ("导流谐音词", "看下方详情"),
    "加微": ("站外导流违规", "看商品卡"),
    "百分百有效": ("虚假绝对化", "亲测真管用"),
    "包治": ("医疗违规词", "日常呵护"),
    "零风险": ("诱导承诺违规", "放心体验"),
}


def get_compliance_lexicon(store: Store | None = None, *, include_homophones: bool = True) -> dict[str, Any]:
    st = store or Store(DATA)
    raw_custom = st.read(STORE_CUSTOM_BANNED, default=[])
    custom_items: list[dict[str, str]] = []
    if isinstance(raw_custom, list):
        for item in raw_custom:
            if isinstance(item, dict):
                t = str(item.get("term") or "").strip()
                r = str(item.get("replacement") or "合规优选").strip()
                if t:
                    custom_items.append({"term": t, "category": "自定义违规词", "replacement": r})
            elif isinstance(item, str) and item.strip():
                parts = re.split(r"\s*(?:=>|->|=|：|:)\s*", item.strip(), maxsplit=1)
                t = parts[0].strip()
                r = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "合规优选"
                if t:
                    custom_items.append({"term": t, "category": "自定义违规词", "replacement": r})

    merged: dict[str, tuple[str, str]] = dict(BUILTIN_RULES)
    if include_homophones:
        for hk, hv in HOMOPHONE_RULES.items():
            merged.setdefault(hk, hv)
    for ci in custom_items:
        merged[ci["term"]] = (ci["category"], ci["replacement"])

    builtin_list = [{"term": k, "category": v[0], "replacement": v[1]} for k, v in BUILTIN_RULES.items()]
    return {
        "ok": True,
        "builtin_count": len(BUILTIN_RULES),
        "homophone_count": len(HOMOPHONE_RULES),
        "custom_count": len(custom_items),
        "custom_words": custom_items,
        "builtin_words": builtin_list,
        "rules_map": merged,
    }


def save_custom_banned_words(
    store: Store | None,
    *,
    words_input: str | list[Any] = "",
    mode: str = "replace",  # "replace" | "append" | "remove"
) -> dict[str, Any]:
    st = store or Store(DATA)
    cur = get_compliance_lexicon(st)["custom_words"]
    by_term = {c["term"]: c for c in cur}

    incoming_tokens: list[str] = []
    if isinstance(words_input, list):
        for x in words_input:
            if isinstance(x, dict) and x.get("term"):
                rep = str(x.get("replacement") or "").strip()
                incoming_tokens.append(f"{x['term']}=>{rep}" if rep else str(x["term"]))
            elif str(x or "").strip():
                incoming_tokens.extend(re.split(r"[\n,，;；]+", str(x)))
    else:
        incoming_tokens.extend(re.split(r"[\n,，;；]+", str(words_input or "")))

    parsed_new: list[dict[str, str]] = []
    for tok in incoming_tokens:
        s = tok.strip()
        if not s:
            continue
        parts = re.split(r"\s*(?:=>|->|=)\s*", s, maxsplit=1)
        term = parts[0].strip()[:60]
        rep = parts[1].strip()[:60] if len(parts) > 1 and parts[1].strip() else "合规优选"
        if term:
            parsed_new.append({"term": term, "category": "自定义违规词", "replacement": rep})

    clean_mode = str(mode or "replace").strip().lower()
    if clean_mode == "remove":
        rm_set = {p["term"] for p in parsed_new}
        final_list = [v for k, v in by_term.items() if k not in rm_set]
    elif clean_mode == "append":
        for p in parsed_new:
            by_term[p["term"]] = p
        final_list = list(by_term.values())
    else:
        final_list = parsed_new

    st.write(STORE_CUSTOM_BANNED, final_list[:2000])
    res = get_compliance_lexicon(st)
    res.pop("rules_map", None)
    return res


def _find_non_overlapping_hits(text: str, ordered_terms: list[str]) -> list[tuple[str, int, int]]:
    """Find non-overlapping matches of `ordered_terms` (sorted longest-first) inside `text`."""
    src_low = text.lower()
    occupied = [False] * len(text)
    found: list[tuple[str, int, int]] = []
    for term in ordered_terms:
        t_low = term.lower()
        t_len = len(t_low)
        if not t_len or t_low not in src_low:
            continue
        start_pos = 0
        while True:
            idx = src_low.find(t_low, start_pos)
            if idx == -1:
                break
            end_idx = idx + t_len
            if not any(occupied[idx:end_idx]):
                for k in range(idx, end_idx):
                    occupied[k] = True
                found.append((term, idx, end_idx))
            start_pos = idx + 1
    found.sort(key=lambda x: x[1])
    return found


def _boxes_overlap_or_close(b1: dict[str, float], b2: dict[str, float]) -> bool:
    c1x = b1["x"] + 0.5 * b1["width"]
    c1y = b1["y"] + 0.5 * b1["height"]
    c2x = b2["x"] + 0.5 * b2["width"]
    c2y = b2["y"] + 0.5 * b2["height"]
    return abs(c1x - c2x) <= 0.22 and abs(c1y - c2y) <= 0.10


def _union_box(b1: dict[str, float], b2: dict[str, float]) -> dict[str, float]:
    x0 = max(0.0, min(b1["x"], b2["x"]))
    y0 = max(0.0, min(b1["y"], b2["y"]))
    x1 = min(1.0, max(b1["x"] + b1["width"], b2["x"] + b2["width"]))
    y1 = min(1.0, max(b1["y"] + b1["height"], b2["y"] + b2["height"]))
    return {
        "x": round(x0, 4),
        "y": round(y0, 4),
        "width": round(max(0.01, x1 - x0), 4),
        "height": round(max(0.01, y1 - y0), 4),
    }


def _scan_single_video_screen_ocr(
    video_path: Path,
    *,
    duration_sec: float,
    fps: float,
    ordered_terms: list[str],
    rules_map: dict[str, tuple[str, str]],
    interval_sec: float = 0.5,
) -> list[dict[str, Any]]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []

    raw_frame_hits: list[dict[str, Any]] = []
    prev_tiny: np.ndarray | None = None
    prev_ocr_rows: list[Any] = []
    ocr = _get_rapid_ocr()

    try:
        t = 0.0
        half_win = interval_sec * 0.55
        cur_f = 0
        eof_reached = False
        while t < duration_sec and not eof_reached:
            f_idx = max(0, int(round(t * fps)))
            if f_idx < cur_f:
                t += interval_sec
                continue
            while cur_f < f_idx:
                if not cap.grab():
                    eof_reached = True
                    break
                cur_f += 1
            if eof_reached:
                break
            ok, frame = cap.read()
            cur_f += 1
            if not ok or frame is None or frame.size == 0:
                t += interval_sec
                continue
            fh, fw = frame.shape[:2]
            tiny = cv2.cvtColor(cv2.resize(frame, (40, 40), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            if prev_tiny is not None and float(np.mean(np.abs(tiny.astype(np.float32) - prev_tiny.astype(np.float32)))) < 2.2:
                ocr_rows = prev_ocr_rows
            else:
                prev_tiny = tiny
                scale = min(1.0, 960.0 / float(max(fh, fw)))
                det_img = (
                    cv2.resize(frame, (max(64, int(round(fw * scale))), max(64, int(round(fh * scale)))), interpolation=cv2.INTER_AREA)
                    if scale < 0.999
                    else frame
                )
                inv_s = 1.0 / scale
                try:
                    res, _ = ocr(det_img)
                except Exception:
                    res = []
                ocr_rows = []
                for row in (res or []):
                    if not row or len(row) < 3 or float(row[2] or 0.0) < 0.42:
                        continue
                    pts = np.array(row[0], dtype=np.float32) * inv_s
                    ocr_rows.append((pts, str(row[1] or "").strip()))
                prev_ocr_rows = ocr_rows

            for pts, txt_line in ocr_rows:
                if not txt_line:
                    continue
                matches = _find_non_overlapping_hits(txt_line, ordered_terms)
                if not matches:
                    continue
                xs = pts[:, 0] / max(1, fw)
                ys = pts[:, 1] / max(1, fh)
                lx0, lx1 = float(np.min(xs)), float(np.max(xs))
                ly0, ly1 = float(np.min(ys)), float(np.max(ys))
                lw = max(0.02, lx1 - lx0)
                line_len = max(1, len(txt_line))
                for term, c_s, c_e in matches:
                    # Horizontal sub-box targeting the specific forbidden word inside the subtitle line
                    sub_x0 = max(0.0, lx0 + lw * (c_s / line_len) - 0.015)
                    sub_x1 = min(1.0, lx0 + lw * (c_e / line_len) + 0.015)
                    sub_y0 = max(0.0, ly0 - 0.012)
                    sub_y1 = min(1.0, ly1 + 0.012)
                    cat, rep = rules_map.get(term, ("违规词", "优选"))
                    s_ms = max(0, int(round((t - 0.10) * 1000)))
                    e_ms = min(int(round(duration_sec * 1000)), int(round((t + half_win + 0.15) * 1000)))
                    if e_ms <= s_ms:
                        e_ms = s_ms + 400
                    raw_frame_hits.append({
                        "track": "screen",
                        "term": term,
                        "category": cat,
                        "replacement": rep,
                        "sentence": txt_line,
                        "start_ms": s_ms,
                        "end_ms": e_ms,
                        "action": "blur",
                        "box": {
                            "x": round(sub_x0, 4),
                            "y": round(sub_y0, 4),
                            "width": round(max(0.02, sub_x1 - sub_x0), 4),
                            "height": round(max(0.02, sub_y1 - sub_y0), 4),
                        },
                    })
            t += interval_sec
    finally:
        cap.release()

    # Merge contiguous temporal hits of the same forbidden term in overlapping screen positions
    merged_hits: list[dict[str, Any]] = []
    for h in raw_frame_hits:
        matched_prev = None
        for prev in reversed(merged_hits):
            if prev["term"] == h["term"] and h["start_ms"] <= prev["end_ms"] + 450 and _boxes_overlap_or_close(prev["box"], h["box"]):
                matched_prev = prev
                break
        if matched_prev is not None:
            matched_prev["end_ms"] = max(matched_prev["end_ms"], h["end_ms"])
            matched_prev["box"] = _union_box(matched_prev["box"], h["box"])
        else:
            merged_hits.append(dict(h))
    return merged_hits


def _scan_single_video_speech(
    video_path: Path,
    *,
    duration_sec: float,
    has_audio: bool,
    ordered_terms: list[str],
    rules_map: dict[str, tuple[str, str]],
    voice_hub: Any,
) -> tuple[list[dict[str, Any]], str, str]:
    """Return `(speech_hits, full_transcript, warning_note)`."""
    if not has_audio or voice_hub is None:
        return [], "", ("" if not has_audio else "语音组件未加载")

    fd, wav_raw = tempfile.mkstemp(prefix=".gs_comp_asr_", suffix=".wav")
    import os
    os.close(fd)
    wav_p = Path(wav_raw)
    try:
        run_ffmpeg(
            [
                "-y",
                "-i", str(video_path),
                "-vn",
                "-ac", "1",
                "-ar", "16000",
                "-c:a", "pcm_s16le",
                str(wav_p),
            ],
            timeout=120.0,
        )
        cues = voice_hub.align_subtitles(wav_p, script_text="", max_chars=24)
    except Exception as exc:
        return [], "", f"语音转写提示：{str(exc)[:120]}"
    finally:
        wav_p.unlink(missing_ok=True)

    hits: list[dict[str, Any]] = []
    transcript_parts: list[str] = []
    max_dur_ms = int(round(duration_sec * 1000))

    for cue in (cues or []):
        c_txt = str(cue.get("text") or "").strip()
        if not c_txt:
            continue
        transcript_parts.append(c_txt)
        cs = max(0.0, float(cue.get("start") or 0.0))
        ce = max(cs + 0.15, float(cue.get("end") or (cs + 0.5)))
        matches = _find_non_overlapping_hits(c_txt, ordered_terms)
        c_len = max(1, len(c_txt))
        for term, idx_s, idx_e in matches:
            w_s = max(0.0, cs + (ce - cs) * (idx_s / c_len) - 0.08)
            w_e = min(duration_sec, cs + (ce - cs) * (idx_e / c_len) + 0.10)
            s_ms = max(0, int(round(w_s * 1000)))
            e_ms = min(max_dur_ms, max(s_ms + 220, int(round(w_e * 1000))))
            cat, rep = rules_map.get(term, ("违规词", "优选"))
            hits.append({
                "track": "speech",
                "term": term,
                "category": cat,
                "replacement": rep,
                "sentence": c_txt,
                "start_ms": s_ms,
                "end_ms": e_ms,
                "action": "mute",
            })

    return hits, "，".join(transcript_parts), ""


def scan_videos_compliance(
    video_paths: list[str],
    *,
    scope: str = "both",  # "both" | "speech" | "screen"
    homophones: bool = True,
    store: Store | None = None,
    voice_hub: Any = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Batch scan 1..50 videos across Whisper speech ASR and/or 500ms RapidOCR screen text."""
    t0 = time.time()
    clean_scope = str(scope or "both").strip().lower()
    if clean_scope not in ("both", "speech", "screen"):
        clean_scope = "both"

    valid_paths: list[Path] = []
    for rp in (video_paths or []):
        s = str(rp or "").strip()
        if s and Path(s).is_file():
            p = Path(s).resolve()
            if p not in valid_paths:
                valid_paths.append(p)
    if not valid_paths:
        raise ValueError("请先添加至少 1 条待检视频文件 (MP4 / MOV)")
    valid_paths = valid_paths[:50]

    lex = get_compliance_lexicon(store, include_homophones=bool(homophones))
    rules_map: dict[str, tuple[str, str]] = lex["rules_map"]
    ordered_terms = sorted(rules_map.keys(), key=len, reverse=True)

    items: list[dict[str, Any]] = []
    total = len(valid_paths)
    hit_videos_cnt = 0
    total_hits_cnt = 0

    for idx, vp in enumerate(valid_paths, start=1):
        if callable(progress_cb):
            progress_cb(
                5 + int(round(90 * (idx - 1) / max(1, total))),
                f"正在检测违规词 ({idx}/{total}) [{clean_scope}]：{vp.name}...",
            )
        info = probe_media(vp)
        dur = max(0.2, float(info.get("duration") or 0.0))
        fps = max(1.0, float(info.get("fps") or 30.0))
        has_a = bool(info.get("has_audio"))

        vid_hits: list[dict[str, Any]] = []
        transcript = ""
        asr_note = ""

        if clean_scope in ("both", "speech"):
            sp_hits, transcript, asr_note = _scan_single_video_speech(
                vp,
                duration_sec=dur,
                has_audio=has_a,
                ordered_terms=ordered_terms,
                rules_map=rules_map,
                voice_hub=voice_hub,
            )
            vid_hits.extend(sp_hits)

        if clean_scope in ("both", "screen"):
            sc_hits = _scan_single_video_screen_ocr(
                vp,
                duration_sec=dur,
                fps=fps,
                ordered_terms=ordered_terms,
                rules_map=rules_map,
                interval_sec=0.5,
            )
            vid_hits.extend(sc_hits)

        vid_hits.sort(key=lambda h: (int(h["start_ms"]), 0 if h["track"] == "speech" else 1))
        for h_i, h in enumerate(vid_hits, start=1):
            h["id"] = f"hit_{idx:02d}_{h_i:03d}_{uuid.uuid4().hex[:4]}"
            s_sec = h["start_ms"] / 1000.0
            e_sec = h["end_ms"] / 1000.0
            h["time_label"] = f"{int(s_sec)//60:02d}:{s_sec%60:04.1f}–{e_sec%60:04.1f}s"

        if vid_hits:
            hit_videos_cnt += 1
            total_hits_cnt += len(vid_hits)

        items.append({
            "video_path": str(vp),
            "video_name": vp.name,
            "width": int(info.get("width") or 1080),
            "height": int(info.get("height") or 1920),
            "duration": round(dur, 2),
            "has_audio": has_a,
            "scope": clean_scope,
            "hit_count": len(vid_hits),
            "speech_hit_count": sum(1 for x in vid_hits if x["track"] == "speech"),
            "screen_hit_count": sum(1 for x in vid_hits if x["track"] == "screen"),
            "passed": len(vid_hits) == 0,
            "transcript": transcript,
            "asr_note": asr_note,
            "hits": vid_hits,
            "repaired_path": "",
        })

    if callable(progress_cb):
        progress_cb(100, f"检测完成：共检查 {total} 条视频，检出 {hit_videos_cnt} 条含疑似违规词（共 {total_hits_cnt} 处）")

    return {
        "ok": True,
        "scope": clean_scope,
        "total_videos": total,
        "hit_videos": hit_videos_cnt,
        "passed_videos": total - hit_videos_cnt,
        "total_hits": total_hits_cnt,
        "elapsed_sec": round(time.time() - t0, 2),
        "items": items,
    }


def _merge_ms_intervals(spans: list[tuple[int, int]], max_ms: int) -> list[tuple[float, float]]:
    cleaned = sorted((max(0, min(max_ms, s)), max(0, min(max_ms, e))) for s, e in spans if e > s)
    if not cleaned:
        return []
    merged: list[list[int]] = [[cleaned[0][0], cleaned[0][1]]]
    for s, e in cleaned[1:]:
        if s <= merged[-1][1] + 40:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [(round(s / 1000.0, 3), round(e / 1000.0, 3)) for s, e in merged if e > s]


def export_compliance_repaired_video(
    video_path: str | Path,
    *,
    hits: list[dict[str, Any]],
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Apply per-hit mute / 1000Hz beep / cut / Gaussian blur / solid cover and export a clean compliant MP4."""
    t0 = time.time()
    src = Path(str(video_path or "").strip()).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"未找到源视频: {src}")

    info = probe_media(src)
    w = max(16, (int(info.get("width") or 1080) // 2) * 2)
    h = max(16, (int(info.get("height") or 1920) // 2) * 2)
    dur = max(0.2, float(info.get("duration") or 1.0))
    dur_ms = int(round(dur * 1000))
    has_a = bool(info.get("has_audio"))

    dest_root = Path(str(out_dir)).expanduser().resolve() if (out_dir and str(out_dir).strip()) else DEFAULT_COMPLIANCE_OUT_DIR
    dest_root.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", src.stem).strip(" ._")[:56] or "视频"
    out_mp4 = (dest_root / f"{safe_stem}_合规修复_{uuid.uuid4().hex[:5]}.mp4").resolve()

    active_hits = [x for x in (hits or []) if isinstance(x, dict) and str(x.get("action") or "ignore") != "ignore"]
    if not active_hits:
        import shutil
        shutil.copy2(str(src), str(out_mp4))
        return {
            "ok": True,
            "video_path": str(src),
            "output_path": str(out_mp4),
            "filename": out_mp4.name,
            "applied_count": 0,
            "duration": round(dur, 2),
            "elapsed_sec": round(time.time() - t0, 2),
        }

    mute_spans: list[tuple[int, int]] = []
    beep_spans: list[tuple[int, int]] = []
    cut_spans: list[tuple[int, int]] = []
    visual_ops: list[dict[str, Any]] = []

    for hit in active_hits:
        act = str(hit.get("action") or "").strip().lower()
        s_ms = max(0, min(dur_ms, int(hit.get("start_ms") or 0)))
        e_ms = max(s_ms + 80, min(dur_ms, int(hit.get("end_ms") or (s_ms + 300))))
        if act == "mute":
            mute_spans.append((s_ms, e_ms))
        elif act == "beep":
            mute_spans.append((s_ms, e_ms))
            beep_spans.append((s_ms, e_ms))
        elif act == "cut":
            cut_spans.append((s_ms, e_ms))
        elif act in ("blur", "cover") and isinstance(hit.get("box"), dict):
            b = hit["box"]
            bx = max(0, min(w - 8, int(round(float(b.get("x") or 0.0) * w))))
            by = max(0, min(h - 8, int(round(float(b.get("y") or 0.0) * h))))
            bw = max(8, min(w - bx, (int(round(float(b.get("width") or 0.1) * w)) // 2) * 2))
            bh = max(8, min(h - by, (int(round(float(b.get("height") or 0.06) * h)) // 2) * 2))
            visual_ops.append({
                "action": act,
                "start": round(s_ms / 1000.0, 3),
                "end": round(e_ms / 1000.0, 3),
                "x": bx,
                "y": by,
                "w": bw,
                "h": bh,
            })

    fc_parts: list[str] = [f"[0:V:0]scale={w}:{h},setsar=1,format=yuv420p[v0]"]
    cur_v = "[v0]"

    for v_i, vo in enumerate(visual_ops[:48], start=1):
        en_expr = f"between(t,{vo['start']:.3f},{vo['end']:.3f})"
        nxt_v = f"[vv_{v_i}]"
        if vo["action"] == "cover":
            fc_parts.append(
                f"{cur_v}drawbox=x={vo['x']}:y={vo['y']}:w={vo['w']}:h={vo['h']}:"
                f"color=black@0.92:t=fill:enable='{en_expr}'{nxt_v}"
            )
        else:
            base_l = f"[vb_{v_i}]"
            patch_l = f"[vp_{v_i}]"
            blur_l = f"[vbl_{v_i}]"
            sigma = max(10, min(28, min(vo["w"], vo["h"]) // 2))
            fc_parts.append(f"{cur_v}split=2{base_l}{patch_l}")
            fc_parts.append(f"{patch_l}crop={vo['w']}:{vo['h']}:{vo['x']}:{vo['y']},gblur=sigma={sigma}{blur_l}")
            fc_parts.append(f"{base_l}{blur_l}overlay={vo['x']}:{vo['y']}:enable='{en_expr}'{nxt_v}")
        cur_v = nxt_v

    cur_a = ""
    if has_a:
        m_intervals = _merge_ms_intervals(mute_spans, dur_ms)
        b_intervals = _merge_ms_intervals(beep_spans, dur_ms)
        a_chain: list[str] = ["aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo"]
        for ms_s, ms_e in m_intervals:
            a_chain.append(f"volume=enable='between(t,{ms_s:.3f},{ms_e:.3f})':volume=0")
        fc_parts.append(f"[0:a:0]{','.join(a_chain)}[amuted]")
        cur_a = "[amuted]"

        if b_intervals:
            beep_gate = "+".join(f"between(t,{bs:.3f},{be:.3f})" for bs, be in b_intervals)
            fc_parts.append(
                f"sine=frequency=1000:sample_rate=44100:duration={dur + 0.2:.3f},"
                f"volume='if(gt({beep_gate},0),0.22,0)':eval=frame,"
                f"aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[abeep]"
            )
            fc_parts.append(f"{cur_a}[abeep]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[amixed]")
            cur_a = "[amixed]"

    # Optional timeline cut removal (`action == "cut"`)
    merged_cuts = _merge_ms_intervals(cut_spans, dur_ms)
    if merged_cuts:
        keep_segs: list[tuple[float, float]] = []
        cursor = 0.0
        for cs, ce in merged_cuts:
            if cs - cursor >= 0.08:
                keep_segs.append((cursor, cs))
            cursor = max(cursor, ce)
        if dur - cursor >= 0.08:
            keep_segs.append((cursor, dur))
        if not keep_segs:
            keep_segs = [(0.0, min(0.5, dur))]

        n_seg = len(keep_segs)
        v_splits = "".join(f"[vk_in_{i}]" for i in range(n_seg))
        fc_parts.append(f"{cur_v}split={n_seg}{v_splits}" if n_seg > 1 else f"{cur_v}null[vk_in_0]")
        if has_a and cur_a:
            a_splits = "".join(f"[ak_in_{i}]" for i in range(n_seg))
            fc_parts.append(f"{cur_a}asplit={n_seg}{a_splits}" if n_seg > 1 else f"{cur_a}anull[ak_in_0]")

        cat_inputs: list[str] = []
        for i, (ks, ke) in enumerate(keep_segs):
            fc_parts.append(f"[vk_in_{i}]trim=start={ks:.3f}:end={ke:.3f},setpts=PTS-STARTPTS[vk_{i}]")
            cat_inputs.append(f"[vk_{i}]")
            if has_a and cur_a:
                fc_parts.append(f"[ak_in_{i}]atrim=start={ks:.3f}:end={ke:.3f},asetpts=PTS-STARTPTS[ak_{i}]")
                cat_inputs.append(f"[ak_{i}]")

        if has_a and cur_a:
            fc_parts.append(f"{''.join(cat_inputs)}concat=n={n_seg}:v=1:a=1[vout][aout]")
            cur_v, cur_a = "[vout]", "[aout]"
        else:
            fc_parts.append(f"{''.join(cat_inputs)}concat=n={n_seg}:v=1:a=0[vout]")
            cur_v = "[vout]"

    cmd = [
        "-y",
        "-i", str(src),
        "-filter_complex", ";".join(fc_parts),
        "-map", cur_v,
    ]
    if has_a and cur_a:
        cmd.extend(["-map", cur_a, "-c:a", "aac", "-b:a", "160k"])
    else:
        cmd.append("-an")
    cmd.extend([
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(out_mp4),
    ])
    run_ffmpeg(cmd, timeout=600.0)
    out_inf = probe_media(out_mp4)
    return {
        "ok": True,
        "video_path": str(src),
        "output_path": str(out_mp4),
        "filename": out_mp4.name,
        "applied_count": len(active_hits),
        "duration": round(float(out_inf.get("duration") or dur), 2),
        "elapsed_sec": round(time.time() - t0, 2),
    }


def export_compliance_repaired_batch(
    items: list[dict[str, Any]],
    *,
    out_dir: str | Path | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Batch export repaired compliant MP4s for all scanned video items that contain active (non-ignored) hits."""
    t0 = time.time()
    candidates: list[dict[str, Any]] = []
    for it in (items or []):
        if not isinstance(it, dict):
            continue
        vp = str(it.get("video_path") or it.get("path") or "").strip()
        hits = [h for h in (it.get("hits") or []) if isinstance(h, dict) and str(h.get("action") or "ignore") != "ignore"]
        if vp and Path(vp).is_file() and hits:
            candidates.append({"video_path": vp, "hits": hits})

    if not candidates:
        raise ValueError("当前没有包含待处理命中项的视频，请先扫描并保留至少 1 处非「忽略」处理动作")

    results: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    total = len(candidates)
    dest_root = Path(str(out_dir)).expanduser().resolve() if (out_dir and str(out_dir).strip()) else DEFAULT_COMPLIANCE_OUT_DIR
    dest_root.mkdir(parents=True, exist_ok=True)

    for idx, cand in enumerate(candidates, start=1):
        if callable(progress_cb):
            progress_cb(
                5 + int(round(90 * (idx - 1) / max(1, total))),
                f"正在批量生成合规修复视频 ({idx}/{total})：{Path(cand['video_path']).name}...",
            )
        try:
            rep = export_compliance_repaired_video(
                cand["video_path"],
                hits=cand["hits"],
                out_dir=dest_root,
            )
            results.append(rep)
        except Exception as exc:
            failed.append({"video_path": cand["video_path"], "error": str(exc)})

    if callable(progress_cb):
        progress_cb(100, f"批量合规修复完成：成功导出 {len(results)}/{total} 条合规视频")

    return {
        "ok": len(results) > 0,
        "total": total,
        "succeeded": len(results),
        "failed_count": len(failed),
        "out_dir": str(dest_root),
        "outputs": results,
        "output_paths": [r["output_path"] for r in results if r.get("output_path")],
        "failed": failed,
        "elapsed_sec": round(time.time() - t0, 2),
    }
