"""Clone Studio V2 Engine (`clone_v2_engine.py`) for 瓜瓜带货大师.

Implements 1:1 Reference Viral Cloner V2:
  1. Watermark-free share-link parser & downloader (`extract_url_from_share_text`, `parse_share_link`)
     supporting local files, direct HTTP/HTTPS `.mp4`/`.mov` (with loopback proxy bypass), Douyin/TikTok
     share links (`_ROUTER_DATA` / `RENDER_DATA` `playwm` -> `play` H.264 720p/1080p + optional TikHub fallback),
     and Golden 3-Second Hook scoring (`hook_score` 78..98).
  2. Bidirectional `@视频1` / `@图片N` <-> `<<<video_1>>>` / `<<<image_N>>>` <-> `<Picture N>` mention normalizer.
  3. Desensitized layout frame generator (`create_desensitized_layout_frame`) & 100% zero-distortion real
     product pixel lock compositor (`render_locked_product_preview`).
  4. Cross-category physical action & duration-budgeted copywriting rewriter (`rewrite_cross_product_shots`).
  5. Interactive per-shot workbench (`build_shot_table`, `get_run`, `update_shot_table`, `redraw_shot_preview`).
  6. Single-video V2 producer (`produce_single_v2`) with Ken-Burns fast path / Doubao Pool ¥0 / WeNew H3,
     unified TTS narration, 4-layer Auto-SFX timeline composition, and 8s ¥0 `recompose_snapshot` persistence.
  7. Multi-video concurrent batch queue (`batch_enqueue`, `batch_list`, `batch_remove`, `batch_run`) with
     automatic persona rotation.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import base64
import copy
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit
from urllib.request import url2pathname
import uuid

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps
import requests

from .clone_studio import (
    H3_SINGLE_SCREEN_LOCK_HEADER,
    PERSONA_PRESETS,
    CloneStudio,
    _call_flex,
    align_spoken_line_to_product,
    sanitize_natural_role_text,
)
from .compliance import auto_sanitize_script
from .forensics_1to1 import (
    _is_no_face_closeup_shot,
    analyze_video_forensics,
    annotate_offscreen_partner_cues,
    build_clean_notext_layout_sheet,
    build_dance_15pose_layout_sheet,
    build_real_product_locked_broll_frame,
    build_shot_physical_coord_clause,
    compile_auto_15grid_prompt,
    compile_auto_1to1_video_prompt,
    compile_dance_motion_15grid_prompt,
    compile_dance_motion_video_prompt,
    compile_seedance_master_take_prompt,
    format_upstream_ref_tag,
    compute_popost_speech_budget,
    count_spoken_units,
    evaluate_popost_4d_replication_score,
    is_reference_freebie_shot,
    lint_forensic_prompt,
    measure_frame_10pct_coords,
    parse_dialogue_turns,
    pick_sharp_open_eye_frame,
    prepare_face_free_product_image,
    render_10pct_grid_image,
    sanitize_empty_buzzwords,
    scan_ai_video_burned_text_masks,
    strip_dialogue_speaker_tags,
    target_product_has_freebie,
)
from .config import (
    ASPECTS,
    DATA,
    IMAGE_EXTS,
    OUTPUTS,
    SLOT_IDS,
    SLOT_LABELS,
    VIDEO_EXTS,
    Store,
    atomic_json,
    default_workspace_settings,
    now_iso,
)
from .media_engine import (
    SDR_COLOR_TAGS,
    detect_nvenc,
    detect_scene_cuts,
    extract_thumbnail,
    file_fingerprint,
    managed_temp_workdir,
    probe_media,
    run_ffmpeg,
    video_encode_args,
)
from .overlays import compose_timeline_mp4
from .product_hub import ProductHub, classify_slot_by_text, extract_selling_keywords
from .providers import ModelHub, _send_http
from .voice_hub import VoiceHub


MOBILE_IOS_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
)
LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})

_URL_IN_TEXT_RE = re.compile(
    r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+",
    re.IGNORECASE,
)
_BARE_SHORT_DOMAIN_RE = re.compile(
    r"(?:v\.douyin\.com|www\.douyin\.com|www\.iesdouyin\.com|vm\.tiktok\.com|www\.tiktok\.com)"
    r"/[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+",
    re.IGNORECASE,
)
_AWEME_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"/(?:video|note)/(\d{15,22})"),
    re.compile(r"/share/(?:video|slides|note)/(\d{15,22})"),
    re.compile(r"[?&](?:modal_id|aweme_id|item_ids|group_id)=(\d{15,22})"),
    re.compile(r"/v/(\d{15,22})\.html"),
)

_ANY_VIDEO_MENTION_RE = re.compile(
    r"<<<\s*video_(\d+)\s*>>>|@(?:原视频|参考视频|视频|video)\s*(\d*)",
    re.IGNORECASE,
)
_ANY_IMAGE_MENTION_RE = re.compile(
    r"<<<\s*image_(\d+)\s*>>>|<\s*Picture\s*(\d+)\s*>|@(?:图片|图|image|img)\s*(\d+)",
    re.IGNORECASE,
)

# Category-specific old-product gesture & noun tokens to scrub during cross-category replacement
_FOREIGN_PRODUCT_TOKENS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("手套",),
        (
            "戴上这套手套", "戴上手套", "套上手套", "摘下手套", "摘手套", "戴手套", "套手套",
            "手套内里", "五指手套", "两双手套", "一双手套", "加热手套", "发热手套", "手套",
            "握车把", "电动车把", "骑车冻手", "灵敏触屏", "扫码免摘",
        ),
    ),
    (
        ("保温杯", "水杯", "茶杯", "吨吨桶", "焖茶壶"),
        ("拧开杯盖", "喝热水", "倒进杯子", "杯盖", "保温杯", "水杯"),
    ),
    (
        ("筋膜枪", "按摩仪", "护颈仪"),
        ("筋膜枪", "按摩头", "怼在斜方肌", "按摩仪"),
    ),
    (
        ("冲锋衣", "羽绒服", "外套", "防晒衣"),
        ("穿上这件", "拉上衣领拉链", "冲锋衣", "羽绒服", "袖口魔术贴"),
    ),
    (
        ("地瓜", "红薯", "蜜薯", "烟薯", "紫薯"),
        ("掰开地瓜", "烤红薯", "流油蜜薯", "烟薯", "地瓜"),
    ),
    (
        ("字帖", "金童普", "地藏经", "临摹"),
        ("抄经", "临摹字帖", "地藏经", "金童普"),
    ),
)


def _is_loopback_url(url: str) -> bool:
    host = (urlsplit(str(url or "")).hostname or "").strip().lower()
    return host in LOOPBACK_HOSTS


def _http_call(method: str, url: str, **kwargs: Any) -> requests.Response:
    """Execute HTTP request bypassing system proxy on loopback hosts (`127.0.0.1`/`localhost`/`::1`)."""
    if _is_loopback_url(url):
        kwargs["proxies"] = {"http": None, "https": None}
    return _send_http(method, url, **kwargs)


def extract_url_from_share_text(raw: str) -> str:
    """Extract a clean HTTP/HTTPS URL (or existing local file path) from Douyin/TikTok share copy."""
    text = str(raw or "").strip()
    if not text:
        return ""

    unquoted = text.strip().strip("\"'“”‘’")
    if unquoted.lower().startswith("file://"):
        parsed_file = urlsplit(unquoted)
        local_cand = Path(url2pathname(parsed_file.path))
        if local_cand.is_file():
            return str(local_cand.resolve())

    try:
        if Path(unquoted).is_file():
            return str(Path(unquoted).resolve())
    except OSError:
        pass

    m = _URL_IN_TEXT_RE.search(text)
    if m:
        url = m.group(0).rstrip(".,;:!?)】>\"'”’，。；：！？")
        return url

    m_bare = _BARE_SHORT_DOMAIN_RE.search(text)
    if m_bare:
        return "https://" + m_bare.group(0).rstrip(".,;:!?)】>\"'”’，。；：！？")

    return ""


def normalize_mention_tokens(
    prompt: str,
    *,
    image_count: int = 0,
    has_video: bool = True,
) -> dict[str, str]:
    """Convert UI mentions (`@视频1`, `@图片1`, `@图1`) <-> canonical (`<<<video_1>>>`, `<<<image_1>>>`)
    AND H3 (`<Picture 1>`), clamping/removing out-of-range image mentions cleanly."""
    src = str(prompt or "").strip()
    max_img = max(0, int(image_count or 0))
    allow_vid = bool(has_video)

    # First pass: replace all video/image mention variants with internal sentinel markers
    # `[[[VID]]]` and `[[[IMG:k]]]` (or empty string when out-of-range and max_img == 0).
    def _sub_vid(_m: re.Match[str]) -> str:
        return "[[[VID:1]]]" if allow_vid else ""

    def _sub_img(m: re.Match[str]) -> str:
        if max_img <= 0:
            return ""
        raw_num = m.group(1) or m.group(2) or m.group(3) or "1"
        try:
            idx = int(raw_num)
        except ValueError:
            idx = 1
        if idx < 1:
            return ""
        clamped = min(max_img, idx)
        return f"[[[IMG:{clamped}]]]"

    staged = _ANY_VIDEO_MENTION_RE.sub(_sub_vid, src)
    staged = _ANY_IMAGE_MENTION_RE.sub(_sub_img, staged)
    # Deduplicate immediately adjacent identical sentinels (e.g. "@图片2 @图片5" clamped to 2)
    staged = re.sub(r"(\[\[\[IMG:\d+\]\]\])(?:\s*(?:[、,，]\s*)?\1)+", r"\1", staged)
    staged = re.sub(r"(\[\[\[VID:1\]\]\])(?:\s*(?:[、,，]\s*)?\1)+", r"\1", staged)

    def _tidy(s: str) -> str:
        s = re.sub(r"[ \t]{2,}", " ", s)
        s = re.sub(r"\s+([，,。！？!?；;：:])", r"\1", s)
        s = re.sub(r"([，,、]){2,}", r"\1", s)
        return s.strip(" ，,、")

    ui_out = staged.replace("[[[VID:1]]]", "@视频1")
    canon_out = staged.replace("[[[VID:1]]]", "<<<video_1>>>")
    h3_out = staged.replace("[[[VID:1]]]", "参考原片同款构图运镜")
    clean_out = staged.replace("[[[VID:1]]]", "")

    def _fmt_img(tag_fmt: str, text_in: str) -> str:
        return re.sub(
            r"\[\[\[IMG:(\d+)\]\]\]",
            lambda mm: tag_fmt.format(int(mm.group(1))) if tag_fmt else "",
            text_in,
        )

    return {
        "ui_prompt": _tidy(_fmt_img("@图片{}", ui_out)),
        "canonical_prompt": _tidy(_fmt_img("<<<image_{}>>>", canon_out)),
        "h3_prompt": _tidy(_fmt_img("<Picture {}>", h3_out)),
        "ref_prompt": _tidy(_fmt_img("参考图{}", h3_out)),
        "clean_text": _tidy(_fmt_img("", clean_out)),
    }


def create_desensitized_layout_frame(
    src_frame: Path | str,
    out_frame: Path | str,
    *,
    user_mask_path: str = "",
    blur_person_face: bool = False,
) -> Path:
    """Keep exact 1:1 framing, aspect ratio, posture silhouette, environment props, and actor sharpness of `src_frame`.
    Erases ONLY detected burned-in subtitle/caption text polygons via RapidOCR + Telea inpaint (instead of blindly blurring
    the top 12%, bottom 20%, and actor face!), and applies user-painted mask or face blur ONLY when `blur_person_face=True`."""
    src_p = Path(src_frame).resolve(strict=True)
    dst_p = Path(out_frame)
    dst_p.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(str(src_p)) as im:
        base_rgb = ImageOps.exif_transpose(im).convert("RGB")

    w, h = base_rgb.size
    min_dim = max(32, min(w, h))

    # 1. Clean burned-in caption/subtitle strokes via tight RapidOCR polygon inpainting (preserving umbrella, face & tabletop props!)
    working = base_rgb
    try:
        from .forensics_1to1 import _get_forensic_ocr

        ocr = _get_forensic_ocr()
        rgb_arr = np.array(base_rgb)
        bgr_arr = cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2BGR)
        if float(cv2.Laplacian(cv2.cvtColor(bgr_arr, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()) >= 5.0:
            res, _ = ocr(bgr_arr)
            t_mask = np.zeros((h, w), dtype=np.uint8)
            has_txt = False
            for box, _txt, sc in res or []:
                if float(sc or 0.0) < 0.40:
                    continue
                ys_b = [float(pt[1]) for pt in box]
                xs_b = [float(pt[0]) for pt in box]
                xc_pct = 100.0 * (0.5 * (min(xs_b) + max(xs_b))) / max(1, w)
                yc_pct = 100.0 * (0.5 * (min(ys_b) + max(ys_b))) / max(1, h)
                txt_l = str(_txt or "").strip().lower()
                is_wm = any(
                    wk in txt_l
                    for wk in ("@", "观看店铺", "书院", "抄经院", "旗舰店", "专卖店", "专营店", "ai生成", "抖音", "快手", "视频号", "小红书")
                ) or ((xc_pct <= 20.0 or xc_pct >= 80.0) and (yc_pct <= 29.0 or yc_pct >= 82.0))
                if yc_pct <= 25.5 or yc_pct >= 58.5 or is_wm:
                    cv2.fillPoly(t_mask, [np.array(box, dtype=np.int32)], 255)
                    has_txt = True
            if has_txt:
                k_sz = max(7, int(round(min_dim * 0.012)) | 1)
                t_mask = cv2.dilate(t_mask, np.ones((k_sz, k_sz), np.uint8), iterations=1)
                inp_bgr = cv2.inpaint(bgr_arr, t_mask, 5, cv2.INPAINT_TELEA)
                working = Image.fromarray(cv2.cvtColor(inp_bgr, cv2.COLOR_BGR2RGB))
    except Exception:
        working = base_rgb

    # 2. Apply user painted mask blur if valid; only blur upper-center face when explicitly swapping person (`blur_person_face=True`)
    has_valid_user_mask = False
    mp_str = str(user_mask_path or "").strip()
    if mp_str and Path(mp_str).is_file():
        try:
            with Image.open(mp_str) as um_raw:
                um_t = ImageOps.exif_transpose(um_raw)
                if "A" in um_t.getbands():
                    alpha_ch = um_t.getchannel("A")
                    a_min, a_max = alpha_ch.getextrema()
                    if a_min < 245 and a_max > 16:
                        mask_l = alpha_ch
                    else:
                        mask_l = um_t.convert("L")
                else:
                    mask_l = um_t.convert("L")

                if mask_l.size != (w, h):
                    mask_l = mask_l.resize((w, h), Image.Resampling.BILINEAR)
                m_min, m_max = mask_l.getextrema()
                if m_max > 20 and m_max > m_min:
                    norm_mask = mask_l.point(lambda px: 255 if px >= 28 else 0)
                    norm_mask = norm_mask.filter(ImageFilter.GaussianBlur(radius=max(8, int(round(min_dim * 0.018)))))
                    heavy_blur = working.filter(ImageFilter.GaussianBlur(radius=max(18, int(round(min_dim * 0.042)))))
                    working = Image.composite(heavy_blur, working, norm_mask)
                    has_valid_user_mask = True
        except Exception:
            has_valid_user_mask = False

    if blur_person_face and (not has_valid_user_mask):
        face_mask = Image.new("L", (w, h), 0)
        f_draw = ImageDraw.Draw(face_mask)
        fx0, fy0 = int(round(w * 0.30)), int(round(h * 0.11))
        fx1, fy1 = int(round(w * 0.70)), int(round(h * 0.41))
        f_draw.ellipse((fx0, fy0, fx1, fy1), fill=215)
        face_mask = face_mask.filter(ImageFilter.GaussianBlur(radius=max(12, int(round(min_dim * 0.028)))))
        face_blurred = working.filter(ImageFilter.GaussianBlur(radius=max(13, int(round(min_dim * 0.026)))))
        working = Image.composite(face_blurred, working, face_mask)

    fmt = "JPEG" if dst_p.suffix.lower() in {".jpg", ".jpeg"} else "PNG"
    save_kwargs: dict[str, Any] = {"quality": 93} if fmt == "JPEG" else {}
    working.save(str(dst_p), format=fmt, **save_kwargs)
    return dst_p.resolve()


def render_locked_product_preview(
    bg_or_desensitized: Path | str,
    product_img_path: Path | str,
    out_path: Path | str,
    *,
    scene_img_path: str = "",
) -> Path:
    """Composite crisp real purified product pixels (`product_img_path`) over softly blurred scene/layout
    with subtle studio drop shadow so LED digits, logos, and textures maintain 100% zero distortion."""
    prod_p = Path(product_img_path).resolve(strict=True)
    dst_p = Path(out_path)
    dst_p.parent.mkdir(parents=True, exist_ok=True)

    bg_cand = Path(scene_img_path) if (scene_img_path and Path(scene_img_path).is_file()) else Path(bg_or_desensitized)
    ref_size_cand = Path(bg_or_desensitized) if Path(bg_or_desensitized).is_file() else bg_cand

    if ref_size_cand.is_file():
        with Image.open(str(ref_size_cand)) as rim:
            rw, rh = ImageOps.exif_transpose(rim).size
    else:
        rw, rh = 1080, 1920

    # Ensure crisp high-res canvas while preserving exact aspect ratio
    if min(rw, rh) < 540:
        scale_up = 720.0 / float(max(1, min(rw, rh)))
        cw = max(360, (int(round(rw * scale_up)) // 2) * 2)
        ch = max(640, (int(round(rh * scale_up)) // 2) * 2)
    else:
        cw = (rw // 2) * 2
        ch = (rh // 2) * 2

    if bg_cand.is_file():
        with Image.open(str(bg_cand)) as bim:
            bg_rgb = ImageOps.exif_transpose(bim).convert("RGB")
            bg_fitted = ImageOps.fit(bg_rgb, (cw, ch), method=Image.Resampling.LANCZOS)
    else:
        bg_fitted = Image.new("RGB", (cw, ch), (34, 38, 46))

    blur_rad = max(10, int(round(min(cw, ch) * 0.018)))
    bg_soft = bg_fitted.filter(ImageFilter.GaussianBlur(radius=blur_rad))
    bg_soft = ImageEnhance.Brightness(bg_soft).enhance(0.92)
    canvas = bg_soft.convert("RGBA")

    with Image.open(str(prod_p)) as pim:
        prod_rgba = ImageOps.exif_transpose(pim).convert("RGBA")

    pw_orig, ph_orig = prod_rgba.size
    max_prod_w = int(round(cw * 0.70))
    max_prod_h = int(round(ch * 0.58))
    ratio = min(max_prod_w / float(max(1, pw_orig)), max_prod_h / float(max(1, ph_orig)))
    nw = max(64, int(round(pw_orig * ratio)))
    nh = max(64, int(round(ph_orig * ratio)))
    prod_scaled = prod_rgba.resize((nw, nh), Image.Resampling.LANCZOS)

    # Check if product image already has a real transparent cutout alpha channel
    alpha_band = prod_scaled.getchannel("A")
    a_min, _ = alpha_band.getextrema()
    if a_min >= 250:
        # Keep 100% of internal product pixels intact (critical for white products / LED screens),
        # applying only a sleek anti-aliased rounded studio card alpha edge.
        aa_scale = 2
        hi_mask = Image.new("L", (nw * aa_scale, nh * aa_scale), 0)
        h_draw = ImageDraw.Draw(hi_mask)
        corner_r = max(12, int(round(min(nw, nh) * 0.045))) * aa_scale
        h_draw.rounded_rectangle((0, 0, nw * aa_scale - 1, nh * aa_scale - 1), radius=corner_r, fill=255)
        card_alpha = hi_mask.resize((nw, nh), Image.Resampling.LANCZOS)
        prod_scaled.putalpha(card_alpha)
        eff_alpha = card_alpha
    else:
        eff_alpha = alpha_band

    px = (cw - nw) // 2
    py = max(int(round(ch * 0.13)), int(round(ch * 0.47)) - (nh // 2))

    # Render soft studio drop shadow underneath product
    shadow_pad = max(24, int(round(min(cw, ch) * 0.045)))
    shadow_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    shadow_alpha = eff_alpha.point(lambda a: int(round(a * 0.46)))
    shadow_tint = Image.new("RGBA", (nw, nh), (10, 14, 22, 255))
    shadow_tint.putalpha(shadow_alpha)
    off_y = max(6, int(round(ch * 0.013)))
    shadow_layer.paste(shadow_tint, (px, min(ch - nh, py + off_y)))
    shadow_blur_r = max(10, min(shadow_pad, int(round(min(cw, ch) * 0.024))))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=shadow_blur_r))

    canvas = Image.alpha_composite(canvas, shadow_layer)
    fg_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    fg_layer.paste(prod_scaled, (px, py), prod_scaled)
    canvas = Image.alpha_composite(canvas, fg_layer)

    out_rgb = canvas.convert("RGB")
    fmt = "JPEG" if dst_p.suffix.lower() in {".jpg", ".jpeg"} else "PNG"
    save_kwargs: dict[str, Any] = {"quality": 95} if fmt == "JPEG" else {}
    out_rgb.save(str(dst_p), format=fmt, **save_kwargs)
    return dst_p.resolve()


def _extract_balanced_json_after(html_text: str, marker: str) -> Any:
    """Extract and parse a brace-balanced JSON object/array immediately following `marker` in HTML."""
    pos = html_text.find(marker)
    if pos < 0:
        return None
    idx = pos + len(marker)
    n = len(html_text)
    while idx < n and html_text[idx] in " \t\r\n=":
        idx += 1
    if idx >= n or html_text[idx] not in "{[":
        return None

    open_ch = html_text[idx]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    in_str = False
    esc = False
    start = idx
    for cur in range(idx, min(n, idx + 4_000_000)):
        ch = html_text[cur]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                snippet = html_text[start : cur + 1]
                try:
                    return json.loads(snippet)
                except Exception:
                    return None
    return None


def _to_watermark_free_play_url(raw_url: str) -> str:
    """Upgrade Douyin/iesdouyin `playwm` URLs to watermark-free `play` URLs."""
    u = str(raw_url or "").strip().replace("\\u002F", "/").replace("\\/", "/")
    if not u:
        return ""
    if u.startswith("//"):
        u = "https:" + u
    u = re.sub(r"/playwm/", "/play/", u)
    u = re.sub(r"\bplaywm\b", "play", u)
    u = re.sub(r"([?&])watermark=\d+", r"\1watermark=0", u)
    return u


def _walk_aweme_payload(node: Any) -> dict[str, Any]:
    """Recursively locate `video` (`bit_rate` / `play_addr`), `desc`, and `aweme_id` inside Douyin/TikTok JSON."""
    best_urls: list[tuple[int, str]] = []
    title = ""
    aweme_id = ""

    def _visit(obj: Any) -> None:
        nonlocal title, aweme_id
        if isinstance(obj, dict):
            if not aweme_id:
                for id_k in ("aweme_id", "awemeId", "itemId", "group_id"):
                    v_id = str(obj.get(id_k) or "").strip()
                    if re.fullmatch(r"\d{15,22}", v_id):
                        aweme_id = v_id
                        break
            if not title:
                for t_k in ("desc", "item_title", "title", "share_title"):
                    v_t = str(obj.get(t_k) or "").strip()
                    if len(v_t) >= 2 and not v_t.startswith("http"):
                        title = v_t
                        break

            vid_obj = obj.get("video")
            if isinstance(vid_obj, dict):
                # 1) Inspect `bit_rate` gears: rank by REAL resolution, then real bitrate (HEVC is fine: FFmpeg decodes it;
                #    only a same-resolution tie prefers H.264). Never let 540p H.264 outrank a 1080p HEVC master.
                bit_rates = vid_obj.get("bit_rate") or vid_obj.get("bitRate") or []
                if isinstance(bit_rates, list):
                    for br in bit_rates:
                        if not isinstance(br, dict):
                            continue
                        is_hevc = bool(br.get("is_h265") or br.get("is_bytevc1") or str(br.get("CodecType") or "").lower() in {"h265", "bytevc1", "hevc"})
                        gear = str(br.get("gear_name") or br.get("GearName") or "").lower()
                        play_addr = br.get("play_addr") or br.get("PlayAddr") or {}
                        u_list = play_addr.get("url_list") or play_addr.get("UrlList") or []
                        try:
                            short_side = min(int(play_addr.get("width") or 0), int(play_addr.get("height") or 0))
                        except (TypeError, ValueError):
                            short_side = 0
                        if short_side <= 0:
                            m_g = re.search(r"(2160|1440|1080|720|540|480|360)", gear)
                            short_side = int(m_g.group(1)) if m_g else 0
                        try:
                            kbps = int(br.get("bit_rate") or br.get("BitRate") or 0) // 1000
                        except (TypeError, ValueError):
                            kbps = 0
                        # Base 100 keeps every bit_rate gear above plain `play_addr` fallbacks (<=65)
                        score = 100 + short_side * 10 + min(kbps, 9999) // 10 + (0 if is_hevc else 1)
                        for cand_u in (u_list if isinstance(u_list, list) else []):
                            clean_u = _to_watermark_free_play_url(str(cand_u))
                            if clean_u.startswith(("http://", "https://")):
                                best_urls.append((score, clean_u))

                # 2) Inspect `play_addr_h264` & `play_addr`
                for addr_key, base_sc in (("play_addr_h264", 65), ("play_addr", 45), ("playAddr", 45)):
                    pa = vid_obj.get(addr_key)
                    if isinstance(pa, dict):
                        u_list = pa.get("url_list") or pa.get("UrlList") or []
                        for cand_u in (u_list if isinstance(u_list, list) else []):
                            clean_u = _to_watermark_free_play_url(str(cand_u))
                            if clean_u.startswith(("http://", "https://")):
                                best_urls.append((base_sc, clean_u))
                        uri = str(pa.get("uri") or "").strip()
                        if uri and not u_list and not uri.startswith("http"):
                            best_urls.append((35, f"https://aweme.snssdk.com/aweme/v1/play/?video_id={quote(uri)}&ratio=1080p&line=0"))
                    elif isinstance(pa, str) and pa.startswith(("http://", "https://")):
                        best_urls.append((base_sc, _to_watermark_free_play_url(pa)))

            for val in obj.values():
                if isinstance(val, (dict, list)):
                    _visit(val)
        elif isinstance(obj, list):
            for elem in obj:
                if isinstance(elem, (dict, list)):
                    _visit(elem)

    _visit(node)
    best_urls.sort(key=lambda item: item[0], reverse=True)
    ordered_unique: list[str] = []
    for _, u in best_urls:
        if u not in ordered_unique:
            ordered_unique.append(u)
    return {
        "aweme_id": aweme_id,
        "title": title,
        "video_urls": ordered_unique,
    }


def _detect_product_category_actions(prod: dict[str, Any]) -> dict[str, str]:
    """Infer natural physical hand/body interactions for `prod` so cross-category swaps never retain old gestures."""
    pname = str(prod.get("name") or "本款好物").strip()
    blob = " ".join([pname, *(str(x) for x in (prod.get("selling_points") or []))])

    if any(k in blob for k in ("保温杯", "水杯", "茶杯", "焖茶", "吨吨", "杯", "水壶")):
        return {
            "hook": f"单手稳握「{pname}」杯身迎光靠近镜头，手指轻触杯顶醒目展示外观与质感",
            "pain": f"对比普通杯子装水后不易知冷热、塞包里担心渗漏的日常通勤困扰",
            "doubt": f"双手拿起「{pname}」拧开杯盖，近景展示内胆材质与厚实密封硅胶圈细节",
            "solution": f"向「{pname}」注入热水后合盖，指腹轻触杯顶/杯身实时演示核心锁温与显数细节",
            "proof": f"将装满水的「{pname}」360度倒置轻摇并塞进通勤包侧袋，实测滴水不漏稳固可靠",
            "cta": f"双手在胸前自然托起「{pname}」成品与礼盒套装，微笑示意左下方小黄车入手",
        }
    if any(k in blob for k in ("筋膜枪", "按摩", "护颈", "护腰", "肩颈")):
        return {
            "hook": f"单手轻巧握持「{pname}」开机运转，近景定格机身线条与强劲平稳动力",
            "pain": f"展示久坐办公或运动后肩颈小腿酸胀紧绷、手揉费劲按不透的真实痛点",
            "doubt": f"近距离对比「{pname}」紧凑握把与专业按摩头材质，破除笨重震手顾虑",
            "solution": f"手指轻按「{pname}」档位键切换力度，将按摩头稳稳贴合肩颈与手臂肌肉匀速放松",
            "proof": f"微距实测「{pname}」高档位持续按压时依然平稳不卡停、低噪安静不吵人",
            "cta": f"手持「{pname}」及多款替换头配件正面展示，自然指向左下角小黄车引导下单",
        }
    if any(k in blob for k in ("冲锋衣", "羽绒服", "外套", "夹克", "防晒衣", "卫衣", "穿搭", "裤")):
        return {
            "hook": f"上身穿着「{pname}」迎面走入镜头，双手自然拉合前襟展示利落立体版型",
            "pain": f"展示换季外出突遇冷风小雨时普通外套透风湿冷、版型臃肿显胖的尴尬",
            "doubt": f"手指翻开「{pname}」门襟压胶走线与内胆面料，微距展示扎实高密织造工艺",
            "solution": f"近景拉起「{pname}」防风高领并收紧袖口，直观演示贴合锁温与灵活抬臂活动度",
            "proof": f"向「{pname}」衣面现场淋水测试，水珠呈荷叶效应迅速滚落、一抖即干不渗湿",
            "cta": f"全身与半身切换展示「{pname}」上身显瘦效果，手势轻指左下角小黄车推荐入手",
        }
    if any(k in blob for k in ("地瓜", "红薯", "蜜薯", "烟薯", "紫薯", "板栗", "玉米", "水果", "糕点", "零食", "饼干", "卤味", "坚果", "美食", "好吃", "香甜", "软糯")):
        return {
            "hook": f"双手托起热气腾腾的「{pname}」迎着镜头缓缓掰开，近景特写金黄流蜜与诱人拉丝质感",
            "pain": f"对比普通款式干硬噎人、满口粗筋没甜味的踩坑体验",
            "doubt": f"微距对准掰开的「{pname}」横截面，清晰展示细腻无丝、果肉饱满的真材实料",
            "solution": f"用小勺轻轻挖起一勺「{pname}」软糯绵密内里，近景呈现皮薄肉厚、香甜流油细节",
            "proof": f"餐盘里刚出炉的「{pname}」香气扑鼻、表皮焦香冒糖油，大人小孩拿起大口品尝",
            "cta": f"双手捧起原产地现挖「{pname}」整箱实惠装，微笑示意左下角小黄车趁活动赶紧带一箱尝鲜",
        }
    if any(k in blob for k in ("面霜", "精华", "护肤", "面膜", "洗发", "洁面", "乳液", "唇膏")):
        return {
            "hook": f"单手手持「{pname}」推近镜头中心，轻轻旋开展示顺滑水润质地",
            "pain": f"展示换季皮肤干燥紧绷、普通护肤品浮在表面难吸收的真实困扰",
            "doubt": f"在手背取一抹「{pname}」微距轻轻推开，直观检验细腻好推、清爽不黏腻表现",
            "solution": f"指腹蘸取「{pname}」轻柔按压上脸，近景呈现水润服帖、自然透亮的真实肤感",
            "proof": f"涂抹后用吸油纸轻按手背测试，清爽干爽不沾纸、温和亲肤经得起细看",
            "cta": f"双手托起「{pname}」正装与福利组合，微笑指向左下角小黄车推荐趁活动囤上",
        }
    if any(k in blob for k in ("咖啡", "冻干", "蓝山", "美式", "拿铁", "浓缩", "茶叶", "冲饮", "奶粉", "蜂蜜", "抹茶", "可可")):
        return {
            "hook": f"单手稳稳托举一罐「{pname}」正面标签对准镜头，表情自然热情引出日常喝咖啡话题",
            "pain": f"对比外面门店买一杯现磨饮品价格高、排队费时的日常痛点",
            "doubt": f"双手拧开「{pname}」瓶盖，俯拍微距展示饱满均匀的冻干颗粒与浓郁质地细节（纯手部微距无人物脸部）",
            "solution": f"向杯中注入冷水或热水快速冲泡「{pname}」，微距呈现3秒即溶与表面绵密醇香油脂（纯杯具微距无人物脸部）",
            "proof": f"端起冲泡好的「{pname}」咖啡杯轻嗅品尝，与桌上商品罐体自然同框展示纯正风味",
            "cta": f"单手或双手稳稳展示「{pname}」真实罐装/盒装外观，微笑引导点击左下角小黄车入手",
        }
    if any(k in blob for k in ("手套",)):
        return {
            "hook": f"双手穿戴「{pname}」面向镜头灵活张合五指，近景突出立体剪裁与表层质感",
            "pain": f"展示寒风天外出双手冻得僵硬发红、普通手套不防风还要摘下看手机的痛点",
            "doubt": f"翻开「{pname}」加绒内里与掌心防滑纹路，近距离展示细腻做工细节",
            "solution": f"指尖轻按「{pname}」温控开关切换档位，同时戴着手套顺滑点击手机屏幕演示触屏",
            "proof": f"向「{pname}」表层泼水并紧握把手用力摩擦，实测防泼水抗造、抓握稳当不打滑",
            "cta": f"双手并拢展示「{pname}」成双质感与配色，微笑示意左下角小黄车趁活动带回家",
        }
    return {
        "hook": f"单手或双手稳稳展示「{pname}」实物正面外观与标签细节，自然面对镜头开场",
        "pain": f"还原日常高频使用场景中普通款式体验不佳的真实痛点",
        "doubt": f"双手近距离展示「{pname}」核心材质、内里细节与真实包装做工",
        "solution": f"近景微距呈现「{pname}」真实质感与日常使用体验细节",
        "proof": f"在真实桌面上直观展示「{pname}」真材实料与上手品质",
        "cta": f"双手在镜头前稳稳展示「{pname}」真实到手包装，亲切引导点击左下角小黄车入手",
    }


def _scrub_foreign_product_terms(text: str, prod: dict[str, Any]) -> str:
    """Remove leftover nouns/gestures belonging to an unrelated reference category."""
    out = sanitize_natural_role_text(str(text or "")).strip()
    if not out:
        return ""
    prod_blob = " ".join([str(prod.get("name") or ""), *(str(x) for x in (prod.get("selling_points") or []))])
    pname = str(prod.get("name") or "这款好物").strip()

    for category_keys, foreign_terms in _FOREIGN_PRODUCT_TOKENS:
        if any(k in prod_blob for k in category_keys):
            continue
        for term in foreign_terms:
            if term in out:
                if any(v in term for v in ("戴上", "套上", "穿上", "拧开", "摘下", "握")):
                    out = out.replace(term, f"上手体验{pname}")
                else:
                    out = out.replace(term, pname)
    return re.sub(r"\s{2,}", " ", out).strip()


_KNOWN_THIRD_PARTY_BRANDS: tuple[str, ...] = (
    "瑞幸咖啡", "瑞幸", "生椰拿铁", "丝绒拿铁", "陨石拿铁", "厚乳拿铁",
    "星巴克", "库迪咖啡", "库迪", "蜜雪冰城", "喜茶", "霸王茶姬", "奈雪的茶", "奈雪",
    "三顿半", "隅田川", "永璞", "雀巢咖啡", "麦斯威尔",
)

_GENERIC_SAFE_CATEGORY_WORDS: frozenset[str] = frozenset({
    "合适赶紧安排", "合适赶紧安", "这款", "同款", "普通款", "日常",
})


def _extract_forbidden_old_brand_terms(source_script: str, ref_title: str, prod: dict[str, Any]) -> list[str]:
    """Identify third-party competitor brand names & old SKU nouns in the reference video that do NOT belong to `prod`."""
    prod_allow_blob = " ".join([
        str(prod.get("name") or ""),
        str(prod.get("detail_summary") or ""),
        str(prod.get("brand_hotwords") or ""),
        *(str(x) for x in (prod.get("selling_points") or [])),
    ])
    ref_blob = f"{source_script or ''} {ref_title or ''}"
    found: list[str] = []

    def _consider(tok: str) -> None:
        t = str(tok or "").strip(" #，,。！？!?；;：:“”\"'（）()")
        if len(t) < 2 or len(t) > 10:
            return
        if t in _GENERIC_SAFE_CATEGORY_WORDS:
            return
        if t in prod_allow_blob:
            return
        if t not in found:
            found.append(t)

    for kb in _KNOWN_THIRD_PARTY_BRANDS:
        if kb in ref_blob:
            _consider(kb)

    for tag in re.findall(r"#([^\s#，,。！!？?_]{2,9})", str(ref_title or "")):
        if any(suf in tag for suf in ("穿搭", "推荐", "教程", "日常", "好物", "分享", "测评", "实测")):
            continue
        _consider(tag)

    for m_pat in re.finditer(r"(?:昨天你买的|平时买的|点一杯)([\u4e00-\u9fff]{2,7}?)(?=多少钱|多少|怎么)", str(source_script or "")):
        _consider(m_pat.group(1))
    for m_pat2 in re.finditer(r"这([\u4e00-\u9fff]{2,5}?)(?=可来大活动|来大活动|做大活动)", str(source_script or "")):
        _consider(m_pat2.group(1))
    for m_pat3 in re.finditer(r"他家的([\u4e00-\u9fff]{2,6}?)(?=都拿出来|拿出来做活动)", str(source_script or "")):
        _consider(m_pat3.group(1))

    return sorted(found, key=len, reverse=True)


def _polish_chinese_spoken_punctuation(text: str) -> str:
    """Eliminate double punctuation (`！，` / `！。` / `？，` / `，，`) and normalize spacing cleanly."""
    s = sanitize_natural_role_text(str(text or "")).strip()
    if not s:
        return ""
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*([，,。！？!?；;])\s*", r"\1", s)
    s = s.replace("!", "！").replace("?", "？")
    # Collapse `！，` / `？，` / `。，` / `！。` / `？。` -> keep terminal `！`/`？`/`。`
    s = re.sub(r"([！？。])[，,、。；;]+", r"\1", s)
    s = re.sub(r"([，,、；;])+([！？。])", r"\2", s)
    s = re.sub(r"([）)])[，,、；;]+", r"\1", s)
    s = re.sub(r"[，,]{2,}", "，", s)
    s = re.sub(r"[。]{2,}", "。", s)
    s = re.sub(r"[！]{2,}", "！", s)
    s = re.sub(r"[？]{2,}", "？", s)
    s = re.sub(r"^[，,、；;。]+", "", s).strip()
    return s


def _dedupe_repeated_clauses(text: str) -> str:
    """Remove immediate stuttering/repeated clauses inside a sentence (e.g. `你赶紧退了！，你赶紧退了！` -> `你赶紧退了！`)."""
    s = _polish_chinese_spoken_punctuation(text)
    if not s:
        return ""
    tokens = re.split(r"([，,。！？!?；;]+)(?![^（(]*[）)])", s)
    kept: list[tuple[str, str, str]] = []  # (clause, punct, norm_skeleton)
    i = 0
    while i < len(tokens):
        cl = tokens[i].strip()
        punc = tokens[i + 1] if (i + 1 < len(tokens) and re.fullmatch(r"[，,。！？!?；;]+", tokens[i + 1])) else ""
        step = 2 if (i + 1 < len(tokens) and re.fullmatch(r"[，,。！？!?；;]+", tokens[i + 1])) else 1
        i += step
        if not cl:
            continue
        if re.fullmatch(r"[，,。！？!?；;]+", cl):
            continue
        # Separate leading `（画外搭腔：...）` tag if attached to clause so deduplication checks spoken body cleanly
        m_tag = re.match(r"^((?:（[^）]+）|\([^)]+\))+)\s*(.*)$", cl)
        lead_tag = m_tag.group(1) if m_tag else ""
        body_cl = m_tag.group(2).strip() if m_tag else cl
        norm = re.sub(r"[^\u4e00-\u9fff0-9A-Za-z]", "", body_cl).lower()
        if kept and not lead_tag and len(norm) >= 3 and norm == kept[-1][2]:
            # Prefer stronger terminal punctuation (`！` / `？`) when collapsing duplicate clause
            if punc in {"！", "？"} and kept[-1][1] not in {"！", "？"}:
                kept[-1] = (kept[-1][0], punc, kept[-1][2])
            continue
        kept.append((cl, punc, norm))
    rebuilt = "".join(c + p for c, p, _ in kept)
    return _polish_chinese_spoken_punctuation(rebuilt)


def _derive_product_slot_tokens(prod: dict[str, Any]) -> dict[str, str]:
    """Derive 1:1 replacement tokens (`pname`, `short_name`, `full_sku`, `unit_spec`) from target product metadata."""
    pname = str(prod.get("name") or "这款好物").strip()
    detail_summary = str(prod.get("detail_summary") or "").strip()
    pkg_form = str(prod.get("package_form") or "").strip()
    price_offer = str(prod.get("price_offer") or "").strip()

    short_name = pname
    for cat_suf in (
        "冻干咖啡", "速溶咖啡", "黑咖啡", "咖啡", "羽绒服", "保温杯", "电热毯",
        "烤地瓜", "洗衣液", "洗发水", "沐浴露", "护手霜", "妈妈装", "冲锋衣",
        "手套", "外套", "棉服", "茶叶", "蜜薯", "红薯", "地瓜",
    ):
        if pname.endswith(cat_suf) and len(pname) - len(cat_suf) >= 2:
            short_name = pname[: -len(cat_suf)].strip()
            break

    full_sku = pname
    if detail_summary:
        first_clause = re.split(r"[，,。；;！!？?（(\n]", detail_summary, maxsplit=1)[0].strip()
        if first_clause:
            if short_name and short_name in first_clause:
                cand_sku = first_clause[first_clause.find(short_name) :].strip()
                if 3 <= len(cand_sku) <= 18:
                    full_sku = cand_sku
            elif 4 <= len(first_clause) <= 16:
                full_sku = first_clause

    spec_blob = f"{detail_summary} {pkg_form} {price_offer}"
    unit_spec = ""
    m_u = (
        re.search(r"(?:单|每)(罐|盒|袋|瓶|箱|包|桶|件|双|套|支|条)", spec_blob)
        or re.search(r"(?:克|g|G|ml|ML|毫升|元)\s*/\s*(罐|盒|袋|瓶|箱|包|桶|件|双|套|支|条)", spec_blob)
        or re.search(r"([1一]\s*(?:罐|盒|袋|瓶|箱|包|桶|件|双|套|支|条))", spec_blob)
        or re.search(r"(罐|盒|袋|瓶|箱|桶)装", spec_blob)
    )
    if m_u:
        g1 = re.sub(r"\s+", "", m_u.group(1))
        if g1.startswith(("1", "一")) and len(g1) >= 2:
            unit_spec = "1" + g1[1:]
        else:
            unit_spec = f"1{g1}"

    return {
        "pname": pname,
        "short_name": short_name or pname,
        "full_sku": full_sku or pname,
        "unit_spec": unit_spec,
    }


_OLD_SPECIFIC_SKU_TERMS: frozenset[str] = frozenset({
    "生椰拿铁", "丝绒拿铁", "陨石拿铁", "厚乳拿铁", "橙C美式", "椰云拿铁", "酱香拿铁", "马斯卡彭生酪拿铁",
})


def _scrub_competitor_and_old_terms(
    text: str,
    prod: dict[str, Any],
    forbidden_old_terms: list[str] | None = None,
) -> str:
    """Strict 1:1 in-place slot scrubber: ONLY replaces leftover old brand/SKU/unit tokens directly
    with the target product's `pname` / `short_name` / `full_sku` / `unit_spec`, preserving 100% of
    original sentence skeleton, offscreen replies (`9块9啊！`), catchphrases (`你能退了，你赶紧退了！`),
    and cliffhanger endings (`关键这还没完呢。`)."""
    out = _scrub_foreign_product_terms(text, prod)
    if not out:
        return ""
    slots = _derive_product_slot_tokens(prod)
    pname = slots["pname"]
    short_name = slots["short_name"]
    full_sku = slots["full_sku"]
    unit_spec = slots["unit_spec"]
    cat_tail = pname[len(short_name) :] if (pname.startswith(short_name) and len(pname) > len(short_name)) else ""

    for term in sorted(forbidden_old_terms or [], key=len, reverse=True):
        if not term or term not in out:
            continue
        if term in _OLD_SPECIFIC_SKU_TERMS:
            out = out.replace(term, full_sku)
            continue
        # `他家的<term>` -> replace `<term>` with `full_sku`
        if f"他家的{term}" in out:
            out = out.replace(f"他家的{term}", f"他家的{full_sku}")
        if term not in out:
            continue
        is_short_brand_only = bool(cat_tail and not term.endswith(cat_tail))
        if is_short_brand_only:
            # e.g. `这瑞幸可来大活动了` -> `这蓝山可来大活动了`; `瑞幸咖啡` (if `瑞幸` matched before `咖啡`) -> `蓝山咖啡`
            out = out.replace(term, short_name)
        else:
            if cat_tail:
                out = re.sub(re.escape(term) + r"(?=" + re.escape(cat_tail) + r")", short_name, out)
            out = out.replace(term, pname)

    if unit_spec and not unit_spec.endswith("杯"):
        out = re.sub(
            r"(?<=到手这么)\s*(?:\d+|[一二三四五六七八九十两百]+)\s*杯",
            unit_spec,
            out,
        )

    return _dedupe_repeated_clauses(out)


def _close_dangling_cliffhanger_tail(text: str, prod: dict[str, Any] | None = None) -> str:
    """1:1 Isomorphic Copy Policy: preserve original cliffhanger endings (`关键这还没完呢。`) verbatim; only clean punctuation."""
    _ = prod
    return _polish_chinese_spoken_punctuation(text)


def _join_and_polish_spoken_script(lines: list[str], prod: dict[str, Any] | None = None) -> str:
    """Join per-shot spoken lines into a clean, natural Chinese paragraph with zero `！，` / `！。` / duplicate boundary clauses."""
    _ = prod
    acc = ""
    last_tail_norm = ""
    for raw_ln in lines:
        ln = _dedupe_repeated_clauses(raw_ln)
        if not ln:
            continue
        # Check cross-shot boundary duplicate clause (e.g. Shot 1 ends `你赶紧退了！` and Shot 2 starts `你赶紧退了！`)
        sub_tokens = re.split(r"([，,。！？!?；;]+)(?![^（(]*[）)])", ln)
        if last_tail_norm and len(sub_tokens) >= 1:
            first_cl = sub_tokens[0].strip()
            first_norm = re.sub(r"[^\u4e00-\u9fff0-9A-Za-z]", "", first_cl).lower()
            if len(first_norm) >= 3 and first_norm == last_tail_norm:
                drop_n = 2 if (len(sub_tokens) > 1 and re.fullmatch(r"[，,。！？!?；;]+", sub_tokens[1])) else 1
                ln = _polish_chinese_spoken_punctuation("".join(sub_tokens[drop_n:]))
                if not ln:
                    continue
        end_clauses = [c.strip() for c in re.split(r"[，,。！？!?；;]+(?![^（(]*[）)])", ln) if c.strip()]
        if end_clauses:
            tail_c = re.sub(r"^(?:（[^）]+）|\([^)]+\))+", "", end_clauses[-1]).strip()
            if tail_c:
                last_tail_norm = re.sub(r"[^\u4e00-\u9fff0-9A-Za-z]", "", tail_c).lower()

        if not acc:
            acc = ln
        elif acc[-1] in "。！？!?）)":
            acc = f"{acc}{ln}"
        else:
            acc = f"{acc}，{ln}"

    acc = _dedupe_repeated_clauses(acc)
    if acc and acc[-1] not in "。！？!?）)":
        acc += "。"
    return _polish_chinese_spoken_punctuation(acc)


def _fit_line_to_char_budget(line: str, budget: int, prod_name: str, selling_point: str, slot: str) -> str:
    """Trim or enrich a Chinese spoken sentence so its length matches `budget` (`round(duration_sec * 4.2)`)."""
    clean = sanitize_natural_role_text(str(line or "")).strip(" ，,。；;、")
    target = max(5, int(budget))
    if not clean:
        clean = f"看看这款{prod_name}，{selling_point}"

    # Expand naturally if significantly shorter than shot duration budget
    fillers = {
        "hook": f"，细节真的让人眼前一亮",
        "pain": f"，每次遇到都特别折腾人",
        "doubt": f"，上手细看做工立马见分晓",
        "solution": f"，{selling_point}用起来超顺手",
        "proof": f"，连续实测下来表现稳稳在线",
        "cta": f"，趁活动赶紧去左下角小黄车带回家",
    }
    guard = 0
    while len(clean) < int(target * 0.72) and guard < 3:
        addon = fillers.get(slot, f"，{selling_point}特别省心")
        if addon.lstrip("，") not in clean:
            clean = clean + addon
        else:
            clean = clean + "，日常用着实打实靠谱"
        guard += 1

    # Trim cleanly ONLY at natural clause boundaries (outside `（画外搭腔：...）` tags!) if way over budget
    tag_allowance = 16 if "画外" in clean else 0
    hard_max = max(target + 10 + tag_allowance, int(round(target * 1.55)) + tag_allowance)
    if len(clean) > hard_max:
        clauses = [c.strip() for c in re.split(r"[，,。！？!?；;]+(?![^（(]*[）)])", clean) if c.strip()]
        if len(clauses) > 1:
            acc = ""
            for cl in clauses:
                cand = f"{acc}，{cl}" if acc else cl
                if len(cand) <= hard_max or not acc:
                    acc = cand
                else:
                    break
            if len(acc) >= max(5, int(target * 0.6)):
                clean = acc

    return clean


def _split_caption_balanced(text: str, max_ch: int = 13) -> list[str]:
    """Split Chinese spoken text into balanced, readable subtitle lines without 1..3-char orphan tails
    or dangling pre-verbal adverbs (e.g., never break as `...冻干咖啡都` + `拿出来`)."""
    raw_parts = [p.strip() for p in re.split(r"[，。！？；,!?;]+", str(text or "")) if p.strip()]
    chunks: list[str] = []
    eff_max = max(9, int(max_ch or 13))
    for p in raw_parts:
        rem = p
        while len(rem) > eff_max + 2:
            if len(rem) <= eff_max * 2 + 2:
                mid = len(rem) // 2
                best = mid
                for delta in range(0, min(5, mid - 3)):
                    found = False
                    for cand in (mid + delta, mid - delta):
                        if 4 <= cand <= len(rem) - 4:
                            if rem[cand - 1] in "的了呢啊呀吧嘛着":
                                best = cand
                                found = True
                                break
                            if rem[cand] in "把被比更才都就还并却又再给在":
                                best = cand
                                found = True
                                break
                    if found:
                        break
                cut = max(4, min(len(rem) - 4, best))
            else:
                cut = eff_max
                if len(rem) - cut < 4:
                    cut = max(4, len(rem) - 4)
            chunks.append(rem[:cut])
            rem = rem[cut:]
        if rem:
            chunks.append(rem)
    return chunks


_STANDALONE_SHORT_UTTERANCES: frozenset[str] = frozenset({
    "退了", "好的", "有的", "对的", "不用", "不要", "为什么", "为啥", "干啥",
    "哪款", "多少", "是吗", "真的", "哎呦", "哎呀", "天哪", "天呐", "哇塞",
    "你看", "你瞧", "不对", "不行", "可以", "对啊", "是啊", "没错", "快看",
})


def _merge_orphan_short_cues(cues: list[dict[str, Any]], max_merged_len: int = 16) -> list[dict[str, Any]]:
    """Merge 1..2-char trailing orphan subtitle fragments (e.g. '少钱') back into their preceding clause ONLY when
    they belong to the SAME speaker and are NOT standalone exclamations or partner Q&A replies (e.g. '哎呦', '为啥')."""
    out: list[dict[str, Any]] = []
    for c in cues:
        txt = str(c.get("text") or "").strip()
        if not txt:
            continue
        prev = out[-1] if out else None
        same_speaker = (
            prev is not None
            and (not c.get("speaker") or not prev.get("speaker") or c.get("speaker") == prev.get("speaker"))
        )
        if (
            prev is not None
            and same_speaker
            and len(txt) <= 2
            and txt not in _STANDALONE_SHORT_UTTERANCES
            and (float(c.get("start", 0.0)) - float(prev.get("end", 0.0))) <= 0.35
            and (len(str(prev.get("text") or "")) + len(txt)) <= max_merged_len
        ):
            merged_txt = f"{prev['text']}{txt}"
            new_end = round(max(float(prev["end"]), float(c.get("end", prev["end"]))), 3)
            prev["text"] = merged_txt
            prev["end"] = new_end
            prev["end_sec"] = new_end
            prev["keywords"] = extract_selling_keywords(merged_txt)
        else:
            out.append(dict(c))
    return _deoverlap_cues_monotonic(out)


def _deoverlap_cues_monotonic(
    cues: list[dict[str, Any]],
    total_dur: float | None = None,
    *,
    max_duration_sec: float | None = None,
) -> list[dict[str, Any]]:
    """Guarantee strictly non-overlapping, monotonically ordered subtitle intervals (`c[i].end <= c[i+1].start`)."""
    if total_dur is None and max_duration_sec is not None:
        total_dur = max_duration_sec
    if not cues:
        return []
    cleaned: list[dict[str, Any]] = [dict(x) for x in cues if str(x.get("text") or "").strip()]
    if not cleaned:
        return []
    cleaned.sort(key=lambda d: (float(d.get("start", d.get("start_sec", 0.0)) or 0.0), float(d.get("end", d.get("end_sec", 0.0)) or 0.0)))
    n = len(cleaned)
    for i in range(n):
        st = max(0.0, float(cleaned[i].get("start", cleaned[i].get("start_sec", 0.0)) or 0.0))
        ed = max(st + 0.14, float(cleaned[i].get("end", cleaned[i].get("end_sec", st + 0.2)) or (st + 0.2)))
        if i + 1 < n:
            nxt_st = max(0.0, float(cleaned[i + 1].get("start", cleaned[i + 1].get("start_sec", ed)) or ed))
            if ed > nxt_st:
                if nxt_st >= st + 0.12:
                    ed = round(nxt_st - 0.01, 3)
                else:
                    mid_t = round(0.5 * (st + max(st + 0.12, nxt_st)), 3)
                    ed = max(st + 0.10, mid_t)
                    cleaned[i + 1]["start"] = ed
                    cleaned[i + 1]["start_sec"] = ed
        if total_dur is not None and total_dur > 0.3 and ed > total_dur:
            ed = round(float(total_dur), 3)
            st = min(st, max(0.0, ed - 0.12))
        st_r, ed_r = round(st, 3), round(max(st + 0.10, ed), 3)
        cleaned[i]["start"] = st_r
        cleaned[i]["start_sec"] = st_r
        cleaned[i]["end"] = ed_r
        cleaned[i]["end_sec"] = ed_r
    return cleaned


class CloneV2Engine:
    """1:1 Viral Reference Cloner V2 Engine with Cross-Product Rewriting, Real-Product Pixel Lock, and Batch Queue."""

    extract_url_from_share_text = staticmethod(extract_url_from_share_text)
    normalize_mention_tokens = staticmethod(normalize_mention_tokens)
    create_desensitized_layout_frame = staticmethod(create_desensitized_layout_frame)
    render_locked_product_preview = staticmethod(render_locked_product_preview)

    def __init__(
        self,
        store: Store,
        products: ProductHub,
        model_hub: ModelHub,
        voice_hub: VoiceHub,
        clone_studio: CloneStudio,
    ) -> None:
        self.store = store
        self.products = products
        self.model_hub = model_hub
        self.voice_hub = voice_hub
        self.clone_studio = clone_studio
        self.runs_dir = self.store.root / "clone_v2_runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.downloads_dir = self.store.root / "downloads" / "clone_refs"
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self._batch_lock = threading.RLock()
        self._copy_log_lock = threading.Lock()

    def _append_copy_log(self, stage: str, summary: str, detail: dict[str, Any] | None = None) -> str:
        """Write persistent, clearable UTF-8 diagnostic records for copy extraction, OCR fusion, AI proofreading, and rewriting."""
        try:
            root_dir = self.store.root if getattr(self, "store", None) is not None else DATA
            log_dir = Path(root_dir) / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / "clone_copy.log"
            payload_str = ""
            if detail:
                payload_str = " | " + json.dumps(detail, ensure_ascii=False, default=str)
            line = f"[{now_iso()}] [{stage}] {summary}{payload_str}\n"
            lk = getattr(self, "_copy_log_lock", None)
            if lk is not None:
                with lk:
                    if log_file.is_file() and log_file.stat().st_size > 524_288:
                        raw_b = log_file.read_bytes()[-262_144:]
                        nl_idx = raw_b.find(b"\n")
                        log_file.write_bytes(raw_b[nl_idx + 1 :] if nl_idx >= 0 else raw_b)
                    with log_file.open("a", encoding="utf-8") as fh:
                        fh.write(line)
            else:
                with log_file.open("a", encoding="utf-8") as fh:
                    fh.write(line)
            return str(log_file)
        except Exception:
            return ""

    @staticmethod
    def _normalize_num_skeleton(text: str) -> str:
        """Normalize Chinese numerals & punctuation so ASR (`二十四倍`/`五块九啊`) aligns accurately with OCR (`24杯`/`9块9啊`)."""
        s = re.sub(r"[\s，,。！？!?；;：:、“”\"'‘’（）()【】\[\]—\-·]+", "", str(text or "")).lower()
        if not s:
            return ""
        dmap = {"零": "0", "一": "1", "二": "2", "两": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}
        s = re.sub(
            r"([二三四五六七八九])十([一二三四五六七八九])",
            lambda m: dmap[m.group(1)] + dmap[m.group(2)],
            s,
        )
        s = re.sub(r"十([一二三四五六七八九])", lambda m: "1" + dmap[m.group(1)], s)
        s = re.sub(r"([二三四五六七八九])十", lambda m: dmap[m.group(1)] + "0", s)
        s = re.sub(r"(?<![0-9])十(?=[块元毛杯盒罐包袋条瓶箱倍个只件])", "10", s)
        return "".join(dmap.get(ch, ch) for ch in s)

    @staticmethod
    def _sanitize_ocr_subtitle_token(raw_text: str) -> str:
        """Strip ASCII product-label noise while preserving valid Chinese burned-in subtitles and Arabic price/quantity numbers."""
        t = sanitize_natural_role_text(str(raw_text or "")).strip()
        if not t:
            return ""
        # Remove 2+ letter Latin brand/packaging words (e.g. `FREEZE-DRIED`, `COFFEE`, `luckincoffee`)
        t = re.sub(r"[A-Za-z]{2,}[A-Za-z0-9\-_/.]*", " ", t)
        t = re.sub(r"(?<![0-9])[A-Za-z](?![0-9])", " ", t)
        t = re.sub(r"\s+", " ", t).strip(" ，,。！？!?；;：:·-_/|\\~`\"'“”‘’")
        if not re.search(r"[\u4e00-\u9fff]", t):
            return ""
        compact = re.sub(r"\s+", "", t)
        if len(compact) < 2:
            return ""
        pkg_noise_re = re.compile(
            r"(?:^@|抖音号|快手号|视频号|点关注|点赞收藏|净含量|配料表|保质期|生产日期|贮存条件|固体饮料|执行标准|食品生产许可证)",
            re.I,
        )
        if pkg_noise_re.search(compact):
            return ""
        return compact

    @staticmethod
    def _extract_reference_hotwords(ref_title: str, orig_p: Path, prod: dict[str, Any] | None = None) -> str:
        """Extract Whisper domain hotwords from the REFERENCE video's own `#话题` tags and title/filename,
        avoiding contamination from an unrelated target swap product."""
        terms: list[str] = []
        title_s = str(ref_title or "").strip()
        stem_s = re.sub(r"^trim_|_[0-9a-f]{6,}(?:_\d+p\d+_\d+p\d+)?$", "", orig_p.stem)
        for tag in re.findall(r"#([^\s#，,。！!？?_]{2,10})", f"{title_s} {stem_s}"):
            if tag not in terms:
                terms.append(tag)
        for seg in re.findall(r"[\u4e00-\u9fff]{2,8}", f"{title_s} {stem_s}"):
            if seg not in terms and seg not in {"已就绪", "原视频", "参考视频"}:
                terms.append(seg)
        if isinstance(prod, dict):
            pname = str(prod.get("name") or "").strip()
            if pname and (pname in title_s or pname in stem_s):
                for hw in str(prod.get("brand_hotwords") or "").split(","):
                    hw_c = hw.strip()
                    if hw_c and hw_c not in terms:
                        terms.append(hw_c)
        return ",".join(terms[:6])[:64]

    @classmethod
    def _post_sanitize_proofread_text(cls, text: str, ocr_hints: list[str] | None = None) -> tuple[str, list[str]]:
        """Deterministic common-sense price/unit & trim-boundary stub guard applied to both LLM and local proofread outputs."""
        out = str(text or "").strip()
        if not out:
            return out, []
        fixes: list[str] = []
        hints = [cls._sanitize_ocr_subtitle_token(x) for x in (ocr_hints or []) if str(x).strip()]
        hints = [h for h in hints if h]

        # 1) Fix absurd ASR price unit `X块Y万` -> align to exact `ocr_hints` price (`9块9啊`) or fix `万` -> `啊`
        hint_prices = [h for h in hints if len(h) <= 7 and re.search(r"\d+块\d*", cls._normalize_num_skeleton(h))]

        def _fix_absurd_wan_price(m: re.Match[str]) -> str:
            orig_tok = m.group(0)
            rep_tok = f"{m.group(1)}啊"
            if hint_prices:
                rep_tok = hint_prices[0].rstrip("！!？?。，,")
            if rep_tok != orig_tok:
                fixes.append(f"价格常识与字幕校准：{orig_tok} / {rep_tok}")
            return rep_tok

        out = re.sub(r"(\d+块\d*|[一二两三四五六七八九十]+块[一二三四五六七八九]?)万(?=[！!？?。，,）)]|$)", _fix_absurd_wan_price, out)

        # Also if inside `（画外搭腔：...）` there is a short price (`五块九啊`/`5块9啊`) that disagrees with a unique short burned-in price subtitle (`9块9啊`)
        if len(hint_prices) == 1:
            hp_clean = hint_prices[0].rstrip("！!？?。，,")

            def _sync_partner_price(m: re.Match[str]) -> str:
                inner = m.group(1).strip()
                inner_bare = inner.rstrip("！!？?。，,")
                punc = inner[len(inner_bare) :] or "！"
                if (
                    len(inner_bare) <= 6
                    and re.fullmatch(r"(?:\d+|[一二两三四五六七八九十]+)块(?:\d+|[一二三四五六七八九])?[啊呀呢哇哦]?", inner_bare)
                    and inner_bare != hp_clean
                ):
                    fixes.append(f"画外报价对齐画面字幕：{inner_bare} / {hp_clean}")
                    return f"（画外搭腔：{hp_clean}{punc}）"
                return m.group(0)

            out = re.sub(r"[（(]\s*画外搭腔\s*[：:]\s*([^）)]+?)\s*[）)]", _sync_partner_price, out)

        # 2) Fix beverage/quantity classifier `24倍` -> `24杯`
        def _fix_cup_unit(m: re.Match[str]) -> str:
            orig_u = m.group(0)
            rep_u = f"{m.group(1)}杯"
            fixes.append(f"量词修正：{orig_u} / {rep_u}")
            return rep_u

        out = re.sub(r"(\d+|[一二两三四五六七八九十]+)倍(?=(?:才|到手|咖啡|拿铁|美式|奶茶|饮品|果茶|豆浆|冲饮))", _fix_cup_unit, out)

        # 3) Remove mid-clause fake split commas (`拿铁都，拿出来` -> `拿铁都拿出来`, `才，多少钱` -> `才多少钱`)
        out_no_split = re.sub(r"(?<=都)[，,](?=(?:拿出来|端出来|搬出来|送给|给你|安排))", "", out)
        out_no_split = re.sub(r"(?<=才)[，,](?=多少)", "", out_no_split)
        if out_no_split != out:
            fixes.append("消除词中误断句逗号")
            out = out_no_split

        # 4) Strip trailing X-Y trim-boundary cut-off gibberish stub (e.g. `关键这还没完呢，人家还行。` -> `关键这还没完呢。`)
        stub_m = re.search(
            r"([，,。！？!?\s]+)(人家还[行想是]?|而且还[是]?|另外还[有]?|关键还[是]?)[。！!？?….]*$",
            out,
        )
        if stub_m:
            stub_txt = stub_m.group(2)
            # Only strip if `stub_txt` was NOT genuinely present in burned-in `ocr_hints`
            if not any(stub_txt in h for h in hints):
                prefix = out[: stub_m.start()].rstrip(" ，,；;")
                if prefix:
                    if prefix[-1] not in "。！？!?）)":
                        prefix += "。"
                    fixes.append(f"清理截取边界半截残句：{stub_txt}")
                    out = prefix

        return out, fixes

    # ==================== 1. Share Link & Local Video Parser + X-Y Time Auto-Trimmer ====================
    def prepare_trimmed_reference(
        self,
        video_path: Path | str,
        *,
        trim_start_sec: float = 0.0,
        trim_end_sec: float | None = None,
        dest_dir: Path | str | None = None,
    ) -> dict[str, Any]:
        """Auto-crop reference video to `[trim_start_sec, trim_end_sec]` (e.g. `0-15s` out of a `60s` video)
        with frame-accurate timestamps (`make_zero`), audio preservation, and fingerprint caching."""
        orig_path = Path(str(video_path)).resolve(strict=True)
        info = probe_media(orig_path)
        orig_dur = max(0.1, float(info.get("duration") or 0.0))

        try:
            st = max(0.0, round(float(trim_start_sec or 0.0), 3))
        except (TypeError, ValueError):
            st = 0.0

        raw_ed = 0.0
        if trim_end_sec is not None and str(trim_end_sec).strip() != "":
            try:
                raw_ed = float(trim_end_sec)
            except (TypeError, ValueError):
                raw_ed = 0.0

        has_explicit_end = raw_ed > 0.0
        ed = round(min(orig_dur, raw_ed), 3) if has_explicit_end else round(orig_dur, 3)

        if st >= max(0.2, orig_dur - 0.15):
            raise ValueError(f"复刻截取起点 X ({st:.1f}秒) 不能超过或等于原视频总时长 ({orig_dur:.1f}秒)")
        if has_explicit_end and ed <= st + 0.39:
            raise ValueError(f"复刻截取终点 Y ({ed:.1f}秒) 必须大于起点 X ({st:.1f}秒)，且至少保留 0.5 秒")

        needs_trim = (st >= 0.05) or (has_explicit_end and orig_dur > 0.6 and (orig_dur - ed) >= 0.08)
        if not needs_trim:
            return {
                "ok": True,
                "trimmed": False,
                "video_path": str(orig_path),
                "orig_video_path": str(orig_path),
                "orig_duration_sec": round(orig_dur, 3),
                "duration_sec": round(orig_dur, 3),
                "trim_start_sec": 0.0,
                "trim_end_sec": round(orig_dur, 3),
                "cover_path": "",
            }

        clip_dur = round(max(0.5, ed - st), 3)
        out_folder = Path(dest_dir) if dest_dir is not None else (self.downloads_dir / "trimmed_refs")
        out_folder.mkdir(parents=True, exist_ok=True)
        fp = file_fingerprint(orig_path)[:12]
        safe_stem = re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5_-]+", "_", orig_path.stem).strip("_")[:20] or "ref"
        st_tag = f"{st:.2f}".replace(".", "p")
        ed_tag = f"{ed:.2f}".replace(".", "p")
        out_mp4 = out_folder / f"trim_{safe_stem}_{fp}_{st_tag}_{ed_tag}.mp4"
        cover_jpg = out_folder / f"trim_{safe_stem}_{fp}_{st_tag}_{ed_tag}.jpg"

        cached_valid = False
        if out_mp4.is_file() and out_mp4.stat().st_size > 1024:
            try:
                c_info = probe_media(out_mp4)
                c_dur = float(c_info.get("duration") or 0.0)
                if c_dur >= max(0.35, clip_dur - 0.6):
                    cached_valid = True
            except Exception:
                cached_valid = False

        if not cached_valid:
            tmp_mp4 = out_folder / f".{out_mp4.stem}.{uuid.uuid4().hex[:6]}.tmp.mp4"
            has_audio = bool(info.get("has_audio"))
            audio_args = ["-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2"] if has_audio else ["-an"]
            encoded_ok = False
            for use_gpu in (True, False) if detect_nvenc() else (False,):
                res = run_ffmpeg(
                    [
                        "-y",
                        "-ss", f"{st:.3f}",
                        "-i", str(orig_path),
                        "-t", f"{clip_dur:.3f}",
                        *video_encode_args(prefer_gpu=use_gpu, quality_enhance=False, fast_slice=True),
                        *audio_args,
                        *SDR_COLOR_TAGS,
                        "-avoid_negative_ts", "make_zero",
                        "-movflags", "+faststart",
                        str(tmp_mp4),
                    ],
                    timeout=180.0,
                    check=False,
                )
                if res.returncode == 0 and tmp_mp4.is_file() and tmp_mp4.stat().st_size > 512:
                    os.replace(str(tmp_mp4), str(out_mp4))
                    encoded_ok = True
                    break
                tmp_mp4.unlink(missing_ok=True)
            if not encoded_ok:
                raise RuntimeError(f"参考视频 {st:.1f}s–{ed:.1f}s 区间自动裁剪失败：{orig_path.name}")

        out_info = probe_media(out_mp4)
        final_dur = round(float(out_info.get("duration") or clip_dur), 3)
        cov_str = ""
        try:
            if not cover_jpg.is_file() or cover_jpg.stat().st_size < 256:
                cov_str = extract_thumbnail(out_mp4, cover_jpg, at_sec=min(0.35, max(0.0, final_dur * 0.15)))
            else:
                cov_str = str(cover_jpg.resolve())
        except Exception:
            cov_str = ""

        return {
            "ok": True,
            "trimmed": True,
            "video_path": str(out_mp4.resolve()),
            "orig_video_path": str(orig_path),
            "orig_duration_sec": round(orig_dur, 3),
            "duration_sec": final_dur,
            "trim_start_sec": round(st, 3),
            "trim_end_sec": round(ed, 3),
            "cover_path": cov_str,
        }

    def parse_share_link(
        self,
        raw_text_or_url: str,
        *,
        download: bool = True,
        save_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        """Resolve a local video path, direct `.mp4`/`.mov` URL (bypassing loopback proxy), or Douyin/TikTok
        share text into a watermark-free local MP4, cover thumbnail, media metadata, and 3s Hook Score (78..98)."""
        raw = str(raw_text_or_url or "").strip()
        if not raw:
            raise ValueError("请输入抖音/TikTok分享链接、直链视频地址或本地视频文件路径")

        dest_dir = Path(save_dir) if save_dir is not None else (DATA / "downloads" / "clone_refs" if self.store.root == DATA else self.downloads_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)

        # Case A: Existing local video file
        unquoted = raw.strip("\"'“”‘’")
        local_candidate: Path | None = None
        if unquoted.lower().startswith("file://"):
            p_f = Path(url2pathname(urlsplit(unquoted).path))
            if p_f.is_file():
                local_candidate = p_f.resolve()
        else:
            try:
                p_f = Path(unquoted)
                if p_f.is_file():
                    local_candidate = p_f.resolve()
            except OSError:
                local_candidate = None

        if local_candidate is not None:
            if local_candidate.suffix.lower() not in VIDEO_EXTS:
                raise ValueError(f"本地文件不是受支持的视频格式（{local_candidate.suffix}）：{local_candidate.name}")
            if save_dir is not None and download and local_candidate.parent.resolve() != dest_dir.resolve():
                copied = dest_dir / local_candidate.name
                if copied.resolve() != local_candidate.resolve():
                    shutil.copy2(str(local_candidate), str(copied))
                local_mp4 = copied.resolve()
            else:
                local_mp4 = local_candidate

            info = probe_media(local_mp4)
            dur = max(0.1, float(info.get("duration") or 0.0))
            fp = file_fingerprint(local_mp4)[:12]
            cover_jpg = dest_dir / f"cover_{local_mp4.stem[:24]}_{fp}.jpg"
            extract_thumbnail(local_mp4, cover_jpg, at_sec=min(0.5, max(0.0, dur * 0.15)))
            title = local_mp4.stem
            hook_score, hook_reason = self._score_three_second_hook(
                video_path=local_mp4,
                title=title,
                duration_sec=dur,
                width=int(info.get("width") or 1080),
                height=int(info.get("height") or 1920),
            )
            return {
                "ok": True,
                "source_url": str(local_candidate),
                "aweme_id": "",
                "video_path": str(local_mp4),
                "cover_path": str(cover_jpg.resolve()),
                "title": title,
                "duration_sec": round(dur, 2),
                "width": int(info.get("width") or 0),
                "height": int(info.get("height") or 0),
                "fps": round(float(info.get("fps") or 30.0), 2),
                "watermark_free": True,
                "hook_score": hook_score,
                "hook_reason": hook_reason,
            }

        # Extract URL + share caption hint
        extracted_url = extract_url_from_share_text(raw)
        if not extracted_url or not extracted_url.lower().startswith(("http://", "https://")):
            raise ValueError(f"未识别到有效的视频分享链接或本地视频文件：{raw[:120]}")

        share_title_hint = self._extract_title_hint_from_share_text(raw, extracted_url)

        # Case B: Direct HTTP/HTTPS video URL (including http://127.0.0.1:... loopback servers)
        parsed_u = urlsplit(extracted_url)
        url_path_low = (parsed_u.path or "").lower()
        is_direct_ext = any(url_path_low.endswith(ext) for ext in VIDEO_EXTS)

        if is_direct_ext or _is_loopback_url(extracted_url):
            direct_check = self._probe_or_resolve_direct_url(extracted_url)
            if direct_check["is_direct_video"]:
                dl_url = direct_check["final_url"]
                title = share_title_hint or Path(unquote(urlsplit(dl_url).path)).stem or "直链参考视频"
                if not download:
                    return {
                        "ok": True,
                        "source_url": extracted_url,
                        "aweme_id": "",
                        "video_path": "",
                        "cover_path": "",
                        "title": title,
                        "duration_sec": 0.0,
                        "width": 0,
                        "height": 0,
                        "fps": 30.0,
                        "watermark_free": True,
                        "hook_score": 85,
                        "hook_reason": "直链无水印源视频已解析就绪（未下载模式）",
                    }
                url_hash = hashlib.sha1(dl_url.encode("utf-8")).hexdigest()[:10]
                ext = Path(urlsplit(dl_url).path).suffix.lower()
                if ext not in VIDEO_EXTS:
                    ext = ".mp4"
                safe_stem = re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5_\-]+", "_", title).strip("_")[:28] or "ref_video"
                target_mp4 = dest_dir / f"{safe_stem}_{url_hash}{ext}"
                self._stream_download_media(dl_url, target_mp4)
                return self._finalize_downloaded_ref(
                    local_mp4=target_mp4,
                    source_url=extracted_url,
                    aweme_id="",
                    title=title,
                    dest_dir=dest_dir,
                )

        # Case C: Douyin / TikTok share link resolution
        m_direct_aid = (
            re.search(r"douyin\.com/(?:video|note)/(\d{15,22})", extracted_url, re.IGNORECASE)
            or re.search(r"iesdouyin\.com/share/(?:video|slides)/(\d{15,22})", extracted_url, re.IGNORECASE)
            or re.search(r"[?&](?:modal_id|aweme_id|item_ids|vid)=(\d{15,22})", extracted_url, re.IGNORECASE)
        )
        hd_resolver = getattr(self, "hd_stream_resolver", None)
        resolved: dict[str, Any] = {"aweme_id": m_direct_aid.group(1) if m_direct_aid else "", "title": share_title_hint, "video_urls": []}
        try:
            resolved = self._resolve_douyin_or_tiktok_share(extracted_url, title_hint=share_title_hint)
        except Exception as share_exc:
            if not (resolved["aweme_id"] and callable(hd_resolver) and os.environ.get("GUASHOP_DISABLE_HD_PROBE") != "1"):
                raise share_exc
        aweme_id = resolved["aweme_id"] or (m_direct_aid.group(1) if m_direct_aid else "")
        title = resolved["title"] or share_title_hint or (f"抖音爆款_{aweme_id[-6:]}" if aweme_id else "参考爆款视频")
        play_urls = list(resolved["video_urls"] or [])

        if (
            aweme_id
            and re.fullmatch(r"\d{15,22}", aweme_id)
            and not _is_loopback_url(extracted_url)
            and callable(hd_resolver)
            and os.environ.get("GUASHOP_DISABLE_HD_PROBE") != "1"
        ):
            try:
                hd_info = hd_resolver(aweme_id)
                if isinstance(hd_info, dict) and hd_info.get("ok") and str(hd_info.get("url") or "").startswith("http"):
                    hd_u = str(hd_info["url"])
                    play_urls = [hd_u] + [u for u in play_urls if u != hd_u]
            except Exception:
                pass
        if not play_urls:
            raise ValueError("未能从抖音链接解析出有效无水印视频地址")

        if not download:
            return {
                "ok": True,
                "source_url": extracted_url,
                "aweme_id": aweme_id,
                "resolved_video_url": play_urls[0],
                "video_path": "",
                "cover_path": "",
                "title": title,
                "duration_sec": 0.0,
                "width": 0,
                "height": 0,
                "fps": 30.0,
                "watermark_free": True,
                "hook_score": 88,
                "hook_reason": "已免登录解析无水印 H.264 播放源（未下载模式）",
            }

        tag = aweme_id or hashlib.sha1(extracted_url.encode("utf-8")).hexdigest()[:12]
        safe_stem = re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5_\-]+", "_", title).strip("_")[:26] or "douyin_ref"
        target_mp4 = dest_dir / f"{safe_stem}_{tag}.mp4"

        dl_headers = {
            "User-Agent": MOBILE_IOS_UA,
            "Referer": "https://www.douyin.com/",
            "Accept": "*/*",
        }
        last_dl_err: Exception | None = None
        downloaded_ok = False
        for cand_play_url in play_urls[:4]:
            try:
                self._stream_download_media(cand_play_url, target_mp4, headers=dl_headers)
                if target_mp4.is_file() and target_mp4.stat().st_size > 1024:
                    downloaded_ok = True
                    break
            except Exception as exc:
                last_dl_err = exc
                continue

        if not downloaded_ok:
            raise ValueError(
                f"无水印视频流下载失败（{last_dl_err or 'CDN 拒绝访问'}）。"
                "建议直接使用本地下载好的 .mp4 视频路径，或配置 TikHub 密钥后重试。"
            )

        return self._finalize_downloaded_ref(
            local_mp4=target_mp4,
            source_url=extracted_url,
            aweme_id=aweme_id,
            title=title,
            dest_dir=dest_dir,
        )

    @staticmethod
    def _extract_title_hint_from_share_text(raw: str, url: str) -> str:
        cleaned = raw.replace(url, " ")
        m_br = re.search(r"【([^】]{2,48})】", cleaned)
        prefix = re.sub(r"^\d+\.\d+\s*复制打开抖音[^，,。]*[，,。]?", "", cleaned).strip()
        prefix = re.sub(r"https?://\S+", "", prefix)
        prefix = re.sub(r"(?:复制此链接|打开抖音搜索|直接观看视频|长按复制|看看).*$", "", prefix).strip(" ，,。:/-")
        if len(prefix) >= 4:
            return prefix[:48]
        if m_br:
            return m_br.group(1).strip()
        return ""

    @staticmethod
    def _extract_aweme_id_from_url(url: str) -> str:
        for pat in _AWEME_ID_PATTERNS:
            m = pat.search(url)
            if m:
                return m.group(1)
        q = parse_qs(urlsplit(url).query)
        for k in ("modal_id", "aweme_id", "item_ids", "group_id"):
            vals = q.get(k) or []
            for v in vals:
                if re.fullmatch(r"\d{15,22}", str(v)):
                    return str(v)
        return ""

    def _probe_or_resolve_direct_url(self, url: str) -> dict[str, Any]:
        cur = url
        headers = {"User-Agent": MOBILE_IOS_UA}
        for _ in range(6):
            p = urlsplit(cur)
            if any((p.path or "").lower().endswith(ext) for ext in VIDEO_EXTS):
                return {"is_direct_video": True, "final_url": cur}
            try:
                resp = _http_call("GET", cur, headers=headers, stream=True, allow_redirects=False, timeout=(8.0, 20.0))
                try:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        loc = str((resp.headers or {}).get("Location") or "").strip()
                        if loc:
                            cur = urljoin(cur, loc)
                            continue
                    ct = str((resp.headers or {}).get("Content-Type") or "").lower()
                    if ct.startswith("video/") or "mp4" in ct or "quicktime" in ct:
                        return {"is_direct_video": True, "final_url": cur}
                    return {"is_direct_video": False, "final_url": cur}
                finally:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()
            except requests.RequestException as exc:
                if _is_loopback_url(cur):
                    raise ValueError(f"无法连接本地视频服务地址（{cur}）：{exc}") from None
                return {"is_direct_video": False, "final_url": cur}
        return {"is_direct_video": False, "final_url": cur}

    def _resolve_douyin_or_tiktok_share(self, url: str, *, title_hint: str = "") -> dict[str, Any]:
        headers = {
            "User-Agent": MOBILE_IOS_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        cur_url = url
        aweme_id = self._extract_aweme_id_from_url(cur_url)
        captured_html = ""
        last_net_err = ""

        # Step 1: Follow 302 redirects manually with Mobile User-Agent to extract `aweme_id` or direct MP4
        if not aweme_id:
            for _ in range(8):
                try:
                    resp = _http_call("GET", cur_url, headers=headers, allow_redirects=False, timeout=(8.0, 20.0))
                except requests.RequestException as net_exc:
                    last_net_err = str(net_exc)
                    captured_html = ""
                    break
                try:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        loc = str((resp.headers or {}).get("Location") or "").strip()
                        if not loc:
                            break
                        cur_url = urljoin(cur_url, loc)
                        if any((urlsplit(cur_url).path or "").lower().endswith(ext) for ext in VIDEO_EXTS):
                            return {
                                "aweme_id": "",
                                "title": title_hint,
                                "video_urls": [_to_watermark_free_play_url(cur_url)],
                            }
                        aweme_id = self._extract_aweme_id_from_url(cur_url)
                        if aweme_id:
                            break
                        continue
                    ct = str((resp.headers or {}).get("Content-Type") or "").lower()
                    if ct.startswith("video/"):
                        return {
                            "aweme_id": "",
                            "title": title_hint,
                            "video_urls": [_to_watermark_free_play_url(cur_url)],
                        }
                    captured_html = (resp.text or "") if (200 <= resp.status_code < 400) else ""
                    if resp.status_code >= 400:
                        last_net_err = f"HTTP {resp.status_code}"
                    aweme_id = self._extract_aweme_id_from_url(cur_url)
                    if not aweme_id and captured_html:
                        m_html_id = re.search(r'"aweme_id"\s*:\s*"(\d{15,22})"', captured_html)
                        if m_html_id:
                            aweme_id = m_html_id.group(1)
                    break
                finally:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()

        # Step 2: Fetch `https://www.iesdouyin.com/share/video/{aweme_id}/` mobile share HTML & parse JSON
        share_pages: list[str] = []
        if _is_loopback_url(cur_url) and cur_url not in share_pages:
            share_pages.append(cur_url)
        if aweme_id:
            ies_url = f"https://www.iesdouyin.com/share/video/{aweme_id}/"
            if ies_url not in share_pages:
                share_pages.append(ies_url)
        if cur_url and cur_url not in share_pages and cur_url != url:
            share_pages.append(cur_url)
        if captured_html:
            parsed_from_captured = self._parse_douyin_html_payload(captured_html)
            if parsed_from_captured["video_urls"]:
                return {
                    "aweme_id": aweme_id or parsed_from_captured["aweme_id"],
                    "title": parsed_from_captured["title"] or title_hint,
                    "video_urls": parsed_from_captured["video_urls"],
                }

        for page_url in share_pages:
            try:
                resp = _http_call("GET", page_url, headers=headers, allow_redirects=True, timeout=(8.0, 22.0))
                try:
                    if 200 <= resp.status_code < 400 and resp.text:
                        parsed_info = self._parse_douyin_html_payload(resp.text)
                        if parsed_info["video_urls"]:
                            return {
                                "aweme_id": aweme_id or parsed_info["aweme_id"],
                                "title": parsed_info["title"] or title_hint,
                                "video_urls": parsed_info["video_urls"],
                            }
                finally:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()
            except requests.RequestException as exc:
                last_net_err = str(exc)

        # Step 3: Optional TikHub API fallback when `self.store.secret("radar:tikhub_api_key")` is configured
        tikhub_key = (
            self.store.secret("radar:tikhub_api_key")
            or self.store.secret("tikhub_api_key")
        ).strip()
        if tikhub_key:
            th_res = self._resolve_via_tikhub(url=url, aweme_id=aweme_id, api_key=tikhub_key)
            if th_res["video_urls"]:
                return {
                    "aweme_id": aweme_id or th_res["aweme_id"],
                    "title": th_res["title"] or title_hint,
                    "video_urls": th_res["video_urls"],
                }

        detail_note = f"（网络详情：{last_net_err[:100]}）" if last_net_err else ""
        raise ValueError(
            f"无法免登录解析该分享链接的无水印视频地址{detail_note}："
            "平台页面可能触发了登录/滑块风控或链接已失效。"
            "请：1. 直接选择已下载到本地的 .mp4 视频文件；或 2. 在设置中配置 TikHub 解析密钥（radar:tikhub_api_key）后重试。"
        )

    @staticmethod
    def _parse_douyin_html_payload(html_text: str) -> dict[str, Any]:
        candidates: list[Any] = []

        # 1. `window._ROUTER_DATA = {...}`
        for marker in ("window._ROUTER_DATA", "_ROUTER_DATA"):
            obj = _extract_balanced_json_after(html_text, marker)
            if obj is not None:
                candidates.append(obj)
                break

        # 2. `<script id="RENDER_DATA" type="application/json">...url_encoded...</script>`
        for m_rd in re.finditer(
            r'<script[^>]+id=["\'](?:RENDER_DATA|__UNIVERSAL_DATA_FOR_REHYDRATION__|SIGI_STATE)["\'][^>]*>([\s\S]*?)</script>',
            html_text,
            re.IGNORECASE,
        ):
            raw_inner = html.unescape(m_rd.group(1).strip())
            if not raw_inner:
                continue
            for attempt_txt in (raw_inner, unquote(raw_inner)):
                try:
                    candidates.append(json.loads(attempt_txt))
                    break
                except Exception:
                    continue

        for cand in candidates:
            info = _walk_aweme_payload(cand)
            if info["video_urls"]:
                return info

        # 3. Last-resort regex extraction of `play_addr` / `playwm` URLs inside raw script text
        fallback_urls: list[str] = []
        for m_u in re.finditer(
            r'https?(?:://|\\u002F\\u002F|:\\/\\/)[^\s"\'<>\\]+?(?:playwm|play)[^\s"\'<>\\]*',
            html_text,
        ):
            clean_u = _to_watermark_free_play_url(html.unescape(m_u.group(0)))
            if clean_u.startswith(("http://", "https://")) and clean_u not in fallback_urls:
                fallback_urls.append(clean_u)

        m_desc = re.search(r'"desc"\s*:\s*"([^"]{2,120})"', html_text)
        desc_txt = ""
        if m_desc:
            # Prefer clean JSON string parse so UTF-8 Chinese characters never garble
            try:
                desc_txt = json.loads(f'"{m_desc.group(1)}"')
            except Exception:
                desc_txt = m_desc.group(1)

        m_aid = re.search(r'"aweme_id"\s*:\s*"(\d{15,22})"', html_text)
        return {
            "aweme_id": m_aid.group(1) if m_aid else "",
            "title": desc_txt.strip(),
            "video_urls": fallback_urls,
        }

    def _resolve_via_tikhub(self, *, url: str, aweme_id: str, api_key: str) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        endpoints: list[tuple[str, dict[str, str]]] = [
            ("https://api.tikhub.io/api/v1/hybrid/video_data", {"url": url, "minimal": "false"}),
        ]
        if aweme_id:
            endpoints.insert(0, ("https://api.tikhub.io/api/v1/douyin/web/fetch_one_video", {"aweme_id": aweme_id}))

        for ep, params in endpoints:
            try:
                resp = _http_call("GET", ep, headers=headers, params=params, timeout=(8.0, 25.0))
                try:
                    if resp.status_code != 200:
                        continue
                    payload = resp.json()
                finally:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()
                data = payload.get("data") if isinstance(payload, dict) else payload
                urls: list[str] = []
                if isinstance(data, dict):
                    vid_data = data.get("video_data") if isinstance(data.get("video_data"), dict) else data
                    for k in ("nwm_video_url_HQ", "nwm_video_url", "video_url"):
                        val = vid_data.get(k)
                        if isinstance(val, str) and val.startswith(("http://", "https://")):
                            urls.append(_to_watermark_free_play_url(val))
                walked = _walk_aweme_payload(data)
                for wu in walked["video_urls"]:
                    if wu not in urls:
                        urls.append(wu)
                if urls:
                    return {
                        "aweme_id": walked["aweme_id"] or aweme_id,
                        "title": walked["title"],
                        "video_urls": urls,
                    }
            except Exception:
                continue
        return {"aweme_id": aweme_id, "title": "", "video_urls": []}

    def _stream_download_media(
        self,
        url: str,
        target_path: Path,
        *,
        headers: dict[str, str] | None = None,
    ) -> Path:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        part_p = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex[:8]}.part")
        cur_url = url
        req_headers = dict(headers or {"User-Agent": MOBILE_IOS_UA})
        try:
            for _ in range(6):
                resp = _http_call(
                    "GET",
                    cur_url,
                    headers=req_headers,
                    stream=True,
                    allow_redirects=False,
                    timeout=(12.0, 180.0),
                )
                try:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        loc = str((resp.headers or {}).get("Location") or "").strip()
                        if loc:
                            cur_url = urljoin(cur_url, loc)
                            continue
                    if not (200 <= resp.status_code < 300):
                        raise ValueError(f"下载参考视频返回 HTTP {resp.status_code}")
                    ct = str((resp.headers or {}).get("Content-Type") or "").lower()
                    if "text/html" in ct:
                        raise ValueError("目标链接返回了网页 HTML 而非视频流（需登录或触发风控拦截）")
                    written = 0
                    with part_p.open("wb") as fh:
                        for chunk in resp.iter_content(256 * 1024):
                            if chunk:
                                written += len(chunk)
                                fh.write(chunk)
                    if written < 512:
                        raise ValueError(f"下载的视频文件过小或为空（{written} bytes）")
                finally:
                    close_fn = getattr(resp, "close", None)
                    if callable(close_fn):
                        close_fn()
                os.replace(str(part_p), str(target_path))
                return target_path
            raise ValueError("视频下载地址重定向次数过多")
        finally:
            part_p.unlink(missing_ok=True)

    def _finalize_downloaded_ref(
        self,
        *,
        local_mp4: Path,
        source_url: str,
        aweme_id: str,
        title: str,
        dest_dir: Path,
    ) -> dict[str, Any]:
        info = probe_media(local_mp4)
        dur = max(0.1, float(info.get("duration") or 0.0))
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        if w <= 0 or h <= 0:
            raise ValueError(f"下载的文件不是有效的视频流：{local_mp4.name}")
        fp = file_fingerprint(local_mp4)[:12]
        cover_jpg = dest_dir / f"cover_{local_mp4.stem[:24]}_{fp}.jpg"
        extract_thumbnail(local_mp4, cover_jpg, at_sec=min(0.5, max(0.0, dur * 0.15)))
        hook_score, hook_reason = self._score_three_second_hook(
            video_path=local_mp4,
            title=title,
            duration_sec=dur,
            width=w,
            height=h,
        )
        return {
            "ok": True,
            "source_url": source_url,
            "aweme_id": aweme_id,
            "video_path": str(local_mp4.resolve()),
            "cover_path": str(cover_jpg.resolve()),
            "title": title,
            "duration_sec": round(dur, 2),
            "width": w,
            "height": h,
            "fps": round(float(info.get("fps") or 30.0), 2),
            "watermark_free": True,
            "hook_score": hook_score,
            "hook_reason": hook_reason,
        }

    def _has_real_text_llm(self) -> bool:
        if self.model_hub is None or not hasattr(self.model_hub, "_resolve_profile"):
            return False
        try:
            self.model_hub._resolve_profile("text")
            return True
        except Exception:
            return False

    def _score_three_second_hook(
        self,
        *,
        video_path: Path,
        title: str,
        duration_sec: float,
        width: int,
        height: int,
    ) -> tuple[int, str]:
        """Compute deterministic + optional LLM Golden 3-Second Hook Score (`78..98`) and diagnostic reason."""
        score = 82
        reasons: list[str] = []

        # 1. Opening cut rhythm within first 3.2 seconds (scan ONLY first 3.5s so 60s+ 1080p imports finish in <50ms!)
        opening_cuts = 1
        try:
            cuts = detect_scene_cuts(video_path, mad_threshold=24.0, min_shot_sec=0.65, max_scan_sec=3.5)
            opening_cuts = max(1, sum(1 for st, _ in cuts if st < 3.2))
        except Exception:
            opening_cuts = 1

        if opening_cuts >= 2:
            score += 6
            reasons.append(f"前3秒含{opening_cuts}次快切镜头抓眼球")
        else:
            score += 2
            reasons.append("前3秒单镜主体聚焦稳定")

        # 2. Vertical framing & resolution
        if height > width and width >= 720:
            score += 4
            reasons.append("9:16高清满屏竖幅构图")
        elif height >= width:
            score += 2

        # 3. E-commerce golden total duration (10s..38s)
        if 9.0 <= duration_sec <= 38.0:
            score += 3
            reasons.append(f"{duration_sec:.1f}s黄金带货完播时长")
        elif duration_sec < 9.0:
            score += 1
            reasons.append("短平快高完播节奏")

        # 4. Title / hook keyword signals
        hook_tokens = ("实测", "别买", "千万", "为什么", "终于", "神器", "痛点", "冻", "省", "对比", "真香", "必入", "？", "?")
        hit_toks = [t for t in hook_tokens if t in str(title or "")]
        if hit_toks or re.search(r"\d+", str(title or "")):
            score += 3
            reasons.append("标题含数字/痛点悬念钩子")

        det_score = max(78, min(98, int(score)))
        det_reason = "；".join(reasons[:3]) or "前3秒视觉主体明确，适合1:1爆款带货复刻"
        return det_score, det_reason

    # ==================== 5. Cross-Product Script & Physical Action Rewriter ====================
    def rewrite_cross_product_shots(
        self,
        raw_shots: list[dict[str, Any]],
        prod: dict[str, Any],
        *,
        script_strategy: str = "cross_product_rewrite",
        custom_script: str = "",
        rewrite_profile_id: str = "",
        style_instruction: str = "",
        ref_title: str = "",
        source_script_full: str = "",
    ) -> list[dict[str, Any]]:
        """Rewrite spoken lines AND physical hand/body actions across `raw_shots` under 3 strategies:
        `same_product_keep`, `custom_script`, or `cross_product_rewrite`."""
        shots_in = copy.deepcopy(raw_shots or [])
        if not shots_in:
            return []

        strategy = str(script_strategy or "cross_product_rewrite").strip().lower()
        if strategy not in {"same_product_keep", "custom_script", "cross_product_rewrite"}:
            strategy = "cross_product_rewrite"

        pname = str(prod.get("name") or "这款严选好物").strip()
        selling_points = [str(x).strip() for x in (prod.get("selling_points") or []) if str(x).strip()]
        if not selling_points:
            selling_points = ["核心结构全面升级", "真材实料细节扎实", "日常高频实用顺手"]
        pain_text = str(prod.get("pain_points") or "以前用普通款费劲又容易踩坑").strip()
        cta_offer = str(prod.get("cta_offer") or "点击左下角小黄车趁活动赶紧入手").strip()
        category_actions = _detect_product_category_actions(prod)
        n_shots = len(shots_in)

        # Normalize baseline durations, slots, and target char budgets first (preserving `raw_ref_spoken` for freebie-conflict detection)
        prod_has_gift = target_product_has_freebie(prod)
        for idx, sh in enumerate(shots_in):
            sh.setdefault("raw_ref_spoken", str(sh.get("spoken_line") or ""))
            st = max(0.0, float(sh.get("start_sec") or 0.0))
            ed = max(st + 0.5, float(sh.get("end_sec") or (st + float(sh.get("duration_sec") or 2.5))))
            dur = round(max(0.5, float(sh.get("duration_sec") or (ed - st))), 2)
            sh["index"] = int(sh.get("index") or (idx + 1))
            sh["start_sec"] = round(st, 2)
            sh["end_sec"] = round(ed, 2)
            sh["duration_sec"] = dur
            sh["target_char_budget"] = max(4, int(round(dur * 4.2)))
            slot = str(sh.get("slot") or "").strip()
            if slot not in SLOT_IDS:
                slot, _ = classify_slot_by_text(str(sh.get("spoken_line") or ""), position_ratio=(idx + 0.5) / max(1, n_shots))
            sh["slot"] = slot
            sh["slot_label"] = SLOT_LABELS.get(slot, slot)
            sh["subject"] = sanitize_natural_role_text(str(sh.get("subject") or "年轻带货博主"))
            sh["context"] = sanitize_natural_role_text(str(sh.get("context") or "明亮自然光实拍场景"))
            sh["shot_camera"] = sanitize_natural_role_text(str(sh.get("shot_camera") or "中近景实拍"))

        # Strategy 1: `same_product_keep`
        if strategy == "same_product_keep":
            for sh in shots_in:
                orig_line = sanitize_natural_role_text(str(sh.get("spoken_line") or "")).strip()
                aligned, align_notes = align_spoken_line_to_product(orig_line, prod)
                safe_line, hits = auto_sanitize_script(aligned)
                sh["spoken_line"] = safe_line
                sh["action"] = sanitize_natural_role_text(str(sh.get("action") or category_actions.get(sh["slot"], f"展示{pname}细节")))
                sh["char_count"] = len(safe_line)
                sh["alignment_notes"] = align_notes
                sh["compliance_hits"] = hits
                sh["keywords"] = extract_selling_keywords(safe_line)
            return shots_in

        def _shot_is_no_face(s_obj: dict[str, Any]) -> bool:
            f_m = s_obj.get("_forensic_shot") if isinstance(s_obj.get("_forensic_shot"), dict) else {}
            c10_s = s_obj.get("coords_10pct") or f_m.get("coords_10pct") or {}
            fc_s = c10_s.get("faces_count_est")
            sc_s = str(c10_s.get("shot_scale") or s_obj.get("shot_camera") or "")
            if fc_s is not None and int(fc_s) == 0:
                return True
            if c10_s.get("head_top_y_pct") is None and any(k in sc_s for k in ("微距", "特写", "桌面", "手部")):
                return True
            return False

        pkg_form = str(prod.get("package_form") or "").strip()
        price_offer = str(prod.get("price_offer") or prod.get("cta_offer") or "").strip()
        detail_summary = str(prod.get("detail_summary") or "").strip()
        ref_script_all = source_script_full or "，".join(str(s.get("spoken_line") or "").strip() for s in shots_in if str(s.get("spoken_line") or "").strip())
        forbidden_old_terms = _extract_forbidden_old_brand_terms(ref_script_all, ref_title, prod)

        def _adapt_ref_visual_action(s_obj: dict[str, Any], no_face_flag: bool, slot_id: str, s_idx: int) -> str:
            f_m = s_obj.get("_forensic_shot") if isinstance(s_obj.get("_forensic_shot"), dict) else {}
            base_vis = str(
                s_obj.get("vlm_action_skeleton")
                or f_m.get("vlm_action_skeleton")
                or s_obj.get("action")
                or ""
            ).strip()
            adapted = _scrub_competitor_and_old_terms(base_vis, prod, forbidden_old_terms)
            # Reject incompatible cross-category wearable gestures when target product is not wearable
            is_wearable_target = any(k in pname for k in ("手套", "衣", "裤", "鞋", "袜", "帽", "围巾", "外套", "羽绒"))
            if (not is_wearable_target) and any(wk in adapted for wk in ("戴上", "穿戴", "穿上", "拉紧腕带", "握车把", "骑电动车")):
                adapted = ""
            if no_face_flag and any(fk in adapted for fk in ("站在", "全身", "面带", "看向镜头", "微笑点头")):
                adapted = ""
            if not adapted or len(adapted) < 6 or "开启核心功能状态" in adapted:
                if no_face_flag:
                    adapted = category_actions.get(
                        "doubt" if s_idx % 2 == 1 else "solution",
                        "桌面/手部微距特写近距离展示目标商品真实外观与材质细节（无人物脸部出镜）",
                    )
                else:
                    adapted = category_actions.get(slot_id, "保持原片机位景别自然展示目标商品真实外观细节")
            elif pname not in adapted and "目标商品" not in adapted:
                adapted = f"{adapted}（原位替换为目标商品）"
            return adapted

        # Strategy 2 (or pre-rewritten/user-edited text in `cross_product_rewrite`): honor `custom_script` 1:1 verbatim (only cleaning duplicate clauses & broken punctuation)!
        if strategy in {"custom_script", "cross_product_rewrite"} and str(custom_script or "").strip():
            polished_custom = _dedupe_repeated_clauses(sanitize_natural_role_text(custom_script))
            if strategy == "cross_product_rewrite":
                polished_custom = _scrub_competitor_and_old_terms(polished_custom, prod, forbidden_old_terms)
            clean_custom, _ = auto_sanitize_script(polished_custom)
            allocated_lines = self._allocate_script_to_shot_slots_1to1(clean_custom, shots_in)
            for idx, sh in enumerate(shots_in):
                slot = sh["slot"]
                no_face_s = _shot_is_no_face(sh)
                raw_line = _polish_chinese_spoken_punctuation(allocated_lines[idx] if idx < len(allocated_lines) else "")
                safe_line, hits = auto_sanitize_script(sanitize_natural_role_text(raw_line))
                if no_face_s:
                    sh["subject"] = "双手与目标商品微距特写"
                adapted_act = _adapt_ref_visual_action(sh, no_face_s, slot, idx)
                if (not prod_has_gift) and is_reference_freebie_shot(sh, is_last_shot=(idx == n_shots - 1)):
                    adapted_act = (
                        "前半段桌后近景双手平稳展示并推进目标商品实物，末尾切纯手部微距多角度呈现目标商品真实几何外形与材质细节（无赠品礼盒）"
                        if float(sh.get("duration_sec") or 2.5) > 2.8
                        else "纯桌面手部微距多角度平稳展示目标商品真实几何外形与材质细节（无人物脸部、无赠品礼盒）"
                    )
                sh["spoken_line"] = safe_line
                sh["action"] = sanitize_natural_role_text(adapted_act)
                sh["char_count"] = len(safe_line)
                sh["compliance_hits"] = hits
                sh["keywords"] = extract_selling_keywords(safe_line)
            return shots_in

        # Strategy 3: `cross_product_rewrite` (LLM with deterministic high-converting fallback)
        llm_rewritten_by_idx: dict[int, dict[str, Any]] | None = None
        if self.model_hub is not None and hasattr(self.model_hub, "chat_complete"):
            try:
                shot_specs = [
                    {
                        "index": sh["index"],
                        "slot": sh["slot"],
                        "duration_sec": sh["duration_sec"],
                        "target_chars": sh["target_char_budget"],
                        "ref_camera": sh["shot_camera"],
                        "is_no_face_closeup": _shot_is_no_face(sh),
                        "ref_scene_context": _scrub_competitor_and_old_terms(
                            str(
                                sh.get("vlm_scene_desc")
                                or ((sh.get("_forensic_shot") or {}).get("vlm_scene_desc") if isinstance(sh.get("_forensic_shot"), dict) else "")
                                or sh.get("context")
                                or ""
                            ),
                            prod,
                            forbidden_old_terms,
                        )[:90],
                        "ref_visual_action": _adapt_ref_visual_action(sh, _shot_is_no_face(sh), sh["slot"], i_sp)[:95],
                        "ref_spoken_rhythm": str(sh.get("spoken_line") or "")[:56],
                    }
                    for i_sp, sh in enumerate(shots_in)
                ]
                extra_style = f"\n额外风格/卖点指令：{sanitize_natural_role_text(style_instruction.strip())}" if style_instruction.strip() else ""
                forbid_note = (
                    f"\n【严禁残留的旧视频竞品品牌/旧品词】：{', '.join(forbidden_old_terms)}（上述任何一词绝对禁止出现在改写后的 spoken_line 或 action 中！）"
                    if forbidden_old_terms
                    else ""
                )
                sys_prompt = (
                    "你是抖音电商 1:1 原句同构换品导演。核心任务是：90%+ 锁死原视频句式骨架、机位景别与说话语气，仅做 1:1 最小槽位换品改写（严禁自由发挥大改或扩写！）。\n"
                    "【五大硬性铁律（违反任何一条即为废稿）】\n"
                    "1. 1:1 原句同构换词铁律（最高优先级）：当提供了原片台词 `full_reference_script_for_rhythm` 或各镜 `ref_spoken_rhythm` 时，必须 90%+ 原封不动保留原句句式、语气词、反问句、口头禅（如“哎呦，你能退了，你赶紧退了！”）、画外音问答标记与数字（如“（画外搭腔：9块9啊！）”“（画外搭腔：为啥？）”）以及原片结尾（如“关键这还没完呢。”必须原样保留）！只允许把原句中的【旧品牌/旧品名 / 目标新产品名/简称】、【旧具体单品口味/旧品类特征 / 目标商品完整品名或等长核心特征】、【旧数量量词(如24杯/一大箱) / 目标商品真实单件规格(如1罐)】做原位替换！严禁新增任何句子，严禁塞入长串详情页卖点，严禁在“才多少钱？”后面把价格答出来！\n"
                    "2. 1:1 画面机位与环境道具守恒铁律：每镜 `action` 必须 100% 沿用 `ref_scene_context` 与 `ref_visual_action` 的真实镜头远近和保留道具，仅将原动作中的旧商品原位替换为目标新商品！严禁凭空编造原片不存在的透明玻璃杯、勺子或换背景！\n"
                    "3. 规格保真与无赠品自动换镜铁律：量词严格按目标商品真实单件包装规格替换；若原片最后一镜是拆赠品而本品无赠品，将该镜 `action` 改写为双手近景多角度平稳展示本品实物真实几何外形与材质细节（严禁出现赠品纸盒）！\n"
                    "4. 有人/无人硬隔离与自然中文标点：当 `is_no_face_closeup` 为 true 时，`action` 必须保持纯桌面器皿或双手微距特写（无人物脸部）；相邻分镜严禁重复同一句台词；标点干净（严禁 `！，`、`！。` 等双标点）；人物称谓自然无ABC字母编号，严禁广告法极限词；\n"
                    "5. 仅输出 JSON 对象：{\"rewritten_cross_shots\": [{\"index\": 1, \"spoken_line\": \"...\", \"action\": \"...\"}], \"rewritten_titles\": [\"第1行痛点标题\", \"第2行核心卖点\", \"第3行品名福利\"]}"
                    + forbid_note
                    + extra_style
                )
                usr_prompt = json.dumps(
                    {
                        "target_product": {
                            "name": pname,
                            "detail_summary": detail_summary,
                            "package_form": pkg_form or "按商品实拍图真实单件包装（严禁虚构整箱或赠品）",
                            "price_and_offer": price_offer,
                            "selling_points": selling_points,
                            "pain_points": pain_text,
                            "cta_offer": cta_offer,
                            "target_audience": prod.get("target_audience", ""),
                        },
                        "forbidden_old_brand_terms": forbidden_old_terms,
                        "full_reference_script_for_rhythm": ref_script_all[:360],
                        "style_instruction": style_instruction.strip(),
                        "shot_specs": shot_specs,
                    },
                    ensure_ascii=False,
                )
                raw_resp = _call_flex(
                    self.model_hub.chat_complete,
                    usr_prompt,
                    system=sys_prompt,
                    profile_id=str(rewrite_profile_id or "").strip(),
                    temperature=0.32,
                )
                parsed = CloneStudio._extract_json_payload(raw_resp)
                cand_arr: Any = None
                rew_titles: list[str] = []
                if isinstance(parsed, dict):
                    cand_arr = parsed.get("rewritten_cross_shots")
                    if isinstance(parsed.get("rewritten_titles"), list):
                        rew_titles = [sanitize_natural_role_text(str(t).strip())[:18] for t in parsed["rewritten_titles"][:3] if str(t).strip()]
                elif isinstance(parsed, list):
                    cand_arr = parsed
                if isinstance(cand_arr, list) and cand_arr:
                    valid_rows = [x for x in cand_arr if isinstance(x, dict)]
                    if len(valid_rows) == n_shots:
                        mapped_by_i: dict[int, dict[str, Any]] = {}
                        for pos_k, r_obj in enumerate(valid_rows):
                            r_idx_raw = r_obj.get("index")
                            if r_idx_raw is not None:
                                try:
                                    ri = int(r_idx_raw)
                                    if 1 <= ri <= n_shots and (ri - 1) not in mapped_by_i:
                                        mapped_by_i[ri - 1] = r_obj
                                        continue
                                except (TypeError, ValueError):
                                    pass
                            mapped_by_i[pos_k] = r_obj
                        if len(mapped_by_i) == n_shots:
                            llm_rewritten_by_idx = mapped_by_i
                    elif len(valid_rows) >= 1:
                        # Gracefully align LLM output even if it returned N±1 shot objects instead of dropping to offline template!
                        joined_llm = _join_and_polish_spoken_script(
                            [str(r.get("spoken_line") or r.get("line") or "") for r in valid_rows],
                            prod=prod,
                        )
                        split_llm_lines = self._split_script_proportionally(
                            joined_llm,
                            [float(s["duration_sec"]) for s in shots_in],
                        )
                        mapped_flex: dict[int, dict[str, Any]] = {}
                        for pos_f in range(n_shots):
                            src_r = valid_rows[min(len(valid_rows) - 1, int(pos_f * len(valid_rows) / max(1, n_shots)))]
                            mapped_flex[pos_f] = {
                                "spoken_line": split_llm_lines[pos_f] if pos_f < len(split_llm_lines) else "",
                                "action": str(src_r.get("action") or src_r.get("visual") or ""),
                            }
                        llm_rewritten_by_idx = mapped_flex
                    if llm_rewritten_by_idx is not None and rew_titles:
                        for s_item in shots_in:
                            s_item["_rewritten_titles"] = rew_titles
            except Exception as rw_exc:
                self._append_copy_log(
                    "REWRITE_LLM_ERR",
                    f"在线文字模型跨品改写异常，启用本地跨品兜底：{rw_exc}",
                    {"product": pname, "profile_id": rewrite_profile_id},
                )
                llm_rewritten_by_idx = None

        for idx, sh in enumerate(shots_in):
            slot = sh["slot"]
            no_face_s = _shot_is_no_face(sh)
            budget = int(sh["target_char_budget"])
            pt = selling_points[idx % len(selling_points)]
            pt_next = selling_points[(idx + 1) % len(selling_points)]

            if llm_rewritten_by_idx is not None and idx in llm_rewritten_by_idx:
                cand = llm_rewritten_by_idx[idx]
                raw_line = str(cand.get("spoken_line") or cand.get("line") or "").strip()
                raw_act = str(cand.get("action") or cand.get("visual") or "").strip()
            else:
                raw_line = ""
                raw_act = ""

            if not raw_line:
                raw_line = self._deterministic_cross_product_line(
                    slot=slot,
                    shot_idx=idx,
                    total_shots=n_shots,
                    pname=pname,
                    pt=pt,
                    pt_next=pt_next,
                    pain_text=pain_text,
                    cta_offer=cta_offer,
                )

            scrubbed_line = _scrub_competitor_and_old_terms(raw_line, prod, forbidden_old_terms)
            if llm_rewritten_by_idx is not None:
                # When a live LLM wrote tailored per-shot lines, do NOT stuff generic template boilerplate onto short fast-cut shots!
                fitted_line = _polish_chinese_spoken_punctuation(scrubbed_line)
            else:
                fitted_line = _fit_line_to_char_budget(scrubbed_line, budget, pname, pt, slot)
            safe_line, hits = auto_sanitize_script(sanitize_natural_role_text(fitted_line))

            scrubbed_act = _scrub_competitor_and_old_terms(raw_act, prod, forbidden_old_terms)
            if no_face_s and any(w in scrubbed_act for w in ("站在", "全身", "面带", "看向镜头", "身体前倾")):
                scrubbed_act = ""
            # Reject hallucinated pouring of dry pellets into brewed foam or invented transparent cold-water glasses when absent from reference context
            ref_ctx_chk = str(sh.get("vlm_scene_desc") or sh.get("context") or "")
            if ("透明玻璃杯" in scrubbed_act and "透明玻璃杯" not in ref_ctx_chk) or (
                "花纹" in ref_ctx_chk and any(bad_p in scrubbed_act for bad_p in ("倒入花纹", "倒进花纹", "倾斜倒入"))
            ):
                scrubbed_act = ""
            if not scrubbed_act or len(scrubbed_act) < 6 or (pname not in scrubbed_act and slot in {"hook", "solution", "proof", "cta"}):
                scrubbed_act = _adapt_ref_visual_action(sh, no_face_s, slot, idx)
            if (not prod_has_gift) and is_reference_freebie_shot(sh, is_last_shot=(idx == n_shots - 1)):
                scrubbed_act = (
                    "前半段桌后近景双手平稳展示并推进目标商品实物，末尾切纯手部微距多角度呈现目标商品真实几何外形与材质细节（无赠品礼盒）"
                    if float(sh.get("duration_sec") or 2.5) > 2.8
                    else "纯桌面手部微距多角度平稳展示目标商品真实几何外形与材质细节（无人物脸部、无赠品礼盒）"
                )
            if no_face_s:
                sh["subject"] = "双手与目标商品微距特写"

            sh["spoken_line"] = _polish_chinese_spoken_punctuation(safe_line)
            sh["action"] = sanitize_natural_role_text(scrubbed_act)
            sh["char_count"] = len(sh["spoken_line"])
            sh["compliance_hits"] = hits
            sh["keywords"] = extract_selling_keywords(sh["spoken_line"])

        # Cross-shot boundary deduplication (e.g. drop duplicate `你赶紧退了！` if LLM echoed it at start of next shot)
        prev_tail_norm = ""
        for idx_dd, sh_dd in enumerate(shots_in):
            ln_dd = str(sh_dd.get("spoken_line") or "").strip()
            if not ln_dd:
                continue
            toks_dd = re.split(r"([，,。！？!?；;]+)(?![^（(]*[）)])", ln_dd)
            if prev_tail_norm and len(toks_dd) >= 3:
                first_c_dd = toks_dd[0].strip()
                first_n_dd = re.sub(r"[^\u4e00-\u9fff0-9A-Za-z]", "", first_c_dd).lower()
                if len(first_n_dd) >= 3 and first_n_dd == prev_tail_norm:
                    drop_cnt = 2 if re.fullmatch(r"[，,。！？!?；;]+", toks_dd[1]) else 1
                    rest_dd = _polish_chinese_spoken_punctuation("".join(toks_dd[drop_cnt:]))
                    if rest_dd:
                        sh_dd["spoken_line"] = rest_dd
                        sh_dd["char_count"] = len(rest_dd)
                        ln_dd = rest_dd
            end_cls_dd = [c.strip() for c in re.split(r"[，,。！？!?；;]+(?![^（(]*[）)])", ln_dd) if c.strip()]
            if end_cls_dd:
                t_body = re.sub(r"^(?:（[^）]+）|\([^)]+\))+", "", end_cls_dd[-1]).strip()
                if t_body:
                    prev_tail_norm = re.sub(r"[^\u4e00-\u9fff0-9A-Za-z]", "", t_body).lower()
            if idx_dd == len(shots_in) - 1:
                closed_last = _close_dangling_cliffhanger_tail(sh_dd["spoken_line"], prod)
                sh_dd["spoken_line"] = closed_last
                sh_dd["char_count"] = len(closed_last)

        return shots_in

    def extract_reference_copy(
        self,
        *,
        ref_video_path: str = "",
        share_url: str = "",
        ref_title: str = "",
        product_id: str = "",
        trim_start_sec: float = 0.0,
        trim_end_sec: float | None = None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Extract original spoken copy from the reference video (honoring active X-Y trim segment)
        via upgraded Whisper ASR (`large-v3-turbo`/`auto`) + segment-synced centered-subtitle RapidOCR fusion."""
        from difflib import SequenceMatcher
        from .product_hub import _get_rapid_ocr

        try:
            vp_str = str(ref_video_path or "").strip()
            parsed_title = str(ref_title or "").strip()
            if (not vp_str or not Path(vp_str).is_file()) and str(share_url or "").strip():
                if on_progress:
                    on_progress({"progress": 8, "phase": "正在解析并拉取参考视频..."})
                parsed = self.parse_share_link(str(share_url).strip(), download=True)
                vp_str = str(parsed.get("video_path") or "").strip()
                if not parsed_title:
                    parsed_title = str(parsed.get("title") or "").strip()

            if not vp_str or not Path(vp_str).is_file():
                raise ValueError("请先在左侧导入或等待参考视频拉取完成后，再提取原视频文案")

            orig_p = Path(vp_str).resolve()
            trim_meta = self.prepare_trimmed_reference(
                orig_p,
                trim_start_sec=trim_start_sec,
                trim_end_sec=trim_end_sec,
            )
            clip_p = Path(str(trim_meta["video_path"])).resolve()
            eff_st = float(trim_meta.get("trim_start_sec") or 0.0)
            eff_ed = float(trim_meta.get("trim_end_sec") or 0.0)
            clip_dur = max(0.5, float(trim_meta.get("duration_sec") or max(0.5, eff_ed - eff_st)))

            st_info = orig_p.stat()
            cache_dir = DATA / "clone_v2_work" / "_copy_cache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_key = hashlib.sha1(
                f"v4:{orig_p}:{st_info.st_mtime_ns}:{st_info.st_size}:{eff_st:.2f}:{eff_ed:.2f}".encode("utf-8")
            ).hexdigest()[:16]
            cache_file = cache_dir / f"copy_{cache_key}.json"
            if cache_file.is_file():
                try:
                    cached = json.loads(cache_file.read_text(encoding="utf-8"))
                    if isinstance(cached, dict) and cached.get("original_script"):
                        self._append_copy_log(
                            "EXTRACT_CACHE_HIT",
                            f"命中缓存 {orig_p.name} ({eff_st:.1f}s-{eff_ed:.1f}s)",
                            {"cache_key": cache_key, "original_script": cached.get("original_script"), "ocr_hints": cached.get("ocr_hints")},
                        )
                        if on_progress:
                            on_progress({"progress": 100, "phase": "已命中原片文案提取缓存"})
                        return cached
                except Exception:
                    pass

            prod_obj: dict[str, Any] | None = None
            if product_id:
                try:
                    prod_obj = self._resolve_product(product_id)
                except Exception:
                    prod_obj = None
            ref_hotwords = self._extract_reference_hotwords(parsed_title, orig_p, prod_obj)

            span_lbl = f"{eff_st:.1f}s–{eff_ed:.1f}s" if trim_meta.get("trimmed") else f"全片 {clip_dur:.1f}s"
            if on_progress:
                on_progress({"progress": 22, "phase": f"正在通过高精度语音模型识别原视频台词（{span_lbl}）..."})

            raw_asr_cues = self.clone_studio._align_audio_cues(
                str(clip_p),
                hotwords=ref_hotwords,
                model_name="auto",
                max_chars=26,
            )

            if on_progress:
                on_progress({"progress": 68, "phase": "正在按语音时间轴对齐采样画面居中字幕校准同音字..."})

            # Build segment-synced sample timestamps across the FULL `[0, clip_dur]` span (never truncating >20s videos!)
            cand_ts: list[float] = []
            for rc in raw_asr_cues:
                c_st = max(0.0, float(rc.get("start") or 0.0))
                c_ed = min(clip_dur, max(c_st + 0.12, float(rc.get("end") or (c_st + 0.5))))
                c_span = c_ed - c_st
                cand_ts.append(0.5 * (c_st + c_ed))
                if c_span >= 2.2:
                    cand_ts.append(c_st + 0.25 * c_span)
                    cand_ts.append(c_st + 0.75 * c_span)
            n_grid = min(32, max(4, int(math.ceil(clip_dur / 1.1))))
            for g_i in range(n_grid):
                cand_ts.append((g_i + 0.5) * (clip_dur / float(n_grid)))

            deduped_ts: list[float] = []
            for raw_t in sorted(cand_ts):
                clamped_t = round(min(max(0.10, raw_t), max(0.10, clip_dur - 0.10)), 3)
                if not deduped_ts or (clamped_t - deduped_ts[-1]) >= 0.30:
                    deduped_ts.append(clamped_t)
            max_ocr_samples = min(64, max(24, int(math.ceil(clip_dur * 1.45))))
            if len(deduped_ts) <= max_ocr_samples:
                sample_ts_list = deduped_ts
            else:
                sample_ts_list = [
                    deduped_ts[int(round(i * (len(deduped_ts) - 1) / float(max(1, max_ocr_samples - 1))))]
                    for i in range(max_ocr_samples)
                ]

            ocr_samples: list[dict[str, Any]] = []
            ocr_lines: list[str] = []
            ocr_cues: list[dict[str, Any]] = []
            tmp_ocr_dir = cache_dir / f"_ocr_{uuid.uuid4().hex[:8]}"
            try:
                from PIL import Image

                tmp_ocr_dir.mkdir(parents=True, exist_ok=True)
                ocr_engine = None
                try:
                    ocr_engine = _get_rapid_ocr()
                except Exception:
                    ocr_engine = None

                if ocr_engine is not None:
                    crop_y0_ratio = 0.55
                    crop_y1_ratio = 0.90
                    band_ratio = crop_y1_ratio - crop_y0_ratio
                    for s_i, ts in enumerate(sample_ts_list):
                        raw_jpg = tmp_ocr_dir / f"f_{s_i:02d}.jpg"
                        try:
                            extract_thumbnail(clip_p, raw_jpg, at_sec=ts)
                        except Exception:
                            continue
                        if not raw_jpg.is_file():
                            continue
                        strip_jpg = tmp_ocr_dir / f"s_{s_i:02d}.jpg"
                        with Image.open(str(raw_jpg)) as im:
                            rgb = im.convert("RGB")
                            w, h = rgb.size
                            y0 = int(round(h * crop_y0_ratio))
                            y1 = int(round(h * crop_y1_ratio))
                            sub_im = rgb.crop((0, y0, w, max(y0 + 32, y1)))
                            if sub_im.width > 640:
                                nh = max(32, int(round(sub_im.height * (640.0 / sub_im.width))))
                                sub_im = sub_im.resize((640, nh))
                            sw, sh_crop = float(max(1, sub_im.width)), float(max(1, sub_im.height))
                            sub_im.save(str(strip_jpg), format="JPEG", quality=85)
                        res_ocr, _ = ocr_engine(str(strip_jpg))
                        frame_boxes: list[dict[str, Any]] = []
                        for row in (res_ocr or []):
                            pts, txt, conf = row[0], str(row[1] or "").strip(), float(row[2] or 0.0)
                            if conf < 0.60 or len(txt) < 2:
                                continue
                            xs = [float(p[0]) for p in pts]
                            ys = [float(p[1]) for p in pts]
                            bw = max(xs) - min(xs)
                            bh = max(ys) - min(ys)
                            if bw < bh * 0.80:
                                continue
                            # Reject tilted bottle/can labels (burned-in subtitles are horizontal)
                            if len(pts) >= 2 and abs(float(pts[1][1]) - float(pts[0][1])) > max(8.0, bh * 0.34):
                                continue
                            # Reject tiny fine-print packaging text (<2.0% frame height) & giant banners (>9.5%)
                            bh_rel_full = (bh / sh_crop) * band_ratio
                            if bh_rel_full < 0.020 or bh_rel_full > 0.098:
                                continue
                            # Require horizontally centered subtitle box (`0.26 <= xc <= 0.74`)
                            xc_rel = (0.5 * (min(xs) + max(xs))) / sw
                            if xc_rel < 0.26 or xc_rel > 0.74:
                                continue
                            clean_t = self._sanitize_ocr_subtitle_token(txt)
                            if clean_t:
                                yc_px = 0.5 * (min(ys) + max(ys))
                                center_score = conf * max(0.25, 1.0 - 1.6 * abs(xc_rel - 0.5)) * (1.0 + 0.06 * min(len(clean_t), 10))
                                frame_boxes.append({
                                    "xc": xc_rel,
                                    "yc": yc_px,
                                    "x0": min(xs),
                                    "bh": bh,
                                    "text": clean_t,
                                    "score": center_score,
                                })
                        if frame_boxes:
                            # Anchor on the highest-scoring centered subtitle box; only include co-linear or stacked equal-height centered subtitle line
                            primary = max(frame_boxes, key=lambda b: float(b["score"]))
                            kept_boxes: list[dict[str, Any]] = []
                            for b in frame_boxes:
                                if b is primary:
                                    kept_boxes.append(b)
                                    continue
                                dy = abs(float(b["yc"]) - float(primary["yc"]))
                                hr = float(b["bh"]) / max(1.0, float(primary["bh"]))
                                same_line = dy <= 0.45 * float(primary["bh"]) and 0.72 <= hr <= 1.38
                                stacked_sub = (
                                    abs(float(b["xc"]) - 0.5) <= 0.09
                                    and abs(float(primary["xc"]) - 0.5) <= 0.09
                                    and 0.78 <= hr <= 1.28
                                    and 0.75 * float(primary["bh"]) <= dy <= 1.75 * float(primary["bh"])
                                )
                                if same_line or stacked_sub:
                                    kept_boxes.append(b)
                            kept_boxes.sort(key=lambda b: (round(float(b["yc"]) / max(8.0, 0.5 * float(primary["bh"]))), float(b["x0"])))
                            merged_f = "".join(str(b["text"]) for b in kept_boxes).strip()
                            norm_cur = self._normalize_num_skeleton(merged_f)
                            if not norm_cur:
                                continue
                            ocr_samples.append({"ts": ts, "text": merged_f, "norm": norm_cur})
                            is_dup = False
                            for prev in ocr_lines[-2:]:
                                norm_prev = self._normalize_num_skeleton(prev)
                                if norm_prev and (
                                    norm_cur == norm_prev
                                    or norm_cur in norm_prev
                                    or norm_prev in norm_cur
                                    or SequenceMatcher(None, norm_prev, norm_cur).ratio() >= 0.72
                                ):
                                    if len(norm_cur) > len(norm_prev) and ocr_lines and ocr_lines[-1] == prev:
                                        ocr_lines[-1] = merged_f
                                        if ocr_cues:
                                            ocr_cues[-1]["text"] = merged_f
                                            ocr_cues[-1]["end"] = round(min(clip_dur, ts + 0.45), 2)
                                    elif ocr_cues and ocr_lines and ocr_lines[-1] == prev:
                                        ocr_cues[-1]["end"] = round(min(clip_dur, ts + 0.45), 2)
                                    is_dup = True
                                    break
                            if not is_dup:
                                ocr_lines.append(merged_f)
                                ocr_cues.append({
                                    "start": round(max(0.0, ts - 0.35), 2),
                                    "end": round(min(clip_dur, ts + 0.45), 2),
                                    "text": merged_f,
                                })
            finally:
                shutil.rmtree(tmp_ocr_dir, ignore_errors=True)

            # Fuse centered burned-in OCR subtitles into ASR cues to deterministically fix homophones, prices & units
            fused_raw_cues: list[dict[str, Any]] = []
            fusion_diffs: list[str] = []
            for rc in raw_asr_cues:
                c_cp = dict(rc)
                asr_txt = sanitize_natural_role_text(str(c_cp.get("text") or "")).strip(" ，,。！？!?；;")
                if not asr_txt:
                    continue
                c_st = float(c_cp.get("start") or 0.0)
                c_ed = float(c_cp.get("end") or (c_st + 0.4))
                norm_a = self._normalize_num_skeleton(asr_txt)

                local_ocrs: list[str] = []
                for osmp in ocr_samples:
                    if (c_st - 0.16) <= float(osmp["ts"]) <= (c_ed + 0.16):
                        ot = str(osmp["text"])
                        if not local_ocrs or self._normalize_num_skeleton(local_ocrs[-1]) != osmp["norm"]:
                            local_ocrs.append(ot)

                best_rep = ""
                best_score = 0.0
                for ot in local_ocrs:
                    norm_o = self._normalize_num_skeleton(ot)
                    if not norm_o or not norm_a:
                        continue
                    len_ratio = len(norm_o) / float(max(1, len(norm_a)))
                    sim = SequenceMatcher(None, norm_a, norm_o).ratio()
                    both_short_price = (
                        len(norm_a) <= 7
                        and len(norm_o) <= 7
                        and bool(re.search(r"\d+块\d*", norm_a))
                        and bool(re.search(r"\d+块\d*", norm_o))
                    )
                    if (0.68 <= len_ratio <= 1.38 and sim >= 0.46) or both_short_price:
                        sc = max(sim, 0.76 if both_short_price else 0.0)
                        if sc > best_score:
                            best_score = sc
                            best_rep = ot

                if not best_rep and len(local_ocrs) >= 2 and norm_a:
                    raw_cue_orig = str(c_cp.get("text") or "").strip(" ，,。！？!?；;")
                    cue_has_inner_punct = any(ch in raw_cue_orig for ch in "，,。！？!?；;、")
                    joined_parts: list[str] = []
                    for idx_lo, lo_txt in enumerate(local_ocrs):
                        if idx_lo == 0:
                            joined_parts.append(lo_txt)
                        else:
                            prev_lo = joined_parts[-1].lstrip("，")
                            norm_prev = self._normalize_num_skeleton(prev_lo)
                            norm_lo = self._normalize_num_skeleton(lo_txt)
                            seam_2 = (
                                (norm_prev[-2:] if len(norm_prev) >= 2 else norm_prev[-1:])
                                + (norm_lo[:2] if len(norm_lo) >= 2 else norm_lo[:1])
                            )
                            seam_1 = norm_prev[-1:] + norm_lo[:1]
                            seam_contiguous_in_asr = (
                                (len(seam_2) >= 2 and seam_2 in norm_a)
                                or (len(seam_1) == 2 and seam_1 in norm_a)
                            ) and not cue_has_inner_punct
                            natural_clause_end = prev_lo.endswith(("了", "吧", "呢", "吗", "啊", "呀", "哦"))
                            if (
                                seam_contiguous_in_asr
                                or (not cue_has_inner_punct and not natural_clause_end)
                                or lo_txt.startswith(("都", "才", "就", "拿", "给", "和", "跟"))
                                or prev_lo.endswith(("都", "把", "将", "给", "才", "的", "得", "地", "和", "跟", "在", "比"))
                            ):
                                joined_parts.append(lo_txt)
                            else:
                                joined_parts.append("，" + lo_txt)
                    concat_o = "".join(joined_parts)
                    norm_co = self._normalize_num_skeleton(concat_o)
                    len_ratio_c = len(norm_co) / float(max(1, len(norm_a)))
                    sim_c = SequenceMatcher(None, norm_a, norm_co).ratio()
                    if 0.72 <= len_ratio_c <= 1.35 and sim_c >= 0.52:
                        best_rep = concat_o

                new_txt = best_rep or asr_txt
                if not best_rep and local_ocrs and len(asr_txt) >= 5:
                    patched = asr_txt
                    for ot in local_ocrs:
                        if len(ot) < 2 or len(ot) >= len(patched) or ot in patched:
                            continue
                        norm_ot = self._normalize_num_skeleton(ot)
                        k_w = len(ot)
                        best_pos = -1
                        best_w_sim = 0.0
                        for p_i in range(0, len(patched) - k_w + 1):
                            win_s = patched[p_i : p_i + k_w]
                            w_sim = SequenceMatcher(None, self._normalize_num_skeleton(win_s), norm_ot).ratio()
                            if w_sim >= 0.60 and w_sim > best_w_sim:
                                best_w_sim = w_sim
                                best_pos = p_i
                        if best_pos >= 0:
                            patched = patched[:best_pos] + ot + patched[best_pos + k_w :]
                    new_txt = patched

                # Never downgrade ASR's grammatically valid `动词+得+补语` (e.g. `擦得干净`) to burned-in typo `的` (`擦的干净`)
                if "得" in asr_txt and new_txt != asr_txt:
                    if re.sub(r"[的地得]", "的", asr_txt) == re.sub(r"[的地得]", "的", new_txt):
                        new_txt = asr_txt
                    elif len(asr_txt) == len(new_txt):
                        restored_chars = [
                            ("得" if (a_ch == "得" and n_ch == "的") else n_ch)
                            for a_ch, n_ch in zip(asr_txt, new_txt)
                        ]
                        new_txt = "".join(restored_chars)

                if new_txt != asr_txt:
                    fusion_diffs.append(f"[{c_st:.2f}-{c_ed:.2f}s] {asr_txt} / {new_txt}")
                c_cp["text"] = new_txt
                fused_raw_cues.append(c_cp)

            # De-overlap boundary duplicates caused when an OCR card expanded cue[i] across cue[i+1] (e.g. `...做活动了啊` + `动了啊`)
            dedup_cues: list[dict[str, Any]] = []
            for cur_c in fused_raw_cues:
                cur_txt = str(cur_c.get("text") or "").strip(" ，,。！？!?；;")
                if not cur_txt:
                    continue
                if dedup_cues:
                    prev_c = dedup_cues[-1]
                    prev_txt = str(prev_c.get("text") or "").strip(" ，,。！？!?；;")
                    gap_d = float(cur_c.get("start") or 0.0) - float(prev_c.get("end") or 0.0)
                    if gap_d <= 0.25 and prev_txt:
                        if len(cur_txt) <= 6 and prev_txt.endswith(cur_txt):
                            prev_c["end"] = max(float(prev_c.get("end") or 0.0), float(cur_c.get("end") or 0.0))
                            continue
                        max_ov = min(5, len(prev_txt) - 1, len(cur_txt))
                        trimmed_ov = False
                        for ov_k in range(max_ov, 1, -1):
                            if prev_txt.endswith(cur_txt[:ov_k]):
                                cur_txt = cur_txt[ov_k:].strip(" ，,。！？!?；;")
                                trimmed_ov = True
                                break
                        if trimmed_ov and not cur_txt:
                            prev_c["end"] = max(float(prev_c.get("end") or 0.0), float(cur_c.get("end") or 0.0))
                            continue
                        cur_c["text"] = cur_txt
                dedup_cues.append(cur_c)
            fused_raw_cues = dedup_cues

            # Recover quiet off-screen interjections present on burned-in subtitles in acoustic gaps or cue boundaries (e.g. `为啥` / `为什么` / `9块9啊`)
            short_interj_re = re.compile(r"^(?:为什么|为啥|怎么了|怎么说|真的假的|真的吗|\d+块\d*[啊呀呢]?)$")
            existing_norms = [self._normalize_num_skeleton(str(c.get("text") or "")) for c in fused_raw_cues]
            inserted_gaps: list[dict[str, Any]] = []
            for osmp in ocr_samples:
                ot = str(osmp["text"]).strip()
                onorm = str(osmp["norm"])
                ots = float(osmp["ts"])
                if not short_interj_re.match(ot):
                    continue
                already_present = any(onorm and (onorm in en) for en in existing_norms)
                if already_present:
                    continue
                deep_inside_cue = any(
                    (float(c.get("start") or 0.0) + 0.38) < ots < (float(c.get("end") or 0.0) - 0.38)
                    for c in fused_raw_cues
                )
                if not deep_inside_cue:
                    for c in fused_raw_cues:
                        cs, ce = float(c.get("start") or 0.0), float(c.get("end") or 0.0)
                        if cs < ots <= ce and (ce - ots) <= 0.38 and (ots - cs) >= 0.35:
                            c["end"] = round(max(cs + 0.15, ots - 0.10), 3)
                        elif cs <= ots < ce and (ots - cs) <= 0.38 and (ce - ots) >= 0.35:
                            c["start"] = round(min(ce - 0.15, ots + 0.10), 3)
                    inserted_gaps.append({"start": round(max(0.0, ots - 0.09), 3), "end": round(min(clip_dur, ots + 0.09), 3), "text": ot})
                    existing_norms.append(onorm)
                    fusion_diffs.append(f"[{ots:.2f}s] 补回画外短句字幕：{ot}")
            if inserted_gaps:
                fused_raw_cues = sorted([*fused_raw_cues, *inserted_gaps], key=lambda x: float(x.get("start") or 0.0))

            # Filter X-Y trim-boundary cut-off syllable stub at the end of a trimmed clip (e.g. `14.64-15.02s 人家还行`)
            dropped_tail_stub = ""
            if len(fused_raw_cues) >= 2:
                last_c = fused_raw_cues[-1]
                prev_c = fused_raw_cues[-2]
                l_st = float(last_c.get("start") or 0.0)
                l_ed = float(last_c.get("end") or clip_dur)
                l_txt = re.sub(r"[\s，,。！？!?；;]+", "", str(last_c.get("text") or ""))
                p_norm = self._normalize_num_skeleton(str(prev_c.get("text") or ""))
                tail_ocrs = [s["norm"] for s in ocr_samples if float(s["ts"]) >= l_st - 0.05]
                tail_ocr_matches_last = any(
                    SequenceMatcher(None, self._normalize_num_skeleton(l_txt), tn).ratio() >= 0.55 for tn in tail_ocrs
                )
                tail_ocr_still_prev = bool(tail_ocrs) and all(
                    p_norm and SequenceMatcher(None, p_norm, tn).ratio() >= 0.65 for tn in tail_ocrs
                )
                is_dangling_stub = bool(
                    re.fullmatch(r"(?:人家还[行想是]?|而且还[是]?|另外还[有]?|关键还[是]?|甚至还|再送|还送)", l_txt)
                )
                if (
                    l_ed >= clip_dur - 0.24
                    and (l_ed - l_st) <= 0.72
                    and len(l_txt) <= 5
                    and (not tail_ocr_matches_last)
                    and (is_dangling_stub or (trim_meta.get("trimmed") and (l_ed - l_st) <= 0.45 and tail_ocr_still_prev))
                ):
                    dropped_tail_stub = f"[{l_st:.2f}-{l_ed:.2f}s] {l_txt}"
                    fused_raw_cues.pop()

            asr_cues = annotate_offscreen_partner_cues(fused_raw_cues)

            # Natural clause joiner: avoids fake mid-word commas (`拿铁都，拿出来` / `才，多少钱`) & formats Q&A punctuation cleanly
            script_parts: list[str] = []
            q_end_re = re.compile(r"(多少钱|多少|怎么|为什么|为啥|是不是|好不好|贵不贵|对不对|有没有|能不能|吗|呢)$")
            excl_end_re = re.compile(r"(退了吧|太划算了|太香了|绝了|赶紧退了)$")
            modal_end_chars = ("了", "吧", "呢", "吗", "啊", "呀", "哦", "呦", "哟", "哈", "钱", "少")
            cont_end_chars = ("都", "把", "将", "给", "才", "就", "在", "比", "跟", "和", "的")

            for idx_c, c_item in enumerate(asr_cues):
                t_seg = str(c_item.get("text") or "").strip()
                if not t_seg:
                    continue
                is_partner_seg = c_item.get("speaker") == "offscreen_partner" or t_seg.startswith("（画外搭腔：")
                if is_partner_seg:
                    if script_parts and script_parts[-1][-1] in "，,":
                        prev_body = script_parts[-1][:-1]
                        end_p = "？" if q_end_re.search(prev_body) else ("！" if excl_end_re.search(prev_body) else "，")
                        script_parts[-1] = prev_body + end_p
                    script_parts.append(t_seg)
                    continue

                bare_seg = t_seg.strip(" ，,。！？!?；;")
                if not bare_seg:
                    continue
                nxt_item = asr_cues[idx_c + 1] if (idx_c + 1) < len(asr_cues) else None
                is_last = nxt_item is None
                join_seamless = False
                if nxt_item is not None:
                    nxt_txt = str(nxt_item.get("text") or "").strip(" ，,。！？!?；;")
                    nxt_is_partner = nxt_item.get("speaker") == "offscreen_partner" or nxt_txt.startswith("（画外搭腔：")
                    gap_next = float(nxt_item.get("start") or 0.0) - float(c_item.get("end") or 0.0)
                    nxt_starts_clause = nxt_txt.startswith(
                        ("而且", "但是", "所以", "不过", "关键是", "关键它", "不仅", "哪怕", "即使", "就不像", "现在活动")
                    )
                    is_midword_split = (
                        gap_next <= 0.05
                        and (not nxt_starts_clause)
                        and (
                            bool(c_item.get("wrapped_cont"))
                            or bare_seg[-1] in "0123456789一二三四五六七八九十百千万两半几每各第准预顺随方特超真好太更最很非"
                            or (nxt_txt[:1] != "" and nxt_txt[:1] in "大小块个支盒罐包瓶片条双套本备度克斤元秒倍")
                        )
                    )
                    if (not nxt_is_partner) and (not bare_seg.endswith(modal_end_chars)) and (not q_end_re.search(bare_seg)) and (not excl_end_re.search(bare_seg)):
                        if is_midword_split:
                            join_seamless = True
                        elif (
                            gap_next <= 0.08
                            and (not nxt_starts_clause)
                            and (len(bare_seg) + len(nxt_txt) <= 24)
                            and (
                                bare_seg.endswith(cont_end_chars)
                                or (len(nxt_txt) <= 4 and nxt_txt.startswith(("才", "都", "就", "拿", "给")))
                            )
                        ):
                            join_seamless = True

                if join_seamless:
                    script_parts.append(bare_seg)
                elif q_end_re.search(bare_seg) and not bare_seg.endswith("还没完呢"):
                    script_parts.append(bare_seg + "？")
                elif excl_end_re.search(bare_seg):
                    script_parts.append(bare_seg + "！")
                elif is_last:
                    script_parts.append(bare_seg + "。")
                else:
                    script_parts.append(bare_seg + "，")

            asr_joined = "".join(script_parts).strip()
            asr_joined, post_extract_fixes = self._post_sanitize_proofread_text(asr_joined, ocr_lines)

            ocr_joined = "，".join(
                ln.strip(" ，,。！？!?；;")
                for ln in ocr_lines
                if ln.strip(" ，,。！？!?；;")
            )

            if len(re.sub(r"\s+", "", asr_joined)) >= 3:
                source_kind = "whisper_asr"
                chosen_segments = asr_cues
                raw_script = asr_joined
            elif len(re.sub(r"\s+", "", ocr_joined)) >= 2:
                source_kind = "ocr_subtitles"
                chosen_segments = ocr_cues
                raw_script = ocr_joined
            else:
                raise ValueError("该时间段未识别到人声口播或画面烧录字幕（可能为纯配乐镜头），可直接输入或点击「AI 改写产品文案」生成台词")

            if raw_script and raw_script[-1] not in "。！？!?）)":
                raw_script += "？" if (q_end_re.search(raw_script) and not raw_script.endswith("还没完呢")) else "。"

            result = {
                "ok": True,
                "video_path": str(orig_p),
                "clip_video_path": str(clip_p),
                "trimmed": bool(trim_meta.get("trimmed")),
                "trim_start_sec": eff_st,
                "trim_end_sec": eff_ed,
                "duration_sec": round(clip_dur, 2),
                "source": source_kind,
                "source_label": "Whisper 高精度语音 + 画面字幕融合校准" if source_kind == "whisper_asr" else "画面烧录字幕 OCR 提取",
                "original_script": raw_script,
                "segments": chosen_segments,
                "ocr_hints": ocr_lines[:24],
                "fusion_diffs": fusion_diffs,
                "char_count": len(re.sub(r"\s+", "", raw_script)),
            }
            try:
                atomic_json(cache_file, result)
            except Exception:
                pass
            self._append_copy_log(
                "EXTRACT_OK",
                f"提取成功 {orig_p.name} ({span_lbl}, {result['char_count']}字)",
                {
                    "hotwords": ref_hotwords,
                    "ocr_hints": ocr_lines[:24],
                    "fusion_diffs": fusion_diffs,
                    "dropped_tail_stub": dropped_tail_stub,
                    "post_fixes": post_extract_fixes,
                    "original_script": raw_script,
                },
            )
            if on_progress:
                on_progress({"progress": 100, "phase": f"已提取并校准原视频文案（共 {result['char_count']} 字）"})
            return result
        except Exception as exc:
            self._append_copy_log(
                "EXTRACT_ERROR",
                f"提取原视频文案失败：{exc}",
                {"ref_video_path": ref_video_path, "trim_start_sec": trim_start_sec, "trim_end_sec": trim_end_sec},
            )
            raise

    def ai_proofread_copy(
        self,
        *,
        script_text: str,
        ocr_hints: list[str] | None = None,
        ref_title: str = "",
        product_id: str = "",
        rewrite_profile_id: str = "",
    ) -> dict[str, Any]:
        """AI-proofread extracted video copy: fix ASR homophone typos, brand/proper-noun recognition errors
        (cross-referenced against sanitized `ocr_hints` & `ref_title`), price/unit common-sense anomalies,
        trim-boundary dangling stubs, broken punctuation, and ad-law compliance terms WITHOUT rewriting into a different product."""
        from difflib import SequenceMatcher

        raw_in = sanitize_natural_role_text(str(script_text or "")).strip()
        if not raw_in:
            raise ValueError("文本框内暂无文案，请先点击「1. 提取原视频文案」或输入台词后再点「AI 查错」")

        prof_id = str(rewrite_profile_id or "").strip()
        hints_clean: list[str] = []
        for x in (ocr_hints or []):
            cleaned_h = self._sanitize_ocr_subtitle_token(str(x))
            if cleaned_h and cleaned_h not in hints_clean:
                hints_clean.append(cleaned_h)
        title_clean = sanitize_natural_role_text(str(ref_title or "")).strip()
        hotwords = ""
        if product_id:
            try:
                prod = self._resolve_product(product_id)
                pname = str(prod.get("name") or "").strip()
                if pname and (pname in title_clean or pname in raw_in):
                    hotwords = str(prod.get("brand_hotwords") or "")
            except Exception:
                hotwords = ""

        model_used = ""
        corrected = ""
        changes: list[str] = []

        if self.model_hub is not None and hasattr(self.model_hub, "chat_complete"):
            try:
                from .providers import is_doubao_pool_profile

                prof_obj, _ = self.model_hub._resolve_profile("text", prof_id)
                cand_model_label = f"{prof_obj.get('name') or prof_obj.get('id')} ({prof_obj.get('model')})"
                is_dp_txt = is_doubao_pool_profile(prof_obj) and not str(prof_obj.get("base") or "").lower().startswith(("http://127.0.0.1:", "http://localhost:"))

                if is_dp_txt and len(raw_in) > 48:
                    # Remote Doubao Pool (`008.chat`) caps single replies at ~96 chars; proofread clause-by-clause in <=50-char chunks!
                    hint_short = "；".join(hints_clean[:12])[:260]
                    raw_clauses = [x for x in re.split(r"(?<=[。！？!?；;])", raw_in) if x.strip()]
                    dp_chunks: list[str] = []
                    cur_buf = ""
                    for rc in raw_clauses:
                        if len(cur_buf) + len(rc) <= 46:
                            cur_buf += rc
                        else:
                            if cur_buf:
                                dp_chunks.append(cur_buf)
                            cur_buf = rc
                    if cur_buf:
                        dp_chunks.append(cur_buf)
                    fixed_pieces: list[str] = []
                    for piece in dp_chunks:
                        p_out = _call_flex(
                            self.model_hub.chat_complete,
                            f"对照画面字幕[{hint_short}]与标题[{title_clean[:40]}]，仅修正下面这句语音识别同音错字与标点（严禁扩写或改换商品名，保留画外搭腔括号，直接输出修正后纯文本，不加引号和解释）：\n{piece}",
                            profile_id=prof_id,
                            temperature=0.1,
                        )
                        clean_p = sanitize_natural_role_text(str(p_out or "").splitlines()[0].strip().strip('"\'“”'))
                        fixed_pieces.append(clean_p if len(clean_p) >= max(2, int(len(piece) * 0.72)) else piece)
                    cand_joined = "".join(fixed_pieces).strip()
                    if len(cand_joined) >= int(len(raw_in) * 0.78):
                        corrected = cand_joined
                        model_used = cand_model_label
                else:
                    sys_prompt = (
                        "你是资深短视频语音转文字（ASR）校对与字幕精修主编。请对用户提取的原视频口播文案进行精准查错校准：\n"
                        "1. 最高优先级对照画面字幕（ocr_hints）与视频标题（ref_title）：凡语音识别出的同音字、品牌词、数字金额、量词单位与画面字幕冲突的，一律以 ocr_hints 中的画面烧录字幕为准（例如语音误识“5块9万/五块九啊”而画面字幕为“9块9啊”，必须修正为“9块9啊”；“声音拿铁” / “生椰拿铁”；“锐行卡配” / “瑞幸咖啡”；“24倍” / “24杯”）；\n"
                        "2. 价格常识与量词逻辑校验：检查日常商品金额和数量量词是否违背常识（例如买一杯咖啡绝不可能是“5块9万”，“万”是语气词“啊”的语音误识，须修正为“啊”；饮品杯数的“倍”须修正为“杯”）；\n"
                        "3. 截取尾部半截残句清理：若文案最末尾存在因 X-Y 秒视频裁剪被硬切断的无意义半截残词（例如前一句“关键这还没完呢”之后末尾突兀多出“，人家还行。”、“，人家还。”等与上下文断裂且不在 ocr_hints 里的残尾），直接删除该半截残尾；\n"
                        "4. 优化自然断句与中文标点（问句补问号，感叹句补感叹号，消除词中生硬误断逗号如“拿铁都，拿出来” / “拿铁都拿出来”、“才，多少钱” / “才多少钱”），去除口吃重复词（如“这个这个”）；\n"
                        "5. 若出现平台广告法极限违禁词（如最好、第一、顶级、100%根治），微调为安全合规表达；\n"
                        "6. 硬性红线：严禁跨品类改写或擅自更换原视频里提到的商品，必须100%忠实保留原视频原本的意思、人设语气与爆款钩子节奏；若输入文本中带有「（画外搭腔：…）」双人互动标记，必须原位保留「（画外搭腔：校准后短句）」标记格式，严禁删掉该标记！\n"
                        "7. 严格仅输出 JSON 对象：{\"corrected_script\": \"校准后的完整文案\", \"changes\": [\"原词 / 修正词\", \"断句标点优化\"]}"
                    )
                    usr_prompt = json.dumps(
                        {
                            "raw_extracted_script": raw_in,
                            "ref_title": title_clean,
                            "ocr_hints": hints_clean[:20],
                            "brand_hotwords": hotwords,
                        },
                        ensure_ascii=False,
                    )
                    raw_resp = _call_flex(
                        self.model_hub.chat_complete,
                        usr_prompt,
                        system=sys_prompt,
                        profile_id=prof_id,
                        temperature=0.12,
                    )
                    parsed = CloneStudio._extract_json_payload(raw_resp)
                    if isinstance(parsed, dict) and str(parsed.get("corrected_script") or "").strip():
                        cand_corr = sanitize_natural_role_text(str(parsed["corrected_script"]).strip())
                        # Guard against upstream truncation chopping off the tail of the script
                        if len(cand_corr) >= max(4, int(len(raw_in) * 0.78)):
                            corrected = cand_corr
                            if isinstance(parsed.get("changes"), list):
                                changes = [str(c).strip() for c in parsed["changes"] if str(c).strip()][:8]
                            model_used = cand_model_label
            except Exception as llm_exc:
                self._append_copy_log(
                    "PROOFREAD_LLM_ERR",
                    f"在线文字模型查错失败，回退本地校对引擎：{llm_exc}",
                    {"profile_id": prof_id, "raw_in": raw_in},
                )
                if prof_id:
                    raise
                corrected = ""

        # Deterministic local ASR homophone/stutter/punctuation/compliance fallback
        if not corrected:
            model_used = "本地智能同音词与合规校对引擎"
            work, pre_fixes = self._post_sanitize_proofread_text(raw_in, hints_clean)
            for pf in pre_fixes:
                if pf not in changes:
                    changes.append(pf)

            # 1) Remove ASR stutter bigrams
            for m_st in re.finditer(r"(这个|那个|就是|然后|我们|大家|其实|因为)\1+", work):
                dup_s = m_st.group(0)
                rep_s = m_st.group(1)
                if f"口吃去重：{dup_s} / {rep_s}" not in changes:
                    changes.append(f"口吃去重：{dup_s} / {rep_s}")
            work = re.sub(r"(这个|那个|就是|然后|我们|大家|其实|因为)\1+", r"\1", work)

            # 2) Clause-level & whole-hint substring alignment against `ocr_hints` and `#话题` tags (zero function-word n-gram slicing!)
            raw_parts = re.split(r"([，,。！？!?；;])(?![^（(]*[）)])", work)
            aligned_parts: list[str] = []
            for part_s in raw_parts:
                if not part_s or re.fullmatch(r"[，,。！？!?；;]", part_s) or "画外搭腔" in part_s:
                    aligned_parts.append(part_s)
                    continue
                norm_cl = self._normalize_num_skeleton(part_s)
                if len(norm_cl) < 3:
                    aligned_parts.append(part_s)
                    continue
                best_h = ""
                best_sim = 0.0
                for h_ln in hints_clean:
                    norm_h = self._normalize_num_skeleton(h_ln)
                    if not norm_h:
                        continue
                    lr = len(norm_h) / float(len(norm_cl))
                    sim = SequenceMatcher(None, norm_cl, norm_h).ratio()
                    if 0.78 <= lr <= 1.25 and sim >= 0.58 and sim > best_sim:
                        best_sim = sim
                        best_h = h_ln
                if best_h and best_h != part_s.strip():
                    note = f"画面字幕校准：{part_s.strip()} / {best_h}"
                    if note not in changes:
                        changes.append(note)
                    aligned_parts.append(best_h)
                    continue

                # Whole-hint / `#话题` sliding window patch (`len >= 4`, `sim >= 0.74`) for multi-card long clauses
                patched_cl = part_s
                whole_terms: list[str] = []
                for tag_m in re.findall(r"#([^\s#，,。！!？?]{3,10})", title_clean):
                    if tag_m not in whole_terms:
                        whole_terms.append(tag_m)
                for h_ln in hints_clean:
                    if 4 <= len(h_ln) <= 16 and h_ln not in whole_terms:
                        whole_terms.append(h_ln)
                for term in sorted(whole_terms, key=len, reverse=True):
                    k = len(term)
                    if k > len(patched_cl) or term in patched_cl:
                        continue
                    norm_t = self._normalize_num_skeleton(term)
                    best_pos = -1
                    best_w_sim = 0.0
                    for idx_pos in range(0, len(patched_cl) - k + 1):
                        cand_win = patched_cl[idx_pos : idx_pos + k]
                        if not re.search(r"[\u4e00-\u9fff]", cand_win) or re.search(r"[（()）：:，,。！？!?]", cand_win):
                            continue
                        w_sim = SequenceMatcher(None, self._normalize_num_skeleton(cand_win), norm_t).ratio()
                        if w_sim >= 0.74 and w_sim > best_w_sim:
                            best_w_sim = w_sim
                            best_pos = idx_pos
                    if best_pos >= 0:
                        old_win = patched_cl[best_pos : best_pos + k]
                        patched_cl = patched_cl[:best_pos] + term + patched_cl[best_pos + k :]
                        note = f"画面字幕校准：{old_win} / {term}"
                        if note not in changes:
                            changes.append(note)
                aligned_parts.append(patched_cl)
            work = "".join(aligned_parts)

            # 3) Normalize punctuation & interrogative endings (without splitting inside `（画外搭腔：...）` tags!)
            norm_p = re.sub(r"[\s\u3000]+", "，", work.strip())
            norm_p = re.sub(r"[，,]{2,}", "，", norm_p)
            norm_p = re.sub(r"[。\.]{2,}", "。", norm_p)
            clauses = [cl.strip() for cl in re.split(r"([，。！？；?,!;])(?![^（(]*[）)])", norm_p) if cl.strip()]
            rebuilt: list[str] = []
            i_c = 0
            while i_c < len(clauses):
                seg_t = clauses[i_c]
                punct = clauses[i_c + 1] if (i_c + 1 < len(clauses) and re.fullmatch(r"[，。！？；?,!;]", clauses[i_c + 1])) else ""
                if re.fullmatch(r"[，。！？；?,!;]", seg_t):
                    i_c += 1
                    continue
                is_q = bool(re.search(r"(多少钱|多少|怎么|为什么|是不是|好不好|有没有|能不能|吗|呢)$", seg_t)) and not seg_t.endswith("还没完呢")
                if is_q:
                    punct = "？"
                elif not punct:
                    punct = "。" if i_c >= len(clauses) - 2 else "，"
                else:
                    punct = {"?": "？", "!": "！", ",": "，", ";": "；"}.get(punct, punct)
                rebuilt.append(seg_t + punct)
                i_c += 2 if (i_c + 1 < len(clauses) and re.fullmatch(r"[，。！？；?,!;]", clauses[i_c + 1])) else 1
            work = "".join(rebuilt) or work
            if work != raw_in and not any("标点" in c for c in changes):
                changes.append("补全自然断句与中文标点")
            corrected = work

        # Deterministic post-guard on BOTH LLM & local fallback outputs (price common-sense + unit + trim tail stub)
        corrected, guard_fixes = self._post_sanitize_proofread_text(corrected, hints_clean)
        for gf in guard_fixes:
            if gf not in changes:
                changes.append(gf)

        # Final ad-law compliance pass on both LLM & local outputs
        safe_corrected, comp_hits = auto_sanitize_script(corrected)
        for h in comp_hits:
            note_h = f"广告法合规替换：{h}"
            if note_h not in changes:
                changes.append(note_h)
        if safe_corrected == raw_in:
            changes = []
        elif not changes:
            changes.append("优化口播断句与同音用词")

        res_payload = {
            "ok": True,
            "original_script": raw_in,
            "corrected_script": safe_corrected,
            "changed": safe_corrected != raw_in,
            "changes": changes,
            "changed_count": len(changes),
            "model_used": model_used,
        }
        self._append_copy_log(
            "PROOFREAD_OK",
            f"AI查错完成 ({model_used}, 修正 {len(changes)} 处)",
            {
                "raw_in": raw_in,
                "ocr_hints": hints_clean[:20],
                "corrected_script": safe_corrected,
                "changes": changes,
            },
        )
        return res_payload

    def ai_extract_product_details(
        self,
        *,
        product_id: str = "",
        vision_profile_id: str = "",
        rewrite_profile_id: str = "",
        preserve_user_name: bool = False,
    ) -> dict[str, Any]:
        """Recognize all uploaded product images (`主图` + `补充细节图` + `详情卖点图`) via RapidOCR + Multimodal Vision VLM + Text LLM,
        extracting structured `brand_and_name`, `package_form`, `selling_points`, `price_offer`, and `detail_summary`,
        and persisting them onto the active product so cross-product copywriting never hallucinates specs or freebies."""
        from .product_hub import _get_rapid_ocr

        prod = self._resolve_product(product_id)
        refs = [r for r in (prod.get("ref_images") or []) if isinstance(r, dict) and Path(str(r.get("path") or r.get("clean_path") or "")).is_file()]
        if not refs:
            raise ValueError("请先上传至少 1 张商品图片（主图 / 补充图 / 详情图），再点击「AI 提取商品详情」")

        ocr_engine = None
        try:
            ocr_engine = _get_rapid_ocr()
        except Exception:
            ocr_engine = None

        per_image_ocr: list[dict[str, Any]] = []
        all_ocr_tokens: list[str] = []
        img_paths_for_vlm: list[str] = []

        for r in refs[:8]:
            ip = str(Path(str(r.get("path") or r.get("clean_path"))).resolve())
            role_lbl = str(r.get("label") or r.get("img_role") or "商品图")
            img_paths_for_vlm.append(ip)
            lines_i: list[str] = []
            if ocr_engine is not None:
                try:
                    res_o, _ = ocr_engine(ip)
                    for row in (res_o or []):
                        txt, conf = str(row[1] or "").strip(), float(row[2] or 0.0)
                        if len(txt) >= 2 and conf >= 0.48:
                            clean_t = sanitize_natural_role_text(txt)
                            if clean_t and clean_t not in lines_i:
                                lines_i.append(clean_t)
                                if clean_t not in all_ocr_tokens:
                                    all_ocr_tokens.append(clean_t)
                except Exception:
                    pass
            per_image_ocr.append({"label": role_lbl, "img_role": str(r.get("img_role") or "hero"), "path": ip, "ocr_lines": lines_i[:32]})

        ocr_blob = " ｜ ".join(
            f"【{item['label']}】" + "；".join(item["ocr_lines"])
            for item in per_image_ocr
            if item["ocr_lines"]
        )

        vlm_visual_note = ""
        model_used = "RapidOCR + 本地结构化商品解析引擎"
        if self.model_hub is not None and hasattr(self.model_hub, "has_configured_vision_model") and self.model_hub.has_configured_vision_model(vision_profile_id):
            try:
                v_sys = (
                    "你是电商商品视觉解析专家。观察输入商品图，严格在75字内用 | 分隔输出1行客观要点（禁编造整箱或未出现的赠品）：\n"
                    "品牌与准确品名|真实包装形态与单件净含量|核心卖点|图面标注价格与无赠品说明"
                )
                vlm_visual_note = str(
                    self.model_hub.chat_complete(
                        f"OCR识别文字：{ocr_blob[:900] or '（图面无明显印刷文字，请完全按上传图片中的实物真实外观识别品类、材质与形态）'}",
                        system=v_sys,
                        image_paths=img_paths_for_vlm[:4],
                        profile_id=vision_profile_id,
                        temperature=0.1,
                    )
                    or ""
                ).strip()
                model_used = "多模态视觉识图 + OCR 融合解析"
            except Exception:
                vlm_visual_note = ""

        parsed_obj: dict[str, Any] | None = None
        if self.model_hub is not None and hasattr(self.model_hub, "chat_complete"):
            try:
                from .providers import is_doubao_pool_profile

                try:
                    prof_obj, _ = self.model_hub._resolve_profile("text", str(rewrite_profile_id or "").strip())
                    llm_lbl = f"{prof_obj.get('name') or prof_obj.get('id')} ({prof_obj.get('model')})"
                except Exception:
                    prof_obj = {}
                    llm_lbl = "在线文字模型"
                is_dp_det = is_doubao_pool_profile(prof_obj) and not str(prof_obj.get("base") or "").lower().startswith(("http://127.0.0.1:", "http://localhost:"))
                extra_imgs = img_paths_for_vlm[:4] if (not ocr_blob and not vlm_visual_note and img_paths_for_vlm) else None
                if is_dp_det:
                    dp_det_raw = str(
                        _call_flex(
                            self.model_hub.chat_complete,
                            f"根据商品OCR[{ocr_blob[:600] or '无印刷字，请看图识别实物外观品类'}]与视觉[{vlm_visual_note}]，严控82字内用|分隔输出4项（单件禁编造整箱或赠品）：\n"
                            "准确商品名称|包装与净含量|卖点1、卖点2、卖点3|真实价格(没送赠品须写无额外赠品)",
                            image_paths=extra_imgs,
                            profile_id=str(rewrite_profile_id or "").strip(),
                            temperature=0.1,
                        )
                        or ""
                    ).strip()
                    cand_dp_json = CloneStudio._extract_json_payload(dp_det_raw)
                    if isinstance(cand_dp_json, dict) and (cand_dp_json.get("detail_summary") or cand_dp_json.get("selling_points")):
                        parsed_obj = cand_dp_json
                        model_used = f"RapidOCR + {llm_lbl}" if not vlm_visual_note else f"多模态识图 + {llm_lbl}"
                    else:
                        cols_d = [c.strip() for c in dp_det_raw.splitlines()[0].replace("｜", "|").split("|") if c.strip()]
                        if len(cols_d) >= 3:
                            s_nm = cols_d[0][:28]
                            s_pk = cols_d[1][:36]
                            s_pts = [x.strip() for x in re.split(r"[、，,;；/]+", cols_d[2]) if x.strip()][:5]
                            s_pr = cols_d[3][:38] if len(cols_d) >= 4 else "点击小黄车享特惠价，无额外赠品"
                            parsed_obj = {
                                "suggested_name": s_nm,
                                "package_form": s_pk,
                                "selling_points": s_pts,
                                "pain_points": str(prod.get("pain_points") or "") if preserve_user_name else "",
                                "price_offer": s_pr,
                                "detail_summary": f"{s_nm}，{s_pk}。{'、'.join(s_pts)}。{s_pr}。",
                            }
                            model_used = f"RapidOCR + {llm_lbl}" if not vlm_visual_note else f"多模态识图 + {llm_lbl}"
                        elif len(dp_det_raw) >= 6:
                            lead_nm_dp = re.split(r"[，,。；;｜|（(\n]", dp_det_raw, maxsplit=1)[0].strip()[:24]
                            parsed_obj = {
                                "suggested_name": lead_nm_dp,
                                "package_form": "",
                                "selling_points": extract_selling_keywords(dp_det_raw)[:5],
                                "pain_points": "",
                                "price_offer": "",
                                "detail_summary": dp_det_raw,
                            }
                            model_used = f"RapidOCR + {llm_lbl}" if not vlm_visual_note else f"多模态识图 + {llm_lbl}"
                elif ocr_blob or vlm_visual_note or img_paths_for_vlm:
                    t_sys = (
                        "你是电商商品详情结构化提取专家。请根据商品主图/补充图/详情图的 OCR 识别文字与视觉观察结果，100%如实提取商品档案，供后续短视频跨品改写口播使用。\n"
                        "硬性红线：严格以图片实际出现的文字与画面为准！图片是单罐/单件就写单罐/单件，图片没写送杯子/送赠品就明确注明“无额外赠品”，绝对禁止脑补编造“一大箱”或任何未出现的赠品！\n"
                        "严格仅输出 JSON 对象：\n"
                        "{\n"
                        "  \"suggested_name\": \"品牌+核心商品名称（若图面无品牌则直接填准确商品名称，如：带橡皮头木质铅笔 / 纳米无痕透明双面胶）\",\n"
                        "  \"package_form\": \"真实物理形态与包装规格（如：单支装 / 3卷装 / 盒装及图面真实净含量或尺寸）\",\n"
                        "  \"selling_points\": [\"核心卖点1\", \"核心卖点2\", \"核心卖点3\", \"核心卖点4\"],\n"
                        "  \"pain_points\": \"对应的消费者日常使用痛点\",\n"
                        "  \"price_offer\": \"真实价格与到手机制（未标价则写左下角小黄车特惠入手，无虚构赠品）\",\n"
                        "  \"detail_summary\": \"一段精炼完整的商品详情总结（含准确商品名称、包装规格、3-4个核心卖点、真实价格机制）\"\n"
                        "}"
                    )
                    t_usr = json.dumps(
                        {
                            "image_count": len(refs),
                            "ocr_by_image": per_image_ocr,
                            "vision_observation": vlm_visual_note,
                        },
                        ensure_ascii=False,
                    )
                    raw_t = _call_flex(
                        self.model_hub.chat_complete,
                        t_usr,
                        system=t_sys,
                        image_paths=extra_imgs,
                        profile_id=str(rewrite_profile_id or "").strip(),
                        temperature=0.15,
                    )
                    cand_p = CloneStudio._extract_json_payload(raw_t)
                    if isinstance(cand_p, dict) and (cand_p.get("detail_summary") or cand_p.get("selling_points")):
                        parsed_obj = cand_p
                        model_used = f"RapidOCR + {llm_lbl}" if not vlm_visual_note else f"多模态识图 + {llm_lbl}"
            except Exception:
                parsed_obj = None

        # Deterministic OCR structural parser fallback
        if not parsed_obj:
            flat_txt = "；".join(all_ocr_tokens)
            m_weight = re.search(r"(?:净含量|规格)[:：\s]*(\d+(?:\.\d+)?\s*(?:g|kg|ml|L|克|千克|毫升|片|袋|罐|盒))", flat_txt, re.I)
            if not m_weight:
                m_weight = re.search(r"\b(\d{2,4}\s*(?:g|ml|克|毫升))\b", flat_txt, re.I)
            m_price = re.search(r"(?:到手价|活动价|特惠价|折后价|¥|￥)\s*(\d+(?:\.\d{1,2})?)", flat_txt)
            pkg_guess = f"实拍原装规格（{m_weight.group(1).strip()}）" if m_weight else "实拍单件原装规格（无虚构整箱或赠品）"
            price_guess = f"特惠到手价 ¥{m_price.group(1)}（按实图规格，不虚构未标注赠品）" if m_price else "点击左下角小黄车享专属活动价"
            pts_ocr = [
                ln for ln in all_ocr_tokens
                if 3 <= len(ln) <= 24
                and not re.fullmatch(r"[0-9A-Za-z¥￥./%+\-\s]+", ln)
                and not any(skip in ln for skip in ("到手价", "净含量"))
            ][:6]
            if not pts_ocr:
                pts_ocr = extract_selling_keywords(flat_txt)[:5] if flat_txt else ["实拍品质细节"]
            sug_name = (
                str(prod.get("name") or "").strip()
                if preserve_user_name
                else (pts_ocr[0][:18] if (all_ocr_tokens and pts_ocr) else "")
            )
            summary_str = (
                f"品名：{sug_name}｜规格形态：{pkg_guess}｜核心卖点：{'、'.join(pts_ocr[:4])}｜价格机制：{price_guess}"
                if sug_name
                else f"规格形态：{pkg_guess}｜核心卖点：{'、'.join(pts_ocr[:4])}｜价格机制：{price_guess}"
            )
            parsed_obj = {
                "suggested_name": sug_name,
                "package_form": pkg_guess,
                "selling_points": pts_ocr,
                "pain_points": (str(prod.get("pain_points") or "") if preserve_user_name else "日常选购普通款性价比低、品质难兼顾"),
                "price_offer": price_guess,
                "detail_summary": summary_str,
            }

        sug_name_clean = re.sub(r"^无品牌[·・\s]*", "", sanitize_natural_role_text(str(parsed_obj.get("suggested_name") or ""))).strip()
        if sug_name_clean in {"无品牌", "未标注", "未知", "无", "-"}:
            sug_name_clean = ""
        pkg_clean = sanitize_natural_role_text(str(parsed_obj.get("package_form") or "")).strip()
        raw_pts = parsed_obj.get("selling_points")
        pts_clean = (
            [sanitize_natural_role_text(str(x)).strip() for x in raw_pts if str(x).strip()][:6]
            if isinstance(raw_pts, list)
            else [x.strip() for x in re.split(r"[，,；;\n]+", str(raw_pts or "")) if x.strip()][:6]
        )
        pain_clean = sanitize_natural_role_text(str(parsed_obj.get("pain_points") or "")).strip()
        price_clean = sanitize_natural_role_text(str(parsed_obj.get("price_offer") or "")).strip()
        summary_clean = re.sub(r"^无品牌[·・\s]*", "", sanitize_natural_role_text(str(parsed_obj.get("detail_summary") or ""))).strip()
        if not summary_clean:
            summary_clean = f"规格：{pkg_clean}；核心卖点：{'、'.join(pts_clean)}" + (f"；价格：{price_clean}" if price_clean else "")
        if not sug_name_clean and summary_clean:
            lead_clause = re.split(r"[，,。；;｜|（(\n]", summary_clean, maxsplit=1)[0].strip()
            lead_clause = re.sub(r"^(?:品名|商品名称|名称|无品牌)[:：·\s]*", "", lead_clause).strip()
            if 2 <= len(lead_clause) <= 22 and not lead_clause.startswith(("规格", "核心卖点", "价格")):
                sug_name_clean = lead_clause

        cur_name = str(prod.get("name") or "").strip()
        patch_to_save: dict[str, Any] = {
            "detail_summary": summary_clean,
            "package_form": pkg_clean,
            "price_offer": price_clean,
        }
        if pts_clean:
            patch_to_save["selling_points"] = pts_clean
            hot_head = (cur_name if (preserve_user_name and cur_name) else sug_name_clean)[:12]
            patch_to_save["brand_hotwords"] = ",".join([x for x in [hot_head, *pts_clean[:3]] if x])[:80]
        if pain_clean:
            patch_to_save["pain_points"] = pain_clean
        if price_clean:
            patch_to_save["cta_offer"] = price_clean[:36]
        if not preserve_user_name:
            if sug_name_clean:
                patch_to_save["name"] = sug_name_clean
            elif cur_name and (cur_name not in summary_clean):
                patch_to_save["name"] = ""

        updated_prod = self.products.update_product(prod["id"], patch_to_save)
        return {
            "ok": True,
            "product_id": updated_prod["id"],
            "product": updated_prod,
            "suggested_name": sug_name_clean,
            "package_form": pkg_clean,
            "selling_points": updated_prod.get("selling_points") or pts_clean,
            "price_offer": price_clean,
            "detail_summary": summary_clean,
            "ocr_lines": all_ocr_tokens[:36],
            "image_count": len(refs),
            "model_used": model_used,
        }

    def _rewrite_full_script_1to1_isomorphic(
        self,
        source_script: str,
        *,
        prod: dict[str, Any],
        forbidden_old_terms: list[str],
        style_instruction: str = "",
        rewrite_profile_id: str = "",
    ) -> tuple[str, list[str]]:
        """Strict 1:1 Isomorphic Slot-Replacement Rewriter on a complete extracted reference transcript.
        Locks 90%+ of original sentence structure, spoken interjections, offscreen tags (`（画外搭腔：9块9啊！）`),
        rhetorical price hooks (`才多少钱？`), and cliffhanger endings (`关键这还没完呢。`), swapping ONLY the
        brand/product/SKU/quantity slots in-place."""
        src = _dedupe_repeated_clauses(sanitize_natural_role_text(source_script))
        if not src:
            return "", []

        slots = _derive_product_slot_tokens(prod)
        pname = slots["pname"]
        short_name = slots["short_name"]
        full_sku = slots["full_sku"]
        unit_spec = slots["unit_spec"] or "1件"
        detail_summary = str(prod.get("detail_summary") or "").strip()
        pts = [str(x).strip() for x in (prod.get("selling_points") or []) if str(x).strip()]

        # Ignore `style_instruction` when the user simply typed the product name itself into the hint box
        clean_hint = sanitize_natural_role_text(str(style_instruction or "").strip())
        if clean_hint in {pname, short_name, full_sku}:
            clean_hint = ""

        deterministic_1to1 = _scrub_competitor_and_old_terms(src, prod, forbidden_old_terms)
        deterministic_1to1, _ = auto_sanitize_script(_polish_chinese_spoken_punctuation(deterministic_1to1))

        rew_titles: list[str] = []
        if self.model_hub is not None and hasattr(self.model_hub, "chat_complete"):
            try:
                hint_clause = (
                    f"\n用户补充微调要求（仅在原句对应卖点/品名槽位微调，严禁扩写新句）：{clean_hint}"
                    if clean_hint
                    else ""
                )
                forbid_clause = (
                    f"\n必须替换清除的原片旧品牌/旧单品词：{', '.join(forbidden_old_terms)}"
                    if forbidden_old_terms
                    else ""
                )
                sys_p = (
                    "你是抖音爆款视频【1:1 原句同构换词】精修器。用户要求严格一比一改写，绝对禁止自由发挥大改或扩写！\n"
                    "【铁律（违反任意一条即为错误）】\n"
                    "1. 句式骨架 90%+ 原封不动锁死：原片有几句话就输出几句话！原片的口头禅、语气词、反问句、情绪转折必须逐字保留（例如“哎呦，你能退了，你赶紧退了！”、“人家居然把他家的…都拿出来做活动了啊”、“你看看现在到手这么…才多少钱？”、“关键这还没完呢。”必须100%保留原句型，一字不删、一句不加）！\n"
                    "2. 画外搭腔与悬念价格100%原样保留：凡是`（画外搭腔：9块9啊！）`、`（画外搭腔：为啥？）`等括号互动内容与里面的金额数字，必须一字不改原样保留！凡是`才多少钱？`等价格悬念反问句，绝对禁止在后面把商品价格（如29块9）答出来，也绝对禁止在结尾追加“赶紧点左下角小黄车”或详情页卖点清单！\n"
                    "3. 仅在原句槽位做 1:1 精准替换：\n"
                    f"   - 旧品牌+品类名槽位 / 替换为 `{pname}`（例：`昨天你买的瑞幸咖啡多少钱？` `昨天你买的{pname}多少钱？`）\n"
                    f"   - 旧品牌简称槽位 / 替换为 `{short_name}`（例：`这瑞幸可来大活动了` `这{short_name}可来大活动了`）\n"
                    f"   - 旧具体单品/口味/旧品类专属特征槽位 / 替换为 `{full_sku}`（若跨大类如手套换烤地瓜，则仅将原句中的旧品名词与旧品类专属特征词原位替换为等长的新品词，其余句式骨架100%不动！）\n"
                    f"   - 旧数量规格槽位（如`24杯`、`一大箱`） / 替换为目标品真实单件规格 `{unit_spec}`（例：`到手这么24杯才多少钱？` `到手这么{unit_spec}才多少钱？`）\n"
                    "4. 标准范例：\n"
                    "   原片文案：昨天你买的瑞幸咖啡多少钱？（画外搭腔：9块9啊！）哎呦，你能退了，你赶紧退了！（画外搭腔：为啥？）这瑞幸可来大活动了，人家居然把他家的生椰拿铁都拿出来做活动了啊，你看看现在到手这么24杯才多少钱？关键这还没完呢。\n"
                    f"   正确 1:1 改写：昨天你买的{pname}多少钱？（画外搭腔：9块9啊！）哎呦，你能退了，你赶紧退了！（画外搭腔：为啥？）这{short_name}可来大活动了，人家居然把他家的{full_sku}都拿出来做活动了啊，你看看现在到手这么{unit_spec}才多少钱？关键这还没完呢。\n"
                    "5. 严禁广告法极限词（如第一/最好/顶级），严禁出现`！，`、`！。`双标点。仅输出 JSON 对象：\n"
                    "{\"rewritten_script\": \"1:1原句换词后的完整文案\", \"rewritten_titles\": [\"顶部标题1\", \"顶部标题2\", \"顶部标题3\"]}"
                    + forbid_clause
                    + hint_clause
                )
                usr_p = json.dumps(
                    {
                        "source_script": src,
                        "target_product": {
                            "name": pname,
                            "short_name": short_name,
                            "full_sku_name": full_sku,
                            "real_unit_spec": unit_spec,
                            "detail_summary": detail_summary[:260],
                            "selling_points": pts[:4],
                        },
                        "forbidden_old_terms": forbidden_old_terms,
                        "custom_focus": clean_hint,
                    },
                    ensure_ascii=False,
                )
                raw_out = _call_flex(
                    self.model_hub.chat_complete,
                    usr_p,
                    system=sys_p,
                    profile_id=str(rewrite_profile_id or "").strip(),
                    temperature=0.1,
                )
                parsed = CloneStudio._extract_json_payload(raw_out)
                cand_txt = ""
                if isinstance(parsed, dict):
                    cand_txt = str(parsed.get("rewritten_script") or parsed.get("full_script") or "").strip()
                    if not cand_txt and isinstance(parsed.get("rewritten_cross_shots"), list):
                        cand_txt = _join_and_polish_spoken_script(
                            [str(x.get("spoken_line") or "") for x in parsed["rewritten_cross_shots"] if isinstance(x, dict)]
                        )
                    if isinstance(parsed.get("rewritten_titles"), list):
                        rew_titles = [
                            sanitize_natural_role_text(str(t).strip())[:18]
                            for t in parsed["rewritten_titles"][:3]
                            if str(t).strip()
                        ]
                elif isinstance(parsed, list):
                    cand_txt = _join_and_polish_spoken_script(
                        [str(x.get("spoken_line") or "") for x in parsed if isinstance(x, dict)]
                    )
                elif isinstance(raw_out, str) and not raw_out.lstrip().startswith(("{", "[")):
                    cand_txt = raw_out.strip()

                if cand_txt:
                    cand_clean = _scrub_competitor_and_old_terms(cand_txt, prod, forbidden_old_terms)
                    cand_clean, _ = auto_sanitize_script(_polish_chinese_spoken_punctuation(cand_clean))
                    # Anti-over-rewrite & anti-truncation length/structure guardrail:
                    # reject bloated >1.26x expansions, <0.84x mid-sentence truncations, or dropped offscreen tags
                    max_allowed_len = max(len(src) + 22, int(round(len(src) * 1.26)))
                    min_allowed_len = max(8, int(round(len(src) * 0.84)))
                    src_offscreen_cnt = src.count("画外搭腔")
                    cand_offscreen_cnt = cand_clean.count("画外搭腔")
                    src_has_cliff = "这还没完" in src
                    cand_has_cliff = "这还没完" in cand_clean
                    not_truncated_tail = (not src[-1:] in "。！？!?") or (cand_clean[-1:] in "。！？!?）”")
                    if (
                        min_allowed_len <= len(cand_clean) <= max_allowed_len
                        and cand_offscreen_cnt >= src_offscreen_cnt
                        and (not src_has_cliff or cand_has_cliff)
                        and not_truncated_tail
                    ):
                        return cand_clean, rew_titles
            except Exception as iso_exc:
                self._append_copy_log(
                    "REWRITE_1TO1_FALLBACK",
                    f"1:1 原句换词调用异常，启用本地精准槽位替换：{iso_exc}",
                    {"product": pname, "profile_id": rewrite_profile_id},
                )

        return deterministic_1to1, rew_titles

    def ai_rewrite_product_copy(
        self,
        *,
        run_id: str = "",
        product_id: str = "",
        ref_video_path: str = "",
        ref_title: str = "",
        rewrite_profile_id: str = "",
        style_instruction: str = "",
        source_script: str = "",
        trim_start_sec: float = 0.0,
        trim_end_sec: float | None = None,
    ) -> dict[str, Any]:
        """One-click AI Cross-Product Copywriting & Action Rewriter (e.g. `加热手套 -> 烟薯25号烤地瓜`).
        Calls DeepSeek / Qwen / Doubao / configured text LLM to rewrite spoken lines, physical actions,
        and 3-line top titles for the active product, updating `run_id` in-place when present."""
        prod = self._resolve_product(product_id)
        pname = str(prod.get("name") or "目标好物").strip()
        prof_id = str(rewrite_profile_id or "").strip()

        model_used = "智能跨品文案引擎（离线模板兜底）"
        if self.model_hub is not None:
            try:
                prof_obj, _ = self.model_hub._resolve_profile("text", prof_id)
                model_used = f"{prof_obj.get('name') or prof_obj.get('id')} ({prof_obj.get('model')})"
            except Exception:
                if prof_id:
                    raise

        rid = str(run_id or "").strip()
        run_obj: dict[str, Any] | None = None
        if rid:
            try:
                run_obj = self.get_run(rid)
            except Exception:
                run_obj = None

        clean_source_script = sanitize_natural_role_text(str(source_script or "")).strip()
        eff_ref_title = str(ref_title or "").strip()
        if not eff_ref_title and ref_video_path:
            eff_ref_title = Path(str(ref_video_path)).stem

        if run_obj is not None and isinstance(run_obj.get("shots"), list) and run_obj["shots"]:
            base_shots = copy.deepcopy(run_obj["shots"])
            if not clean_source_script:
                raw_from_run = [
                    sanitize_natural_role_text(str(s.get("raw_ref_spoken") or s.get("spoken_line") or "")).strip()
                    for s in base_shots
                ]
                raw_from_run = [x for x in raw_from_run if x]
                if raw_from_run:
                    clean_source_script = _join_and_polish_spoken_script(raw_from_run)
        elif ref_video_path and Path(str(ref_video_path)).is_file():
            trim_meta = self.prepare_trimmed_reference(
                ref_video_path,
                trim_start_sec=trim_start_sec,
                trim_end_sec=trim_end_sec,
            )
            clip_vp = Path(str(trim_meta["video_path"]))
            # Fast path when `clean_source_script` is already extracted on Stage 1: use <0.3s `detect_scene_cuts` without re-running Whisper ASR!
            if clean_source_script:
                clip_dur_rw = max(2.0, float(trim_meta.get("duration_sec") or probe_media(clip_vp).get("duration") or 15.0))
                try:
                    raw_cuts = detect_scene_cuts(clip_vp, mad_threshold=24.0, min_shot_sec=1.1)
                except Exception:
                    raw_cuts = []
                if not raw_cuts:
                    r_c = clip_dur_rw / 15.0
                    raw_cuts = [(0.0, round(3.4 * r_c, 2)), (round(3.4 * r_c, 2), round(7.2 * r_c, 2)), (round(7.2 * r_c, 2), round(11.2 * r_c, 2)), (round(11.2 * r_c, 2), round(clip_dur_rw, 2))]
                base_shots = []
                n_c = len(raw_cuts)
                for c_i, (cst, ced) in enumerate(raw_cuts):
                    sl_c = "hook" if c_i == 0 else ("cta" if c_i == n_c - 1 else ("solution" if c_i % 2 == 1 else "proof"))
                    base_shots.append({
                        "index": c_i + 1,
                        "start_sec": round(float(cst), 2),
                        "end_sec": round(float(ced), 2),
                        "duration_sec": round(max(0.8, float(ced) - float(cst)), 2),
                        "slot": sl_c,
                        "shot_camera": "中近景实拍" if c_i in (0, n_c - 1) else "近景特写",
                        "spoken_line": "",
                    })
            else:
                bd = self.clone_studio.analyze_reference_video(video_path=str(clip_vp), product_id=prod["id"])
                base_shots = copy.deepcopy(bd.get("shots") or [])
        else:
            span_fb = 15.0
            try:
                if trim_end_sec is not None and float(trim_end_sec) > float(trim_start_sec or 0.0) + 0.5:
                    span_fb = max(2.0, float(trim_end_sec) - max(0.0, float(trim_start_sec or 0.0)))
            except (TypeError, ValueError):
                span_fb = 15.0
            r = span_fb / 15.0
            base_shots = [
                {"index": 1, "start_sec": 0.0, "end_sec": round(3.0 * r, 2), "duration_sec": round(3.0 * r, 2), "slot": "hook", "shot_camera": "中近景实拍", "spoken_line": ""},
                {"index": 2, "start_sec": round(3.0 * r, 2), "end_sec": round(7.0 * r, 2), "duration_sec": round(4.0 * r, 2), "slot": "solution", "shot_camera": "近景特写", "spoken_line": ""},
                {"index": 3, "start_sec": round(7.0 * r, 2), "end_sec": round(11.2 * r, 2), "duration_sec": round(4.2 * r, 2), "slot": "proof", "shot_camera": "微距实测", "spoken_line": ""},
                {"index": 4, "start_sec": round(11.2 * r, 2), "end_sec": round(15.0 * r, 2), "duration_sec": round(3.8 * r, 2), "slot": "cta", "shot_camera": "半身中景", "spoken_line": ""},
            ]

        if clean_source_script and base_shots:
            src_lines = self._split_script_proportionally(
                clean_source_script,
                [max(0.5, float(s.get("duration_sec") or 2.5)) for s in base_shots],
            )
            for idx_s, sh_s in enumerate(base_shots):
                if idx_s < len(src_lines) and src_lines[idx_s]:
                    sh_s["spoken_line"] = src_lines[idx_s]

        forbidden_for_rw = _extract_forbidden_old_brand_terms(clean_source_script, eff_ref_title, prod)
        direct_1to1_script = ""
        direct_1to1_titles: list[str] = []
        if clean_source_script:
            direct_1to1_script, direct_1to1_titles = self._rewrite_full_script_1to1_isomorphic(
                clean_source_script,
                prod=prod,
                forbidden_old_terms=forbidden_for_rw,
                style_instruction=style_instruction,
                rewrite_profile_id=prof_id,
            )

        if direct_1to1_script:
            rewritten = self.rewrite_cross_product_shots(
                base_shots,
                prod,
                script_strategy="cross_product_rewrite",
                custom_script=direct_1to1_script,
                rewrite_profile_id=prof_id,
                style_instruction=style_instruction.strip(),
                ref_title=eff_ref_title,
                source_script_full=clean_source_script,
            )
            full_script = direct_1to1_script
        else:
            rewritten = self.rewrite_cross_product_shots(
                base_shots,
                prod,
                script_strategy="cross_product_rewrite",
                rewrite_profile_id=prof_id,
                style_instruction=style_instruction.strip(),
                ref_title=eff_ref_title,
                source_script_full=clean_source_script,
            )
            full_script = _join_and_polish_spoken_script(
                [str(s.get("spoken_line") or "") for s in rewritten if str(s.get("spoken_line") or "").strip()],
                prod=prod,
            )

        pts = [str(x).strip() for x in (prod.get("selling_points") or []) if str(x).strip()]
        rew_titles: list[str] = list(direct_1to1_titles)
        for s_it in rewritten:
            t_cand = s_it.pop("_rewritten_titles", None)
            if isinstance(t_cand, list) and t_cand and not rew_titles:
                rew_titles = t_cand
        if not rew_titles:
            short_pt = (pts[0][:12] if pts else "真材实料口碑好物")
            rew_titles = [
                f"别再盲目乱买踩坑了",
                f"{short_pt}",
                f"《{pname[:10]}》",
            ]

        if run_obj is not None:
            cur_shots = list(run_obj.get("shots") or [])
            registry = run_obj.get("asset_registry") or {"max_image_index": 2}
            for idx, cur_s in enumerate(cur_shots):
                if idx < len(rewritten):
                    cur_s["spoken_line"] = rewritten[idx]["spoken_line"]
                    cur_s["action"] = rewritten[idx]["action"]
                    cur_s["char_count"] = rewritten[idx].get("char_count", len(rewritten[idx]["spoken_line"]))
                    cur_s["keywords"] = rewritten[idx].get("keywords", [])
                    cur_s["prompt_override"] = ""
                    combined_ui, mention_bundle = self._compose_shot_prompt(
                        shot=cur_s,
                        prod=prod,
                        clone_submode=str(run_obj.get("clone_submode") or "object_swap"),
                        registry=registry,
                        mention_prompt=str(run_obj.get("mention_prompt") or ""),
                    )
                    cur_s["combined_prompt"] = combined_ui
                    cur_s["mention_tokens"] = mention_bundle
            run_obj["product_id"] = prod["id"]
            run_obj["product_name"] = prod["name"]
            run_obj["script_strategy"] = "cross_product_rewrite"
            run_obj["rewritten_titles"] = rew_titles
            run_obj["shots"] = cur_shots
            self._save_run(run_obj)
            out_shots = cur_shots
        else:
            out_shots = rewritten

        self._append_copy_log(
            "REWRITE_OK",
            f"跨品改写完成 -> 「{pname}」 ({model_used})",
            {
                "product_id": prod["id"],
                "product_name": pname,
                "source_script": clean_source_script,
                "full_script": full_script,
            },
        )
        return {
            "ok": True,
            "run_id": rid,
            "product_id": prod["id"],
            "product_name": pname,
            "model_used": model_used,
            "full_script": full_script,
            "rewritten_titles": rew_titles,
            "shots": out_shots,
        }

    @staticmethod
    def _deterministic_cross_product_line(
        *,
        slot: str,
        shot_idx: int,
        total_shots: int,
        pname: str,
        pt: str,
        pt_next: str,
        pain_text: str,
        cta_offer: str,
    ) -> str:
        short_pain = re.split(r"[，,。；;]", pain_text)[0][:18] or "普通款式容易踩坑"
        is_edible = any(k in f"{pname} {pt} {pt_next}" for k in ("咖啡", "蓝山", "拿铁", "美式", "冻干", "茶", "奶", "饮", "薯", "地瓜", "零食", "果", "肉", "糕"))
        if slot == "hook":
            return f"平时遇到{short_pain}先别划走，看看这款{pname}"
        if slot == "pain":
            return f"以前随便买的普通款，{short_pain}真的太不划算了"
        if slot == "doubt":
            return f"很多人好奇它凭什么回购率这么高？直接看{pt}真实表现" if is_edible else f"很多人好奇它凭什么口碑这么稳？直接上手看{pt}细节"
        if slot == "solution":
            if shot_idx % 2 == 1 and pt_next != pt:
                return f"而且它还做到了{pt_next}，入口醇正让人一喝就爱上" if is_edible else f"而且它还兼顾了{pt_next}，日常上手一秒就能感觉到省心"
            return f"你看这款{pname}主打{pt}，香气浓郁口感特别纯正" if is_edible else f"你看这款{pname}专门做了{pt}，上手体验特别顺滑"
        if slot == "proof":
            return f"现场冲泡实测{pt}，真材实料风味醇厚，每天喝一杯超满足" if is_edible else f"现场实测{pt}，做工扎实耐造，每天高频用也稳稳当当"
        if shot_idx == total_shots - 1 or slot == "cta":
            return f"真心推荐囤上这款{pname}，{cta_offer}"
        return f"这款{pname}把{pt}做到了位，日常享用格外省心" if is_edible else f"这款{pname}把{pt}做到了位，日常用起来格外顺手"

    @staticmethod
    def _split_script_proportionally(script: str, durations: list[float]) -> list[str]:
        n = len(durations)
        if n <= 0:
            return []
        clean = re.sub(r"\s+", " ", str(script or "")).strip()
        if not clean:
            return [""] * n
        if n == 1:
            return [clean]

        # Split at sentence/clause boundaries OUTSIDE `（...）` while preserving each clause's original punctuation (`？`/`！`/`。`/`，`)
        raw_parts = re.split(r"([。！？!?；;，,、\r\n]+)(?![^（(]*[）)])", clean)
        clauses: list[str] = []
        i = 0
        while i < len(raw_parts):
            body = raw_parts[i].strip()
            punc = ""
            if i + 1 < len(raw_parts) and re.fullmatch(r"[。！？!?；;，,、\r\n]+", raw_parts[i + 1]):
                punc = raw_parts[i + 1].strip()
                i += 2
            else:
                i += 1
            if not body:
                continue
            punc = punc[:1] if punc else ""
            seg = f"{body}{punc}"
            # Merge ultra-short 1..3 char exclamatory lead-ins (e.g. `哎呦，`) onto the next clause when possible
            if clauses and len(re.sub(r"[^\u4e00-\u9fff0-9A-Za-z]", "", clauses[-1])) <= 2 and "（" not in clauses[-1]:
                clauses[-1] = clauses[-1] + seg
            else:
                clauses.append(seg)

        # Subdivide long clauses if fewer clauses than shots (never cut inside `（...）` tags)
        while len(clauses) < n:
            splittable = [idx_c for idx_c, t in enumerate(clauses) if len(t) >= 5 and "（" not in t and "(" not in t]
            if not splittable:
                clauses.append(clauses[-1] if clauses else clean)
                break
            longest_i = max(splittable, key=lambda idx_c: len(clauses[idx_c]))
            txt = clauses[longest_i]
            mid = len(txt) // 2
            clauses = clauses[:longest_i] + [txt[:mid], txt[mid:]] + clauses[longest_i + 1 :]

        def _join_clause_group(grp_items: list[str]) -> str:
            if not grp_items:
                return ""
            acc_s = ""
            for item_s in grp_items:
                it = item_s.strip()
                if not it:
                    continue
                if not acc_s:
                    acc_s = it
                elif acc_s[-1] in "。！？!?；;，,、）)":
                    acc_s += it
                else:
                    acc_s += "，" + it
            return acc_s.strip(" ，,、")

        total_dur = max(0.1, sum(max(0.2, d) for d in durations))
        total_chars = max(1, sum(len(c) for c in clauses))
        out: list[str] = []
        cursor = 0

        for idx, dur in enumerate(durations):
            slots_left = n - idx
            if slots_left <= 1:
                out.append(_join_clause_group(clauses[cursor:]))
                break
            target_c = max(1.0, total_chars * (max(0.2, dur) / total_dur))
            picked: list[str] = []
            acc = 0
            while cursor < len(clauses) and (len(clauses) - cursor) > (slots_left - 1):
                nxt_txt = clauses[cursor]
                nxt_len = len(nxt_txt)
                # Keep `（画外搭腔：...）` response attached to its immediately preceding question if budget roughly permits
                is_partner_reply = nxt_txt.startswith(("（画外", "(画外")) and bool(picked) and picked[-1].endswith(("？", "?"))
                if picked and not is_partner_reply and (acc + nxt_len - target_c) > (target_c - acc) and acc >= 3:
                    break
                picked.append(nxt_txt)
                acc += nxt_len
                cursor += 1
            if not picked and cursor < len(clauses):
                picked.append(clauses[cursor])
                cursor += 1
            out.append(_join_clause_group(picked))
        while len(out) < n:
            out.append((clauses[-1] if clauses else clean[:8]).strip(" ，,、"))
        return out[:n]

    @classmethod
    def _tokenize_spoken_clauses_preserving_tags(cls, text: str) -> list[str]:
        clean = re.sub(r"\s+", " ", str(text or "")).strip()
        if not clean:
            return []
        raw_parts = re.split(r"([。！？!?；;，,、\r\n]+)(?![^（(]*[）)])", clean)
        clauses: list[str] = []
        i = 0
        while i < len(raw_parts):
            body = raw_parts[i].strip()
            punc = ""
            if i + 1 < len(raw_parts) and re.fullmatch(r"[。！？!?；;，,、\r\n]+", raw_parts[i + 1]):
                punc = raw_parts[i + 1].strip()[:1]
                i += 2
            else:
                i += 1
            if not body:
                continue
            seg = f"{body}{punc}"
            if clauses and len(re.sub(r"[^\u4e00-\u9fff0-9A-Za-z]", "", clauses[-1])) <= 2 and "（" not in clauses[-1]:
                clauses[-1] = clauses[-1] + seg
            else:
                clauses.append(seg)
        return clauses

    @classmethod
    def _allocate_script_to_shot_slots_1to1(cls, script: str, shots: list[dict[str, Any]]) -> list[str]:
        """Popost `template/slots.ts` 1-Shot-1-Slot Isomorphic Clause Allocator:
        When reference shots carry original `raw_ref_spoken` lines, map rewritten clauses 1-to-1 onto the EXACT
        clause slots of each shot (preserving silent shots and cut-point punchlines even when product SKU names are longer!),
        falling back to duration-proportional splitting only when original per-shot lines are absent."""
        n = len(shots)
        if n <= 0:
            return []
        clean = re.sub(r"\s+", " ", str(script or "")).strip()
        if not clean:
            return [""] * n
        if n == 1:
            return [clean]

        ref_counts = [
            len(cls._tokenize_spoken_clauses_preserving_tags(str(s.get("raw_ref_spoken") or s.get("orig_spoken_line") or "")))
            for s in shots
        ]
        non_empty_ref_shots = sum(1 for c in ref_counts if c > 0)
        total_ref_clauses = sum(ref_counts)
        new_clauses = cls._tokenize_spoken_clauses_preserving_tags(clean)

        if non_empty_ref_shots >= 2 and total_ref_clauses >= 2 and new_clauses and abs(len(new_clauses) - total_ref_clauses) <= max(2, total_ref_clauses // 3):
            def _join_grp(items: list[str]) -> str:
                acc = ""
                for it_raw in items:
                    it = it_raw.strip()
                    if not it:
                        continue
                    if not acc:
                        acc = it
                    elif acc[-1] in "。！？!?；;，,、）)":
                        acc += it
                    else:
                        acc += "，" + it
                return acc.strip(" ，,、")

            if len(new_clauses) == total_ref_clauses:
                out_exact: list[str] = []
                cur = 0
                for cnt in ref_counts:
                    if cnt <= 0:
                        out_exact.append("")
                    else:
                        out_exact.append(_join_grp(new_clauses[cur : cur + cnt]))
                        cur += cnt
                return out_exact

            # Clause count shifted by ±1..2: distribute strictly among non-silent reference shots by original clause weight
            out_weighted: list[str] = []
            cur = 0
            rem_ref = total_ref_clauses
            non_zero_left = non_empty_ref_shots
            for cnt in ref_counts:
                if cnt <= 0:
                    out_weighted.append("")
                    continue
                rem_new = len(new_clauses) - cur
                if non_zero_left <= 1:
                    take_n = max(0, rem_new)
                else:
                    take_n = max(1, min(rem_new - (non_zero_left - 1), int(round(rem_new * (cnt / max(1, rem_ref))))))
                out_weighted.append(_join_grp(new_clauses[cur : cur + take_n]))
                cur += take_n
                rem_ref = max(0, rem_ref - cnt)
                non_zero_left -= 1
            return out_weighted

        return cls._split_script_proportionally(clean, [float(s.get("duration_sec") or 2.5) for s in shots])

    # ==================== 6. Shot Table Builder & Asset Registry ====================
    @staticmethod
    def _extract_product_image_paths(prod: dict[str, Any], explicit_images: list[str] | None = None) -> list[str]:
        """Return clean visual product appearance references (`主图` + `补充细节图`),
        excluding heavy-text `detail_spec` (`详情卖点图`) posters whenever clean product photos exist!"""
        out: list[str] = []
        if explicit_images:
            for rp in explicit_images:
                p = Path(str(rp or "").strip())
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                    resolved = str(p.resolve())
                    if resolved not in out:
                        out.append(resolved)
            if out:
                return out

        visual_cands: list[str] = []
        detail_only_cands: list[str] = []
        for key in ("clean_images", "ref_images"):
            for item in prod.get(key) or []:
                is_detail_poster = isinstance(item, dict) and str(item.get("img_role") or "").lower() == "detail_spec"
                cands = [item.get("path"), item.get("clean_path")] if isinstance(item, dict) else [item]
                for c in cands:
                    if not c:
                        continue
                    cp = Path(str(c).strip())
                    if cp.is_file() and cp.suffix.lower() in IMAGE_EXTS:
                        resolved = str(cp.resolve())
                        if is_detail_poster:
                            if resolved not in detail_only_cands:
                                detail_only_cands.append(resolved)
                        else:
                            if resolved not in visual_cands:
                                visual_cands.append(resolved)
                        break
        return visual_cands if visual_cands else detail_only_cands

    @staticmethod
    def _build_technique_tags(shot: dict[str, Any], idx: int) -> dict[str, str]:
        cam_raw = str(shot.get("shot_camera") or "")
        slot = str(shot.get("slot") or "solution")

        if any(k in cam_raw for k in ("微距", "特写")) or slot in {"solution", "proof"}:
            shot_size = "微距特写" if slot == "solution" else "近景实测特写"
        elif "中景" in cam_raw:
            shot_size = "中近景半身"
        else:
            shot_size = "近景主讲" if slot in {"hook", "cta"} else "中近景平视"

        if "推" in cam_raw or slot == "hook":
            movement = "快速推镜聚焦" if slot == "hook" else "缓慢推镜特写"
        elif "俯" in cam_raw:
            movement = "桌面俯拍平滑跟镜"
        elif slot == "proof":
            movement = "手持稳定实测跟拍"
        else:
            movement = ("微幅环绕运镜", "固定稳拍切镜", "平视柔和跟镜")[idx % 3]

        lighting_map = {
            "hook": "高通透主光眼神光",
            "pain": "真实自然环境光",
            "doubt": "双侧立体对比柔光",
            "solution": "柔光箱微距高光质感",
            "proof": "无滤镜清晰日光实拍",
            "cta": "暖白柔和种草顶侧光",
        }
        sfx_map = {
            "hook": "清脆破冰嗖声切入",
            "pain": "低频轻微顿挫提示音",
            "doubt": "节奏鼓点转折音",
            "solution": "微距细节操作ASMR拟音",
            "proof": "实测达成清脆确认音",
            "cta": "小黄车弹出叮咚音效",
        }
        return {
            "shot_size": shot_size,
            "camera_movement": movement,
            "lighting": lighting_map.get(slot, "自然柔和立体布光"),
            "sfx_hint": sfx_map.get(slot, "轻快带货切镜拟音"),
        }

    def _build_asset_registry(
        self,
        *,
        video_path: Path,
        prod: dict[str, Any],
        person_image: str,
        product_images: list[str],
        scene_image: str,
        persona_preset_id: str = "mom_warm",
        clone_submode: str = "object_swap",
    ) -> dict[str, Any]:
        """Build `@视频1`, `@图片1` (person image or keep-original-actor anchor), `@图片2..` (product images), `@图片K` (scene)."""
        persona_meta = PERSONA_PRESETS.get(persona_preset_id) or PERSONA_PRESETS["mom_warm"]
        person_p = Path(person_image).resolve() if (person_image and Path(person_image).is_file()) else None
        scene_p = Path(scene_image).resolve() if (scene_image and Path(scene_image).is_file()) else None
        keep_orig_actor = (person_p is None) and (str(clone_submode or "").strip() in {"cross_product", "cross_category", "object_swap"})
        eff_persona_prompt = "" if keep_orig_actor else persona_meta["prompt"]

        items: list[dict[str, Any]] = [
            {
                "id": "video_1",
                "tag": "@视频1",
                "canonical": "<<<video_1>>>",
                "role": "video",
                "label": f"参考原片 · {video_path.name[:24]}",
                "path": str(video_path),
                "has_file": True,
            }
        ]

        # `@图片1`: Person reference image if provided, keep-original-actor anchor in product-swap mode, or persona preset
        if person_p is not None:
            items.append({
                "id": "image_1",
                "image_index": 1,
                "tag": "@图片1",
                "canonical": "<<<image_1>>>",
                "role": "person",
                "label": f"出镜模特 · {person_p.name[:20]}",
                "persona_prompt": persona_meta["prompt"],
                "path": str(person_p),
                "has_file": True,
            })
        elif keep_orig_actor:
            items.append({
                "id": "image_1",
                "image_index": 1,
                "tag": "@图片1",
                "canonical": "<<<image_1>>>",
                "role": "person",
                "label": "保留原片人物与穿搭",
                "persona_prompt": "",
                "path": "",
                "has_file": False,
            })
        else:
            items.append({
                "id": "image_1",
                "image_index": 1,
                "tag": "@图片1",
                "canonical": "<<<image_1>>>",
                "role": "person",
                "label": f"人设锚点 · {persona_meta['label']}",
                "persona_prompt": persona_meta["prompt"],
                "path": "",
                "has_file": False,
            })

        next_idx = 2
        product_tags: list[str] = []
        for p_i, p_str in enumerate(product_images):
            tag = f"@图片{next_idx}"
            product_tags.append(tag)
            _reg_pnm = str(prod.get("name") or "").strip()
            _reg_role_lbl = "主图" if p_i == 0 else f"细节图{p_i + 1}"
            items.append({
                "id": f"image_{next_idx}",
                "image_index": next_idx,
                "tag": tag,
                "canonical": f"<<<image_{next_idx}>>>",
                "role": "product",
                "label": f"{_reg_pnm} · {_reg_role_lbl}" if _reg_pnm else f"商品{_reg_role_lbl}",
                "path": str(Path(p_str).resolve()),
                "has_file": True,
            })
            next_idx += 1

        scene_tag = ""
        if scene_p is not None:
            scene_tag = f"@图片{next_idx}"
            items.append({
                "id": f"image_{next_idx}",
                "image_index": next_idx,
                "tag": scene_tag,
                "canonical": f"<<<image_{next_idx}>>>",
                "role": "scene",
                "label": f"场景参考 · {scene_p.name[:20]}",
                "path": str(scene_p),
                "has_file": True,
            })
            next_idx += 1

        return {
            "items": items,
            "max_image_index": next_idx - 1,
            "person_tag": "@图片1",
            "product_tags": product_tags,
            "scene_tag": scene_tag,
            "persona_prompt": eff_persona_prompt,
        }

    def _compose_shot_prompt(
        self,
        *,
        shot: dict[str, Any],
        prod: dict[str, Any],
        clone_submode: str,
        registry: dict[str, Any],
        mention_prompt: str = "",
        prompt_override: str = "",
    ) -> tuple[str, dict[str, str]]:
        if prompt_override.strip():
            base_raw = sanitize_natural_role_text(prompt_override.strip())
        elif clone_submode == "dance_motion":
            tech = shot.get("technique_tags") or {}
            assets_str = " ".join(shot.get("bound_assets") or ["@视频1"])
            user_extra = f"；补充指令：{sanitize_natural_role_text(mention_prompt.strip())}" if mention_prompt.strip() else ""
            base_raw = (
                f"[1:1跳舞动作复刻] 参考 {assets_str} 舞蹈肢体姿态与音乐节拍，布光：{tech.get('lighting', '自然柔光')}。"
                f"画面主体：{shot.get('subject', '出镜舞者')}，动作：{shot.get('action', '跟随节拍连贯完成舞蹈肢体律动与重心转换')}{user_extra}。"
                "（100%纯真人实拍高清镜头质感，人物微笑闭唇零台词，严禁出现任何商品、文字字幕或水印）"
            )
        else:
            submode_label = {
                "cross_product": "跨品类1:1换品复刻",
                "structure_clone": "跨品类1:1换品复刻",
                "object_swap": "换人·换景·换品·万物可换",
                "person_swap": "出镜模特与主体同步替换",
                "scene_swap": "环境场景与商品同步焕新",
                "full_reskin": "全要素防重深度换肤复刻",
            }.get(clone_submode, "1:1主体换品复刻")
            tech = shot.get("technique_tags") or {}
            assets_str = " ".join(shot.get("bound_assets") or ["@视频1"])
            prod_tags = registry.get("product_tags") or []
            first_prod_tag = prod_tags[0] if prod_tags else "目标商品参考图"
            _shot_pnm = str(prod.get("name") or "").strip()
            coord_clause = build_shot_physical_coord_clause(shot, _shot_pnm, product_ref_tag=first_prod_tag)
            lock_note = "【真图锁品：严格1:1锁定商品真实外观、结构与标识零变形】" if shot.get("lock_real_product") else ""
            user_extra = f"；补充指令：{sanitize_natural_role_text(mention_prompt.strip())}" if mention_prompt.strip() else ""
            _shot_prod_disp = f"商品「{_shot_pnm}」" if _shot_pnm else "目标商品"
            prod_action_tail = f"，关联{_shot_prod_disp}{lock_note}" if shot.get("product_in_frame", True) else ""
            base_raw = (
                f"[{submode_label}] 参考 {assets_str} 构图节奏，{coord_clause}"
                f"布光：{tech.get('lighting', '自然柔光')}。画面主体：{shot.get('subject', '带货博主')}，动作：{shot.get('action', '')}"
                f"{prod_action_tail}{user_extra}。"
                f"对应口播：“{shot.get('spoken_line', '')}”（100%纯真人实拍高清镜头质感，实时1.0倍速无慢放，严禁烧录任何字幕或水印）"
            )
        base_clean, _ = sanitize_empty_buzzwords(base_raw)
        tokens = normalize_mention_tokens(
            base_clean,
            image_count=int(registry.get("max_image_index") or 0),
            has_video=True,
        )
        return tokens["ui_prompt"], tokens

    def _render_local_composite_preview(
        self,
        *,
        desens_frame: Path,
        out_path: Path,
        prod_images: list[str],
        person_image: str,
        scene_image: str,
        shot_idx: int,
        lock_real_product: bool,
    ) -> Path:
        """Fast local zero-cost preview generator (strictly text-free so `<Picture 1>` never leaks text into H3)."""
        if lock_real_product and prod_images:
            chosen_prod = Path(prod_images[shot_idx % len(prod_images)])
            return render_locked_product_preview(
                desens_frame,
                chosen_prod,
                out_path,
                scene_img_path=scene_image,
            )

        out_path.parent.mkdir(parents=True, exist_ok=True)
        base_src = Path(scene_image) if (scene_image and Path(scene_image).is_file()) else desens_frame
        with Image.open(str(base_src)) as im:
            canvas = ImageOps.exif_transpose(im).convert("RGBA")
        cw, ch = canvas.size

        # If person_image is uploaded on person shots, blend clean portrait anchor; else overlay subtle product prop
        if person_image and Path(person_image).is_file() and (not prod_images or shot_idx == 0):
            with Image.open(person_image) as pim:
                p_rgba = ImageOps.exif_transpose(pim).convert("RGBA")
                fitted_p = ImageOps.fit(p_rgba, (cw, ch), method=Image.Resampling.LANCZOS)
                canvas = Image.blend(canvas, fitted_p, alpha=0.72)

        if prod_images:
            chosen_prod = Path(prod_images[shot_idx % len(prod_images)])
            with Image.open(str(chosen_prod)) as pr_im:
                pr_rgba = ImageOps.exif_transpose(pr_im).convert("RGBA")
            pw0, ph0 = pr_rgba.size
            max_w = int(round(cw * 0.36))
            max_h = int(round(ch * 0.30))
            sc = min(max_w / float(max(1, pw0)), max_h / float(max(1, ph0)))
            nw, nh = max(48, int(round(pw0 * sc))), max(48, int(round(ph0 * sc)))
            pr_small = pr_rgba.resize((nw, nh), Image.Resampling.LANCZOS)

            if pr_small.getchannel("A").getextrema()[0] >= 250:
                rmask = Image.new("L", (nw, nh), 0)
                ImageDraw.Draw(rmask).rounded_rectangle((0, 0, nw - 1, nh - 1), radius=max(8, min(nw, nh) // 14), fill=248)
                pr_small.putalpha(rmask)

            px = cw - nw - max(16, int(round(cw * 0.055)))
            py = max(int(round(ch * 0.16)), int(round(ch * 0.50)))
            fg = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            fg.paste(pr_small, (px, py), pr_small)
            canvas = Image.alpha_composite(canvas, fg)

        canvas.convert("RGB").save(str(out_path), format="PNG")
        return out_path.resolve()

    def _run_json_path(self, run_id: str) -> Path:
        clean = re.sub(r"[^A-Za-z0-9._\-]", "_", str(run_id or "").strip())
        return self.runs_dir / f"{clean}.json"

    def _run_work_dir(self, run_id: str) -> Path:
        clean = re.sub(r"[^A-Za-z0-9._\-]", "_", str(run_id or "").strip())
        d = self.runs_dir / f"{clean}_work"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _save_run(self, run_record: dict[str, Any]) -> dict[str, Any]:
        run_record["updated_at"] = now_iso()
        p = self._run_json_path(run_record["run_id"])
        atomic_json(p, run_record)
        # If `self.store.root != DATA`, we keep strict isolation inside `self.runs_dir` (`self.store.root / "clone_v2_runs"`).
        return run_record

    def _resolve_product(self, product_id: str) -> dict[str, Any]:
        prod = self.products.get_product(product_id) if product_id else None
        if not prod:
            prod = self.products.get_active_product()
        if not prod:
            raise ValueError("当前没有可用的商品档案，请先在商品库创建商品")
        return prod

    def build_shot_table(
        self,
        *,
        video_path: str,
        product_id: str = "",
        clone_submode: str = "object_swap",
        script_strategy: str = "cross_product_rewrite",
        custom_script: str = "",
        person_image: str = "",
        product_images: list[str] | None = None,
        scene_image: str = "",
        mask_image: str = "",
        mention_prompt: str = "",
        generate_previews: bool = True,
        use_ai_redraw: bool = False,
        image_engine: str = "auto",
        image_profile_id: str = "",
        vision_profile_id: str = "",
        rewrite_profile_id: str = "",
        style_instruction: str = "",
        persona_preset_id: str = "mom_warm",
        replace_product: bool = True,
        trim_start_sec: float = 0.0,
        trim_end_sec: float | None = None,
        fast_visual_stage: bool = False,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Break down `video_path` (auto-cropped to `[trim_start_sec, trim_end_sec]` when specified),
        build `@` asset registry, rewrite cross-product spoken lines & physical actions, extract desensitized
        keyframes, apply `lock_real_product` on close-up shots, and persist `cv2_<id>.json`."""
        raw_vp = str(video_path or "").strip()
        if not raw_vp:
            raise ValueError("请提供参考爆款视频路径或分享链接")
        if not Path(raw_vp).is_file() and (raw_vp.startswith(("http://", "https://")) or "douyin.com" in raw_vp or "tiktok.com" in raw_vp):
            parsed_ref = self.parse_share_link(raw_vp, download=True)
            orig_vpath = Path(parsed_ref["video_path"]).resolve(strict=True)
        else:
            p_cand = Path(raw_vp)
            if not p_cand.is_file():
                raise ValueError(f"未找到参考视频文件：{video_path}")
            orig_vpath = p_cand.resolve()

        trim_meta = self.prepare_trimmed_reference(
            orig_vpath,
            trim_start_sec=trim_start_sec,
            trim_end_sec=trim_end_sec,
        )
        vpath = Path(str(trim_meta["video_path"])).resolve(strict=True)

        is_dance_mode = str(clone_submode or "").strip() == "dance_motion"
        eff_replace_prod = False if is_dance_mode else bool(replace_product)
        prod = self._resolve_product(product_id)
        prod_imgs = [] if (not eff_replace_prod) else self._extract_product_image_paths(prod, product_images)

        run_id = f"cv2_{uuid.uuid4().hex[:10]}"
        work_dir = self._run_work_dir(run_id)
        kf_dir = work_dir / "keyframes"
        desens_dir = work_dir / "desensitized"
        prev_dir = work_dir / "previews"
        for sub_d in (kf_dir, desens_dir, prev_dir):
            sub_d.mkdir(parents=True, exist_ok=True)

        if on_progress:
            on_progress({"progress": 18, "phase": "正在进行原片 10% 网格物理坐标定位与无字底版取证…"})
        forensics = analyze_video_forensics(
            vpath,
            work_dir,
            model_hub=self.model_hub,
            product_name="目标商品",
            vision_profile_id=vision_profile_id,
            user_mask_path=mask_image,
            skip_remote_vlm=bool(fast_visual_stage),
        )
        f_shots = list(forensics.get("shots") or [])

        # Skip redundant Whisper ASR + 2nd VLM `analyze_reference_video` when physical forensic cuts exist
        # and either `custom_script` is already supplied OR we are in fast Stage 1 visual comparison grid preview!
        has_custom_ready = bool(str(custom_script or "").strip()) or is_dance_mode
        deferred_asr_pending = bool(fast_visual_stage and not has_custom_ready and not is_dance_mode)
        if len(f_shots) >= 1 and (has_custom_ready or fast_visual_stage):
            bd_shots = []
            for f_i, fs in enumerate(f_shots):
                fst = float(fs["start_sec"])
                fed = float(fs["end_sec"])
                sl_f = "hook" if f_i == 0 else ("cta" if f_i == len(f_shots) - 1 else ("solution" if f_i % 2 == 1 else "proof"))
                bd_shots.append({
                    "index": f_i + 1,
                    "start_sec": round(fst, 3),
                    "end_sec": round(fed, 3),
                    "duration_sec": round(max(0.6, fed - fst), 3),
                    "subject": str(fs.get("vlm_subject_desc") or "出镜人物"),
                    "action": str(fs.get("vlm_action_skeleton") or "自然演绎并呈现画面重点"),
                    "context": str(fs.get("vlm_scene_desc") or "真实自然光实拍场景"),
                    "shot_camera": f"{(fs.get('coords_10pct') or {}).get('shot_scale', '半身中近景')} · {fs.get('camera_motion', '固定机位')}",
                    "slot": sl_f,
                    "slot_label": SLOT_LABELS.get(sl_f, SLOT_LABELS["solution"]),
                    "spoken_line": "",
                })
        else:
            if on_progress:
                on_progress({"progress": 26, "phase": "正在提取原片口播节奏与分镜结构…"})
            breakdown = self.clone_studio.analyze_reference_video(video_path=str(vpath), product_id=prod["id"])
            bd_shots = copy.deepcopy(breakdown.get("shots") or [])
        if not bd_shots:
            dur_fb = max(3.0, float(forensics.get("duration_sec") or 6.0))
            bd_shots = [{
                "index": 1,
                "start_sec": 0.0,
                "end_sec": round(dur_fb, 2),
                "duration_sec": round(dur_fb, 2),
                "subject": "年轻带货博主",
                "action": f"近景展示{str(prod.get('name') or '').strip() or '目标商品'}核心细节",
                "context": "真实自然光场景",
                "shot_camera": "近景推镜",
                "slot": "solution",
                "slot_label": SLOT_LABELS["solution"],
                "spoken_line": "",
            }]

        if on_progress:
            on_progress({"progress": 26 if fast_visual_stage else 34, "phase": "原视频物理分镜对齐完成，准备并发提取无字底版…"})

        # Reconcile shot boundaries with frame-accurate hard cuts when >=2 physical camera cuts exist
        if len(f_shots) >= 2:
            raw_shots: list[dict[str, Any]] = []
            for f_i, fs in enumerate(f_shots):
                fst = float(fs["start_sec"])
                fed = float(fs["end_sec"])
                overlapping: list[tuple[float, dict[str, Any]]] = []
                for b_s in bd_shots:
                    bst = float(b_s.get("start_sec") or 0.0)
                    bed = float(b_s.get("end_sec") or (bst + float(b_s.get("duration_sec") or 2.0)))
                    ov = max(0.0, min(fed, bed) - max(fst, bst))
                    if ov > 0.12:
                        overlapping.append((ov, b_s))
                best_bd = max(overlapping, key=lambda x: x[0])[1] if overlapping else bd_shots[min(f_i, len(bd_shots) - 1)]
                joined_line = "，".join(
                    str(item[1].get("spoken_line") or "").strip(" ，,。")
                    for item in overlapping
                    if str(item[1].get("spoken_line") or "").strip()
                ) or str(best_bd.get("spoken_line") or "")
                coords_f = fs.get("coords_10pct") or {}
                slot_cand = str(best_bd.get("slot") or ("hook" if f_i == 0 else ("cta" if f_i == len(f_shots) - 1 else "solution")))
                if slot_cand not in SLOT_IDS:
                    slot_cand = "solution"
                raw_shots.append({
                    "index": f_i + 1,
                    "start_sec": round(fst, 3),
                    "end_sec": round(fed, 3),
                    "duration_sec": round(max(0.6, fed - fst), 3),
                    "subject": str(fs.get("vlm_subject_desc") or best_bd.get("subject") or "出镜人物"),
                    "action": str(fs.get("vlm_action_skeleton") or best_bd.get("action") or "自然演绎并呈现画面重点"),
                    "context": str(fs.get("vlm_scene_desc") or best_bd.get("context") or "真实自然光实拍场景"),
                    "vlm_subject_desc": str(fs.get("vlm_subject_desc") or ""),
                    "vlm_scene_desc": str(fs.get("vlm_scene_desc") or ""),
                    "vlm_action_skeleton": str(fs.get("vlm_action_skeleton") or ""),
                    "shot_camera": f"{coords_f.get('shot_scale', '半身中近景')} · {fs.get('camera_motion', '固定机位')}",
                    "slot": slot_cand,
                    "slot_label": SLOT_LABELS.get(slot_cand, SLOT_LABELS["solution"]),
                    "spoken_line": joined_line,
                    "_forensic_shot": fs,
                })
        else:
            raw_shots = bd_shots

        # Subdivide any continuous single-take shot > 15.45s into <= 14.5s sub-shots so single-take long talking-head
        # or dance videos (with zero camera cuts) are never clamped/truncated at the 15s AI video ceiling!
        expanded_raw_shots: list[dict[str, Any]] = []
        for r_sh in raw_shots:
            r_st = float(r_sh.get("start_sec") or 0.0)
            r_dur = max(0.8, float(r_sh.get("duration_sec") or (float(r_sh.get("end_sec") or 2.5) - r_st) or 2.5))
            r_ed = float(r_sh.get("end_sec") or (r_st + r_dur))
            if r_dur > 15.45:
                n_parts = max(2, int(math.ceil((r_dur - 0.35) / 14.5)))
                part_span = r_dur / float(n_parts)
                orig_line = str(r_sh.get("spoken_line") or "").strip()
                clauses_sp = [c.strip() for c in re.split(r"(?<=[，,。！？!?；;])", orig_line) if c.strip()] if orig_line else []
                for p_i in range(n_parts):
                    sub_st = round(r_st + p_i * part_span, 3)
                    sub_ed = round(r_ed if p_i == n_parts - 1 else (r_st + (p_i + 1) * part_span), 3)
                    sub_cp = copy.deepcopy(r_sh)
                    sub_cp["start_sec"] = sub_st
                    sub_cp["end_sec"] = sub_ed
                    sub_cp["duration_sec"] = round(max(0.8, sub_ed - sub_st), 3)
                    if clauses_sp:
                        c_lo = int(round(len(clauses_sp) * p_i / n_parts))
                        c_hi = int(round(len(clauses_sp) * (p_i + 1) / n_parts))
                        sub_cp["spoken_line"] = "".join(clauses_sp[c_lo:c_hi]).strip(" ，,")
                    expanded_raw_shots.append(sub_cp)
            else:
                expanded_raw_shots.append(r_sh)
        for idx_exp, sh_exp in enumerate(expanded_raw_shots, 1):
            sh_exp["index"] = idx_exp
        raw_shots = expanded_raw_shots

        registry = self._build_asset_registry(
            video_path=vpath,
            prod=prod,
            person_image=person_image,
            product_images=prod_imgs,
            scene_image=scene_image,
            persona_preset_id=persona_preset_id,
            clone_submode=str(clone_submode or "object_swap"),
        )

        if is_dance_mode:
            rewritten = copy.deepcopy(raw_shots)
            for idx_d, s_d in enumerate(rewritten):
                s_d["subject"] = "出镜舞者"
                s_d["action"] = f"跟随原曲节拍流畅完成第 {idx_d + 1} 段连续舞蹈肢体律动、手臂卡点与重心转换（微笑闭唇零台词）"
                s_d["spoken_line"] = ""
                s_d["char_count"] = 0
                s_d["target_char_budget"] = 0
                s_d["keywords"] = []
                s_d["compliance_hits"] = []
            rew_titles_auto = []
        elif deferred_asr_pending:
            rewritten = copy.deepcopy(raw_shots)
            for s_def in rewritten:
                s_def.setdefault("spoken_line", "")
                s_def["char_count"] = len(str(s_def.get("spoken_line") or ""))
                s_def["target_char_budget"] = max(4, int(round(float(s_def.get("duration_sec") or 2.5) * 4.2)))
                s_def.setdefault("keywords", [])
                s_def.setdefault("compliance_hits", [])
            rew_titles_auto = []
        else:
            has_any_target_prod_text = bool(
                str(prod.get("name") or "").strip()
                or str(prod.get("detail_summary") or "").strip()
                or [x for x in (prod.get("selling_points") or []) if str(x).strip()]
                or str(style_instruction or "").strip()
            )
            eff_strategy = (
                "same_product_keep"
                if (
                    script_strategy == "cross_product_rewrite"
                    and not str(custom_script or "").strip()
                    and ((not eff_replace_prod) or (not has_any_target_prod_text))
                )
                else script_strategy
            )
            rewritten = self.rewrite_cross_product_shots(
                raw_shots,
                prod,
                script_strategy=eff_strategy,
                custom_script=custom_script,
                rewrite_profile_id=rewrite_profile_id,
                style_instruction=style_instruction,
                ref_title=orig_vpath.stem,
            )
            rew_titles_auto = []
            for s_r in rewritten:
                tc = s_r.pop("_rewritten_titles", None)
                if isinstance(tc, list) and tc and not rew_titles_auto:
                    rew_titles_auto = tc

        n_shots = len(rewritten)
        mid_lock_idx = n_shots // 2
        any_forensic_prod = any(bool((s.get("_forensic_shot") or {}).get("product_in_frame")) for s in rewritten)
        first_forensic_prod_idx = next(
            (i for i, s in enumerate(rewritten) if bool((s.get("_forensic_shot") or {}).get("product_in_frame"))),
            mid_lock_idx,
        )
        ai_jobs: list[dict[str, Any]] = []
        shots_table: list[dict[str, Any]] = []
        grid_dir = work_dir / "forensics_grid10"
        grid_dir.mkdir(parents=True, exist_ok=True)

        for idx, sh in enumerate(rewritten):
            f_meta = sh.pop("_forensic_shot", None)
            st_s = float(sh["start_sec"])
            ed_s = float(sh["end_sec"])
            mid_t = round(0.5 * (st_s + ed_s), 3)
            if isinstance(f_meta, dict) and Path(str(f_meta.get("ascii_keyframe_path") or "")).is_file():
                orig_kf = Path(str(f_meta["ascii_keyframe_path"]))
                grid10_kf = Path(str(f_meta.get("grid10_frame_path") or orig_kf))
                end_grid10_kf = str(f_meta.get("end_grid10_frame_path") or "")
                coords_10 = dict(f_meta.get("coords_10pct") or {})
                start_coords_10 = f_meta.get("start_coords_10pct")
                end_coords_10 = f_meta.get("end_coords_10pct")
                prod_in_frame = bool(f_meta.get("product_in_frame")) or (
                    eff_replace_prod
                    and (not is_dance_mode)
                    and (not any_forensic_prod)
                    and (n_shots == 1 or idx > 0 or sh.get("slot") in {"solution", "proof", "cta"})
                )
                prod_reveal_end = bool(f_meta.get("product_reveal_at_end_only"))
                prod_box_pct = f_meta.get("product_box_pct")
                cam_motion_str = str(f_meta.get("camera_motion") or "固定机位稳拍")
                picked_sec = float(f_meta.get("picked_frame_sec") or mid_t)
            else:
                orig_kf = kf_dir / f"shot_{idx + 1:02d}_clean_anchor.png"
                _, picked_sec = pick_sharp_open_eye_frame(vpath, mid_t, min_sec=st_s, max_sec=ed_s, out_png=orig_kf)
                coords_10 = measure_frame_10pct_coords(orig_kf)
                grid10_kf = grid_dir / f"shot_{idx + 1:02d}_grid10.jpg"
                render_10pct_grid_image(
                    orig_kf,
                    grid10_kf,
                    coords=coords_10,
                    label=f"镜{idx + 1:02d} ({picked_sec:.1f}s) | {st_s:.2f}–{ed_s:.2f}s | {coords_10.get('shot_scale', '半身中近景')}",
                )
                end_grid10_kf = ""
                start_coords_10 = None
                end_coords_10 = None
                prod_in_frame = bool(coords_10.get("product_in_frame")) or (not any_forensic_prod and (sh.get("slot") in {"solution", "proof", "cta"} or idx > 0))
                prod_reveal_end = False
                prod_box_pct = coords_10.get("product_box_pct")
                cam_motion_str = "固定机位稳拍（禁数字变焦）"

            desens_kf = desens_dir / f"shot_{idx + 1:02d}_desens.png"
            should_blur_face = (str(clone_submode or "").strip() in {"person_swap", "full_reskin", "dance_motion"}) and bool(person_image)
            if fast_visual_stage and (not should_blur_face) and (not str(mask_image or "").strip()):
                if orig_kf.resolve() != desens_kf.resolve():
                    shutil.copy2(str(orig_kf), str(desens_kf))
            else:
                create_desensitized_layout_frame(
                    orig_kf,
                    desens_kf,
                    user_mask_path=mask_image,
                    blur_person_face=should_blur_face,
                )

            tech_tags = self._build_technique_tags(sh, idx)
            if coords_10.get("shot_scale"):
                tech_tags["shot_size"] = str(coords_10["shot_scale"])
            if cam_motion_str:
                tech_tags["camera_movement"] = cam_motion_str.split("（")[0][:18]

            if is_dance_mode or (not eff_replace_prod):
                prod_in_frame = False
                prod_reveal_end = False
                prod_box_pct = None
                lock_real = False
            elif any_forensic_prod:
                lock_real = bool(prod_in_frame and (sh.get("slot") in {"solution", "proof"} or idx == first_forensic_prod_idx))
            else:
                lock_real = bool(sh.get("slot") in {"solution", "proof"} or idx == mid_lock_idx)

            bound: list[str] = ["@视频1"]
            if (not lock_real) or clone_submode in {"person_swap", "full_reskin"} or sh.get("slot") in {"hook", "pain", "cta"}:
                bound.append(registry["person_tag"])
            if registry["product_tags"] and (prod_in_frame or not any_forensic_prod):
                bound.append(registry["product_tags"][0])
                if len(registry["product_tags"]) > 1 and sh.get("slot") in {"solution", "proof", "cta"}:
                    bound.append(registry["product_tags"][1])
            if registry["scene_tag"] and (clone_submode in {"scene_swap", "full_reskin"} or not lock_real):
                bound.append(registry["scene_tag"])

            is_no_face_entry = (coords_10.get("faces_count_est") == 0) or (
                coords_10.get("head_top_y_pct") is None
                and any(k in str(coords_10.get("shot_scale") or "") for k in ("微距", "特写", "桌面", "手部"))
            )
            if is_no_face_entry and registry["person_tag"] in bound and clone_submode not in {"person_swap", "full_reskin"}:
                bound = [b for b in bound if b != registry["person_tag"]]

            shot_entry: dict[str, Any] = {
                **sh,
                "shot_index": idx,
                "picked_frame_sec": picked_sec,
                "orig_keyframe_path": str(orig_kf.resolve()),
                "grid10_frame_path": str(grid10_kf.resolve()) if grid10_kf.is_file() else str(orig_kf.resolve()),
                "end_grid10_frame_path": end_grid10_kf,
                "desensitized_frame_path": str(desens_kf.resolve()),
                "preview_frame_path": str(desens_kf.resolve()),
                "ai_redrawn": False,
                "coords_10pct": coords_10,
                "faces_count_est": coords_10.get("faces_count_est"),
                "head_top_y_pct": coords_10.get("head_top_y_pct"),
                "shot_scale": coords_10.get("shot_scale"),
                "start_coords_10pct": start_coords_10,
                "end_coords_10pct": end_coords_10,
                "product_in_frame": prod_in_frame,
                "product_reveal_at_end_only": prod_reveal_end,
                "product_box_pct": prod_box_pct,
                "camera_motion": cam_motion_str,
                "technique_tags": tech_tags,
                "lock_real_product": lock_real,
                "bound_assets": bound,
                "prompt_override": "",
                "redraw_count": 0,
            }
            combined_ui, mention_bundle = self._compose_shot_prompt(
                shot=shot_entry,
                prod=prod,
                clone_submode=clone_submode,
                registry=registry,
                mention_prompt=mention_prompt,
            )
            shot_entry["combined_prompt"] = combined_ui
            shot_entry["mention_tokens"] = mention_bundle

            if generate_previews and use_ai_redraw:
                prev_png = prev_dir / f"shot_{idx + 1:02d}_preview.png"
                refs_for_ai = [str(desens_kf)]
                if person_image and Path(person_image).is_file():
                    refs_for_ai.append(str(Path(person_image).resolve()))
                refs_for_ai.extend(prod_imgs[:2])
                if scene_image and Path(scene_image).is_file():
                    refs_for_ai.append(str(Path(scene_image).resolve()))
                box_hint = ""
                if prod_in_frame and isinstance(prod_box_pct, (list, tuple)) and len(prod_box_pct) == 4:
                    box_hint = (
                        f"在画面 X={prod_box_pct[0]:.0f}%–{prod_box_pct[2]:.0f}%、Y={prod_box_pct[1]:.0f}%–{prod_box_pct[3]:.0f}% "
                        "的原商品真实桌面/手持落位处，自然替换为参考图中的目标商品并保持真实透视与手部遮挡关系；"
                    )
                ai_jobs.append({
                    "shot_idx": idx,
                    "id": f"cv2_s{idx + 1:02d}",
                    "prompt": (
                        f"生成一张9:16竖屏100%纯真人实拍8K电商视频分镜帧：{mention_bundle['clean_text']}。"
                        f"严格参考第一张构图帧的机位景别与人物姿态，{box_hint}"
                        "严禁生硬悬浮贴图，画面严禁出现任何文字、字幕、标题、水印或分屏边框！"
                    ),
                    "refs": refs_for_ai[:5],
                    "out": str(prev_png),
                })
                shot_entry["preview_frame_path"] = str(prev_png.resolve())
                shot_entry["ai_redrawn"] = True

            shots_table.append(shot_entry)

        if ai_jobs:
            try:
                _call_flex(
                    self.model_hub.generate_images_auto,
                    ai_jobs,
                    preferred=image_engine,
                    profile_id=str(image_profile_id or "").strip(),
                    workers=min(4, len(ai_jobs)),
                )
            except Exception:
                pass
            for jb in ai_jobs:
                s_i = int(jb["shot_idx"])
                out_p = Path(jb["out"])
                if not out_p.is_file() or out_p.stat().st_size == 0:
                    shots_table[s_i]["preview_frame_path"] = str(shots_table[s_i]["desensitized_frame_path"])
                    shots_table[s_i]["ai_redrawn"] = False

        global_mentions = normalize_mention_tokens(
            mention_prompt,
            image_count=int(registry["max_image_index"]),
            has_video=True,
        )

        run_record: dict[str, Any] = {
            "ok": True,
            "run_id": run_id,
            "status": "shot_table_ready",
            "deferred_asr_pending": deferred_asr_pending,
            "video_path": str(vpath),
            "ref_video_path": str(vpath),
            "orig_video_path": str(orig_vpath),
            "trimmed": bool(trim_meta.get("trimmed")),
            "trim_start_sec": float(trim_meta.get("trim_start_sec") or 0.0),
            "trim_end_sec": float(trim_meta.get("trim_end_sec") or 0.0),
            "orig_duration_sec": float(trim_meta.get("orig_duration_sec") or 0.0),
            "product_id": prod["id"],
            "product_name": prod["name"],
            "clone_submode": clone_submode,
            "replace_product": eff_replace_prod,
            "script_strategy": script_strategy,
            "custom_script": custom_script,
            "person_image": str(Path(person_image).resolve()) if (person_image and Path(person_image).is_file()) else "",
            "product_images": prod_imgs,
            "scene_image": str(Path(scene_image).resolve()) if (scene_image and Path(scene_image).is_file()) else "",
            "mask_image": str(Path(mask_image).resolve()) if (mask_image and Path(mask_image).is_file()) else "",
            "mention_prompt": mention_prompt,
            "mention_tokens": global_mentions,
            "asset_registry": registry,
            "forensics": forensics,
            "rewritten_titles": rew_titles_auto,
            "duration_sec": float(forensics.get("duration_sec") or breakdown.get("duration_sec") or sum(float(s["duration_sec"]) for s in shots_table)),
            "width": int(forensics.get("width") or breakdown.get("width") or 1080),
            "height": int(forensics.get("height") or breakdown.get("height") or 1920),
            "fps": float(forensics.get("fps") or breakdown.get("fps") or 30.0),
            "raw_shots": raw_shots,
            "shots": shots_table,
            "work_dir": str(work_dir),
            "image_engine": str(image_engine or "auto"),
            "image_profile_id": str(image_profile_id or ""),
            "output_path": "",
            "cost_yuan": 0.0,
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        return self._save_run(run_record)

    # ==================== 7. Interactive Shot Table Editing & Single-Shot Redraw ====================
    def get_run(self, run_id: str) -> dict[str, Any]:
        rid = str(run_id or "").strip()
        if not rid:
            raise ValueError("缺少复刻V2任务 ID（run_id）")
        p = self._run_json_path(rid)
        if not p.is_file():
            alt = DATA / "clone_v2_runs" / f"{re.sub(r'[^A-Za-z0-9._-]', '_', rid)}.json"
            if alt.is_file():
                p = alt
            else:
                raise ValueError(f"未找到复刻V2分镜任务记录：{rid}")
        data = json.loads(p.read_text(encoding="utf-8"))
        data["ok"] = True
        return data

    def update_shot_table(self, run_id: str, **kwargs: Any) -> dict[str, Any]:
        """Edit per-shot `action`, `spoken_line`, `technique_tags`, `bound_assets`, `lock_real_product`,
        `mention_prompt`, or `script_strategy` (re-running `rewrite_cross_product_shots` when strategy changes)."""
        run = self.get_run(run_id)
        prod = self._resolve_product(str(kwargs.get("product_id") or run.get("product_id") or ""))
        run["product_id"] = prod["id"]
        run["product_name"] = prod["name"]

        prev_strategy = str(run.get("script_strategy") or "cross_product_rewrite")
        prev_custom = str(run.get("custom_script") or "")

        for top_k in ("clone_submode", "mention_prompt", "custom_script", "script_strategy"):
            if top_k in kwargs and kwargs[top_k] is not None:
                run[top_k] = str(kwargs[top_k])

        assets_changed = False
        for img_k in ("person_image", "scene_image", "mask_image"):
            if img_k in kwargs and kwargs[img_k] is not None:
                val = str(kwargs[img_k]).strip()
                run[img_k] = str(Path(val).resolve()) if (val and Path(val).is_file()) else ""
                assets_changed = True
        if "product_images" in kwargs and kwargs["product_images"] is not None:
            run["product_images"] = self._extract_product_image_paths(prod, list(kwargs["product_images"]))
            assets_changed = True

        if assets_changed:
            run["asset_registry"] = self._build_asset_registry(
                video_path=Path(run["video_path"]),
                prod=prod,
                person_image=run.get("person_image", ""),
                product_images=run.get("product_images") or [],
                scene_image=run.get("scene_image", ""),
                clone_submode=str(run.get("clone_submode") or "object_swap"),
            )

        new_strategy = str(run.get("script_strategy") or prev_strategy)
        new_custom = str(run.get("custom_script") or "")
        strategy_changed = (new_strategy != prev_strategy) or (
            new_strategy == "custom_script" and new_custom != prev_custom
        ) or bool(kwargs.get("re_rewrite", False))

        shots = list(run.get("shots") or [])
        if strategy_changed and shots:
            base_raw = copy.deepcopy(run.get("raw_shots") or shots)
            rewritten = self.rewrite_cross_product_shots(
                base_raw,
                prod,
                script_strategy=new_strategy,
                custom_script=new_custom,
            )
            for cur_s, rew_s in zip(shots, rewritten):
                cur_s["spoken_line"] = rew_s["spoken_line"]
                cur_s["action"] = rew_s["action"]
                cur_s["char_count"] = rew_s.get("char_count", len(rew_s["spoken_line"]))
                cur_s["target_char_budget"] = rew_s.get("target_char_budget", cur_s.get("target_char_budget", 10))
                cur_s["keywords"] = rew_s.get("keywords", [])
                cur_s["prompt_override"] = ""

        # Apply single-shot patch (`shot_index` + fields) or batch `shots` / `shot_patches`
        patch_items: list[tuple[int, dict[str, Any]]] = []
        if "shot_index" in kwargs and kwargs["shot_index"] is not None:
            s_idx = int(kwargs["shot_index"])
            single_patch = kwargs.get("patch") if isinstance(kwargs.get("patch"), dict) else kwargs
            patch_items.append((s_idx, single_patch))

        for list_key in ("shots", "shot_patches"):
            raw_list = kwargs.get(list_key)
            if isinstance(raw_list, list):
                has_zero_index = any(
                    isinstance(r, dict) and r.get("shot_index") is None and r.get("index") is not None and int(r.get("index")) == 0
                    for r in raw_list
                )
                for pos_i, row in enumerate(raw_list):
                    if not isinstance(row, dict):
                        continue
                    if row.get("shot_index") is not None:
                        t_idx = int(row["shot_index"])
                    elif has_zero_index and row.get("index") is not None:
                        t_idx = int(row["index"])
                    elif row.get("index") is not None and 1 <= int(row["index"]) <= len(shots):
                        t_idx = int(row["index"]) - 1
                    else:
                        t_idx = pos_i
                    patch_items.append((t_idx, row))

        work_dir = self._run_work_dir(run["run_id"])
        prev_dir = work_dir / "previews"
        prev_dir.mkdir(parents=True, exist_ok=True)
        prod_imgs = list(run.get("product_images") or [])

        for t_idx, p_obj in patch_items:
            if not (0 <= t_idx < len(shots)):
                raise ValueError(f"无效的分镜序号：{t_idx}（共 {len(shots)} 镜）")
            target = shots[t_idx]
            prev_lock = bool(target.get("lock_real_product", False))

            if "action" in p_obj and p_obj["action"] is not None:
                target["action"] = sanitize_natural_role_text(str(p_obj["action"]).strip())
            if "subject" in p_obj and p_obj["subject"] is not None:
                target["subject"] = sanitize_natural_role_text(str(p_obj["subject"]).strip())
            if "spoken_line" in p_obj and p_obj["spoken_line"] is not None:
                safe_ln, hits = auto_sanitize_script(sanitize_natural_role_text(str(p_obj["spoken_line"]).strip()))
                target["spoken_line"] = safe_ln
                target["char_count"] = len(safe_ln)
                target["compliance_hits"] = hits
                target["keywords"] = extract_selling_keywords(safe_ln)
            if "slot" in p_obj and str(p_obj["slot"]) in SLOT_IDS:
                target["slot"] = str(p_obj["slot"])
                target["slot_label"] = SLOT_LABELS[target["slot"]]
            if "technique_tags" in p_obj and isinstance(p_obj["technique_tags"], dict):
                merged_tt = dict(target.get("technique_tags") or {})
                for tk, tv in p_obj["technique_tags"].items():
                    if tv is not None:
                        merged_tt[str(tk)] = sanitize_natural_role_text(str(tv).strip())
                target["technique_tags"] = merged_tt
            if "bound_assets" in p_obj and isinstance(p_obj["bound_assets"], list):
                target["bound_assets"] = [str(a).strip() for a in p_obj["bound_assets"] if str(a).strip()]
            if "lock_real_product" in p_obj and p_obj["lock_real_product"] is not None:
                target["lock_real_product"] = bool(p_obj["lock_real_product"])
            if "person_count" in p_obj and p_obj["person_count"] is not None:
                target["person_count"] = max(0, int(p_obj["person_count"]))
            if "shot_type" in p_obj and p_obj["shot_type"] is not None:
                target["shot_type"] = sanitize_natural_role_text(str(p_obj["shot_type"]).strip())
            if "prompt_override" in p_obj and p_obj["prompt_override"] is not None:
                target["prompt_override"] = sanitize_natural_role_text(str(p_obj["prompt_override"]).strip())

        registry = run.get("asset_registry") or self._build_asset_registry(
            video_path=Path(run["video_path"]),
            prod=prod,
            person_image=run.get("person_image", ""),
            product_images=run.get("product_images") or [],
            scene_image=run.get("scene_image", ""),
            clone_submode=str(run.get("clone_submode") or "object_swap"),
        )
        run["asset_registry"] = registry
        for sh in shots:
            combined_ui, mention_bundle = self._compose_shot_prompt(
                shot=sh,
                prod=prod,
                clone_submode=str(run.get("clone_submode") or "object_swap"),
                registry=registry,
                mention_prompt=str(run.get("mention_prompt") or ""),
                prompt_override=str(sh.get("prompt_override") or ""),
            )
            sh["combined_prompt"] = combined_ui
            sh["mention_tokens"] = mention_bundle

        run["shots"] = shots
        run["mention_tokens"] = normalize_mention_tokens(
            str(run.get("mention_prompt") or ""),
            image_count=int(registry.get("max_image_index") or 0),
            has_video=True,
        )
        return self._save_run(run)

    def redraw_shot_preview(
        self,
        run_id: str,
        shot_index: int,
        *,
        prompt_override: str = "",
        lock_real_product: bool | None = None,
        use_ai_redraw: bool = True,
        image_engine: str = "auto",
        image_profile_id: str = "",
    ) -> dict[str, Any]:
        """Redraw a single shot's `preview_frame_path` via `真图锁品` or AI image engine (falling back gracefully
        to local composite when `image_engine == 'auto'` and no AI engine is configured)."""
        run = self.get_run(run_id)
        shots = list(run.get("shots") or [])
        idx = int(shot_index)
        if not (0 <= idx < len(shots)):
            raise ValueError(f"无效的分镜序号：{shot_index}（有效范围 0..{max(0, len(shots) - 1)}）")

        prod = self._resolve_product(str(run.get("product_id") or ""))
        shot = shots[idx]
        if lock_real_product is not None:
            shot["lock_real_product"] = bool(lock_real_product)
        if prompt_override.strip():
            shot["prompt_override"] = sanitize_natural_role_text(prompt_override.strip())

        registry = run.get("asset_registry") or self._build_asset_registry(
            video_path=Path(run["video_path"]),
            prod=prod,
            person_image=run.get("person_image", ""),
            product_images=run.get("product_images") or [],
            scene_image=run.get("scene_image", ""),
            clone_submode=str(run.get("clone_submode") or "object_swap"),
        )
        run["asset_registry"] = registry
        combined_ui, mention_bundle = self._compose_shot_prompt(
            shot=shot,
            prod=prod,
            clone_submode=str(run.get("clone_submode") or "object_swap"),
            registry=registry,
            mention_prompt=str(run.get("mention_prompt") or ""),
            prompt_override=str(shot.get("prompt_override") or ""),
        )
        shot["combined_prompt"] = combined_ui
        shot["mention_tokens"] = mention_bundle

        work_dir = self._run_work_dir(run["run_id"])
        prev_dir = work_dir / "previews"
        prev_dir.mkdir(parents=True, exist_ok=True)
        rev = int(shot.get("redraw_count") or 0) + 1
        out_png = prev_dir / f"shot_{idx + 1:02d}_preview_v{rev:02d}.png"
        desens_p = Path(str(shot.get("desensitized_frame_path") or shot.get("orig_keyframe_path") or ""))
        prod_imgs = list(run.get("product_images") or [])

        engine_used = "local_composite"
        fallback_reason = ""

        if use_ai_redraw:
            eng_pref = str(image_engine or run.get("image_engine") or "auto").strip()
            eff_img_prof = str(image_profile_id or run.get("image_profile_id") or "").strip()
            explicit_engine_check = (eng_pref.lower() not in {"", "auto"}) or bool(eff_img_prof)
            ai_succeeded = False
            try:
                refs: list[str] = []
                if desens_p.is_file():
                    refs.append(str(desens_p))
                if run.get("person_image") and Path(str(run["person_image"])).is_file():
                    refs.append(str(run["person_image"]))
                refs.extend(prod_imgs[:2])
                if run.get("scene_image") and Path(str(run["scene_image"])).is_file():
                    refs.append(str(run["scene_image"]))

                pbox = shot.get("product_box_pct")
                box_clause = ""
                if shot.get("product_in_frame") and isinstance(pbox, (list, tuple)) and len(pbox) == 4:
                    box_clause = (
                        f"在画面 X={float(pbox[0]):.0f}%–{float(pbox[2]):.0f}%、Y={float(pbox[1]):.0f}%–{float(pbox[3]):.0f}% "
                        "原桌面/手持位置自然摆放或持握参考图中的目标商品（符合真实桌面透视与手指遮挡，严禁胸前悬浮贴图）；"
                    )
                ai_prompt = (
                    f"生成一张9:16竖屏100%纯真人实拍8K电商分镜图：{mention_bundle['clean_text']}。"
                    f"严格贴合第一张参考帧的人物构图机位与桌面场景，{box_clause}"
                    "1:1忠实还原商品参考原图的真实几何外形、比例、材质颜色与表面原貌（参考原图无文字标签则保持纯净无字，严禁额外印字或贴标签），画面严禁出现任何字幕、标题、水印或分屏边框！"
                )
                _call_flex(
                    self.model_hub.generate_images_auto,
                    [{"id": f"redraw_{idx + 1}", "prompt": ai_prompt, "refs": refs[:5], "out": str(out_png)}],
                    preferred="auto" if eng_pref.lower() in ("", "auto") else eng_pref,
                    profile_id=eff_img_prof,
                    workers=1,
                )
                if out_png.is_file() and out_png.stat().st_size > 0:
                    ai_succeeded = True
                    engine_used = eng_pref if explicit_engine_check else "ai_auto"
                    rendered = out_png.resolve()
                    shot["ai_redrawn"] = True
            except Exception as exc:
                if explicit_engine_check:
                    raise
                fallback_reason = str(exc)[:220]

            if not ai_succeeded:
                raise RuntimeError(
                    f"单镜 AI 真实重绘未完成（{fallback_reason or '未检测到已配置的豆包账号池、云端生图或 Codex CLI'}）；请在右上角「模型」配置豆包账号池或生图模型后重试"
                )
        elif bool(shot.get("lock_real_product")) and prod_imgs:
            rendered = render_locked_product_preview(
                desens_p,
                Path(prod_imgs[idx % len(prod_imgs)]),
                out_png,
                scene_img_path=str(run.get("scene_image") or ""),
            )
            engine_used = "locked_real_product"
            shot["ai_redrawn"] = False
        else:
            rendered = self._render_local_composite_preview(
                desens_frame=desens_p,
                out_path=out_png,
                prod_images=prod_imgs,
                person_image=str(run.get("person_image") or ""),
                scene_image=str(run.get("scene_image") or ""),
                shot_idx=idx,
                lock_real_product=bool(shot.get("lock_real_product")),
            )
            shot["ai_redrawn"] = False
            engine_used = "local_composite"

        shot["preview_frame_path"] = str(rendered)
        shot["redraw_count"] = rev
        run["shots"] = shots
        self._save_run(run)

        resp: dict[str, Any] = {
            "ok": True,
            "run_id": run["run_id"],
            "shot_index": idx,
            "preview_frame_path": str(rendered),
            "engine_used": engine_used,
            "shot": shot,
        }
        if fallback_reason:
            resp["fallback_reason"] = fallback_reason
        return resp

    def generate_storyboard_comparison(
        self,
        run_id: str,
        *,
        image_engine: str = "auto",
        image_profile_id: str = "",
        force_regenerate: bool = True,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
        image_semaphore: Any = None,
        on_image_done: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        """Generate `N×N` (`4x4` 16-cell or `3x3` 9-cell, or `3x5` dance) Left-Original vs Right-Swapped storyboard
        comparison sheets, normalize to `1080x1920` for exact integer cell coordinates, slice every cell into paired
        `[orig_cell_path, swapped_cell_path]` crops, and bind them to each shot so the user can inspect & patch
        any single cell for ¥0 before paying to submit video generation."""
        run = self.get_run(run_id)
        shots = list(run.get("shots") or [])
        if not shots:
            raise ValueError("当前复刻任务尚未拆解分镜，无法生成对比宫格")

        prod = self._resolve_product(str(run.get("product_id") or ""))
        run["product_name"] = str(prod.get("name") or "").strip()
        is_dance_mode = str(run.get("clone_submode") or "").strip() == "dance_motion"
        eff_replace_prod = False if is_dance_mode else bool(run.get("replace_product", True))
        raw_prod_imgs = [] if (not eff_replace_prod) else list(run.get("product_images") or self._extract_product_image_paths(prod))
        strategy = str(run.get("script_strategy") or "cross_product_rewrite")
        from concurrent.futures import Future, ThreadPoolExecutor

        # Run deferred ASR + cue alignment concurrently in the background WHILE extracting layouts & generating AI grids!
        # Zero seconds added to pre-image breakdown latency, and Stage 2 receives complete spoken lines upon load.
        need_bg_asr = (
            (not is_dance_mode)
            and bool(run.get("deferred_asr_pending"))
            and not any(str(s.get("spoken_line") or "").strip() for s in shots)
        )
        bg_asr_pool: ThreadPoolExecutor | None = None
        bg_asr_fut: Future[list[dict[str, Any]]] | None = None
        if need_bg_asr:
            def _extract_cues_bg() -> list[dict[str, Any]]:
                from .forensics_1to1 import annotate_offscreen_partner_cues

                return annotate_offscreen_partner_cues(
                    self.clone_studio._align_audio_cues(
                        str(run["video_path"]),
                        hotwords=str(prod.get("brand_hotwords") or "")[:64],
                    )
                )

            bg_asr_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cv2-bg-asr")
            bg_asr_fut = bg_asr_pool.submit(_extract_cues_bg)
        eff_img_engine = str(image_engine or run.get("image_engine") or "auto").strip() or "auto"
        eff_img_prof = str(image_profile_id if image_profile_id is not None and str(image_profile_id).strip() != "" else ("" if str(image_engine or "").strip() in {"codex_cli", "codex_cli_manual", "doubao_pool", "auto"} else (run.get("image_profile_id") or ""))).strip()
        run["image_engine"] = eff_img_engine
        run["image_profile_id"] = eff_img_prof

        for s in shots:
            s["render_duration_sec"] = round(max(0.8, float(s.get("duration_sec") or 2.0)), 3)
            s["compare_cells"] = []

        seg_groups = self._group_shots_into_segments(shots, max_seg_sec=15.0)
        any_run_prod = any(bool(s.get("product_in_frame")) for s in shots)
        work_dir = self._run_work_dir(run["run_id"])
        ascii_dir = work_dir / "ascii_refs"
        cells_dir = work_dir / "grid_cells"
        ascii_dir.mkdir(parents=True, exist_ok=True)
        cells_dir.mkdir(parents=True, exist_ok=True)
        prod_imgs = [prepare_face_free_product_image(p_i, ascii_dir) for p_i in raw_prod_imgs if p_i]

        has_person_f = bool(run.get("person_image") and Path(str(run["person_image"])).is_file())
        has_scene_f = bool(run.get("scene_image") and Path(str(run["scene_image"])).is_file())
        rev_ts = int(time.time() * 1000)
        storyboard_segments: list[dict[str, Any]] = []
        existing_segs = list(run.get("storyboard_segments") or [])

        target_has_gift_flag = target_product_has_freebie(prod)

        seg_specs_ordered: list[dict[str, Any] | None] = [None] * len(seg_groups)
        pending_img_jobs: list[dict[str, Any]] = []
        layout_done_cnt = 0
        layout_lock = threading.Lock()

        def _prepare_one_seg_layout(g_idx: int, grp: list[dict[str, Any]]) -> dict[str, Any]:
            nonlocal layout_done_cnt
            grp_dur_f = sum(float(s["render_duration_sec"]) for s in grp)
            seg_seconds = max(4, min(15, int(round(grp_dur_f))))
            seg_st = float(grp[0].get("start_sec") or 0.0)
            seg_ed = float(grp[-1].get("end_sec") or (seg_st + grp_dur_f))
            grp_has_prod = eff_replace_prod and (
                any(bool(s.get("product_in_frame", True)) for s in grp) or (not any_run_prod)
            )
            clean_layout_jpg = ascii_dir / f"seg{g_idx + 1:02d}_clean_layout.jpg"
            grid_swapped_png = ascii_dir / f"seg{g_idx + 1:02d}_15grid.png"

            if is_dance_mode:
                build_dance_15pose_layout_sheet(run["video_path"], clean_layout_jpg, start_sec=seg_st, end_sec=seg_ed)
                grid_cols, grid_rows = 3, 5
                grid_prompt = compile_dance_motion_15grid_prompt(
                    float(seg_seconds),
                    persona_prompt=str((run.get("asset_registry") or {}).get("persona_prompt") or ""),
                    has_person_ref=has_person_f,
                    has_scene_ref=has_scene_f,
                    extra_hint=str(run.get("mention_prompt") or ""),
                )
                grid_refs = [str(clean_layout_jpg)]
                if has_person_f:
                    grid_refs.append(str(run["person_image"]))
                if has_scene_f:
                    grid_refs.append(str(run["scene_image"]))
            else:
                build_clean_notext_layout_sheet(
                    run["video_path"],
                    grp,
                    clean_layout_jpg,
                    product_image_path=(prod_imgs[0] if prod_imgs else ""),
                    paste_tabletop_product=False,
                    target_has_freebie=target_has_gift_flag,
                )
                meta_p = Path(f"{clean_layout_jpg}.meta.json")
                gn_loaded = 3 if (seg_ed - seg_st) <= 9.5 else 4
                if meta_p.is_file():
                    try:
                        gn_loaded = int(json.loads(meta_p.read_text(encoding="utf-8")).get("grid_n") or gn_loaded)
                    except Exception:
                        pass
                grid_cols = grid_rows = gn_loaded
                grid_refs = [str(clean_layout_jpg)]
                prod_ref_cnt = 0
                if grp_has_prod and prod_imgs:
                    max_p_slots = 1 if (has_person_f or has_scene_f) else 2
                    picked_p = prod_imgs[:max_p_slots]
                    grid_refs.extend(picked_p)
                    prod_ref_cnt = len(picked_p)
                person_ref_idx = 0
                if has_person_f:
                    grid_refs.append(str(run["person_image"]))
                    person_ref_idx = len(grid_refs)
                scene_ref_idx = 0
                if has_scene_f:
                    grid_refs.append(str(run["scene_image"]))
                    scene_ref_idx = len(grid_refs)
                grid_prompt = compile_auto_15grid_prompt(
                    grp,
                    prod,
                    total_duration_sec=float(seg_seconds),
                    clone_submode=str(run.get("clone_submode") or "object_swap"),
                    persona_prompt=str((run.get("asset_registry") or {}).get("persona_prompt") or ""),
                    clean_layout_path=clean_layout_jpg,
                    has_person_ref=has_person_f,
                    person_ref_idx=person_ref_idx,
                    has_scene_ref=has_scene_f,
                    scene_ref_idx=scene_ref_idx,
                    prod_ref_count=prod_ref_cnt,
                )

            with layout_lock:
                layout_done_cnt += 1
                cur_l_done = layout_done_cnt
            if on_progress:
                pct_layout = int(28 + 10 * (cur_l_done / max(1, len(seg_groups))))
                on_progress({
                    "progress": pct_layout,
                    "phase": f"多线程并发提取原片无字底版：已完成 {cur_l_done}/{len(seg_groups)} 段…",
                })
            return {
                "g_idx": g_idx,
                "grp": grp,
                "seg_seconds": seg_seconds,
                "seg_st": seg_st,
                "seg_ed": seg_ed,
                "grid_cols": grid_cols,
                "grid_rows": grid_rows,
                "clean_layout_jpg": clean_layout_jpg,
                "grid_swapped_png": grid_swapped_png,
                "grid_prompt": grid_prompt,
                "grid_refs": grid_refs,
            }

        if on_progress:
            on_progress({
                "progress": 28,
                "phase": f"正在以 {min(4, max(1, len(seg_groups)))} 线程并发提取 {len(seg_groups)} 段原片无字底版…",
            })
        if len(seg_groups) <= 1:
            for g_i, g_s in enumerate(seg_groups):
                seg_specs_ordered[g_i] = _prepare_one_seg_layout(g_i, g_s)
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(seg_groups)), thread_name_prefix="seg-layout") as seg_pool:
                for sp_res in seg_pool.map(lambda pair: _prepare_one_seg_layout(pair[0], pair[1]), enumerate(seg_groups)):
                    seg_specs_ordered[int(sp_res["g_idx"])] = sp_res

        seg_specs: list[dict[str, Any]] = [sp for sp in seg_specs_ordered if sp is not None]
        for spec in seg_specs:
            g_idx = int(spec["g_idx"])
            grid_swapped_png = spec["grid_swapped_png"]
            reuse_existing = (
                (not force_regenerate)
                and g_idx < len(existing_segs)
                and grid_swapped_png.is_file()
                and grid_swapped_png.stat().st_size > 1024
            )
            if not reuse_existing:
                pending_img_jobs.append({
                    "id": f"cmp_seg{g_idx + 1:02d}",
                    "prompt": spec["grid_prompt"],
                    "refs": spec["grid_refs"][:5],
                    "out": str(grid_swapped_png),
                })

        if pending_img_jobs:
            rec_conc = (
                self.model_hub.recommend_image_concurrency(len(pending_img_jobs), preferred=eff_img_engine, profile_id=eff_img_prof)
                if hasattr(self.model_hub, "recommend_image_concurrency")
                else {"workers": min(len(pending_img_jobs), 4), "engine_name": "并发引擎"}
            )
            eff_w = max(1, min(len(pending_img_jobs), int(rec_conc.get("workers") or 4)))
            if on_progress:
                on_progress({
                    "progress": 40,
                    "phase": f"正在以 {eff_w} 线程多账号并发生成 {len(pending_img_jobs)} 张复刻对比宫格（0/{len(pending_img_jobs)}）…",
                })

            fired_lock = threading.Lock()
            fired_state = {"this_attempt": 0}

            def _on_grid_done(done_n: int, tot_n: int, _res: dict[str, Any]) -> None:
                with fired_lock:
                    fired_state["this_attempt"] += 1
                if callable(on_image_done):
                    try:
                        on_image_done()
                    except Exception:
                        pass
                if on_progress:
                    p_now = int(40 + 50 * (done_n / max(1, tot_n)))
                    on_progress({
                        "progress": min(92, p_now),
                        "phase": f"多线程并发生成对比图中：已完成 {done_n}/{tot_n} 张（{eff_w} 路并发）…",
                    })

            last_err: Exception | None = None
            for _try_i in range(2):
                missing_jobs = [
                    jb for jb in pending_img_jobs
                    if (not Path(jb["out"]).is_file()) or Path(jb["out"]).stat().st_size <= 1024
                ] if _try_i > 0 else pending_img_jobs
                if not missing_jobs:
                    break
                with fired_lock:
                    fired_state["this_attempt"] = 0
                try:
                    _call_flex(
                        self.model_hub.generate_images_auto,
                        missing_jobs,
                        preferred=eff_img_engine,
                        profile_id=eff_img_prof,
                        workers=min(eff_w, len(missing_jobs)),
                        on_job_done=_on_grid_done,
                        image_semaphore=image_semaphore,
                    )
                    if callable(on_image_done):
                        with fired_lock:
                            missed_cb = max(0, len(missing_jobs) - fired_state["this_attempt"])
                        for _ in range(missed_cb):
                            try:
                                on_image_done()
                            except Exception:
                                pass
                    if all(Path(jb["out"]).is_file() and Path(jb["out"]).stat().st_size > 1024 for jb in pending_img_jobs):
                        last_err = None
                        break
                except Exception as exc:
                    last_err = exc
                    if _try_i == 1:
                        raise
            for jb_chk in pending_img_jobs:
                p_chk = Path(jb_chk["out"])
                if not p_chk.is_file() or p_chk.stat().st_size <= 1024:
                    raise RuntimeError(f"AI 复刻对比宫格未生成成功：{last_err or '生图输出为空'}")

        for spec in seg_specs:
            g_idx = spec["g_idx"]
            grp = spec["grp"]
            seg_seconds = spec["seg_seconds"]
            seg_st = spec["seg_st"]
            seg_ed = spec["seg_ed"]
            grid_cols = spec["grid_cols"]
            grid_rows = spec["grid_rows"]
            total_cells = grid_cols * grid_rows
            clean_layout_jpg = spec["clean_layout_jpg"]
            grid_swapped_png = spec["grid_swapped_png"]
            grid_prompt = spec["grid_prompt"]

            # Normalize both orig & swapped grids to exact 1080x1920 so cell slicing & single-cell stitch-back have 0px drift
            canvas_w, canvas_h = 1080, 1920
            cell_w = canvas_w // grid_cols
            cell_h = canvas_h // grid_rows

            with Image.open(clean_layout_jpg) as o_im:
                orig_norm = ImageOps.fit(o_im.convert("RGB"), (canvas_w, canvas_h), method=Image.Resampling.LANCZOS)
            with Image.open(grid_swapped_png) as s_im:
                swap_norm = ImageOps.fit(s_im.convert("RGB"), (canvas_w, canvas_h), method=Image.Resampling.LANCZOS)
            swap_norm.save(str(grid_swapped_png), format="PNG")

            meta_cells_list: list[dict[str, Any]] = []
            meta_file = Path(f"{clean_layout_jpg}.meta.json")
            if meta_file.is_file():
                try:
                    meta_cells_list = list(json.loads(meta_file.read_text(encoding="utf-8")).get("cells") or [])
                except Exception:
                    meta_cells_list = []

            seg_span = max(0.8, seg_ed - seg_st)
            seg_cells_out: list[dict[str, Any]] = []
            for c_i in range(total_cells):
                r_pos, c_pos = divmod(c_i, grid_cols)
                x0, y0 = c_pos * cell_w, r_pos * cell_h
                box_crop = (x0, y0, x0 + cell_w, y0 + cell_h)

                orig_cell_jpg = cells_dir / f"seg{g_idx + 1:02d}_orig_c{c_i + 1:02d}.jpg"
                swap_cell_jpg = cells_dir / f"seg{g_idx + 1:02d}_swap_c{c_i + 1:02d}_r{rev_ts}.jpg"
                orig_norm.crop(box_crop).save(str(orig_cell_jpg), format="JPEG", quality=92)
                swap_norm.crop(box_crop).save(str(swap_cell_jpg), format="JPEG", quality=92)

                ts_c = round(seg_st + ((c_i + 0.5) / float(total_cells)) * seg_span, 2)
                owner_sh = grp[-1]
                owner_local_idx = len(grp) - 1
                for cand_l_idx, cand_sh in enumerate(grp):
                    st_cand = float(cand_sh.get("start_sec") or 0.0)
                    ed_cand = float(cand_sh.get("end_sec") or seg_ed)
                    if st_cand - 0.08 <= ts_c <= ed_cand + 0.08:
                        owner_sh = cand_sh
                        owner_local_idx = cand_l_idx
                        break

                owner_global_idx = int(owner_sh.get("shot_index") if owner_sh.get("shot_index") is not None else (int(owner_sh.get("index") or 1) - 1))
                cm_info = meta_cells_list[c_i] if c_i < len(meta_cells_list) else {}
                cell_rec = {
                    "seg_index": g_idx + 1,
                    "cell_index": c_i + 1,
                    "row": r_pos,
                    "col": c_pos,
                    "ts": ts_c,
                    "shot_index": owner_global_idx,
                    "shot_local_idx": owner_local_idx,
                    "shot_number": owner_global_idx + 1,
                    "no_face": bool(cm_info.get("no_face", _is_no_face_closeup_shot(owner_sh))),
                    "framing": str(cm_info.get("framing") or owner_sh.get("shot_scale") or ""),
                    "orig_cell_path": str(orig_cell_jpg.resolve()),
                    "swapped_cell_path": str(swap_cell_jpg.resolve()),
                    "redraw_count": 0,
                }
                seg_cells_out.append(cell_rec)
                if 0 <= owner_global_idx < len(shots):
                    shots[owner_global_idx].setdefault("compare_cells", []).append(cell_rec)

            storyboard_segments.append({
                "seg_index": g_idx + 1,
                "start_sec": round(seg_st, 2),
                "end_sec": round(seg_ed, 2),
                "duration_sec": seg_seconds,
                "grid_cols": grid_cols,
                "grid_rows": grid_rows,
                "total_cells": total_cells,
                "cell_width": cell_w,
                "cell_height": cell_h,
                "orig_grid_path": str(clean_layout_jpg.resolve()),
                "swapped_grid_path": str(grid_swapped_png.resolve()),
                "grid_prompt": grid_prompt,
                "cells": seg_cells_out,
                "rev": rev_ts,
            })

        if bg_asr_fut is not None:
            try:
                raw_cues_d = bg_asr_fut.result(timeout=45.0)
                for s_d in shots:
                    st_d = float(s_d.get("start_sec") or 0.0)
                    ed_d = float(s_d.get("end_sec") or (st_d + float(s_d.get("duration_sec") or 2.0)))
                    sp_d = sanitize_natural_role_text(self.clone_studio._collect_cues_in_window(raw_cues_d, st_d, ed_d))
                    s_d["spoken_line"] = sp_d
                    s_d["raw_ref_spoken"] = sp_d
                if strategy != "same_product_keep" or str(run.get("custom_script") or "").strip():
                    saved_cells = [list(s_c.get("compare_cells") or []) for s_c in shots]
                    shots = self.rewrite_cross_product_shots(
                        shots,
                        prod,
                        script_strategy=strategy,
                        custom_script=str(run.get("custom_script") or ""),
                        style_instruction=str(run.get("style_instruction") or ""),
                        ref_title=Path(str(run.get("orig_video_path") or run["video_path"])).stem,
                    )
                    for idx_sc, s_pop in enumerate(shots):
                        s_pop.pop("_rewritten_titles", None)
                        if idx_sc < len(saved_cells):
                            s_pop["compare_cells"] = saved_cells[idx_sc]
                run["deferred_asr_pending"] = False
            except Exception:
                pass
            finally:
                if bg_asr_pool is not None:
                    bg_asr_pool.shutdown(wait=False)

        for sh_item in shots:
            c_list = sh_item.get("compare_cells") or []
            if c_list:
                mid_c = c_list[len(c_list) // 2]
                sh_item["orig_compare_path"] = mid_c["orig_cell_path"]
                sh_item["swapped_compare_path"] = mid_c["swapped_cell_path"]
                sh_item["preview_frame_path"] = mid_c["swapped_cell_path"]
                sh_item["ai_redrawn"] = True

        run["shots"] = shots
        run["storyboard_segments"] = storyboard_segments
        run["storyboard_ready"] = True
        run["storyboard_rev"] = rev_ts
        if on_progress:
            on_progress({"progress": 98, "phase": "左右复刻对比宫格与逐镜切片已就绪！"})
        return self._save_run(run)

    def batch_build_compare_grids(
        self,
        *,
        items: list[dict[str, Any]],
        product_id: str = "",
        force_regenerate: bool = False,
        clone_submode: str = "cross_product",
        script_strategy: str = "cross_product_rewrite",
        person_image: str = "",
        product_images: list[str] | None = None,
        scene_image: str = "",
        mask_image: str = "",
        mention_prompt: str = "",
        image_engine: str = "auto",
        image_profile_id: str = "",
        vision_profile_id: str = "",
        rewrite_profile_id: str = "",
        style_instruction: str = "",
        persona_preset_id: str = "mom_warm",
        replace_product: bool = True,
        trim_start_sec: float = 0.0,
        trim_end_sec: float | None = None,
        fast_visual_stage: bool = False,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Multi-video, multi-segment parallel comparison grid builder:
        Prepares shot tables concurrently, flattens ALL segments across ALL videos into ONE multi-account
        Doubao Pool concurrent queue (up to 8 parallel threads + automatic account-switch failover), and returns built runs."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        valid_items = [dict(x) for x in (items or []) if isinstance(x, dict) and (x.get("ref_video_path") or x.get("video_path") or x.get("share_url"))]
        if not valid_items:
            raise ValueError("没有可用于生成对比图的参考视频")

        total_vids = len(valid_items)
        if on_progress:
            on_progress({"progress": 8, "phase": f"正在并发拆解 {total_vids} 条参考视频分镜与原片无字底图…"})

        built_runs_by_idx: dict[int, dict[str, Any]] = {}
        item_errors: list[dict[str, Any]] = []
        prep_workers = max(1, min(4, total_vids))

        def _prep_one_video(v_idx: int, it_in: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            target_prod_chk = self._resolve_product(product_id)
            existing_rid = "" if force_regenerate else str(it_in.get("runId") or it_in.get("run_id") or "").strip()
            if existing_rid:
                try:
                    ex_run = self.get_run(existing_rid)
                    if (
                        ex_run
                        and ex_run.get("storyboard_ready")
                        and ex_run.get("storyboard_segments")
                        and str(ex_run.get("product_id") or "") == str(target_prod_chk.get("id") or "")
                        and str(ex_run.get("product_name") or "") == str(target_prod_chk.get("name") or "")
                    ):
                        return v_idx, ex_run
                except Exception:
                    pass
            vp_in = str(it_in.get("ref_video_path") or it_in.get("video_path") or it_in.get("share_url") or "").strip()
            item_script = str(it_in.get("customScript") or it_in.get("custom_script") or "").strip()
            eff_strat = "custom_script" if (item_script and script_strategy != "same_product_keep") else script_strategy
            run_built = self.build_shot_table(
                video_path=vp_in,
                product_id=product_id,
                clone_submode=clone_submode,
                script_strategy=eff_strat,
                custom_script=item_script,
                person_image=person_image,
                product_images=product_images,
                scene_image=scene_image,
                mask_image=mask_image,
                mention_prompt=mention_prompt,
                generate_previews=True,
                use_ai_redraw=False,
                image_engine=image_engine,
                image_profile_id=image_profile_id,
                vision_profile_id=vision_profile_id,
                rewrite_profile_id=rewrite_profile_id,
                style_instruction=style_instruction,
                persona_preset_id=persona_preset_id,
                replace_product=replace_product,
                trim_start_sec=trim_start_sec,
                trim_end_sec=trim_end_sec,
                fast_visual_stage=True,
            )
            return v_idx, run_built

        prep_done = 0
        with ThreadPoolExecutor(max_workers=prep_workers, thread_name_prefix="cv2-batch-prep") as prep_pool:
            fmap = {prep_pool.submit(_prep_one_video, idx, it): (idx, it) for idx, it in enumerate(valid_items)}
            for fut in as_completed(fmap):
                idx, it_meta = fmap[fut]
                prep_done += 1
                try:
                    _, r_obj = fut.result()
                    built_runs_by_idx[idx] = r_obj
                except Exception as p_exc:
                    item_errors.append({"index": idx, "id": it_meta.get("id", ""), "error": str(p_exc)})
                if on_progress:
                    on_progress({
                        "progress": int(8 + 20 * (prep_done / max(1, total_vids))),
                        "phase": f"已完成分镜拆解 {prep_done}/{total_vids} 条，准备启动多线程多账号并发生成对比图…",
                    })

        if not built_runs_by_idx:
            first_e = item_errors[0]["error"] if item_errors else "批量拆解分镜失败"
            raise RuntimeError(first_e)

        # Estimate total segments across all prepared runs to pick optimal multi-account worker count
        est_total_grids = 0
        runs_needing_cmp: list[tuple[int, dict[str, Any]]] = []
        for idx_r in sorted(built_runs_by_idx.keys()):
            ro = built_runs_by_idx[idx_r]
            if (not force_regenerate) and ro.get("storyboard_ready") and ro.get("storyboard_segments"):
                continue
            runs_needing_cmp.append((idx_r, ro))
            s_grps = self._group_shots_into_segments(list(ro.get("shots") or []), max_seg_sec=15.0)
            est_total_grids += max(1, len(s_grps))

        rec_c = (
            self.model_hub.recommend_image_concurrency(max(1, est_total_grids), preferred=image_engine, profile_id=image_profile_id)
            if hasattr(self.model_hub, "recommend_image_concurrency")
            else {"workers": min(max(1, est_total_grids), 4)}
        )
        global_workers = max(1, min(max(1, est_total_grids), int(rec_c.get("workers") or 4)))
        vid_parallel = max(1, min(len(runs_needing_cmp), global_workers)) if runs_needing_cmp else 1

        if runs_needing_cmp:
            if on_progress:
                on_progress({
                    "progress": 30,
                    "phase": f"共需生成 {est_total_grids} 张复刻对比图（{len(runs_needing_cmp)} 条视频），已启动 {global_workers} 线程多号并发…",
                })
            shared_img_sem = threading.BoundedSemaphore(global_workers)
            cmp_done_vids = 0
            cmp_done_imgs = 0
            cmp_lock = threading.Lock()

            def _on_batch_img_done() -> None:
                nonlocal cmp_done_imgs
                with cmp_lock:
                    cmp_done_imgs = min(max(1, est_total_grids), cmp_done_imgs + 1)
                    cur_im = cmp_done_imgs
                    cur_vd = cmp_done_vids
                if on_progress:
                    pct_im = int(30 + 64 * (cur_im / max(1, est_total_grids)))
                    on_progress({
                        "progress": min(95, pct_im),
                        "phase": f"多线程并发生成对比图中：已完成 {cur_im}/{est_total_grids} 张图（已完成视频 {cur_vd}/{len(runs_needing_cmp)} 条 · {global_workers} 路并发）…",
                    })

            def _gen_cmp_for_run(idx_v: int, r_in: dict[str, Any]) -> tuple[int, dict[str, Any]]:
                updated_r = self.generate_storyboard_comparison(
                    str(r_in["run_id"]),
                    image_engine=image_engine,
                    image_profile_id=image_profile_id,
                    force_regenerate=True,
                    image_semaphore=shared_img_sem,
                    on_image_done=_on_batch_img_done,
                )
                return idx_v, updated_r

            with ThreadPoolExecutor(max_workers=vid_parallel, thread_name_prefix="cv2-batch-grid") as grid_pool:
                gfuts = {grid_pool.submit(_gen_cmp_for_run, iv, rv): iv for iv, rv in runs_needing_cmp}
                for gfut in as_completed(gfuts):
                    iv = gfuts[gfut]
                    try:
                        _, final_run = gfut.result()
                        built_runs_by_idx[iv] = final_run
                        with cmp_lock:
                            cmp_done_vids += 1
                            cur_v_done = cmp_done_vids
                            cur_im_done = max(cmp_done_imgs, int(round(est_total_grids * (cur_v_done / max(1, len(runs_needing_cmp))))))
                        if on_progress:
                            pct_c = int(30 + 66 * (max(cur_im_done / max(1, est_total_grids), cur_v_done / max(1, len(runs_needing_cmp)))))
                            on_progress({
                                "progress": min(97, pct_c),
                                "phase": f"多线程并发生成批量对比图中：已完成 {cur_v_done}/{len(runs_needing_cmp)} 条视频（{cur_im_done}/{est_total_grids} 张图 · {global_workers} 路并发）…",
                            })
                    except Exception as g_exc:
                        item_errors.append({"index": iv, "id": valid_items[iv].get("id", ""), "error": str(g_exc)})

        out_items: list[dict[str, Any]] = []
        ok_runs = 0
        for idx_o, it_o in enumerate(valid_items):
            r_fin = built_runs_by_idx.get(idx_o)
            if r_fin and r_fin.get("storyboard_ready") and r_fin.get("storyboard_segments"):
                ok_runs += 1
                if it_o.get("id"):
                    try:
                        self._update_batch_item(str(it_o["id"]), run_id=str(r_fin["run_id"]), phase="对比图已就绪")
                    except Exception:
                        pass
                out_items.append({
                    "id": str(it_o.get("id") or ""),
                    "index": idx_o,
                    "ok": True,
                    "run": r_fin,
                })
            else:
                err_hit = next((e["error"] for e in item_errors if e.get("index") == idx_o), "生成对比图失败")
                out_items.append({
                    "id": str(it_o.get("id") or ""),
                    "index": idx_o,
                    "ok": False,
                    "error": err_hit,
                })

        if ok_runs <= 0:
            raise RuntimeError(item_errors[0]["error"] if item_errors else "批量生成复刻对比图失败")

        if on_progress:
            on_progress({"progress": 100, "phase": f"已完成 {ok_runs}/{total_vids} 条视频共 {est_total_grids} 张复刻对比图！"})
        return {
            "ok": True,
            "total_items": total_vids,
            "completed_items": ok_runs,
            "total_images": est_total_grids,
            "workers": global_workers,
            "items": out_items,
            "errors": item_errors,
        }

    def redraw_grid_cell(
        self,
        run_id: str,
        *,
        seg_index: int = 1,
        cell_index: int = 1,
        custom_hint: str = "",
        image_engine: str = "auto",
        image_profile_id: str = "",
        mask_data_url: str = "",
        base_source: str = "swapped",
        bind_product_ref: bool = True,
        custom_patch_image: str = "",
    ) -> dict[str, Any]:
        """Redraw a single `9:16` cell inside an existing `N×N` swapped storyboard grid — supporting BOTH
        interactive Circle/Brush Region Inpaint (`mask_data_url`, locking 100% of pixels outside the user's circle
        via feathered alpha compositing) AND full single-cell redraw — seamlessly stitching back into `swapped_grid_path`."""
        import io
        import cv2
        import numpy as np

        run = self.get_run(run_id)
        sb_segs = list(run.get("storyboard_segments") or [])
        if not sb_segs:
            raise ValueError("请先生成整版左右复刻对比图，再对单格进行局部重绘")

        s_idx_1 = max(1, int(seg_index or 1))
        seg_obj = next((sg for sg in sb_segs if int(sg.get("seg_index") or 1) == s_idx_1), sb_segs[0])
        cells = list(seg_obj.get("cells") or [])
        c_idx_1 = max(1, min(len(cells), int(cell_index or 1)))
        cell_obj = next((c for c in cells if int(c.get("cell_index") or 1) == c_idx_1), cells[c_idx_1 - 1])

        shots = list(run.get("shots") or [])
        sh_idx = max(0, min(len(shots) - 1, int(cell_obj.get("shot_index") or 0)))
        owner_sh = shots[sh_idx] if shots else {}

        prod = self._resolve_product(str(run.get("product_id") or ""))
        run["product_name"] = str(prod.get("name") or "").strip()
        pname = str(prod.get("name") or "").strip() or "目标商品"
        pkg_form = str(prod.get("package_form") or "").strip()
        pkg_note = f"（真实外观规格：{pkg_form}）" if pkg_form else ""
        is_dance_mode = str(run.get("clone_submode") or "").strip() == "dance_motion"
        eff_replace_prod = False if is_dance_mode else bool(run.get("replace_product", True))
        raw_prod_imgs_rc = [] if (not eff_replace_prod) else list(run.get("product_images") or self._extract_product_image_paths(prod))
        ascii_rc_dir = self._run_work_dir(run["run_id"]) / "ascii_refs"
        ascii_rc_dir.mkdir(parents=True, exist_ok=True)
        prod_imgs = [prepare_face_free_product_image(p_i, ascii_rc_dir) for p_i in raw_prod_imgs_rc if p_i]

        orig_cell_p = Path(str(cell_obj.get("orig_cell_path") or ""))
        swapped_cell_p = Path(str(cell_obj.get("swapped_cell_path") or ""))
        swapped_grid_p = Path(str(seg_obj.get("swapped_grid_path") or ""))
        if not orig_cell_p.is_file() or not swapped_grid_p.is_file():
            raise FileNotFoundError("未找到原格底图或复刻宫格母图，请点击「整版重生对比图」")

        work_dir = self._run_work_dir(run["run_id"])
        cells_dir = work_dir / "grid_cells"
        cells_dir.mkdir(parents=True, exist_ok=True)
        rev_now = int(time.time() * 1000)

        grid_cols = int(seg_obj.get("grid_cols") or 4)
        grid_rows = int(seg_obj.get("grid_rows") or 4)
        canvas_w, canvas_h = 1080, 1920
        cell_w = canvas_w // grid_cols
        cell_h = canvas_h // grid_rows
        r_pos, c_pos = divmod(c_idx_1 - 1, grid_cols)

        # Decode optional interactive Circle/Brush mask (`data:image/png;base64,...` or saved mask file)
        mask_work_w, mask_work_h = 540, 960
        user_mask_np: np.ndarray | None = None
        raw_mask_str = str(mask_data_url or "").strip()
        if raw_mask_str:
            if raw_mask_str.startswith("data:image/") and "," in raw_mask_str:
                m_bytes = base64.b64decode(raw_mask_str.split(",", 1)[1])
                m_pil = Image.open(io.BytesIO(m_bytes)).convert("RGBA")
            elif Path(raw_mask_str).is_file():
                m_pil = Image.open(raw_mask_str).convert("RGBA")
            else:
                raise ValueError("圈图遮罩格式无效，请在图片上重新涂抹圈选后再点击重绘")
            m_resized = m_pil.resize((mask_work_w, mask_work_h), Image.Resampling.BILINEAR)
            rgba_arr = np.array(m_resized, dtype=np.uint8)
            alpha_ch = rgba_arr[:, :, 3]
            if int(np.count_nonzero(alpha_ch > 18)) >= 24:
                user_mask_np = np.where(alpha_ch > 18, 255, 0).astype(np.uint8)

        no_face = bool(cell_obj.get("no_face"))
        scene_ctx = str(owner_sh.get("vlm_scene_desc") or owner_sh.get("context") or "").strip()
        act_str = str(owner_sh.get("action") or "自然展示细节").strip()
        if pname and pname not in {"目标商品", "该目标商品", "商品"}:
            for tok_rc in (f"「{pname}」", f"“{pname}”", pname):
                scene_ctx = scene_ctx.replace(tok_rc, "目标商品")
                act_str = act_str.replace(tok_rc, "目标商品")
        scene_ctx = re.sub(r"「[^」]{1,24}」", "目标商品", scene_ctx)
        act_str = re.sub(r"「[^」]{1,24}」", "目标商品", act_str)
        clean_user_hint = sanitize_natural_role_text(str(custom_hint or "").strip())

        temp_guide_files: list[Path] = []
        active_base_p = (
            swapped_cell_p
            if (str(base_source or "swapped").lower() != "orig" and swapped_cell_p.is_file())
            else orig_cell_p
        )

        if user_mask_np is not None:
            # Interactive Circle / Brush Region Inpaint Mode
            ys_nz, xs_nz = np.nonzero(user_mask_np > 0)
            x0_pct = max(0.0, 100.0 * float(xs_nz.min()) / mask_work_w)
            x1_pct = min(100.0, 100.0 * float(xs_nz.max()) / mask_work_w)
            y0_pct = max(0.0, 100.0 * float(ys_nz.min()) / mask_work_h)
            y1_pct = min(100.0, 100.0 * float(ys_nz.max()) / mask_work_h)

            with Image.open(active_base_p) as bim:
                base_540 = ImageOps.fit(bim.convert("RGB"), (mask_work_w, mask_work_h), method=Image.Resampling.LANCZOS)
            clean_base_jpg = cells_dir / f".tmp_inpaint_base_{rev_now}.jpg"
            circled_guide_jpg = cells_dir / f".tmp_inpaint_guide_{rev_now}.jpg"
            base_540.save(str(clean_base_jpg), format="JPEG", quality=93)

            guide_arr = np.array(base_540, dtype=np.uint8).copy()
            red_fill = np.array([244, 63, 94], dtype=np.float32)
            m_bool = user_mask_np > 0
            guide_arr[m_bool] = np.clip(guide_arr[m_bool].astype(np.float32) * 0.66 + red_fill * 0.34, 0, 255).astype(np.uint8)
            cnts_m, _ = cv2.findContours(user_mask_np, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(guide_arr, cnts_m, -1, (255, 24, 68), 3)
            Image.fromarray(guide_arr).save(str(circled_guide_jpg), format="JPEG", quality=92)
            temp_guide_files.extend([clean_base_jpg, circled_guide_jpg])

            patch_refs: list[str] = []
            custom_patch_p = Path(str(custom_patch_image or "").strip()) if str(custom_patch_image or "").strip() else None
            if custom_patch_p is not None and custom_patch_p.is_file():
                patch_refs.append(str(custom_patch_p.resolve()))
            elif bool(bind_product_ref) and prod_imgs:
                patch_refs.extend([p for p in prod_imgs[:1] if Path(p).is_file()])

            refs_cell = [str(clean_base_jpg), str(circled_guide_jpg), *patch_refs]
            face_rule = "【画面绝对禁止出现任何人物脸部】" if no_face else "圈选区域外的人物五官、穿搭、手势与环境背景必须与第一张底图 100% 像素级一致"
            if patch_refs:
                patch_label = "自定义替换参考图" if (custom_patch_p is not None and custom_patch_p.is_file()) else "商品实物参考原图"
                eff_inst = clean_user_hint or f"将红色圈选涂抹位置精准替换为第三张{patch_label}中的实物主体，自然贴合手部持握或桌面摆放透视与光影（外观与有无文字100%忠于第三张参考原图，严禁额外印字或贴标签）"
                cell_prompt = (
                    "生成一张 9:16 竖屏单画面（非宫格、无边框、无任何标题字幕水印）的 100% 纯真人实拍高清局部重绘摄影图：\n"
                    f"参考图绑定：第一张参考图为待局部修改的干净原图；第二张参考图中鲜红色涂抹圈选区域（位于画宽 {x0_pct:.0f}%–{x1_pct:.0f}%、画高 {y0_pct:.0f}%–{y1_pct:.0f}%）即为唯一需要重绘的目标位置；第三张参考图为{patch_label}！\n"
                    f"局部重绘要求：{eff_inst}！100%还原第三张参考原图的真实几何外形、颜色材质与表面原貌（若第三张参考原图无文字无标签则保持纯净无字，严禁在商品表面印制原图不存在的文字或贴纸）；"
                    f"【成片必须彻底消除第二张图上的鲜红色涂抹标记与红框，绝不允许残留任何红色涂鸦！】{face_rule}！"
                )
            else:
                eff_inst = clean_user_hint or "干净抹除红色圈选涂抹区域内的多余物体、残影或杂字，按周围纹理无缝还原真实自然背景"
                cell_prompt = (
                    "生成一张 9:16 竖屏单画面（非宫格、无边框、无任何标题字幕水印）的 100% 纯真人实拍高清局部修复摄影图：\n"
                    f"参考图绑定：第一张参考图为待局部修复的干净原图；第二张参考图中鲜红色涂抹圈选区域（位于画宽 {x0_pct:.0f}%–{x1_pct:.0f}%、画高 {y0_pct:.0f}%–{y1_pct:.0f}%）即为唯一需要修改的目标位置！\n"
                    f"局部修改要求：{eff_inst}！【成片必须彻底消除第二张图上的鲜红色涂抹标记与红框，绝不允许残留任何红色涂鸦！】{face_rule}！"
                )
        else:
            # Lean full single-cell redraw (omit giant 16-cell master PNG to prevent synchronous Cloudflare 524 timeouts)
            has_person_rc = bool(run.get("person_image") and Path(str(run["person_image"])).is_file())
            has_scene_rc = bool(run.get("scene_image") and Path(str(run["scene_image"])).is_file())
            refs_cell = [str(orig_cell_p)]
            picked_rc_prod = [p for p in prod_imgs[: (1 if (has_person_rc or has_scene_rc) else 2)] if Path(p).is_file()]
            refs_cell.extend(picked_rc_prod)
            prod_idx_rc = 2 if picked_rc_prod else 0
            person_idx_rc = 0
            if has_person_rc:
                refs_cell.append(str(run["person_image"]))
                person_idx_rc = len(refs_cell)
            scene_idx_rc = 0
            if has_scene_rc:
                refs_cell.append(str(run["scene_image"]))
                scene_idx_rc = len(refs_cell)

            hint_extra = f"；用户局部微调要求：{clean_user_hint}" if clean_user_hint else ""
            prod_swap_clause_rc = (
                f"仅将第一张图中的旧商品 1:1 原位替换为第 {prod_idx_rc} 张商品参考原图中的实物主体（外观与有无文字100%忠于第 {prod_idx_rc} 张参考原图，严禁额外印字或贴标签）"
                if prod_idx_rc > 0
                else "保持手部与桌面道具自然干净"
            )
            scene_clause_rc = (
                f"将环境背景替换为第 {scene_idx_rc} 张背景参考图中的真实空间环境"
                if scene_idx_rc > 0
                else f"保留真实清晰环境背景（{scene_ctx}）"
            )
            if no_face:
                cell_prompt = (
                    "生成一张 9:16 竖屏单画面（非宫格、无边框、无任何标题字幕水印）的 100% 纯真人实拍微距摄影图：\n"
                    "严格 1:1 像素级复刻第一张原片单帧参考图的俯拍/微距镜头角度、桌面非售卖道具与手部姿态，"
                    "【画面绝对禁止出现任何人物脸部】，"
                    f"{prod_swap_clause_rc}（{act_str}；{scene_clause_rc}{hint_extra}）！"
                )
            else:
                person_clause_rc = (
                    f"将第一张原片单帧中的人物替换为第 {person_idx_rc} 张人物参考图中的真实人物（100%还原第 {person_idx_rc} 张人物参考图的五官脸型、年龄、发型与穿搭，严禁沿用第一张原片旧人物长相）"
                    if person_idx_rc > 0
                    else "100%保留第一张原片单帧参考图中的人物真实五官发型穿搭"
                )
                cell_prompt = (
                    "生成一张 9:16 竖屏单画面（非宫格、无边框、无任何标题字幕水印）的 100% 纯真人实拍高清摄影图：\n"
                    f"严格 1:1 复刻第一张原片单帧参考图的镜头远近与身体姿态（{cell_obj.get('framing') or '原片构图'}），{person_clause_rc}，{scene_clause_rc}，"
                    f"按原图位置姿态（{act_str}{hint_extra}）{prod_swap_clause_rc}，"
                    "严禁出现多余旁人或任何屏幕字幕与编号！"
                )

        raw_cell_out = cells_dir / f"seg{s_idx_1:02d}_cell{c_idx_1:02d}_raw_{rev_now}.png"
        eff_cell_eng = str(image_engine or run.get("image_engine") or "auto").strip() or "auto"
        eff_cell_prof = str(image_profile_id if image_profile_id is not None and str(image_profile_id).strip() != "" else ("" if str(image_engine or "").strip() in {"codex_cli", "codex_cli_manual", "doubao_pool", "auto"} else (run.get("image_profile_id") or ""))).strip()
        cell_job_prefix = "inpaint" if user_mask_np is not None else "patch"
        try:
            last_cell_err: Exception | None = None
            for _cell_try in range(2):
                try:
                    _call_flex(
                        self.model_hub.generate_images_auto,
                        [{"id": f"{cell_job_prefix}_s{s_idx_1}_c{c_idx_1}", "prompt": cell_prompt, "refs": refs_cell[:4], "out": str(raw_cell_out)}],
                        preferred=eff_cell_eng,
                        profile_id=eff_cell_prof,
                        workers=1,
                    )
                    if raw_cell_out.is_file() and raw_cell_out.stat().st_size > 512:
                        last_cell_err = None
                        break
                except Exception as c_exc:
                    last_cell_err = c_exc
                    if _cell_try == 1:
                        raise
            if not raw_cell_out.is_file() or raw_cell_out.stat().st_size <= 512:
                raise RuntimeError(f"单格局部重绘未生成有效图像：{last_cell_err or '输出为空'}")

            with Image.open(raw_cell_out) as cim:
                raw_ai_rgb = cim.convert("RGB")
            raw_cell_out.unlink(missing_ok=True)

            if user_mask_np is not None:
                # Pixel-lock 100% of un-circled background/face pixels via dilated Gaussian-feathered alpha blend
                # directly against the lossless PNG master cell when `base_source != "orig"`, with multi-scale
                # crop alignment so 2:3 (`1024x1536` Codex CLI) or slightly shifted outputs snap to sub-pixel accuracy!
                if str(base_source or "swapped").lower() != "orig" and swapped_grid_p.is_file():
                    with Image.open(swapped_grid_p) as m_src_im:
                        m_fit = ImageOps.fit(m_src_im.convert("RGB"), (canvas_w, canvas_h), method=Image.Resampling.LANCZOS)
                        base_tile = m_fit.crop((c_pos * cell_w, r_pos * cell_h, (c_pos + 1) * cell_w, (r_pos + 1) * cell_h))
                else:
                    with Image.open(active_base_p) as base_tile_im:
                        base_tile = ImageOps.fit(base_tile_im.convert("RGB"), (cell_w, cell_h), method=Image.Resampling.LANCZOS)

                mask_small = cv2.resize(user_mask_np, (cell_w, cell_h), interpolation=cv2.INTER_LINEAR)
                dil_k = max(7, int(round(cell_w * 0.06)) | 1)
                blur_k = max(13, int(round(cell_w * 0.08)) | 1)
                dilated = cv2.dilate(mask_small, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dil_k, dil_k)), iterations=1)
                unmasked = dilated == 0
                base_arr = np.array(base_tile, dtype=np.float32)

                # Test 9:16 fit center + small X/Y shifts & 2:3 letterbox uncrop, picking lowest L1 error on unmasked background
                cand_tiles: list[Image.Image] = [
                    ImageOps.fit(raw_ai_rgb, (cell_w, cell_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
                ]
                rw_w, rw_h = raw_ai_rgb.size
                if abs((rw_w / max(1.0, float(rw_h))) - (cell_w / float(cell_h))) > 0.03:
                    for cx_f in (0.35, 0.5, 0.65):
                        for cy_f in (0.38, 0.5, 0.62):
                            cand_tiles.append(ImageOps.fit(raw_ai_rgb, (cell_w, cell_h), method=Image.Resampling.LANCZOS, centering=(cx_f, cy_f)))
                    # Also test full-height 9:16 center slice when a 2:3 generator padded side margins instead of cropping top/bottom
                    inner_w = int(round(rw_h * (cell_w / float(cell_h))))
                    if 32 < inner_w < rw_w:
                        x_pad = (rw_w - inner_w) // 2
                        cand_tiles.append(raw_ai_rgb.crop((x_pad, 0, x_pad + inner_w, rw_h)).resize((cell_w, cell_h), Image.Resampling.LANCZOS))

                if int(np.count_nonzero(unmasked)) >= 64 and len(cand_tiles) > 1:
                    best_tile = cand_tiles[0]
                    best_err = float("inf")
                    for ct in cand_tiles:
                        ct_arr = np.array(ct, dtype=np.float32)
                        err_l1 = float(np.mean(np.abs(ct_arr[unmasked] - base_arr[unmasked])))
                        if err_l1 < best_err:
                            best_err = err_l1
                            best_tile = ct
                    ai_tile = best_tile
                else:
                    ai_tile = cand_tiles[0]

                feathered = cv2.GaussianBlur(dilated.astype(np.float32) / 255.0, (blur_k, blur_k), 0)
                alpha_3 = np.clip(feathered[:, :, None], 0.0, 1.0)
                ai_arr = np.array(ai_tile, dtype=np.float32)
                comp_arr = np.clip(ai_arr * alpha_3 + base_arr * (1.0 - alpha_3), 0, 255).astype(np.uint8)
                patched_tile = Image.fromarray(comp_arr)
            else:
                ai_tile = ImageOps.fit(raw_ai_rgb, (cell_w, cell_h), method=Image.Resampling.LANCZOS)
                patched_tile = ai_tile
        finally:
            for tf in temp_guide_files:
                tf.unlink(missing_ok=True)
            raw_cell_out.unlink(missing_ok=True)

        dr_t = ImageDraw.Draw(patched_tile)
        dr_t.rectangle([0, 0, cell_w - 1, cell_h - 1], outline=(18, 22, 30), width=1)

        new_cell_jpg = cells_dir / f"seg{s_idx_1:02d}_swap_c{c_idx_1:02d}_r{rev_now}.jpg"
        patched_tile.save(str(new_cell_jpg), format="JPEG", quality=93)

        # Stitch patched tile seamlessly back into the master 1080x1920 `swapped_grid_path`!
        with Image.open(swapped_grid_p) as master_im:
            master_rgb = ImageOps.fit(master_im.convert("RGB"), (canvas_w, canvas_h), method=Image.Resampling.LANCZOS)
        master_rgb.paste(patched_tile, (c_pos * cell_w, r_pos * cell_h))
        master_rgb.save(str(swapped_grid_p), format="PNG")

        # Save previous `swapped_cell_path` into per-cell undo history stack (up to 5 snapshots) before overwriting!
        prev_hist = [p for p in (cell_obj.get("history_paths") or []) if p and Path(str(p)).is_file()]
        if swapped_cell_p.is_file() and str(swapped_cell_p.resolve()) not in prev_hist[-1:]:
            prev_hist.append(str(swapped_cell_p.resolve()))
        cell_obj["history_paths"] = prev_hist[-5:]
        cell_obj["can_undo"] = len(cell_obj["history_paths"]) > 0
        cell_obj["swapped_cell_path"] = str(new_cell_jpg.resolve())
        cell_obj["redraw_count"] = int(cell_obj.get("redraw_count") or 0) + 1
        cell_obj["inpainted"] = bool(user_mask_np is not None)
        seg_obj["rev"] = rev_now

        # Sync updated cell onto owning shot's `compare_cells`
        for sh_it in shots:
            c_arr = sh_it.get("compare_cells") or []
            for idx_cc, cc in enumerate(c_arr):
                if int(cc.get("seg_index") or 1) == s_idx_1 and int(cc.get("cell_index") or 0) == c_idx_1:
                    c_arr[idx_cc] = dict(cell_obj)
            if c_arr:
                mid_cc = c_arr[len(c_arr) // 2]
                sh_it["swapped_compare_path"] = mid_cc["swapped_cell_path"]
                sh_it["preview_frame_path"] = mid_cc["swapped_cell_path"]
                sh_it["ai_redrawn"] = True

        run["shots"] = shots
        run["storyboard_segments"] = sb_segs
        run["storyboard_rev"] = rev_now
        saved = self._save_run(run)
        return {
            "ok": True,
            "run_id": run["run_id"],
            "seg_index": s_idx_1,
            "cell_index": c_idx_1,
            "cell": cell_obj,
            "swapped_grid_path": str(swapped_grid_p.resolve()),
            "storyboard_rev": rev_now,
            "run": saved,
        }

    def undo_grid_cell(self, run_id: str, *, seg_index: int = 1, cell_index: int = 1) -> dict[str, Any]:
        """Instantly revert a single cell back to its previous `swapped_cell_path` before the last redraw and restitch `swapped_grid_path` in <30ms."""
        run = self.get_run(run_id)
        sb_segs = list(run.get("storyboard_segments") or [])
        if not sb_segs:
            raise ValueError("当前尚无复刻对比宫格记录")
        s_idx_1 = max(1, int(seg_index or 1))
        seg_obj = next((sg for sg in sb_segs if int(sg.get("seg_index") or 1) == s_idx_1), sb_segs[0])
        cells = list(seg_obj.get("cells") or [])
        c_idx_1 = max(1, min(len(cells), int(cell_index or 1)))
        cell_obj = next((c for c in cells if int(c.get("cell_index") or 1) == c_idx_1), cells[c_idx_1 - 1])
        hist = [p for p in (cell_obj.get("history_paths") or []) if p and Path(str(p)).is_file()]
        if not hist:
            raise ValueError("该格暂无可撤销的上一版重绘记录")

        prev_path = Path(hist.pop())
        swapped_grid_p = Path(str(seg_obj.get("swapped_grid_path") or ""))
        if not swapped_grid_p.is_file():
            raise FileNotFoundError("未找到复刻宫格母图")

        grid_cols = int(seg_obj.get("grid_cols") or 4)
        grid_rows = int(seg_obj.get("grid_rows") or 4)
        canvas_w, canvas_h = 1080, 1920
        cell_w = canvas_w // grid_cols
        cell_h = canvas_h // grid_rows
        r_pos, c_pos = divmod(c_idx_1 - 1, grid_cols)

        with Image.open(prev_path) as pim:
            restored_tile = ImageOps.fit(pim.convert("RGB"), (cell_w, cell_h), method=Image.Resampling.LANCZOS)
        with Image.open(swapped_grid_p) as master_im:
            master_rgb = ImageOps.fit(master_im.convert("RGB"), (canvas_w, canvas_h), method=Image.Resampling.LANCZOS)
        master_rgb.paste(restored_tile, (c_pos * cell_w, r_pos * cell_h))
        master_rgb.save(str(swapped_grid_p), format="PNG")

        rev_now = int(time.time() * 1000)
        cell_obj["history_paths"] = hist
        cell_obj["can_undo"] = len(hist) > 0
        cell_obj["swapped_cell_path"] = str(prev_path.resolve())
        cell_obj["redraw_count"] = max(0, int(cell_obj.get("redraw_count") or 1) - 1)
        seg_obj["rev"] = rev_now

        shots = list(run.get("shots") or [])
        for sh_it in shots:
            c_arr = sh_it.get("compare_cells") or []
            for idx_cc, cc in enumerate(c_arr):
                if int(cc.get("seg_index") or 1) == s_idx_1 and int(cc.get("cell_index") or 0) == c_idx_1:
                    c_arr[idx_cc] = dict(cell_obj)
            if c_arr:
                mid_cc = c_arr[len(c_arr) // 2]
                sh_it["swapped_compare_path"] = mid_cc["swapped_cell_path"]
                sh_it["preview_frame_path"] = mid_cc["swapped_cell_path"]

        run["shots"] = shots
        run["storyboard_segments"] = sb_segs
        run["storyboard_rev"] = rev_now
        saved = self._save_run(run)
        return {
            "ok": True,
            "run_id": run["run_id"],
            "seg_index": s_idx_1,
            "cell_index": c_idx_1,
            "cell": cell_obj,
            "swapped_grid_path": str(swapped_grid_p.resolve()),
            "storyboard_rev": rev_now,
            "run": saved,
        }

    # ==================== 8. Single-Video V2 Production & 8s ¥0 Recompose Snapshot ====================
    def _load_effective_settings(self, task_id: str = "", voice_id: str = "") -> dict[str, Any]:
        st = default_workspace_settings()
        ws = self.store.read("workspace-settings", {})
        if isinstance(ws, dict):
            for k, v in ws.items():
                if isinstance(v, dict) and isinstance(st.get(k), dict):
                    st[k].update(copy.deepcopy(v))
                else:
                    st[k] = copy.deepcopy(v)
        if task_id:
            t_idx = self.store.read("tasks-index", {})
            if isinstance(t_idx, dict):
                hit = next((x for x in (t_idx.get("items") or []) if isinstance(x, dict) and x.get("id") == task_id), None)
                if hit and isinstance(hit.get("settings"), dict):
                    for k, v in hit["settings"].items():
                        if isinstance(v, dict) and isinstance(st.get(k), dict):
                            st[k].update(copy.deepcopy(v))
                        else:
                            st[k] = copy.deepcopy(v)
        if voice_id:
            st["voice_id"] = voice_id
        st.setdefault("subtitle_enabled", True)
        return st

    def _synthesize_unified_narration(
        self,
        shots: list[dict[str, Any]],
        out_wav: Path,
        settings: dict[str, Any],
        voice_id: str,
        hotwords: str = "",
    ) -> tuple[Path, float, list[dict[str, Any]]]:
        lines = [strip_dialogue_speaker_tags(sanitize_natural_role_text(str(s.get("spoken_line") or ""))).strip() for s in shots]
        non_empty = [ln for ln in lines if ln]
        full_text = "，".join(non_empty).strip()
        out_wav.parent.mkdir(parents=True, exist_ok=True)

        if not full_text:
            total_d = max(2.0, sum(float(s.get("duration_sec") or 2.5) for s in shots))
            run_ffmpeg(
                ["-y", "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono:d={total_d:.3f}", "-c:a", "pcm_s16le", str(out_wav)],
                timeout=30.0,
            )
            return out_wav, total_d, []

        synth_fn = getattr(self.voice_hub, "synthesize_narration", None) or getattr(self.voice_hub, "synthesize", None)
        audio_dur = 0.0
        if callable(synth_fn):
            try:
                syn_res = _call_flex(
                    synth_fn,
                    full_text,
                    str(out_wav),
                    provider=str(settings.get("speech_provider") or "auto_qwen_or_edge"),
                    voice_id=voice_id or str(settings.get("voice_id") or "zh-CN-XiaoxiaoNeural"),
                    rate_pct=int(settings.get("tts_rate_pct", 15)),
                    trim_breath_pauses=bool(settings.get("trim_breath_pauses", True)),
                    max_pause_ms=int(settings.get("max_pause_ms", 140)),
                )
                if isinstance(syn_res, dict):
                    ap = Path(str(syn_res.get("audio_path") or syn_res.get("path") or out_wav))
                    if ap.is_file() and ap.resolve() != out_wav.resolve():
                        shutil.copy2(str(ap), str(out_wav))
                    audio_dur = float(syn_res.get("duration_sec") or syn_res.get("duration") or 0.0)
            except Exception:
                audio_dur = 0.0

        if not out_wav.is_file() or out_wav.stat().st_size < 128:
            est_d = max(2.0, round(len(re.sub(r"\s+", "", full_text)) / 4.3, 2))
            run_ffmpeg(
                ["-y", "-f", "lavfi", "-i", f"anullsrc=r=24000:cl=mono:d={est_d:.3f}", "-c:a", "pcm_s16le", str(out_wav)],
                timeout=30.0,
            )
            audio_dur = est_d
        elif audio_dur <= 0.05:
            audio_dur = max(1.0, float(probe_media(out_wav).get("duration") or 3.0))

        # Align crisp subtitles via VoiceHub Whisper aligner with deterministic proportional fallback
        cues: list[dict[str, Any]] = []
        if self.voice_hub is not None and hasattr(self.voice_hub, "align_subtitles"):
            try:
                raw_cues = _call_flex(
                    self.voice_hub.align_subtitles,
                    str(out_wav),
                    full_text,
                    model_name=str(settings.get("asr_model") or "base"),
                    hotwords=hotwords or str(settings.get("hotwords") or ""),
                    max_chars=int(settings.get("subtitle_max_chars") or 13),
                )
                if isinstance(raw_cues, list) and raw_cues:
                    for c in raw_cues:
                        if not isinstance(c, dict):
                            continue
                        txt = sanitize_natural_role_text(str(c.get("text") or "")).strip()
                        if not txt:
                            continue
                        st_c = float(c.get("start") if c.get("start") is not None else c.get("start_sec", 0.0))
                        ed_c = float(c.get("end") if c.get("end") is not None else c.get("end_sec", st_c + 1.0))
                        cues.append({
                            "start": round(st_c, 3),
                            "end": round(max(st_c + 0.18, ed_c), 3),
                            "start_sec": round(st_c, 3),
                            "end_sec": round(max(st_c + 0.18, ed_c), 3),
                            "text": txt,
                            "keywords": extract_selling_keywords(txt),
                        })
            except Exception:
                cues = []

        if not cues:
            max_cap = max(8, int(settings.get("subtitle_max_chars") or 13))
            clauses: list[str] = []
            for ln in non_empty:
                for sub_cl in re.split(r"[。！？!?；;，,、]+", ln):
                    sc = sub_cl.strip()
                    if not sc:
                        continue
                    while len(sc) > max_cap:
                        clauses.append(sc[:max_cap])
                        sc = sc[max_cap:]
                    if sc:
                        clauses.append(sc)
            total_c = max(1, sum(len(x) for x in clauses))
            cur_t = 0.0
            for cl in clauses:
                span = max(0.25, audio_dur * (len(cl) / total_c))
                ed_t = min(audio_dur, cur_t + span)
                cues.append({
                    "start": round(cur_t, 3),
                    "end": round(max(cur_t + 0.2, ed_t), 3),
                    "start_sec": round(cur_t, 3),
                    "end_sec": round(max(cur_t + 0.2, ed_t), 3),
                    "text": cl,
                    "keywords": extract_selling_keywords(cl),
                })
                cur_t = ed_t
            if cues:
                cues[-1]["end"] = round(audio_dur, 3)
                cues[-1]["end_sec"] = round(audio_dur, 3)

        return out_wav, audio_dur, cues

    @staticmethod
    def _render_ken_burns_clip(
        image_path: Path,
        out_mp4: Path,
        *,
        duration_sec: float,
        motion_idx: int,
        width: int,
        height: int,
        fps: int,
    ) -> Path:
        """Render a smooth SDR H.264 Ken-Burns motion clip over `image_path` with zero black borders."""
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        dur = max(0.6, round(float(duration_sec), 3))
        frames = max(12, int(round(dur * fps)))
        kb_w = (int(round(width * 1.16)) // 2) * 2
        kb_h = (int(round(height * 1.16)) // 2) * 2
        z_step = round(0.12 / max(12, frames), 6)
        mode = motion_idx % 4
        if mode == 0:
            zp = f"zoompan=z='min(zoom+{z_step:.6f},1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        elif mode == 1:
            zp = f"zoompan=z='1.08':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(on/{frames})':d={frames}:s={width}x{height}:fps={fps}"
        elif mode == 2:
            zp = f"zoompan=z='if(eq(on,1),1.12,max(1.0,zoom-{z_step:.6f}))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        else:
            zp = f"zoompan=z='1.08':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{frames})':d={frames}:s={width}x{height}:fps={fps}"

        vf = (
            f"scale={kb_w}:{kb_h}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={kb_w}:{kb_h},{zp},setsar=1,format=yuv420p"
        )
        encoded = False
        for use_gpu in (True, False) if detect_nvenc() else (False,):
            res = run_ffmpeg(
                [
                    "-y",
                    "-i", str(image_path),
                    "-vf", vf,
                    "-t", f"{dur:.3f}",
                    *video_encode_args(prefer_gpu=use_gpu, quality_enhance=False, fast_slice=True),
                    "-an",
                    *SDR_COLOR_TAGS,
                    "-movflags", "+faststart",
                    str(out_mp4),
                ],
                timeout=120.0,
                check=False,
            )
            if res.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 256:
                encoded = True
                break
        if not encoded:
            raise RuntimeError(f"Ken-Burns 镜头动态渲染失败：{image_path.name}")
        return out_mp4

    @staticmethod
    def _group_shots_into_segments(shots: list[dict[str, Any]], max_seg_sec: float = 15.0) -> list[list[dict[str, Any]]]:
        """Group consecutive shots into `4..15s` H3 video segments with container-frame tolerance (`+0.48s`)
        so a trimmed `0.0–15.0s` clip (`15.02s–15.45s` actual packet duration) stays ONE coherent 15s `4×4` segment."""
        slack = 0.48 if max_seg_sec >= 14.5 else 0.15
        eff_limit = max_seg_sec + slack

        norm_shots: list[dict[str, Any]] = []
        for sh_in in shots:
            d_in = max(0.8, float(sh_in.get("render_duration_sec") or sh_in.get("duration_sec") or 2.5))
            if d_in > eff_limit:
                n_sub = max(2, int(math.ceil((d_in - 0.35) / max(4.0, max_seg_sec))))
                sub_d = d_in / float(n_sub)
                st_0 = float(sh_in.get("start_sec") or 0.0)
                ed_0 = float(sh_in.get("end_sec") or (st_0 + d_in))
                sp_txt = str(sh_in.get("spoken_line") or "").strip()
                sp_cls = [c.strip() for c in re.split(r"(?<=[，,。！？!?；;])", sp_txt) if c.strip()] if sp_txt else []
                for si in range(n_sub):
                    s_cp = copy.deepcopy(sh_in)
                    s_st = round(st_0 + si * sub_d, 3)
                    s_ed = round(ed_0 if si == n_sub - 1 else (st_0 + (si + 1) * sub_d), 3)
                    s_len = round(max(0.8, s_ed - s_st), 3)
                    s_cp["start_sec"] = s_st
                    s_cp["end_sec"] = s_ed
                    s_cp["duration_sec"] = s_len
                    s_cp["render_duration_sec"] = s_len
                    if sp_cls:
                        lo_i = int(round(len(sp_cls) * si / n_sub))
                        hi_i = int(round(len(sp_cls) * (si + 1) / n_sub))
                        s_cp["spoken_line"] = "".join(sp_cls[lo_i:hi_i]).strip(" ，,")
                    norm_shots.append(s_cp)
            else:
                norm_shots.append(sh_in)

        total_all = sum(max(0.8, float(s.get("duration_sec") or 2.5)) for s in norm_shots)
        if norm_shots and total_all <= eff_limit:
            return [list(norm_shots)]

        groups: list[list[dict[str, Any]]] = []
        cur_grp: list[dict[str, Any]] = []
        cur_dur = 0.0
        for sh in norm_shots:
            d = max(0.8, float(sh.get("duration_sec") or 2.5))
            if cur_grp and (cur_dur + d > eff_limit) and cur_dur >= 4.0:
                groups.append(cur_grp)
                cur_grp = [sh]
                cur_dur = d
            else:
                cur_grp.append(sh)
                cur_dur += d
        if cur_grp:
            if groups and cur_dur < 4.0 and (sum(float(x["duration_sec"]) for x in groups[-1]) + cur_dur) <= eff_limit:
                groups[-1].extend(cur_grp)
            else:
                groups.append(cur_grp)
        return groups

    def _persist_recompose_snapshots(
        self,
        *,
        run_id: str,
        task_id: str,
        prod: dict[str, Any],
        timeline_clips: list[dict[str, Any]],
        final_mp4: Path,
        narration_wav: Path | None,
        cues: list[dict[str, Any]],
        settings: dict[str, Any],
        subtitle_masks: list[dict[str, Any]] | None = None,
    ) -> None:
        """Persist 8-second `¥0` polish snapshot for BOTH `task_recompose_output(run_id=...)`
        (`CloneStudio`) AND `task_recompose_output(task_id=...)` (`RemixEngine` recompose-cache)."""
        audio_str = str(narration_wav.resolve()) if (narration_wav and narration_wav.is_file()) else ""

        # 1) Save CloneStudio run record so `clone_studio.recompose_from_cached_segments(run_id)` works seamlessly
        cs_segments: list[dict[str, Any]] = []
        for idx, cl in enumerate(timeline_clips):
            vp = str(cl.get("path") or cl.get("video_path") or "")
            dur = float(cl.get("duration") or cl.get("duration_sec") or 4.0)
            cs_segments.append({
                "segment_index": idx,
                "duration_sec": dur,
                "actual_duration_sec": dur,
                "raw_video_path": vp,
            })
        cs_settings = copy.deepcopy(settings)
        cs_settings.setdefault("clone", {})["voice_mode"] = "full_tts_unified" if audio_str else "h3_native_plus_tts"
        cs_record = {
            "ok": True,
            "run_id": run_id,
            "product_id": prod["id"],
            "product_name": prod["name"],
            "submode": "video_clone_v2",
            "status": "completed",
            "cache_retained": True,
            "cache_dir": str(self._run_work_dir(run_id)),
            "settings": cs_settings,
            "outputs": [str(final_mp4)],
            "variants": [
                {
                    "variant_index": 0,
                    "title": f"{str(prod.get('name') or '').strip() or '目标商品'} · V2复刻",
                    "segments": cs_segments,
                    "cached_subtitles": copy.deepcopy(cues),
                    "cached_subtitle_masks": copy.deepcopy(subtitle_masks or []),
                    "cached_unified_wav": audio_str,
                    "output_path": str(final_mp4),
                }
            ],
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        try:
            self.clone_studio.save_run(cs_record)
        except Exception:
            pass

        # 2) Save task-keyed `recompose-cache/<task_id>/snapshot.json` when `task_id` is given
        if task_id:
            safe_tid = re.sub(r"[^A-Za-z0-9._\-]", "_", str(task_id).strip()) or "default"
            cdir = self.store.root / "recompose-cache" / safe_tid
            cdir.mkdir(parents=True, exist_ok=True)
            for old_f in cdir.glob("clip_*"):
                old_f.unlink(missing_ok=True)
            persisted_clips: list[dict[str, Any]] = []
            for idx, cl in enumerate(timeline_clips):
                src_p = Path(str(cl.get("path") or cl.get("video_path") or ""))
                if not src_p.is_file():
                    continue
                cp_item = copy.deepcopy(cl)
                dst_cp = cdir / f"clip_{idx + 1:03d}{src_p.suffix.lower()}"
                if src_p.resolve() != dst_cp.resolve():
                    shutil.copy2(str(src_p), str(dst_cp))
                cp_item["path"] = str(dst_cp)
                cp_item["video_path"] = str(dst_cp)
                persisted_clips.append(cp_item)

            saved_aud = ""
            if audio_str and Path(audio_str).is_file():
                dst_a = cdir / f"narration{Path(audio_str).suffix.lower()}"
                if Path(audio_str).resolve() != dst_a.resolve():
                    shutil.copy2(audio_str, str(dst_a))
                saved_aud = str(dst_a)

            atomic_json(
                cdir / "snapshot.json",
                {
                    "cache_key": task_id,
                    "run_id": run_id,
                    "output_path": str(final_mp4),
                    "audio_path": saved_aud,
                    "clips": persisted_clips,
                    "subtitles": copy.deepcopy(cues),
                    "subtitle_masks": copy.deepcopy(subtitle_masks or []),
                    "old_title_blur_window": None,
                    "settings": copy.deepcopy(settings),
                    "updated_at": now_iso(),
                },
            )

    @staticmethod
    def _is_shot_macro_no_face(sh: dict[str, Any]) -> bool:
        """Unified detector for no-face macro/product cutaway shots across both forensic `build_shot_table`
        (`faces_count_est == 0` / `_is_no_face_closeup_shot`) and explicit `person_count` / human-host overrides."""
        if not isinstance(sh, dict):
            return False
        if sh.get("person_count") is not None:
            return int(sh.get("person_count")) <= 0
        subj = str(sh.get("vlm_subject_desc") or sh.get("subject") or "")
        if (
            not bool(sh.get("lock_real_product"))
            and any(p in subj for p in ("博主", "主播", "宝妈", "主讲", "女士", "男士", "小哥", "姑娘", "达人"))
            and not any(nf in subj for nf in ("无人物", "无人脸", "纯手部"))
        ):
            return False
        if sh.get("faces_count_est") is not None and int(sh.get("faces_count_est")) <= 0:
            return True
        return bool(_is_no_face_closeup_shot(sh))

    @staticmethod
    def _resolve_cell_local_shot_idx(cm: dict[str, Any], grp: list[dict[str, Any]]) -> int:
        """Map a storyboard cell record back to its 0-based index inside `grp` (`0 .. len(grp)-1`)."""
        if not grp:
            return -1
        if cm.get("shot_local_idx") is not None:
            l_i = int(cm["shot_local_idx"])
            if 0 <= l_i < len(grp):
                return l_i
        if cm.get("shot_index") is not None:
            want_g = int(cm["shot_index"])
            for idx_g, s_g in enumerate(grp):
                g_cand = int(s_g.get("shot_index") if s_g.get("shot_index") is not None else (int(s_g.get("index") or (idx_g + 1)) - 1))
                if g_cand == want_g:
                    return idx_g
        if cm.get("ts") is not None:
            ts_v = float(cm["ts"])
            for idx_t, s_t in enumerate(grp):
                st_t = float(s_t.get("start_sec") or 0.0)
                ed_t = float(s_t.get("end_sec") or (st_t + float(s_t.get("duration_sec") or 2.0)))
                if st_t - 0.10 <= ts_v <= ed_t + 0.10:
                    return idx_t
        return -1

    def _extract_seedance_sitting_anchors(
        self,
        *,
        grp: list[dict[str, Any]],
        confirmed_seg: dict[str, Any] | None,
        clean_layout_path: Path | None,
        swapped_grid_path: Path | None,
        lead_preview: str,
        out_dir: Path,
        seg_idx: int,
    ) -> tuple[str, str]:
        """Popost `sitting.ts`: extract full-frame `9:16` (`1080x1920`) host sitting anchor(s) rather than feeding
        a `4x4` 16-grid mosaic as `first_frame` to Doubao Seedance."""
        out_dir.mkdir(parents=True, exist_ok=True)
        lead_out = out_dir / f"seg{seg_idx + 1:02d}_sitting_lead.png"
        mid_out = out_dir / f"seg{seg_idx + 1:02d}_sitting_mid.png"

        # Fast-path: if `swapped_grid_path` is ALREADY a dedicated single-frame 9:16 sitting portrait (not an N×N grid), use it directly!
        if swapped_grid_path is not None and swapped_grid_path.is_file() and "sitting_direct" in swapped_grid_path.stem.lower():
            from PIL import ImageFilter, ImageOps
            with Image.open(swapped_grid_path) as d_im:
                fitted_d = ImageOps.fit(d_im.convert("RGB"), (1080, 1920), method=Image.Resampling.LANCZOS)
                fitted_d.save(str(lead_out), format="PNG")
            return str(lead_out.resolve()), ""

        grid_cols = int((confirmed_seg or {}).get("grid_cols") or 0)
        grid_rows = int((confirmed_seg or {}).get("grid_rows") or 0)
        if (grid_cols <= 0 or grid_rows <= 0) and clean_layout_path is not None:
            meta_p = Path(f"{clean_layout_path}.meta.json")
            if meta_p.is_file():
                try:
                    m_obj = json.loads(meta_p.read_text(encoding="utf-8"))
                    grid_cols = int(m_obj.get("grid_n") or 4)
                    grid_rows = grid_cols
                except Exception:
                    pass
        if grid_cols <= 0 or grid_rows <= 0:
            dur_sum = sum(float(s.get("render_duration_sec") or s.get("duration_sec") or 2.0) for s in grp)
            grid_cols = grid_rows = (3 if dur_sum <= 9.5 else 4)

        host_cells: list[tuple[int, str, Path]] = []
        cells_meta = list((confirmed_seg or {}).get("cells") or [])
        if cells_meta:
            for cm in cells_meta:
                if not isinstance(cm, dict):
                    continue
                sh_i = self._resolve_cell_local_shot_idx(cm, grp)
                if sh_i < 0:
                    continue
                sh_obj = grp[sh_i]
                cell_nf = bool(cm.get("no_face")) or self._is_shot_macro_no_face(sh_obj)
                sw_p = Path(str(cm.get("swapped_cell_path") or ""))
                if (not cell_nf) and sw_p.is_file():
                    host_cells.append((sh_i, str(cm.get("framing") or sh_obj.get("shot_scale") or sh_obj.get("shot_type") or ""), sw_p))

        if not host_cells and swapped_grid_path is not None and swapped_grid_path.is_file():
            try:
                with Image.open(swapped_grid_path) as g_im:
                    g_rgb = g_im.convert("RGB")
                    gw, gh = g_rgb.size
                    cw, ch = max(16, gw // grid_cols), max(16, gh // grid_rows)
                    total_c = grid_cols * grid_rows
                    total_d = max(0.5, sum(float(s.get("render_duration_sec") or s.get("duration_sec") or 2.0) for s in grp))
                    for c_i in range(total_c):
                        t_probe = ((c_i + 0.5) / total_c) * total_d
                        acc = 0.0
                        sh_i = 0
                        for idx_s, s_o in enumerate(grp):
                            acc += float(s_o.get("render_duration_sec") or s_o.get("duration_sec") or 2.0)
                            if t_probe <= acc or idx_s == len(grp) - 1:
                                sh_i = idx_s
                                break
                        sh_obj = grp[sh_i]
                        if not self._is_shot_macro_no_face(sh_obj):
                            r_i, col_i = divmod(c_i, grid_cols)
                            crop_p = out_dir / f"_tmp_host_cell_{seg_idx + 1:02d}_{c_i + 1:02d}.png"
                            cell_crop = g_rgb.crop((col_i * cw, r_i * ch, min(gw, (col_i + 1) * cw), min(gh, (r_i + 1) * ch)))
                            cell_crop.save(str(crop_p), format="PNG")
                            host_cells.append((sh_i, str(sh_obj.get("shot_scale") or sh_obj.get("shot_type") or ""), crop_p))
            except Exception:
                pass

        def _upscale_anchor(src_path: Path, dst_path: Path) -> str:
            from PIL import ImageFilter, ImageOps
            with Image.open(src_path) as im_s:
                fitted = ImageOps.fit(im_s.convert("RGB"), (1080, 1920), method=Image.Resampling.LANCZOS)
                sharpened = fitted.filter(ImageFilter.UnsharpMask(radius=1.2, percent=95, threshold=3))
                sharpened.save(str(dst_path), format="PNG")
            return str(dst_path.resolve())

        if host_cells:
            lead_src = host_cells[0][2]
            lead_anchor = _upscale_anchor(lead_src, lead_out)
            lead_sh_i, lead_st, _ = host_cells[0]
            mid_anchor = ""
            for sh_i, st_lbl, cp_p in host_cells[1:]:
                if sh_i != lead_sh_i and (st_lbl != lead_st or sh_i >= lead_sh_i + 2):
                    mid_anchor = _upscale_anchor(cp_p, mid_out)
                    break
            return lead_anchor, mid_anchor

        # Fallback: single full-frame preview anchor (guaranteed 9:16 single portrait, never 4x4 grid)
        lp = Path(lead_preview)
        if lp.is_file():
            return _upscale_anchor(lp, lead_out), ""
        return lead_preview, ""

    def _overlay_popost_macro_broll_hardcuts(
        self,
        *,
        master_mp4: Path,
        grp: list[dict[str, Any]],
        seg_offset_sec: float,
        target_seg_dur: float,
        confirmed_seg: dict[str, Any] | None,
        clean_layout_path: Path | None,
        prod_imgs: list[str],
        prod_name: str,
        work_dir: Path,
        seg_idx: int,
        width: int,
        height: int,
        fps: int,
    ) -> dict[str, Any]:
        """Popost `takes.ts` + `speech-lock.ts` + `Real Picture First`:
        Keep the master continuous lip-sync speaking take audio 100% locked while cutting in crisp `1080x1920`
        real-product macro B-Roll clips at the exact reference shot timestamps `[rel_st, rel_ed]`."""
        m_info = probe_media(master_mp4)
        master_dur = max(1.0, float(m_info.get("duration") or target_seg_dur))
        has_host_shot = any(not self._is_shot_macro_no_face(s) for s in grp)
        raw_grp_sum = max(0.5, sum(max(0.4, float(s.get("render_duration_sec") or s.get("duration_sec") or 1.5)) for s in grp))
        t_scale = master_dur / raw_grp_sum

        # Resolve clean original & swapped cell crops + user manual redraw flags by local shot index
        orig_cell_by_shot: dict[int, Path] = {}
        swapped_cell_by_shot: dict[int, Path] = {}
        user_edited_shots: set[int] = set()
        for cm in list((confirmed_seg or {}).get("cells") or []):
            if not isinstance(cm, dict):
                continue
            sh_i = self._resolve_cell_local_shot_idx(cm, grp)
            if sh_i < 0:
                continue
            oc_p = Path(str(cm.get("orig_cell_path") or ""))
            sw_p = Path(str(cm.get("swapped_cell_path") or ""))
            is_user_mod = bool(cm.get("inpainted")) or int(cm.get("redraw_count") or 0) > 0
            if sh_i not in orig_cell_by_shot and oc_p.is_file():
                orig_cell_by_shot[sh_i] = oc_p
            if sw_p.is_file() and (sh_i not in swapped_cell_by_shot or is_user_mod):
                swapped_cell_by_shot[sh_i] = sw_p
            if is_user_mod:
                user_edited_shots.add(sh_i)

        if not orig_cell_by_shot and clean_layout_path is not None and clean_layout_path.is_file():
            try:
                gn = 3 if raw_grp_sum <= 9.5 else 4
                meta_p = Path(f"{clean_layout_path}.meta.json")
                if meta_p.is_file():
                    gn = int(json.loads(meta_p.read_text(encoding="utf-8")).get("grid_n") or gn)
                with Image.open(clean_layout_path) as cl_im:
                    cl_rgb = cl_im.convert("RGB")
                    gw, gh = cl_rgb.size
                    cw, ch = max(16, gw // gn), max(16, gh // gn)
                    tot_c = gn * gn
                    tmp_cdir = work_dir / "broll_ref_cells"
                    tmp_cdir.mkdir(parents=True, exist_ok=True)
                    for c_i in range(tot_c):
                        t_p = ((c_i + 0.5) / tot_c) * raw_grp_sum
                        acc = 0.0
                        sh_i = 0
                        for idx_s, s_o in enumerate(grp):
                            acc += max(0.4, float(s_o.get("render_duration_sec") or s_o.get("duration_sec") or 1.5))
                            if t_p <= acc or idx_s == len(grp) - 1:
                                sh_i = idx_s
                                break
                        if sh_i not in orig_cell_by_shot:
                            r_i, col_i = divmod(c_i, gn)
                            cp_dst = tmp_cdir / f"seg{seg_idx + 1:02d}_shot{sh_i + 1:02d}_orig.png"
                            cl_rgb.crop((col_i * cw, r_i * ch, min(gw, (col_i + 1) * cw), min(gh, (r_i + 1) * ch))).save(str(cp_dst), format="PNG")
                            orig_cell_by_shot[sh_i] = cp_dst
            except Exception:
                pass

        broll_dir = work_dir / "broll_cutaways"
        broll_dir.mkdir(parents=True, exist_ok=True)
        cutaways: list[dict[str, Any]] = []
        hard_cuts: list[float] = []
        rel_cursor = 0.0

        for sh_idx, sh in enumerate(grp):
            sh_d = max(0.45, float(sh.get("render_duration_sec") or sh.get("duration_sec") or 1.5) * t_scale)
            rel_st = round(rel_cursor, 3)
            rel_ed = round(min(master_dur, rel_cursor + sh_d), 3)
            rel_cursor = rel_ed
            if sh_idx > 0 and rel_st > 0.12:
                hard_cuts.append(round(seg_offset_sec + rel_st, 3))

            is_no_face_sh = self._is_shot_macro_no_face(sh)
            is_macro_cutaway = bool(
                has_host_shot
                and len(grp) >= 2
                and (is_no_face_sh or (bool(sh.get("lock_real_product")) and "特写" in str(sh.get("shot_scale") or sh.get("shot_type") or "")))
                and (rel_ed - rel_st) >= 0.45
            )
            if not is_macro_cutaway:
                continue

            ref_crop = orig_cell_by_shot.get(sh_idx)
            if ref_crop is None or not ref_crop.is_file():
                des_p = Path(str(sh.get("desensitized_frame_path") or sh.get("orig_keyframe_path") or sh.get("preview_frame_path") or ""))
                ref_crop = des_p if des_p.is_file() else None
            if ref_crop is None:
                continue

            swapped_crop = swapped_cell_by_shot.get(sh_idx)
            subj_s = str(sh.get("vlm_subject_desc") or sh.get("subject") or "")
            is_pure_cup_prop = (not bool(sh.get("lock_real_product"))) and ("杯" in subj_s) and not any(
                pk in subj_s for pk in ("盒", "罐", "瓶", "袋", "包装", "字帖", "书")
            )
            # Respect user's manual Stage 2 circle-inpaint / cell redraw, and rotate across uploaded product angles!
            user_hand_tuned = (sh_idx in user_edited_shots) and (swapped_crop is not None and swapped_crop.is_file())
            picked_prod_img = prod_imgs[len(cutaways) % len(prod_imgs)] if prod_imgs else None
            broll_png = broll_dir / f"seg{seg_idx + 1:02d}_shot{sh_idx + 1:02d}_broll.png"
            broll_mp4 = broll_dir / f"seg{seg_idx + 1:02d}_shot{sh_idx + 1:02d}_broll.mp4"
            build_real_product_locked_broll_frame(
                swapped_cell_path=swapped_crop,
                orig_cell_path=ref_crop,
                product_image_path=picked_prod_img,
                out_png=broll_png,
                lock_real_label=bool(picked_prod_img and (not is_pure_cup_prop) and (not user_hand_tuned)),
                width=width,
                height=height,
            )
            clip_dur = round(max(0.45, rel_ed - rel_st), 3)
            self._render_ken_burns_clip(
                broll_png,
                broll_mp4,
                duration_sec=clip_dur,
                motion_idx=sh_idx + seg_idx * 5,
                width=width,
                height=height,
                fps=fps,
            )
            if broll_mp4.is_file() and broll_mp4.stat().st_size > 512:
                cutaways.append({
                    "segment_index": seg_idx,
                    "shot_local_idx": sh_idx,
                    "shot_id": sh.get("shot_id", sh_idx + 1),
                    "rel_start_sec": rel_st,
                    "rel_end_sec": rel_ed,
                    "timeline_start_sec": round(seg_offset_sec + rel_st, 3),
                    "timeline_end_sec": round(seg_offset_sec + rel_ed, 3),
                    "duration_sec": clip_dur,
                    "image_path": str(broll_png.resolve()),
                    "clip_path": str(broll_mp4.resolve()),
                    "label": f"镜头#{sh.get('shot_id', sh_idx + 1)} 真品微距特写 ({prod_name[:12]})",
                })

        if not cutaways:
            return {
                "composed_mp4": str(master_mp4),
                "master_mp4": str(master_mp4),
                "broll_cutaways": [],
                "hard_cuts_sec": hard_cuts,
            }

        composed_out = work_dir / "segments" / f"popost_nle_seg_{seg_idx + 1:02d}.mp4"
        composed_out.parent.mkdir(parents=True, exist_ok=True)
        ff_args: list[str] = ["-y", "-i", str(master_mp4)]
        fc_parts: list[str] = [
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps={fps},format=yuv420p[v0]"
        ]
        prev_v = "v0"
        for c_i, cw_item in enumerate(cutaways):
            inp_idx = c_i + 1
            st_f = float(cw_item["rel_start_sec"])
            ed_f = float(cw_item["rel_end_sec"])
            ff_args.extend(["-i", str(cw_item["clip_path"])])
            fc_parts.append(
                f"[{inp_idx}:v]scale={width}:{height},setsar=1,fps={fps},format=yuv420p,"
                f"setpts=PTS+{st_f:.3f}/TB[bv{c_i}]"
            )
            nxt_v = f"vo{c_i}"
            fc_parts.append(
                f"[{prev_v}][bv{c_i}]overlay=0:0:eof_action=pass:enable='between(t,{st_f:.3f},{ed_f:.3f})'[{nxt_v}]"
            )
            prev_v = nxt_v

        has_aud = bool(m_info.get("has_audio"))
        ff_args.extend(["-filter_complex", ";".join(fc_parts), "-map", f"[{prev_v}]"])
        if has_aud:
            ff_args.extend(["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k"])
        else:
            ff_args.append("-an")
        ff_args.extend([
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-t", f"{master_dur:.3f}",
            str(composed_out),
        ])
        res_ov = run_ffmpeg(ff_args, timeout=120.0, check=False)
        if res_ov.returncode == 0 and composed_out.is_file() and composed_out.stat().st_size > 1024:
            return {
                "composed_mp4": str(composed_out.resolve()),
                "master_mp4": str(master_mp4.resolve()),
                "broll_cutaways": cutaways,
                "hard_cuts_sec": hard_cuts,
            }
        return {
            "composed_mp4": str(master_mp4),
            "master_mp4": str(master_mp4),
            "broll_cutaways": [],
            "hard_cuts_sec": hard_cuts,
        }

    def _extract_ref_instrumental_bgm_stem(self, ref_video_path: str | Path, out_wav: Path) -> str:
        """Popost `sound/unmix.ts` local zero-dependency stem separator: suppress center-panned mono speech
        while retaining stereo side-channel instrumental ambience for `clone_keep_ref_bgm`."""
        vp = Path(ref_video_path)
        if not vp.is_file():
            return ""
        info = probe_media(vp)
        if not bool(info.get("has_audio")):
            return ""
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        res = run_ffmpeg(
            [
                "-y", "-i", str(vp),
                "-vn",
                "-af", "aformat=channel_layouts=stereo,pan=stereo|c0=0.5*c0-0.5*c1|c1=0.5*c1-0.5*c0,highpass=f=75,lowpass=f=11000,volume=1.75",
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                str(out_wav),
            ],
            timeout=45.0,
            check=False,
        )
        if res.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 1024:
            # Verify side-channel isn't pure digital silence (dual-mono source fallback)
            try:
                import wave
                import array
                with wave.open(str(out_wav), "rb") as wf:
                    raw_b = wf.readframes(min(wf.getnframes(), 44100 * 4))
                    samples = array.array("h", raw_b)
                    peak = max((abs(int(x)) for x in samples), default=0)
                if peak < 180:
                    # Dual-mono source: apply gentle vocal-band notch (350Hz-3400Hz attenuation) instead
                    run_ffmpeg(
                        [
                            "-y", "-i", str(vp),
                            "-vn",
                            "-af", "equalizer=f=900:t=o:w=2.2:g=-14,equalizer=f=2200:t=o:w=1.8:g=-14,lowpass=f=9500,volume=0.45",
                            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                            str(out_wav),
                        ],
                        timeout=45.0,
                        check=False,
                    )
            except Exception:
                pass
            return str(out_wav.resolve()) if out_wav.is_file() else ""
        return ""

    @staticmethod
    def detect_local_jianying_draft_root() -> str:
        """Auto-discover local Windows Jianying Pro (`剪映专业版`) draft root directory when installed."""
        local_app = os.environ.get("LOCALAPPDATA") or ""
        if local_app:
            jy_user = Path(local_app) / "JianyingPro" / "User Data"
            meta_cfg = jy_user / "Config" / "root_meta_info.json"
            if meta_cfg.is_file():
                try:
                    obj = json.loads(meta_cfg.read_text(encoding="utf-8"))
                    custom_p = str(obj.get("draft_fold_path") or "").strip()
                    if custom_p and Path(custom_p).is_dir():
                        return str(Path(custom_p).resolve())
                except Exception:
                    pass
            default_proj = jy_user / "Projects" / "com.lveditor.draft"
            if default_proj.is_dir():
                return str(default_proj.resolve())
        return ""

    def export_clone_v2_jianying_draft(
        self,
        *,
        run_id: str,
        draft_root: str = "",
        auto_detect_jianying: bool = True,
    ) -> dict[str, Any]:
        """Popost `video-draft-export.md` 4-Track Layered Jianying Pro Draft Exporter:
        Exports editable multi-track Jianying project (`draft_content.json` + `draft_meta_info.json` + `draft_cover.jpg`)
        with Video Track 1 (Master Speaking Take), Video Track 2 (Real-Product Macro B-Roll Overlays),
        independent Audio Tracks (Speech / BGM / Cut-Aligned SFX), and editable Subtitle + Top Title tracks."""
        from .sfx_engine import render_sfx_bus_wav, ensure_groove_bgm_track

        run = self.get_run(run_id)
        prod = self._resolve_product(str(run.get("product_id") or ""))
        settings = self._load_effective_settings(task_id="", voice_id=str(run.get("voice_id") or ""))
        aspect = str(settings.get("aspect") or "9:16")
        w, h = ASPECTS.get(aspect, (1080, 1920))
        fps = max(24, min(60, int(settings.get("fps") or 30)))

        auto_jy_dir = self.detect_local_jianying_draft_root() if (auto_detect_jianying and not str(draft_root or "").strip()) else ""
        used_auto_jy = bool(auto_jy_dir)
        base_root = Path(draft_root) if str(draft_root or "").strip() else (Path(auto_jy_dir) if auto_jy_dir else (OUTPUTS / "剪映草稿导出"))
        base_root.mkdir(parents=True, exist_ok=True)

        safe_prod = re.sub(r'[\\/:*?"<>|\s]+', "_", str(prod.get("name") or "爆款复刻")).strip("_")[:18] or "爆款复刻"
        folder_name = f"瓜瓜1比1复刻_{safe_prod}_{run['run_id'][-6:]}"
        proj_dir = base_root / folder_name
        mat_vid_dir = proj_dir / "materials" / "videos"
        mat_aud_dir = proj_dir / "materials" / "audios"
        mat_vid_dir.mkdir(parents=True, exist_ok=True)
        mat_aud_dir.mkdir(parents=True, exist_ok=True)

        def _us(sec: float) -> int:
            return max(0, int(round(float(sec) * 1_000_000)))

        vid_materials: list[dict[str, Any]] = []
        aud_materials: list[dict[str, Any]] = []
        txt_materials: list[dict[str, Any]] = []
        speeds: list[dict[str, Any]] = []

        # Track 1: Master Speaking Take Video Track (prefer raw uncomposited master clips so Track 2 B-Roll stays freely movable!)
        master_sources = list(run.get("raw_master_clips") or run.get("timeline_clips") or [])
        if not master_sources and run.get("output_path") and Path(str(run["output_path"])).is_file():
            out_p = Path(str(run["output_path"]))
            d_out = max(1.0, float(probe_media(out_p).get("duration") or run.get("final_duration_sec") or 10.0))
            master_sources = [{"path": str(out_p), "duration_sec": d_out, "keep_audio": True}]

        v1_segments: list[dict[str, Any]] = []
        t_cursor_us = 0
        for idx, cl in enumerate(master_sources):
            src_p = Path(str(cl.get("path") or cl.get("video_path") or ""))
            if not src_p.is_file():
                continue
            dst_p = mat_vid_dir / f"master_{idx + 1:03d}_{src_p.name}"
            if src_p.resolve() != dst_p.resolve():
                shutil.copy2(str(src_p), str(dst_p))
            info = probe_media(dst_p)
            dur_s = max(0.3, float(cl.get("duration_sec") or cl.get("duration") or info.get("duration") or 4.0))
            dur_us = _us(dur_s)
            mat_id = uuid.uuid4().hex
            spd_id = uuid.uuid4().hex
            keep_a = bool(cl.get("keep_audio", True)) and bool(info.get("has_audio", False))
            vid_materials.append({
                "id": mat_id,
                "type": "video",
                "path": str(dst_p.resolve()),
                "material_name": dst_p.name,
                "width": int(info.get("width") or w),
                "height": int(info.get("height") or h),
                "duration": _us(max(dur_s, float(info.get("duration") or dur_s))),
                "has_audio": keep_a,
            })
            speeds.append({"id": spd_id, "speed": 1.0, "type": "speed"})
            v1_segments.append({
                "id": uuid.uuid4().hex,
                "material_id": mat_id,
                "extra_material_refs": [spd_id],
                "source_timerange": {"start": 0, "duration": dur_us},
                "target_timerange": {"start": t_cursor_us, "duration": dur_us},
                "speed": 1.0,
                "volume": 1.0 if keep_a else 0.0,
                "visible": True,
            })
            t_cursor_us += dur_us

        total_dur_sec = max(1.0, t_cursor_us / 1_000_000.0)

        # Track 2: Real-Product Macro B-Roll Overlay Video Track (freely draggable/editable in Jianying!)
        v2_segments: list[dict[str, Any]] = []
        for idx_b, br in enumerate(list(run.get("broll_cutaways") or [])):
            if not isinstance(br, dict):
                continue
            bp = Path(str(br.get("clip_path") or br.get("image_path") or ""))
            if not bp.is_file():
                continue
            dst_b = mat_vid_dir / f"broll_{idx_b + 1:03d}_{bp.name}"
            if bp.resolve() != dst_b.resolve():
                shutil.copy2(str(bp), str(dst_b))
            b_info = probe_media(dst_b)
            is_photo = bp.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            dur_b = max(0.35, float(br.get("duration_sec") or b_info.get("duration") or 1.5))
            st_b = max(0.0, float(br.get("timeline_start_sec") or br.get("rel_start_sec") or 0.0))
            dur_b_us = _us(dur_b)
            mat_b_id = uuid.uuid4().hex
            spd_b_id = uuid.uuid4().hex
            vid_materials.append({
                "id": mat_b_id,
                "type": "photo" if is_photo else "video",
                "path": str(dst_b.resolve()),
                "material_name": dst_b.name,
                "width": int(b_info.get("width") or w),
                "height": int(b_info.get("height") or h),
                "duration": _us(10800.0 if is_photo else max(dur_b, float(b_info.get("duration") or dur_b))),
                "has_audio": False,
            })
            speeds.append({"id": spd_b_id, "speed": 1.0, "type": "speed"})
            v2_segments.append({
                "id": uuid.uuid4().hex,
                "material_id": mat_b_id,
                "extra_material_refs": [spd_b_id],
                "source_timerange": {"start": 0, "duration": dur_b_us},
                "target_timerange": {"start": _us(st_b), "duration": dur_b_us},
                "speed": 1.0,
                "volume": 0.0,
                "visible": True,
            })

        # Audio Tracks: (A1) Unified narration if present, (A2) BGM track, (A3) Cut-aligned 4-layer SFX bus
        audio_tracks: list[dict[str, Any]] = []

        def _add_audio_track(src_audio: Path, dst_name: str, vol: float) -> None:
            if not src_audio.is_file() or src_audio.stat().st_size <= 256:
                return
            dst_a = mat_aud_dir / dst_name
            if src_audio.resolve() != dst_a.resolve():
                shutil.copy2(str(src_audio), str(dst_a))
            a_dur = max(0.5, min(total_dur_sec, float(probe_media(dst_a).get("duration") or total_dur_sec)))
            a_id = uuid.uuid4().hex
            s_id = uuid.uuid4().hex
            aud_materials.append({
                "id": a_id,
                "type": "extract_music",
                "path": str(dst_a.resolve()),
                "name": dst_a.name,
                "duration": _us(a_dur),
            })
            speeds.append({"id": s_id, "speed": 1.0, "type": "speed"})
            audio_tracks.append({
                "id": uuid.uuid4().hex,
                "type": "audio",
                "attribute": 0,
                "flag": 0,
                "segments": [{
                    "id": uuid.uuid4().hex,
                    "material_id": a_id,
                    "extra_material_refs": [s_id],
                    "source_timerange": {"start": 0, "duration": _us(a_dur)},
                    "target_timerange": {"start": 0, "duration": _us(a_dur)},
                    "speed": 1.0,
                    "volume": round(float(vol), 3),
                    "visible": True,
                }],
            })

        narr_p = Path(str(run.get("unified_narration_path") or ""))
        if narr_p.is_file():
            _add_audio_track(narr_p, f"narration_{narr_p.name}", 1.0)

        bgm_p = Path(str(run.get("bgm_used_path") or ""))
        if not bgm_p.is_file():
            try:
                bgm_p = Path(str(ensure_groove_bgm_track()))
            except Exception:
                bgm_p = Path("")
        if bgm_p.is_file():
            _add_audio_track(bgm_p, f"bgm_{bgm_p.name}", 0.22)

        cues = list(run.get("captions") or [])
        hard_cuts = list(run.get("hard_cuts_sec") or [])
        sfx_wav = mat_aud_dir / "auto_sfx_cut_aligned.wav"
        try:
            render_sfx_bus_wav(
                sfx_wav,
                total_duration=total_dur_sec,
                captions=cues,
                preset=str(settings.get("sfx_preset") or "full_4layer"),
                hard_cuts_sec=hard_cuts,
            )
            _add_audio_track(sfx_wav, sfx_wav.name, 0.85)
        except Exception:
            pass

        # Text Track 1: Editable Bottom Captions
        sub_segments: list[dict[str, Any]] = []
        for c in cues:
            txt = str(c.get("text") or "").strip()
            if not txt:
                continue
            cs = max(0.0, float(c.get("start", c.get("start_sec", 0.0)) or 0.0))
            ce = max(cs + 0.15, float(c.get("end", c.get("end_sec", cs + 0.8)) or (cs + 0.8)))
            tid = uuid.uuid4().hex
            txt_materials.append({
                "id": tid,
                "type": "subtitle",
                "content": json.dumps({"text": txt, "styles": [{"fill": {"content": {"solid": {"color": [1.0, 1.0, 1.0]}}}, "size": 8.0, "range": [0, len(txt)]}]}, ensure_ascii=False),
                "font_size": 8.0,
                "alignment": 1,
            })
            sub_segments.append({
                "id": uuid.uuid4().hex,
                "material_id": tid,
                "source_timerange": {"start": 0, "duration": _us(ce - cs)},
                "target_timerange": {"start": _us(cs), "duration": _us(ce - cs)},
                "clip": {"transform": {"x": 0.0, "y": -0.62}, "scale": {"x": 1.0, "y": 1.0}},
                "visible": True,
            })

        # Text Track 2 (Optional): Editable Top Title Banners
        title_segments: list[dict[str, Any]] = []
        for idx_t, tl in enumerate(list(run.get("rewritten_titles") or [])[:3]):
            tl_s = str(tl or "").strip()
            if not tl_s:
                continue
            tid_t = uuid.uuid4().hex
            txt_materials.append({
                "id": tid_t,
                "type": "text",
                "content": json.dumps({"text": tl_s, "styles": [{"fill": {"content": {"solid": {"color": [1.0, 0.92, 0.25]}}}, "size": 11.0, "range": [0, len(tl_s)]}]}, ensure_ascii=False),
                "font_size": 11.0,
                "alignment": 1,
            })
            title_segments.append({
                "id": uuid.uuid4().hex,
                "material_id": tid_t,
                "source_timerange": {"start": 0, "duration": t_cursor_us},
                "target_timerange": {"start": 0, "duration": t_cursor_us},
                "clip": {"transform": {"x": 0.0, "y": round(0.76 - idx_t * 0.10, 3)}, "scale": {"x": 1.0, "y": 1.0}},
                "visible": True,
            })

        tracks: list[dict[str, Any]] = [
            {"id": uuid.uuid4().hex, "type": "video", "name": "主讲口播底轨", "attribute": 0, "flag": 0, "segments": v1_segments},
        ]
        if v2_segments:
            tracks.append({"id": uuid.uuid4().hex, "type": "video", "name": "真品微距特写覆盖轨", "attribute": 0, "flag": 0, "segments": v2_segments})
        tracks.extend(audio_tracks)
        if sub_segments:
            tracks.append({"id": uuid.uuid4().hex, "type": "text", "name": "带货对轨字幕", "attribute": 0, "flag": 0, "segments": sub_segments})
        if title_segments:
            tracks.append({"id": uuid.uuid4().hex, "type": "text", "name": "顶部爆款标题", "attribute": 0, "flag": 0, "segments": title_segments})

        # Save `draft_cover.jpg` so Jianying Pro displays a clean project thumbnail immediately
        cover_jpg = proj_dir / "draft_cover.jpg"
        shots = list(run.get("shots") or [])
        cover_cand = Path(str((shots[0].get("preview_frame_path") if shots else "") or ""))
        if cover_cand.is_file():
            try:
                with Image.open(cover_cand) as cim:
                    cim.convert("RGB").save(str(cover_jpg), format="JPEG", quality=90)
            except Exception:
                pass
        if not cover_jpg.is_file() and v1_segments and mat_vid_dir.is_dir():
            first_v = next(mat_vid_dir.glob("master_*"), None)
            if first_v is not None:
                run_ffmpeg(["-y", "-ss", "0.2", "-i", str(first_v), "-frames:v", "1", "-q:v", "3", str(cover_jpg)], timeout=20.0, check=False)

        draft_id = str(uuid.uuid4()).upper()
        now_us = int(time.time() * 1_000_000)
        draft_content = {
            "id": draft_id,
            "version": 360000,
            "new_version": "113.0.0",
            "name": folder_name,
            "duration": t_cursor_us,
            "fps": float(fps),
            "canvas_config": {"width": w, "height": h, "ratio": aspect.replace(":", "_")},
            "config": {"maintrack_adsorb": True, "video_mute": False},
            "materials": {
                "videos": vid_materials,
                "audios": aud_materials,
                "texts": txt_materials,
                "speeds": speeds,
                "canvases": [],
                "effects": [],
                "transitions": [],
                "stickers": [],
            },
            "tracks": tracks,
        }
        draft_meta = {
            "draft_id": draft_id,
            "draft_name": folder_name,
            "draft_fold_path": str(proj_dir.resolve()).replace("\\", "/"),
            "draft_root_path": str(base_root.resolve()).replace("\\", "/"),
            "draft_cover": "draft_cover.jpg" if cover_jpg.is_file() else "",
            "tm_duration": t_cursor_us,
            "tm_draft_create": now_us,
            "tm_draft_modified": now_us,
            "draft_removable_storage_device": "",
        }
        atomic_json(proj_dir / "draft_content.json", draft_content)
        atomic_json(proj_dir / "draft_meta_info.json", draft_meta)

        return {
            "ok": True,
            "run_id": run["run_id"],
            "draft_dir": str(proj_dir.resolve()),
            "draft_content_path": str((proj_dir / "draft_content.json").resolve()),
            "draft_meta_path": str((proj_dir / "draft_meta_info.json").resolve()),
            "auto_detected_jianying": used_auto_jy,
            "tracks_summary": {
                "video_tracks": 2 if v2_segments else 1,
                "master_segments": len(v1_segments),
                "broll_cutaway_segments": len(v2_segments),
                "audio_tracks": len(audio_tracks),
                "subtitle_cues": len(sub_segments),
                "title_banners": len(title_segments),
            },
            "duration_sec": round(total_dur_sec, 2),
        }

    def produce_single_v2(
        self,
        run_id: str,
        *,
        task_id: str = "",
        video_profile_id: str = "",
        quality: str = "768p",
        voice_id: str = "zh-CN-XiaoxiaoNeural",
        export_dir: str | Path | None = None,
        auto_15grid: bool | None = None,
        upscale_enabled: bool | None = None,
        upscale_mode: str = "",
        upscale_profile_id: str = "",
        image_engine: str = "auto",
        image_profile_id: str = "",
        dance_motion_channel: str = "",
        motion_profile_id: str = "",
        dance_keep_music: bool | None = None,
        clone_keep_ref_bgm: bool | None = None,
        broll_hardcut_lock: bool | None = None,
        trim_start_sec: float | None = None,
        trim_end_sec: float | None = None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
        image_semaphore: Any = None,
        video_semaphore: Any = None,
    ) -> dict[str, Any]:
        """Produce the final 9:16 (or active aspect) `.mp4` for `run_id` using zero-Agent 15-grid storyboard +
        default `768p` fast path (~3.5m) + optional 1080p super-resolution (`local_cas` ¥0 or `external_api`) +
        native or unified TTS voiceover, RapidOCR-calibrated ASS titles/subtitles, BGM, and 4-layer studio SFX."""
        run = self.get_run(run_id)
        prod = self._resolve_product(str(run.get("product_id") or ""))
        shots = copy.deepcopy(run.get("shots") or [])
        if not shots:
            raise ValueError(f"分镜表为空，无法合成成片：{run_id}")

        settings = self._load_effective_settings(task_id=task_id, voice_id=voice_id)
        clone_cfg = dict(settings.get("clone") or {})
        aspect = str(settings.get("aspect") or "9:16")
        if aspect not in ASPECTS:
            aspect = "9:16"
        width, height = ASPECTS[aspect]
        fps = max(24, min(60, int(settings.get("fps") or 30)))

        raw_qual = str(quality or clone_cfg.get("video_quality") or "768p").strip().lower()
        eff_quality = "1080p" if "1080" in raw_qual else "768p"
        eff_auto_15grid = bool(clone_cfg.get("auto_15grid_1to1", True)) if auto_15grid is None else bool(auto_15grid)
        eff_upscale = bool(clone_cfg.get("upscale_enabled", False)) if upscale_enabled is None else bool(upscale_enabled)
        eff_upscale_mode = str(upscale_mode or clone_cfg.get("upscale_mode") or "local_cas").strip().lower()
        eff_upscale_prof = str(upscale_profile_id or clone_cfg.get("upscale_profile_id") or "").strip()
        eff_img_engine = str(image_engine or run.get("image_engine") or clone_cfg.get("image_engine") or "auto").strip()
        eff_img_prof = str(image_profile_id or ("" if str(image_engine or "").strip() in {"codex_cli", "codex_cli_manual", "doubao_pool", "auto"} else (run.get("image_profile_id") or clone_cfg.get("image_profile_id") or ""))).strip()
        is_dance_mode = str(run.get("clone_submode") or "").strip() == "dance_motion"
        eff_replace_prod = False if is_dance_mode else bool(run.get("replace_product", True))
        eff_dance_channel = str(dance_motion_channel or run.get("dance_motion_channel") or clone_cfg.get("dance_motion_channel") or "grid_beat").strip().lower()
        eff_motion_prof = str(motion_profile_id or run.get("motion_profile_id") or clone_cfg.get("motion_profile_id") or "").strip()
        eff_dance_keep_music = bool(clone_cfg.get("dance_keep_music", True) if dance_keep_music is None else dance_keep_music)

        work_dir = self._run_work_dir(run["run_id"])
        segs_dir = work_dir / "segments"
        prev_dir = work_dir / "previews"
        ascii_root = work_dir / "ascii_refs"
        segs_dir.mkdir(parents=True, exist_ok=True)
        prev_dir.mkdir(parents=True, exist_ok=True)
        ascii_root.mkdir(parents=True, exist_ok=True)

        raw_prod_imgs = [] if (not eff_replace_prod) else list(run.get("product_images") or self._extract_product_image_paths(prod))
        prod_imgs = [prepare_face_free_product_image(p_i, ascii_root) for p_i in raw_prod_imgs if p_i]
        eff_broll_hardcut_lock = (
            bool(broll_hardcut_lock)
            if broll_hardcut_lock is not None
            else bool(settings.get("broll_hardcut_lock", clone_cfg.get("broll_hardcut_lock", True)))
        )
        eff_keep_ref_bgm = (
            bool(clone_keep_ref_bgm)
            if clone_keep_ref_bgm is not None
            else bool(settings.get("clone_keep_ref_bgm", clone_cfg.get("clone_keep_ref_bgm", False)))
        )
        produce_warnings: list[str] = []

        # Ensure every shot has a valid preview frame on disk
        for idx, sh in enumerate(shots):
            pf = Path(str(sh.get("preview_frame_path") or ""))
            if not pf.is_file():
                desens = Path(str(sh.get("desensitized_frame_path") or sh.get("orig_keyframe_path") or ""))
                if not desens.is_file():
                    desens = prev_dir / f"fallback_bg_{idx + 1:02d}.png"
                    Image.new("RGB", (width, height), (34, 38, 48)).save(str(desens), format="PNG")
                pf = self._render_local_composite_preview(
                    desens_frame=desens,
                    out_path=prev_dir / f"shot_{idx + 1:02d}_preview.png",
                    prod_images=prod_imgs,
                    person_image=str(run.get("person_image") or ""),
                    scene_image=str(run.get("scene_image") or ""),
                    shot_idx=idx,
                    lock_real_product=bool(sh.get("lock_real_product")),
                )
                sh["preview_frame_path"] = str(pf)

        if on_progress:
            on_progress({"progress": 10, "phase": "正在合成统一高转化口播配音与字幕对轨…"})

        v_prof_req = str(video_profile_id or "").strip()
        use_local_kb = v_prof_req == "local_kenburns_fast"

        resolved_prof: dict[str, Any] | None = None
        is_doubao_pool = False
        is_seedance_family = False
        is_h3_video_upstream = False
        if not use_local_kb:
            try:
                dp_meta = self.model_hub._doubao_pool_meta() if hasattr(self.model_hub, "_doubao_pool_meta") else {}
                prefer_wn = not bool(dp_meta.get("enabled") and dp_meta.get("takeover_all", True))
                resolved_prof, _ = self.model_hub._resolve_profile("video", v_prof_req, prefer_wenew=prefer_wn)
                prof_proto = str(resolved_prof.get("protocol") or "").strip().lower()
                is_h3_video_upstream = prof_proto == "minimax_video"
                is_doubao_pool = (
                    prof_proto == "doubao_pool_video"
                    or "doubao-pool" in str(resolved_prof.get("id") or "")
                    or "008.chat" in str(resolved_prof.get("base") or "").lower()
                )
                is_seedance_family = bool(
                    is_doubao_pool
                    or prof_proto in {"doubao_pool_video", "ark_video"}
                    or "seedance" in str(resolved_prof.get("model") or "").lower()
                )
            except LookupError:
                if v_prof_req:
                    raise
                # Graceful zero-key rescue using local Ken-Burns over locked product & preview frames
                use_local_kb = True

        use_seedance_sitting_take = bool(is_seedance_family and not is_dance_mode and not use_local_kb)

        strategy = str(run.get("script_strategy") or "cross_product_rewrite")
        from concurrent.futures import Future, ThreadPoolExecutor

        # Run deferred ASR + cue alignment concurrently in the background WHILE extracting layouts & generating AI grids!
        # Zero seconds added to pre-image breakdown latency, and Stage 2 receives complete spoken lines upon load.
        need_bg_asr = (
            (not is_dance_mode)
            and bool(run.get("deferred_asr_pending"))
            and not any(str(s.get("spoken_line") or "").strip() for s in shots)
        )
        bg_asr_pool: ThreadPoolExecutor | None = None
        bg_asr_fut: Future[list[dict[str, Any]]] | None = None
        if need_bg_asr:
            def _extract_cues_bg() -> list[dict[str, Any]]:
                from .forensics_1to1 import annotate_offscreen_partner_cues

                return annotate_offscreen_partner_cues(
                    self.clone_studio._align_audio_cues(
                        str(run["video_path"]),
                        hotwords=str(prod.get("brand_hotwords") or "")[:64],
                    )
                )

            bg_asr_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cv2-bg-asr")
            bg_asr_fut = bg_asr_pool.submit(_extract_cues_bg)
        # CRITICAL: Real video models (WeNew H3 & Doubao Seedance 2.0) support native real-time lip-sync speech
        # matching the on-screen male/female actor's real face & mouth movements and preserving exact reference duration (e.g. 15s)!
        # Only force post-TTS overlay when running local Ken-Burns static frames or when `full_tts_unified` is explicitly configured.
        use_unified_tts = (
            use_local_kb
            or str((settings.get("clone") or {}).get("voice_mode") or "") == "full_tts_unified"
        )

        # Popost `speech-budget.ts` + `reference-budget.ts` pre-flight spoken density audit
        raw_sum = max(0.5, sum(max(0.5, float(s.get("duration_sec") or 2.0)) for s in shots))
        speech_budget = compute_popost_speech_budget(
            [str(s.get("spoken_line") or "") for s in shots],
            reference_duration_sec=raw_sum,
        )
        if speech_budget.get("risk") == "truncation_risk" or speech_budget.get("needs_split"):
            produce_warnings.append(
                f"语速预算提示：当前台词约 {speech_budget.get('spoken_units', 0)} 个发音字元（预计需 {speech_budget.get('speech_need_sec', 0)}s，原片 {speech_budget.get('reference_sec', raw_sum)}s），若尾句偏紧可在分镜表精简 3–5 字。"
            )

        # Auto-match fallback TTS gender to the on-screen speaker so male hosts never get female Xiaoxiao voice
        eff_voice_id = str(voice_id or "").strip()
        if not eff_voice_id:
            subj_blob = " ".join(str(s.get("vlm_subject_desc") or s.get("subject") or "") for s in shots[:3])
            if any(m_tok in subj_blob for m_tok in ("男", "小哥", "先生", "大叔", "小伙", "大哥")):
                eff_voice_id = "zh-CN-YunxiNeural"
            else:
                eff_voice_id = str(settings.get("voice_id") or "zh-CN-XiaoxiaoNeural")

        narration_wav = work_dir / "unified_narration.wav"
        cues: list[dict[str, Any]] = []
        audio_dur = 0.0
        if is_dance_mode:
            use_unified_tts = False
            ref_v_info = probe_media(Path(str(run["video_path"])))
            if eff_dance_keep_music and bool(ref_v_info.get("has_audio")):
                dance_wav = work_dir / "orig_dance_music.wav"
                res_m = run_ffmpeg(
                    ["-y", "-i", str(run["video_path"]), "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(dance_wav)],
                    timeout=60.0,
                    check=False,
                )
                if res_m.returncode == 0 and dance_wav.is_file() and dance_wav.stat().st_size > 256:
                    narration_wav = dance_wav
                    audio_dur = float(probe_media(dance_wav).get("duration") or ref_v_info.get("duration") or 0.0)
                    use_unified_tts = True
        elif use_unified_tts:
            # Synthesize unified TTS ONLY when `use_unified_tts` is active (saves ~10s wasted synthesis on native lip-sync runs!)
            _, audio_dur, cues = self._synthesize_unified_narration(
                shots,
                narration_wav,
                settings,
                voice_id=eff_voice_id,
                hotwords=str(prod.get("brand_hotwords") or ""),
            )

        # Scale shot durations proportionally when unified TTS audio duration differs from raw reference duration
        if (not is_dance_mode) and use_unified_tts and audio_dur > 0.5:
            scale_d = audio_dur / raw_sum
            for s in shots:
                s["render_duration_sec"] = round(max(0.8, float(s.get("duration_sec") or 2.0) * scale_d), 3)
        else:
            for s in shots:
                s["render_duration_sec"] = round(max(0.8, float(s.get("duration_sec") or 2.0)), 3)

        timeline_clips: list[dict[str, Any]] = []
        raw_master_clips: list[dict[str, Any]] = []
        all_broll_cutaways: list[dict[str, Any]] = []
        all_hard_cuts_sec: list[float] = []
        detected_ai_masks: list[dict[str, Any]] = []
        seg_timeline_offset = 0.0
        total_cost_yuan = 0.0

        # Dance Mode Channel B: External Frame-by-Frame Skeletal Motion-Driver API (Wan2.2-Animate / Kling Motion)
        if is_dance_mode and eff_dance_channel == "external_motion_api":
            person_anchor = str(run.get("person_image") or "").strip()
            if not person_anchor or not Path(person_anchor).is_file():
                person_anchor = str(shots[0].get("preview_frame_path") or shots[0].get("orig_keyframe_path") or "")
            motion_mp4 = segs_dir / "external_motion_dance.mp4"
            mot_res = self.model_hub.generate_motion_video(
                run["video_path"],
                person_anchor,
                motion_mp4,
                scene_image_path=(str(run.get("scene_image") or "") or None),
                prompt=str(run.get("mention_prompt") or ""),
                profile_id=eff_motion_prof,
                on_progress=on_progress,
            )
            m_info = probe_media(motion_mp4)
            m_dur = max(1.0, float(m_info.get("duration") or run.get("duration_sec") or raw_sum))
            timeline_clips.append({
                "path": str(motion_mp4),
                "video_path": str(motion_mp4),
                "start": 0.0,
                "in_sec": 0.0,
                "out_sec": round(m_dur, 3),
                "duration": round(m_dur, 3),
                "duration_sec": round(m_dur, 3),
                "is_image": False,
                "is_source": False,
                "keep_audio": not use_unified_tts,
            })
        elif use_local_kb:
            for idx, sh in enumerate(shots):
                if on_progress:
                    pct = int(20 + 58 * ((idx + 1) / len(shots)))
                    on_progress({"progress": pct, "phase": f"正在渲染高保真动态运镜分镜 ({idx + 1}/{len(shots)})…"})
                seg_mp4 = segs_dir / f"kb_shot_{idx + 1:02d}.mp4"
                d_sec = float(sh["render_duration_sec"])
                self._render_ken_burns_clip(
                    Path(sh["preview_frame_path"]),
                    seg_mp4,
                    duration_sec=d_sec,
                    motion_idx=idx,
                    width=width,
                    height=height,
                    fps=fps,
                )
                timeline_clips.append({
                    "path": str(seg_mp4),
                    "video_path": str(seg_mp4),
                    "start": 0.0,
                    "in_sec": 0.0,
                    "out_sec": d_sec,
                    "duration": d_sec,
                    "duration_sec": d_sec,
                    "is_image": False,
                    "is_source": False,
                    "keep_audio": False,
                })
        else:
            # Cap every AI video segment at 15.0s so BOTH Doubao Seedance 2.0 & WeNew H3 (768p/1080p) succeed
            # without duration clamping, AND every 4x4 (16-cell) storyboard maintains >= 1 cell per second!
            from concurrent.futures import ThreadPoolExecutor, as_completed

            max_seg_limit = 15.0
            seg_groups = self._group_shots_into_segments(shots, max_seg_sec=max_seg_limit)
            any_run_prod_v = any(bool(s.get("product_in_frame")) for s in shots)
            existing_sb_segs = list(run.get("storyboard_segments") or [])
            has_person_f = bool(run.get("person_image") and Path(str(run["person_image"])).is_file())
            has_scene_f = bool(run.get("scene_image") and Path(str(run["scene_image"])).is_file())

            # Phase A: Prepare all segment anchor specs & batch-generate any unconfirmed anchor grids concurrently
            seg_plan_list: list[dict[str, Any]] = []
            pending_anchor_jobs: list[dict[str, Any]] = []

            for g_idx, grp in enumerate(seg_groups):
                grp_dur_f = sum(float(s["render_duration_sec"]) for s in grp)
                if len(grp) == 1 and grp[0].get("lock_real_product") and grp_dur_f < 3.6 and use_unified_tts:
                    seg_mp4_kb = segs_dir / f"locked_kb_seg_{g_idx + 1:02d}.mp4"
                    self._render_ken_burns_clip(
                        Path(grp[0]["preview_frame_path"]),
                        seg_mp4_kb,
                        duration_sec=grp_dur_f,
                        motion_idx=g_idx,
                        width=width,
                        height=height,
                        fps=fps,
                    )
                    seg_plan_list.append({
                        "g_idx": g_idx,
                        "kind": "ken_burns_locked",
                        "grp": grp,
                        "grp_dur_f": grp_dur_f,
                        "kb_clip": {
                            "path": str(seg_mp4_kb),
                            "video_path": str(seg_mp4_kb),
                            "start": 0.0,
                            "in_sec": 0.0,
                            "out_sec": round(grp_dur_f, 3),
                            "duration": round(grp_dur_f, 3),
                            "duration_sec": round(grp_dur_f, 3),
                            "is_image": False,
                            "is_source": False,
                            "keep_audio": False,
                        },
                    })
                    continue

                seg_seconds = max(4, min(int(max_seg_limit), int(round(grp_dur_f))))
                lead_preview = str(Path(grp[0]["preview_frame_path"]).resolve())
                grp_has_prod = eff_replace_prod and (
                    any(bool(s.get("product_in_frame", True)) for s in grp) or (not any_run_prod_v)
                )
                confirmed_seg = existing_sb_segs[g_idx] if g_idx < len(existing_sb_segs) and isinstance(existing_sb_segs[g_idx], dict) else None
                confirmed_grid_p = Path(str((confirmed_seg or {}).get("swapped_grid_path") or "")) if confirmed_seg else None
                confirmed_orig_p = Path(str((confirmed_seg or {}).get("orig_grid_path") or "")) if confirmed_seg else None

                plan_rec: dict[str, Any] = {
                    "g_idx": g_idx,
                    "kind": "ai_video",
                    "grp": grp,
                    "grp_dur_f": grp_dur_f,
                    "seg_seconds": seg_seconds,
                    "lead_preview": lead_preview,
                    "grp_has_prod": grp_has_prod,
                    "confirmed_seg": confirmed_seg,
                    "confirmed_orig_p": confirmed_orig_p,
                    "storyboard_anchor": lead_preview,
                    "used_auto_15grid": False,
                    "auto_anchor_png": None,
                }

                if (
                    (is_dance_mode or eff_auto_15grid)
                    and confirmed_grid_p is not None
                    and confirmed_grid_p.is_file()
                    and confirmed_grid_p.stat().st_size > 1024
                ):
                    plan_rec["storyboard_anchor"] = str(confirmed_grid_p.resolve())
                    plan_rec["used_auto_15grid"] = True
                    if on_progress:
                        on_progress({
                            "progress": int(22 + 8 * ((g_idx + 1) / max(1, len(seg_groups)))),
                            "phase": f"已直接载入您确认通过的第 {g_idx + 1}/{len(seg_groups)} 段 1:1 复刻宫格图（0 重复生图）…",
                        })
                elif is_dance_mode or (eff_auto_15grid and (len(grp) >= 2 or seg_seconds >= 8)):
                    try:
                        clean_layout_jpg = work_dir / "ascii_refs" / f"seg{g_idx + 1:02d}_clean_layout.jpg"
                        if is_dance_mode:
                            seg_st = float(grp[0].get("start_sec") or 0.0)
                            seg_ed = float(grp[-1].get("end_sec") or (seg_st + grp_dur_f))
                            build_dance_15pose_layout_sheet(run["video_path"], clean_layout_jpg, start_sec=seg_st, end_sec=seg_ed)
                            grid15_prompt = compile_dance_motion_15grid_prompt(
                                float(seg_seconds),
                                persona_prompt=str((run.get("asset_registry") or {}).get("persona_prompt") or ""),
                                has_person_ref=has_person_f,
                                has_scene_ref=has_scene_f,
                                extra_hint=str(run.get("mention_prompt") or ""),
                            )
                            grid_refs = [str(clean_layout_jpg)]
                            if has_person_f:
                                grid_refs.append(str(run["person_image"]))
                            if has_scene_f:
                                grid_refs.append(str(run["scene_image"]))
                            grid15_png = work_dir / "ascii_refs" / f"seg{g_idx + 1:02d}_15grid.png"
                        else:
                            build_clean_notext_layout_sheet(
                                run["video_path"],
                                grp,
                                clean_layout_jpg,
                                product_image_path=(prod_imgs[0] if prod_imgs else ""),
                                paste_tabletop_product=False,
                                target_has_freebie=target_product_has_freebie(prod),
                            )
                            if use_seedance_sitting_take:
                                host_sh_d = next((s for s in grp if not self._is_shot_macro_no_face(s)), grp[0])
                                host_base_kf = str(
                                    host_sh_d.get("desensitized_frame_path")
                                    or host_sh_d.get("orig_keyframe_path")
                                    or host_sh_d.get("preview_frame_path")
                                    or clean_layout_jpg
                                )
                                person_clause_d = (
                                    "将第一张构图参考帧中的人物替换为最后一张人物参考图中的真实人物（保持相同坐姿/站姿与头顶留白比例）"
                                    if has_person_f
                                    else "100%保留第一张原片单帧参考图中的真实主讲人五官骨相、发型、穿搭与头顶留白景别"
                                )
                                prod_clause_d = (
                                    "仅将画面中的旧商品 1:1 自然替换为第二张商品实物参考原图中的实物主体（真实持握/摆放透视与光影，几何比例与表面有无文字100%忠于参考原图，严禁额外印字或贴标签）"
                                    if (grp_has_prod and prod_imgs)
                                    else "保持桌面与手部自然干净"
                                )
                                grid15_prompt = (
                                    "生成一张 9:16 竖屏单画面满幅（严禁多宫格分屏、无白边、无任何标题字幕水印）的 100% 纯真人实拍 8K 电商主讲定妆摄影帧：\n"
                                    f"1. 人物与机位：{person_clause_d}，100%保留真实清晰环境背景；\n"
                                    f"2. 商品替换：{prod_clause_d}；\n"
                                    "3. 画面严禁出现任何文字、字幕、顶部彩条或平台角标！"
                                )
                                grid_refs = [host_base_kf]
                                if grp_has_prod and prod_imgs:
                                    grid_refs.extend(prod_imgs[:2])
                                if has_person_f:
                                    grid_refs.append(str(run["person_image"]))
                                grid15_png = work_dir / "ascii_refs" / f"seg{g_idx + 1:02d}_sitting_direct.png"
                            else:
                                grid_refs = [str(clean_layout_jpg)]
                                prod_ref_cnt_v = 0
                                if grp_has_prod and prod_imgs:
                                    max_pv = 1 if (has_person_f or has_scene_f) else 2
                                    picked_pv = prod_imgs[:max_pv]
                                    grid_refs.extend(picked_pv)
                                    prod_ref_cnt_v = len(picked_pv)
                                person_ref_idx_v = 0
                                if has_person_f:
                                    grid_refs.append(str(run["person_image"]))
                                    person_ref_idx_v = len(grid_refs)
                                scene_ref_idx_v = 0
                                if has_scene_f:
                                    grid_refs.append(str(run["scene_image"]))
                                    scene_ref_idx_v = len(grid_refs)
                                grid15_prompt = compile_auto_15grid_prompt(
                                    grp,
                                    prod,
                                    total_duration_sec=float(seg_seconds),
                                    clone_submode=str(run.get("clone_submode") or "object_swap"),
                                    persona_prompt=str((run.get("asset_registry") or {}).get("persona_prompt") or ""),
                                    clean_layout_path=clean_layout_jpg,
                                    has_person_ref=has_person_f,
                                    person_ref_idx=person_ref_idx_v,
                                    has_scene_ref=has_scene_f,
                                    scene_ref_idx=scene_ref_idx_v,
                                    prod_ref_count=prod_ref_cnt_v,
                                )
                                grid15_png = work_dir / "ascii_refs" / f"seg{g_idx + 1:02d}_15grid.png"
                        plan_rec["auto_anchor_png"] = grid15_png
                        pending_anchor_jobs.append({
                            "id": f"auto15_{g_idx + 1:02d}",
                            "prompt": grid15_prompt,
                            "refs": grid_refs[:5],
                            "out": str(grid15_png),
                        })
                    except Exception:
                        plan_rec["auto_anchor_png"] = None

                seg_plan_list.append(plan_rec)

            if pending_anchor_jobs:
                rec_anc = (
                    self.model_hub.recommend_image_concurrency(len(pending_anchor_jobs), preferred=eff_img_engine, profile_id=eff_img_prof)
                    if hasattr(self.model_hub, "recommend_image_concurrency")
                    else {"workers": min(len(pending_anchor_jobs), 4)}
                )
                anc_workers = max(1, min(len(pending_anchor_jobs), int(rec_anc.get("workers") or 4)))
                if on_progress:
                    on_progress({
                        "progress": 20,
                        "phase": f"正在以 {anc_workers} 线程多号并发生成 {len(pending_anchor_jobs)} 段分镜基准图（0/{len(pending_anchor_jobs)}）…",
                    })

                def _on_anc_done(done_a: int, tot_a: int, _res_a: dict[str, Any]) -> None:
                    if on_progress:
                        on_progress({
                            "progress": int(20 + 16 * (done_a / max(1, tot_a))),
                            "phase": f"多线程并发生成分镜基准图：已完成 {done_a}/{tot_a} 张…",
                        })

                for _anc_try in range(2):
                    miss_anc = [
                        jb for jb in pending_anchor_jobs
                        if (not Path(jb["out"]).is_file()) or Path(jb["out"]).stat().st_size <= 1024
                    ] if _anc_try > 0 else pending_anchor_jobs
                    if not miss_anc:
                        break
                    try:
                        _call_flex(
                            self.model_hub.generate_images_auto,
                            miss_anc,
                            preferred=eff_img_engine,
                            profile_id=eff_img_prof,
                            workers=min(anc_workers, len(miss_anc)),
                            on_job_done=_on_anc_done,
                            image_semaphore=image_semaphore,
                        )
                        if all(Path(jb["out"]).is_file() and Path(jb["out"]).stat().st_size > 1024 for jb in pending_anchor_jobs):
                            break
                    except Exception:
                        if _anc_try == 1:
                            break

                for plan_rec in seg_plan_list:
                    anc_p = plan_rec.get("auto_anchor_png")
                    if isinstance(anc_p, Path) and anc_p.is_file() and anc_p.stat().st_size > 1024:
                        plan_rec["storyboard_anchor"] = str(anc_p.resolve())
                        plan_rec["used_auto_15grid"] = True

            # Phase B: Build deterministic ASCII refs + video prompts for every AI segment, then submit & poll concurrently
            ai_video_plans: list[dict[str, Any]] = []
            for plan_rec in seg_plan_list:
                if plan_rec["kind"] != "ai_video":
                    continue
                g_idx = int(plan_rec["g_idx"])
                grp = plan_rec["grp"]
                grp_dur_f = float(plan_rec["grp_dur_f"])
                seg_seconds = int(plan_rec["seg_seconds"])
                lead_preview = str(plan_rec["lead_preview"])
                grp_has_prod = bool(plan_rec["grp_has_prod"])
                confirmed_seg = plan_rec["confirmed_seg"]
                confirmed_orig_p = plan_rec["confirmed_orig_p"]
                storyboard_anchor = str(plan_rec["storyboard_anchor"])
                used_auto_15grid = bool(plan_rec["used_auto_15grid"])

                sitting_lead_anchor = ""
                sitting_mid_anchor = ""
                eff_orig_layout = (
                    confirmed_orig_p
                    if (confirmed_orig_p is not None and confirmed_orig_p.is_file())
                    else (work_dir / "ascii_refs" / f"seg{g_idx + 1:02d}_clean_layout.jpg")
                )
                if use_seedance_sitting_take:
                    swapped_cand = Path(storyboard_anchor) if used_auto_15grid else None
                    sitting_lead_anchor, sitting_mid_anchor = self._extract_seedance_sitting_anchors(
                        grp=grp,
                        confirmed_seg=confirmed_seg,
                        clean_layout_path=(eff_orig_layout if eff_orig_layout.is_file() else None),
                        swapped_grid_path=swapped_cand,
                        lead_preview=lead_preview,
                        out_dir=work_dir / "ascii_refs" / "sitting_anchors",
                        seg_idx=g_idx,
                    )
                    raw_ref_imgs = [sitting_lead_anchor]
                    if sitting_mid_anchor and sitting_mid_anchor not in raw_ref_imgs and Path(sitting_mid_anchor).is_file():
                        raw_ref_imgs.append(sitting_mid_anchor)
                    if grp_has_prod:
                        for p_img in prod_imgs[:2]:
                            if p_img not in raw_ref_imgs and Path(p_img).is_file():
                                raw_ref_imgs.append(p_img)
                    if (not used_auto_15grid) and run.get("person_image") and Path(str(run["person_image"])).is_file() and str(run["person_image"]) not in raw_ref_imgs:
                        raw_ref_imgs.append(str(run["person_image"]))
                else:
                    raw_ref_imgs = [storyboard_anchor]
                    if is_dance_mode:
                        if run.get("person_image") and Path(str(run["person_image"])).is_file() and str(run["person_image"]) not in raw_ref_imgs:
                            raw_ref_imgs.append(str(run["person_image"]))
                        if (not used_auto_15grid) and run.get("scene_image") and Path(str(run["scene_image"])).is_file() and str(run["scene_image"]) not in raw_ref_imgs:
                            raw_ref_imgs.append(str(run["scene_image"]))
                    else:
                        if grp_has_prod:
                            for p_img in prod_imgs[:2]:
                                if p_img not in raw_ref_imgs and Path(p_img).is_file():
                                    raw_ref_imgs.append(p_img)
                        if not used_auto_15grid:
                            if run.get("person_image") and Path(str(run["person_image"])).is_file() and str(run["person_image"]) not in raw_ref_imgs:
                                raw_ref_imgs.append(str(run["person_image"]))
                            if run.get("scene_image") and Path(str(run["scene_image"])).is_file() and str(run["scene_image"]) not in raw_ref_imgs:
                                raw_ref_imgs.append(str(run["scene_image"]))
                raw_ref_imgs = raw_ref_imgs[:5]

                ascii_ref_dir = work_dir / "ascii_refs" / f"seg_{g_idx + 1:02d}"
                ascii_ref_dir.mkdir(parents=True, exist_ok=True)
                ref_imgs: list[str] = []
                for r_idx, rp_str in enumerate(raw_ref_imgs):
                    src_rp = Path(rp_str)
                    ext_rp = src_rp.suffix.lower() if src_rp.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} else ".png"
                    ascii_dst = ascii_ref_dir / f"seg{g_idx + 1:02d}_ref{r_idx + 1:02d}{ext_rp}"
                    if src_rp.is_file():
                        shutil.copy2(str(src_rp), str(ascii_dst))
                        ref_imgs.append(str(ascii_dst.resolve()))
                    else:
                        ref_imgs.append(rp_str)

                if is_dance_mode:
                    seg_prompt = compile_dance_motion_video_prompt(
                        seg_seconds=seg_seconds,
                        extra_hint=str(run.get("mention_prompt") or ""),
                        has_person_ref=bool(len(ref_imgs) >= 2),
                        for_h3=is_h3_video_upstream,
                    )
                elif use_seedance_sitting_take:
                    has_sec_ang = bool(sitting_mid_anchor and len(ref_imgs) >= 2)
                    prod_slot_idx = (3 if has_sec_ang else 2)
                    has_prod_slot = bool(grp_has_prod and len(ref_imgs) >= prod_slot_idx)
                    seg_prompt = compile_seedance_master_take_prompt(
                        grp,
                        prod,
                        seg_seconds=seg_seconds,
                        product_pic_index=(prod_slot_idx if has_prod_slot else 0),
                        has_second_sitting_pic=has_sec_ang,
                        use_unified_tts=use_unified_tts,
                        for_h3=is_h3_video_upstream,
                    )
                elif used_auto_15grid:
                    seg_prompt = compile_auto_1to1_video_prompt(
                        grp,
                        prod,
                        seg_seconds=seg_seconds,
                        has_product_ref=bool(grp_has_prod and len(ref_imgs) >= 2),
                        use_unified_tts=use_unified_tts,
                        single_screen_header=H3_SINGLE_SCREEN_LOCK_HEADER,
                        clean_layout_path=eff_orig_layout,
                        for_h3=is_h3_video_upstream,
                    )
                else:
                    tot_fb_refs = max(1, len(ref_imgs))
                    fb_tag1 = format_upstream_ref_tag(1, total_refs=tot_fb_refs, for_h3=is_h3_video_upstream)
                    pic_bindings = [f"{fb_tag1} 为本段分镜构图与人物景别基准图"]
                    for r_i in range(1, len(ref_imgs)):
                        r_tag = format_upstream_ref_tag(r_i + 1, total_refs=tot_fb_refs, for_h3=is_h3_video_upstream)
                        pic_bindings.append(
                            f"{r_tag} 为目标商品实物原图（严格 1:1 复刻对应商品原图的几何形状、颜色材质与表面原貌，原图无字则保持纯净无字，不重绘变形）"
                        )
                    prod_ref_tag = (
                        format_upstream_ref_tag(2, total_refs=tot_fb_refs, for_h3=is_h3_video_upstream)
                        if (grp_has_prod and len(ref_imgs) >= 2)
                        else (f"「{prod['name']}」" if str(prod.get("name") or "").strip() else "目标商品")
                    )
                    beat_lines: list[str] = []
                    rel_t = 0.0
                    grp_scale = seg_seconds / max(0.5, grp_dur_f)
                    for b_sh in grp:
                        b_d = round(float(b_sh["render_duration_sec"]) * grp_scale, 1)
                        t_end = min(float(seg_seconds), round(rel_t + max(0.8, b_d), 1))
                        coord_spec = build_shot_physical_coord_clause(b_sh, prod.get("name") or "", product_ref_tag=prod_ref_tag)
                        oral_part = (
                            ""
                            if use_unified_tts
                            else f" 人物自然对口型说话：“{b_sh.get('spoken_line', '')}”"
                        )
                        lip_guard = "（画面人物微笑自然演绎，微抿嘴不张嘴说话，严禁生成任何背景音乐）" if use_unified_tts else "（实时1.0倍速自然说话，眼球先动、头部微转、发丝滞后半拍，严禁生成任何背景音乐）"
                        beat_lines.append(
                            f"[{rel_t:.1f}s-{t_end:.1f}s] {coord_spec}画面主体：{b_sh.get('subject', '带货博主')}，{b_sh.get('action', '')}。{lip_guard}{oral_part}"
                        )
                        rel_t = t_end

                    raw_seg_prompt = (
                        f"{H3_SINGLE_SCREEN_LOCK_HEADER}；保持100%纯真人实拍无噪点动态画面，画面里不要配任何背景音乐、配乐、弦乐或旋律BGM！\n"
                        f"全局方位与时间基准：所有左右方位均以观看者视角为准；全程实时 1.0 倍速原速直出，严禁慢动作拖拍。\n"
                        f"参考绑定：{'；'.join(pic_bindings)}。\n"
                        + "\n".join(beat_lines)
                    )
                    seg_prompt, _ = sanitize_empty_buzzwords(raw_seg_prompt)

                seg_mp4 = segs_dir / f"h3_seg_{g_idx + 1:02d}.mp4"
                seg_sig_h = hashlib.sha1(f"{v_prof_req}|{eff_quality}|{seg_seconds}|{aspect}|{seg_prompt}".encode("utf-8", errors="ignore"))
                for rp_sig in ref_imgs:
                    p_sig = Path(str(rp_sig))
                    if p_sig.is_file():
                        st_s = p_sig.stat()
                        seg_sig_h.update(f"|{st_s.st_size}:{st_s.st_mtime_ns}".encode("utf-8"))
                seg_cid = f"{run['run_id']}_seg{g_idx + 1:02d}_{seg_sig_h.hexdigest()[:8]}"

                plan_rec["eff_orig_layout"] = eff_orig_layout
                plan_rec["ref_imgs"] = ref_imgs
                plan_rec["seg_prompt"] = seg_prompt
                plan_rec["seg_mp4"] = seg_mp4
                plan_rec["seg_cid"] = seg_cid
                ai_video_plans.append(plan_rec)

            if ai_video_plans:
                rec_vid_c = (
                    self.model_hub.recommend_video_concurrency(len(ai_video_plans), profile_id=v_prof_req)
                    if hasattr(self.model_hub, "recommend_video_concurrency")
                    else {"workers": min(len(ai_video_plans), 2)}
                )
                vid_workers = max(1, min(len(ai_video_plans), int(rec_vid_c.get("workers") or 2)))
                if on_progress:
                    if len(ai_video_plans) > 1 and vid_workers > 1:
                        on_progress({
                            "progress": 36,
                            "phase": f"正在以 {vid_workers} 线程并发生成 {len(ai_video_plans)} 段 AI 视频…",
                        })
                    else:
                        on_progress({
                            "progress": 36,
                            "phase": f"正在生成第 1/{len(ai_video_plans)} 段 AI 视频（{ai_video_plans[0]['seg_seconds']}s）…",
                        })

                vid_done_cnt = 0
                vid_done_lock = threading.Lock()

                def _run_one_seg_video(p_rec: dict[str, Any]) -> dict[str, Any]:
                    if video_semaphore is not None:
                        with video_semaphore:
                            return self.model_hub.submit_and_poll_h3_video(
                                prompt=p_rec["seg_prompt"],
                                image_paths=p_rec["ref_imgs"],
                                aspect=aspect,
                                duration_sec=p_rec["seg_seconds"],
                                quality=eff_quality,
                                client_task_id=p_rec["seg_cid"],
                                profile_id=v_prof_req,
                                out_path=p_rec["seg_mp4"],
                            )
                    return self.model_hub.submit_and_poll_h3_video(
                        prompt=p_rec["seg_prompt"],
                        image_paths=p_rec["ref_imgs"],
                        aspect=aspect,
                        duration_sec=p_rec["seg_seconds"],
                        quality=eff_quality,
                        client_task_id=p_rec["seg_cid"],
                        profile_id=v_prof_req,
                        out_path=p_rec["seg_mp4"],
                    )

                if len(ai_video_plans) == 1 or vid_workers == 1:
                    for idx_vp, p_rec in enumerate(ai_video_plans):
                        if on_progress and len(ai_video_plans) > 1:
                            on_progress({
                                "progress": int(36 + 42 * (idx_vp / max(1, len(ai_video_plans)))),
                                "phase": f"正在生成第 {idx_vp + 1}/{len(ai_video_plans)} 段 AI 视频（{p_rec['seg_seconds']}s）…",
                            })
                        p_rec["vid_res"] = _run_one_seg_video(p_rec)
                else:
                    with ThreadPoolExecutor(max_workers=vid_workers, thread_name_prefix="cv2-seg-vid") as v_pool:
                        vfuts = {v_pool.submit(_run_one_seg_video, p_rec): p_rec for p_rec in ai_video_plans}
                        for vfut in as_completed(vfuts):
                            p_rec_done = vfuts[vfut]
                            p_rec_done["vid_res"] = vfut.result()
                            with vid_done_lock:
                                vid_done_cnt += 1
                                cur_vd_done = vid_done_cnt
                            if on_progress:
                                on_progress({
                                    "progress": int(36 + 44 * (cur_vd_done / max(1, len(ai_video_plans)))),
                                    "phase": f"多线程并发生成多段视频中：已完成 {cur_vd_done}/{len(ai_video_plans)} 段（{vid_workers} 路并发）…",
                                })

            # Phase C: Assemble timeline strictly in ascending segment order 0 .. N-1
            for plan_rec in seg_plan_list:
                if plan_rec["kind"] == "ken_burns_locked":
                    kb_c = plan_rec["kb_clip"]
                    timeline_clips.append(kb_c)
                    seg_timeline_offset = round(seg_timeline_offset + float(kb_c["duration"]), 3)
                    continue

                g_idx = int(plan_rec["g_idx"])
                grp = plan_rec["grp"]
                grp_dur_f = float(plan_rec["grp_dur_f"])
                seg_seconds = int(plan_rec["seg_seconds"])
                confirmed_seg = plan_rec["confirmed_seg"]
                eff_orig_layout = plan_rec["eff_orig_layout"]
                seg_mp4 = plan_rec["seg_mp4"]
                vid_res = plan_rec["vid_res"]

                actual_vp = Path(str(vid_res.get("video_path") or seg_mp4))
                v_info = probe_media(actual_vp)
                actual_d = max(1.0, float(v_info.get("duration") or seg_seconds))
                if not bool(vid_res.get("is_doubao_pool")):
                    if vid_res.get("cost_yuan") is not None:
                        total_cost_yuan += float(vid_res["cost_yuan"])
                    else:
                        rate = 0.05 if eff_quality == "768p" else 0.07
                        total_cost_yuan += seg_seconds * rate

                if not use_unified_tts and not bool(v_info.get("has_audio")):
                    use_unified_tts = True
                    if not narration_wav.is_file() or not cues:
                        _, audio_dur, cues = self._synthesize_unified_narration(
                            shots,
                            narration_wav,
                            settings,
                            voice_id=eff_voice_id,
                            hotwords=str(prod.get("brand_hotwords") or ""),
                        )

                clip_eff_dur = round(min(actual_d, max(1.0, grp_dur_f if use_unified_tts else actual_d)), 3)
                raw_master_clips.append({
                    "path": str(actual_vp),
                    "video_path": str(actual_vp),
                    "start": 0.0,
                    "in_sec": 0.0,
                    "out_sec": clip_eff_dur,
                    "duration": clip_eff_dur,
                    "duration_sec": clip_eff_dur,
                    "is_image": False,
                    "is_source": False,
                    "keep_audio": not use_unified_tts,
                })

                composed_seg_vp = actual_vp
                if (not is_dance_mode) and eff_broll_hardcut_lock and len(grp) >= 2:
                    nle_res = self._overlay_popost_macro_broll_hardcuts(
                        master_mp4=actual_vp,
                        grp=grp,
                        seg_offset_sec=seg_timeline_offset,
                        target_seg_dur=clip_eff_dur,
                        confirmed_seg=confirmed_seg,
                        clean_layout_path=(eff_orig_layout if eff_orig_layout.is_file() else None),
                        prod_imgs=prod_imgs,
                        prod_name=str(prod.get("name") or ""),
                        work_dir=work_dir,
                        seg_idx=g_idx,
                        width=width,
                        height=height,
                        fps=fps,
                    )
                    composed_seg_vp = Path(str(nle_res.get("composed_mp4") or actual_vp))
                    all_broll_cutaways.extend(list(nle_res.get("broll_cutaways") or []))
                    all_hard_cuts_sec.extend(list(nle_res.get("hard_cuts_sec") or []))

                if not is_dance_mode:
                    excl_toks = [str(prod.get("name") or "")]
                    excl_toks.extend(str(x) for x in str(prod.get("brand_hotwords") or "").replace("，", ",").split(",") if str(x).strip())
                    ocr_scan = scan_ai_video_burned_text_masks(
                        composed_seg_vp,
                        product_brand_tokens=excl_toks,
                    )
                    sm_item = ocr_scan.get("subtitle_mask")
                    if isinstance(sm_item, dict) and sm_item.get("enabled"):
                        sm_copy = copy.deepcopy(sm_item)
                        sm_copy["start_sec"] = round(seg_timeline_offset, 3)
                        sm_copy["end_sec"] = round(seg_timeline_offset + clip_eff_dur, 3)
                        detected_ai_masks.append(sm_copy)
                    if bool(ocr_scan.get("top_title_blur")):
                        tb_pct = int(ocr_scan.get("top_title_height_pct") or 22)
                        detected_ai_masks.append({
                            "x": 0.04,
                            "y": 0.02,
                            "w": 0.92,
                            "h": min(0.28, max(0.12, float(tb_pct) / 100.0)),
                            "start_sec": round(seg_timeline_offset, 3),
                            "end_sec": round(seg_timeline_offset + clip_eff_dur, 3),
                            "opacity": 0.94,
                        })

                timeline_clips.append({
                    "path": str(composed_seg_vp),
                    "video_path": str(composed_seg_vp),
                    "start": 0.0,
                    "in_sec": 0.0,
                    "out_sec": clip_eff_dur,
                    "duration": clip_eff_dur,
                    "duration_sec": clip_eff_dur,
                    "is_image": False,
                    "is_source": False,
                    "keep_audio": not use_unified_tts,
                })
                seg_timeline_offset = round(seg_timeline_offset + clip_eff_dur, 3)

        # Optional 768p -> 1080p Super-Resolution Stage (runs BEFORE burning 1080p vector ASS subtitles!)
        upscale_report: dict[str, Any] = {"enabled": eff_upscale, "mode": eff_upscale_mode if eff_upscale else "none"}
        if eff_upscale and timeline_clips:
            up_dir = work_dir / "upscaled"
            up_dir.mkdir(parents=True, exist_ok=True)
            for c_idx, cl in enumerate(timeline_clips):
                src_cp = Path(str(cl.get("path") or cl.get("video_path") or ""))
                if not src_cp.is_file():
                    continue
                up_dst = up_dir / f"sr_{c_idx + 1:02d}_1080p.mp4"
                up_res = self.model_hub.upscale_video(
                    src_cp,
                    up_dst,
                    mode=eff_upscale_mode,
                    target_width=width,
                    target_height=height,
                    profile_id=eff_upscale_prof,
                    on_progress=on_progress,
                )
                cl["path"] = str(up_dst)
                cl["video_path"] = str(up_dst)
                upscale_report = up_res | {"enabled": True}

        # When keeping native H3 lip-sync audio (`not use_unified_tts`), align subtitles directly to actual H3 speech
        # across 1 OR MORE segments (concatenating audio tracks when multi-segment) and eliminate 1..2-char orphan tails!
        if not use_unified_tts and timeline_clips:
            aligned_ok = False
            if self.voice_hub is not None and hasattr(self.voice_hub, "align_subtitles"):
                try:
                    valid_clip_vps = [Path(str(cl["path"])) for cl in timeline_clips if Path(str(cl.get("path") or "")).is_file()]
                    h3_wav = work_dir / "h3_native_speech.wav"
                    if len(valid_clip_vps) == 1:
                        run_ffmpeg(["-y", "-i", str(valid_clip_vps[0]), "-vn", "-ac", "1", "-ar", "16000", str(h3_wav)], timeout=45.0, check=False)
                    elif len(valid_clip_vps) > 1:
                        in_list: list[str] = []
                        a_tags: list[str] = []
                        for idx_a, vp_a in enumerate(valid_clip_vps):
                            in_list.extend(["-i", str(vp_a)])
                            a_tags.append(f"[{idx_a}:a]")
                        fc_a = "".join(a_tags) + f"concat=n={len(valid_clip_vps)}:v=0:a=1[aout]"
                        run_ffmpeg(["-y", *in_list, "-filter_complex", fc_a, "-map", "[aout]", "-ac", "1", "-ar", "16000", str(h3_wav)], timeout=60.0, check=False)

                    full_spoken = "，".join(
                        strip_dialogue_speaker_tags(sanitize_natural_role_text(str(s.get("spoken_line") or ""))).strip()
                        for s in shots
                        if strip_dialogue_speaker_tags(sanitize_natural_role_text(str(s.get("spoken_line") or ""))).strip()
                    )
                    if h3_wav.is_file() and h3_wav.stat().st_size > 256 and full_spoken:
                        max_ch_align = max(12, int(settings.get("subtitle_max_chars") or 14))
                        aligned_native = _call_flex(
                            self.voice_hub.align_subtitles,
                            str(h3_wav),
                            full_spoken,
                            model_name=str(settings.get("asr_model") or "base"),
                            hotwords=str(prod.get("brand_hotwords") or ""),
                            max_chars=max_ch_align,
                        )
                        if isinstance(aligned_native, list) and aligned_native:
                            raw_aligned_cues = [
                                {
                                    "start": round(float(c.get("start", c.get("start_sec", 0.0))), 3),
                                    "end": round(max(float(c.get("start", 0.0)) + 0.18, float(c.get("end", c.get("end_sec", 1.0)))), 3),
                                    "start_sec": round(float(c.get("start", c.get("start_sec", 0.0))), 3),
                                    "end_sec": round(max(float(c.get("start", 0.0)) + 0.18, float(c.get("end", c.get("end_sec", 1.0)))), 3),
                                    "text": sanitize_natural_role_text(str(c.get("text") or "")).strip(),
                                    "keywords": extract_selling_keywords(str(c.get("text") or "")),
                                }
                                for c in aligned_native
                                if isinstance(c, dict) and str(c.get("text") or "").strip()
                            ]
                            cues = _merge_orphan_short_cues(raw_aligned_cues, max_merged_len=max_ch_align + 3)
                            aligned_ok = bool(cues)
                except Exception:
                    aligned_ok = False
            if not aligned_ok:
                total_native_dur = max(1.0, sum(float(c.get("duration_sec") or c.get("duration") or 0.0) for c in timeline_clips))
                shot_dur_sum = max(0.5, sum(float(s.get("render_duration_sec") or s.get("duration_sec") or 1.0) for s in shots))
                t_scale = total_native_dur / shot_dur_sum
                max_ch = max(12, int(settings.get("subtitle_max_chars") or 14))
                native_cues: list[dict[str, Any]] = []
                cur_t = 0.0
                for s in shots:
                    sd = max(0.6, float(s.get("render_duration_sec") or s.get("duration_sec") or 1.5) * t_scale)
                    s_txt = strip_dialogue_speaker_tags(sanitize_natural_role_text(str(s.get("spoken_line") or ""))).strip()
                    if s_txt:
                        chunks = _split_caption_balanced(s_txt, max_ch=max_ch)
                        total_c = max(1, sum(len(ch) for ch in chunks))
                        sub_t = cur_t
                        for ch in chunks:
                            cd = round(sd * (len(ch) / total_c), 3)
                            st_v = round(sub_t, 3)
                            ed_v = round(min(total_native_dur, max(st_v + 0.22, sub_t + cd)), 3)
                            native_cues.append({
                                "start": st_v,
                                "end": ed_v,
                                "start_sec": st_v,
                                "end_sec": ed_v,
                                "text": ch,
                                "keywords": extract_selling_keywords(ch),
                            })
                            sub_t += cd
                    cur_t += sd
                if native_cues:
                    cues = _merge_orphan_short_cues(native_cues, max_merged_len=max_ch + 3)

        total_timeline_dur = max(1.0, sum(float(c.get("duration_sec") or c.get("duration") or 0.0) for c in timeline_clips))
        if cues:
            cues = _deoverlap_cues_monotonic(cues, max_duration_sec=total_timeline_dur)

        # Popost `speech-check` + `speech-pace` audit from zero-extra-call Whisper alignment telemetry
        speech_check: dict[str, Any] = {}
        if (not is_dance_mode) and (not use_unified_tts) and self.voice_hub is not None:
            raw_meta = getattr(self.voice_hub, "last_align_meta", None)
            if isinstance(raw_meta, dict) and raw_meta:
                speech_check = copy.deepcopy(raw_meta)
                if speech_check.get("role_leaked"):
                    produce_warnings.append("语音核验告警：检测到 AI 口播疑似念出了角色标签，建议重生成或切换统一配音。")
                if speech_check.get("tail_truncated"):
                    produce_warnings.append("语音核验提示：口播尾句接近片段末尾（疑似轻微吞尾），建议检查最后一句台词长度。")
                cov_r = float(speech_check.get("coverage_ratio", 1.0) or 1.0)
                if 0.0 < cov_r < 0.68:
                    produce_warnings.append(f"语音核验提示：实测口播覆盖率 {int(round(cov_r * 100))}% 偏低，可在第三步一键切换统一配音精修。")

        if on_progress:
            on_progress({"progress": 84, "phase": "正在合成高转化字幕、带货BGM与4层卡点音效…"})

        out_dir = Path(export_dir) if export_dir is not None else Path(str(settings.get("output_dir") or (OUTPUTS / "成片导出")))
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_prod = "动作复刻跳舞" if is_dance_mode else (re.sub(r'[\\/:*?"<>|\s]+', "_", prod["name"]).strip("_")[:22] or "带货单品")
        final_mp4 = out_dir / f"{safe_prod}_爆款复刻V2_{run['run_id'][-6:]}.mp4"

        render_st = copy.deepcopy(settings)
        render_st["aspect"] = aspect
        render_st["width"] = width
        render_st["height"] = height
        render_st["fps"] = fps
        render_st["export_cover_3x4"] = False
        render_st["old_title_blur"] = False
        render_st["old_subtitle_mask"] = {"enabled": False}
        render_st["subtitle_masks"] = detected_ai_masks
        if all_hard_cuts_sec:
            render_st["hard_cuts_sec"] = sorted({round(float(t), 3) for t in all_hard_cuts_sec if float(t) > 0.08})

        ref_bgm_used = ""
        if (not is_dance_mode) and eff_keep_ref_bgm:
            ref_bgm_used = self._extract_ref_instrumental_bgm_stem(run["video_path"], work_dir / "ref_bgm_stem.wav")
            if ref_bgm_used:
                render_st["bgm_enabled"] = True
                render_st["bgm_path"] = ref_bgm_used
        if is_dance_mode:
            render_st["subtitle_enabled"] = False
            render_st["titles_enabled"] = False
            render_st["bgm_enabled"] = False
            render_st["sfx_enabled"] = False
            render_st["selling_badges_enabled"] = False
            render_st["cart_arrow"] = {"enabled": False}
            render_st["floating_watermark"] = {"enabled": False}
        else:
            render_st.setdefault("bgm_enabled", True)
            render_st.setdefault("sfx_enabled", True)
            render_st.setdefault("sfx_preset", "full_4layer")
            if "subtitle_size" not in settings:
                render_st.setdefault("subtitle_size", 62)
            # 1:1 Clone Mode: Disable floating "正品严选" chest text, retired remix glove micro-badges, jumping cart arrows, AND remix top titles by default!
            if not bool(settings.get("clone_force_watermark", False)):
                render_st["floating_watermark"] = {"enabled": False}
            if not bool(settings.get("clone_selling_badges_enabled", False)):
                render_st["selling_badges_enabled"] = False
            if not bool(settings.get("clone_cart_arrow_enabled", False)):
                render_st["cart_arrow"] = {"enabled": False}
            explicit_clone_titles_on = bool(settings.get("clone_titles_enabled", False))
            if not explicit_clone_titles_on:
                render_st["titles_enabled"] = False
                render_st["titles"] = []

        # Auto-apply RapidOCR typography ruler Y% & glyph height from reference video (only enable top titles if explicitly opted-in!)
        typo_ruler = (run.get("forensics") or {}).get("typography_ruler") or {}
        if (not is_dance_mode) and typo_ruler.get("detected"):
            if typo_ruler.get("subtitle_yc_pct") and "subtitle_y_pct" not in settings:
                render_st["subtitle_y_pct"] = float(typo_ruler["subtitle_yc_pct"])
            if typo_ruler.get("subtitle_ass_fontsize") and "subtitle_size" not in settings:
                render_st["subtitle_size"] = int(typo_ruler["subtitle_ass_fontsize"])
            ref_top_lines = typo_ruler.get("top_title_lines") or []
            if ref_top_lines and bool(settings.get("clone_titles_enabled", False)):
                render_st["titles_enabled"] = True
                if run.get("rewritten_titles"):
                    render_st["titles"] = list(run["rewritten_titles"])[:3]
                elif strategy != "same_product_keep":
                    sp_list = [str(x).strip() for x in (prod.get("selling_points") or []) if str(x).strip()]
                    cand_titles = [
                        str(prod.get("name") or "")[:16],
                        (sp_list[0][:16] if sp_list else "品质实拍·好物必入"),
                        (str(prod.get("price_offer") or prod.get("cta_offer") or (sp_list[1] if len(sp_list) > 1 else "限时福利·点击下方"))[:16]),
                    ]
                    render_st["titles"] = [t for t in cand_titles[: max(1, min(3, len(ref_top_lines)))] if t]
                else:
                    adapted_t: list[str] = []
                    for t_obj in ref_top_lines[:3]:
                        raw_tl = str(t_obj.get("text") or "").strip()
                        if "《" in raw_tl and "》" in raw_tl and str(prod.get("name") or "").strip():
                            raw_tl = re.sub(r"《[^》]+》", f"《{str(prod['name']).strip()}》", raw_tl)
                        adapted_t.append(raw_tl)
                    render_st["titles"] = adapted_t
                if any("《" in str(x.get("text") or "") for x in ref_top_lines):
                    render_st.setdefault("title_font", "LXGW WenKai")
                    render_st.setdefault("subtitle_font", "LXGW WenKai")

        eff_captions = cues if bool(render_st.get("subtitle_enabled", True)) else []
        eff_audio = str(narration_wav) if (use_unified_tts and narration_wav.is_file()) else None

        same_drive = os.path.splitdrive(str(final_mp4.resolve()))[0].lower() == os.path.splitdrive(str(self.store.root.resolve()))[0].lower()
        stage_dir = self.store.root / "render-work"
        stage_dir.mkdir(parents=True, exist_ok=True)
        staged_target = final_mp4 if same_drive else (stage_dir / f".staged_{uuid.uuid4().hex[:8]}_{final_mp4.name}")
        try:
            compose_timeline_mp4(
                timeline_clips,
                str(staged_target),
                audio_wav=eff_audio,
                captions=eff_captions,
                settings=render_st,
                intro_split_sec=0.0,
            )
            if not same_drive and staged_target.is_file():
                shutil.move(str(staged_target), str(final_mp4))
        finally:
            if not same_drive:
                staged_target.unlink(missing_ok=True)

        final_info = probe_media(final_mp4)
        final_dur = round(float(final_info.get("duration") or sum(float(c["duration"]) for c in timeline_clips)), 2)

        self._persist_recompose_snapshots(
            run_id=run["run_id"],
            task_id=task_id,
            prod=prod,
            timeline_clips=timeline_clips,
            final_mp4=final_mp4,
            narration_wav=narration_wav if use_unified_tts else None,
            cues=cues,
            settings=render_st,
            subtitle_masks=detected_ai_masks,
        )

        # Popost `score/index.ts` 4D Replication Scorecard
        replication_score = evaluate_popost_4d_replication_score(
            ref_shots=shots,
            final_video_path=final_mp4,
            ref_duration_sec=raw_sum,
            final_duration_sec=final_dur,
            captions=cues,
            broll_cutaway_count=len(all_broll_cutaways),
            raw_burn_report={"clean": len(detected_ai_masks) == 0},
            speech_check_report=speech_check,
            face_free_product_checked=True,
        )

        run["status"] = "completed"
        run["shots"] = shots
        run["output_path"] = str(final_mp4.resolve())
        run["cost_yuan"] = round(total_cost_yuan, 3)
        run["final_duration_sec"] = final_dur
        run["captions"] = cues
        run["voice_id"] = eff_voice_id
        run["timeline_clips"] = copy.deepcopy(timeline_clips)
        run["raw_master_clips"] = copy.deepcopy(raw_master_clips if raw_master_clips else timeline_clips)
        run["broll_cutaways"] = copy.deepcopy(all_broll_cutaways)
        run["hard_cuts_sec"] = sorted({round(float(t), 3) for t in all_hard_cuts_sec if float(t) > 0.08})
        run["unified_narration_path"] = str(narration_wav.resolve()) if (use_unified_tts and narration_wav.is_file()) else ""
        run["bgm_used_path"] = ref_bgm_used
        run["speech_budget"] = speech_budget
        run["speech_check"] = speech_check
        run["replication_score"] = replication_score
        run["warnings"] = produce_warnings
        self._save_run(run)

        if on_progress:
            on_progress({"progress": 100, "phase": f"复刻V2成片已导出（4D评分 {replication_score['overall']}分 {replication_score['grade']}级）：{final_mp4.name}"})

        return {
            "ok": True,
            "run_id": run["run_id"],
            "output_path": str(final_mp4.resolve()),
            "ref_video_path": str(run["video_path"]),
            "orig_video_path": str(run.get("orig_video_path") or run["video_path"]),
            "trimmed": bool(run.get("trimmed")),
            "trim_start_sec": float(run.get("trim_start_sec") or 0.0),
            "trim_end_sec": float(run.get("trim_end_sec") or 0.0),
            "duration_sec": final_dur,
            "clone_submode": str(run.get("clone_submode") or "object_swap"),
            "dance_motion_channel": eff_dance_channel if is_dance_mode else "",
            "quality_generated": eff_quality,
            "upscale": upscale_report,
            "cost_yuan": round(total_cost_yuan, 3),
            "captions": cues,
            "speech_budget": speech_budget,
            "speech_check": speech_check,
            "replication_score": replication_score,
            "broll_cutaways_count": len(all_broll_cutaways),
            "broll_cutaways": all_broll_cutaways,
            "hard_cuts_sec": run["hard_cuts_sec"],
            "warnings": produce_warnings,
            "ab_compare": {
                "ref_video_path": str(run["video_path"]),
                "output_path": str(final_mp4.resolve()),
                "shots_count": len(shots),
            },
        }

    # ==================== 9. Multi-Video Concurrent Batch Queue ====================
    def _read_batch_state(self) -> dict[str, Any]:
        with self._batch_lock:
            raw = self.store.read("clone-v2-batch", {"items": []})
            if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
                raw = {"items": []}
            return raw

    def _write_batch_state(self, state: dict[str, Any]) -> dict[str, Any]:
        with self._batch_lock:
            state["updated_at"] = now_iso()
            self.store.write("clone-v2-batch", state)
            return state

    def _update_batch_item(self, item_id: str, **patch: Any) -> dict[str, Any] | None:
        with self._batch_lock:
            state = self._read_batch_state()
            hit: dict[str, Any] | None = None
            for it in state["items"]:
                if it.get("id") == item_id:
                    it.update(patch)
                    it["updated_at"] = now_iso()
                    hit = copy.deepcopy(it)
                    break
            self._write_batch_state(state)
            return hit

    def batch_enqueue(
        self,
        *,
        share_links_text: str = "",
        video_paths: list[str] | None = None,
        folder_path: str = "",
        radar_items: list[dict[str, Any]] | None = None,
        product_id: str = "",
        script_strategy: str = "cross_product_rewrite",
        clone_submode: str = "object_swap",
        persona_rotation: bool = True,
        custom_script: str = "",
        person_image: str = "",
        product_images: list[str] | None = None,
        scene_image: str = "",
        dance_motion_channel: str = "",
        motion_profile_id: str = "",
        dance_keep_music: bool = True,
        trim_start_sec: float = 0.0,
        trim_end_sec: float | None = None,
        replace_existing: bool = False,
    ) -> dict[str, Any]:
        """Enqueue multiple share links, local `.mp4` files, folder videos, or radar viral items with persona rotation."""
        prod = self._resolve_product(product_id)
        personas = list(PERSONA_PRESETS.values())

        candidates: list[dict[str, str]] = []

        # 1) Multi-line share links / URLs
        if str(share_links_text or "").strip():
            for ln in str(share_links_text).splitlines():
                clean_ln = ln.strip()
                if not clean_ln:
                    continue
                url = extract_url_from_share_text(clean_ln)
                if not url:
                    continue
                is_local = Path(url).is_file() if not url.startswith(("http://", "https://")) else False
                title_hint = self._extract_title_hint_from_share_text(clean_ln, url) if not is_local else Path(url).stem
                candidates.append({
                    "source_kind": "local_video" if is_local else "share_link",
                    "raw_input": clean_ln,
                    "source_url": "" if is_local else url,
                    "video_path": url if is_local else "",
                    "title": title_hint or (Path(url).stem if is_local else "分享链接视频"),
                    "cover_path": "",
                })

        # 2) Viral Radar items (evaluated BEFORE raw `video_paths` so rich titles & covers take priority!)
        for r_it in radar_items or []:
            if not isinstance(r_it, dict):
                continue
            r_vp = str(r_it.get("video_path") or r_it.get("local_video_path") or r_it.get("local_path") or "").strip()
            r_url = str(r_it.get("source_url") or r_it.get("share_url") or r_it.get("url") or "").strip()
            if not r_vp and not r_url:
                continue
            has_vp = bool(r_vp and Path(r_vp).is_file())
            candidates.append({
                "source_kind": "radar_item",
                "raw_input": str(Path(r_vp).resolve()) if has_vp else r_url,
                "source_url": r_url,
                "video_path": str(Path(r_vp).resolve()) if has_vp else "",
                "title": str(r_it.get("title") or (Path(r_vp).stem if has_vp else "热榜爆款视频")).strip(),
                "cover_path": str(r_it.get("cover_path") or r_it.get("cover_url") or ""),
            })

        # 3) Explicit local video paths
        for vp in video_paths or []:
            p = Path(str(vp or "").strip())
            if p.is_file() and p.suffix.lower() in VIDEO_EXTS:
                candidates.append({
                    "source_kind": "local_video",
                    "raw_input": str(p.resolve()),
                    "source_url": "",
                    "video_path": str(p.resolve()),
                    "title": p.stem,
                    "cover_path": "",
                })

        # 4) Folder scan (`VIDEO_EXTS`)
        if str(folder_path or "").strip():
            fdir = Path(str(folder_path).strip())
            if not fdir.is_dir():
                raise ValueError(f"未找到指定的素材文件夹：{folder_path}")
            for fp in sorted(fdir.iterdir(), key=lambda x: x.name.casefold()):
                if fp.is_file() and fp.suffix.lower() in VIDEO_EXTS:
                    candidates.append({
                        "source_kind": "folder_video",
                        "raw_input": str(fp.resolve()),
                        "source_url": "",
                        "video_path": str(fp.resolve()),
                        "title": fp.stem,
                        "cover_path": "",
                    })

        # Deduplicate within the same enqueue batch so passing both `radar_items` and `video_paths` NEVER doubles items!
        deduped_candidates: list[dict[str, str]] = []
        seen_cand_keys: set[str] = set()
        for c in candidates:
            ck = (c["video_path"].casefold() if c["video_path"] else "") or c["source_url"].strip() or c["raw_input"].strip()
            if ck and ck in seen_cand_keys:
                continue
            if ck:
                seen_cand_keys.add(ck)
            deduped_candidates.append(c)
        candidates = deduped_candidates

        if not candidates:
            raise ValueError("未检测到可入队的分享链接或本地视频文件")

        with self._batch_lock:
            state = self._read_batch_state()
            if replace_existing:
                state["items"] = []
            base_offset = len(state["items"])
            existing_keys = {
                ((str(x.get("video_path") or "").casefold()) or str(x.get("source_url") or x.get("raw_input") or "").strip())
                for x in state["items"]
                if isinstance(x, dict) and x.get("status") != "done"
            }
            added: list[dict[str, Any]] = []

            for idx, cand in enumerate(candidates):
                ck_exist = (cand["video_path"].casefold() if cand["video_path"] else "") or cand["source_url"].strip() or cand["raw_input"].strip()
                if not replace_existing and ck_exist and ck_exist in existing_keys:
                    continue
                if ck_exist:
                    existing_keys.add(ck_exist)
                item_id = f"bitem_{uuid.uuid4().hex[:10]}"
                p_obj = personas[(base_offset + idx) % len(personas)] if persona_rotation else personas[0]
                thumb = cand["cover_path"]
                vid_dur = 15.0
                if cand["video_path"] and Path(cand["video_path"]).is_file():
                    try:
                        v_inf_q = probe_media(Path(cand["video_path"]))
                        vid_dur = max(1.0, round(float(v_inf_q.get("duration") or 15.0), 2))
                    except Exception:
                        vid_dur = 15.0
                    if not thumb:
                        try:
                            thumb_p = self.downloads_dir / f"thumb_{item_id}.jpg"
                            thumb = extract_thumbnail(cand["video_path"], thumb_p, at_sec=0.35)
                        except Exception:
                            thumb = ""

                entry: dict[str, Any] = {
                    "id": item_id,
                    "title": cand["title"],
                    "source_kind": cand["source_kind"],
                    "raw_input": cand["raw_input"],
                    "source_url": cand["source_url"],
                    "video_path": cand["video_path"],
                    "duration": vid_dur,
                    "preview_thumb": thumb,
                    "product_id": prod["id"],
                    "product_name": prod["name"],
                    "script_strategy": script_strategy,
                    "clone_submode": clone_submode,
                    "custom_script": custom_script,
                    "person_image": str(person_image or ""),
                    "product_images": list(product_images or []),
                    "scene_image": str(scene_image or ""),
                    "dance_motion_channel": str(dance_motion_channel or ""),
                    "motion_profile_id": str(motion_profile_id or ""),
                    "dance_keep_music": bool(dance_keep_music),
                    "trim_start_sec": max(0.0, float(trim_start_sec or 0.0)),
                    "trim_end_sec": float(trim_end_sec) if (trim_end_sec is not None and str(trim_end_sec).strip() != "" and float(trim_end_sec) > 0) else 0.0,
                    "persona_rotation": bool(persona_rotation),
                    "persona_id": p_obj["id"],
                    "persona_label": p_obj["label"],
                    "persona_prompt": p_obj["prompt"],
                    "status": "pending",
                    "progress": 0,
                    "phase": "排队等待中",
                    "run_id": "",
                    "output_path": "",
                    "cost_yuan": 0.0,
                    "error": "",
                    "created_at": now_iso(),
                    "updated_at": now_iso(),
                }
                state["items"].append(entry)
                added.append(entry)

            self._write_batch_state(state)

        return {
            "ok": True,
            "added_count": len(added),
            "added": added,
            "total": len(state["items"]),
            "items": state["items"],
        }

    def batch_list(self, *, product_id: str = "", status: str = "") -> dict[str, Any]:
        state = self._read_batch_state()
        raw_items = list(state.get("items") or [])
        active_p = self.products.get_active_product()
        dirty = False
        for it in raw_items:
            if not isinstance(it, dict):
                continue
            pid_it = str(it.get("product_id") or "")
            p_obj = (active_p if (active_p and active_p.get("id") == pid_it) else self.products.get_product(pid_it)) if pid_it else active_p
            if isinstance(p_obj, dict):
                real_nm = str(p_obj.get("name") or "")
                if it.get("product_name") != real_nm:
                    it["product_name"] = real_nm
                    dirty = True
        if dirty:
            state["items"] = raw_items
            self._write_batch_state(state)
        items = list(raw_items)
        if product_id:
            items = [x for x in items if x.get("product_id") == product_id]
        if status:
            items = [x for x in items if x.get("status") == status]
        return {
            "ok": True,
            "total": len(items),
            "items": items,
        }

    def batch_remove(
        self,
        item_id: str = "",
        *,
        item_ids: list[str] | None = None,
        clear_completed: bool = False,
        clear_all: bool = False,
    ) -> dict[str, Any]:
        remove_set = {str(x).strip() for x in (item_ids or []) if str(x).strip()}
        if item_id and str(item_id).strip():
            remove_set.add(str(item_id).strip())

        with self._batch_lock:
            state = self._read_batch_state()
            before = len(state["items"])
            if clear_all:
                kept: list[dict[str, Any]] = []
            elif clear_completed:
                kept = [x for x in state["items"] if x.get("status") not in {"done", "failed"} and x.get("id") not in remove_set]
            else:
                kept = [x for x in state["items"] if x.get("id") not in remove_set]
            state["items"] = kept
            self._write_batch_state(state)

        return {
            "ok": True,
            "removed_count": before - len(kept),
            "total": len(kept),
            "items": kept,
        }

    def batch_run(
        self,
        *,
        item_ids: list[str] | None = None,
        item_overrides: list[dict[str, Any]] | None = None,
        max_workers: int = 3,
        video_profile_id: str = "",
        image_engine: str = "auto",
        image_profile_id: str = "",
        quality: str = "768p",
        export_dir: str | Path | None = None,
        auto_15grid: bool | None = None,
        upscale_enabled: bool | None = None,
        upscale_mode: str = "",
        upscale_profile_id: str = "",
        product_id: str = "",
        clone_submode: str = "",
        script_strategy: str = "",
        custom_script: str | None = None,
        person_image: str | None = None,
        product_images: list[str] | None = None,
        scene_image: str | None = None,
        replace_product: bool | None = None,
        persona_rotation: bool | None = None,
        dance_motion_channel: str = "",
        motion_profile_id: str = "",
        dance_keep_music: bool | None = None,
        clone_keep_ref_bgm: bool | None = None,
        broll_hardcut_lock: bool | None = None,
        trim_start_sec: float | None = None,
        trim_end_sec: float | None = None,
        rewrite_profile_id: str = "",
        vision_profile_id: str = "",
        style_instruction: str = "",
        on_progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Concurrently run queued batch items (`parse_share_link` -> reuse confirmed Stage 2 `run_id` OR `build_shot_table` -> `produce_single_v2`)."""
        ov_by_id: dict[str, dict[str, Any]] = {}
        ov_by_vp: dict[str, dict[str, Any]] = {}
        for ov in (item_overrides or []):
            if not isinstance(ov, dict):
                continue
            oid = str(ov.get("id") or ov.get("item_id") or "").strip()
            ovp = str(ov.get("ref_video_path") or ov.get("video_path") or "").strip()
            if oid:
                ov_by_id[oid] = ov
            if ovp:
                ov_by_vp[ovp] = ov

        state = self._read_batch_state()
        all_items = list(state.get("items") or [])
        wanted_set = {str(x).strip() for x in (item_ids or []) if str(x).strip()}

        targets: list[dict[str, Any]] = []
        for it in all_items:
            matched_want = (it.get("id") in wanted_set) if wanted_set else (it.get("status") == "pending")
            if not matched_want:
                continue
            snap = copy.deepcopy(it)
            ov_hit = ov_by_id.get(str(snap.get("id") or "")) or ov_by_vp.get(str(snap.get("video_path") or ""))
            if isinstance(ov_hit, dict):
                patch_persist: dict[str, Any] = {}
                ov_cs = ov_hit.get("customScript") if ov_hit.get("customScript") is not None else ov_hit.get("custom_script")
                if ov_cs is not None and str(ov_cs).strip():
                    snap["custom_script"] = str(ov_cs).strip()
                    patch_persist["custom_script"] = snap["custom_script"]
                ov_rid = str(ov_hit.get("runId") or ov_hit.get("run_id") or "").strip()
                if ov_rid:
                    snap["run_id"] = ov_rid
                    patch_persist["run_id"] = ov_rid
                ov_st = str(ov_hit.get("strategy") or ov_hit.get("script_strategy") or "").strip()
                if ov_st:
                    snap["script_strategy"] = ov_st
                    patch_persist["script_strategy"] = ov_st
                if isinstance(ov_hit.get("shots"), list) and ov_hit["shots"]:
                    snap["shots"] = copy.deepcopy(ov_hit["shots"])
                if patch_persist and snap.get("id"):
                    self._update_batch_item(str(snap["id"]), **patch_persist)
            targets.append(snap)

        if not targets:
            return {
                "ok": True,
                "total": 0,
                "succeeded": 0,
                "failed": 0,
                "total_cost_yuan": 0.0,
                "items": [],
                "all_items": all_items,
            }

        rec_b_img = (
            self.model_hub.recommend_image_concurrency(max(2, len(targets) * 2), preferred=image_engine, profile_id=image_profile_id)
            if hasattr(self.model_hub, "recommend_image_concurrency")
            else {"workers": 4}
        )
        rec_b_vid = (
            self.model_hub.recommend_video_concurrency(max(2, len(targets)), profile_id=video_profile_id)
            if hasattr(self.model_hub, "recommend_video_concurrency")
            else {"workers": 3}
        )
        global_b_img_w = max(1, min(8, int(rec_b_img.get("workers") or 4)))
        global_b_vid_w = max(1, min(4, int(rec_b_vid.get("workers") or 3)))
        batch_img_sem = threading.BoundedSemaphore(global_b_img_w)
        batch_vid_sem = threading.BoundedSemaphore(global_b_vid_w)

        eff_workers = max(1, min(max(int(max_workers or 3), global_b_vid_w), 6, len(targets)))
        completed_counter = 0
        live_pct_by_id: dict[str, int] = {str(t["id"]): 4 for t in targets}
        last_live_emit = [0.0]
        counter_lock = threading.Lock()

        def _process_one(item_snapshot: dict[str, Any]) -> dict[str, Any]:
            nonlocal completed_counter
            iid = str(item_snapshot["id"])
            self._update_batch_item(iid, status="running", progress=6, phase="正在解析无水印源视频…", error="")
            try:
                vp = str(item_snapshot.get("video_path") or "").strip()
                if not vp or not Path(vp).is_file():
                    raw_src = str(item_snapshot.get("raw_input") or item_snapshot.get("source_url") or "").strip()
                    parsed = self.parse_share_link(raw_src, download=True)
                    vp = str(parsed["video_path"])
                    self._update_batch_item(
                        iid,
                        video_path=vp,
                        preview_thumb=parsed.get("cover_path") or item_snapshot.get("preview_thumb", ""),
                        title=item_snapshot.get("title") or parsed.get("title", ""),
                        progress=22,
                        phase="无水印视频就绪，正在AI拆镜与跨品改写…",
                    )
                else:
                    self._update_batch_item(iid, progress=20, phase="正在AI拆镜与跨品脚本改写…")

                eff_b_submode = str(clone_submode or item_snapshot.get("clone_submode") or "object_swap")
                eff_b_strategy = str(script_strategy or item_snapshot.get("script_strategy") or "cross_product_rewrite")
                # Strictly prefer each batch item's own extracted/rewritten/edited `custom_script`; never paste Video #1's script across 20 distinct videos!
                item_own_custom = str(item_snapshot.get("custom_script") or item_snapshot.get("customScript") or "").strip()
                eff_b_custom = item_own_custom or (str(custom_script).strip() if (len(targets) == 1 and custom_script) else "")
                if eff_b_custom and eff_b_strategy != "same_product_keep":
                    eff_b_strategy = "custom_script"
                eff_b_person = str(person_image if person_image is not None else (item_snapshot.get("person_image") or ""))
                eff_b_scene = str(scene_image if scene_image is not None else (item_snapshot.get("scene_image") or ""))
                eff_b_prods = product_images if product_images is not None else (list(item_snapshot.get("product_images") or []) or None)
                eff_pid = str(product_id or self.products.get_active_product()["id"] or item_snapshot.get("product_id") or "")
                eff_prod_obj = self._resolve_product(eff_pid)
                if item_snapshot.get("product_id") != eff_prod_obj["id"] or item_snapshot.get("product_name") != eff_prod_obj.get("name", ""):
                    self._update_batch_item(iid, product_id=eff_prod_obj["id"], product_name=eff_prod_obj.get("name", ""))
                eff_b_rep_prod = (
                    False
                    if eff_b_submode == "dance_motion"
                    else (bool(replace_product) if replace_product is not None else bool(item_snapshot.get("replace_product", True)))
                )
                eff_b_rotate = (
                    False
                    if eff_b_submode == "cross_product"
                    else (bool(persona_rotation) if persona_rotation is not None else bool(item_snapshot.get("persona_rotation", True)))
                )
                persona_note = (
                    f"出镜主播人设：{item_snapshot.get('persona_prompt', '')}"
                    if (eff_b_rotate and not eff_b_person and item_snapshot.get("persona_prompt"))
                    else ""
                )
                eff_t_start = float(trim_start_sec) if trim_start_sec is not None else float(item_snapshot.get("trim_start_sec") or 0.0)
                raw_t_end = trim_end_sec if trim_end_sec is not None else item_snapshot.get("trim_end_sec")
                eff_t_end = float(raw_t_end) if (raw_t_end is not None and str(raw_t_end).strip() != "" and float(raw_t_end) > 0) else None

                # Reuse Stage 2 confirmed/inpainted `run_id` + `shots` directly without duplicate image generation!
                existing_rid = str(item_snapshot.get("run_id") or item_snapshot.get("runId") or "").strip()
                existing_run: dict[str, Any] | None = None
                if existing_rid:
                    try:
                        cand_run = self.get_run(existing_rid)
                        if (
                            isinstance(cand_run, dict)
                            and cand_run.get("run_id")
                            and str(cand_run.get("product_id") or "") == str(eff_prod_obj.get("id") or "")
                            and str(cand_run.get("product_name") or "") == str(eff_prod_obj.get("name") or "")
                        ):
                            existing_run = cand_run
                    except Exception:
                        existing_run = None

                if existing_run is not None:
                    ov_shots = item_snapshot.get("shots")
                    if isinstance(ov_shots, list) and ov_shots:
                        norm_ov_shots: list[dict[str, Any]] = []
                        for row_s in ov_shots:
                            if not isinstance(row_s, dict):
                                continue
                            rc = copy.deepcopy(row_s)
                            tt = dict(rc.get("technique_tags") or {})
                            if rc.get("framing"):
                                tt["shot_size"] = str(rc["framing"])
                            if rc.get("camera_move"):
                                tt["camera_movement"] = str(rc["camera_move"])
                            if rc.get("lighting"):
                                tt["lighting"] = str(rc["lighting"])
                            if rc.get("sfx"):
                                tt["sfx_hint"] = str(rc["sfx"])
                            if tt:
                                rc["technique_tags"] = tt
                            norm_ov_shots.append(rc)
                        if norm_ov_shots:
                            self.update_shot_table(existing_rid, product_id=eff_pid, shots=norm_ov_shots)
                    elif eff_b_custom and eff_b_custom != str(existing_run.get("custom_script") or "").strip():
                        self.update_shot_table(
                            existing_rid,
                            product_id=eff_pid,
                            script_strategy="custom_script",
                            custom_script=eff_b_custom,
                            re_rewrite=True,
                        )
                    shot_run = self.get_run(existing_rid)
                else:
                    shot_run = self.build_shot_table(
                        video_path=vp,
                        product_id=eff_pid,
                        clone_submode=eff_b_submode,
                        script_strategy=eff_b_strategy,
                        custom_script=eff_b_custom,
                        person_image=eff_b_person,
                        product_images=eff_b_prods,
                        scene_image=eff_b_scene,
                        replace_product=eff_b_rep_prod,
                        mention_prompt=persona_note,
                        generate_previews=True,
                        use_ai_redraw=False,
                        image_engine=image_engine,
                        image_profile_id=image_profile_id,
                        vision_profile_id=vision_profile_id,
                        rewrite_profile_id=rewrite_profile_id,
                        style_instruction=style_instruction,
                        trim_start_sec=eff_t_start,
                        trim_end_sec=eff_t_end,
                    )
                first_prev = ""
                if shot_run.get("shots"):
                    first_prev = str(shot_run["shots"][0].get("preview_frame_path") or shot_run["shots"][0].get("orig_keyframe_path") or "")

                self._update_batch_item(
                    iid,
                    run_id=shot_run["run_id"],
                    preview_thumb=item_snapshot.get("preview_thumb") or first_prev,
                    progress=48,
                    phase="正在基于已确认复刻图合成动态成片…" if existing_run is not None else "正在生成视频与带货成片包装…",
                )

                is_male = "男" in str(item_snapshot.get("persona_prompt") or "")
                voice_for_item = "zh-CN-YunxiNeural" if is_male else "zh-CN-XiaoxiaoNeural"

                def _sub_prog(ev: dict[str, Any]) -> None:
                    sub_p = int(ev.get("progress") or 50)
                    mapped_p = min(98, 48 + int(sub_p * 0.5))
                    ph_sub = str(ev.get("phase") or "正在生成成片…")
                    self._update_batch_item(iid, progress=mapped_p, phase=ph_sub)
                    if on_progress:
                        should_emit = False
                        avg_p = mapped_p
                        done_snap = 0
                        now_m = time.monotonic()
                        with counter_lock:
                            live_pct_by_id[iid] = mapped_p
                            if now_m - last_live_emit[0] >= 0.35:
                                last_live_emit[0] = now_m
                                should_emit = True
                                avg_p = max(6, min(97, int(round(sum(live_pct_by_id.values()) / max(1, len(targets))))))
                                done_snap = completed_counter
                        if should_emit:
                            on_progress({
                                "progress": avg_p,
                                "phase": f"多线程并发复刻中（已完成 {done_snap}/{len(targets)} 条）：{ph_sub}",
                                "completed": done_snap,
                                "total": len(targets),
                            })

                prod_res = self.produce_single_v2(
                    shot_run["run_id"],
                    video_profile_id=video_profile_id,
                    image_engine=image_engine,
                    image_profile_id=image_profile_id,
                    quality=quality,
                    voice_id=voice_for_item,
                    export_dir=export_dir,
                    auto_15grid=auto_15grid,
                    upscale_enabled=upscale_enabled,
                    upscale_mode=upscale_mode,
                    upscale_profile_id=upscale_profile_id,
                    dance_motion_channel=str(dance_motion_channel or item_snapshot.get("dance_motion_channel") or ""),
                    motion_profile_id=str(motion_profile_id or item_snapshot.get("motion_profile_id") or ""),
                    dance_keep_music=(
                        bool(dance_keep_music)
                        if dance_keep_music is not None
                        else bool(item_snapshot.get("dance_keep_music", True))
                    ),
                    on_progress=_sub_prog,
                    image_semaphore=batch_img_sem,
                    video_semaphore=batch_vid_sem,
                )

                # Unique batch filename suffix if multiple items target same product
                out_p = Path(str(prod_res["output_path"]))
                updated = self._update_batch_item(
                    iid,
                    status="done",
                    progress=100,
                    phase="成片已导出",
                    run_id=str(prod_res.get("run_id") or shot_run["run_id"]),
                    output_path=str(out_p),
                    ab_ref_video_path=str(prod_res.get("ref_video_path") or vp),
                    captions=list(prod_res.get("captions") or []),
                    replication_score=prod_res.get("replication_score"),
                    cost_yuan=float(prod_res.get("cost_yuan") or 0.0),
                    error="",
                )
                return updated or item_snapshot
            except Exception as exc:
                failed_rec = self._update_batch_item(
                    iid,
                    status="failed",
                    phase="生成失败",
                    error=str(exc)[:320],
                )
                return failed_rec or {**item_snapshot, "status": "failed", "error": str(exc)[:320]}
            finally:
                with counter_lock:
                    live_pct_by_id[iid] = 100
                    completed_counter += 1
                    done_now = completed_counter
                    avg_fin = max(10, min(100, int(round(sum(live_pct_by_id.values()) / max(1, len(targets))))))
                if on_progress:
                    on_progress({
                        "progress": 100 if done_now >= len(targets) else min(98, avg_fin),
                        "phase": f"批量复刻进度：{done_now}/{len(targets)} 条已处理完成",
                        "completed": done_now,
                        "total": len(targets),
                    })

        processed_map: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=eff_workers) as pool:
            fut_map = {pool.submit(_process_one, t): t["id"] for t in targets}
            for fut in as_completed(fut_map):
                tid = fut_map[fut]
                processed_map[tid] = fut.result()

        ordered_results = [processed_map[t["id"]] for t in targets if t["id"] in processed_map]
        succeeded = sum(1 for r in ordered_results if r.get("status") == "done")
        failed = sum(1 for r in ordered_results if r.get("status") != "done")
        total_cost = round(sum(float(r.get("cost_yuan") or 0.0) for r in ordered_results), 3)

        return {
            "ok": failed == 0,
            "total": len(ordered_results),
            "succeeded": succeeded,
            "failed": failed,
            "total_cost_yuan": total_cost,
            "items": ordered_results,
            "all_items": self._read_batch_state()["items"],
        }
