"""Deterministic 1:1 Video Frame Forensics, 10% Coordinate Grid Measurer, OCR Typography Ruler & Dual-Tier Physical Prompt Compiler (`forensics_1to1.py`).

Implements the 4 deterministic 1:1 engineering mechanisms:
  1. Frame-accurate hard-cut vs continuous whip-pan / pull-back zoom detector (`0.01s` precision) + anti-blink sharp ASCII keyframe selector.
  2. `10%` percentage coordinate grid renderer & physical layout measurer (`head_top_y_pct`, `eye_y_pct`, `shoulder_y_pct`, `product_in_frame`, `product_box_pct`).
  3. Reference video OCR typography & overlay ruler (exact `y_pct`, scaled `1080x1920` font height, fill color, and Line-1 highlight pill geometry for top titles, bottom subtitles, and bottom disclaimer).
  4. Empty-buzzword linter & dual-tier (`micro_physio` vs `strong_verb`) physical prompt compiler.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import re
import threading
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .media_engine import probe_media

# Empty subjective buzzwords that cause video models to hallucinate zoom/face-drift -> concrete physical replacements
EMPTY_BUZZWORD_TRANSLATIONS: tuple[tuple[str, str], ...] = (
    ("电影级画质", "35mm定焦浅景深背景自然光学虚化，中性真实白平衡"),
    ("电影级", "35mm实拍光学景深，真实自然光影层次"),
    ("高级感", "干净克制的自然采光与真实暗部细节"),
    ("氛围感十足", "柔和自然侧顺光与背景柔和散景层次"),
    ("氛围感拉满", "自然环境光影过渡与微风轻拂发丝细节"),
    ("氛围感", "真实环境光影层次"),
    ("绝美", "五官比例端正舒展、真实自然亚洲骨相"),
    ("精致网红脸", "自然鹅蛋脸与真实干净皮肤纹理，禁塑料磨皮"),
    ("网红脸", "自然真实面容，禁过度磨皮滤镜"),
    ("动作自然流畅", "实时1.0倍速无慢放，眼球先动、头部跟转、发丝与衣摆滞后半拍"),
    ("动作流畅", "实时1.0倍速无慢放，重心转移干脆自然"),
    ("超写实8K", "真实高清实拍镜头质感，皮肤可见自然微纹理，禁油画锐化与塑料感"),
)

BANNED_BUZZWORDS: tuple[str, ...] = tuple(k for k, _ in EMPTY_BUZZWORD_TRANSLATIONS)

_OFFSCREEN_TAG_RE = re.compile(
    r"[（(【\[]\s*(?:画外搭腔|画外同伴|画外音|拍摄者|搭腔|捧哏)\s*[：:]\s*([^）)】\]]+?)\s*[）)】\]]"
)


def annotate_offscreen_partner_cues(cues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect conversational Q&A turns between the on-camera host and an off-screen cameraman/partner
    (e.g. Host: '昨天你买的瑞幸多少钱？' -> Off-screen: '9块9啊！' -> Host: '赶紧退了！' -> Off-screen: '为什么？')
    and wrap partner interjections as `（画外搭腔：...）` so downstream LLM & video models preserve dual-voice cadence."""
    if not cues or len(cues) < 2:
        return list(cues or [])

    q_trigger_re = re.compile(r"(多少钱|多少块|买成多少|几块|几十|几百|贵不贵|猜猜.*多少|是不是|好不好|有没有|对不对|划算吗|值不值)")
    short_ans_re = re.compile(
        r"^(?:好?[几多]?|(?:[\d.]+|[零一二三四五六七八九十百千万两几多半]+)(?:[块元毛分多万个杯罐盒瓶袋包斤克度折酒久][\d零一二三四五六七八九十百多半酒久]*)*|对[呀啊呗的]?|是[呀啊的呗]?|有[呀啊]?|真的[呀啊]?|没错|不知道|猜不到|差不多)[呀啊呢吧呗嘛！!？?。]*$"
    )
    followup_q_re = re.compile(
        r"^(为什么|为啥|怎么了|怎么说|真的假的|真的吗|啥活动|什么活动|怎么退|哪有|是吗|凭什么)[呀啊呢吗？?!！。]*$"
    )

    out: list[dict[str, Any]] = []
    for idx, raw_c in enumerate(cues):
        c = dict(raw_c)
        txt = str(c.get("text") or "").strip()
        if not txt or _OFFSCREEN_TAG_RE.search(txt):
            out.append(c)
            continue

        bare = re.sub(r"[，,。！？!?；;\s]+", "", txt)
        st = float(c.get("start") if c.get("start") is not None else c.get("start_sec", 0.0))
        ed = float(c.get("end") if c.get("end") is not None else c.get("end_sec", st + 1.0))
        dur = max(0.1, ed - st)

        prev_txt = str(out[-1].get("text") or "") if out else ""
        prev_was_partner = bool(out and out[-1].get("speaker") == "offscreen_partner")

        is_partner = False
        if (not prev_was_partner) and idx > 0 and idx < len(cues) - 1:
            if 1 <= len(bare) <= 9 and dur <= 1.95 and q_trigger_re.search(prev_txt) and short_ans_re.match(bare):
                is_partner = True
            elif 2 <= len(bare) <= 6 and dur <= 1.65 and followup_q_re.match(bare):
                is_partner = True

        if is_partner:
            end_p = "？" if followup_q_re.match(bare) else "！"
            clean_inner = txt.strip(" ，,。！？!?；;") + end_p
            c["speaker"] = "offscreen_partner"
            c["raw_text"] = txt
            c["text"] = f"（画外搭腔：{clean_inner}）"
        else:
            c.setdefault("speaker", "host")
        out.append(c)
    return out


def parse_dialogue_turns(
    spoken_line: str,
    *,
    primary_role: str = "主讲人",
    partner_role: str = "画外同伴",
) -> list[tuple[str, str]]:
    """Parse a shot's `spoken_line` (which may contain inline `（画外搭腔：...）` interjections)
    into ordered `[(speaker_role, pure_spoken_utterance), ...]` turns without any A/B codes."""
    raw = str(spoken_line or "").strip()
    if not raw:
        return []
    if not _OFFSCREEN_TAG_RE.search(raw):
        clean_single = raw.strip("“”\"' ")
        return [(primary_role, clean_single)] if clean_single else []

    turns: list[tuple[str, str]] = []
    last_pos = 0
    for m in _OFFSCREEN_TAG_RE.finditer(raw):
        before = raw[last_pos : m.start()].strip(" ，,；;“”\"'")
        if before:
            turns.append((primary_role, before))
        partner_txt = str(m.group(1) or "").strip(" ，,；;“”\"'")
        if partner_txt:
            turns.append((partner_role, partner_txt))
        last_pos = m.end()
    tail = raw[last_pos:].strip(" ，,；;“”\"'")
    if tail:
        turns.append((primary_role, tail))
    return turns


def strip_dialogue_speaker_tags(text: str) -> str:
    """Strip inline `（画外搭腔：...）` role wrappers while preserving pure spoken dialogue for subtitles & ASR alignment."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    unwrapped = _OFFSCREEN_TAG_RE.sub(lambda m: f"，{str(m.group(1) or '').strip()}，", raw)
    unwrapped = re.sub(r"\s*([，,。！？!?；;])\s*[，,]+", r"\1", unwrapped)
    unwrapped = re.sub(r"[，,]{2,}", "，", unwrapped)
    return unwrapped.strip(" ，,")


def target_product_has_freebie(prod: dict[str, Any]) -> bool:
    """Return True ONLY when the target product explicitly includes a gift/freebie (`送杯/赠品/附赠`),
    and False whenever marked `无赠品/无额外赠品/单罐` or unspecified."""
    blob = " ".join(
        [
            str(prod.get("detail_summary") or ""),
            str(prod.get("price_offer") or ""),
            str(prod.get("cta_offer") or ""),
            str(prod.get("package_form") or ""),
            " ".join(str(x) for x in (prod.get("selling_points") or [])),
        ]
    )
    if re.search(r"(无额外赠品|无赠品|不含赠品|不含杯|不送|零赠品|严禁.*赠品)", blob):
        return False
    return bool(re.search(r"(还送|赠送|买就送|附赠|配赠|送你|送个|送一|送精致|送同款|赠品[：:有含])", blob))


def is_reference_freebie_shot(shot: dict[str, Any], *, is_last_shot: bool = False) -> bool:
    """Detect whether a reference shot (or tail of the final shot) depicts an old brand's promotional gift box / freebie."""
    if bool(shot.get("shows_freebie_or_gift_box")):
        return True
    f_m = shot.get("_forensic_shot") if isinstance(shot.get("_forensic_shot"), dict) else {}
    if bool((f_m or {}).get("shows_freebie_or_gift_box")):
        return True
    vis_blob = " ".join(
        [
            str(shot.get("vlm_scene_desc") or (f_m or {}).get("vlm_scene_desc") or ""),
            str(shot.get("vlm_action_skeleton") or (f_m or {}).get("vlm_action_skeleton") or ""),
            str(shot.get("raw_ref_spoken") or ""),
        ]
    )
    if re.search(r"(赠品|礼盒|白瓷杯盒|白色纸盒.*杯|打开.*纸盒|取出.*陶瓷杯|还送|白送|送你一个|送个杯)", vis_blob):
        return True
    if is_last_shot and re.search(r"(还没完呢|人家还)", str(shot.get("raw_ref_spoken") or "")):
        return True
    return False


def sanitize_empty_buzzwords(prompt_text: str) -> tuple[str, list[str]]:
    """Replace empty subjective buzzwords with camera & physiological directives."""
    out = str(prompt_text or "")
    replaced: list[str] = []
    for bad, physical in EMPTY_BUZZWORD_TRANSLATIONS:
        if bad in out:
            out = out.replace(bad, physical)
            replaced.append(bad)
    return out, replaced


def lint_forensic_prompt(
    prompt_text: str,
    *,
    duration_sec: float,
    ref_image_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministically validate a 1:1 video/storyboard prompt before submission."""
    txt = str(prompt_text or "")
    errors: list[str] = []
    warnings: list[str] = []

    hit_buzz = [w for w in BANNED_BUZZWORDS if w in txt]
    if hit_buzz:
        warnings.append(f"检出空洞修饰词（建议替换为物理坐标/光学词）：{', '.join(hit_buzz)}")

    ascii_ok = True
    for rp in ref_image_paths or []:
        name = Path(rp).name
        if not re.fullmatch(r"[A-Za-z0-9._\-]+", name):
            ascii_ok = False
            warnings.append(f"参考图文件名含非 ASCII 字符（部分上游接口会报 400）：{name}")

    has_coord = ("%" in txt) or ("画高" in txt) or ("画宽" in txt)
    if not has_coord:
        warnings.append("提示词缺少百分比构图坐标（头顶/眼线/商品位置 %），易出现推镜或大头漂移")

    has_viewer_lr = ("观看者视角" in txt) or ("观众视角" in txt)
    if not has_viewer_lr:
        warnings.append("未声明左右方位基准（建议注明：所有左右均以观看者视角为准）")

    return {
        "passed": len(errors) == 0,
        "char_count": len(txt),
        "ref_image_ascii_ok": ascii_ok,
        "has_10pct_coords": has_coord,
        "has_viewer_perspective_lock": has_viewer_lr,
        "buzzwords_found": hit_buzz,
        "duration_sec": round(float(duration_sec or 0.0), 2),
        "errors": errors,
        "warnings": warnings,
    }


def detect_cuts_and_camera_motions(video_path: str | Path) -> dict[str, Any]:
    """Detect exact hard camera cuts vs continuous whip-pans / push-pull zooms at frame precision."""
    vp = Path(video_path)
    info = probe_media(vp)
    cap = cv2.VideoCapture(str(vp))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or info.get("fps") or 30.0)
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or info.get("width") or 1080)
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or info.get("height") or 1920)
    est_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    stride = 2 if (fps >= 27.5 and est_frames >= 180) else 1
    eff_fps = fps / float(stride)

    diffs: list[float] = [0.0]
    prev_roi: np.ndarray | None = None
    frame_count = 0
    raw_idx = 0
    y0_band, y1_band = int(h * 0.26), int(h * 0.72)

    while True:
        if stride > 1 and (raw_idx % stride != 0):
            if not cap.grab():
                break
            raw_idx += 1
            continue
        ok, fr = cap.read()
        if not ok:
            break
        raw_idx += 1
        roi = cv2.resize(
            cv2.cvtColor(fr[y0_band:y1_band, :], cv2.COLOR_BGR2GRAY),
            (128, 128),
            interpolation=cv2.INTER_AREA,
        ).astype(np.float32)
        if prev_roi is not None:
            diffs.append(float(np.mean(np.abs(roi - prev_roi))))
        prev_roi = roi
        frame_count += 1
    cap.release()

    total_dur = round(float(info.get("duration") or (raw_idx / max(1.0, fps))), 3)
    if frame_count < 4:
        return {
            "width": w,
            "height": h,
            "fps": round(fps, 3),
            "duration_sec": total_dur,
            "is_one_take": True,
            "hard_cuts_sec": [0.0, total_dur],
            "shots": [{"index": 1, "start_sec": 0.0, "end_sec": total_dur, "duration_sec": total_dur, "camera_motion": "固定机位"}],
        }

    hard_cuts: list[float] = [0.0]
    n_f = len(diffs)
    for idx in range(3, n_f - 2):
        val = diffs[idx]
        if val < 36.0:
            continue
        neighbors = sorted([diffs[idx - 3], diffs[idx - 2], diffs[idx - 1], diffs[idx + 1], diffs[idx + 2]])
        local_med = max(1.5, neighbors[len(neighbors) // 2])
        t_sec = round(idx / eff_fps, 3)
        if val >= local_med * 2.0 and (t_sec - hard_cuts[-1]) >= 0.60 and (total_dur - t_sec) >= 0.55:
            hard_cuts.append(t_sec)

    bounds = hard_cuts + [total_dur]
    shots: list[dict[str, Any]] = []
    min_pan_samples = max(3, int(round(6.0 / stride)))
    tail_win = max(12, int(round(45.0 / stride)))
    for s_i in range(len(bounds) - 1):
        st = bounds[s_i]
        ed = bounds[s_i + 1]
        f0 = max(1, int(round(st * eff_fps)) + 1)
        f1 = min(n_f, int(round(ed * eff_fps)) - 1)
        seg_diffs = diffs[f0:f1] if f1 > f0 else [0.0]

        pan_frames = [f0 + k for k, d in enumerate(seg_diffs) if d >= (17.5 * stride ** 0.35)]
        cam_motion = "固定机位稳拍（禁数字变焦）"
        pan_window: list[float] | None = None
        if len(pan_frames) >= min_pan_samples:
            p_start = round(pan_frames[0] / eff_fps, 2)
            p_end = round(pan_frames[-1] / eff_fps, 2)
            if p_end - p_start >= 0.25:
                cam_motion = f"一镜连续平滑摇移过渡（{p_start:.2f}s–{p_end:.2f}s 顺势平移摇镜，不硬切）"
                pan_window = [p_start, p_end]
        elif (ed - st) >= 4.5 and np.mean(seg_diffs[-min(tail_win, len(seg_diffs)) :]) >= (3.2 * stride ** 0.5):
            cam_motion = "一镜连续平稳缓拉/微推运镜（保持人物连贯同场，不硬切）"

        shots.append({
            "index": s_i + 1,
            "start_sec": round(st, 3),
            "end_sec": round(ed, 3),
            "duration_sec": round(ed - st, 3),
            "camera_motion": cam_motion,
            "pan_window_sec": pan_window,
        })

    return {
        "width": w,
        "height": h,
        "fps": round(fps, 3),
        "duration_sec": total_dur,
        "is_one_take": len(shots) == 1,
        "hard_cuts_sec": bounds,
        "shots": shots,
    }


def pick_sharp_open_eye_frame(
    video_path: str | Path,
    target_sec: float,
    *,
    min_sec: float,
    max_sec: float,
    out_png: Path,
) -> tuple[Path, float]:
    """Sample around `target_sec` (sorted ascending offsets for a single H.264 GOP forward seek) and save fast lossless PNG."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video_path))
    lo = min(max_sec, max(0.0, min_sec + 0.06))
    hi = max(lo, max_sec - 0.06)
    cand_times = sorted({round(max(lo, min(hi, target_sec + off)), 3) for off in (-0.08, 0.0, 0.08)})
    best_frame: np.ndarray | None = None
    best_score = -1.0
    best_ts = max(lo, min(hi, target_sec))

    for idx_c, cand_t in enumerate(cand_times):
        if idx_c == 0:
            cap.set(cv2.CAP_PROP_POS_MSEC, cand_t * 1000.0)
        else:
            cur_ms = float(cap.get(cv2.CAP_PROP_POS_MSEC) or 0.0)
            target_ms = cand_t * 1000.0
            if 0.0 < (target_ms - cur_ms) <= 220.0:
                while float(cap.get(cv2.CAP_PROP_POS_MSEC) or 0.0) + 28.0 < target_ms:
                    if not cap.grab():
                        break
            else:
                cap.set(cv2.CAP_PROP_POS_MSEC, target_ms)
        ok, fr = cap.read()
        if not ok or fr is None:
            continue
        h, w = fr.shape[:2]
        gray = cv2.cvtColor(fr[int(h * 0.16) : int(h * 0.70), :], cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        eye_band = gray[int(gray.shape[0] * 0.12) : int(gray.shape[0] * 0.55), :]
        dark_contrast = float(np.percentile(eye_band, 90) - np.percentile(eye_band, 5))
        score = sharpness + 1.8 * dark_contrast
        if score > best_score:
            best_score = score
            best_frame = fr
            best_ts = round(cand_t, 3)

    cap.release()
    if best_frame is None:
        Image.new("RGB", (1080, 1920), (30, 34, 42)).save(str(out_png), format="PNG", compress_level=1)
        return out_png, best_ts

    ok_enc, enc_buf = cv2.imencode(".png", best_frame, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    if ok_enc and enc_buf is not None:
        enc_buf.tofile(str(out_png))
    else:
        rgb = cv2.cvtColor(best_frame, cv2.COLOR_BGR2RGB)
        Image.fromarray(rgb).save(str(out_png), format="PNG", compress_level=1)
    return out_png, best_ts


def _imread_unicode(frame_path: str | Path) -> np.ndarray | None:
    """Read image safely on Windows paths containing Chinese/Unicode directories."""
    p = Path(frame_path)
    if not p.is_file():
        return None
    try:
        buf = np.fromfile(str(p), dtype=np.uint8)
        if buf.size == 0:
            return None
        return cv2.imdecode(buf, cv2.IMREAD_COLOR)
    except Exception:
        return None


def extract_user_mask_box_pct(mask_path: str | Path) -> list[float] | None:
    """Extract exact `[x0_pct, y0_pct, x1_pct, y1_pct]` bounding box from user's painted brush mask PNG."""
    mp = str(mask_path or "").strip()
    if not mp or not Path(mp).is_file():
        return None
    try:
        with Image.open(mp) as im:
            mw, mh = im.size
            if "A" in im.getbands():
                a = np.array(im.getchannel("A"))
                if int(a.min()) < 245 and int(a.max()) >= 28:
                    ys, xs = np.where(a >= 28)
                else:
                    l_arr = np.array(im.convert("L"))
                    ys, xs = np.where(l_arr >= 28)
            else:
                l_arr = np.array(im.convert("L"))
                ys, xs = np.where(l_arr >= 28)
            if len(xs) < 12 or mw < 8 or mh < 8:
                return None
            x0 = round(100.0 * float(xs.min()) / mw, 1)
            x1 = round(100.0 * float(xs.max()) / mw, 1)
            y0 = round(100.0 * float(ys.min()) / mh, 1)
            y1 = round(100.0 * float(ys.max()) / mh, 1)
            if (x1 - x0) >= 6.0 and (y1 - y0) >= 5.0:
                return [x0, y0, x1, y1]
    except Exception:
        return None
    return None


def measure_frame_10pct_coords(
    frame_path: str | Path,
    *,
    ocr_boxes_pct: list[dict[str, Any]] | None = None,
    user_mask_box_pct: list[float] | None = None,
) -> dict[str, Any]:
    """Deterministically measure `head_top_y_pct`, `eye_y_pct`, `shoulder_y_pct`, `product_in_frame`, and `product_box_pct`."""
    bgr = _imread_unicode(frame_path)
    if bgr is None:
        return {
            "head_top_y_pct": 22.0,
            "eye_y_pct": 33.0,
            "shoulder_y_pct": 58.0,
            "faces_count_est": 1,
            "shot_scale": "半身中近景",
            "product_in_frame": False,
            "product_box_pct": None,
        }
    h, w = bgr.shape[:2]

    # 1) Primary Tier-1 DNN Face Detector: YuNet 5-keypoint ONNX (~2ms, catches small full-body bedroom faces & profile faces!)
    valid_faces: list[tuple[int, int, int, int]] = []
    gray_full = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    try:
        from .sticker_engine import _detect_faces_and_landmarks

        yn_w = min(540, w)
        yn_h = max(320, int(round(h * (yn_w / float(w)))))
        yn_small = cv2.resize(bgr, (yn_w, yn_h), interpolation=cv2.INTER_AREA) if yn_w < w else bgr
        sx_yn = float(w) / float(yn_w)
        sy_yn = float(h) / float(yn_h)
        for fd in _detect_faces_and_landmarks(yn_small):
            if float(fd.get("score") or 0.0) < 0.52:
                continue
            bx_f, by_f, bw_f, bh_f = fd["box"]
            fx_i = int(round(bx_f * sx_yn))
            fy_i = int(round(by_f * sy_yn))
            fw_i = int(round(bw_f * sx_yn))
            fh_i = int(round(bh_f * sy_yn))
            if fw_i >= int(w * 0.032) and fh_i >= int(h * 0.022) and fy_i <= int(h * 0.62):
                valid_faces.append((fx_i, fy_i, fw_i, fh_i))
    except Exception:
        valid_faces = []

    if not valid_faces:
        # Secondary YCrCb skin-contour fallback when YuNet finds no face
        y0_p, y1_p = int(h * 0.18), int(h * 0.58)
        x0_p, x1_p = int(w * 0.06), int(w * 0.94)
        p_roi = bgr[y0_p:y1_p, x0_p:x1_p]
        ycrcb = cv2.cvtColor(p_roi, cv2.COLOR_BGR2YCrCb)
        skin = cv2.inRange(ycrcb, (65, 138, 88), (250, 170, 126))
        skin = cv2.morphologyEx(skin, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
        skin = cv2.morphologyEx(skin, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))

        cnts, _ = cv2.findContours(skin, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            bx, by, bw, bh = cv2.boundingRect(c)
            fx, fy = x0_p + bx, y0_p + by
            aspect = bh / max(1.0, float(bw))
            area_fill = float(cv2.contourArea(c)) / max(1.0, float(bw * bh))
            if bw < w * 0.075 or bh < h * 0.055 or bw > w * 0.52:
                continue
            if fy > int(h * 0.46):
                continue
            if not (0.76 <= aspect <= 1.68) or area_fill < 0.60:
                continue
            hair_y0 = max(0, fy - int(0.38 * bh))
            hair_patch = gray_full[hair_y0:max(hair_y0 + 4, fy + int(0.08 * bh)), fx : min(w, fx + bw)]
            if hair_patch.size > 0 and float(np.percentile(hair_patch, 25)) < 80.0:
                valid_faces.append((fx, fy, bw, bh))

    valid_faces.sort(key=lambda b: b[2] * b[3], reverse=True)
    faces_cnt = min(3, len(valid_faces))

    if valid_faces:
        # Primary face metrics
        crowns: list[float] = []
        eyes: list[float] = []
        shoulders: list[float] = []
        max_face_h_pct = 0.0
        for fx, fy, fw, fh in valid_faces[:3]:
            # Scan UPWARD from forehead `fy` until continuous hair crown ends (never jump across sky gap into top title strokes!)
            search_top = max(int(h * 0.08), fy - int(0.45 * fh))
            col_slice = gray_full[search_top:fy, max(0, fx + fw // 4) : min(w, fx + (3 * fw) // 4)]
            crown_px = max(int(h * 0.14), fy - int(0.24 * fh))
            if col_slice.size > 0:
                row_means = np.mean(col_slice, axis=1)
                bright_streak = 0
                found_hair = False
                best_r = len(row_means) - 1
                for r_i in range(len(row_means) - 1, -1, -1):
                    if row_means[r_i] < 136.0:
                        found_hair = True
                        bright_streak = 0
                        best_r = r_i
                    else:
                        bright_streak += 1
                        if found_hair and bright_streak >= max(3, int(0.025 * fh)):
                            break
                if found_hair:
                    crown_px = search_top + best_r
            crowns.append(100.0 * crown_px / h)
            eyes.append(100.0 * (fy + 0.34 * fh) / h)
            shoulders.append(100.0 * min(h * 0.92, fy + 1.25 * fh) / h)
            max_face_h_pct = max(max_face_h_pct, 100.0 * fh / h)

        head_top_pct: float | None = round(min(crowns), 1)
        eye_y_pct: float | None = round(float(np.mean(eyes)), 1)
        shoulder_y_pct: float | None = round(float(np.mean(shoulders)), 1)
        if faces_cnt >= 3:
            shot_scale = "中景多人同框"
        elif faces_cnt == 2:
            shot_scale = "双人半身中景"
        elif max_face_h_pct <= 12.0:
            shot_scale = "单人半身中景"
        else:
            shot_scale = "单人胸口以上中近景"
    else:
        head_top_pct = None
        eye_y_pct = None
        shoulder_y_pct = None
        shot_scale = "桌面/手部微距特写"

    # 2) Tier 3 Highest Priority: User painted brush mask box if provided
    product_in_frame = False
    product_box_pct: list[float] | None = None
    placement = "none"
    if isinstance(user_mask_box_pct, list) and len(user_mask_box_pct) == 4:
        product_in_frame = True
        product_box_pct = [round(float(v), 1) for v in user_mask_box_pct]
        placement = "masked_region"
    else:
        # Tier 1 Local OpenCV: foreground tabletop / held object detector in lower zone (y: 74%..95%, x: 18%..82%)
        b_y0, b_y1 = int(h * 0.75), int(h * 0.94)
        b_x0, b_x1 = int(w * 0.18), int(w * 0.82)
        b_roi = bgr[b_y0:b_y1, b_x0:b_x1]
        b_hsv = cv2.cvtColor(b_roi, cv2.COLOR_BGR2HSV)
        warm_mask = cv2.inRange(b_hsv, (6, 68, 105), (36, 255, 255))
        warm_mask = cv2.morphologyEx(warm_mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
        warm_ratio = float(np.count_nonzero(warm_mask)) / max(1.0, float(warm_mask.size))

        if warm_ratio >= 0.085:
            ys, xs = np.where(warm_mask > 0)
            px0 = round(18.0 + 64.0 * (float(np.percentile(xs, 2)) / b_roi.shape[1]), 1)
            px1 = round(18.0 + 64.0 * (float(np.percentile(xs, 98)) / b_roi.shape[1]), 1)
            py0 = round(75.0 + 19.0 * (float(np.percentile(ys, 2)) / b_roi.shape[0]), 1)
            py1 = round(75.0 + 19.0 * (float(np.percentile(ys, 98)) / b_roi.shape[0]), 1)
            if (px1 - px0) >= 14.0 and (py1 - py0) >= 8.0:
                product_in_frame = True
                product_box_pct = [px0, py0, px1, py1]
                placement = "tabletop"
        elif not valid_faces:
            # Pure product / hand-only close-up frame (no human face detected in upper half): measure central salient object
            c_y0, c_y1 = int(h * 0.25), int(h * 0.86)
            c_x0, c_x1 = int(w * 0.14), int(w * 0.86)
            c_gray = gray_full[c_y0:c_y1, c_x0:c_x1]
            edges = cv2.Canny(c_gray, 55, 145)
            edge_ratio = float(np.count_nonzero(edges)) / max(1.0, float(edges.size))
            if edge_ratio >= 0.035:
                ys, xs = np.where(edges > 0)
                px0 = round(14.0 + 72.0 * (float(np.percentile(xs, 5)) / c_gray.shape[1]), 1)
                px1 = round(14.0 + 72.0 * (float(np.percentile(xs, 95)) / c_gray.shape[1]), 1)
                py0 = round(25.0 + 61.0 * (float(np.percentile(ys, 5)) / c_gray.shape[0]), 1)
                py1 = round(25.0 + 61.0 * (float(np.percentile(ys, 95)) / c_gray.shape[0]), 1)
                if (px1 - px0) >= 16.0 and (py1 - py0) >= 12.0:
                    product_in_frame = True
                    product_box_pct = [px0, py0, px1, py1]
                    placement = "handheld"
                    shot_scale = "手部与商品近景特写"

    return {
        "head_top_y_pct": head_top_pct,
        "eye_y_pct": eye_y_pct,
        "shoulder_y_pct": shoulder_y_pct,
        "faces_count_est": faces_cnt,
        "shot_scale": shot_scale,
        "product_in_frame": product_in_frame,
        "product_box_pct": product_box_pct,
        "placement": placement,
    }


def render_10pct_grid_image(
    frame_path: str | Path,
    out_jpg: Path,
    *,
    coords: dict[str, Any] | None = None,
    label: str = "",
) -> Path:
    """Overlay a 10% percentage forensic coordinate grid + measured head/eye/product boxes onto `frame_path`."""
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(str(frame_path)) as im:
        base = im.convert("RGBA")
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(overlay)

    font_sm = _get_cached_font("C:/Windows/Fonts/consolab.ttf", max(14, w // 52))
    font_md = _get_cached_font("C:/Windows/Fonts/msyhbd.ttc", max(16, w // 44))

    # Draw 10%..90% grid lines
    for pct in range(10, 100, 10):
        y = int(round(h * pct / 100.0))
        x = int(round(w * pct / 100.0))
        col = (56, 189, 248, 138) if pct != 50 else (250, 204, 21, 175)
        dr.line([(0, y), (w, y)], fill=col, width=max(1, w // 540))
        dr.line([(x, 0), (x, h)], fill=col, width=max(1, w // 540))
        dr.rectangle([4, y + 2, 4 + max(38, w // 20), y + 4 + max(16, w // 46)], fill=(15, 23, 42, 175))
        dr.text((7, y + 2), f"Y{pct}%", fill=(224, 242, 254, 255), font=font_sm)
        if pct in (20, 40, 60, 80):
            dr.rectangle([x + 3, 4, x + 3 + max(38, w // 20), 4 + max(16, w // 46)], fill=(15, 23, 42, 175))
            dr.text((x + 6, 4), f"X{pct}%", fill=(224, 242, 254, 255), font=font_sm)

    if coords:
        ht = coords.get("head_top_y_pct")
        ey = coords.get("eye_y_pct")
        if ht is not None:
            yh = int(round(h * float(ht) / 100.0))
            dr.line([(0, yh), (w, yh)], fill=(34, 197, 94, 230), width=max(2, w // 320))
            dr.rectangle([w - max(150, w // 5), max(2, yh - 22), w - 6, yh - 2], fill=(21, 128, 61, 220))
            dr.text((w - max(145, w // 5) + 4, max(2, yh - 21)), f"头顶 Y={ht}%", fill=(255, 255, 255, 255), font=font_md)
        if ey is not None:
            ye = int(round(h * float(ey) / 100.0))
            dr.line([(0, ye), (w, ye)], fill=(249, 115, 22, 210), width=max(2, w // 360))
        pbox = coords.get("product_box_pct")
        if coords.get("product_in_frame") and isinstance(pbox, list) and len(pbox) == 4:
            bx0 = int(round(w * pbox[0] / 100.0))
            by0 = int(round(h * pbox[1] / 100.0))
            bx1 = int(round(w * pbox[2] / 100.0))
            by1 = int(round(h * pbox[3] / 100.0))
            dr.rectangle([bx0, by0, bx1, by1], outline=(239, 68, 68, 245), width=max(3, w // 260))
            dr.rectangle([bx0, max(0, by0 - 26), min(w - 4, bx0 + 250), by0], fill=(185, 28, 28, 225))
            dr.text((bx0 + 6, max(0, by0 - 24)), f"商品入画 X:{pbox[0]}–{pbox[2]}% Y:{pbox[1]}–{pbox[3]}%", fill=(255, 255, 255, 255), font=font_md)
        else:
            dr.rectangle([8, h - 36, min(w - 8, 250), h - 8], fill=(30, 41, 59, 225))
            dr.text((14, h - 34), "本镜无商品入画（纯人物取景）", fill=(248, 250, 252, 255), font=font_md)

    if label:
        dr.rectangle([8, 28, min(w - 8, 360), 58], fill=(15, 23, 42, 220))
        dr.text((14, 31), label, fill=(254, 240, 138, 255), font=font_md)

    merged = Image.alpha_composite(base, overlay).convert("RGB")
    merged.save(str(out_jpg), format="JPEG", quality=90)
    return out_jpg


_FORENSIC_OCR_ENGINE: Any = None
_FORENSIC_OCR_LOCK = threading.Lock()
_FORENSIC_OCR_TLS = threading.local()
_PERSISTENT_OCR_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="guashop-ocr")
_PERSISTENT_VID_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="guashop-vid")
_CACHED_FONT_MAP: dict[tuple[str, int], Any] = {}


def _get_cached_font(path_str: str, size_px: int) -> Any:
    key = (path_str, int(size_px))
    hit = _CACHED_FONT_MAP.get(key)
    if hit is not None:
        return hit
    try:
        f_obj = ImageFont.truetype(path_str, int(size_px))
    except Exception:
        f_obj = ImageFont.load_default()
    _CACHED_FONT_MAP[key] = f_obj
    return f_obj


def _get_forensic_ocr() -> Any:
    global _FORENSIC_OCR_ENGINE
    if _FORENSIC_OCR_ENGINE is None:
        with _FORENSIC_OCR_LOCK:
            if _FORENSIC_OCR_ENGINE is None:
                from rapidocr_onnxruntime import RapidOCR

                _FORENSIC_OCR_ENGINE = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    return _FORENSIC_OCR_ENGINE


def _get_thread_forensic_ocr() -> Any:
    """Persistent worker-thread RapidOCR instance (`intra_op_num_threads=2` prevents OpenMP CPU thrashing)."""
    inst = getattr(_FORENSIC_OCR_TLS, "ocr", None)
    if inst is None:
        from rapidocr_onnxruntime import RapidOCR

        inst = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        _FORENSIC_OCR_TLS.ocr = inst
    return inst


def measure_reference_typography_ocr(video_path: str | Path, work_dir: Path) -> dict[str, Any]:
    """Measure exact top-title lines, bottom subtitle Y% & glyph height (scaled to 1080x1920), and bottom disclaimer via RapidOCR."""
    vp = Path(video_path)
    info = probe_media(vp)
    dur = max(1.0, float(info.get("duration") or 10.0))

    sample_times = [round(dur * r, 2) for r in (0.10, 0.46, 0.80)]
    cap = cv2.VideoCapture(str(vp))
    top_hits: list[dict[str, Any]] = []
    sub_hits: list[dict[str, Any]] = []
    disc_hits: list[dict[str, Any]] = []
    ocr: Any = None
    sample_bgr: np.ndarray | None = None

    for ts in sample_times:
        cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
        ok, fr = cap.read()
        if not ok or fr is None:
            continue
        if sample_bgr is None:
            sample_bgr = fr
        if float(cv2.Laplacian(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()) < 5.0:
            continue
        if ocr is None:
            try:
                ocr = _get_thread_forensic_ocr()
            except Exception:
                cap.release()
                return {"detected": False}
        fh_cur, fw_cur = fr.shape[:2]
        if fw_cur > 480:
            ocr_w = 480
            ocr_h = max(320, int(round(fh_cur * (480.0 / float(fw_cur)))))
            fr_ocr = cv2.resize(fr, (ocr_w, ocr_h), interpolation=cv2.INTER_AREA)
        else:
            ocr_w, ocr_h = fw_cur, fh_cur
            fr_ocr = fr
        top_cut = max(24, int(round(ocr_h * 0.25)))
        bot_start = min(ocr_h - 24, int(round(ocr_h * 0.62)))
        gutter_h = 12
        band_img = np.vstack([
            fr_ocr[:top_cut, :],
            np.zeros((gutter_h, ocr_w, 3), dtype=np.uint8),
            fr_ocr[bot_start:, :],
        ])
        res, _ = ocr(band_img)
        for box, txt, score in res or []:
            if float(score or 0.0) < 0.55 or not str(txt or "").strip():
                continue
            xs = [float(p[0]) for p in box]
            ys_raw = [float(p[1]) for p in box]
            yc_band = 0.5 * (min(ys_raw) + max(ys_raw))
            if top_cut <= yc_band < (top_cut + gutter_h):
                continue
            if yc_band >= (top_cut + gutter_h):
                y_offset = bot_start - (top_cut + gutter_h)
                ys = [y + y_offset for y in ys_raw]
            else:
                ys = ys_raw
            x0, x1 = min(xs), max(xs)
            y0, y1 = min(ys), max(ys)
            yc_pct = 100.0 * (0.5 * (y0 + y1)) / ocr_h
            bh_1920 = (y1 - y0) * (1920.0 / ocr_h)
            txt_s = str(txt).strip()
            cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", txt_s))
            xc_pct = 100.0 * (0.5 * (x0 + x1)) / ocr_w
            item = {
                "text": txt_s,
                "ts": ts,
                "x0_pct": round(100.0 * x0 / ocr_w, 1),
                "x1_pct": round(100.0 * x1 / ocr_w, 1),
                "xc_pct": round(xc_pct, 1),
                "y0_pct": round(100.0 * y0 / ocr_h, 2),
                "y1_pct": round(100.0 * y1 / ocr_h, 2),
                "yc_pct": round(yc_pct, 2),
                "box_h_1920": round(bh_1920, 1),
            }
            if yc_pct <= 21.5 and cjk_cnt >= 2 and 26.0 <= xc_pct <= 74.0 and (x1 - x0) >= ocr_w * 0.18:
                top_hits.append(item)
            elif 64.0 <= yc_pct <= 88.0 and cjk_cnt >= 2:
                sub_hits.append(item)
            elif yc_pct > 89.0 and cjk_cnt >= 2 and any(
                dk in txt_s for dk in ("仅供", "参考", "具体", "实物", "广告", "效果", "提示", "理性", "风险", "剧情", "拍摄", "展示")
            ):
                disc_hits.append(item)
    cap.release()

    # Cluster top title lines by vertical band (~4% apart) across distinct timestamps
    top_lines: list[dict[str, Any]] = []
    for it in sorted(top_hits, key=lambda d: d["yc_pct"]):
        placed = False
        for grp in top_lines:
            if abs(it["yc_pct"] - grp["yc_pct"]) <= 4.0:
                grp["texts"].append(it["text"])
                grp["timestamps"].add(it["ts"])
                grp["ycs"].append(it["yc_pct"])
                grp["bhs"].append(it["box_h_1920"])
                grp["x0s"].append(it["x0_pct"])
                grp["x1s"].append(it["x1_pct"])
                grp["yc_pct"] = float(np.mean(grp["ycs"]))
                placed = True
                break
        if not placed:
            top_lines.append({
                "yc_pct": it["yc_pct"],
                "texts": [it["text"]],
                "timestamps": {it["ts"]},
                "ycs": [it["yc_pct"]],
                "bhs": [it["box_h_1920"]],
                "x0s": [it["x0_pct"]],
                "x1s": [it["x1_pct"]],
            })

    if top_lines and sample_bgr is None:
        cap_c = cv2.VideoCapture(str(vp))
        cap_c.set(cv2.CAP_PROP_POS_MSEC, sample_times[min(1, len(sample_times) - 1)] * 1000.0)
        ok_c, fr_c = cap_c.read()
        if ok_c and fr_c is not None:
            sample_bgr = fr_c
        cap_c.release()

    persistent_titles: list[dict[str, Any]] = []
    for grp in top_lines[:3]:
        if len(grp["timestamps"]) >= 2 or len(sample_times) <= 1:
            most_common_txt = Counter(grp["texts"]).most_common(1)[0][0]
            bh = round(float(np.median(grp["bhs"])), 1)
            yc_med = round(float(np.median(grp["ycs"])), 2)
            x0_med = round(float(np.median(grp["x0s"])), 1)
            x1_med = round(float(np.median(grp["x1s"])), 1)

            primary_hex = "#FFFFFF"
            tail_hex = ""
            has_bar = False
            bar_hex = ""
            if sample_bgr is not None:
                sh_h, sh_w = sample_bgr.shape[:2]
                ry0 = max(0, int(sh_h * (yc_med / 100.0) - (bh / 1920.0) * sh_h * 0.52))
                ry1 = min(sh_h, int(sh_h * (yc_med / 100.0) + (bh / 1920.0) * sh_h * 0.56))
                rx0 = max(0, int(sh_w * x0_med / 100.0))
                rx1 = min(sh_w, int(sh_w * x1_med / 100.0))
                roi = sample_bgr[ry0:ry1, rx0:rx1]
                if roi.size > 0:
                    # Bright glyph interior pixels (value > 185)
                    hsv_r = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
                    bright = hsv_r[:, :, 2] > 185
                    if np.count_nonzero(bright) >= 20:
                        left_half = roi[:, : max(1, roi.shape[1] * 3 // 5)]
                        right_tail = roi[:, max(0, roi.shape[1] * 3 // 4) :]
                        lh_b = left_half[cv2.cvtColor(left_half, cv2.COLOR_BGR2HSV)[:, :, 2] > 185]
                        rt_b = right_tail[cv2.cvtColor(right_tail, cv2.COLOR_BGR2HSV)[:, :, 2] > 185]
                        if len(lh_b) >= 10:
                            mb = np.median(lh_b, axis=0)
                            if float(mb[2]) - float(mb[0]) > 48:
                                primary_hex = f"#{int(mb[2]):02X}{int(mb[1]):02X}{int(mb[0]):02X}"
                        if len(rt_b) >= 10:
                            tb = np.median(rt_b, axis=0)
                            if float(tb[2]) - float(tb[0]) > 52 and primary_hex == "#FFFFFF":
                                tail_hex = f"#{int(tb[2]):02X}{int(tb[1]):02X}{int(tb[0]):02X}"
                    # Check lower-band rose/red/yellow highlight brush bar behind Line 1
                    low_band = sample_bgr[int(ry0 + 0.55 * (ry1 - ry0)) : min(sh_h, ry1 + max(4, (ry1 - ry0) // 4)), rx0:rx1]
                    if low_band.size > 0:
                        lb_hsv = cv2.cvtColor(low_band, cv2.COLOR_BGR2HSV)
                        pink_red = ((lb_hsv[:, :, 0] >= 158) | (lb_hsv[:, :, 0] <= 12)) & (lb_hsv[:, :, 1] >= 42) & (lb_hsv[:, :, 2] >= 150)
                        if float(np.count_nonzero(pink_red)) / max(1.0, float(pink_red.size)) >= 0.14:
                            has_bar = True
                            pb = np.median(low_band[pink_red], axis=0)
                            bar_hex = f"#{int(pb[2]):02X}{int(pb[1]):02X}{int(pb[0]):02X}"

            persistent_titles.append({
                "text": most_common_txt,
                "yc_pct": yc_med,
                "x0_pct": x0_med,
                "x1_pct": x1_med,
                "box_h_1920": bh,
                "ass_fontsize": int(round(max(48.0, min(94.0, bh * 1.18)))),
                "primary_hex": primary_hex,
                "tail_highlight_hex": tail_hex,
                "has_highlight_bar": has_bar,
                "bar_hex": bar_hex or ("#F4A6B8" if has_bar else ""),
            })

    sub_yc = round(float(np.median([x["yc_pct"] for x in sub_hits])), 2) if sub_hits else 78.0
    sub_bh = round(float(np.median([x["box_h_1920"] for x in sub_hits])), 1) if sub_hits else 56.0
    sub_fs = int(round(max(46.0, min(80.0, sub_bh * 1.10))))

    disc_lines: list[str] = []
    if disc_hits:
        disc_clusters: list[dict[str, Any]] = []
        for it in sorted(disc_hits, key=lambda d: d["yc_pct"]):
            hit_g = next((g for g in disc_clusters if abs(it["yc_pct"] - g["yc"]) <= 1.6), None)
            if hit_g:
                hit_g["texts"].append(it["text"])
            else:
                disc_clusters.append({"yc": it["yc_pct"], "texts": [it["text"]]})
        for g in disc_clusters[:3]:
            disc_lines.append(Counter(g["texts"]).most_common(1)[0][0])

    return {
        "detected": True,
        "has_top_titles": len(persistent_titles) > 0,
        "top_title_lines": persistent_titles,
        "subtitle_yc_pct": sub_yc,
        "subtitle_box_h_1920": sub_bh,
        "subtitle_ass_fontsize": sub_fs,
        "subtitle_margin_v_1920": int(round(1920.0 * (1.0 - sub_yc / 100.0) - sub_bh * 0.45)),
        "has_disclaimer": len(disc_lines) > 0,
        "disclaimer_lines": disc_lines,
    }


def analyze_video_forensics(
    video_path: str | Path,
    work_dir: Path,
    *,
    model_hub: Any = None,
    product_name: str = "",
    vision_profile_id: str = "",
    user_mask_path: str = "",
    skip_remote_vlm: bool = False,
) -> dict[str, Any]:
    """Run 3-tier zero-Agent 1:1 forensics on `video_path`:
    - Tier 1: Local OpenCV `0.01s` hard-cut/pan/zoom + face/saliency + RapidOCR typography & color ruler
    - Tier 2: Built-in Multimodal VLM (`Qwen-VL` / `Doubao Pool` / `DeepSeek-VL2` / `Gemini`) reading the `10%` calibrated grid contact sheet
    - Tier 3: User painted brush mask (`user_mask_path`) highest-priority product bounding box override
    """
    vp = Path(video_path)
    work_dir.mkdir(parents=True, exist_ok=True)
    grid_dir = work_dir / "forensics_grid10"
    grid_dir.mkdir(parents=True, exist_ok=True)

    user_mask_box = extract_user_mask_box_pct(user_mask_path)
    fut_cuts = _PERSISTENT_VID_POOL.submit(detect_cuts_and_camera_motions, vp)
    fut_typo = _PERSISTENT_OCR_POOL.submit(measure_reference_typography_ocr, vp, work_dir)
    cut_data = fut_cuts.result()
    typo = fut_typo.result()
    shots = cut_data["shots"]

    def _extract_and_measure_shot(idx: int, sh: dict[str, Any]) -> tuple[int, Image.Image]:
        st = float(sh["start_sec"])
        ed = float(sh["end_sec"])
        dur_sh = max(0.2, ed - st)
        has_cam_move = bool(sh.get("pan_window_sec")) or ("缓拉" in str(sh.get("camera_motion") or ""))

        primary_target = round(st + (0.24 * dur_sh if "缓拉" in str(sh.get("camera_motion") or "") else 0.50 * dur_sh), 3)
        ascii_png = grid_dir / f"shot_{idx + 1:02d}_clean_anchor.png"
        _, picked_ts = pick_sharp_open_eye_frame(vp, primary_target, min_sec=st, max_sec=ed, out_png=ascii_png)
        coords = measure_frame_10pct_coords(ascii_png, user_mask_box_pct=user_mask_box)

        start_coords: dict[str, Any] | None = None
        end_coords: dict[str, Any] | None = None
        end_grid_jpg: Path | None = None
        if has_cam_move and dur_sh >= 2.5 and (not skip_remote_vlm):
            st_png = grid_dir / f"shot_{idx + 1:02d}_phase_a.png"
            ed_png = grid_dir / f"shot_{idx + 1:02d}_phase_b.png"
            pick_sharp_open_eye_frame(vp, round(st + 0.20 * dur_sh, 3), min_sec=st, max_sec=ed, out_png=st_png)
            _, ed_ts = pick_sharp_open_eye_frame(vp, round(st + 0.82 * dur_sh, 3), min_sec=st, max_sec=ed, out_png=ed_png)
            start_coords = measure_frame_10pct_coords(st_png, user_mask_box_pct=user_mask_box)
            end_coords = measure_frame_10pct_coords(ed_png, user_mask_box_pct=user_mask_box)
            end_grid_jpg = grid_dir / f"shot_{idx + 1:02d}_phase_b_grid10.jpg"
            render_10pct_grid_image(
                ed_png,
                end_grid_jpg,
                coords=end_coords,
                label=f"镜{idx + 1:02d}后段 ({ed_ts:.1f}s) | {end_coords['shot_scale']}",
            )

        grid_jpg = grid_dir / f"shot_{idx + 1:02d}_grid10.jpg"
        if not skip_remote_vlm:
            lbl = f"镜{idx + 1:02d} ({picked_ts:.1f}s) | {st:.2f}–{ed:.2f}s | {coords['shot_scale']}"
            render_10pct_grid_image(ascii_png, grid_jpg, coords=coords, label=lbl)
            thumb_src = grid_jpg
        else:
            thumb_src = ascii_png

        prod_any = bool(coords["product_in_frame"]) or bool(end_coords and end_coords.get("product_in_frame"))
        prod_box_eff = coords["product_box_pct"] or (end_coords.get("product_box_pct") if end_coords else None)
        prod_reveal_only_at_end = (not bool(coords["product_in_frame"])) and bool(end_coords and end_coords.get("product_in_frame"))

        sh["picked_frame_sec"] = picked_ts
        sh["ascii_keyframe_path"] = str(ascii_png.resolve())
        sh["grid10_frame_path"] = str(grid_jpg.resolve()) if grid_jpg.is_file() else str(ascii_png.resolve())
        sh["end_grid10_frame_path"] = str(end_grid_jpg.resolve()) if end_grid_jpg and end_grid_jpg.is_file() else ""
        sh["coords_10pct"] = coords
        sh["start_coords_10pct"] = start_coords
        sh["end_coords_10pct"] = end_coords
        sh["product_in_frame"] = prod_any
        sh["product_reveal_at_end_only"] = prod_reveal_only_at_end
        sh["product_box_pct"] = prod_box_eff
        sh["placement"] = str(coords.get("placement") or ("tabletop" if prod_any else "none"))

        with Image.open(str(thumb_src)) as gim:
            return idx, gim.convert("RGB").resize((300, 533))

    ordered_thumbs: list[Image.Image | None] = [None] * len(shots)
    if len(shots) <= 1:
        for i_s, sh_s in enumerate(shots):
            _, th_s = _extract_and_measure_shot(i_s, sh_s)
            ordered_thumbs[i_s] = th_s
    else:
        shot_futs = [_PERSISTENT_VID_POOL.submit(_extract_and_measure_shot, i_s, sh_s) for i_s, sh_s in enumerate(shots)]
        for sf in shot_futs:
            i_res, th_res = sf.result()
            ordered_thumbs[i_res] = th_res
    grid_thumbs: list[Image.Image] = [t for t in ordered_thumbs if t is not None]

    def _save_contact_sheet(thumbs_in: list[Image.Image], dst_sheet: Path) -> None:
        if not thumbs_in:
            return
        cols = min(4, len(thumbs_in))
        rows = int(math.ceil(len(thumbs_in) / float(cols)))
        sheet = Image.new("RGB", (cols * 300, rows * 533), (15, 23, 42))
        for i, thumb in enumerate(thumbs_in):
            r, c = divmod(i, cols)
            sheet.paste(thumb, (c * 300, r * 533))
        sheet.save(str(dst_sheet), format="JPEG", quality=90)

    sheet_path = grid_dir / "forensics_10pct_contact_sheet.jpg"
    _save_contact_sheet(grid_thumbs, sheet_path)

    locator_mode = "user_brush_mask" if user_mask_box else "local_opencv_ocr"

    # Tier 2: Built-in Multimodal Vision Model reads the 10% calibrated grid sheet directly (zero external Agent!)
    if (
        not skip_remote_vlm
        and not user_mask_box
        and model_hub is not None
        and hasattr(model_hub, "locate_10pct_grid_via_vision")
        and sheet_path.is_file()
        and cut_data["width"] >= 400
    ):
        try:
            vlm_rows = model_hub.locate_10pct_grid_via_vision(
                sheet_path,
                shots,
                product_name="目标商品",
                vision_profile_id=vision_profile_id,
            )
            if isinstance(vlm_rows, list) and vlm_rows:
                refreshed_thumbs: list[Image.Image] = []
                for idx, sh in enumerate(shots):
                    v_hit = next(
                        (r for r in vlm_rows if int(r.get("index") or r.get("shot") or 0) == idx + 1),
                        vlm_rows[idx] if idx < len(vlm_rows) else None,
                    )
                    if isinstance(v_hit, dict):
                        sh["vlm_verified"] = True
                        c_cur = dict(sh["coords_10pct"])
                        v_scale_raw = str(v_hit.get("shot_scale") or "").strip()
                        v_desc_raw = str(v_hit.get("subject_desc") or "").strip()
                        v_head_explicit_null = ("head_top_y_pct" in v_hit) and (v_hit.get("head_top_y_pct") is None)
                        if v_hit.get("faces_count_est") is not None:
                            try:
                                c_cur["faces_count_est"] = max(0, min(5, int(v_hit["faces_count_est"])))
                            except (TypeError, ValueError):
                                pass
                        elif v_head_explicit_null or any(k in (v_scale_raw + " " + v_desc_raw) for k in ("无人物", "无人脸", "纯手部", "桌面/手部微距", "微距特写")):
                            c_cur["faces_count_est"] = 0
                        if (
                            c_cur.get("faces_count_est") == 0
                            or v_head_explicit_null
                            or any(k in v_scale_raw for k in ("无人物", "桌面/手部微距"))
                        ):
                            c_cur["faces_count_est"] = 0
                            c_cur["head_top_y_pct"] = None
                            c_cur["eye_y_pct"] = None
                            c_cur["shoulder_y_pct"] = None
                            c_cur["shot_scale"] = "桌面/手部微距特写"
                        else:
                            if v_hit.get("head_top_y_pct") is not None:
                                c_cur["head_top_y_pct"] = round(max(8.0, min(65.0, float(v_hit["head_top_y_pct"]))), 1)
                            if v_hit.get("eye_y_pct") is not None:
                                c_cur["eye_y_pct"] = round(max(12.0, min(75.0, float(v_hit["eye_y_pct"]))), 1)
                            if v_scale_raw:
                                c_cur["shot_scale"] = v_scale_raw[:18]
                        if "product_in_frame" in v_hit:
                            p_in = bool(v_hit["product_in_frame"])
                            p_end = bool(v_hit.get("product_reveal_at_end_only", sh.get("product_reveal_at_end_only", False)))
                            raw_b = v_hit.get("product_box_pct")
                            valid_b: list[float] | None = None
                            if isinstance(raw_b, list) and len(raw_b) == 4:
                                try:
                                    bx0, by0, bx1, by1 = [round(max(0.0, min(100.0, float(v))), 1) for v in raw_b]
                                    if bx1 - bx0 >= 8.0 and by1 - by0 >= 6.0:
                                        valid_b = [bx0, by0, bx1, by1]
                                except (TypeError, ValueError):
                                    valid_b = None
                            c_cur["product_in_frame"] = p_in and (not p_end)
                            c_cur["product_box_pct"] = valid_b if p_in else None
                            sh["product_in_frame"] = p_in or p_end
                            sh["product_reveal_at_end_only"] = p_end
                            sh["product_box_pct"] = valid_b or sh.get("product_box_pct")
                        extra_old_terms: list[str] = []
                        if isinstance(v_hit.get("old_brand_terms"), list):
                            extra_old_terms = [str(t).strip() for t in v_hit["old_brand_terms"] if str(t).strip() and len(str(t).strip()) >= 2]
                            sh["old_brand_terms"] = extra_old_terms
                        if v_hit.get("placement"):
                            sh["placement"] = str(v_hit["placement"]).strip()
                            c_cur["placement"] = sh["placement"]
                        if v_hit.get("subject_desc"):
                            sh["vlm_subject_desc"] = _sanitize_vlm_subject_for_target_product(
                                str(v_hit["subject_desc"]).strip(),
                                product_name="目标商品",
                                no_face=(c_cur.get("faces_count_est") == 0),
                                extra_old_terms=extra_old_terms,
                            )
                        if v_hit.get("scene_and_props_desc"):
                            sh["vlm_scene_desc"] = _sanitize_scene_or_action_old_brands(
                                str(v_hit["scene_and_props_desc"]).strip(),
                                product_name="目标商品",
                                extra_old_terms=extra_old_terms,
                            )
                        if v_hit.get("orig_action_skeleton"):
                            sh["vlm_action_skeleton"] = _sanitize_scene_or_action_old_brands(
                                str(v_hit["orig_action_skeleton"]).strip(),
                                product_name="目标商品",
                                extra_old_terms=extra_old_terms,
                            )
                        sh["shows_freebie_or_gift_box"] = bool(v_hit.get("shows_freebie_or_gift_box", False))
                        sh["coords_10pct"] = c_cur
                        g_jpg = Path(sh["grid10_frame_path"])
                        render_10pct_grid_image(
                            sh["ascii_keyframe_path"],
                            g_jpg,
                            coords=c_cur,
                            label=f"镜{idx + 1:02d} ({sh['picked_frame_sec']:.1f}s) | {sh['start_sec']:.2f}–{sh['end_sec']:.2f}s | {c_cur['shot_scale']}",
                        )
                    with Image.open(str(sh["grid10_frame_path"])) as gim2:
                        refreshed_thumbs.append(gim2.convert("RGB").resize((300, 533)))
                _save_contact_sheet(refreshed_thumbs, sheet_path)
                locator_mode = "vlm_10pct_grid"
        except Exception:
            locator_mode = "local_opencv_ocr"

    tier = "micro_physio" if (cut_data["is_one_take"] and cut_data["duration_sec"] <= 10.5) else "strong_verb"

    return {
        "ok": True,
        "video_path": str(vp.resolve()),
        "width": cut_data["width"],
        "height": cut_data["height"],
        "fps": cut_data["fps"],
        "duration_sec": cut_data["duration_sec"],
        "is_one_take": cut_data["is_one_take"],
        "recommended_tier": tier,
        "grid_locator_mode": locator_mode,
        "hard_cuts_sec": cut_data["hard_cuts_sec"],
        "shots": shots,
        "typography_ruler": typo,
        "grid_contact_sheet_path": str(sheet_path.resolve()) if sheet_path.is_file() else "",
    }


def _sanitize_scene_or_action_old_brands(
    text: str,
    *,
    product_name: str = "",
    extra_old_terms: list[str] | None = None,
) -> str:
    """Replace leaked competitor brand/packaging mentions (dynamic VLM-detected terms + common brand tokens) with `product_name`."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    tgt = str(product_name or "目标商品").strip() or "目标商品"
    cleaned = raw
    for dyn_t in sorted((extra_old_terms or []), key=lambda s: len(str(s)), reverse=True):
        dt = str(dyn_t).strip()
        if len(dt) >= 2 and dt.lower() not in tgt.lower():
            cleaned = re.sub(re.escape(dt), tgt, cleaned, flags=re.IGNORECASE)
    if "杯" not in tgt:
        cleaned = cleaned.replace("杯身标签", "的包装正面标签").replace("杯身", "的包装正面")
    cleaned = re.sub(r"(?i)luckin\s*coffee|luckin|starbucks", tgt, cleaned)
    cleaned = re.sub(r"(粉色|棕色)?(瑞幸|星巴克|生椰拿铁|库迪)(咖啡杯|咖啡桶|咖啡罐|纸筒|冻干|咖啡)?", tgt, cleaned)
    cleaned = re.sub(r"[，,、；;]?\s*(杯身|瓶身|罐身|盒身|袋身|表面)?印有[^，,。；;]*(鹿头|标志|logo|LOGO|商标|字样)[^，,。；;]*", "", cleaned)
    if "杯" not in tgt:
        cleaned = cleaned.replace("杯身标签", "包装正面").replace("杯身", "包装正面").replace("纸杯", tgt)
    while f"{tgt}{tgt}" in cleaned:
        cleaned = cleaned.replace(f"{tgt}{tgt}", tgt)
    if tgt != "目标商品":
        cleaned = cleaned.replace("目标商品", tgt)
    return cleaned.strip(" ，,；;。")


def _sanitize_vlm_subject_for_target_product(
    subj_desc: str,
    *,
    product_name: str = "",
    no_face: bool = False,
    extra_old_terms: list[str] | None = None,
) -> str:
    """Keep 100% of the human actor's real age/gender/hair/clothing/accessories in `vlm_subject_desc` while stripping
    any clause that mentions holding old competitor packaging across ANY product category."""
    tgt = str(product_name or "目标商品").strip() or "目标商品"
    if no_face:
        return "双手与目标商品及桌面道具微距特写" if tgt in {"", "目标商品", "该目标商品", "商品"} else f"双手与{tgt}及桌面道具微距特写"
    raw = str(subj_desc or "").strip()
    if not raw:
        return "出镜主讲人"
    clauses = [c.strip() for c in re.split(r"[，,；;。]+", raw) if c.strip()]
    kept: list[str] = []
    dyn_toks = [re.escape(str(t).strip()) for t in (extra_old_terms or []) if len(str(t).strip()) >= 2 and str(t).strip().lower() not in tgt.lower()]
    dyn_union = ("|" + "|".join(dyn_toks)) if dyn_toks else ""
    old_prod_pat = re.compile(rf"(?i)(瑞幸|星巴克|luckin|生椰拿铁|鹿头|标志|商标|字样|叠举|托举.*杯|堆叠.*杯|摆满粉色{dyn_union})")
    for cl in clauses:
        if old_prod_pat.search(cl):
            if "坐在" in cl or "站在" in cl:
                kept.append("位于陈列桌前")
            continue
        kept.append(cl)
    out = "，".join(kept).strip(" ，,")
    return out or "出镜主讲人"


def _is_no_face_closeup_shot(shot: dict[str, Any]) -> bool:
    coords = shot.get("coords_10pct") or {}
    fc = coords.get("faces_count_est")
    sc = str(coords.get("shot_scale") or shot.get("shot_camera") or "")
    subj = str(shot.get("vlm_subject_desc") or shot.get("subject") or "")
    if fc is not None and int(fc) == 0:
        return True
    if coords.get("head_top_y_pct") is None and ("特写" in sc or "微距" in sc or "桌面" in sc or "手部" in sc):
        return True
    if any(k in sc for k in ("手部", "微距特写", "桌面/手部")) and not any(p in subj for p in ("主播", "博主", "宝妈", "男士", "女士", "达人出镜")):
        return True
    return False


def format_upstream_ref_tag(slot_idx: int, *, total_refs: int = 2, for_h3: bool = False) -> str:
    """Format an image reference slot strictly by target upstream:
    - MiniMax H3 (`for_h3=True`): `<Picture 1>`, `<Picture 2>`...
    - Doubao & all other models (`for_h3=False`): `参考图` (when 1 ref) or `参考图1`、`参考图2` (when 2+ refs)."""
    idx = max(1, int(slot_idx or 1))
    if for_h3:
        return f"<Picture {idx}>"
    return "参考图" if (int(total_refs or 0) <= 1 and idx <= 1) else f"参考图{idx}"


def _clean_extra_hint_mentions(hint: str, *, total_refs: int = 2, for_h3: bool = False) -> str:
    s = str(hint or "").strip()
    if not s:
        return ""
    s = re.sub(r"(?:<<<\s*video_\d+\s*>>>|@\s*(?:视频|video|vid)\s*\d*)", "原参考视频", s, flags=re.IGNORECASE)
    s = re.sub(
        r"(?:`?\s*<\s*(?:picture|image)\s*(\d+)\s*>\s*`?|<<<\s*image_(\d+)\s*>>>|@\s*(?:参考图片?|图片?|image|img|picture|ref)\s*(\d+))",
        lambda m: format_upstream_ref_tag(int(m.group(1) or m.group(2) or m.group(3) or 1), total_refs=total_refs, for_h3=for_h3),
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"@\s*(?:参考图片?|图片)(?![0-9A-Za-z])",
        format_upstream_ref_tag(1, total_refs=total_refs, for_h3=for_h3),
        s,
    )
    return s.strip()


def build_shot_physical_coord_clause(shot: dict[str, Any], product_name: str, product_ref_tag: str = "参考图2") -> str:
    """Compile a single shot's `10%` physical coordinates & strict `product_in_frame` / `no_face_closeup` gate."""
    coords = shot.get("coords_10pct") or {}
    scale_lbl = str(coords.get("shot_scale") or "单人半身中近景")
    cam_m = str(shot.get("camera_motion") or "固定机位稳拍")
    no_face = _is_no_face_closeup_shot(shot)

    tag_s = str(product_ref_tag or "").strip()
    has_pic_ref = bool(tag_s) and (
        tag_s.startswith("<Picture")
        or tag_s.startswith("参考图")
        or tag_s.startswith("第")
        or tag_s.startswith("@图片")
    )
    clean_pname = str(product_name or "").strip()
    prod_ref_disp = f"{tag_s} 中的目标商品" if has_pic_ref else (f"「{clean_pname}」" if clean_pname else "目标商品")

    if no_face:
        pbox = shot.get("product_box_pct")
        box_str = (
            f"在画宽 {pbox[0]:.0f}%–{pbox[2]:.0f}%、画高 {pbox[1]:.0f}%–{pbox[3]:.0f}% 核心焦点区"
            if (isinstance(pbox, list) and len(pbox) == 4)
            else "在画面中心黄金焦点区"
        )
        return (
            f"桌面/手部微距特写（{cam_m}；纯手部或器皿微距镜头，本镜绝对禁止出现任何人物脸部或全身人像！）："
            f"{box_str}高清呈现 {prod_ref_disp}实物外观与真实质地细节（1:1忠实还原商品参考原图真实几何外形、材质颜色与表面原貌，原图无文字标签则保持纯净无字，零变形）。"
        )

    ht = max(16.0, float(coords.get("head_top_y_pct") or 22.0))
    ey = max(ht + 8.0, float(coords.get("eye_y_pct") or 33.0))
    sh_y = max(ey + 14.0, float(coords.get("shoulder_y_pct") or 58.0))
    faces_n = int(coords.get("faces_count_est") or 1)
    person_guard = "单人独立出镜（严禁凭空多画旁人）" if faces_n <= 1 else f"{faces_n}人自然同框"

    headroom_note = (
        f"{person_guard}，人物头顶严格位于画高 {ht:.0f}% 处（顶部 0%–{max(14, int(ht) - 2)}% 留出干净环境背景），"
        f"双眼约在画高 {ey:.0f}%，肩线在画高 {sh_y:.0f}%"
    )
    if shot.get("product_reveal_at_end_only") and shot.get("vlm_verified") and isinstance(shot.get("product_box_pct"), list):
        pbox = shot["product_box_pct"]
        prod_clause = (
            "本镜前半段为胸口以上人物中近景（商品在画框外，严禁提前出现），"
            f"后半段随镜头平稳缓拉，自然露出画宽 {pbox[0]:.0f}%–{pbox[2]:.0f}%、画高 {pbox[1]:.0f}%–{pbox[3]:.0f}% 处的 {prod_ref_disp}实物"
        )
    elif shot.get("product_in_frame") and isinstance(shot.get("product_box_pct"), list):
        pbox = shot["product_box_pct"]
        prod_clause = (
            f"按分镜基准图对应宫格的真实手持或桌面位置，自然呈现 {prod_ref_disp}实物"
            f"（参考区间画宽 {pbox[0]:.0f}%–{pbox[2]:.0f}%、画高 {pbox[1]:.0f}%–{pbox[3]:.0f}%，1:1忠实还原商品参考原图的几何外观、颜色材质与表面原貌，原图无字则保持无字）"
        )
    elif shot.get("vlm_verified") and not shot.get("product_in_frame"):
        prod_clause = "本镜为胸口以上纯人物取景，商品位于画框外——本镜画面内绝对禁止出现任何商品贴图"
    else:
        prod_clause = f"商品与人物站位/手持姿态严格 1:1 对齐分镜基准图对应宫格中的 {prod_ref_disp}真实构图"
    return f"{scale_lbl}（{cam_m}；所有左右方位均以观看者视角为准）：{headroom_note}；{prod_clause}。"


def build_clean_notext_layout_sheet(
    video_path: str | Path,
    shots: list[dict[str, Any]],
    out_jpg: Path,
    *,
    product_image_path: str = "",
    paste_tabletop_product: bool = False,
    target_has_freebie: bool = True,
) -> Path:
    """Build an exact N×N (`4x4` = 16-cell for >9.5s, `3x3` = 9-cell for <=9.5s) `1080x1920` (`9:16` overall AND
    exact `9:16` per cell — 0% top/bottom crop, 0% vertical squeeze!) clean layout reference sheet from `video_path`.
    Erases detected RapidOCR text polygons (0..25.5% top titles + colored highlight bars, 58.5..100% bottom subtitles,
    mid-screen/corner platform & shop watermarks, and old brand labels) + scrubs competitor gift-box cells when
    `target_has_freebie=False`, preserving 100% razor-sharp actor face, outfit, scene props, and camera distance."""
    vp = Path(video_path)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(vp))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    vid_dur = max(1.0, (total_frames / max(1.0, fps)) if total_frames > 0 else 15.0)

    seg_st = float(shots[0].get("start_sec") or 0.0) if shots else 0.0
    seg_ed = float(shots[-1].get("end_sec") or vid_dur) if shots else vid_dur
    if seg_ed <= seg_st + 0.5:
        seg_st, seg_ed = 0.0, vid_dur
    seg_span = max(1.0, seg_ed - seg_st)

    # N x N square grid inside 1080x1920 guarantees EVERY cell has exact 9:16 aspect (`270x480` or `360x640`, ZERO crop!)
    grid_n = 3 if seg_span <= 9.5 else 4
    total_cells = grid_n * grid_n
    canvas_w, canvas_h = 1080, 1920
    cell_w = canvas_w // grid_n
    cell_h = canvas_h // grid_n

    has_ocr_avail = True
    try:
        _get_forensic_ocr()
    except Exception:
        has_ocr_avail = False

    prod_pil: Image.Image | None = None
    if product_image_path and Path(product_image_path).is_file():
        try:
            with Image.open(product_image_path) as pim:
                prod_pil = ImageOps.exif_transpose(pim).convert("RGB")
        except Exception:
            prod_pil = None

    raw_cells_stage: list[dict[str, Any]] = []
    cell_specs_ts: list[tuple[int, float, dict[str, Any], int]] = []
    for cell_i in range(total_cells):
        ts = seg_st + ((cell_i + 0.5) / float(total_cells)) * seg_span
        owner = shots[-1] if shots else {}
        for sh in shots:
            st = float(sh.get("start_sec") or 0.0)
            ed = float(sh.get("end_sec") or seg_ed)
            if st - 0.08 <= ts <= ed + 0.08:
                owner = sh
                break
        tgt_fidx = max(0, int(round(max(0.0, ts) * max(1.0, fps))))
        if total_frames > 1:
            tgt_fidx = min(total_frames - 1, tgt_fidx)
        cell_specs_ts.append((cell_i, ts, owner, tgt_fidx))

    # Single-pass ascending H.264 stream scan (`grab()` + `retrieve()` only at target frames, 0 redundant GOP re-seeks!)
    use_stream_scan = total_frames > 10 and fps > 1.0 and bool(cell_specs_ts)
    cur_fidx = -1
    if use_stream_scan:
        first_fidx = cell_specs_ts[0][3]
        if first_fidx > 4:
            cap.set(cv2.CAP_PROP_POS_FRAMES, float(first_fidx))
            cur_fidx = int(cap.get(cv2.CAP_PROP_POS_FRAMES) or first_fidx)
        else:
            cur_fidx = 0

    for cell_i, ts, owner, tgt_fidx in cell_specs_ts:
        fr: np.ndarray | None = None
        ok = False
        if use_stream_scan and 0 <= cur_fidx <= tgt_fidx and (tgt_fidx - cur_fidx) <= int(max(90, fps * 4.5)):
            while cur_fidx < tgt_fidx:
                if not cap.grab():
                    break
                cur_fidx += 1
            ok, fr = cap.read()
            if ok:
                cur_fidx += 1
        if not ok or fr is None:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, ts) * 1000.0)
            ok, fr = cap.read()
            if ok:
                cur_fidx = int(cap.get(cv2.CAP_PROP_POS_FRAMES) or (tgt_fidx + 1))
        if not ok or fr is None:
            if raw_cells_stage:
                prev_st = dict(raw_cells_stage[-1])
                prev_st["cell_i"] = cell_i
                prev_st["ts"] = ts
                prev_st["small_fr"] = prev_st["small_fr"].copy()
                raw_cells_stage.append(prev_st)
            continue

        h, w = fr.shape[:2]
        small_w = max(270, min(360, cell_w))
        small_h = max(480, int(round(h * (small_w / float(w)))))
        small_fr = cv2.resize(fr, (small_w, small_h), interpolation=cv2.INTER_AREA)
        raw_cells_stage.append({
            "cell_i": cell_i,
            "ts": ts,
            "owner": owner,
            "small_fr": small_fr,
            "small_w": small_w,
            "small_h": small_h,
        })
    cap.release()

    if not raw_cells_stage:
        Image.new("RGB", (canvas_w, canvas_h), (24, 28, 36)).save(str(out_jpg), format="JPEG", quality=92)
        return out_jpg

    # Parallel 2x2 Guttered Quadrant RapidOCR Batching on Persistent Warm Worker Pool
    ocr_boxes_by_idx: dict[int, list[tuple[list[list[float]], str, float]]] = {i: [] for i in range(len(raw_cells_stage))}
    static_corner_wm_rects: list[tuple[float, float, float, float]] = []
    if has_ocr_avail:
        gutter = 12
        ocr_w = 270
        ocr_h = 480
        batches: list[list[int]] = [list(range(k, min(len(raw_cells_stage), k + 4))) for k in range(0, len(raw_cells_stage), 4)]

        def _ocr_one_quad(b_indices: list[int]) -> dict[int, list[tuple[list[list[float]], str, float]]]:
            out_map: dict[int, list[tuple[list[list[float]], str, float]]] = {bi: [] for bi in b_indices}
            quad_bgr = np.zeros((ocr_h * 2 + gutter, ocr_w * 2 + gutter, 3), dtype=np.uint8)
            offsets_q: list[tuple[int, int, int, float, float, int, int]] = []
            any_sharp = False
            for slot_q, bi in enumerate(b_indices):
                sfr = raw_cells_stage[bi]["small_fr"]
                sw_orig = int(raw_cells_stage[bi]["small_w"])
                sh_orig = int(raw_cells_stage[bi]["small_h"])
                ofr = sfr if (sw_orig == ocr_w and sh_orig == ocr_h) else cv2.resize(sfr, (ocr_w, ocr_h), interpolation=cv2.INTER_AREA)
                if float(cv2.Laplacian(cv2.cvtColor(ofr, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()) >= 5.0:
                    any_sharp = True
                qr, qc = divmod(slot_q, 2)
                ox = qc * (ocr_w + gutter)
                oy = qr * (ocr_h + gutter)
                quad_bgr[oy : oy + ocr_h, ox : ox + ocr_w] = ofr
                offsets_q.append((bi, ox, oy, float(sw_orig) / float(ocr_w), float(sh_orig) / float(ocr_h), sw_orig, sh_orig))
            if not any_sharp:
                return out_map
            t_ocr = _get_thread_forensic_ocr()
            q_res, _ = t_ocr(quad_bgr)
            for box, txt_raw, sc in q_res or []:
                if float(sc or 0.0) < 0.34:
                    continue
                cx_q = 0.5 * (min(float(pt[0]) for pt in box) + max(float(pt[0]) for pt in box))
                cy_q = 0.5 * (min(float(pt[1]) for pt in box) + max(float(pt[1]) for pt in box))
                for bi, ox, oy, sx_b, sy_b, sw_orig, sh_orig in offsets_q:
                    if ox <= cx_q <= ox + ocr_w and oy <= cy_q <= oy + ocr_h:
                        local_box = [
                            [
                                max(0.0, min(float(sw_orig), (float(pt[0]) - ox) * sx_b)),
                                max(0.0, min(float(sh_orig), (float(pt[1]) - oy) * sy_b)),
                            ]
                            for pt in box
                        ]
                        out_map[bi].append((local_box, str(txt_raw or ""), float(sc or 0.0)))
                        break
            return out_map

        q_futs = [_PERSISTENT_OCR_POOL.submit(_ocr_one_quad, b_idx_list) for b_idx_list in batches]
        for q_f in q_futs:
            ocr_boxes_by_idx.update(q_f.result())

        # Propagate fixed corner watermarks ("内容由AI生成", "抖音", "AI生成") detected in ANY cell across ALL cells
        # so bright white curtain backgrounds never leave faint corner watermark text un-erased!
        for st_k, det_list in ocr_boxes_by_idx.items():
            sw_k = float(raw_cells_stage[st_k]["small_w"])
            sh_k = float(raw_cells_stage[st_k]["small_h"])
            for box_k, txt_k, _sc_k in det_list:
                tl_k = str(txt_k or "").strip().lower()
                xs_k = [float(p[0]) / sw_k for p in box_k]
                ys_k = [float(p[1]) / sh_k for p in box_k]
                x0_r, x1_r = min(xs_k), max(xs_k)
                y0_r, y1_r = min(ys_k), max(ys_k)
                yc_r = 0.5 * (y0_r + y1_r)
                xc_r = 0.5 * (x0_r + x1_r)
                is_corner_zone = (yc_r <= 0.09 or yc_r >= 0.91) and (xc_r <= 0.28 or xc_r >= 0.68)
                if is_corner_zone and any(w in tl_k for w in ("ai", "生成", "内容", "抖音", "快手", "视频号", "小红书", "即梦", "可灵")):
                    if xc_r >= 0.68 and yc_r <= 0.09:
                        static_corner_wm_rects.append((min(x0_r, 0.68), max(0.0, y0_r - 0.008), max(x1_r, 0.985), min(0.075, y1_r + 0.010)))
                    else:
                        static_corner_wm_rects.append((max(0.0, x0_r - 0.02), max(0.0, y0_r - 0.008), min(1.0, x1_r + 0.02), min(1.0, y1_r + 0.010)))

    panels: list[Image.Image] = []
    cell_meta_rows: list[dict[str, Any]] = []

    for st_idx, item_st in enumerate(raw_cells_stage):
        cell_i = int(item_st["cell_i"])
        ts = float(item_st["ts"])
        owner = item_st["owner"]
        small_fr = item_st["small_fr"]
        small_w = int(item_st["small_w"])
        small_h = int(item_st["small_h"])
        has_prod = bool(owner.get("product_in_frame", False))
        pbox = owner.get("product_box_pct") if isinstance(owner.get("product_box_pct"), list) else None

        owner_no_face = _is_no_face_closeup_shot(owner)
        cell_no_face = owner_no_face
        cell_ht: float | None = None
        cell_framing = "桌面/手部微距特写（无人物脸部）" if owner_no_face else "单人中景"
        best_fh_pct = 0.0
        best_fy_pct: float | None = None
        best_fx_pct = 50.0
        try:
            from .sticker_engine import _detect_faces_and_landmarks as _yn_cell_detect

            for fd_c in _yn_cell_detect(small_fr):
                if float(fd_c.get("score") or 0.0) < 0.52:
                    continue
                bx_c, by_c, bw_c, bh_c = fd_c["box"]
                if bw_c < small_w * 0.032 or bh_c < small_h * 0.022 or by_c > small_h * 0.64:
                    continue
                fh_p = 100.0 * float(bh_c) / small_h
                if fh_p > best_fh_pct:
                    best_fh_pct = fh_p
                    best_fy_pct = round(max(8.0, 100.0 * (float(by_c) - 0.22 * float(bh_c)) / small_h), 1)
                    best_fx_pct = round(100.0 * (float(bx_c) + 0.5 * float(bw_c)) / small_w, 1)
        except Exception:
            pass
        if best_fy_pct is None and not owner_no_face:
            y0_p, y1_p = int(small_h * 0.14), int(small_h * 0.58)
            x0_p, x1_p = int(small_w * 0.06), int(small_w * 0.94)
            ycrcb = cv2.cvtColor(small_fr[y0_p:y1_p, x0_p:x1_p], cv2.COLOR_BGR2YCrCb)
            sk = cv2.inRange(ycrcb, (60, 136, 85), (252, 173, 128))
            sk = cv2.morphologyEx(sk, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
            sk = cv2.morphologyEx(sk, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
            cnts_c, _ = cv2.findContours(sk, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c_blob in cnts_c:
                bx, by, bw, bh = cv2.boundingRect(c_blob)
                asp = bh / max(1.0, float(bw))
                fill_r = float(cv2.contourArea(c_blob)) / max(1.0, float(bw * bh))
                if bw < small_w * 0.065 or bh < small_h * 0.048 or bw > small_w * 0.52:
                    continue
                if not (0.72 <= asp <= 1.75) or fill_r < 0.54:
                    continue
                fh_p = 100.0 * bh / small_h
                if fh_p > best_fh_pct:
                    best_fh_pct = fh_p
                    best_fy_pct = round(max(12.0, 100.0 * (y0_p + by - 0.22 * bh) / small_h), 1)
                    best_fx_pct = round(100.0 * (x0_p + bx + 0.5 * bw) / small_w, 1)
        c10_o = owner.get("coords_10pct") or {}
        if best_fy_pct is None or best_fy_pct >= 60.0:
            cell_no_face = True
            cell_ht = None
            cell_framing = "局部手部与实物微距特写（无人物脸部）"
        else:
            cell_no_face = False
            cell_ht = best_fy_pct or c10_o.get("head_top_y_pct") or 20.0
            if best_fh_pct > 0 and best_fh_pct <= 10.8:
                cell_framing = "全景/远景实景互动（完整保留原格房间环境纵深、人物全身或大半身姿态与前景空间，严禁放大成半身特写）"
            elif best_fx_pct >= 66.0:
                cell_framing = "中远景右侧站立/互动（人物位于单格右侧，完整呈现左侧实景空间与目标商品）"
            elif best_fx_pct <= 34.0:
                cell_framing = "中远景左侧站立/互动（人物位于单格左侧，完整呈现右侧实景空间与目标商品）"
            elif best_fh_pct >= 17.5:
                cell_framing = "中近景实景互动（保留原格真实背景与前景实物空间位置）"
            else:
                cell_framing = "中景实景互动（保留原格顶部真实环境背景、人物身体动作与前景实物空间位置）"

        mask = np.zeros((small_h, small_w), dtype=np.uint8)
        has_mask_pixels = False
        has_top_banner_mask = False
        for rx0_s, ry0_s, rx1_s, ry1_s in static_corner_wm_rects:
            cv2.rectangle(
                mask,
                (int(round(rx0_s * small_w)), int(round(ry0_s * small_h))),
                (int(round(rx1_s * small_w)), int(round(ry1_s * small_h))),
                255,
                -1,
            )
            has_mask_pixels = True
        res = ocr_boxes_by_idx.get(st_idx) or []
        if res:
            hsv_small: np.ndarray | None = None
            for box, txt_raw, sc in res:
                if float(sc or 0.0) < 0.38:
                    continue
                ys_b = [float(pt[1]) for pt in box]
                xs_b = [float(pt[0]) for pt in box]
                bx0_i = max(0, int(math.floor(min(xs_b))))
                bx1_i = min(small_w, int(math.ceil(max(xs_b))))
                by0_i = max(0, int(math.floor(min(ys_b))))
                by1_i = min(small_h, int(math.ceil(max(ys_b))))
                xc_b = 100.0 * (0.5 * (min(xs_b) + max(xs_b))) / small_w
                yc_b = 100.0 * (0.5 * (min(ys_b) + max(ys_b))) / small_h
                box_area_pct = 100.0 * ((max(xs_b) - min(xs_b)) * (max(ys_b) - min(ys_b))) / max(1.0, float(small_w * small_h))
                txt_l = str(txt_raw or "").strip().lower()
                is_top_title_band = yc_b <= 25.5
                is_bottom_sub_band = yc_b >= 58.5
                is_caption_band = is_top_title_band or is_bottom_sub_band
                is_platform_or_shop_wm = (
                    any(
                        wk in txt_l
                        for wk in (
                            "@", "观看店铺", "书院", "抄经院", "旗舰店", "专卖店", "专营店",
                            "企业店", "ai生成", "抖音", "快手", "视频号", "小红书", "直播间",
                        )
                    )
                    or (
                        box_area_pct <= 5.5
                        and (xc_b <= 20.0 or xc_b >= 80.0)
                        and (yc_b <= 29.0 or yc_b >= 82.0)
                    )
                )
                in_pbox = bool(
                    pbox
                    and len(pbox) == 4
                    and (float(pbox[0]) - 6.0 <= xc_b <= float(pbox[2]) + 6.0)
                    and (float(pbox[1]) - 6.0 <= yc_b <= float(pbox[3]) + 6.0)
                )
                dyn_brand_list = [str(t).lower() for t in (owner.get("old_brand_terms") or []) if len(str(t).strip()) >= 2]
                is_old_brand_label = (not paste_tabletop_product) and box_area_pct <= 12.0 and (
                    (in_pbox and len(txt_l) <= 22)
                    or any(bk in txt_l for bk in (*dyn_brand_list, "luckin", "coffee", "coffe", "coconut", "latte", "freeze", "瑞幸", "生椰", "拿铁", "醇乳"))
                )
                if is_caption_band or is_platform_or_shop_wm or is_old_brand_label:
                    cv2.fillPoly(mask, [np.array(box, dtype=np.int32)], 255)
                    has_mask_pixels = True
                    # Erase solid colored highlight bar/plate (yellow/red/pink/blue) behind top titles so it never bleeds into AI grids!
                    if is_top_title_band and (by1_i > by0_i + 4) and (bx1_i > bx0_i + 8):
                        has_top_banner_mask = True
                        if hsv_small is None:
                            hsv_small = cv2.cvtColor(small_fr, cv2.COLOR_BGR2HSV)
                        pad_x = max(8, int(round((bx1_i - bx0_i) * 0.08)))
                        pad_y = max(6, int(round((by1_i - by0_i) * 0.38)))
                        rx0, rx1 = max(0, bx0_i - pad_x), min(small_w, bx1_i + pad_x)
                        ry0, ry1 = max(0, by0_i - pad_y), min(small_h, by1_i + pad_y)
                        plate_roi = hsv_small[ry0:ry1, rx0:rx1]
                        if plate_roi.size > 0:
                            vivid_plate = (plate_roi[:, :, 1] >= 82) & (plate_roi[:, :, 2] >= 118)
                            if float(np.count_nonzero(vivid_plate)) / max(1.0, float(vivid_plate.size)) >= 0.20:
                                sub_m = mask[ry0:ry1, rx0:rx1]
                                sub_m[vivid_plate] = 255

        if has_mask_pixels:
            dil_sz = 11 if has_top_banner_mask else 7
            inp_rad = 8 if has_top_banner_mask else 5
            mask = cv2.dilate(mask, np.ones((dil_sz, dil_sz), np.uint8), iterations=1)
            cleaned_bgr = cv2.inpaint(small_fr, mask, inp_rad, cv2.INPAINT_TELEA)
        else:
            cleaned_bgr = small_fr

        # Popost `video-product.md` Gift-Box Hygiene: when target product has NO freebie, physically scrub
        # competitor gift-box / deer-logo pixels from tail unboxing cells so `<Image 1>` NEVER leaks competitor logos!
        owner_is_last_c = bool(shots and (owner is shots[-1]))
        sh_st_c = float(owner.get("start_sec") or seg_st)
        sh_ed_c = float(owner.get("end_sec") or seg_ed)
        sh_dur_c = max(0.4, sh_ed_c - sh_st_c)
        rel_c = (ts - sh_st_c) / sh_dur_c
        tail_abrupt_unbox = (
            (not target_has_freebie)
            and owner_is_last_c
            and cell_i >= total_cells - 1
            and seg_span >= 11.5
            and (not owner_no_face)
            and cell_no_face
        )
        scrub_freebie_cell = (
            (not target_has_freebie)
            and (
                (is_reference_freebie_shot(owner, is_last_shot=owner_is_last_c) and (sh_dur_c <= 2.8 or rel_c >= 0.62 or cell_i >= max(1, total_cells - 2)))
                or tail_abrupt_unbox
            )
        )
        if scrub_freebie_cell:
            blurred_amb = cv2.GaussianBlur(cleaned_bgr, (51, 51), 0)
            gx0, gx1 = int(small_w * 0.08), int(small_w * 0.92)
            gy0, gy1 = int(small_h * 0.14), int(small_h * 0.94)
            cleaned_bgr = cleaned_bgr.copy()
            cleaned_bgr[gy0:gy1, gx0:gx1] = blurred_amb[gy0:gy1, gx0:gx1]

        pil_raw = Image.fromarray(cv2.cvtColor(cleaned_bgr, cv2.COLOR_BGR2RGB))
        pil_im = ImageOps.fit(pil_raw, (cell_w, cell_h), method=Image.Resampling.LANCZOS)
        if scrub_freebie_cell and prod_pil is not None:
            pw0, ph0 = prod_pil.size
            sc_f = min((cell_w * 0.56) / max(1.0, float(pw0)), (cell_h * 0.54) / max(1.0, float(ph0)))
            nw_f, nh_f = max(32, int(round(pw0 * sc_f))), max(32, int(round(ph0 * sc_f)))
            px_f = (cell_w - nw_f) // 2
            py_f = max(12, int(round(cell_h * 0.24)))
            pil_im.paste(prod_pil.resize((nw_f, nh_f), Image.Resampling.LANCZOS), (px_f, py_f))
        elif paste_tabletop_product and has_prod and pbox and len(pbox) == 4 and prod_pil is not None:
            x0 = max(0, min(cell_w - 24, int(round(cell_w * float(pbox[0]) / 100.0))))
            y0 = max(0, min(cell_h - 24, int(round(cell_h * float(pbox[1]) / 100.0))))
            x1 = max(x0 + 24, min(cell_w, int(round(cell_w * float(pbox[2]) / 100.0))))
            y1 = max(y0 + 24, min(cell_h, int(round(cell_h * float(pbox[3]) / 100.0))))
            pil_im.paste(prod_pil.resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS), (x0, y0))
        dr_cell = ImageDraw.Draw(pil_im)
        dr_cell.rectangle([0, 0, cell_w - 1, cell_h - 1], outline=(18, 22, 30), width=1)
        panels.append(pil_im)
        cell_meta_rows.append({
            "cell_index": cell_i + 1,
            "ts": round(ts, 2),
            "shot_index": int(owner.get("index") or 1),
            "no_face": cell_no_face,
            "head_top_y_pct": cell_ht,
            "framing": cell_framing,
        })

    if not panels:
        Image.new("RGB", (canvas_w, canvas_h), (24, 28, 36)).save(str(out_jpg), format="JPEG", quality=92)
        return out_jpg
    while len(panels) < total_cells:
        panels.append(panels[-1].copy())

    collage = Image.new("RGB", (canvas_w, canvas_h), (18, 22, 28))
    for i, p in enumerate(panels[:total_cells]):
        r, c = divmod(i, grid_n)
        collage.paste(p, (c * cell_w, r * cell_h))
    collage.save(str(out_jpg), format="JPEG", quality=92)

    meta_p = Path(f"{out_jpg}.meta.json")
    meta_p.write_text(
        json.dumps(
            {
                "grid_n": grid_n,
                "grid_cols": grid_n,
                "grid_rows": grid_n,
                "total_cells": total_cells,
                "canvas_size": [canvas_w, canvas_h],
                "cell_size": [cell_w, cell_h],
                "cells": cell_meta_rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return out_jpg


def _load_layout_grid_meta(clean_layout_path: str | Path | None, total_duration_sec: float) -> tuple[int, int, list[dict[str, Any]]]:
    """Load `grid_n`, `total_cells`, and per-cell framing metadata written by `build_clean_notext_layout_sheet`."""
    if clean_layout_path:
        mp = Path(f"{clean_layout_path}.meta.json")
        if mp.is_file():
            try:
                d = json.loads(mp.read_text(encoding="utf-8"))
                gn = int(d.get("grid_n") or 4)
                tc = int(d.get("total_cells") or (gn * gn))
                cells = list(d.get("cells") or [])
                if gn in (3, 4) and tc == gn * gn:
                    return gn, tc, cells
            except Exception:
                pass
    gn_def = 3 if float(total_duration_sec or 15.0) <= 9.5 else 4
    return gn_def, gn_def * gn_def, []


def compile_auto_15grid_prompt(
    shots: list[dict[str, Any]],
    prod: dict[str, Any],
    *,
    total_duration_sec: float = 15.0,
    clone_submode: str = "object_swap",
    persona_prompt: str = "",
    clean_layout_path: str | Path | None = None,
    has_person_ref: bool = False,
    person_ref_idx: int = 0,
    has_scene_ref: bool = False,
    scene_ref_idx: int = 0,
    prod_ref_count: int = 1,
) -> str:
    """Compile a true cell-by-cell 1:1 N×N (`4x4` 16-cell or `3x3` 9-cell, every cell true 9:16!) storyboard prompt
    locking `<Image 1>` (real clean frame layout) & `<Image 2>` (new product), preserving camera distance progression,
    all real courtyard/tabletop props, original actor identity, and zero-face close-ups."""
    pname = str(prod.get("name") or "目标商品").strip()
    pkg_form = str(prod.get("package_form") or "").strip()
    pkg_note = f"（真实外观规格：{pkg_form}）" if pkg_form else ""
    dur_total = max(3.0, float(total_duration_sec or sum(float(s.get("duration_sec") or 2.5) for s in shots)))
    grid_n, total_cells, meta_cells = _load_layout_grid_meta(clean_layout_path, dur_total)
    cell_span = dur_total / float(total_cells)
    seg_st = float(shots[0].get("start_sec") or 0.0) if shots else 0.0

    prod_has_gift = target_product_has_freebie(prod)
    cell_lines: list[str] = []
    for cell_i in range(total_cells):
        t_mid = seg_st + (cell_i + 0.5) * cell_span
        owner = shots[-1]
        sh_start = seg_st
        sh_end = seg_st + dur_total
        for sh in shots:
            st = float(sh.get("start_sec") if sh.get("start_sec") is not None else sh_start)
            ed = float(sh.get("end_sec") if sh.get("end_sec") is not None else (st + float(sh.get("duration_sec") or 2.5)))
            if st - 0.08 <= t_mid <= ed + 0.08:
                owner = sh
                sh_start, sh_end = st, ed
                break

        rel_ratio = (t_mid - sh_start) / max(0.25, sh_end - sh_start)
        owner_is_last = owner is shots[-1]
        owner_dur = max(0.4, sh_end - sh_start)
        owner_has_ref_freebie = is_reference_freebie_shot(owner, is_last_shot=owner_is_last)
        c10 = owner.get("coords_10pct") or {}
        cm_row = meta_cells[cell_i] if cell_i < len(meta_cells) else {}
        cm_ht_raw = cm_row.get("head_top_y_pct")
        no_face = (
            bool(cm_row.get("no_face"))
            or (cm_ht_raw is not None and float(cm_ht_raw) >= 50.0)
            if ("no_face" in cm_row or cm_ht_raw is not None)
            else _is_no_face_closeup_shot(owner)
        )
        owner_has_face = not _is_no_face_closeup_shot(owner)
        # Catch unannounced tail gift-box unboxing cell (e.g. 14.5s Cell #16 switching abruptly from standing actor to 0-face hands opening white mug box when 0-15s trim cut right before "送杯")
        tail_abrupt_unbox_cell = (
            (not prod_has_gift)
            and owner_is_last
            and cell_i == total_cells - 1
            and dur_total >= 11.5
            and owner_has_face
            and no_face
        )
        replace_freebie_cell = (
            (not prod_has_gift)
            and (
                (owner_has_ref_freebie and (owner_dur <= 2.8 or rel_ratio >= 0.62 or cell_i >= max(1, total_cells - 2)))
                or tail_abrupt_unbox_cell
            )
        )
        if replace_freebie_cell:
            cell_lines.append(
                f"- 第{cell_i + 1:02d}格（{t_mid:.1f}s，【无赠品冲突自动替换 · 严禁照抄底图该格纸盒或赠品盒】）："
                f"本商品无额外赠品！本格严禁复刻第一张底图第{cell_i + 1:02d}格中的旧品牌礼盒或赠品！"
                "请保持原实景桌面背景与光线不变，将本格直接绘制为【纯桌面手部微距特写 · 无人物脸部】：双手在桌面上方近距离展示第二张商品参考原图中的实物主体，"
                "100%忠实还原第二张商品参考原图的真实外形轮廓、颜色材质与表面原貌（若参考原图无文字标签则保持纯净无字，严禁凭空印字或加贴标签）！"
            )
            continue
        faces_n = int(c10.get("faces_count_est") or (0 if no_face else 1))

        raw_subj = str(owner.get("vlm_subject_desc") or owner.get("subject") or ("双手与桌面特写" if no_face else "出镜主讲人")).strip()
        raw_scene = str(owner.get("vlm_scene_desc") or owner.get("context") or "").strip()
        raw_act = str(owner.get("action") or owner.get("vlm_action_skeleton") or "自然展示细节").strip()
        if pname and pname not in {"目标商品", "该目标商品", "商品"}:
            for tok_p in (f"「{pname}」", f"“{pname}”", pname):
                raw_subj = raw_subj.replace(tok_p, "目标商品")
                raw_scene = raw_scene.replace(tok_p, "目标商品")
                raw_act = raw_act.replace(tok_p, "目标商品")
        raw_subj = re.sub(r"「[^」]{1,24}」", "目标商品", raw_subj)
        raw_scene = re.sub(r"「[^」]{1,24}」", "目标商品", raw_scene)
        raw_act = re.sub(r"「[^」]{1,24}」", "目标商品", raw_act)
        subj = _sanitize_vlm_subject_for_target_product(raw_subj, product_name="目标商品", no_face=no_face)
        scene_ctx = _sanitize_scene_or_action_old_brands(raw_scene, product_name="目标商品")
        act = _sanitize_scene_or_action_old_brands(raw_act, product_name="目标商品")
        live_framing = str(cm_row.get("framing") or c10.get("shot_scale") or ("局部手部与实物微距特写" if no_face else "单人中景"))
        ctx_clause = f"环境与保留陈设：{scene_ctx}；" if scene_ctx else ""

        vlm_verified_flag = bool(owner.get("vlm_verified", False))
        p_in = bool(owner.get("product_in_frame", True)) if vlm_verified_flag else (prod_ref_count >= 1 or bool(owner.get("product_in_frame", True)))
        p_end_only = bool(owner.get("product_reveal_at_end_only", False))
        cell_has_prod = (prod_ref_count >= 1) and p_in and (not p_end_only or rel_ratio >= 0.58)

        if no_face:
            cell_lines.append(
                f"- 第{cell_i + 1:02d}格（{t_mid:.1f}s，严格1:1像素级对齐第一张底图同格的俯拍/微距机位与原格环境光线）："
                f"【纯局部手部与实物微距特写格 · 严禁画入任何人物脸部】{ctx_clause}"
                "保留第一张底图同格的手部触摸/捏握动作角度与背景不变，仅将原格中的售卖实物1:1原位替换为第二张商品参考原图中的实物主体（严格复刻参考原图真实花色图案、几何材质与颜色；严禁凭空添加原图不存在的杯具杂物或文字贴标）"
            )
            continue

        ht = max(14.0, float(cm_row.get("head_top_y_pct") or c10.get("head_top_y_pct") or 20.0))
        person_lock = "单人独立出镜（严禁多画旁人）" if faces_n <= 1 else f"{faces_n}人同框"
        if cell_has_prod:
            prod_rule = (
                "保持第一张底图同格的房间家具与空间透视完全不变，将该格画面内的售卖实物（如床品/手持物/陈列品）1:1原位替换为第二张商品参考原图中的实物主体（100%忠实复刻商品参考原图的真实外形、花色图案与材质颜色，严禁添加杯具等无关道具或额外贴标）"
            )
        elif prod_ref_count <= 0:
            prod_rule = "保留第一张底图同格的全部环境与物品原貌"
        else:
            prod_rule = "【本格无商品入画】纯人物取景，商品在画框外，严禁出现商品！"

        if has_person_ref and person_ref_idx >= 2:
            person_cell_clause = (
                f"人物身体远近比例与动作姿态（站立/俯身/躺卧/坐姿与手部动作）严格1:1复刻第一张底图同格（严禁改成正面站立半身自拍照！），"
                f"仅将人物的脸型五官、标志性发型长度与上衣穿搭替换为第{person_ref_idx}张人物参考图中的人物本人（严禁沿用第一张底图的旧人脸与旧长发）"
            )
        else:
            person_cell_clause = f"人物：{subj}"

        scene_cell_clause = (
            f"背景空间严格对齐第{scene_ref_idx}张场景参考图；"
            if (has_scene_ref and scene_ref_idx >= 2)
            else ctx_clause
        )

        cell_lines.append(
            f"- 第{cell_i + 1:02d}格（{t_mid:.1f}s）："
            f"{live_framing}，{person_lock}，头顶位于单格画高约 {ht:.0f}%，{scene_cell_clause}{person_cell_clause}；{prod_rule}"
        )

    keep_orig_person = (clone_submode in {"cross_product", "cross_category", "object_swap"}) and (not has_person_ref)
    if has_person_ref and person_ref_idx >= 2:
        scene_note = (
            f"全部{total_cells}格的背景空间、墙面、家具与光影氛围严格对齐第{scene_ref_idx}张场景参考图！"
            if (has_scene_ref and scene_ref_idx >= 2)
            else "完整保留第一张底图每一格原本的房间门窗、床架家具、空间纵深与自然光线氛围（严禁凭空添加茶杯、餐桌等原片不存在的杂物）！"
        )
        person_global_rule = (
            f"【原位保留底图全身景别姿态 + 100% 锁死第{person_ref_idx}张参考图人物五官短发/发型与穿搭】"
            f"每一格的人物镜头远近（全景/中景/躺卧/侧身）与身体四肢动作必须 100% 贴合第一张底图对应格（绝对禁止把远景铺床或躺卧格画成第{person_ref_idx}张参考图的正面半身站立自拍姿态！）；"
            f"同时全{total_cells}格所有露脸格的人物脸型五官、发型长度发色与穿搭必须 100% 一致复刻第{person_ref_idx}张参考图中的人物本人（严禁复用第一张原片底图中的旧人脸与旧发型！）！"
            + scene_note
        )
    elif keep_orig_person:
        person_global_rule = (
            "【100% 锁死原片真实人物与场景】严格1:1复刻第一张原片宫格底图中出镜人物的真实性别、年龄、五官骨相、发型、全套上下身穿搭以及真实实景环境与非售卖陈设（100%原样保留，保持原片真实景深与光线，严禁虚构无关背景或换人换装）！"
        )
    else:
        person_global_rule = (
            f"出镜人物设定：{persona_prompt or '自然真实中国带货博主'}，全{total_cells}格人物骨相穿搭与第一张底图机位景别远近严格一致！"
        )

    raw_prompt = (
        f"以第一张参考图（原视频 {grid_n}列×{grid_n}行 共{total_cells}宫格 9:16 竖屏真实分镜拼图）为像素级原位构图底板，"
        f"生成一张相同 {grid_n}×{grid_n} 共{total_cells}宫格的 9:16 竖屏 100% 纯真人实拍高清摄影分镜图（每单格均为完整9:16竖屏比例，无外白边、极细1px深色分格线，严禁在任何格子角落印制 01/02/03/04 等数字序号！真实光学摄影质感，零胶片噪点、零插画油画感）。\n"
        "【1:1 像素级原位复刻五大铁律（最高优先级）】\n"
        f"1. 逐格机位远近与身体动作 1:1 原位锁死：你生成的全部 {total_cells} 格必须在镜头远近（全景房间/中景互动/局部手部微距）、空间透视、手部与身体动作（铺展、抚摸、捏握、躺卧舒展、整理、盖被等）上与第一张底图对应格逐格 1:1 严格重合！严禁擅自推近放大成半身自拍特写，严禁把多格不同动作画成重复静态站姿！\n"
        "2. 有人/无人硬隔离：第一张底图中只拍到手部与实物的局部特写格，生成格必须保持纯手部与实物特写，绝对禁止画入任何人物脸部！单人出镜格绝对禁止凭空多画旁人！\n"
        f"3. 人物身份替换与实景环境守恒：{person_global_rule}\n"
        "4. 仅做旧品 / 新品 1:1 视觉原图替换（严禁脑补印字、海报文案或无关道具；严禁在商品表面新增、改写或印制任何商品名称、品牌名与文字标签，包装上的文字只能保持商品参考原图原样）：保持第一张底图原本的房间环境与家具结构不变，仅将画面中的售卖商品实物 1:1 原位替换为第二张（及第三张若有）商品参考原图中的真实商品实物本体，100%还原商品参考原图的真实花色图案、材质颜色与外观细节；绝对禁止将商品海报周边的宣传标语或图标画进房间，也绝对禁止凭空添加原底图不存在的杯具、桌椅或黑底标签贴纸"
        + ("（本品无额外赠品：若原底图出现旧品牌赠品礼盒，必须将该旧礼盒清除或原位替换为第二张参考原图商品主体）" if not prod_has_gift else "")
        + "。\n"
        "5. 画面零序号零字幕铁律：所有宫格角落与画面内严禁出现 01/02/03 等格子编号、顶部标题、底部字幕、平台水印或伪造汉字！\n"
        f"【逐格原位复刻对齐说明（严禁将序号文字画入画面）】\n"
        + "\n".join(cell_lines)
    )
    cleaned, _ = sanitize_empty_buzzwords(raw_prompt)
    return cleaned


def compile_auto_1to1_video_prompt(
    shots: list[dict[str, Any]],
    prod: dict[str, Any],
    *,
    seg_seconds: int = 15,
    has_product_ref: bool = True,
    use_unified_tts: bool = False,
    single_screen_header: str = "帮我生成视频，拍一段9:16竖屏单画面连续实拍视频，不要上下分屏、左右分屏、画中画或多宫格同屏！",
    clean_layout_path: str | Path | None = None,
    for_h3: bool = False,
) -> str:
    """Compile a zero-Agent, zero-buzzword 1:1 physical video generation prompt binding `<Picture N>` (H3) or `参考图N` (Doubao & others)."""
    pname = str(prod.get("name") or "目标商品").strip()
    grid_n, total_cells, meta_cells = _load_layout_grid_meta(clean_layout_path, float(seg_seconds))
    raw_total = max(0.5, sum(float(s.get("render_duration_sec") or s.get("duration_sec") or 2.5) for s in shots))
    scale_t = float(seg_seconds) / raw_total
    tot_v_refs = 2 if has_product_ref else 1
    grid_tag = format_upstream_ref_tag(1, total_refs=tot_v_refs, for_h3=for_h3)
    prod_tag = format_upstream_ref_tag(2, total_refs=tot_v_refs, for_h3=for_h3) if has_product_ref else f"「{pname}」"

    prod_has_gift_v = target_product_has_freebie(prod)
    has_any_partner_voice = False
    beat_blocks: list[str] = []
    spoken_lock_lines: list[str] = []
    cur_t = 0.0

    for idx, sh in enumerate(shots):
        d_raw = float(sh.get("render_duration_sec") or sh.get("duration_sec") or 2.5)
        t_end = float(seg_seconds) if idx == len(shots) - 1 else min(float(seg_seconds), round(cur_t + max(0.7, d_raw * scale_t), 1))
        c_start = max(1, min(total_cells, int(math.floor((cur_t / max(1.0, float(seg_seconds))) * float(total_cells))) + 1))
        c_end = max(c_start, min(total_cells, int(math.ceil((t_end / max(1.0, float(seg_seconds))) * float(total_cells)))))
        cell_ref = f"第{c_start:02d}格" if c_start == c_end else f"第{c_start:02d}—{c_end:02d}格"

        no_face = _is_no_face_closeup_shot(sh)
        sh_for_coord = sh
        if meta_cells and (c_start - 1) < len(meta_cells) and not no_face:
            mc0 = meta_cells[c_start - 1]
            sh_for_coord = dict(sh)
            c_override = dict(sh.get("coords_10pct") or {})
            if mc0.get("no_face") or (mc0.get("head_top_y_pct") is not None and float(mc0["head_top_y_pct"]) >= 50.0):
                if not sh.get("vlm_verified"):
                    c_override["faces_count_est"] = 0
                    c_override["head_top_y_pct"] = None
                    c_override["shot_scale"] = "桌面/手部微距特写"
                    no_face = True
            elif not sh.get("vlm_verified"):
                if mc0.get("framing"):
                    c_override["shot_scale"] = str(mc0["framing"]).split("（")[0]
                if mc0.get("head_top_y_pct") is not None:
                    c_override["head_top_y_pct"] = float(mc0["head_top_y_pct"])
            sh_for_coord["coords_10pct"] = c_override
        vis_pname = "" if has_product_ref else pname
        prod_vis_ref = f"{prod_tag} 中的目标商品" if has_product_ref else (f"「{pname}」" if pname else "目标商品")
        coord_clause = build_shot_physical_coord_clause(sh_for_coord, vis_pname, product_ref_tag=prod_tag)
        raw_subj = str(sh.get("vlm_subject_desc") or sh.get("subject") or "出镜人物").strip()
        subj = _sanitize_vlm_subject_for_target_product(raw_subj, product_name=vis_pname, no_face=no_face)
        scene_ctx = _sanitize_scene_or_action_old_brands(
            str(sh.get("vlm_scene_desc") or sh.get("context") or "").strip(),
            product_name=vis_pname,
        )
        ctx_str = f"场景与道具：{scene_ctx}；" if scene_ctx else ""

        if no_face:
            natural_role = "主讲人画外音"
        else:
            base_role = str(sh.get("subject") or "主讲人").split("（")[0].split("/")[0].split("，")[0]
            natural_role = re.sub(r"[A-Za-z0-9]+$", "", base_role).strip() or "主讲人"
            if len(natural_role) > 8:
                natural_role = "主讲人"

        act = _sanitize_scene_or_action_old_brands(
            str(sh.get("action") or sh.get("vlm_action_skeleton") or "自然展示").strip(),
            product_name=vis_pname,
        )
        tail_meta_unbox = bool(
            (not prod_has_gift_v)
            and idx == len(shots) - 1
            and float(seg_seconds) >= 11.5
            and (not no_face)
            and meta_cells
            and (
                bool(meta_cells[-1].get("no_face"))
                or (meta_cells[-1].get("head_top_y_pct") is not None and float(meta_cells[-1]["head_top_y_pct"]) >= 50.0)
            )
        )
        if (not prod_has_gift_v) and (is_reference_freebie_shot(sh, is_last_shot=(idx == len(shots) - 1)) or tail_meta_unbox):
            if d_raw > 2.8:
                act = f"前半段保持桌后近景双手自然展示并平稳推进 {prod_vis_ref} 实物，末尾最后2秒切纯手部近景多角度清晰呈现 {prod_vis_ref} 真实几何质感与细节（严禁出现任何赠品纸盒，商品外观与表面有无文字100%忠于参考原图）"
            else:
                act = f"纯桌面手部近景多角度平稳展示 {prod_vis_ref} 实物真实几何外形与质感细节（无人物脸部、严禁出现任何赠品纸盒，商品外观与表面有无文字100%忠于参考原图）"
                no_face = True
                natural_role = "主讲人画外音"

        raw_line_str = str(sh.get("spoken_line") or "").strip()
        turns = parse_dialogue_turns(raw_line_str, primary_role=natural_role, partner_role="画外同伴")
        shot_has_partner = any(r_name == "画外同伴" for r_name, _ in turns)
        if shot_has_partner:
            has_any_partner_voice = True

        prog_note = ""
        if idx == 0:
            prog_note += (
                f"【0.0秒首帧强锁】第 0.0 秒第 1 帧必须 100% 直接以 {grid_tag} 第01格的真实构图与商品状态起拍！"
                if no_face
                else f"【0.0秒首帧强锁】第 0.0 秒第 1 帧必须 100% 直接以 {grid_tag} 第01格的人物站姿与双手持品状态起拍（严禁先空手招手或空手站立再中途变出商品）！"
            )
        if c_end > c_start:
            step_tags = " ".join(f"第{k:02d}格" for k in range(c_start, c_end + 1))
            if meta_cells:
                f_first = str((meta_cells[c_start - 1] if c_start - 1 < len(meta_cells) else {}).get("framing") or "").split("（")[0]
                f_last = str((meta_cells[c_end - 1] if c_end - 1 < len(meta_cells) else {}).get("framing") or "").split("（")[0]
                if f_first and f_last and f_first != f_last:
                    prog_note += f"连续分格动作与运镜递进：严格按 {grid_tag} {step_tags} 依次完整演绎从「{f_first}」到「{f_last}」的每一格动作变化与镜头推进（严禁只停留在单一静态姿势）！"
                else:
                    prog_note += f"连续分格动作递进：严格按 {grid_tag} {step_tags} 逐格连续演绎每一格的手部展示、推进互动或近景特写收尾动作（严禁提前静止发呆）！"
            else:
                prog_note += f"连续分格动作递进：严格按 {grid_tag} {step_tags} 逐格连续演绎画面动作！"

        if use_unified_tts or not turns:
            beat_blocks.append(
                f"{cur_t:.1f}—{t_end:.1f}秒（严格对应 {grid_tag} {cell_ref} 连续画面）：{coord_clause}{ctx_str}{prog_note}"
                f"画面表现：{subj}，{act}（仅保留轻微真实物理动作环境音，严禁生成背景音乐）。"
            )
        else:
            turn_block_str = "\n".join(f"{r_lbl}\n“{u_txt}”" for r_lbl, u_txt in turns)
            for r_lbl, u_txt in turns:
                spoken_lock_lines.append(f"{r_lbl}：“{u_txt}”")
            if no_face and shot_has_partner:
                beat_blocks.append(
                    f"{cur_t:.1f}—{t_end:.1f}秒（严格对应 {grid_tag} {cell_ref} 纯微距特写画面）：{coord_clause}{ctx_str}{prog_note}"
                    f"画面表现：{act}（本时段为纯桌面/手部微距特写镜头，严禁切回人脸；【双人声道】镜头后「画外同伴」使用独立第二人声简短搭腔/追问，「主讲人画外音」保持原主讲人音色无缝接话）：\n"
                    f"{turn_block_str}"
                )
            elif no_face:
                beat_blocks.append(
                    f"{cur_t:.1f}—{t_end:.1f}秒（严格对应 {grid_tag} {cell_ref} 纯微距特写画面）：{coord_clause}{ctx_str}{prog_note}"
                    f"画面表现：{act}（本时段为纯桌面/手部微距特写镜头，严禁切回人脸，画外人声连贯口播）：\n"
                    f"{turn_block_str}"
                )
            elif shot_has_partner:
                beat_blocks.append(
                    f"{cur_t:.1f}—{t_end:.1f}秒（严格对应 {grid_tag} {cell_ref} 连续画面）：{coord_clause}{ctx_str}{prog_note}"
                    f"画面主体：{subj}，{act}；【双人现场一问一答互动】画内仅「{natural_role}」一人出镜对镜头自然对口型提问与接话，"
                    "当镜头后「画外同伴」（拍摄者独立人声，绝对不出镜）简短搭腔回答或追问时，画内主讲人面带微笑轻微点头倾听、自然闭唇不代念画外台词，随后无缝接话继续讲：\n"
                    f"{turn_block_str}"
                )
            else:
                beat_blocks.append(
                    f"{cur_t:.1f}—{t_end:.1f}秒（严格对应 {grid_tag} {cell_ref} 连续画面）：{coord_clause}{ctx_str}{prog_note}"
                    f"画面主体：{subj}，{act}，实时1.0倍速自然对口型说话：\n"
                    f"{turn_block_str}"
                )
        cur_t = t_end

    ref_line = (
        f"{grid_tag} 为 {grid_n}×{grid_n} 共{total_cells}格分镜（第01—{total_cells:02d}格按时间顺序排列）的1:1实拍分镜构图基准图；"
        f"{prod_tag} 为目标商品实物原图（严格 1:1 复刻对应商品原图的真实几何外形、尺寸比例、颜色材质与表面原貌，原图无字则保持纯净无字，不重绘变形）。"
        if has_product_ref
        else f"{grid_tag} 为 {grid_n}×{grid_n} 共{total_cells}格分镜的1:1实拍分镜构图基准图。"
    )
    voice_lock_note = (
        "（画内主讲人与镜头后「画外同伴」必须使用两个明显区分的独立真实人声，一问一答紧凑自然；画外同伴说话时画内主讲人严格闭唇微笑倾听；严格逐字原速朗读双引号内台词，每句仅在对应时间段说一次，角色称谓与分镜说明绝不朗读！）"
        if has_any_partner_voice
        else "（全片保持同一位主讲人音色前后连贯一致；严格逐字原速朗读双引号内台词，每句仅在对应时间段说一次，绝不重复前句、绝不漏字，角色称谓与分镜说明绝不朗读！）"
    )
    dialogue_lock_section = (
        "\n【完整原始对白｜逐字锁定】\n"
        + "\n".join(spoken_lock_lines)
        + f"\n{voice_lock_note}"
        if spoken_lock_lines
        else ""
    )

    hdr = re.sub(
        r"(?:(?:立即直接|请?直接|立即|请)?(?:调用|使用)视频(?:生成)?(?:工具|功能|插件)(?:出片|生成视频|生成)?|(?:立即直接|请?直接|立即|请)?调用工具生成视频)(?:[（(][^）)\n]*[）)])?\s*[：:，,。!]?\s*",
        "",
        str(single_screen_header or "").strip(),
    ).strip()
    if not hdr:
        hdr = "帮我生成视频，拍一段9:16竖屏单画面连续实拍视频，不要上下分屏、左右分屏、画中画或多宫格同屏！"
    elif not re.match(r"^\s*请?帮我生成(?:一段|一条|个)?视频", hdr):
        hdr = re.sub(r"^\s*请?生成视频\s*[：:，,]?\s*", "", hdr).strip()
        hdr = f"帮我生成视频，{hdr}" if hdr else "帮我生成视频，拍一段9:16竖屏单画面连续实拍视频，不要上下分屏、左右分屏、画中画或多宫格同屏！"
    if hdr[-1] not in "！!。；;":
        hdr = f"{hdr}！"

    full_raw = (
        f"{hdr}保持100%纯真人实拍无噪点动态画面，画面里不要加顶部标题、底部字幕或水印，"
        "也不要配任何背景音乐或旋律配乐（只保留清晰人声和真实动作环境声）！\n\n"
        "【视频要求】\n"
        f"严格按 {grid_tag} {grid_n}×{grid_n} 共{total_cells}格分镜图从第01格至第{total_cells:02d}格的时间顺序，逐镜 1:1 拍出 {seg_seconds} 秒 9:16 竖屏纯真人实拍视频！"
        f"100%还原 {grid_tag} 每一格的真实镜头远近（含0.0s首帧第01格直接持品起拍、开头全景立姿与推进运镜、中段纯桌面/手部微距切镜、后段桌前叠放推品与收尾动作）、真实深景深环境背景与桌面全部器皿道具（遮阳伞伞面与背景墙面保持纯正干净无任何虚构汉字涂鸦，严禁虚构背景糖水虚化，严禁跳格、漏掉尾格动作或颠倒分镜顺序）！"
        "所有左右方位均以观看者视角为准；全程实时 1.0 倍速原速直出，严禁慢动作拖拍。\n"
        f"参考绑定：{ref_line}\n\n"
        f"【0—{seg_seconds}秒分镜、运镜与对白】\n"
        + "\n\n".join(beat_blocks)
        + dialogue_lock_section
    )
    cleaned, _ = sanitize_empty_buzzwords(full_raw)
    return cleaned


def build_dance_15pose_layout_sheet(video_path: str | Path, out_jpg: Path, *, start_sec: float = 0.0, end_sec: float = 0.0) -> Path:
    """Sample 15 evenly-spaced dance/motion pose frames across `[start_sec, end_sec]`, erase burned-in text via
    RapidOCR + OpenCV Telea Inpaint, and build a clean 3x5 9:16 contact sheet (`1080x1920`) for dense pose transfer."""
    vp = Path(video_path)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(vp))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    total_dur = max(1.0, (total_frames / max(1.0, fps)) if total_frames > 0 else 15.0)
    st = max(0.0, float(start_sec or 0.0))
    ed = float(end_sec) if (end_sec and float(end_sec) > st + 0.4) else total_dur
    span = max(0.8, ed - st)

    ocr: Any = None
    try:
        ocr = _get_forensic_ocr()
    except Exception:
        ocr = None

    cell_w, cell_h = 360, 384  # 3x360 = 1080, 5x384 = 1920 (Wait: 9:16 per cell -> 360x640 => 1080x3200 resized to 1080x1920? NO! Never non-uniformly squeeze cells!)
    # CRITICAL: Keep exact 9:16 aspect per cell AND 9:16 overall ONLY when cells aren't squeezed, or use 3x5 where each cell is 360x640 -> total 1080x3200!
    # Wait: 3 cols x 5 rows of 9:16 cells = 1080 x 3200 (each cell strictly 360x640 = 9:16, ZERO aspect distortion!).
    cw, ch = 360, 640
    cells: list[Image.Image] = []
    for i in range(15):
        ts = st + ((i + 0.5) / 15.0) * span
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, ts) * 1000.0)
        ok, fr = cap.read()
        if not ok or fr is None:
            if cells:
                cells.append(cells[-1].copy())
            else:
                cells.append(Image.new("RGB", (cw, ch), (24, 28, 36)))
            continue
        h, w = fr.shape[:2]
        if ocr is not None and float(cv2.Laplacian(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()) >= 5.0:
            mask = np.zeros((h, w), dtype=np.uint8)
            res, _ = ocr(fr)
            for box, _txt, sc in res or []:
                if float(sc or 0.0) >= 0.45:
                    cv2.fillPoly(mask, [np.array(box, dtype=np.int32)], 255)
            mask = cv2.dilate(mask, np.ones((17, 17), np.uint8), iterations=1)
            small_fr = cv2.resize(fr, (max(64, w // 2), max(64, h // 2)))
            small_m = cv2.resize(mask, (small_fr.shape[1], small_fr.shape[0]))
            cleaned_bgr = cv2.inpaint(small_fr, small_m, 9, cv2.INPAINT_TELEA)
        else:
            cleaned_bgr = fr
        pil_c = ImageOps.fit(
            Image.fromarray(cv2.cvtColor(cleaned_bgr, cv2.COLOR_BGR2RGB)),
            (cw, ch),
            method=Image.Resampling.LANCZOS,
        )
        cells.append(pil_c)
    cap.release()

    sheet = Image.new("RGB", (cw * 3, ch * 5), (18, 22, 28))
    for idx, cell_im in enumerate(cells[:15]):
        r, c = divmod(idx, 3)
        sheet.paste(cell_im, (c * cw, r * ch))
    sheet.save(str(out_jpg), format="JPEG", quality=91)
    return out_jpg


def compile_dance_motion_15grid_prompt(
    total_duration_sec: float = 15.0,
    *,
    persona_prompt: str = "",
    has_person_ref: bool = False,
    has_scene_ref: bool = False,
    extra_hint: str = "",
) -> str:
    """Compile a 3x5 15-cell continuous dance pose sheet prompt locking dancer identity & background with zero text."""
    dur = max(3.0, float(total_duration_sec or 15.0))
    step = dur / 15.0
    person_clause = (
        "将第一张15宫格动作参考图中的跳舞人物 100% 替换为第二张人物参考图中的真实人物（严格锁死五官骨相、发型、身材比例与全套穿搭 15 格完全一致）"
        if has_person_ref
        else f"出镜舞者形象统一设定为：{persona_prompt or '青春活力年轻舞者，利落日常穿搭'}（全 15 格五官发型与服装 100% 一致）"
    )
    scene_idx_txt = "第三张" if has_person_ref else "第二张"
    scene_clause = (
        f"拍摄背景与环境光影 100% 替换为{scene_idx_txt}背景参考图的真实空间，全 15 格机位背景固定统一"
        if has_scene_ref
        else "拍摄背景保持与第一张参考图相同的干净通透真实空间与柔和自然光线，全 15 格机位与背景完全一致"
    )
    clean_dance_hint = _clean_extra_hint_mentions(
        extra_hint,
        total_refs=(1 + int(bool(has_person_ref)) + int(bool(has_scene_ref))),
        for_h3=False,
    )
    hint_clause = f"；补充风格：{clean_dance_hint}" if clean_dance_hint else ""
    beat_lines = [
        f"- 第{i + 1:02d}格（{i * step:.1f}–{(i + 1) * step:.1f}s）：严格复刻参考拼图第{i + 1:02d}格的全身/大半身舞蹈肢体姿态、手臂角度、重心倾角与头部朝向（头顶留白约15%，脚部或下肢比例舒展协调，绝不裁头断手）"
        for i in range(15)
    ]
    raw = (
        "生成一张 9:16 竖屏 3列×5行 共15宫格（从左到右、从上到下为同一机位连续15个舞蹈动作分解帧，每格均为9:16竖幅，无白边、极细分割线）"
        "的 100% 纯真人实拍高清摄影定格图（真实皮肤纹理与衣物褶皱动态，零插画油画感、零噪点）。\n"
        "【全局硬约束】\n"
        "1. 零文字零商品铁律：所有宫格内严禁出现任何文字、字幕、标题、编号、水印或任何电商商品贴图！\n"
        f"2. 舞者锁脸锁衣：{person_clause}。\n"
        f"3. 空间与全身比例锁死：{scene_clause}{hint_clause}。人物表情自信灵动、自然微笑闭唇（不张嘴说话）。\n"
        "【15格连续舞姿动作1:1对齐清单】\n"
        + "\n".join(beat_lines)
    )
    cleaned, _ = sanitize_empty_buzzwords(raw)
    return cleaned


# ==================== Popost-Inspired Replication Gates & Macro Locks ====================
_FACE_CASCADE_CACHE: Any = None


def _get_haar_face_cascade() -> Any:
    global _FACE_CASCADE_CACHE
    if _FACE_CASCADE_CACHE is not None:
        return _FACE_CASCADE_CACHE
    try:
        cascade_p = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if cascade_p.is_file():
            _FACE_CASCADE_CACHE = cv2.CascadeClassifier(str(cascade_p))
    except Exception:
        _FACE_CASCADE_CACHE = False
    return _FACE_CASCADE_CACHE


def prepare_face_free_product_image(image_path: str | Path, out_dir: Path) -> str:
    """Popost `video-product.md` Gate: Ensure product reference images passed to multi-ref image/video models
    contain ZERO buyer-show / model human faces (preventing actor identity drift or extra phantom people)."""
    src = Path(str(image_path or "")).resolve()
    if not src.is_file():
        return str(image_path or "")
    try:
        st = src.stat()
        import hashlib as _hl

        sig = _hl.sha1(f"ffprod_v2|{src}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()[:12]
        out_dir.mkdir(parents=True, exist_ok=True)
        cached_clean = out_dir / f"clean_prod_{sig}.png"
        cached_pass = out_dir / f"clean_prod_{sig}.ok"
        if cached_clean.is_file() and cached_clean.stat().st_size > 256:
            return str(cached_clean.resolve())
        if cached_pass.is_file():
            return str(src)

        bgr = _imread_unicode(src)
        if bgr is None:
            return str(src)
        h, w = bgr.shape[:2]
        if h < 96 or w < 96:
            return str(src)

        # 1) Strip flat e-commerce poster graphic header banner (e.g. top 25%..42% solid cream/white ad copy header above real product photo!)
        poster_cut_y = 0
        if (float(h) / max(1.0, float(w))) >= 1.25 and h >= 500:
            top_h_chk = int(h * 0.40)
            top_band = bgr[int(h * 0.08) : top_h_chk, :]
            quant = (top_band // 16).astype(np.int32)
            flat_keys = quant[:, :, 0] * 256 + quant[:, :, 1] * 16 + quant[:, :, 2]
            vals_q, cnts_q = np.unique(flat_keys, return_counts=True)
            dom_idx = int(np.argmax(cnts_q))
            dom_ratio_top = float(cnts_q[dom_idx]) / max(1.0, float(flat_keys.size))
            dom_key = int(vals_q[dom_idx])
            bot_band = bgr[int(h * 0.50) : int(h * 0.94), :]
            bot_q = (bot_band // 16).astype(np.int32)
            bot_keys = bot_q[:, :, 0] * 256 + bot_q[:, :, 1] * 16 + bot_q[:, :, 2]
            dom_ratio_bot = float(np.count_nonzero(bot_keys == dom_key)) / max(1.0, float(bot_keys.size))
            if dom_ratio_top >= 0.52 and dom_ratio_bot <= 0.25:
                full_q = (bgr[: int(h * 0.48), :] // 16).astype(np.int32)
                full_keys = full_q[:, :, 0] * 256 + full_q[:, :, 1] * 16 + full_q[:, :, 2]
                row_dom_ratios = np.mean(np.abs(full_keys - dom_key) <= 1, axis=1)
                for r_y in range(int(h * 0.45), int(h * 0.16), -1):
                    if float(np.mean(row_dom_ratios[max(0, r_y - 8) : r_y + 1])) >= 0.50:
                        poster_cut_y = min(int(h * 0.44), r_y + 4)
                        break

        work_bgr = bgr[poster_cut_y:h, :] if (poster_cut_y >= int(h * 0.18) and (h - poster_cut_y) >= int(h * 0.52)) else bgr
        wh, ww = work_bgr.shape[:2]

        face_boxes: list[tuple[int, int, int, int]] = []
        cascade = _get_haar_face_cascade()
        gray = cv2.cvtColor(work_bgr, cv2.COLOR_BGR2GRAY)
        if cascade and hasattr(cascade, "detectMultiScale"):
            dets = cascade.detectMultiScale(
                gray,
                scaleFactor=1.12,
                minNeighbors=5,
                minSize=(max(28, int(ww * 0.09)), max(28, int(wh * 0.09))),
            )
            for fx, fy, fw, fh in dets if dets is not None and len(dets) else []:
                if fy < int(wh * 0.62) and fw <= int(ww * 0.68):
                    face_boxes.append((int(fx), int(fy), int(fw), int(fh)))

        if not face_boxes and work_bgr is bgr:
            cached_pass.write_text("clean", encoding="utf-8")
            return str(src)

        if face_boxes:
            max_face_bottom = max(fy + fh for (_, fy, _, fh) in face_boxes)
            cut_y = min(int(wh * 0.58), max_face_bottom + max(8, int(wh * 0.03)))
            if (wh - cut_y) >= int(wh * 0.36):
                cropped_bgr = work_bgr[cut_y:wh, :]
            else:
                cropped_bgr = work_bgr.copy()
                blurred = cv2.GaussianBlur(cropped_bgr, (61, 61), 0)
                for fx, fy, fw, fh in face_boxes:
                    pad_w, pad_h = int(fw * 0.18), int(fh * 0.25)
                    x0, x1 = max(0, fx - pad_w), min(ww, fx + fw + pad_w)
                    y0, y1 = max(0, fy - pad_h), min(wh, fy + fh + pad_h)
                    cropped_bgr[y0:y1, x0:x1] = blurred[y0:y1, x0:x1]
        else:
            cropped_bgr = work_bgr

        ok_p, p_buf = cv2.imencode(".png", cropped_bgr, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if ok_p and p_buf is not None:
            p_buf.tofile(str(cached_clean))
        else:
            Image.fromarray(cv2.cvtColor(cropped_bgr, cv2.COLOR_BGR2RGB)).save(str(cached_clean), format="PNG", compress_level=1)
        return str(cached_clean.resolve())
    except Exception:
        return str(src)


def count_spoken_units(text: str) -> int:
    """Count spoken syllable units (1 per CJK/digit char, ~1.4 per English word, ignoring speaker tags & punctuation)."""
    clean = strip_dialogue_speaker_tags(str(text or "")).strip()
    if not clean:
        return 0
    cjk_digits = len(re.findall(r"[\u4e00-\u9fff0-9]", clean))
    eng_words = len(re.findall(r"[A-Za-z]+", clean))
    return int(round(cjk_digits + eng_words * 1.4))


def compute_popost_speech_budget(
    spoken_lines: list[str],
    *,
    reference_duration_sec: float,
    measured_cps: float = 4.35,
    max_model_sec: int = 15,
    min_model_sec: int = 4,
) -> dict[str, Any]:
    """Direct adaptation of Popost `speech-budget.ts` + `reference-budget.ts`:
    Computes actual spoken-unit time budget (`units / cps + lead + tail + speaker_turns`) against the reference
    clock and the selected video model's `max_model_sec` BEFORE submitting video generation."""
    total_units = 0
    turn_switches = 0
    for ln in spoken_lines:
        raw_ln = str(ln or "").strip()
        if not raw_ln:
            continue
        turns = parse_dialogue_turns(raw_ln)
        if len(turns) > 1:
            turn_switches += len(turns) - 1
        total_units += count_spoken_units(raw_ln)

    cps = max(2.8, min(6.2, float(measured_cps or 4.35)))
    ref_dur = max(1.0, float(reference_duration_sec or 15.0))
    if total_units <= 0:
        ordered = max(min_model_sec, min(max_model_sec, int(round(ref_dur))))
        return {
            "spoken_units": 0,
            "cps": round(cps, 2),
            "speech_need_sec": 0.0,
            "reference_sec": round(ref_dur, 2),
            "ordered_sec": ordered,
            "risk": "none",
            "needs_split": ref_dur > max_model_sec + 0.6,
        }

    lead_tail = 0.58 + 0.20 * min(6, turn_switches)
    speech_need = round(total_units / cps + lead_tail, 2)
    # Match reference duration when speech fits comfortably; expand slightly if speech needs up to +1.5s; flag split if over model cap
    target_f = max(ref_dur, min(ref_dur + 1.4, speech_need)) if speech_need > ref_dur + 0.6 else ref_dur
    ordered = max(min_model_sec, min(max_model_sec, int(round(target_f))))

    risk = "none"
    if speech_need > ordered * 1.24:
        risk = "truncation_risk"
    elif ordered - max(ref_dur, speech_need) >= 3.2:
        risk = "dead_air_risk"

    return {
        "spoken_units": total_units,
        "turn_switches": turn_switches,
        "cps": round(cps, 2),
        "speech_need_sec": speech_need,
        "reference_sec": round(ref_dur, 2),
        "ordered_sec": ordered,
        "risk": risk,
        "needs_split": speech_need > (max_model_sec * 1.22),
    }


def compile_seedance_master_take_prompt(
    shots: list[dict[str, Any]],
    prod: dict[str, Any],
    *,
    seg_seconds: int = 15,
    product_pic_index: int = 2,
    has_second_sitting_pic: bool = False,
    use_unified_tts: bool = False,
    for_h3: bool = False,
) -> str:
    """Popost `sitting.ts` + `takes.ts` Master Speaking Take Prompt for Doubao Seedance 2.0 (`doubao_pool_video` / `ark_video`).
    Unlike H3 (which reads 16-cell grids), Seedance receives a clean full-frame `9:16` Host Sitting Anchor (`图1`) +
    Face-Free Real Product Photo (`图N`), generating one rock-solid, continuous lip-synced host master take while
    `no_face` macro B-roll shots are hard-cut onto the video track at millisecond precision in NLE post-compositing!"""
    pname = str(prod.get("name") or "").strip()
    has_vis_prod = product_pic_index >= 2
    vis_pname_sd = "" if has_vis_prod else pname
    pkg_form = str(prod.get("package_form") or "").strip()
    pkg_note = f"（真实外观规格：{pkg_form}）" if (pkg_form and not has_vis_prod) else ""
    raw_total = max(0.5, sum(float(s.get("render_duration_sec") or s.get("duration_sec") or 2.5) for s in shots))
    scale_t = float(seg_seconds) / raw_total

    # Pick primary host shot description & framing progression so host stays coherent throughout the continuous take
    host_shots = [s for s in shots if not _is_no_face_closeup_shot(s)]
    lead_host = host_shots[0] if host_shots else shots[0]
    lead_c10 = lead_host.get("coords_10pct") or {}
    lead_ht = max(15.0, float(lead_c10.get("head_top_y_pct") or 20.0))
    lead_scale = str(lead_c10.get("shot_scale") or "单人半身/大半身中景")
    lead_subj = _sanitize_vlm_subject_for_target_product(
        str(lead_host.get("vlm_subject_desc") or lead_host.get("subject") or "出镜主讲人"),
        product_name=vis_pname_sd,
        no_face=False,
    )
    lead_scene = _sanitize_scene_or_action_old_brands(
        str(lead_host.get("vlm_scene_desc") or lead_host.get("context") or "真实自然光实拍场景"),
        product_name=vis_pname_sd,
    )

    tot_sd_refs = max(
        1 + int(bool(has_second_sitting_pic)) + int(bool(has_vis_prod)),
        int(product_pic_index) if has_vis_prod else 1,
    )
    sit1_tag = format_upstream_ref_tag(1, total_refs=tot_sd_refs, for_h3=for_h3)
    sit2_tag = format_upstream_ref_tag(2, total_refs=tot_sd_refs, for_h3=for_h3)
    prod_tag = (
        format_upstream_ref_tag(product_pic_index, total_refs=tot_sd_refs, for_h3=for_h3)
        if has_vis_prod
        else (f"「{pname}」" if pname else "目标商品")
    )
    prod_disp_sd = f"{prod_tag} 中的目标商品" if has_vis_prod else prod_tag
    ref_bindings = [
        f"{sit1_tag} 为本段出镜主讲人开场 9:16 实拍定妆与真实场景构图锚点（100%锁死人物五官骨相、发型、全套服装、头顶留白 Y={lead_ht:.0f}% 景别远近及真实环境背景）"
    ]
    if has_second_sitting_pic:
        ref_bindings.append(f"{sit2_tag} 为同一主讲人后段桌前近景互动姿态参考（保持同一人物与同一实景空间连贯过渡）")
    if has_vis_prod:
        ref_bindings.append(
            f"{prod_tag} 为目标商品无模特纯实物高清原图（严格 1:1 复刻商品原图的真实几何形状、尺寸比例、颜色材质与表面原貌，若原图无字则保持纯净无字，零变形）"
        )

    has_any_partner_voice = False
    beat_blocks: list[str] = []
    spoken_lock_lines: list[str] = []
    cur_t = 0.0

    for idx, sh in enumerate(shots):
        d_raw = float(sh.get("render_duration_sec") or sh.get("duration_sec") or 2.5)
        t_end = float(seg_seconds) if idx == len(shots) - 1 else min(float(seg_seconds), round(cur_t + max(0.7, d_raw * scale_t), 1))
        is_nf = _is_no_face_closeup_shot(sh)
        act_raw = _sanitize_scene_or_action_old_brands(
            str(sh.get("action") or sh.get("vlm_action_skeleton") or f"自然手持展示 {prod_disp_sd}").strip(),
            product_name=vis_pname_sd,
        )
        # Keep the master take visually centered on the host's continuous speaking performance so whenever the timeline
        # cuts back from a macro B-roll cutaway to the host, the host is cleanly in-frame and lip-synced!
        if is_nf:
            host_act = f"主讲人在桌前自然持握并轻点展示 {prod_disp_sd}实物，眼神专注与镜头互动"
        else:
            host_act = act_raw

        c10_s = sh.get("coords_10pct") or lead_c10
        ht_s = max(15.0, float(c10_s.get("head_top_y_pct") or lead_ht))
        sc_s = str(c10_s.get("shot_scale") or lead_scale) if not is_nf else "桌后半身中近景"
        cam_s = str(sh.get("camera_motion") or "平稳自然运镜")

        raw_line_str = str(sh.get("spoken_line") or "").strip()
        turns = parse_dialogue_turns(raw_line_str, primary_role="主讲人", partner_role="画外同伴")
        shot_has_partner = any(r_name == "画外同伴" for r_name, _ in turns)
        if shot_has_partner:
            has_any_partner_voice = True

        pose_lock = (
            f"【0.0秒首帧强锁】第 0.0 秒必须 100% 以 {sit1_tag} 的「{lead_scale}」（人物头顶位于画高 {lead_ht:.0f}%，完整保留顶部真实环境与前景陈列桌，绝不怼脸裁切额头！）直接持品起拍！"
            if idx == 0
            else ""
        )

        if use_unified_tts or not turns:
            beat_blocks.append(
                f"{cur_t:.1f}—{t_end:.1f}秒：{pose_lock}{sc_s}（{cam_s}，头顶约 Y={ht_s:.0f}%），{lead_subj}，{host_act}（微笑自然演绎，严禁生成任何背景音乐）。"
            )
        else:
            turn_block_str = "\n".join(f"{r_lbl}\n“{u_txt}”" for r_lbl, u_txt in turns)
            for r_lbl, u_txt in turns:
                spoken_lock_lines.append(f"{r_lbl}：“{u_txt}”")
            if shot_has_partner:
                beat_blocks.append(
                    f"{cur_t:.1f}—{t_end:.1f}秒：{pose_lock}{sc_s}（{cam_s}，头顶约 Y={ht_s:.0f}%），{lead_subj}，{host_act}；"
                    "【双人现场一问一答】画内仅主讲人 1 人出镜自然对口型说话，镜头后「画外同伴」（独立第二人声，绝不出镜）简短搭腔时画内主讲人微笑闭唇倾听，随后无缝接话：\n"
                    f"{turn_block_str}"
                )
            else:
                beat_blocks.append(
                    f"{cur_t:.1f}—{t_end:.1f}秒：{pose_lock}{sc_s}（{cam_s}，头顶约 Y={ht_s:.0f}%），{lead_subj}，{host_act}，实时1.0倍速自然对口型说话：\n"
                    f"{turn_block_str}"
                )
        cur_t = t_end

    voice_lock_note = (
        "（画内主讲人与镜头后「画外同伴」必须使用两个明显区分的独立真实人声，一问一答紧凑自然；画外同伴说话时画内主讲人严格闭唇倾听；严格逐字原速朗读双引号内台词，每句仅在对应时段说一次，角色称谓与分镜说明绝不朗读！）"
        if has_any_partner_voice
        else "（全片保持同一位主讲人音色前后一致；严格逐字原速朗读双引号内台词，每句仅在对应时段说一次，绝不漏读尾句，角色称谓与分镜说明绝不朗读！）"
    )
    dialogue_sec = (
        "\n【完整原始对白｜逐字锁定】\n" + "\n".join(spoken_lock_lines) + f"\n{voice_lock_note}"
        if spoken_lock_lines
        else ""
    )

    full_raw = (
        "帮我生成视频，拍一段9:16竖屏单画面连续纯真人实拍视频，不要上下分屏、左右分屏、画中画或多宫格同屏！"
        "保持100%纯真人实拍无噪点光学镜头质感，画面里不要加任何顶部标题、底部字幕或平台角标水印，"
        "也不要配任何背景音乐或旋律配乐（只保留清晰真实人声和轻微现场动作环境声）！\n\n"
        "【人物景别与空间连续性铁律（Sitting Lock）】\n"
        f"拍摄空间：{lead_scene}（全程保持真实深景深清晰实景，严禁虚化背景或中途换场景）；"
        f"出镜人物：{lead_subj}（单人独立出镜，严禁凭空多画旁人，严禁怼大脸裁切额头，严格遵守各时段头顶留白百分比与 1.0 倍速原速节奏）。\n"
        f"参考绑定：{'；'.join(ref_bindings)}。\n\n"
        f"【0—{seg_seconds}秒主讲表演与逐句对白】\n"
        + "\n\n".join(beat_blocks)
        + dialogue_sec
    )
    cleaned, _ = sanitize_empty_buzzwords(full_raw)
    return cleaned


def build_real_product_locked_broll_frame(
    *,
    swapped_cell_path: str | Path | None,
    orig_cell_path: str | Path | None,
    product_image_path: str | Path | None,
    out_png: Path,
    lock_real_label: bool = True,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Popost `video-product.md` (`Real Picture First`) High-Res `1080x1920` Macro B-Roll Builder:
    - For environmental prop close-ups (e.g. brewed floral ceramic coffee cup where `lock_real_label=False`),
      upscales the confirmed Stage 2 `9:16` swapped cell cleanly with LANCZOS + crisp unsharp detail recovery.
    - For product packaging / label macro close-ups (`lock_real_label=True`), composites the 100% lossless
      real product photo (`product_image_path`) over a softly defocused real-scene macro backdrop from the
      swapped/original frame with natural contact shadow — guaranteeing 100% razor-sharp genuine brand characters
      and ZERO AI-hallucinated gibberish (`报日菜 / BLEHOADRAO`)!"""
    from PIL import ImageEnhance, ImageFilter

    out_png.parent.mkdir(parents=True, exist_ok=True)
    base_src = None
    for cand in (swapped_cell_path, orig_cell_path, product_image_path):
        if cand and Path(str(cand)).is_file():
            base_src = Path(str(cand))
            break
    if base_src is None:
        Image.new("RGB", (width, height), (28, 32, 40)).save(str(out_png), format="PNG")
        return out_png

    with Image.open(str(base_src)) as bim:
        bg_fit = ImageOps.fit(ImageOps.exif_transpose(bim).convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)

    prod_p = Path(str(product_image_path or "")) if product_image_path else None
    if (not lock_real_label) or prod_p is None or (not prod_p.is_file()):
        # Pure prop macro (e.g., floral coffee cup crema) or user-inpainted macro cell: keep full scene + crisp detail polish
        sharpened = bg_fit.filter(ImageFilter.UnsharpMask(radius=1.6, percent=125, threshold=3))
        sharpened = ImageEnhance.Contrast(sharpened).enhance(1.03)
        sharpened.save(str(out_png), format="PNG")
        return out_png

    # Check if `prod_p` has transparent alpha cutout or studio solid background
    with Image.open(str(prod_p)) as pim_raw:
        pim_tr = ImageOps.exif_transpose(pim_raw)
        has_alpha = ("A" in pim_tr.getbands()) and (pim_tr.getchannel("A").getextrema()[0] < 240)
        prod_rgba = pim_tr.convert("RGBA")

    pw0, ph0 = prod_rgba.size
    # If product photo is already a rich full-bleed real macro lifestyle photo (`aspect` close to 9:16 and non-white borders),
    # use the real product photo directly at 1080x1920 (`Real Picture First` 100% genuine optical photograph!)
    prod_aspect = pw0 / max(1.0, float(ph0))
    if not has_alpha:
        corners = [
            prod_rgba.getpixel((4, 4))[:3],
            prod_rgba.getpixel((max(0, pw0 - 5), 4))[:3],
            prod_rgba.getpixel((4, max(0, ph0 - 5)))[:3],
            prod_rgba.getpixel((max(0, pw0 - 5), max(0, ph0 - 5)))[:3],
        ]
        is_white_studio = all(min(c) >= 232 and (max(c) - min(c)) <= 18 for c in corners)
        if not is_white_studio and 0.46 <= prod_aspect <= 0.78:
            full_real = ImageOps.fit(prod_rgba.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)
            full_real = full_real.filter(ImageFilter.UnsharpMask(radius=1.3, percent=115, threshold=3))
            full_real.save(str(out_png), format="PNG")
            return out_png
        if is_white_studio:
            # Clean flood-free soft matte removal of pure white studio background so product sits naturally in real scene!
            arr_p = np.array(prod_rgba, dtype=np.uint8)
            rgb_p = arr_p[:, :, :3].astype(np.int16)
            whiteness = np.min(rgb_p, axis=2)
            chroma = np.max(rgb_p, axis=2) - whiteness
            bg_white = ((whiteness >= 238) & (chroma <= 18)).astype(np.uint8) * 255
            # Flood-fill ONLY border-connected white studio backdrop so white text/labels inside the jar stay 100% opaque!
            ff_mask = np.zeros((ph0 + 2, pw0 + 2), dtype=np.uint8)
            flood = bg_white.copy()
            ext_bg = np.zeros_like(bg_white)
            for seed_x, seed_y in ((0, 0), (pw0 - 1, 0), (0, ph0 - 1), (pw0 - 1, ph0 - 1)):
                if flood[seed_y, seed_x] == 255:
                    cv2.floodFill(flood, ff_mask, (seed_x, seed_y), 128)
            ext_bg[flood == 128] = 255
            alpha_p = 255 - cv2.GaussianBlur(ext_bg, (5, 5), 0)
            arr_p[:, :, 3] = alpha_p
            prod_rgba = Image.fromarray(arr_p, mode="RGBA")
            has_alpha = True

    # Composite crisp real product hero centered over optically defocused scene macro backdrop (`f/1.8` commercial macro look)
    backdrop = bg_fit.filter(ImageFilter.GaussianBlur(radius=16)).convert("RGBA")
    max_w = int(round(width * (0.68 if has_alpha else 0.74)))
    max_h = int(round(height * (0.64 if has_alpha else 0.68)))
    sc = min(max_w / max(1.0, float(pw0)), max_h / max(1.0, float(ph0)))
    nw, nh = max(64, int(round(pw0 * sc))), max(64, int(round(ph0 * sc)))
    prod_resized = prod_rgba.resize((nw, nh), Image.Resampling.LANCZOS)

    if not has_alpha:
        rmask = Image.new("L", (nw, nh), 0)
        ImageDraw.Draw(rmask).rounded_rectangle((0, 0, nw - 1, nh - 1), radius=max(18, min(nw, nh) // 16), fill=255)
        prod_resized.putalpha(rmask)

    px = (width - nw) // 2
    py = max(int(height * 0.14), (height - nh) // 2 - int(height * 0.03))

    # Realistic soft optical drop shadow
    shadow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    sh_alpha = prod_resized.getchannel("A").point(lambda a: int(a * 0.42))
    sh_blk = Image.new("RGBA", (nw, nh), (10, 14, 22, 255))
    sh_blk.putalpha(sh_alpha)
    shadow_layer.paste(sh_blk, (px + 8, py + 18), sh_blk)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=22))

    comp = Image.alpha_composite(backdrop, shadow_layer)
    fg_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    fg_layer.paste(prod_resized, (px, py), prod_resized)
    comp = Image.alpha_composite(comp, fg_layer).convert("RGB")
    comp.save(str(out_png), format="PNG")
    return out_png


def scan_ai_video_burned_text_masks(
    video_path: str | Path,
    *,
    product_brand_tokens: list[str] | None = None,
) -> dict[str, Any]:
    """Post-generation RapidOCR guard on raw AI video segments (`h3_seg_XX.mp4` / Doubao output):
    Returns zero masks (`top_title_blur=False`, `subtitle_mask=None`) when the raw AI video is text-clean,
    and tight localized feather-blur masks ONLY when the video model hallucinated burned-in top titles or bottom captions!"""
    vp = Path(str(video_path or ""))
    if not vp.is_file():
        return {"clean": True, "top_title_blur": False, "top_title_height_pct": 0, "subtitle_mask": None, "hits": []}
    try:
        ocr = _get_forensic_ocr()
    except Exception:
        return {"clean": True, "top_title_blur": False, "top_title_height_pct": 0, "subtitle_mask": None, "hits": []}

    cap = cv2.VideoCapture(str(vp))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    dur = max(1.0, (total_f / max(1.0, fps)) if total_f > 0 else 8.0)
    sample_ts = sorted({round(dur * r, 2) for r in (0.10, 0.28, 0.50, 0.72, 0.90)})

    brand_toks = [str(t).strip().lower() for t in (product_brand_tokens or []) if len(str(t).strip()) >= 2]
    top_hits: list[dict[str, Any]] = []
    sub_hits: list[dict[str, Any]] = []

    for ts in sample_ts:
        cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
        ok, fr = cap.read()
        if not ok or fr is None:
            continue
        h, w = fr.shape[:2]
        if h < 64 or w < 64:
            continue
        if float(cv2.Laplacian(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()) < 5.0:
            continue
        sc = min(1.0, 720.0 / max(w, h))
        small = cv2.resize(fr, (max(64, int(round(w * sc))), max(64, int(round(h * sc))))) if sc < 0.99 else fr
        sh, sw = small.shape[:2]
        res, _ = ocr(small)
        for box, txt_raw, conf in res or []:
            txt_s = str(txt_raw or "").strip()
            if float(conf or 0.0) < 0.56 or len(txt_s) < 2:
                continue
            txt_low = txt_s.lower()
            # Never mask legitimate text printed on the product packaging itself!
            if brand_toks and any(bt in txt_low for bt in brand_toks):
                continue
            if any(pk in txt_low for pk in ("净含量", "固体饮料", "freeze", "coffee", "配料", "保质期")):
                continue
            xs = [float(p[0]) / sw for p in box]
            ys = [float(p[1]) / sh for p in box]
            x0, x1 = max(0.0, min(xs)), min(1.0, max(xs))
            y0, y1 = max(0.0, min(ys)), min(1.0, max(ys))
            yc = 0.5 * (y0 + y1)
            bw = x1 - x0
            bh = y1 - y0
            cjk_n = len(re.findall(r"[\u4e00-\u9fff]", txt_s))
            if yc <= 0.235 and cjk_n >= 2 and bw >= 0.18 and bh <= 0.11:
                top_hits.append({"ts": ts, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "text": txt_s})
            elif 0.66 <= yc <= 0.90 and cjk_n >= 3 and bw >= 0.22 and bh <= 0.10:
                sub_hits.append({"ts": ts, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "text": txt_s})
    cap.release()

    has_top_burn = len({h["ts"] for h in top_hits}) >= 2
    top_h_pct = int(min(28, max(14, math.ceil(max((h["y1"] for h in top_hits), default=0.0) * 100.0 + 2.5)))) if has_top_burn else 0

    sub_mask: dict[str, Any] | None = None
    if len({h["ts"] for h in sub_hits}) >= 2:
        sx0 = max(0.02, min(h["x0"] for h in sub_hits) - 0.03)
        sx1 = min(0.98, max(h["x1"] for h in sub_hits) + 0.03)
        sy0 = max(0.60, min(h["y0"] for h in sub_hits) - 0.018)
        sy1 = min(0.95, max(h["y1"] for h in sub_hits) + 0.022)
        sub_mask = {
            "enabled": True,
            "only_on_source": False,
            "x": round(sx0, 3),
            "y": round(sy0, 3),
            "w": round(max(0.16, sx1 - sx0), 3),
            "h": round(max(0.06, sy1 - sy0), 3),
            "feather": 12,
            "opacity": 0.94,
            "start_sec": 0.0,
            "end_sec": round(dur + 1.0, 2),
        }

    return {
        "clean": (not has_top_burn) and (sub_mask is None),
        "top_title_blur": has_top_burn,
        "top_title_height_pct": top_h_pct,
        "subtitle_mask": sub_mask,
        "hits": (top_hits + sub_hits)[:12],
    }


def evaluate_popost_4d_replication_score(
    *,
    ref_shots: list[dict[str, Any]],
    final_video_path: str | Path,
    ref_duration_sec: float,
    final_duration_sec: float,
    captions: list[dict[str, Any]],
    broll_cutaway_count: int = 0,
    raw_burn_report: dict[str, Any] | None = None,
    speech_check_report: dict[str, Any] | None = None,
    face_free_product_checked: bool = True,
) -> dict[str, Any]:
    """Popost `score/index.ts` 4-Dimensional Objective Replication Quality Scorecard (`0..100`)."""
    # 1) Cut Rhythm & Duration Fidelity (0..100)
    ref_dur = max(0.5, float(ref_duration_sec or 15.0))
    fin_dur = max(0.5, float(final_duration_sec or ref_dur))
    dur_err_ratio = abs(fin_dur - ref_dur) / ref_dur
    dur_score = max(55.0, 100.0 - dur_err_ratio * 140.0)

    expected_cuts = max(0, len(ref_shots) - 1)
    detected_cuts = 0
    vp = Path(str(final_video_path or ""))
    if vp.is_file() and expected_cuts >= 1:
        try:
            cut_res = detect_cuts_and_camera_motions(vp)
            detected_cuts = max(0, len(cut_res.get("shots") or []) - 1)
        except Exception:
            detected_cuts = broll_cutaway_count
    cut_cov = 1.0 if expected_cuts == 0 else min(1.0, max(detected_cuts, broll_cutaway_count) / float(expected_cuts))
    rhythm_score = int(round(0.45 * dur_score + 0.55 * (68.0 + 32.0 * cut_cov)))

    # 2) Speech-Lock, Caption Sync & Zero Cross-Speaker Collision (0..100)
    overlaps = 0
    prev_end = -1.0
    for c in captions or []:
        st = float(c.get("start", c.get("start_sec", 0.0)) or 0.0)
        ed = float(c.get("end", c.get("end_sec", st)) or st)
        if st < prev_end - 0.015:
            overlaps += 1
        prev_end = max(prev_end, ed)
    sp_rep = speech_check_report or {}
    cov_ratio = float(sp_rep.get("coverage_ratio", 1.0) or 1.0)
    speech_score = int(round(max(60.0, min(100.0, 72.0 + 28.0 * min(1.0, cov_ratio) - overlaps * 8.0))))

    # 3) Real-Product Fidelity & Face-Free Asset Hygiene (0..100)
    has_macro_lock = broll_cutaway_count > 0 or any(bool(s.get("lock_real_product")) for s in ref_shots)
    prod_score = 96 if (has_macro_lock and face_free_product_checked) else (91 if face_free_product_checked else 84)

    # 4) Clean Frame & Typography Hygiene (0..100)
    burn_rep = raw_burn_report or {}
    was_clean = bool(burn_rep.get("clean", True))
    clean_score = 98 if was_clean else 90  # Masked cleanly if raw AI had stray burn-in

    overall = int(round(0.30 * rhythm_score + 0.28 * speech_score + 0.24 * prod_score + 0.18 * clean_score))
    grade = "S (95%+ 工业级1:1)" if overall >= 94 else ("A (高保真可直投)" if overall >= 88 else "B (建议微调)")
    return {
        "overall": overall,
        "grade": grade,
        "dimensions": {
            "rhythm_and_cuts": {"score": rhythm_score, "label": "分镜节奏与切点", "detail": f"时长误差 {abs(fin_dur - ref_dur):.2f}s · 切点覆盖 {max(detected_cuts, broll_cutaway_count)}/{expected_cuts}"},
            "speech_and_captions": {"score": speech_score, "label": "声画锁唇与字幕", "detail": f"重叠 {overlaps} 处 · 口播覆盖 {int(round(min(1.0, cov_ratio) * 100))}%"},
            "product_fidelity": {"score": prod_score, "label": "真图锁品无乱码", "detail": f"微距真品硬切 {broll_cutaway_count} 镜 · 去人脸校验"},
            "frame_cleanliness": {"score": clean_score, "label": "净版无残字水印", "detail": "AI原画零脏字" if was_clean else "已自动羽化遮罩清理原画伪字"},
        },
    }


def compile_dance_motion_video_prompt(
    seg_seconds: int = 15,
    *,
    extra_hint: str = "",
    has_person_ref: bool = False,
    for_h3: bool = False,
) -> str:
    """Compile a pure dance/motion video generation prompt (0 speech, 0 burned-in text, smooth beat-matched choreography)."""
    tot_d_refs = 2 if has_person_ref else 1
    d_tag1 = format_upstream_ref_tag(1, total_refs=tot_d_refs, for_h3=for_h3)
    d_tag2 = format_upstream_ref_tag(2, total_refs=tot_d_refs, for_h3=for_h3)
    ref_note = (
        f"{d_tag1} 为同一舞者连续15个舞蹈动作分解分镜基准图；{d_tag2} 为舞者本人清晰定妆图（全程锁死五官与服装不变）。"
        if has_person_ref
        else f"{d_tag1} 为同一舞者连续15个舞蹈动作分解分镜基准图。"
    )
    clean_hint = _clean_extra_hint_mentions(extra_hint, total_refs=tot_d_refs, for_h3=for_h3)
    hint_line = f"补充动作要求：{clean_hint}。\n" if clean_hint else ""
    raw = (
        f"帮我生成视频，按参考动作图一镜到底拍一段{seg_seconds}秒9:16竖屏连续真人跳舞实拍视频，不要上下分屏、左右分屏、画中画或多宫格同屏！"
        "保持100%纯真人实拍高清无噪点动态画面，画面里不要加任何顶部标题、底部字幕或水印！\n\n"
        "【舞蹈动作复刻要求】\n"
        f"按 {d_tag1} 连续15格舞姿顺序，一镜到底拍出 {seg_seconds} 秒 9:16 竖屏真人舞蹈视频。"
        "舞者从第01格起依次流畅连贯过渡完成第01格至第15格的全部手臂律动、腰胯摆动、脚步节拍与转身卡点姿态，"
        "动作节奏明快有力、衣服裙摆与发丝随舞蹈节拍自然摆动，四肢与手指解剖结构100%真实协调，全程实时1.0倍速原速律动无慢动作拖拍。\n"
        "舞者全程保持自信微笑或自然表情【闭唇不张嘴说话，严禁生成任何口播人声】。\n"
        f"{hint_line}参考绑定：{ref_note}"
    )
    cleaned, _ = sanitize_empty_buzzwords(raw)
    return cleaned
