"""ASS e-commerce subtitles, AI keyword highlights, semantic CTA cart arrows, RapidOCR watermark clean, and MP4 timeline composer."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import threading
from typing import Any

from .config import (
    ASPECTS,
    ASSETS,
    DATA,
    DEFAULT_CTA_KEYWORDS,
    SUBTITLE_PRESETS,
    TITLE_STYLE_PRESETS,
    atomic_json,
)
from .media_engine import (
    SDR_COLOR_TAGS,
    detect_black_bars,
    detect_nvenc,
    file_fingerprint,
    managed_temp_workdir,
    probe_media,
    render_cover_image,
    run_ffmpeg,
    strip_metadata_and_embed_cover,
    video_encode_args,
)

_OCR_LOCK = threading.RLock()
_OCR_ENGINE: Any = None
_WM_CACHE_LOCK = threading.RLock()
_WM_MEMO: dict[str, list[dict[str, Any]]] = {}

_SPEAKER_PREFIX_RE = re.compile(
    r"^\s*(?:[\[【(（][^\]】)）]{1,12}[\]】)）]\s*|[A-Za-z0-9\u4e00-\u9fff]{1,8}\s*[:：]\s*)"
)
_QUOTE_TRIM_CHARS = " \t\r\n\"'“”‘’「」『』"

_AUTO_HIGHLIGHT_RE = re.compile(
    r"(?:立减|直降|省了?|不到|只要)\s*[0-9零一二两三四五六七八九十百千万]+(?:\.[0-9]+)?\s*(?:元|块|折|%)?"
    r"|拍[0-9一二两三四五]+发[0-9一二两三四五]+"
    r"|买[0-9一二两三四五]+送[0-9一二两三四五]+"
    r"|第[0-9一二三四五六七八九十]+[代档步层款]"
    r"|[0-9]+(?:\.[0-9]+)?\s*(?:℃|度|档|秒|分钟|小时|天|年|倍|折|元|块|米|厘米|cm|mm|毫米|克|g|斤|kg|公斤|ml|毫升|L|升|W|瓦|mAh|毫安|%|双|件|套|盒|瓶|袋|包|片|只|个|条|张|本|层)"
    r"|[零一二两三四五六七八九十百千万半]+\s*(?:度|档|秒|分钟|小时|天|年|倍|折|块|斤|双|件|套|盒|瓶|袋|包|片|只|条|层)",
    re.IGNORECASE,
)


def ass_escape_path(path: str | Path) -> str:
    """Escape a filesystem path for FFmpeg `ass=` / `subtitles=` / `fontfile=` filter expressions."""
    raw = str(Path(path).resolve()).replace("\\", "/")
    out: list[str] = []
    for ch in raw:
        if ch in (":", "'", "[", "]", ",", ";"):
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def find_cjk_font_raw(bold: bool = True) -> str:
    """Resolve raw forward-slash path to Windows Microsoft YaHei (`msyhbd.ttc` / `msyh.ttc`)."""
    candidates = (
        ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"]
        if bold
        else ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/Deng.ttf"]
    )
    for cand in candidates:
        if Path(cand).is_file():
            return cand
    return "C:/Windows/Fonts/msyh.ttc"


def find_cjk_font(bold: bool = True) -> str:
    """Resolve `C:/Windows/Fonts/msyhbd.ttc` or `msyh.ttc` safely formatted for FFmpeg/ASS (`ass_escape_path`)."""
    return ass_escape_path(find_cjk_font_raw(bold=bold))


def _hex_to_ass_bgr(hex_color: str) -> str:
    s = str(hex_color or "#FFFFFF").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return "FFFFFF"
    r, g, b = s[0:2], s[2:4], s[4:6]
    return f"{b.upper()}{g.upper()}{r.upper()}"


def _ass_style_color(hex_color: str, opacity: float = 1.0) -> str:
    op = max(0.0, min(1.0, float(opacity)))
    alpha = int(round((1.0 - op) * 255.0))
    return f"&H{alpha:02X}{_hex_to_ass_bgr(hex_color)}"


def _ass_time(sec: float) -> str:
    cs_total = max(0, int(round(float(sec) * 100.0)))
    hrs = cs_total // 360000
    rem = cs_total % 360000
    mins = rem // 6000
    rem %= 6000
    secs = rem // 100
    cs = rem % 100
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _escape_ass_plain(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", r"\\")
        .replace("{", "｛")
        .replace("}", "｝")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", r"\N")
    )


def _clean_caption_line(raw: str, *, strip_quotes: bool = True) -> str:
    s = str(raw or "").strip()
    if strip_quotes:
        s = _SPEAKER_PREFIX_RE.sub("", s)
        s = s.strip(_QUOTE_TRIM_CHARS)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _visual_char_units(text: str) -> float:
    total = 0.0
    for ch in text:
        total += 0.56 if ord(ch) < 128 else 1.0
    return max(0.5, total)


def _wrap_subtitle_text(text: str, max_chars: int) -> list[str]:
    limit = max(6, int(max_chars or 13))
    if len(text) <= limit:
        return [text]
    # Split cleanly near midpoint on punctuation or whitespace if possible
    mid = len(text) // 2
    best_idx = -1
    for offset in range(0, min(6, mid)):
        for cand in (mid + offset, mid - offset):
            if 2 <= cand < len(text) - 2 and text[cand] in "，,。！？!?；;、 ":
                best_idx = cand + 1
                break
        if best_idx > 0:
            break
    if best_idx > 0:
        l1 = text[:best_idx].strip(" ，,、")
        l2 = text[best_idx:].strip(" ，,、")
        if l1 and l2:
            return [l1, l2]
    return [text[:limit], text[limit : limit * 2]]


def _parse_csv_terms(raw_csv: str) -> list[str]:
    if not raw_csv:
        return []
    seen: set[str] = set()
    terms: list[str] = []
    for part in re.split(r"[,，;；|\r\n]+", str(raw_csv)):
        t = part.strip()
        if not t:
            continue
        k = t.casefold()
        if k not in seen:
            seen.add(k)
            terms.append(t)
    return terms


def detect_cta_trigger_windows(
    captions: list[dict],
    keywords_csv: str,
    lead_sec: float = 0.15,
    duration_sec: float = 2.2,
    cooldown_sec: float = 4.5,
) -> list[tuple[float, float, str]]:
    """Scan `captions` for CTA trigger phrases and emit `(win_start, win_end, matched_kw)` respecting `cooldown_sec`."""
    keywords = _parse_csv_terms(keywords_csv)
    if not keywords or not captions:
        return []

    lead = max(0.0, float(lead_sec))
    dur = max(0.4, float(duration_sec))
    cooldown = max(0.0, float(cooldown_sec))

    ordered = sorted(captions, key=lambda c: float(c.get("start", 0.0) or 0.0))
    windows: list[tuple[float, float, str]] = []
    last_trigger_start = -1e9

    for cap in ordered:
        txt = str(cap.get("text") or "").strip()
        if not txt:
            continue
        start = max(0.0, float(cap.get("start", 0.0) or 0.0))
        end = max(start, float(cap.get("end", start) or start))
        if (start - last_trigger_start) < cooldown:
            continue

        matched_kw = ""
        best_pos = len(txt) + 1
        txt_low = txt.casefold()
        for kw in keywords:
            pos = txt_low.find(kw.casefold())
            if pos >= 0 and pos < best_pos:
                best_pos = pos
                matched_kw = kw

        if matched_kw:
            w_start = round(max(0.0, start - lead), 3)
            w_end = round(min(end + 0.8, start + dur), 3)
            if w_end <= w_start + 0.15:
                w_end = round(w_start + min(dur, 0.8), 3)
            windows.append((w_start, w_end, matched_kw))
            last_trigger_start = start

    return windows


def _apply_ass_highlights(
    line: str,
    *,
    auto_highlight: bool,
    custom_words: list[str],
    base_bgr: str,
    hi_bgr: str,
    scale_pct: int,
) -> str:
    spans: list[tuple[int, int]] = []

    for cw in sorted(custom_words, key=len, reverse=True):
        if not cw:
            continue
        for m in re.finditer(re.escape(cw), line, flags=re.IGNORECASE):
            spans.append((m.start(), m.end()))

    if auto_highlight:
        for m in _AUTO_HIGHLIGHT_RE.finditer(line):
            spans.append((m.start(), m.end()))

    if not spans:
        return _escape_ass_plain(line)

    # Keep up to 2 non-overlapping spans (priority order, then left-to-right)
    accepted: list[tuple[int, int]] = []
    for s_i, e_i in spans:
        if e_i <= s_i:
            continue
        if any(not (e_i <= a_s or s_i >= a_e) for a_s, a_e in accepted):
            continue
        accepted.append((s_i, e_i))
        if len(accepted) >= 2:
            break

    accepted.sort(key=lambda x: x[0])
    chunks: list[str] = []
    cursor = 0
    for s_i, e_i in accepted:
        if s_i > cursor:
            chunks.append(_escape_ass_plain(line[cursor:s_i]))
        word_esc = _escape_ass_plain(line[s_i:e_i])
        chunks.append(
            f"{{\\c&H{hi_bgr}&\\fscx{scale_pct}\\fscy{scale_pct}}}{word_esc}"
            f"{{\\c&H{base_bgr}&\\fscx100\\fscy100}}"
        )
        cursor = e_i
    if cursor < len(line):
        chunks.append(_escape_ass_plain(line[cursor:]))
    return "".join(chunks)


def build_ass_subtitles_and_overlays(
    out_ass: str | Path,
    *,
    width: int,
    height: int,
    total_duration: float,
    captions: list[dict],
    settings: dict,
) -> dict[str, Any]:
    """Generate a single UTF-8-BOM `.ass` script with e-commerce subtitles, top titles, semantic CTA arrow, and anti-theft watermark."""
    dest = Path(out_ass)
    dest.parent.mkdir(parents=True, exist_ok=True)

    w = max(64, int(width))
    h = max(64, int(height))
    dur_total = max(0.1, float(total_duration))
    res_scale = min(w, h) / 1080.0
    seed_val = int(settings.get("export_seed") or int(dur_total * 1000) + w)
    rng = random.Random(seed_val)

    # 1. Resolve Subtitle Preset + Custom Font/Color/Layout Overrides
    from .font_hub import FontHub
    fhub = FontHub()
    fonts_dir_path = fhub.ensure_fonts_bundle_dir()

    sub_preset_key = str(settings.get("subtitle_preset") or "ecom_yellow")
    if settings.get("subtitle_random_preset"):
        sub_preset_key = rng.choice(list(SUBTITLE_PRESETS.keys()))
    sub_preset = dict(SUBTITLE_PRESETS.get(sub_preset_key) or SUBTITLE_PRESETS["ecom_yellow"])

    # Apply explicit per-task subtitle overrides when set
    if str(settings.get("subtitle_color") or "").strip():
        sub_preset["color"] = str(settings["subtitle_color"]).strip()
    if str(settings.get("subtitle_outline_color") or "").strip():
        sub_preset["outline"] = str(settings["subtitle_outline_color"]).strip()
    if float(settings.get("subtitle_outline_width") or 0.0) > 0.0:
        sub_preset["outline_width"] = float(settings["subtitle_outline_width"])
    if str(settings.get("subtitle_bg_color") or "").strip():
        sub_preset["bg_color"] = str(settings["subtitle_bg_color"]).strip()
    if float(settings.get("subtitle_bg_opacity", -1.0) or -1.0) >= 0.0:
        sub_preset["bg_opacity"] = float(settings["subtitle_bg_opacity"])
    if str(settings.get("subtitle_highlight_color") or "").strip():
        sub_preset["highlight_color"] = str(settings["subtitle_highlight_color"]).strip()

    raw_sub_font = str(settings.get("subtitle_font") or sub_preset.get("font") or "Microsoft YaHei")
    sub_font_name = fhub.resolve_ass_font_family(raw_sub_font)

    # 2. Resolve Title Preset + Custom Font & Layout Overrides
    title_preset_key = str(settings.get("title_preset") or "bold_pain_gold")
    if settings.get("title_random_preset"):
        title_preset_key = rng.choice(list(TITLE_STYLE_PRESETS.keys()))
    title_preset = dict(TITLE_STYLE_PRESETS.get(title_preset_key) or TITLE_STYLE_PRESETS["bold_pain_gold"])
    raw_title_font = str(settings.get("title_font") or title_preset.get("font") or "ZCOOL QingKe HuangYou")
    title_font_name = fhub.resolve_ass_font_family(raw_title_font)

    tlayout = dict(settings.get("text_layout") or {})
    letter_sp = round(float(tlayout.get("letter_spacing", 1.0) or 0.0) * res_scale, 2)
    margin_lr = max(16, int(round(w * max(0.03, min(0.24, float(tlayout.get("side_margin", 0.08) or 0.08))))))
    center_x_ratio = max(0.20, min(0.80, float(tlayout.get("center_x", 0.50) or 0.50)))

    sub_size = max(20, int(round(float(settings.get("subtitle_size") or sub_preset["size"]) * res_scale)))
    sub_bg_op = float(sub_preset.get("bg_opacity") or 0.0)
    sub_border_style = 3 if sub_bg_op > 0.02 else 1
    sub_primary = _ass_style_color(sub_preset["color"], 1.0)
    if sub_border_style == 3:
        sub_outline_col = _ass_style_color(sub_preset.get("bg_color", "#000000"), sub_bg_op)
        sub_back_col = sub_outline_col
        sub_outline_w = round(max(10.0, 14.0 * res_scale), 1)
        sub_shadow = 0.0
    else:
        sub_outline_col = _ass_style_color(sub_preset.get("outline", "#111111"), 1.0)
        sub_back_col = _ass_style_color("#000000", 0.50)
        sub_outline_w = round(max(1.0, float(sub_preset.get("outline_width", 4.0)) * res_scale), 1)
        sub_shadow = round(1.5 * res_scale, 1)

    styles: list[str] = [
        (
            f"Style: SubMain,{sub_font_name},{sub_size},"
            f"{sub_primary},{sub_primary},{sub_outline_col},{sub_back_col},"
            f"{-1 if sub_preset.get('bold', True) else 0},0,0,0,100,100,{letter_sp},0,"
            f"{sub_border_style},{sub_outline_w},{sub_shadow},5,{margin_lr},{margin_lr},24,1"
        )
    ]

    for idx in (1, 2, 3):
        lcfg = dict(title_preset.get(f"line{idx}") or {})
        tsz = max(22, int(round(float(lcfg.get("size", 58)) * res_scale)))
        t_bg_op = float(lcfg.get("bg_opacity") or 0.0)
        t_bstyle = 3 if t_bg_op > 0.02 else 1
        t_prim = _ass_style_color(lcfg.get("color", "#FFFFFF"), 1.0)
        if t_bstyle == 3:
            t_out_c = _ass_style_color(lcfg.get("bg", "#DC2626"), t_bg_op)
            t_back_c = t_out_c
            t_out_w = round(max(10.0, 14.0 * res_scale), 1)
            t_shad = 0.0
        else:
            t_out_c = _ass_style_color(lcfg.get("outline", "#111111"), 1.0)
            t_back_c = _ass_style_color("#000000", 0.55)
            t_out_w = round(max(1.5, float(lcfg.get("outline_width", 4.2)) * res_scale), 1)
            t_shad = round(2.0 * res_scale, 1)
        line_font = fhub.resolve_ass_font_family(str(lcfg.get("font") or title_font_name))
        styles.append(
            f"Style: TitleL{idx},{line_font},{tsz},{t_prim},{t_prim},{t_out_c},{t_back_c},"
            f"{-1 if lcfg.get('bold', True) else 0},0,0,0,100,100,{letter_sp},0,"
            f"{t_bstyle},{t_out_w},{t_shad},5,{margin_lr},{margin_lr},20,1"
        )

    # Cart Arrow & Pill Styles
    cart_fs = max(24, int(round(42 * res_scale)))
    pill_fs = max(22, int(round(36 * res_scale)))
    styles.append(
        f"Style: CartPointer,Microsoft YaHei,{cart_fs},&H002626DC,&H002626DC,&H00FFFFFF,&H70000000,"
        f"-1,0,0,0,100,100,1,0,1,{round(4.2 * res_scale, 1)},{round(2.0 * res_scale, 1)},1,10,10,10,1"
    )
    styles.append(
        f"Style: CartPill,Microsoft YaHei,{pill_fs},&H00FFFFFF,&H00FFFFFF,&H221C1CB9,&H221C1CB9,"
        f"-1,0,0,0,100,100,1,0,3,{round(11.0 * res_scale, 1)},0,1,10,10,10,1"
    )

    # Selling-Point Micro Badge Style (Top-Right Pop-In Pill when permanent top titles are off)
    badge_fs = max(20, int(round(34 * res_scale)))
    badge_font = fhub.resolve_ass_font_family("Source Han Sans SC")
    styles.append(
        f"Style: FeatBadge,{badge_font},{badge_fs},&H0062F0FF,&H0062F0FF,&H3814181F,&H3814181F,"
        f"-1,0,0,0,100,100,1,0,3,{round(10.0 * res_scale, 1)},0,9,16,16,16,1"
    )

    # Floating Watermark Style
    wm_cfg = dict(settings.get("floating_watermark") or {})
    wm_opacity = max(0.05, min(1.0, float(wm_cfg.get("opacity", 0.42) or 0.42)))
    wm_size = max(14, int(round(float(wm_cfg.get("size", 28) or 28) * res_scale)))
    wm_prim = _ass_style_color("#FFFFFF", wm_opacity)
    wm_out = _ass_style_color("#111111", wm_opacity * 0.75)
    styles.append(
        f"Style: FloatWM,Microsoft YaHei,{wm_size},{wm_prim},{wm_prim},{wm_out},&HFF000000,"
        f"-1,0,0,0,100,100,1,0,1,{round(1.6 * res_scale, 1)},0,5,12,12,12,1"
    )

    events: list[str] = []
    intro_split = max(0.0, float(settings.get("intro_split_sec", 0.0) or 0.0))

    # ==================== 1. Bottom E-Commerce Subtitles ====================
    sub_count = 0
    if bool(settings.get("subtitle_enabled", True)) and captions:
        intro_on = bool(settings.get("intro_subtitle_enabled", True))
        body_on = bool(settings.get("body_subtitle_enabled", True))
        y_pct = float(settings.get("subtitle_y_pct") or (float(sub_preset.get("y", 0.79)) * 100.0))
        if y_pct <= 1.5:
            y_pct *= 100.0
        sub_cx = int(round(w * center_x_ratio))
        sub_cy = int(round(h * max(0.15, min(0.93, y_pct / 100.0))))
        max_chars = max(7, int(settings.get("subtitle_max_chars") or 13))

        auto_hi = bool(settings.get("auto_highlight_keywords", True)) and bool(sub_preset.get("highlight_enabled", True))
        custom_hi = _parse_csv_terms(str(settings.get("custom_highlight_words") or ""))
        base_bgr = _hex_to_ass_bgr(sub_preset["color"])
        hi_bgr = _hex_to_ass_bgr(sub_preset.get("highlight_color", "#FF3B30"))
        hi_scale_pct = max(105, min(145, int(round(float(sub_preset.get("highlight_scale", 1.25)) * 100.0))))

        for cap in sorted(captions, key=lambda c: float(c.get("start", 0.0) or 0.0)):
            c_start = max(0.0, float(cap.get("start", 0.0) or 0.0))
            c_end = min(dur_total, float(cap.get("end", 0.0) or 0.0))
            if c_end <= c_start + 0.04:
                continue

            if intro_split > 0.01:
                if c_end <= intro_split + 0.02 and not intro_on:
                    continue
                if c_start >= intro_split - 0.02 and not body_on:
                    continue
                if c_start < intro_split < c_end:
                    if not intro_on and body_on:
                        c_start = intro_split
                    elif intro_on and not body_on:
                        c_end = intro_split
                if not intro_on and not body_on:
                    continue
            elif not body_on and not intro_on:
                continue

            strip_q = bool((settings.get("clone") or {}).get("strip_quotes", True))
            clean_txt = _clean_caption_line(str(cap.get("text") or ""), strip_quotes=strip_q)
            if not clean_txt or c_end <= c_start + 0.04:
                continue

            wrapped = _wrap_subtitle_text(clean_txt, max_chars=max_chars)
            longest_units = max(_visual_char_units(ln) for ln in wrapped)
            # Ensure even with 1.25x highlight scale, line stays within 90% width
            est_px = longest_units * sub_size * 1.12
            fit_fs_tag = ""
            if est_px > w * 0.90:
                shrunk = max(20, int(math.floor(sub_size * (w * 0.90) / est_px)))
                fit_fs_tag = f"\\fs{shrunk}"

            rendered_lines = [
                _apply_ass_highlights(
                    ln,
                    auto_highlight=auto_hi,
                    custom_words=custom_hi,
                    base_bgr=base_bgr,
                    hi_bgr=hi_bgr,
                    scale_pct=hi_scale_pct,
                )
                for ln in wrapped
            ]
            ass_body = r"\N".join(rendered_lines)
            events.append(
                f"Dialogue: 2,{_ass_time(c_start)},{_ass_time(c_end)},SubMain,,0,0,0,,"
                f"{{\\an5\\pos({sub_cx},{sub_cy}){fit_fs_tag}}}{ass_body}"
            )
            sub_count += 1

    # ==================== 2. Optional 1–3 Top Title Lines ====================
    title_count = 0
    raw_titles = settings.get("titles") or []
    if bool(settings.get("titles_enabled", False)) and isinstance(raw_titles, list):
        t_scope = str(settings.get("title_scope") or "all")
        t_start = intro_split if (t_scope == "after_intro" and intro_split < dur_total - 0.1) else 0.0
        t_end = dur_total
        if t_end > t_start + 0.08:
            base_top_y = float(tlayout.get("top_y") or (title_preset.get("line1") or {}).get("y") or 0.095)
            line_gap = float(tlayout.get("line_gap") or 0.055)
            for idx, raw_line in enumerate(raw_titles[:3], start=1):
                txt_line = str(raw_line or "").strip()
                if not txt_line:
                    continue
                lcfg = dict(title_preset.get(f"line{idx}") or {})
                base_tsz = max(22, int(round(float(lcfg.get("size", 58)) * res_scale)))
                units = _visual_char_units(txt_line)
                avail_ratio = max(0.55, 1.0 - 2.0 * (margin_lr / float(w)))
                max_w = w * avail_ratio
                eff_tsz = base_tsz
                if units * eff_tsz * 1.04 > max_w:
                    eff_tsz = max(22, int(math.floor(max_w / (units * 1.04))))
                row_y = base_top_y + (idx - 1) * line_gap
                ty = int(round(h * max(0.04, min(0.85, row_y))))
                tx = int(round(w * center_x_ratio))
                fs_override = f"\\fs{eff_tsz}" if eff_tsz != base_tsz else ""
                events.append(
                    f"Dialogue: 3,{_ass_time(t_start)},{_ass_time(t_end)},TitleL{idx},,0,0,0,,"
                    f"{{\\an5\\pos({tx},{ty}){fs_override}}}{_escape_ass_plain(txt_line)}"
                )
                title_count += 1

    # ==================== 3. Semantic Auto-Popping Shopping Cart Guide ====================
    cart_cfg = dict(settings.get("cart_arrow") or {})
    cta_windows: list[tuple[float, float, str]] = []
    if bool(cart_cfg.get("enabled", True)):
        kw_csv = str(cart_cfg.get("keywords") if cart_cfg.get("keywords") is not None else DEFAULT_CTA_KEYWORDS)
        cta_windows = detect_cta_trigger_windows(
            captions,
            kw_csv,
            lead_sec=float(cart_cfg.get("lead_sec", 0.15) or 0.15),
            duration_sec=float(cart_cfg.get("duration_sec", 2.2) or 2.2),
            cooldown_sec=float(cart_cfg.get("cooldown_sec", 4.5) or 4.5),
        )
        style_name = str(cart_cfg.get("style") or "red_3d_arrow")
        cx_px = int(round(max(0.04, min(0.75, float(cart_cfg.get("x", 0.06) or 0.06))) * w))
        cy_px = int(round(max(0.20, min(0.95, float(cart_cfg.get("y", 0.90) or 0.90))) * h))
        bounce_dx = max(14, int(round(26 * res_scale)))
        bounce_dy = max(14, int(round(26 * res_scale)))
        arrow_sz = max(38, int(round(68 * res_scale)))

        for w_s, w_e, matched_kw in cta_windows:
            seg_s = max(0.0, min(dur_total, w_s))
            seg_e = max(seg_s, min(dur_total, w_e))
            if seg_e <= seg_s + 0.10:
                continue

            # Emit smooth 0.38s diagonal bounce beats pointing toward (cx_px, cy_px)
            beat = 0.38
            cur = seg_s
            step_i = 0
            while cur < seg_e - 0.04:
                nxt = min(seg_e, cur + beat)
                if step_i % 2 == 0:
                    x1, y1, x2, y2 = cx_px + bounce_dx, cy_px - bounce_dy, cx_px, cy_px
                else:
                    x1, y1, x2, y2 = cx_px, cy_px, cx_px + bounce_dx, cy_px - bounce_dy

                if style_name == "gold_finger":
                    events.append(
                        f"Dialogue: 4,{_ass_time(cur)},{_ass_time(nxt)},CartPointer,,0,0,0,,"
                        f"{{\\an1\\move({x1},{y1},{x2},{y2})\\c&H15CCFA&\\3c&H111111&\\fs{arrow_sz}}}↙{{\\fs{cart_fs}}} 点小黄车"
                    )
                elif style_name == "pill_soft":
                    events.append(
                        f"Dialogue: 4,{_ass_time(cur)},{_ass_time(nxt)},CartPill,,0,0,0,,"
                        f"{{\\an1\\move({x1},{y1},{x2},{y2})}}↙ 点击左下角同款"
                    )
                elif style_name == "double_arrow":
                    events.append(
                        f"Dialogue: 4,{_ass_time(cur)},{_ass_time(nxt)},CartPointer,,0,0,0,,"
                        f"{{\\an1\\move({x1},{y1},{x2},{y2})\\c&H3BE6FF&\\3c&H1C1CB9&\\fs{arrow_sz}}}↙↙{{\\fs{cart_fs}}} 去抢购"
                    )
                else:
                    # Default `red_3d_arrow`: crisp vector 3D pointer + high-contrast CTA text
                    events.append(
                        f"Dialogue: 4,{_ass_time(cur)},{_ass_time(nxt)},CartPointer,,0,0,0,,"
                        f"{{\\an1\\move({x1},{y1},{x2},{y2})\\c&H2626DC&\\3c&HFFFFFF&\\fs{arrow_sz}}}↙{{\\fs{cart_fs}}} 同款在左下角"
                    )
                cur = nxt
                step_i += 1

    # ==================== 3b. Dynamic Selling-Point Micro Badges (When Permanent Top Titles Are Off) ====================
    badge_count = 0
    if (
        bool(settings.get("selling_badges_enabled", True))
        and not bool(settings.get("titles_enabled", False))
        and captions
    ):
        badge_rules: tuple[tuple[re.Pattern[str], str], ...] = (
            (re.compile(r"(长按开机|短按换挡)"), "长按开机 · 短按换挡"),
            (re.compile(r"(40度|50度|60度|三档)"), "40/50/60℃ 智能三档"),
            (re.compile(r"(整片发热|速热|持久锁温)"), "1分钟五指整片速热"),
            (re.compile(r"(长续航|一直供热)"), "大容量持久供热"),
            (re.compile(r"(防滑点胶|握车把)"), "掌心防滑 · 握把稳固"),
            (re.compile(r"(防水外层|防泼水|不湿手)"), "高密防泼水不湿手"),
            (re.compile(r"(用手机|不用摘|扫码)"), "灵敏触屏 · 扫码免摘"),
        )
        seen_badges: set[str] = set()
        last_badge_end = 1.5
        bx2 = int(round(w * 0.94))
        bx1 = int(round(w * 0.98))
        by = int(round(h * 0.115))
        for cap in sorted(captions, key=lambda c: float(c.get("start", 0.0) or 0.0)):
            cs = max(0.0, float(cap.get("start", 0.0) or 0.0))
            ce = min(dur_total, float(cap.get("end", 0.0) or 0.0))
            txt = str(cap.get("text") or "")
            if cs < last_badge_end + 0.35 or cs > dur_total - 1.2:
                continue
            for pat, label in badge_rules:
                if label not in seen_badges and pat.search(txt):
                    b_end = min(dur_total - 0.15, cs + 2.10)
                    events.append(
                        f"Dialogue: 3,{_ass_time(cs)},{_ass_time(b_end)},FeatBadge,,0,0,0,,"
                        f"{{\\an9\\fad(130,180)\\move({bx1},{by},{bx2},{by},0,180)}}{_escape_ass_plain(label)}"
                    )
                    seen_badges.add(label)
                    last_badge_end = b_end
                    badge_count += 1
                    break

    # ==================== 4. Anti-Theft Floating Watermark ====================
    wm_segments = 0
    wm_text = str(wm_cfg.get("text") or "").strip()
    if bool(wm_cfg.get("enabled", True)) and wm_text:
        wm_esc = _escape_ass_plain(wm_text)
        wm_mode = str(wm_cfg.get("mode") or "random_drift")
        if wm_mode == "fixed_top_right":
            events.append(
                f"Dialogue: 1,{_ass_time(0.0)},{_ass_time(dur_total)},FloatWM,,0,0,0,,"
                f"{{\\an9\\pos({int(w * 0.94)},{int(h * 0.06)})}}{wm_esc}"
            )
            wm_segments = 1
        elif wm_mode == "fixed_top_left":
            events.append(
                f"Dialogue: 1,{_ass_time(0.0)},{_ass_time(dur_total)},FloatWM,,0,0,0,,"
                f"{{\\an7\\pos({int(w * 0.06)},{int(h * 0.06)})}}{wm_esc}"
            )
            wm_segments = 1
        else:
            leg_sec = 4.5
            n_legs = max(1, int(math.ceil(dur_total / leg_sec)))
            pts: list[tuple[int, int]] = [
                (
                    rng.randint(int(w * 0.16), int(w * 0.84)),
                    rng.randint(int(h * 0.22), int(h * 0.72)),
                )
                for _ in range(n_legs + 1)
            ]
            for li in range(n_legs):
                ls = li * leg_sec
                le = min(dur_total, (li + 1) * leg_sec)
                if le <= ls + 0.04:
                    continue
                x1, y1 = pts[li]
                x2, y2 = pts[li + 1]
                events.append(
                    f"Dialogue: 1,{_ass_time(ls)},{_ass_time(le)},FloatWM,,0,0,0,,"
                    f"{{\\an5\\move({x1},{y1},{x2},{y2})}}{wm_esc}"
                )
                wm_segments += 1

    ass_header = [
        "[Script Info]",
        "Title: GuaShop E-Commerce Overlays",
        "ScriptType: v4.00+",
        f"PlayResX: {w}",
        f"PlayResY: {h}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: TV.709",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        *styles,
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        *events,
        "",
    ]
    dest.write_text("\n".join(ass_header), encoding="utf-8-sig")

    return {
        "ass_path": str(dest.resolve()),
        "fonts_dir": str(fonts_dir_path.resolve()),
        "subtitle_font": sub_font_name,
        "title_font": title_font_name,
        "subtitle_count": sub_count,
        "title_lines": title_count,
        "badge_count": badge_count,
        "cta_windows": cta_windows,
        "watermark_segments": wm_segments,
    }


def _get_rapid_ocr() -> Any:
    global _OCR_ENGINE
    with _OCR_LOCK:
        if _OCR_ENGINE is None:
            from rapidocr_onnxruntime import RapidOCR
            _OCR_ENGINE = RapidOCR()
        return _OCR_ENGINE


def _norm_wm_token(s: str) -> str:
    return re.sub(r"[\s【】\[\]「」「」()（）\"'“”‘’<>《》·•.,，。!！?？:：;；\-—_]+", "", str(s or "")).casefold()


def detect_watermark_boxes_cached(
    video_path: str | Path,
    text: str,
    cache_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Detect watermark bounding boxes via RapidOCR on 4 sampled frames, cached by file fingerprint (`0ms` reuse)."""
    terms = [_norm_wm_token(t) for t in _parse_csv_terms(text) if _norm_wm_token(t)]
    if not terms:
        return []
    p = Path(video_path)
    if not p.is_file():
        return []
    try:
        fp = file_fingerprint(p)
    except OSError:
        return []

    key_hash = hashlib.sha256(f"wm_v1|{fp}|{'|'.join(sorted(terms))}".encode("utf-8")).hexdigest()[:24]
    cdir = Path(cache_dir) if cache_dir is not None else (DATA / "watermark-cache")
    cdir.mkdir(parents=True, exist_ok=True)
    cfile = cdir / f"{key_hash}.json"

    with _WM_CACHE_LOCK:
        if key_hash in _WM_MEMO:
            return list(_WM_MEMO[key_hash])
        if cfile.is_file():
            try:
                cached = json.loads(cfile.read_text(encoding="utf-8"))
                if isinstance(cached, list):
                    _WM_MEMO[key_hash] = cached
                    return list(cached)
            except Exception:
                pass

    boxes: list[dict[str, Any]] = []
    try:
        import av
        import numpy as np

        info = probe_media(p)
        dur = float(info.get("duration") or 0.0)
        rot_k = int(round(float(info.get("rotation") or 0.0) / 90.0)) % 4
        sample_ts = sorted({round(max(0.0, min(max(0.0, dur - 0.04), dur * r)), 3) for r in (0.12, 0.36, 0.62, 0.86)}) if dur > 0.1 else [0.0]
        ocr = _get_rapid_ocr()

        with av.open(str(p)) as container:
            vstream = next((s for s in container.streams if s.type == "video"), None)
            if vstream is not None:
                tb = float(vstream.time_base) if vstream.time_base else (1.0 / 90000.0)
                for ts in sample_ts:
                    if ts > 0.05 and tb > 0:
                        try:
                            container.seek(max(0, int(ts / tb)), stream=vstream, any_frame=False, backward=True)
                        except Exception:
                            pass
                    chosen = None
                    steps = 0
                    for frame in container.decode(vstream):
                        chosen = frame
                        steps += 1
                        ft = float(frame.pts * tb) if (frame.pts is not None and tb > 0) else ts
                        if ft >= ts - 0.05 or steps >= 25:
                            break
                    if chosen is None:
                        continue
                    arr = chosen.to_ndarray(format="rgb24")
                    if rot_k:
                        arr = np.rot90(arr, k=rot_k)
                    fh, fw = int(arr.shape[0]), int(arr.shape[1])
                    if fh < 32 or fw < 32:
                        continue
                    # Downscale very high-res frames to <=960 long edge for fast OCR
                    max_side = max(fw, fh)
                    if max_side > 960:
                        from PIL import Image
                        sc = 960.0 / max_side
                        nw, nh = max(32, int(round(fw * sc))), max(32, int(round(fh * sc)))
                        arr_ocr = np.asarray(Image.fromarray(arr).resize((nw, nh), Image.Resampling.BILINEAR))
                    else:
                        nw, nh = fw, fh
                        arr_ocr = arr

                    ocr_res, _ = ocr(arr_ocr)
                    if not ocr_res:
                        continue
                    for item in ocr_res:
                        if not item or len(item) < 2:
                            continue
                        quad, rec_txt = item[0], str(item[1] or "")
                        norm_rec = _norm_wm_token(rec_txt)
                        if not norm_rec or not any(t in norm_rec for t in terms):
                            continue
                        xs = [float(pt[0]) / nw for pt in quad]
                        ys = [float(pt[1]) / nh for pt in quad]
                        x0, x1 = max(0.0, min(xs)), min(1.0, max(xs))
                        y0, y1 = max(0.0, min(ys)), min(1.0, max(ys))
                        bw, bh = x1 - x0, y1 - y0
                        pad_x, pad_y = bw * 0.16, bh * 0.20
                        rx = round(max(0.005, x0 - pad_x), 4)
                        ry = round(max(0.005, y0 - pad_y), 4)
                        rw = round(min(0.98 - rx, bw + 2 * pad_x), 4)
                        rh = round(min(0.98 - ry, bh + 2 * pad_y), 4)
                        if rw > 0.01 and rh > 0.01:
                            boxes.append({"x": rx, "y": ry, "w": rw, "h": rh, "text": rec_txt})
    except Exception:
        pass

    # Deduplicate heavily overlapping boxes so delogo doesn't stack redundantly
    merged: list[dict[str, Any]] = []
    for b in boxes:
        replaced = False
        for m in merged:
            if abs(b["x"] - m["x"]) < 0.04 and abs(b["y"] - m["y"]) < 0.04:
                nx0 = min(b["x"], m["x"])
                ny0 = min(b["y"], m["y"])
                nx1 = max(b["x"] + b["w"], m["x"] + m["w"])
                ny1 = max(b["y"] + b["h"], m["y"] + m["h"])
                m.update(x=round(nx0, 4), y=round(ny0, 4), w=round(nx1 - nx0, 4), h=round(ny1 - ny0, 4))
                replaced = True
                break
        if not replaced:
            merged.append(dict(b))

    with _WM_CACHE_LOCK:
        _WM_MEMO[key_hash] = merged
        try:
            atomic_json(cfile, merged)
        except OSError:
            pass
    return list(merged)


def _timeline_enable_expr(windows: list[tuple[float, float]]) -> str:
    parts = [f"between(t,{max(0.0, s):.3f},{e:.3f})" for s, e in windows if e > s + 0.02]
    return "+".join(parts)


def build_source_clean_vf(
    settings: dict,
    width: int,
    height: int,
    source_only_windows: list[tuple[float, float]] | None = None,
    detected_watermark_boxes: list[dict] | None = None,
) -> list[str]:
    """Build FFmpeg `boxblur` / `delogo` filter stages for `old_title_blur`, `old_subtitle_mask`, and `watermark_remover`."""
    w = max(64, (int(width) // 2) * 2)
    h = max(64, (int(height) // 2) * 2)
    stages: list[str] = []

    # 1. Top Old Title Blur
    if bool(settings.get("old_title_blur", False)):
        pct = max(5, min(55, int(settings.get("old_title_height_pct", 28) or 28)))
        th = max(16, (int(round(h * (pct / 100.0))) // 2) * 2)
        rad = max(4, min(22, min(w, th) // 5))
        en_part = ""
        if source_only_windows is not None:
            expr = _timeline_enable_expr(source_only_windows)
            if expr:
                en_part = f":enable='{expr}'"
            else:
                th = 0
        if th >= 16:
            stages.append(
                f"split[_otb0][_otb1];[_otb1]crop={w}:{th}:0:0,boxblur={rad}:2[_otb2];"
                f"[_otb0][_otb2]overlay=0:0{en_part},format=yuv420p"
            )

    # 2. Feathered / Soft Old Subtitle Blur Mask
    mask_cfg = dict(settings.get("old_subtitle_mask") or {})
    if bool(mask_cfg.get("enabled", False)):
        mx = max(0, min(w - 16, (int(round(float(mask_cfg.get("x", 0.08)) * w)) // 2) * 2))
        my = max(0, min(h - 16, (int(round(float(mask_cfg.get("y", 0.72)) * h)) // 2) * 2))
        mw = max(16, min(w - mx, (int(round(float(mask_cfg.get("w", 0.84)) * w)) // 2) * 2))
        mh = max(16, min(h - my, (int(round(float(mask_cfg.get("h", 0.14)) * h)) // 2) * 2))
        feather = max(2, int(mask_cfg.get("feather", 12) or 12))
        rad = max(2, min(24, feather, max(2, min(mw, mh) // 4 - 1)))
        opacity = max(0.10, min(1.0, float(mask_cfg.get("opacity", 0.92) or 0.92)))
        m_start = max(0.0, float(mask_cfg.get("start_sec", 0.0) or 0.0))
        m_end = max(m_start, float(mask_cfg.get("end_sec", 9999.0) or 9999.0))
        only_src = bool(mask_cfg.get("only_on_source", True))

        active_wins: list[tuple[float, float]] | None = None
        if only_src and source_only_windows is not None:
            active_wins = [
                (max(s, m_start), min(e, m_end))
                for s, e in source_only_windows
                if min(e, m_end) > max(s, m_start) + 0.02
            ]
        elif m_start > 0.01 or m_end < 9000.0:
            active_wins = [(m_start, m_end)]

        skip_mask = (active_wins is not None and len(active_wins) == 0)
        if not skip_mask:
            en_str = f":enable='{_timeline_enable_expr(active_wins)}'" if active_wins else ""
            stages.append(
                f"split[_osm0][_osm1];"
                f"[_osm1]crop={mw}:{mh}:{mx}:{my},boxblur={rad}:2,format=yuva420p,"
                f"colorchannelmixer=aa={opacity:.3f}[_osm2];"
                f"[_osm0][_osm2]overlay={mx}:{my}{en_str},format=yuv420p"
            )

    # 2b. Time-Windowed Localized AI Burned-Text Feather Masks (`settings["subtitle_masks"]`)
    extra_masks = settings.get("subtitle_masks")
    if isinstance(extra_masks, list) and extra_masks:
        for idx_m, em in enumerate(extra_masks[:8]):
            if not isinstance(em, dict):
                continue
            emx = max(0, min(w - 16, (int(round(float(em.get("x", 0.06)) * w)) // 2) * 2))
            emy = max(0, min(h - 16, (int(round(float(em.get("y", 0.72)) * h)) // 2) * 2))
            emw = max(16, min(w - emx, (int(round(float(em.get("w", 0.88)) * w)) // 2) * 2))
            emh = max(16, min(h - emy, (int(round(float(em.get("h", 0.14)) * h)) // 2) * 2))
            erad = max(2, min(22, max(2, min(emw, emh) // 4 - 1)))
            eop = max(0.20, min(1.0, float(em.get("opacity", 0.94) or 0.94)))
            est = max(0.0, float(em.get("start_sec", 0.0) or 0.0))
            eed = max(est + 0.05, float(em.get("end_sec", 9999.0) or 9999.0))
            een = f":enable='between(t,{est:.3f},{eed:.3f})'" if (est > 0.01 or eed < 9000.0) else ""
            stages.append(
                f"split[_esm{idx_m}a][_esm{idx_m}b];"
                f"[_esm{idx_m}b]crop={emw}:{emh}:{emx}:{emy},boxblur={erad}:2,format=yuva420p,"
                f"colorchannelmixer=aa={eop:.3f}[_esm{idx_m}c];"
                f"[_esm{idx_m}a][_esm{idx_m}c]overlay={emx}:{emy}{een},format=yuv420p"
            )

    # 3. RapidOCR Detected Watermark Boxes (`delogo`)
    wm_cfg = dict(settings.get("watermark_remover") or {})
    if (bool(wm_cfg.get("enabled", False)) or detected_watermark_boxes) and detected_watermark_boxes:
        for b in detected_watermark_boxes[:8]:
            rx, ry = float(b.get("x", 0.0)), float(b.get("y", 0.0))
            rw, rh = float(b.get("w", 0.0)), float(b.get("h", 0.0))
            bx = int(round(rx * w)) if rx <= 1.0 else int(round(rx))
            by = int(round(ry * h)) if ry <= 1.0 else int(round(ry))
            bw = int(round(rw * w)) if rw <= 1.0 else int(round(rw))
            bh = int(round(rh * h)) if rh <= 1.0 else int(round(rh))
            bx = max(2, min(w - 10, bx))
            by = max(2, min(h - 10, by))
            bw = max(8, min(w - bx - 2, bw))
            bh = max(8, min(h - by - 2, bh))
            stages.append(f"delogo=x={bx}:y={by}:w={bw}:h={bh}")

    return stages


def _resolve_bgm_file(settings: dict) -> Path | None:
    if not bool(settings.get("bgm_enabled", True)):
        return None
    raw = str(settings.get("bgm_path") or "").strip()
    if raw and Path(raw).is_file():
        return Path(raw).resolve()
    try:
        from .sfx_engine import ensure_groove_bgm_track
        ensure_groove_bgm_track()
    except Exception:
        pass
    music_dir = ASSETS / "music"
    if music_dir.is_dir():
        tracks = sorted(
            p for p in music_dir.iterdir()
            if p.is_file() and p.suffix.lower() in (".mp3", ".wav", ".m4a", ".aac", ".ogg")
        )
        if tracks:
            if bool(settings.get("bgm_lock_single", True)):
                return tracks[0]
            seed = int(settings.get("export_seed") or 0)
            return tracks[seed % len(tracks)]
    return None


def _compute_kept_intervals(total_dur: float, timeline_cuts: list) -> list[tuple[float, float]]:
    if not timeline_cuts:
        return [(0.0, total_dur)]
    cuts: list[tuple[float, float]] = []
    for item in timeline_cuts:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            cs = max(0.0, min(total_dur, float(item[0] or 0.0)))
            ce = max(cs, min(total_dur, float(item[1] or 0.0)))
            if ce > cs + 0.03:
                cuts.append((cs, ce))
    if not cuts:
        return [(0.0, total_dur)]
    cuts.sort()
    merged_cuts: list[list[float]] = []
    for cs, ce in cuts:
        if merged_cuts and cs <= merged_cuts[-1][1] + 0.02:
            merged_cuts[-1][1] = max(merged_cuts[-1][1], ce)
        else:
            merged_cuts.append([cs, ce])

    kept: list[tuple[float, float]] = []
    cur = 0.0
    for cs, ce in merged_cuts:
        if cs > cur + 0.04:
            kept.append((round(cur, 3), round(cs, 3)))
        cur = max(cur, ce)
    if total_dur > cur + 0.04:
        kept.append((round(cur, 3), round(total_dur, 3)))
    return kept or [(0.0, total_dur)]


def _remap_time_point(t: float, kept: list[tuple[float, float]]) -> float:
    acc = 0.0
    for ks, ke in kept:
        if t <= ks:
            return acc
        if t <= ke:
            return acc + (t - ks)
        acc += (ke - ks)
    return acc


def _remap_windows_for_cuts(
    windows: list[tuple[float, float]],
    kept: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for ws, we in windows:
        ns = _remap_time_point(ws, kept)
        ne = _remap_time_point(we, kept)
        if ne > ns + 0.03:
            out.append((round(ns, 3), round(ne, 3)))
    return out


def _antidup_vf(width: int, height: int, *, seed: int, is_intro: bool) -> str:
    rng = random.Random((seed * 1000003) ^ (0x51A7 if is_intro else 0x9E37))
    zoom = rng.uniform(1.030, 1.048)
    zw = max(width + 4, int(math.ceil(width * zoom / 2.0) * 2))
    zh = max(height + 4, int(math.ceil(height * zoom / 2.0) * 2))
    ox = rng.randrange(0, max(2, zw - width), 2)
    oy = rng.randrange(0, max(2, min(8, zh - height)) if is_intro else max(2, zh - height), 2)
    ct = 1.0 + rng.choice((-1, 1)) * rng.uniform(0.008, 0.016)
    sat = 1.0 + rng.choice((-1, 1)) * rng.uniform(0.010, 0.025)
    return f"scale={zw}:{zh}:flags=lanczos,crop={width}:{height}:{ox}:{oy},setsar=1,eq=contrast={ct:.4f}:saturation={sat:.4f}"


def compose_timeline_mp4(
    segments: list[dict],
    out_mp4: str | Path,
    *,
    audio_wav: str | Path | None,
    captions: list[dict],
    settings: dict,
    intro_split_sec: float = 0.0,
) -> dict[str, Any]:
    """Deterministic FFmpeg multi-segment e-commerce MP4 composer with SDR, source-clean, ASS burn, BGM ducking, and auto-cleanup."""
    if not segments:
        raise ValueError("合成时间轴为空：至少需要 1 个视频或图片片段")

    dest_mp4 = Path(out_mp4)
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)

    aspect = str(settings.get("aspect") or "9:16")
    def_w, def_h = ASPECTS.get(aspect, (1080, 1920))
    width = max(64, (int(settings.get("width") or def_w) // 2) * 2)
    height = max(64, (int(settings.get("height") or def_h) // 2) * 2)
    fps = max(15, min(60, int(settings.get("fps") or 30)))
    fit_mode = str(settings.get("fit") or "cover")
    hdr_to_sdr = bool(settings.get("hdr_to_sdr", True))
    auto_crop_bars = bool(settings.get("auto_crop_black_bars", True))
    quality_enhance = bool(settings.get("quality_enhance", True))
    export_seed = int(settings.get("export_seed") or 202606)

    intro_vol = max(0.0, float(settings.get("intro_volume_pct", 100) or 100) / 100.0)
    narr_vol = max(0.0, float(settings.get("narration_volume_pct", 105) or 105) / 100.0)
    bgm_vol = max(0.0, float(settings.get("bgm_volume_pct", 22) or 22) / 100.0)
    duck_bgm = bool(settings.get("duck_bgm", True))

    wm_rem_cfg = dict(settings.get("watermark_remover") or {})
    wm_rem_on = bool(wm_rem_cfg.get("enabled", False)) and bool(str(wm_rem_cfg.get("text") or "").strip())
    wm_rem_text = str(wm_rem_cfg.get("text") or "").strip()

    with managed_temp_workdir("guashop-compose-") as workdir:
        norm_clips: list[Path] = []
        source_windows: list[tuple[float, float]] = []
        t_cursor = 0.0

        # Step 1: Normalize each segment into uniform canvas, fps, SDR yuv420p, and 44.1kHz stereo audio
        for idx, seg in enumerate(segments):
            seg_path = Path(str(seg.get("path") or "")).resolve(strict=True)
            info = probe_media(seg_path)
            is_img = bool(seg.get("is_image", info.get("is_image", False)))
            is_src = bool(seg.get("is_source", False))
            keep_aud = bool(seg.get("keep_audio", False)) and (not is_img) and bool(info.get("has_audio", False))
            ken_burns = bool(seg.get("ken_burns", settings.get("story_ken_burns", False) if is_img else False))

            s_start = max(0.0, float(seg.get("start", 0.0) or 0.0))
            req_dur = float(seg.get("duration", 0.0) or 0.0)
            if req_dur <= 0.02:
                req_dur = 3.0 if is_img else max(0.2, float(info.get("duration") or 3.0) - s_start)
            if not is_img and float(info.get("duration") or 0.0) > s_start + 0.05:
                avail = float(info["duration"]) - s_start
                seg_dur = min(req_dur, avail)
            else:
                seg_dur = req_dur
            seg_dur = round(max(0.12, seg_dur), 3)

            vf_chain: list[str] = []
            if not is_img and auto_crop_bars:
                bb = detect_black_bars(seg_path)
                if bb is not None:
                    cw, ch, cx, cy = bb
                    vf_chain.append(f"crop={cw}:{ch}:{cx}:{cy}")

            if not is_img and hdr_to_sdr and info.get("is_hdr"):
                vf_chain.append(
                    "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                    "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=limited,format=yuv420p"
                )

            if is_img and ken_burns:
                kb_w = (int(round(width * 1.12)) // 2) * 2
                kb_h = (int(round(height * 1.12)) // 2) * 2
                pan_dir = 1 if (idx % 2 == 0) else -1
                vf_chain.append(
                    f"scale={kb_w}:{kb_h}:force_original_aspect_ratio=increase:flags=lanczos,"
                    f"crop={kb_w}:{kb_h},"
                    f"crop=w={width}:h={height}:x='(iw-ow)/2':y='(ih-oh)*(0.5{pan_dir * 0.35:+.2f}*(t/{seg_dur:.3f}-0.5))',"
                    f"setsar=1"
                )
            elif fit_mode == "contain":
                vf_chain.append(
                    f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
                )
            elif fit_mode == "blur":
                vf_chain.append(
                    f"split[_bg{idx}][_fg{idx}];"
                    f"[_bg{idx}]scale={width}:{height}:force_original_aspect_ratio=increase:flags=bilinear,"
                    f"crop={width}:{height},boxblur=24:2[_bgb{idx}];"
                    f"[_fg{idx}]scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos[_fgs{idx}];"
                    f"[_bgb{idx}][_fgs{idx}]overlay=(W-w)/2:(H-h)/2,setsar=1"
                )
            else:
                vf_chain.append(
                    f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
                    f"crop={width}:{height},setsar=1"
                )

            is_opening_seg = is_src or (intro_split_sec > 0.0 and t_cursor < intro_split_sec - 0.02)
            ad_enabled = bool(settings.get("antidup_intro", True)) if is_opening_seg else bool(settings.get("antidup_body", True))
            if ad_enabled and not (is_img and ken_burns):
                vf_chain.append(_antidup_vf(width, height, seed=export_seed + idx * 31, is_intro=is_opening_seg))

            if wm_rem_on and not is_img:
                wm_boxes = detect_watermark_boxes_cached(seg_path, wm_rem_text)
                if wm_boxes:
                    vf_chain.extend(
                        build_source_clean_vf(
                            {"watermark_remover": {"enabled": True}},
                            width,
                            height,
                            detected_watermark_boxes=wm_boxes,
                        )
                    )

            vf_chain.append(f"fps={fps},format=yuv420p")
            seg_out = workdir / f"seg_{idx:03d}.mp4"

            in_args: list[str] = []
            if is_img:
                in_args.extend(["-loop", "1", "-t", f"{seg_dur:.3f}", "-i", str(seg_path)])
            else:
                if s_start > 0.005:
                    in_args.extend(["-ss", f"{s_start:.3f}"])
                in_args.extend(["-t", f"{seg_dur:.3f}", "-i", str(seg_path)])

            if keep_aud:
                af_str = f"volume={intro_vol:.4f},aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,apad=whole_dur={seg_dur:.3f}"
                aud_map = ["-af", af_str]
            else:
                in_args.extend(["-f", "lavfi", "-t", f"{seg_dur:.3f}", "-i", f"anullsrc=r=44100:cl=stereo:d={seg_dur:.3f}"])
                aud_map = ["-map", "0:v:0", "-map", "1:a:0"]

            seg_ok = False
            for use_gpu in (True, False) if detect_nvenc() else (False,):
                cmd_seg = [
                    "-y",
                    *in_args,
                    *(aud_map if not keep_aud else ["-af", af_str]),
                    "-vf", ",".join(vf_chain),
                    "-t", f"{seg_dur:.3f}",
                    *video_encode_args(prefer_gpu=use_gpu, quality_enhance=False, fast_slice=True),
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                    *SDR_COLOR_TAGS,
                    str(seg_out),
                ]
                r_seg = run_ffmpeg(cmd_seg, timeout=180.0, check=False)
                if r_seg.returncode == 0 and seg_out.is_file() and seg_out.stat().st_size > 256:
                    seg_ok = True
                    break
            if not seg_ok:
                raise RuntimeError(f"片段归一化编码失败：{seg_path.name}")

            norm_clips.append(seg_out)
            if is_src:
                source_windows.append((round(t_cursor, 3), round(t_cursor + seg_dur, 3)))
            t_cursor = round(t_cursor + seg_dur, 3)

        # Step 2: Fast stream-copy concat of normalized segments
        concat_txt = workdir / "concat_list.txt"
        concat_lines = ["file '" + str(cp).replace("\\", "/").replace("'", "'\\''") + "'" for cp in norm_clips]
        concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
        concat_mp4 = workdir / "base_concat.mp4"
        run_ffmpeg(
            ["-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(concat_mp4)],
            timeout=120.0,
        )

        raw_total_dur = max(0.15, float(probe_media(concat_mp4).get("duration") or t_cursor))
        eff_intro_split = float(intro_split_sec or 0.0)
        if eff_intro_split <= 0.0 and source_windows and source_windows[0][0] == 0.0:
            eff_intro_split = source_windows[0][1]

        # Step 3: Optional timeline_cuts (trim before burning ASS + mixing BGM so watermarks & BGM stay seamless)
        kept_intervals = _compute_kept_intervals(raw_total_dur, settings.get("timeline_cuts") or [])
        has_cuts = not (len(kept_intervals) == 1 and kept_intervals[0][0] <= 0.01 and kept_intervals[0][1] >= raw_total_dur - 0.02)

        eff_captions = list(captions or [])
        eff_source_windows = list(source_windows)
        if has_cuts:
            remapped_caps: list[dict[str, Any]] = []
            for cap in eff_captions:
                ns = _remap_time_point(float(cap.get("start", 0.0) or 0.0), kept_intervals)
                ne = _remap_time_point(float(cap.get("end", 0.0) or 0.0), kept_intervals)
                if ne > ns + 0.04:
                    remapped_caps.append({**cap, "start": round(ns, 3), "end": round(ne, 3)})
            eff_captions = remapped_caps
            eff_source_windows = _remap_windows_for_cuts(source_windows, kept_intervals)
            eff_intro_split = _remap_time_point(eff_intro_split, kept_intervals)
            final_dur = round(sum(ke - ks for ks, ke in kept_intervals), 3)
        else:
            final_dur = round(raw_total_dur, 3)

        # Step 3b: Optional brisk e-commerce pacing (`ecom_pace_pct`, e.g. 105% = 1.05x snappy cadence)
        pace_ratio = max(0.90, min(1.18, float(settings.get("ecom_pace_pct", 100) or 100) / 100.0))
        use_pace = abs(pace_ratio - 1.0) >= 0.015
        if use_pace:
            eff_captions = [
                {
                    **c,
                    "start": round(float(c.get("start", c.get("start_sec", 0.0))) / pace_ratio, 3),
                    "end": round(float(c.get("end", c.get("end_sec", 0.0))) / pace_ratio, 3),
                    "start_sec": round(float(c.get("start", c.get("start_sec", 0.0))) / pace_ratio, 3),
                    "end_sec": round(float(c.get("end", c.get("end_sec", 0.0))) / pace_ratio, 3),
                }
                for c in eff_captions
            ]
            eff_source_windows = [(round(s / pace_ratio, 3), round(e / pace_ratio, 3)) for s, e in eff_source_windows]
            eff_intro_split = round(eff_intro_split / pace_ratio, 3)
            final_dur = round(max(0.15, final_dur / pace_ratio), 3)

        # Step 4: Build ASS Subtitles, Top Titles, Dynamic Feature Badges, Semantic CTA Arrow, and Floating Watermark
        ass_path = workdir / "overlays.ass"
        ass_settings = {**settings, "intro_split_sec": eff_intro_split}
        ass_meta = build_ass_subtitles_and_overlays(
            ass_path,
            width=width,
            height=height,
            total_duration=final_dur,
            captions=eff_captions,
            settings=ass_settings,
        )

        # Step 4b: Plan & Render 4-Layer Auto-SFX Bus + Detect Pain->Solution Pivot
        from .sfx_engine import detect_pain_to_solution_pivot, render_sfx_bus_wav

        sfx_enabled = bool(settings.get("sfx_enabled", True))
        sfx_preset = str(settings.get("sfx_preset") or "full_4layer")
        sfx_vol = max(0.0, min(1.8, float(settings.get("sfx_volume_pct", 80) or 80) / 100.0))
        pain_pivot_sec = detect_pain_to_solution_pivot(eff_captions, final_dur)
        sfx_meta: dict[str, Any] = {"pain_pivot_sec": pain_pivot_sec, "event_count": 0, "events": []}
        sfx_wav_path: Path | None = None
        if sfx_enabled and sfx_vol > 0.01 and (eff_captions or ass_meta.get("cta_windows")):
            sfx_wav_path = workdir / "auto_sfx_bus.wav"
            sfx_meta = render_sfx_bus_wav(
                sfx_wav_path,
                total_duration=final_dur,
                captions=eff_captions,
                cta_windows=ass_meta.get("cta_windows") or [],
                preset=sfx_preset,
                master_volume=sfx_vol,
                hard_cuts_sec=list(settings.get("hard_cuts_sec") or []) or None,
            )
            pain_pivot_sec = float(sfx_meta.get("pain_pivot_sec") or pain_pivot_sec)

        # Step 5: Assemble final video filter + 4-bus audio mix (Voice EQ + Auto-SFX + Two-Stage Ducked Groove BGM)
        inputs: list[str] = ["-i", str(concat_mp4)]
        next_in_idx = 1
        narr_idx: int | None = None
        if audio_wav is not None and Path(audio_wav).is_file():
            inputs.extend(["-i", str(Path(audio_wav).resolve())])
            narr_idx = next_in_idx
            next_in_idx += 1

        sfx_idx: int | None = None
        if sfx_wav_path is not None and sfx_wav_path.is_file():
            inputs.extend(["-i", str(sfx_wav_path)])
            sfx_idx = next_in_idx
            next_in_idx += 1

        bgm_file = _resolve_bgm_file(settings)
        bgm_idx: int | None = None
        if bgm_file is not None and bgm_vol > 0.001:
            bgm_start = max(0.0, float(settings.get("bgm_start_sec", 0.0) or 0.0))
            inputs.extend(["-stream_loop", "-1", "-ss", f"{bgm_start:.3f}", "-i", str(bgm_file)])
            bgm_idx = next_in_idx
            next_in_idx += 1

        fc_parts: list[str] = []

        # Video & base audio after optional timeline_cuts + brisk pacing
        pace_v = f",setpts=PTS/{pace_ratio:.5f}" if use_pace else ""
        pace_a = f",atempo={pace_ratio:.5f}" if use_pace else ""
        if has_cuts:
            sel_expr = _timeline_enable_expr(kept_intervals)
            fc_parts.append(f"[0:v]select='{sel_expr}',setpts=N/FRAME_RATE/TB{pace_v}[v_cut]")
            fc_parts.append(f"[0:a]aselect='{sel_expr}',asetpts=N/SR/TB{pace_a}[a_base]")
            v_cur = "[v_cut]"
        elif use_pace:
            fc_parts.append(f"[0:v]setpts=PTS/{pace_ratio:.5f}[v_cut]")
            fc_parts.append(f"[0:a]atempo={pace_ratio:.5f}[a_base]")
            v_cur = "[v_cut]"
        else:
            fc_parts.append("[0:a]acopy[a_base]")
            v_cur = "[0:v]"

        clean_stages = build_source_clean_vf(
            settings,
            width,
            height,
            source_only_windows=eff_source_windows,
            detected_watermark_boxes=None,
        )

        # Uniform Natural Commercial Clarity (STRICTLY zero time-sliced color jumps or yellow tints!)
        grade_stages: list[str] = []
        if bool(settings.get("visual_ecom_grade", True)):
            grade_stages.append("eq=contrast=1.035:saturation=1.03,unsharp=5:5:0.55:3:3:0.15")

        fonts_dir_esc = ass_escape_path(ass_meta.get("fonts_dir") or (DATA / "font-bundle"))
        v_filters = [*clean_stages, *grade_stages, f"ass=filename='{ass_escape_path(ass_path)}':fontsdir='{fonts_dir_esc}'", "format=yuv420p"]
        fc_parts.append(f"{v_cur}{','.join(v_filters)}[vout]")

        # Voice bus = [a_base] + optional [narr_a] (keep natural warm vocal timbre — only gentle sub-70Hz rumble trim!)
        voice_eq = "highpass=f=70"
        if narr_idx is not None:
            narr_pace = f",atempo={pace_ratio:.5f}" if use_pace else ""
            if has_cuts:
                sel_expr = _timeline_enable_expr(kept_intervals)
                fc_parts.append(
                    f"[{narr_idx}:a]aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                    f"aselect='{sel_expr}',asetpts=N/SR/TB{narr_pace},volume={narr_vol:.4f},apad=whole_dur={final_dur:.3f}[a_narr]"
                )
            else:
                fc_parts.append(
                    f"[{narr_idx}:a]aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo{narr_pace},"
                    f"volume={narr_vol:.4f},apad=whole_dur={final_dur:.3f}[a_narr]"
                )
            fc_parts.append(
                f"[a_base][a_narr]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,{voice_eq},"
                "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[voice_bus]"
            )
        else:
            fc_parts.append(f"[a_base]{voice_eq},aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[voice_bus]")

        # Combine Voice + Auto-SFX into Foreground Bus (`[fg_bus]`), keeping `[vb_sc]` pure voice for BGM ducking
        if bgm_idx is not None and duck_bgm:
            fc_parts.append("[voice_bus]asplit=2[vb_main][vb_sc]")
            v_for_fg = "[vb_main]"
        else:
            v_for_fg = "[voice_bus]"

        if sfx_idx is not None:
            fc_parts.append(
                f"[{sfx_idx}:a]atrim=0:{final_dur:.3f},asetpts=PTS-STARTPTS,"
                "aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[a_sfx]"
            )
            fc_parts.append(
                f"{v_for_fg}[a_sfx]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[fg_bus]"
            )
        else:
            fc_parts.append(f"{v_for_fg}acopy[fg_bus]")

        # Two-Stage Groove BGM Bus (Silent during 0..pain_pivot_sec when `bgm_after_pain_hook=True`) + Vocal Ducking
        if bgm_idx is not None:
            fade_out_st = max(0.0, final_dur - 0.8)
            bgm_entry = pain_pivot_sec if (bool(settings.get("bgm_after_pain_hook", True)) and pain_pivot_sec >= 1.8) else 0.0
            if bgm_entry >= 0.25:
                delay_ms = int(round(bgm_entry * 1000.0))
                fc_parts.append(
                    f"[{bgm_idx}:a]aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                    f"afade=t=in:st=0:d=0.85,adelay={delay_ms}|{delay_ms},atrim=0:{final_dur:.3f},asetpts=PTS-STARTPTS,"
                    f"volume={bgm_vol:.4f},afade=t=out:st={fade_out_st:.3f}:d=1.0[a_bgm]"
                )
            else:
                fc_parts.append(
                    f"[{bgm_idx}:a]atrim=0:{final_dur:.3f},asetpts=PTS-STARTPTS,"
                    f"aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
                    f"volume={bgm_vol:.4f},afade=t=out:st={fade_out_st:.3f}:d=0.8[a_bgm]"
                )

            if duck_bgm:
                fc_parts.append("[a_bgm][vb_sc]sidechaincompress=threshold=0.085:ratio=2.2:attack=35:release=260[bgm_duck]")
                fc_parts.append(
                    "[fg_bus][bgm_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                    "alimiter=limit=0.96[aout]"
                )
            else:
                fc_parts.append(
                    "[fg_bus][a_bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                    "alimiter=limit=0.96[aout]"
                )
        else:
            fc_parts.append("[fg_bus]alimiter=limit=0.96[aout]")

        filter_complex = ";".join(fc_parts)
        raw_out = workdir / "rendered_final.mp4"
        final_ok = False
        for use_gpu in (True, False) if detect_nvenc() else (False,):
            res_final = run_ffmpeg(
                [
                    "-y",
                    *inputs,
                    "-filter_complex", filter_complex,
                    "-map", "[vout]",
                    "-map", "[aout]",
                    "-t", f"{final_dur:.3f}",
                    *video_encode_args(prefer_gpu=use_gpu, quality_enhance=quality_enhance, fast_slice=False),
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                    *SDR_COLOR_TAGS,
                    "-map_metadata", "-1",
                    "-movflags", "+faststart",
                    str(raw_out),
                ],
                timeout=600.0,
                check=False,
            )
            if res_final.returncode == 0 and raw_out.is_file() and raw_out.stat().st_size > 512:
                final_ok = True
                break
        if not final_ok:
            raise RuntimeError("最终成片合成编码失败")

        # Step 6: Optional Cover Image & Clean Metadata Embed
        cover_title = str(settings.get("cover_title") or "").strip()
        if not cover_title:
            t_list = [str(x).strip() for x in (settings.get("titles") or []) if str(x).strip()]
            if t_list:
                cover_title = "\n".join(t_list[:2])

        cover_3x4_path: str | None = None
        if bool(settings.get("export_cover_3x4", False)):
            c34 = dest_mp4.with_name(f"{dest_mp4.stem}_封面3x4.jpg")
            cover_3x4_path = render_cover_image(raw_out, c34, title_text=cover_title, aspect="3:4")

        dest_mp4.unlink(missing_ok=True)
        shutil.move(str(raw_out), str(dest_mp4))
        if bool(settings.get("embed_first_frame_cover", True)):
            cov_jpg = workdir / "embedded_cover.jpg"
            render_cover_image(dest_mp4, cov_jpg, title_text=cover_title, aspect=aspect)
            strip_metadata_and_embed_cover(dest_mp4, cov_jpg)
        else:
            strip_metadata_and_embed_cover(dest_mp4, None)

    out_info = probe_media(dest_mp4)
    return {
        "output_mp4": str(dest_mp4.resolve()),
        "width": width,
        "height": height,
        "fps": fps,
        "duration": out_info.get("duration", final_dur),
        "bgm_used": str(bgm_file) if bgm_file else "",
        "cover_3x4": cover_3x4_path or "",
        "ass_summary": ass_meta,
        "sfx_summary": sfx_meta,
    }
