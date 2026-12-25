"""Ambient Promo Sticker Smart-Corner Engine & Local Face-Tracking Cartoon Avatar Occluder (`sticker_engine.py`).

Core sticker placement & YuNet local face-tracking avatar occlusion capabilities:
  1. Built-in transparent PNG library (`16` e-commerce/ambient stickers + `12` cartoon/animal avatar head stickers)
     plus strict alpha-channel validation for custom PNG/WebP/GIF uploads (rejects opaque white-bg or empty images).
  2. Smart Corner Avoidance Planner (`plan_smart_ambient_stickers`):
     - Samples video frames at 160px long side;
     - Evaluates 4 corners (`top-left`, `top-right`, `bottom-left`, `bottom-right`) using
       `cost = 0.50 * detail_ratio + 0.35 * motion_ratio + 2.00 * skin_ratio + prior`
       (automatically avoiding faces/skin, bottom subtitle regions, and high-motion center zones);
     - Picks highest-contrast distinct-color stickers (`0.60 * luma_diff + 0.40 * rgb_dist`) at
       `basic` (every 5.0s), `advanced` (every 3.0s), or `super` (every 2.5s alternating) frequency.
  3. Local Offline Face-Tracking Occluder (`render_video_with_stickers_and_face_shield`):
     - Multi-face detection via OpenCV Frontal + Profile cascades + YCrCb skin verification + EMA trajectory smoothing
       with 0.45s turn-hold persistence (zero cloud API cost, zero external model download failures);
     - Supports `avatar` (cartoon/pet head sticker tracking), `soft` (feathered Gaussian privacy blur),
       and `pixel` (pixelated mosaic face shield).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import ASSETS, DATA, Store, atomic_json, now_iso
from .media_engine import (
    CREATE_NO_WINDOW,
    SDR_COLOR_TAGS,
    find_ffmpeg,
    probe_media,
    run_ffmpeg,
    video_encode_args,
)

STICKER_ROOT: Path = ASSETS / "stickers"
AMBIENT_DIR: Path = STICKER_ROOT / "ambient"
AVATAR_DIR: Path = STICKER_ROOT / "avatars"
ANIME_RIG_DIR: Path = STICKER_ROOT / "anime_rig"
CUSTOM_AMBIENT_DIR: Path = DATA / "custom_stickers" / "ambient"
CUSTOM_AVATAR_DIR: Path = DATA / "custom_stickers" / "avatars"

CORNERS: tuple[str, ...] = ("top-left", "top-right", "bottom-left", "bottom-right")
PORTRAIT_PRIORS: dict[str, float] = {
    "top-left": 0.00,
    "top-right": 0.08,
    "bottom-left": 0.38,
    "bottom-right": 0.50,
}
LANDSCAPE_PRIORS: dict[str, float] = {
    "top-left": 0.00,
    "top-right": 0.02,
    "bottom-left": 0.16,
    "bottom-right": 0.18,
}

BUILTIN_AMBIENT_SPECS: tuple[dict[str, Any], ...] = (
    {"id": "amb_flash_sale", "name": "限时特惠", "sub": "HOT SALE", "bg1": (255, 59, 48), "bg2": (255, 138, 0), "fg": (255, 255, 255), "shape": "pill"},
    {"id": "amb_factory", "name": "源头工厂", "sub": "直供好价", "bg1": (22, 119, 255), "bg2": (0, 184, 255), "fg": (255, 255, 255), "shape": "shield"},
    {"id": "amb_top_pick", "name": "爆款推荐", "sub": "TOP 1", "bg1": (255, 45, 85), "bg2": (255, 105, 135), "fg": (255, 244, 180), "shape": "burst"},
    {"id": "amb_price_guard", "name": "买贵必赔", "sub": "放心闭眼入", "bg1": (16, 185, 129), "bg2": (5, 150, 105), "fg": (255, 255, 255), "shape": "shield"},
    {"id": "amb_free_ship", "name": "顺丰包邮", "sub": "极速发货", "bg1": (30, 41, 59), "bg2": (71, 85, 105), "fg": (255, 214, 64), "shape": "pill"},
    {"id": "amb_good_review", "name": "好评如潮", "sub": "99%+回头客", "bg1": (245, 158, 11), "bg2": (234, 88, 12), "fg": (255, 255, 255), "shape": "burst"},
    {"id": "amb_low_stock", "name": "库存告急", "sub": "手慢无", "bg1": (220, 38, 38), "bg2": (153, 27, 27), "fg": (254, 240, 138), "shape": "pill"},
    {"id": "amb_new_arrival", "name": "新品首发", "sub": "NEW", "bg1": (124, 58, 237), "bg2": (168, 85, 247), "fg": (255, 255, 255), "shape": "pill"},
    {"id": "amb_real_test", "name": "亲测好用", "sub": "实拍严选", "bg1": (14, 165, 233), "bg2": (37, 99, 235), "fg": (255, 255, 255), "shape": "shield"},
    {"id": "amb_must_buy", "name": "闭眼入", "sub": "不踩雷", "bg1": (255, 196, 0), "bg2": (255, 145, 0), "fg": (28, 25, 23), "shape": "burst"},
    {"id": "amb_authentic", "name": "正品保障", "sub": "假一赔十", "bg1": (21, 128, 61), "bg2": (22, 163, 74), "fg": (255, 255, 255), "shape": "shield"},
    {"id": "amb_today_deal", "name": "今日秒杀", "sub": "立享福利", "bg1": (239, 68, 68), "bg2": (249, 115, 22), "fg": (255, 255, 255), "shape": "burst"},
    {"id": "amb_star_spark", "name": "高光严选", "sub": "严选品质", "bg1": (250, 204, 21), "bg2": (245, 158, 11), "fg": (30, 27, 75), "shape": "pill"},
    {"id": "amb_heart_like", "name": "超值种草", "sub": "口碑推荐", "bg1": (244, 63, 94), "bg2": (251, 113, 133), "fg": (255, 255, 255), "shape": "pill"},
    {"id": "amb_hot_flame", "name": "热销爆单", "sub": "人气飙升", "bg1": (234, 88, 12), "bg2": (220, 38, 38), "fg": (255, 251, 235), "shape": "burst"},
    {"id": "amb_shop_seal", "name": "店长力荐", "sub": "口碑好物", "bg1": (180, 83, 9), "bg2": (217, 119, 6), "fg": (255, 255, 255), "shape": "shield"},
)

BUILTIN_AVATAR_SPECS: tuple[dict[str, Any], ...] = (
    {"id": "av_shorthair_cat", "name": "美短银虎斑猫", "kind": "cat", "base": (168, 178, 192), "accent": (98, 108, 124), "cheek": (255, 168, 184)},
    {"id": "av_anime_girl", "name": "二次元萌妹头套", "kind": "anime_girl", "base": (252, 222, 206), "accent": (126, 86, 68), "cheek": (255, 152, 162)},
    {"id": "av_anime_boy", "name": "二次元型男头套", "kind": "anime_boy", "base": (248, 214, 192), "accent": (46, 48, 62), "cheek": (246, 164, 156)},
    {"id": "av_shiba_dog", "name": "元气柴犬", "kind": "dog", "base": (238, 172, 86), "accent": (252, 238, 212), "cheek": (255, 145, 155)},
    {"id": "av_panda", "name": "憨憨熊猫", "kind": "panda", "base": (248, 250, 252), "accent": (38, 42, 50), "cheek": (255, 156, 174)},
    {"id": "av_bunny", "name": "软萌白兔", "kind": "bunny", "base": (252, 246, 248), "accent": (255, 182, 198), "cheek": (255, 142, 168)},
    {"id": "av_cream_bear", "name": "奶油小熊", "kind": "bear", "base": (205, 152, 106), "accent": (242, 214, 184), "cheek": (248, 134, 134)},
    {"id": "av_cool_cat", "name": "酷飒墨镜猫", "kind": "cool_cat", "base": (246, 182, 78), "accent": (30, 34, 42), "cheek": (255, 145, 145)},
    {"id": "av_smile_emoji", "name": "开心笑脸头套", "kind": "smile", "base": (255, 214, 58), "accent": (88, 52, 18), "cheek": (255, 128, 110)},
    {"id": "av_lucky_orange", "name": "招财橘猫", "kind": "cat", "base": (250, 156, 62), "accent": (212, 102, 24), "cheek": (255, 150, 162)},
    {"id": "av_duckling", "name": "呆萌小黄鸭", "kind": "duck", "base": (255, 224, 72), "accent": (255, 138, 36), "cheek": (255, 146, 146)},
    {"id": "av_pink_pig", "name": "粉嫩小猪", "kind": "pig", "base": (255, 192, 208), "accent": (244, 128, 158), "cheek": (255, 116, 148)},
    {"id": "av_clever_fox", "name": "机智小狐狸", "kind": "cat", "base": (238, 116, 56), "accent": (250, 242, 232), "cheek": (255, 146, 154)},
    {"id": "av_koala", "name": "树袋考拉", "kind": "bear", "base": (162, 170, 182), "accent": (228, 232, 240), "cheek": (250, 156, 174)},
)

FACE_STYLE_CATALOG: tuple[dict[str, str], ...] = (
    {"id": "anime", "label": "【全挡脸·防侵权】二次元动漫人物脸（动态眨眼+说话对口型追踪）"},
    {"id": "avatar", "label": "【全挡脸·防侵权】卡通萌宠/二次元头套（歪头自动旋转跟随）"},
    {"id": "soft", "label": "【全挡脸·防侵权】强效柔焦磨砂挡脸（高隐私彻底防识脸）"},
    {"id": "pixel", "label": "【全挡脸·防侵权】重度像素马赛克挡脸（经典粗格彻底打码）"},
    {"id": "big_head", "label": "【趣味变形·露真脸】剪映夸张大头哈哈镜（2倍球面大头追踪）"},
    {"id": "crying", "label": "【趣味变形·露真脸】剪映委屈哭脸特效（八字眉撇嘴+动态流泪）"},
)

FACE_COVERAGE_CATALOG: tuple[dict[str, str], ...] = (
    {"id": "full", "label": "全程追踪 (100%)"},
    {"id": "first_3s", "label": "仅前 3 秒黄金机审期 (后段露真脸)"},
    {"id": "first_quarter", "label": "仅前 1/4 时段"},
    {"id": "first_third", "label": "仅前 1/3 时段"},
    {"id": "first_half", "label": "仅前 1/2 时段"},
)

YUNET_MODEL_PATH: Path = ASSETS / "models" / "face_detection_yunet_2023mar.onnx"

_BOOTSTRAP_LOCK = threading.RLock()
_CASCADE_LOCK = threading.RLock()
_YUNET_LOCK = threading.RLock()
_YUNET_DETECTOR: Any = None
_YUNET_LOAD_FAILED: bool = False
_FRONTAL_CASCADE: Any = None
_PROFILE_CASCADE: Any = None
_CORNER_CACHE_LOCK = threading.RLock()
_CORNER_STATS_CACHE: dict[tuple[str, tuple[tuple[float, float], ...]], list[dict[str, dict[str, Any]]]] = {}


def _load_cjk_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/msyh.ttc"]
        if bold
        else ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"]
    )
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_ambient_sticker_png(spec: dict[str, Any], dst_path: Path) -> None:
    w, h = 360, 168
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bg1 = tuple(spec["bg1"])
    bg2 = tuple(spec["bg2"])
    fg = tuple(spec["fg"])
    shape = str(spec.get("shape") or "pill")

    # Drop shadow
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.rounded_rectangle((18, 22, w - 14, h - 14), radius=42, fill=(0, 0, 0, 110))
    shadow = shadow.filter(ImageFilter.GaussianBlur(8))
    img = Image.alpha_composite(img, shadow)

    # Gradient badge mask
    mask = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mask)
    if shape == "burst":
        mdraw.rounded_rectangle((14, 14, w - 18, h - 20), radius=34, fill=255)
        mdraw.polygon([(26, 16), (48, 2), (66, 16)], fill=255)
        mdraw.polygon([(w - 72, h - 20), (w - 48, h - 4), (w - 28, h - 20)], fill=255)
    elif shape == "shield":
        mdraw.rounded_rectangle((16, 16, w - 18, h - 22), radius=26, fill=255)
    else:
        mdraw.rounded_rectangle((14, 16, w - 18, h - 20), radius=56, fill=255)

    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gpx = np.zeros((h, w, 4), dtype=np.uint8)
    xs = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    for c in range(3):
        gpx[:, :, c] = np.clip(bg1[c] * (1.0 - xs) + bg2[c] * xs, 0, 255).astype(np.uint8)
    gpx[:, :, 3] = np.asarray(mask, dtype=np.uint8)
    grad = Image.fromarray(gpx, mode="RGBA")
    img = Image.alpha_composite(img, grad)

    draw = ImageDraw.Draw(img)
    # Crisp white outer border
    if shape == "shield":
        draw.rounded_rectangle((16, 16, w - 18, h - 22), radius=26, outline=(255, 255, 255, 235), width=5)
    else:
        draw.rounded_rectangle((14, 16, w - 18, h - 20), radius=48 if shape == "pill" else 34, outline=(255, 255, 255, 235), width=5)

    font_main = _load_cjk_font(52, bold=True)
    font_sub = _load_cjk_font(25, bold=True)
    title = str(spec["name"])
    sub = str(spec["sub"])

    tb = draw.textbbox((0, 0), title, font=font_main)
    tw = tb[2] - tb[0]
    tx = max(24, (w - tw) // 2)
    ty = 26
    draw.text((tx + 2, ty + 3), title, font=font_main, fill=(0, 0, 0, 120))
    draw.text((tx, ty), title, font=font_main, fill=(*fg, 255))

    sb = draw.textbbox((0, 0), sub, font=font_sub)
    sw = sb[2] - sb[0]
    sx = max(26, (w - sw) // 2)
    sy = 98
    draw.rounded_rectangle((sx - 14, sy - 3, sx + sw + 14, sy + 31), radius=14, fill=(0, 0, 0, 72))
    draw.text((sx, sy), sub, font=font_sub, fill=(255, 255, 255, 245))

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst_path, format="PNG")


def _render_avatar_sticker_png(spec: dict[str, Any], dst_path: Path) -> None:
    kind = str(spec.get("kind") or "cat")
    if kind in ("anime_girl", "anime_boy"):
        rig_cand = ANIME_RIG_DIR / f"{kind}_open_m0.png"
        if rig_cand.is_file():
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(rig_cand) as rim:
                rim.convert("RGBA").resize((384, 384), Image.Resampling.LANCZOS).save(dst_path, format="PNG")
            return

    # 2x supersampled 640x640 -> 360x360 Lanczos anti-aliased vector rendering with generous full-face coverage
    sz = 640
    img = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    base = tuple(spec["base"])
    acc = tuple(spec["accent"])
    cheek = tuple(spec["cheek"])

    if kind in ("anime_girl", "anime_boy"):
        # High-craft procedural 2D anime head fallback when studio PNG asset is absent
        draw.ellipse((46, 52, 594, 596), fill=(*acc, 255), outline=(44, 32, 30, 255), width=10)
        draw.polygon(
            [(108, 250), (124, 430), (206, 548), (320, 612), (434, 548), (516, 430), (532, 250), (320, 150)],
            fill=(*base, 255),
            outline=(58, 36, 32, 255),
        )
        for ex in (224, 416):
            draw.ellipse((ex - 54, 304, ex + 54, 392), fill=(252, 252, 255, 255), outline=(48, 30, 28, 255), width=8)
            draw.ellipse((ex - 36, 314, ex + 36, 388), fill=(168, 102, 52, 255))
            draw.ellipse((ex - 18, 332, ex + 18, 368), fill=(46, 26, 22, 255))
            draw.ellipse((ex - 26, 320, ex - 6, 340), fill=(255, 255, 255, 255))
        draw.ellipse((136, 404, 212, 446), fill=(*cheek, 175))
        draw.ellipse((428, 404, 504, 446), fill=(*cheek, 175))
        draw.arc((282, 474, 358, 516), start=15, end=165, fill=(76, 36, 32, 255), width=8)
        for bx in range(96, 520, 58):
            draw.polygon([(bx, 118), (bx + 36, 292), (bx + 74, 126)], fill=(*acc, 255))
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        img.resize((360, 360), Image.Resampling.LANCZOS).save(dst_path, format="PNG")
        return

    # Ears behind head (2x coordinates)
    if kind in ("cat", "cool_cat"):
        draw.polygon([(68, 248), (104, 42), (264, 144)], fill=(*base, 255), outline=(40, 42, 48, 255), width=10)
        draw.polygon([(572, 248), (536, 42), (376, 144)], fill=(*base, 255), outline=(40, 42, 48, 255), width=10)
        draw.polygon([(106, 214), (128, 92), (228, 156)], fill=(*cheek, 225))
        draw.polygon([(534, 214), (512, 92), (412, 156)], fill=(*cheek, 225))
    elif kind == "bunny":
        draw.rounded_rectangle((138, 16, 258, 246), radius=56, fill=(*base, 255), outline=(45, 45, 52, 255), width=10)
        draw.rounded_rectangle((382, 16, 502, 246), radius=56, fill=(*base, 255), outline=(45, 45, 52, 255), width=10)
        draw.rounded_rectangle((170, 48, 226, 210), radius=28, fill=(*acc, 235))
        draw.rounded_rectangle((414, 48, 470, 210), radius=28, fill=(*acc, 235))
    elif kind in ("bear", "panda", "pig", "dog"):
        draw.ellipse((52, 54, 228, 230), fill=(*(acc if kind == "panda" else base), 255), outline=(40, 42, 48, 255), width=10)
        draw.ellipse((412, 54, 588, 230), fill=(*(acc if kind == "panda" else base), 255), outline=(40, 42, 48, 255), width=10)
        if kind != "panda":
            draw.ellipse((94, 96, 186, 188), fill=(*acc, 225))
            draw.ellipse((454, 96, 546, 188), fill=(*acc, 225))

    # Expanded full-coverage head circle (86% of canvas so chin/cheeks never leak)
    head_box = (44, 88, 596, 616) if kind != "bunny" else (58, 136, 582, 620)
    draw.ellipse(head_box, fill=(*base, 255), outline=(38, 40, 48, 255), width=12)

    if kind in ("cat", "cool_cat"):
        cx = 320
        for dx in (-46, 0, 46):
            draw.rounded_rectangle((cx + dx - 12, 104, cx + dx + 12, 192), radius=10, fill=(*acc, 215))

    cy = (head_box[1] + head_box[3]) // 2
    if kind == "panda":
        draw.ellipse((134, cy - 76, 272, cy + 48), fill=(*acc, 255))
        draw.ellipse((368, cy - 76, 506, cy + 48), fill=(*acc, 255))
    elif kind in ("dog", "bear"):
        draw.ellipse((212, cy + 8, 428, cy + 164), fill=(*acc, 245))

    if kind == "cool_cat":
        draw.rounded_rectangle((124, cy - 58, 294, cy + 34), radius=24, fill=(24, 26, 32, 255), outline=(255, 255, 255, 225), width=6)
        draw.rounded_rectangle((346, cy - 58, 516, cy + 34), radius=24, fill=(24, 26, 32, 255), outline=(255, 255, 255, 225), width=6)
        draw.line((294, cy - 20, 346, cy - 20), fill=(24, 26, 32, 255), width=12)
        draw.line((154, cy - 34, 206, cy + 6), fill=(255, 255, 255, 175), width=8)
        draw.line((376, cy - 34, 428, cy + 6), fill=(255, 255, 255, 175), width=8)
    else:
        for ex in (208, 432):
            draw.ellipse((ex - 34, cy - 46, ex + 34, cy + 22), fill=(32, 34, 40, 255))
            draw.ellipse((ex - 19, cy - 35, ex - 2, cy - 18), fill=(255, 255, 255, 255))

    draw.ellipse((110, cy + 24, 198, cy + 84), fill=(*cheek, 190))
    draw.ellipse((442, cy + 24, 530, cy + 84), fill=(*cheek, 190))

    if kind == "pig":
        draw.rounded_rectangle((244, cy + 16, 396, cy + 118), radius=44, fill=(*acc, 255), outline=(45, 38, 42, 255), width=8)
        draw.ellipse((278, cy + 48, 304, cy + 84), fill=(72, 36, 48, 255))
        draw.ellipse((336, cy + 48, 362, cy + 84), fill=(72, 36, 48, 255))
    elif kind == "duck":
        draw.rounded_rectangle((226, cy + 12, 414, cy + 102), radius=40, fill=(*acc, 255), outline=(60, 42, 20, 255), width=8)
    elif kind == "smile":
        draw.arc((202, cy - 8, 438, cy + 150), start=15, end=165, fill=(*acc, 255), width=16)
    else:
        draw.polygon([(294, cy + 28), (346, cy + 28), (320, cy + 58)], fill=(52, 42, 46, 255))
        draw.arc((256, cy + 42, 320, cy + 100), start=0, end=180, fill=(52, 42, 46, 255), width=10)
        draw.arc((320, cy + 42, 384, cy + 100), start=0, end=180, fill=(52, 42, 46, 255), width=10)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    img.resize((360, 360), Image.Resampling.LANCZOS).save(dst_path, format="PNG")


def analyze_sticker_properties(image_path: str | Path) -> dict[str, Any]:
    """Compute alpha coverage, mean RGB, mean luma, and aspect ratio for smart contrast picking."""
    with Image.open(image_path) as im:
        rgba = np.asarray(im.convert("RGBA"), dtype=np.float32)
    h, w, _ = rgba.shape
    alpha = rgba[:, :, 3] / 255.0
    fg_mask = alpha > 0.08
    coverage = float(np.mean(fg_mask))
    if np.any(fg_mask):
        rgb_vals = rgba[:, :, :3][fg_mask]
        mean_rgb = [round(float(np.mean(rgb_vals[:, i])), 2) for i in range(3)]
    else:
        mean_rgb = [255.0, 255.0, 255.0]
    luma = round(0.299 * mean_rgb[0] + 0.587 * mean_rgb[1] + 0.114 * mean_rgb[2], 2)
    return {
        "width": int(w),
        "height": int(h),
        "aspect": round(float(w) / max(1.0, float(h)), 4),
        "coverage": round(coverage, 4),
        "rgb": mean_rgb,
        "luma": luma,
    }


def validate_transparent_sticker(image_path: str | Path, *, max_bytes: int = 8 * 1024 * 1024) -> dict[str, Any]:
    """Validate uploaded sticker (`PNG`/`WebP`/`GIF`): must have real transparency and non-empty foreground."""
    p = Path(image_path).resolve()
    if not p.is_file():
        raise ValueError("贴纸文件不存在")
    size = p.stat().st_size
    if size <= 0 or size > max_bytes:
        raise ValueError("贴纸大小需在 8MB 以内")
    if p.suffix.lower() not in {".png", ".webp", ".gif"}:
        raise ValueError("仅支持透明背景 PNG / WebP / GIF 贴纸")

    with Image.open(p) as im:
        rgba = np.asarray(im.convert("RGBA"), dtype=np.uint8)
    h, w, _ = rgba.shape
    if w < 32 or h < 32:
        raise ValueError("贴纸尺寸过小（需至少 32×32 像素）")

    alpha = rgba[:, :, 3]
    transparent_ratio = float(np.mean(alpha < 235))
    opaque_fg_ratio = float(np.mean(alpha > 25))
    if opaque_fg_ratio < 0.02:
        raise ValueError("拒绝全透明空白图片，请上传含清晰图案的透明贴纸")
    if transparent_ratio < 0.04:
        # Check corners for solid white/solid color background
        corners = np.concatenate([
            rgba[:4, :4, :3].reshape(-1, 3),
            rgba[:4, -4:, :3].reshape(-1, 3),
            rgba[-4:, :4, :3].reshape(-1, 3),
            rgba[-4:, -4:, :3].reshape(-1, 3),
        ], axis=0)
        std_rgb = float(np.mean(np.std(corners.astype(np.float32), axis=0)))
        if std_rgb < 12.0:
            raise ValueError("检测到纯白底或纯色实心底图片！请上传抠好透明背景的 PNG/WebP 贴纸")
    return analyze_sticker_properties(p)


def _make_thumb_data_url(image_path: Path, max_edge: int = 96) -> str:
    try:
        with Image.open(image_path) as im:
            cp = im.convert("RGBA")
            cp.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            cp.save(buf, format="PNG", optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/png;base64,{b64}"
    except Exception:
        return ""


def ensure_builtin_stickers() -> dict[str, list[dict[str, Any]]]:
    """Ensure all 16 ambient stickers and 12 cartoon avatar head stickers exist on disk and return catalog."""
    with _BOOTSTRAP_LOCK:
        AMBIENT_DIR.mkdir(parents=True, exist_ok=True)
        AVATAR_DIR.mkdir(parents=True, exist_ok=True)
        CUSTOM_AMBIENT_DIR.mkdir(parents=True, exist_ok=True)
        CUSTOM_AVATAR_DIR.mkdir(parents=True, exist_ok=True)

        meta_cache_path = STICKER_ROOT / "catalog_cache_v1.json"
        cached: dict[str, Any] = {}
        if meta_cache_path.is_file():
            try:
                cached = json.loads(meta_cache_path.read_text(encoding="utf-8"))
            except Exception:
                cached = {}

        cache_dirty = False
        ambient_items: list[dict[str, Any]] = []
        for spec in BUILTIN_AMBIENT_SPECS:
            fp = AMBIENT_DIR / f"{spec['id']}.png"
            if not fp.is_file():
                _render_ambient_sticker_png(spec, fp)
                cache_dirty = True
            key = f"ambient:{fp.name}:{fp.stat().st_mtime_ns}"
            entry = cached.get(key)
            if not isinstance(entry, dict):
                props = analyze_sticker_properties(fp)
                entry = {
                    "id": spec["id"],
                    "name": spec["name"],
                    "category": "ambient",
                    "builtin": True,
                    "path": str(fp.resolve()),
                    "props": props,
                    "thumb": _make_thumb_data_url(fp, 112),
                }
                cached[key] = entry
                cache_dirty = True
            ambient_items.append(dict(entry))

        for fp in sorted(CUSTOM_AMBIENT_DIR.glob("*")):
            if fp.suffix.lower() not in {".png", ".webp", ".gif"} or not fp.is_file():
                continue
            key = f"custom_ambient:{fp.name}:{fp.stat().st_mtime_ns}"
            entry = cached.get(key)
            if not isinstance(entry, dict):
                try:
                    props = analyze_sticker_properties(fp)
                except Exception:
                    continue
                entry = {
                    "id": f"cust_amb_{fp.stem}",
                    "name": fp.stem[:20],
                    "category": "ambient",
                    "builtin": False,
                    "path": str(fp.resolve()),
                    "props": props,
                    "thumb": _make_thumb_data_url(fp, 112),
                }
                cached[key] = entry
                cache_dirty = True
            ambient_items.append(dict(entry))

        avatar_v2_stamp = AVATAR_DIR / ".hd_v2_ready"
        force_rebuild_avatars = not avatar_v2_stamp.is_file()
        avatar_items: list[dict[str, Any]] = []
        for spec in BUILTIN_AVATAR_SPECS:
            fp = AVATAR_DIR / f"{spec['id']}.png"
            if not fp.is_file() or (force_rebuild_avatars and spec.get("kind") not in ("anime_girl", "anime_boy")):
                _render_avatar_sticker_png(spec, fp)
                cache_dirty = True
        if force_rebuild_avatars:
            try:
                avatar_v2_stamp.write_text("v2_360_hd", encoding="utf-8")
            except OSError:
                pass
        for spec in BUILTIN_AVATAR_SPECS:
            fp = AVATAR_DIR / f"{spec['id']}.png"
            key = f"avatar:{fp.name}:{fp.stat().st_mtime_ns}"
            entry = cached.get(key)
            if not isinstance(entry, dict):
                props = analyze_sticker_properties(fp)
                entry = {
                    "id": spec["id"],
                    "name": spec["name"],
                    "category": "avatar",
                    "builtin": True,
                    "path": str(fp.resolve()),
                    "props": props,
                    "thumb": _make_thumb_data_url(fp, 104),
                }
                cached[key] = entry
                cache_dirty = True
            avatar_items.append(dict(entry))

        for fp in sorted(CUSTOM_AVATAR_DIR.glob("*")):
            if fp.suffix.lower() not in {".png", ".webp", ".gif"} or not fp.is_file():
                continue
            key = f"custom_avatar:{fp.name}:{fp.stat().st_mtime_ns}"
            entry = cached.get(key)
            if not isinstance(entry, dict):
                try:
                    props = analyze_sticker_properties(fp)
                except Exception:
                    continue
                entry = {
                    "id": f"cust_av_{fp.stem}",
                    "name": fp.stem[:20],
                    "category": "avatar",
                    "builtin": False,
                    "path": str(fp.resolve()),
                    "props": props,
                    "thumb": _make_thumb_data_url(fp, 104),
                }
                cached[key] = entry
                cache_dirty = True
            avatar_items.append(dict(entry))

        if cache_dirty:
            try:
                atomic_json(meta_cache_path, cached)
            except Exception:
                pass

        return {
            "ambient": ambient_items,
            "avatars": avatar_items,
            "face_styles": [dict(x) for x in FACE_STYLE_CATALOG],
            "face_coverages": [dict(x) for x in FACE_COVERAGE_CATALOG],
        }


def import_custom_stickers(paths: list[str], *, category: str = "ambient") -> dict[str, Any]:
    """Validate and copy 1+ transparent PNG/WebP/GIF files (or folder contents) into custom sticker store."""
    ensure_builtin_stickers()
    target_dir = CUSTOM_AVATAR_DIR if category == "avatar" else CUSTOM_AMBIENT_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    candidates: list[Path] = []
    for raw in paths or []:
        if not raw:
            continue
        p = Path(str(raw)).expanduser()
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in {".png", ".webp", ".gif"}:
                    candidates.append(child)
        elif p.is_file():
            candidates.append(p)

    imported: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    for src in candidates[:60]:
        try:
            props = validate_transparent_sticker(src)
            digest = hashlib.sha256(src.read_bytes()).hexdigest()[:10]
            safe_stem = "".join(ch for ch in src.stem if ch.isalnum() or ch in ("_", "-"))[:18] or "sticker"
            dst = target_dir / f"{safe_stem}_{digest}.png"
            with Image.open(src) as im:
                im.convert("RGBA").save(dst, format="PNG")
            imported.append({
                "name": src.name,
                "path": str(dst.resolve()),
                "props": props,
            })
        except Exception as exc:
            rejected.append({"name": src.name, "reason": str(exc)})

    catalog = ensure_builtin_stickers()
    return {
        "ok": len(imported) > 0 or len(rejected) == 0,
        "imported_count": len(imported),
        "rejected_count": len(rejected),
        "imported": imported,
        "rejected": rejected,
        "catalog": catalog,
    }


def delete_custom_sticker(sticker_id: str) -> dict[str, Any]:
    catalog = ensure_builtin_stickers()
    sid = str(sticker_id or "").strip()
    removed = False
    for group in ("ambient", "avatars"):
        for item in catalog.get(group, []):
            if item.get("id") == sid and not item.get("builtin"):
                fp = Path(str(item.get("path") or ""))
                if fp.is_file():
                    fp.unlink(missing_ok=True)
                    removed = True
    return {"ok": removed, "catalog": ensure_builtin_stickers()}


# ==================== Smart Corner Avoidance Algorithm (Port of sjtool) ====================
def _sample_video_frames_160(video_path: str | Path, sample_times: list[float]) -> list[np.ndarray]:
    """Sample BGR frames resized to 160px long side for fast corner detail/motion/skin scoring."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []
    frames: list[np.ndarray] = []
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        for t in sample_times:
            if fps > 0 and total_frames > 0:
                f_idx = max(0, min(total_frames - 1, int(round(t * fps))))
                cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            h, w = bgr.shape[:2]
            scale = 160.0 / max(w, h, 1)
            nw = max(32, int(round(w * scale)))
            nh = max(32, int(round(h * scale)))
            small = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA)
            frames.append(small)
    finally:
        cap.release()
    return frames


def _analyze_frame_corners(frames: list[np.ndarray]) -> dict[str, dict[str, Any]]:
    """Measure edge detail, temporal motion, skin ratio, and mean RGB for each of the 4 corners."""
    if not frames:
        return {}
    h, w = frames[0].shape[:2]
    mx = max(2, int(round(w * 0.04)))
    my = max(2, int(round(h * 0.045)))
    bw = max(12, int(round(w * 0.28)))
    bh = max(12, int(round(h * 0.22)))

    boxes = {
        "top-left": (mx, my, mx + bw, my + bh),
        "top-right": (max(0, w - mx - bw), my, w - mx, my + bh),
        "bottom-left": (mx, max(0, h - my - bh), mx + bw, h - my),
        "bottom-right": (max(0, w - mx - bw), max(0, h - my - bh), w - mx, h - my),
    }

    detail_maps: list[np.ndarray] = []
    skin_maps: list[np.ndarray] = []
    motion_maps: list[np.ndarray] = []
    prev_gray: np.ndarray | None = None

    for bgr in frames:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        detail_maps.append(np.hypot(gx, gy))

        ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
        skin = (
            (ycrcb[:, :, 0] > 55)
            & (ycrcb[:, :, 1] >= 133)
            & (ycrcb[:, :, 1] <= 177)
            & (ycrcb[:, :, 2] >= 77)
            & (ycrcb[:, :, 2] <= 129)
        ).astype(np.float32)
        skin_maps.append(skin)

        if prev_gray is not None and prev_gray.shape == gray.shape:
            motion_maps.append(np.abs(gray - prev_gray))
        else:
            motion_maps.append(np.zeros_like(gray))
        prev_gray = gray

    mean_detail = float(np.mean(detail_maps)) + 0.01
    mean_motion = float(np.mean(motion_maps)) + 0.01

    stats: dict[str, dict[str, Any]] = {}
    for corner, (x0, y0, x1, y1) in boxes.items():
        c_det = float(np.mean([dm[y0:y1, x0:x1] for dm in detail_maps]))
        c_mot = float(np.mean([mm[y0:y1, x0:x1] for mm in motion_maps]))
        c_skin = float(np.mean([sm[y0:y1, x0:x1] for sm in skin_maps]))
        rgb_patches = [f[y0:y1, x0:x1, ::-1].astype(np.float32) for f in frames]
        mean_rgb = [
            float(np.mean([p[:, :, 0] for p in rgb_patches])),
            float(np.mean([p[:, :, 1] for p in rgb_patches])),
            float(np.mean([p[:, :, 2] for p in rgb_patches])),
        ]
        det_ratio = min(3.0, c_det / mean_detail)
        mot_ratio = min(3.0, c_mot / mean_motion)
        stats[corner] = {
            "detail_ratio": det_ratio,
            "motion_ratio": mot_ratio,
            "skin_ratio": c_skin,
            "bg_rgb": mean_rgb,
        }
    return stats


def _sticker_contrast_score(props: dict[str, Any], bg_rgb: list[float]) -> float:
    bg_luma = 0.299 * bg_rgb[0] + 0.587 * bg_rgb[1] + 0.114 * bg_rgb[2]
    st_luma = float(props.get("luma", 180.0))
    st_rgb = props.get("rgb") or [255.0, 80.0, 60.0]
    cov = float(props.get("coverage", 0.35))
    luma_score = 0.60 * abs(st_luma - bg_luma) / 255.0
    rgb_dist = math.hypot(st_rgb[0] - bg_rgb[0], st_rgb[1] - bg_rgb[1], st_rgb[2] - bg_rgb[2]) / 441.7
    cov_score = 0.10 * min(1.0, cov / 0.40)
    return luma_score + 0.40 * rgb_dist + cov_score


def plan_smart_ambient_stickers(
    video_path: str | Path,
    *,
    duration_sec: float,
    width: int,
    height: int,
    frequency: str = "advanced",  # "basic" (5s) | "advanced" (3s) | "super" (2.5s)
    max_stickers: int = 3,
    pick_mode: str = "smart",     # "smart" | "random"
    place_mode: str = "smart",    # "smart" | "corners"
    selected_ids: list[str] | None = None,
    scale_ratio: float = 0.22,
    seed: int = 0,
) -> list[dict[str, Any]]:
    """Plan timed ambient sticker overlays avoiding faces, text, and high-motion regions."""
    catalog = ensure_builtin_stickers()["ambient"]
    if selected_ids:
        id_set = {str(x) for x in selected_ids}
        pool = [s for s in catalog if s["id"] in id_set and Path(s["path"]).is_file()]
    else:
        pool = [s for s in catalog if Path(s["path"]).is_file()]
    if not pool or duration_sec < 1.2:
        return []

    rng = random.Random(seed or int(duration_sec * 1000) ^ width)
    interval = 5.0 if frequency == "basic" else (2.5 if frequency == "super" else 3.0)
    show_dur = 2.2 if frequency == "basic" else (2.3 if frequency == "super" else 2.6)

    windows: list[tuple[float, float]] = []
    t_cur = 0.6
    limit_count = max(1, min(10, int(max_stickers or 3)))
    while t_cur + 0.9 < duration_sec and len(windows) < limit_count:
        t_end = min(duration_sec - 0.15, round(t_cur + show_dur, 3))
        if t_end - t_cur >= 0.8:
            windows.append((round(t_cur, 3), t_end))
        t_cur += interval

    if not windows:
        windows.append((0.3, min(duration_sec - 0.1, 2.5)))

    is_portrait = height > width * 1.15
    priors = PORTRAIT_PRIORS if is_portrait else LANDSCAPE_PRIORS

    planned: list[dict[str, Any]] = []
    last_corner = ""
    last_sticker_id = ""

    per_window_stats: list[dict[str, dict[str, Any]]] = [{} for _ in windows]
    if place_mode == "smart":
        vp_obj = Path(video_path)
        cache_k: tuple[str, tuple[tuple[float, float], ...]] | None = None
        if vp_obj.is_file():
            st_f = vp_obj.stat()
            fp_sig = f"{vp_obj.resolve()}|{st_f.st_size}|{st_f.st_mtime_ns}"
            cache_k = (fp_sig, tuple(windows))
            with _CORNER_CACHE_LOCK:
                hit_stats = _CORNER_STATS_CACHE.get(cache_k)
            if hit_stats is not None and len(hit_stats) == len(windows):
                per_window_stats = hit_stats
                cache_k = None  # already loaded
        if any(not d for d in per_window_stats) and vp_obj.is_file():
            # Single VideoCapture open across all sticker windows (~25ms total vs 60x re-opens across 1-to-N variants!)
            all_ts_per_win = [
                sorted({round(max(0.0, ws + 0.2), 2), round(0.5 * (ws + we), 2), round(max(0.0, we - 0.2), 2)})
                for (ws, we) in windows
            ]
            flat_unique_ts = sorted({t for sub in all_ts_per_win for t in sub})
            sampled_frames = _sample_video_frames_160(vp_obj, flat_unique_ts)
            ts_to_frame = dict(zip(flat_unique_ts, sampled_frames))
            computed_list: list[dict[str, dict[str, Any]]] = []
            for sub_ts in all_ts_per_win:
                w_frames = [ts_to_frame[t] for t in sub_ts if t in ts_to_frame]
                if not w_frames and sampled_frames:
                    w_frames = sampled_frames[:1]
                computed_list.append(_analyze_frame_corners(w_frames))
            per_window_stats = computed_list
            if cache_k is not None:
                with _CORNER_CACHE_LOCK:
                    if len(_CORNER_STATS_CACHE) >= 128:
                        _CORNER_STATS_CACHE.pop(next(iter(_CORNER_STATS_CACHE)), None)
                    _CORNER_STATS_CACHE[cache_k] = computed_list

    for idx, (ws, we) in enumerate(windows):
        corner_stats = per_window_stats[idx] if (place_mode == "smart" and idx < len(per_window_stats)) else {}

        if place_mode == "smart" and corner_stats:
            scored_corners: list[tuple[float, str]] = []
            for c_name in CORNERS:
                st = corner_stats[c_name]
                stay_penalty = 0.08 if c_name == last_corner else 0.0
                cost = (
                    0.50 * st["detail_ratio"]
                    + 0.35 * st["motion_ratio"]
                    + 2.00 * st["skin_ratio"]
                    + priors.get(c_name, 0.1)
                    + stay_penalty
                )
                scored_corners.append((cost, c_name))
            scored_corners.sort(key=lambda x: x[0])
            chosen_corner = scored_corners[0][1]
            bg_rgb = corner_stats[chosen_corner]["bg_rgb"]
        else:
            avail = [c for c in CORNERS if c != last_corner] or list(CORNERS)
            chosen_corner = avail[idx % len(avail)]
            bg_rgb = [128.0, 128.0, 128.0]

        if pick_mode == "smart":
            ranked = sorted(
                pool,
                key=lambda item: _sticker_contrast_score(item.get("props") or {}, bg_rgb) + 0.08 * rng.random(),
                reverse=True,
            )
            chosen_sticker = next((s for s in ranked if s["id"] != last_sticker_id), ranked[0])
        else:
            avail_s = [s for s in pool if s["id"] != last_sticker_id] or pool
            chosen_sticker = rng.choice(avail_s)

        props = chosen_sticker.get("props") or {}
        aspect = max(0.35, float(props.get("aspect") or 2.0))
        target_w = max(96, int(round(width * max(0.12, min(0.36, float(scale_ratio))) / 2.0) * 2))
        target_h = max(48, int(round((target_w / aspect) / 2.0) * 2))
        max_h = int(round(height * 0.24))
        if target_h > max_h:
            target_h = max(48, (max_h // 2) * 2)
            target_w = max(64, int(round((target_h * aspect) / 2.0) * 2))

        mx_px = int(round(width * 0.038))
        my_px = int(round(height * (0.095 if "top" in chosen_corner else 0.155)))
        x_px = mx_px if "left" in chosen_corner else max(8, width - mx_px - target_w)
        y_px = my_px if "top" in chosen_corner else max(8, height - my_px - target_h)

        planned.append({
            "sticker_id": chosen_sticker["id"],
            "name": chosen_sticker["name"],
            "path": chosen_sticker["path"],
            "corner": chosen_corner,
            "start": ws,
            "end": we,
            "x": x_px,
            "y": y_px,
            "w": target_w,
            "h": target_h,
        })
        last_corner = chosen_corner
        last_sticker_id = chosen_sticker["id"]

    return planned


# ==================== YuNet 5-Keypoint Face Tracker & Jianying-Style Face Effects ====================
def _get_yunet_detector() -> Any:
    """Load OpenCV Zoo YuNet 5-keypoint ONNX from memory buffer (100% immune to non-ASCII paths)."""
    global _YUNET_DETECTOR, _YUNET_LOAD_FAILED
    with _YUNET_LOCK:
        if _YUNET_DETECTOR is not None:
            return _YUNET_DETECTOR
        if _YUNET_LOAD_FAILED or not hasattr(cv2, "FaceDetectorYN"):
            return None
        if not YUNET_MODEL_PATH.is_file():
            _YUNET_LOAD_FAILED = True
            return None
        try:
            raw_buf = np.frombuffer(YUNET_MODEL_PATH.read_bytes(), dtype=np.uint8)
            _YUNET_DETECTOR = cv2.FaceDetectorYN.create(
                "onnx",
                raw_buf,
                np.empty(0, dtype=np.uint8),
                (320, 320),
                0.45,
                0.30,
                5000,
            )
            return _YUNET_DETECTOR
        except Exception:
            try:
                ascii_tmp = Path(tempfile.gettempdir()) / "gs_yunet_2023mar.onnx"
                if not ascii_tmp.is_file() or ascii_tmp.stat().st_size != YUNET_MODEL_PATH.stat().st_size:
                    shutil.copy2(YUNET_MODEL_PATH, ascii_tmp)
                _YUNET_DETECTOR = cv2.FaceDetectorYN.create(str(ascii_tmp), "", (320, 320), 0.45, 0.30, 5000)
                return _YUNET_DETECTOR
            except Exception:
                _YUNET_LOAD_FAILED = True
                return None


def _get_face_cascades() -> tuple[Any, Any]:
    global _FRONTAL_CASCADE, _PROFILE_CASCADE
    with _CASCADE_LOCK:
        if _FRONTAL_CASCADE is None:
            base = Path(cv2.data.haarcascades)
            f_xml = base / "haarcascade_frontalface_default.xml"
            p_xml = base / "haarcascade_profileface.xml"
            _FRONTAL_CASCADE = cv2.CascadeClassifier(str(f_xml)) if f_xml.is_file() else None
            _PROFILE_CASCADE = cv2.CascadeClassifier(str(p_xml)) if p_xml.is_file() else None
        return _FRONTAL_CASCADE, _PROFILE_CASCADE


def _default_landmarks_for_box(x: float, y: float, bw: float, bh: float) -> list[list[float]]:
    """Synthesize geometric 5-point landmarks `[reye, leye, nose, rmouth, lmouth]` if fallback detector is used."""
    return [
        [x + bw * 0.32, y + bh * 0.38],
        [x + bw * 0.68, y + bh * 0.38],
        [x + bw * 0.50, y + bh * 0.56],
        [x + bw * 0.36, y + bh * 0.75],
        [x + bw * 0.64, y + bh * 0.75],
    ]


def _detect_faces_and_landmarks(bgr_small: np.ndarray) -> list[dict[str, Any]]:
    """Detect up to 4 faces with 5 landmarks (`reye`, `leye`, `nose`, `rmouth`, `lmouth`) via YuNet ONNX + Haar fallback."""
    h, w = bgr_small.shape[:2]
    if h < 24 or w < 24:
        return []

    yunet = _get_yunet_detector()
    if yunet is not None:
        with _YUNET_LOCK:
            try:
                yunet.setInputSize((w, h))
                _, faces = yunet.detect(bgr_small)
            except Exception:
                faces = None
        if faces is not None and len(faces) > 0:
            rows = sorted(faces.tolist(), key=lambda r: float(r[14]), reverse=True)
            results: list[dict[str, Any]] = []
            for r in rows:
                bx, by, bw, bh = float(r[0]), float(r[1]), float(r[2]), float(r[3])
                if bw < 14 or bh < 14:
                    continue
                x0 = max(0.0, bx)
                y0 = max(0.0, by)
                x1 = min(float(w), bx + bw)
                y1 = min(float(h), by + bh)
                if (x1 - x0) < 12 or (y1 - y0) < 12:
                    continue
                cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
                dup = False
                for prev in results:
                    px, py, pw, ph = prev["box"]
                    if abs(cx - (px + pw * 0.5)) < max(x1 - x0, pw) * 0.50 and abs(cy - (py + ph * 0.5)) < max(y1 - y0, ph) * 0.50:
                        dup = True
                        break
                if dup:
                    continue
                kps = [
                    [float(r[4]), float(r[5])],
                    [float(r[6]), float(r[7])],
                    [float(r[8]), float(r[9])],
                    [float(r[10]), float(r[11])],
                    [float(r[12]), float(r[13])],
                ]
                results.append({"box": [x0, y0, x1 - x0, y1 - y0], "kps": kps, "score": float(r[14])})
                if len(results) >= 4:
                    break
            if results:
                return results

    # Fallback to Haar cascades if YuNet returned empty and cascade XMLs exist
    frontal, profile = _get_face_cascades()
    if frontal is None and profile is None:
        return []
    gray = cv2.equalizeHist(cv2.cvtColor(bgr_small, cv2.COLOR_BGR2GRAY))
    min_sz = max(20, int(round(min(w, h) * 0.075)))

    raw_boxes: list[tuple[int, int, int, int]] = []
    if frontal is not None:
        dets = frontal.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=4, minSize=(min_sz, min_sz))
        for (x, y, bw, bh) in (dets if len(dets) else []):
            raw_boxes.append((int(x), int(y), int(bw), int(bh)))

    if profile is not None and not raw_boxes:
        dets_p = profile.detectMultiScale(gray, scaleFactor=1.14, minNeighbors=4, minSize=(min_sz, min_sz))
        for (x, y, bw, bh) in (dets_p if len(dets_p) else []):
            raw_boxes.append((int(x), int(y), int(bw), int(bh)))
        if not raw_boxes:
            flipped = cv2.flip(gray, 1)
            dets_fp = profile.detectMultiScale(flipped, scaleFactor=1.14, minNeighbors=4, minSize=(min_sz, min_sz))
            for (x, y, bw, bh) in (dets_fp if len(dets_fp) else []):
                raw_boxes.append((int(w - x - bw), int(y), int(bw), int(bh)))

    if not raw_boxes:
        return []

    ycrcb = cv2.cvtColor(bgr_small, cv2.COLOR_BGR2YCrCb)
    verified: list[dict[str, Any]] = []
    for (x, y, bw, bh) in raw_boxes:
        x0_i, y0_i = max(0, x), max(0, y)
        x1_i, y1_i = min(w, x + bw), min(h, y + bh)
        roi = ycrcb[y0_i:y1_i, x0_i:x1_i]
        if roi.size == 0:
            continue
        skin_ratio = float(np.mean(
            (roi[:, :, 0] > 45)
            & (roi[:, :, 1] >= 128)
            & (roi[:, :, 1] <= 182)
            & (roi[:, :, 2] >= 74)
            & (roi[:, :, 2] <= 135)
        ))
        if skin_ratio >= 0.14:
            cx_f, cy_f = x + bw * 0.5, y + bh * 0.5
            keep = True
            for prev in verified:
                vx, vy, vw, vh = prev["box"]
                if abs(cx_f - (vx + vw * 0.5)) < max(bw, vw) * 0.55 and abs(cy_f - (vy + vh * 0.5)) < max(bh, vh) * 0.55:
                    keep = False
                    break
            if keep:
                bx_f, by_f, bw_f, bh_f = float(x0_i), float(y0_i), float(x1_i - x0_i), float(y1_i - y0_i)
                verified.append({
                    "box": [bx_f, by_f, bw_f, bh_f],
                    "kps": _default_landmarks_for_box(bx_f, by_f, bw_f, bh_f),
                    "score": 0.65,
                })
    return verified[:4]


def _detect_faces_in_frame(bgr_small: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Backward-compatible bounding-box list `(x, y, w, h)` powered by YuNet ONNX + Haar fallback."""
    out: list[tuple[int, int, int, int]] = []
    for d in _detect_faces_and_landmarks(bgr_small):
        bx, by, bw, bh = d["box"]
        out.append((int(round(bx)), int(round(by)), int(round(bw)), int(round(bh))))
    return out


def _compute_head_roll_deg(kps: list[list[float]]) -> float:
    """Compute head roll tilt in degrees from `[reye, leye]`, clamped to `[-40, +40]`."""
    if len(kps) < 2:
        return 0.0
    dx = float(kps[1][0] - kps[0][0])
    dy = float(kps[1][1] - kps[0][1])
    if abs(dx) < 2.0 and abs(dy) < 2.0:
        return 0.0
    deg = math.degrees(math.atan2(dy, max(2.0, abs(dx))))
    return max(-40.0, min(40.0, deg))


def _alpha_blit_bgra(
    frame_bgr: np.ndarray,
    sticker_bgra: np.ndarray,
    cx: int,
    cy: int,
    target_w: int,
    target_h: int,
    angle_deg: float = 0.0,
    luma_gain: float = 1.0,
) -> None:
    """Fast single-warpAffine + AVX2 `cv2.blendLinear` BGRA compositor (`~3.8ms/frame` at 1080p)."""
    fh, fw = frame_bgr.shape[:2]
    tw = max(12, int(target_w))
    th = max(12, int(target_h))
    sh, sw = sticker_bgra.shape[:2]

    if abs(float(angle_deg)) >= 1.6:
        cw = int(math.ceil(tw * 1.20))
        ch = int(math.ceil(th * 1.20))
        # Fused scale + rotate in a single C++ warpAffine pass (no intermediate resize or zero-padding copy!)
        ang = math.radians(-float(angle_deg))
        cos_a = math.cos(ang)
        sin_a = math.sin(ang)
        sx = tw / float(max(1, sw))
        sy = th / float(max(1, sh))
        scx, scy = sw * 0.5, sh * 0.5
        rot_m = np.array(
            [
                [sx * cos_a, sy * sin_a, cw * 0.5 - (sx * cos_a * scx + sy * sin_a * scy)],
                [-sx * sin_a, sy * cos_a, ch * 0.5 - (-sx * sin_a * scx + sy * cos_a * scy)],
            ],
            dtype=np.float32,
        )
        resized = cv2.warpAffine(
            sticker_bgra,
            rot_m,
            (cw, ch),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0, 0),
        )
        tw, th = cw, ch
    else:
        interp = cv2.INTER_AREA if (tw <= sw) else cv2.INTER_LINEAR
        resized = cv2.resize(sticker_bgra, (tw, th), interpolation=interp)

    x0 = cx - tw // 2
    y0 = cy - th // 2
    x1 = x0 + tw
    y1 = y0 + th

    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    dx1 = min(fw, x1)
    dy1 = min(fh, y1)
    if dx1 <= dx0 or dy1 <= dy0:
        return

    patch = resized[sy0 : sy0 + (dy1 - dy0), sx0 : sx0 + (dx1 - dx0)]
    src_bgr = patch[:, :, :3]
    if abs(float(luma_gain) - 1.0) > 0.018:
        src_bgr = cv2.convertScaleAbs(src_bgr, alpha=float(luma_gain), beta=0.0)
    dst_roi = frame_bgr[dy0:dy1, dx0:dx1]
    w1 = patch[:, :, 3].astype(np.float32) * (1.0 / 255.0)
    w2 = 1.0 - w1
    frame_bgr[dy0:dy1, dx0:dx1] = cv2.blendLinear(src_bgr, dst_roi, w1, w2)


_BIG_HEAD_LUT_LOCK = threading.Lock()
_BIG_HEAD_LUT_CACHE: dict[int, tuple[np.ndarray, np.ndarray]] = {}
_ANIME_RIG_LOCK = threading.RLock()
_ANIME_RIG_CACHE: dict[str, dict[tuple[str, int], np.ndarray]] = {}


def _get_big_head_unit_lut(strength: float = 0.50) -> tuple[np.ndarray, np.ndarray]:
    """Return cached 128x128 normalized spherical fisheye displacement fields `(rel_x, rel_y)` in `[-1, 1]`."""
    s_key = int(round(float(strength) * 1000))
    with _BIG_HEAD_LUT_LOCK:
        hit = _BIG_HEAD_LUT_CACHE.get(s_key)
        if hit is not None:
            return hit
        n = 128
        u = np.linspace(-1.0, 1.0, n, dtype=np.float32)
        gx, gy = np.meshgrid(u, u)
        r_norm = np.sqrt(gx * gx + gy * gy)
        inside = r_norm < 1.0
        scale = np.ones_like(r_norm, dtype=np.float32)
        r_in = r_norm[inside]
        bulge = (0.5 * (1.0 + np.cos(np.pi * r_in))) ** 0.78
        scale[inside] = 1.0 - float(strength) * bulge
        rel_x = (gx * scale).astype(np.float32)
        rel_y = (gy * scale).astype(np.float32)
        _BIG_HEAD_LUT_CACHE[s_key] = (rel_x, rel_y)
        return rel_x, rel_y


def _apply_big_head_effect(
    frame_bgr: np.ndarray,
    box: list[float],
    kps: list[list[float]],
    strength: float = 0.50,
) -> None:
    """Jianying-style Big-Head 2x caricature fisheye expansion via cached LUT (`~1.6ms/frame`, seamless shoulders)."""
    fh, fw = frame_bgr.shape[:2]
    fx, fy, bw, bh = box
    if bw < 16 or bh < 16:
        return

    if len(kps) >= 3:
        cx = (kps[0][0] + kps[1][0] + kps[2][0]) / 3.0
        cy = ((kps[0][1] + kps[1][1]) * 0.5) * 0.58 + fy * 0.42 + bh * 0.12
    else:
        cx = fx + bw * 0.50
        cy = fy + bh * 0.44

    rx = max(28.0, bw * 1.66)
    ry = max(34.0, bh * 1.76)
    x0 = max(0, int(math.floor(cx - rx)))
    y0 = max(0, int(math.floor(cy - ry)))
    x1 = min(fw, int(math.ceil(cx + rx)))
    y1 = min(fh, int(math.ceil(cy + ry)))
    rw, rh = x1 - x0, y1 - y0
    if rw < 16 or rh < 16:
        return

    roi = frame_bgr[y0:y1, x0:x1].copy()
    rel_x, rel_y = _get_big_head_unit_lut(strength)
    # Map full [-rx..+rx, -ry..+ry] lens box and crop to clipped ROI bounds when head approaches frame edge
    full_w = max(16, int(round(rx * 2.0)))
    full_h = max(16, int(round(ry * 2.0)))
    mx_full = cv2.resize(rel_x, (full_w, full_h), interpolation=cv2.INTER_LINEAR) * float(rx) + float(cx - x0)
    my_full = cv2.resize(rel_y, (full_w, full_h), interpolation=cv2.INTER_LINEAR) * float(ry) + float(cy - y0)

    off_x = max(0, int(round(rx - (cx - x0))))
    off_y = max(0, int(round(ry - (cy - y0))))
    map_x = mx_full[off_y : off_y + rh, off_x : off_x + rw]
    map_y = my_full[off_y : off_y + rh, off_x : off_x + rw]
    if map_x.shape != (rh, rw) or map_y.shape != (rh, rw):
        map_x = cv2.resize(mx_full, (rw, rh), interpolation=cv2.INTER_LINEAR)
        map_y = cv2.resize(my_full, (rw, rh), interpolation=cv2.INTER_LINEAR)

    frame_bgr[y0:y1, x0:x1] = cv2.remap(
        roi,
        map_x,
        map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REFLECT_101,
    )


def _apply_crying_face_effect(
    frame_bgr: np.ndarray,
    box: list[float],
    kps: list[list[float]],
    t_sec: float,
) -> None:
    """Jianying-style Crying Face: high-impact aggrieved八字眉/sad pout warp on fast coarse grid + watery red flush + animated tears."""
    fh, fw = frame_bgr.shape[:2]
    fx, fy, bw, bh = box
    if bw < 16 or bh < 16:
        return
    pts = kps if len(kps) >= 5 else _default_landmarks_for_box(fx, fy, bw, bh)
    reye, leye, nose, rmouth, lmouth = pts[0], pts[1], pts[2], pts[3], pts[4]

    pad_x = bw * 0.45
    pad_y = bh * 0.48
    x0 = max(0, int(math.floor(fx - pad_x)))
    y0 = max(0, int(math.floor(fy - pad_y)))
    x1 = min(fw, int(math.ceil(fx + bw + pad_x)))
    y1 = min(fh, int(math.ceil(fy + bh + pad_y)))
    rw, rh = x1 - x0, y1 - y0
    if rw < 16 or rh < 16:
        return

    roi = frame_bgr[y0:y1, x0:x1].copy()
    # Evaluate Gaussian displacement & blush fields on bounded 96x112 coarse grid (~12x faster than full 1080p ROI!)
    gw = min(rw, 96)
    gh = min(rh, 112)
    sx = rw / float(gw)
    sy = rh / float(gh)
    cgx, cgy = np.meshgrid(
        (np.arange(gw, dtype=np.float32) + 0.5) * sx,
        (np.arange(gh, dtype=np.float32) + 0.5) * sy,
    )
    disp_x = np.zeros((gh, gw), dtype=np.float32)
    disp_y = np.zeros((gh, gw), dtype=np.float32)

    roll_deg = _compute_head_roll_deg(pts)
    roll_rad = math.radians(roll_deg)
    down_vx = -math.sin(roll_rad)
    down_vy = math.cos(roll_rad)

    def _add_warp(px: float, py: float, shift_down: float, shift_out: float, sigma: float) -> None:
        lx = float(px - x0)
        ly = float(py - y0)
        d2 = (cgx - lx) ** 2 + (cgy - ly) ** 2
        w_g = np.exp(-d2 / max(6.0, 2.0 * sigma * sigma)).astype(np.float32)
        vx = down_vx * shift_down + math.cos(roll_rad) * shift_out
        vy = down_vy * shift_down + math.sin(roll_rad) * shift_out
        disp_x[:] -= vx * w_g
        disp_y[:] -= vy * w_g

    sig_m = max(4.5, bw * 0.10)
    sig_e = max(5.0, bw * 0.115)
    mcx = (rmouth[0] + lmouth[0]) * 0.5
    mcy = (rmouth[1] + lmouth[1]) * 0.5
    ecx = (reye[0] + leye[0]) * 0.5
    ecy = (reye[1] + leye[1]) * 0.5

    # Distinct sad mouth-corner downturn localized to lips
    wobble = 1.0 + 0.08 * math.sin(t_sec * 10.0)
    _add_warp(rmouth[0], rmouth[1], bh * 0.135 * wobble, -bw * 0.018, sig_m)
    _add_warp(lmouth[0], lmouth[1], bh * 0.135 * wobble, bw * 0.018, sig_m)
    _add_warp(mcx, mcy + bh * 0.025, -bh * 0.022, 0.0, sig_m * 0.55)

    # Aggrieved八字眉 outer droop + inner brow lift
    _add_warp(reye[0] - bw * 0.08, reye[1] - bh * 0.11, bh * 0.095, 0.0, sig_e)
    _add_warp(leye[0] + bw * 0.08, leye[1] - bh * 0.11, bh * 0.095, 0.0, sig_e)
    _add_warp(ecx, ecy - bh * 0.14, -bh * 0.058, 0.0, sig_e * 0.75)

    # Protect nose & nostrils from vertical stretching between brow & mouth warps
    nd2 = (cgx - float(nose[0] - x0)) ** 2 + (cgy - float(nose[1] - y0)) ** 2
    nose_keep = 1.0 - 0.88 * np.exp(-nd2 / max(6.0, 2.0 * (bw * 0.15) ** 2)).astype(np.float32)
    disp_x *= nose_keep
    disp_y *= nose_keep

    up_dx = cv2.resize(disp_x, (rw, rh), interpolation=cv2.INTER_LINEAR)
    up_dy = cv2.resize(disp_y, (rw, rh), interpolation=cv2.INTER_LINEAR)
    base_x = np.arange(rw, dtype=np.float32)[None, :]
    base_y = np.arange(rh, dtype=np.float32)[:, None]
    warped = cv2.remap(
        roi,
        base_x + up_dx,
        base_y + up_dy,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REFLECT_101,
    ).astype(np.float32)

    # Vivid crying red eye-rim & nose-tip flush
    c_flush = np.zeros((gh, gw), dtype=np.float32)
    for (fx_p, fy_p, fsig, famp) in (
        (reye[0], reye[1] + bh * 0.05, bw * 0.18, 0.36),
        (leye[0], leye[1] + bh * 0.05, bw * 0.18, 0.36),
        (nose[0], nose[1], bw * 0.15, 0.34),
    ):
        d2 = (cgx - (fx_p - x0)) ** 2 + (cgy - (fy_p - y0)) ** 2
        c_flush += float(famp) * np.exp(-d2 / max(6.0, 2.0 * fsig * fsig))
    flush_mask = cv2.resize(np.clip(c_flush, 0.0, 0.44), (rw, rh), interpolation=cv2.INTER_LINEAR)
    warped[:, :, 0] = warped[:, :, 0] * (1.0 - flush_mask * 0.35)
    warped[:, :, 1] = warped[:, :, 1] * (1.0 - flush_mask * 0.32)
    warped[:, :, 2] = np.clip(warped[:, :, 2] + flush_mask * 56.0, 0, 255)

    # Translucent watery tear tracks (softly blurred) + crisp glistening specular teardrops below both eyes
    overlay = np.zeros((rh, rw, 4), dtype=np.uint8)
    tear_len = max(12.0, bh * 0.36)
    tear_w = max(2, int(round(bw * 0.036)))
    for side_i, eye_pt in enumerate((reye, leye)):
        ex = float(eye_pt[0] - x0) + down_vx * (bh * 0.044)
        ey = float(eye_pt[1] - y0) + down_vy * (bh * 0.044)
        end_x = ex + down_vx * tear_len
        end_y = ey + down_vy * tear_len
        cv2.line(
            overlay,
            (int(round(ex)), int(round(ey))),
            (int(round(end_x)), int(round(end_y))),
            (248, 232, 196, 86),
            thickness=tear_w,
            lineType=cv2.LINE_AA,
        )
        cv2.circle(overlay, (int(round(ex)), int(round(ey))), max(2, tear_w), (255, 250, 240, 145), -1, cv2.LINE_AA)
        for drop_k in (0, 1):
            phase = (t_sec * 1.70 + side_i * 0.37 + drop_k * 0.50) % 1.0
            dx_p = ex + down_vx * (tear_len * phase) + math.sin(phase * 6.28 + side_i) * (tear_w * 0.28)
            dy_p = ey + down_vy * (tear_len * phase)
            r_drop = max(2, int(round(tear_w * (0.78 + 0.30 * math.sin(phase * 3.14)))))
            alpha_d = int(round(168 * math.sin(phase * 3.14159)))
            cv2.circle(overlay, (int(round(dx_p)), int(round(dy_p))), r_drop, (250, 230, 188, alpha_d), -1, cv2.LINE_AA)
            cv2.circle(overlay, (int(round(dx_p - 1)), int(round(dy_p - 1))), max(1, r_drop // 2), (255, 255, 255, min(230, int(alpha_d * 1.25))), -1, cv2.LINE_AA)
    overlay = cv2.GaussianBlur(overlay, (3, 3), 0.75)

    ov_a = (overlay[:, :, 3:4].astype(np.float32)) / 255.0
    final_roi = warped * (1.0 - ov_a) + overlay[:, :, :3].astype(np.float32) * ov_a
    frame_bgr[y0:y1, x0:x1] = np.clip(final_roi, 0, 255).astype(np.uint8)


def _build_procedural_anime_sprite_bgra(eye_state: str, mouth_level: int) -> np.ndarray:
    """Pure-Python 2x-supersampled fallback 2D anime head sprite if studio PNG files are ever absent."""
    sz = 512
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse((28, 30, 484, 476), fill=(116, 80, 64, 255), outline=(48, 32, 28, 255), width=8)
    dr.polygon(
        [(84, 198), (98, 344), (164, 438), (256, 492), (348, 438), (414, 344), (428, 198), (256, 118)],
        fill=(252, 224, 208, 255),
        outline=(64, 38, 34, 255),
    )
    for ex in (176, 336):
        if eye_state == "blink":
            dr.arc((ex - 46, 256, ex + 46, 304), start=195, end=345, fill=(58, 32, 28, 255), width=10)
        else:
            dr.ellipse((ex - 44, 242, ex + 44, 314), fill=(252, 252, 255, 255), outline=(48, 30, 28, 255), width=7)
            dr.ellipse((ex - 30, 250, ex + 30, 310), fill=(168, 102, 52, 255))
            dr.ellipse((ex - 15, 265, ex + 15, 295), fill=(46, 26, 22, 255))
            dr.ellipse((ex - 22, 254, ex - 6, 270), fill=(255, 255, 255, 255))
    dr.ellipse((110, 324, 174, 358), fill=(255, 156, 166, 175))
    dr.ellipse((338, 324, 402, 358), fill=(255, 156, 166, 175))
    if mouth_level == 0:
        dr.arc((226, 386, 286, 418), start=15, end=165, fill=(76, 36, 32, 255), width=6)
    else:
        mh = 16 if mouth_level == 1 else 28
        mw = 20 if mouth_level == 1 else 28
        dr.rounded_rectangle((256 - mw, 396, 256 + mw, 396 + mh), radius=10, fill=(224, 112, 116, 255), outline=(72, 34, 30, 255), width=5)
    for bx in range(74, 420, 48):
        dr.polygon([(bx, 88), (bx + 28, 236), (bx + 58, 96)], fill=(116, 80, 64, 255))
    rgba = np.asarray(im.resize((384, 384), Image.Resampling.LANCZOS), dtype=np.uint8)
    return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)


def _get_anime_rig_sprites(character: str = "anime_girl") -> dict[tuple[str, int], np.ndarray]:
    """Load & cache the 6 pixel-locked 2D anime head BGRA states (`open`/`blink` x `m0`/`m1`/`m2`)."""
    char_key = "anime_boy" if character == "anime_boy" else "anime_girl"
    with _ANIME_RIG_LOCK:
        cached = _ANIME_RIG_CACHE.get(char_key)
        if cached is not None:
            return cached
        sprites: dict[tuple[str, int], np.ndarray] = {}
        for eye_st in ("open", "blink"):
            for ml in (0, 1, 2):
                cand = ANIME_RIG_DIR / f"{char_key}_{eye_st}_m{ml}.png"
                if not cand.is_file() and char_key == "anime_boy":
                    cand = ANIME_RIG_DIR / f"anime_boy_open_m{ml}.png"
                if not cand.is_file():
                    cand = ANIME_RIG_DIR / f"anime_girl_{eye_st}_m{ml}.png"
                if cand.is_file():
                    with Image.open(cand) as pim:
                        rgba = np.asarray(pim.convert("RGBA"), dtype=np.uint8)
                        sprites[(eye_st, ml)] = cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)
                else:
                    sprites[(eye_st, ml)] = _build_procedural_anime_sprite_bgra(eye_st, ml)
        _ANIME_RIG_CACHE[char_key] = sprites
        return sprites


def _measure_anime_rig_expression(
    frame_bgr: np.ndarray,
    box: list[float],
    kps: list[list[float]],
    t_sec: float = 0.0,
    track_state: dict[str, Any] | None = None,
) -> tuple[str, int, float]:
    """Measure real-time speaker blink state (`open`/`blink`), lip-sync mouth level (`0..2`), and ambient luma gain."""
    fh, fw = frame_bgr.shape[:2]
    fx, fy, bw, bh = box
    pts = kps if len(kps) >= 5 else _default_landmarks_for_box(fx, fy, bw, bh)
    reye, leye, nose, rmouth, lmouth = pts[0], pts[1], pts[2], pts[3], pts[4]

    # 1) Ambient face lighting adaptation so anime skin blends naturally into shadowed or bright rooms
    fx0 = max(0, int(round(fx + bw * 0.15)))
    fy0 = max(0, int(round(fy + bh * 0.18)))
    fx1 = min(fw, int(round(fx + bw * 0.85)))
    fy1 = min(fh, int(round(fy + bh * 0.85)))
    luma_gain = 0.96
    if fx1 - fx0 >= 8 and fy1 - fy0 >= 8:
        f_sub = frame_bgr[fy0:fy1:2, fx0:fx1:2]
        if f_sub.size > 0:
            face_luma = float(np.percentile(f_sub[:, :, 1], 62))
            luma_gain = max(0.84, min(1.03, 0.80 + 0.22 * (face_luma / 175.0)))

    # 2) Scale-invariant 24x10 canonical eye blink detection
    # Open eye has sharp sclera->iris->sclera horizontal gradient across the 24x10 normalized eye strip (`hg >= 4.3`);
    # closed eyelid crease (`00:08`) is horizontally flat (`mean hg ~ 3.3`).
    erx = max(5, int(round(bw * 0.11)))
    ery = max(3, int(round(bh * 0.05)))
    eye_hgs: list[float] = []
    for ex_f, ey_f in (reye, leye):
        exi, eyi = int(round(ex_f)), int(round(ey_f))
        ex0, ex1 = max(0, exi - erx), min(fw, exi + erx + 1)
        ey0, ey1 = max(0, eyi - ery), min(fh, eyi + ery + 1)
        if (ex1 - ex0) >= 6 and (ey1 - ey0) >= 4:
            ep_g = cv2.cvtColor(frame_bgr[ey0:ey1, ex0:ex1], cv2.COLOR_BGR2GRAY)
            ep24 = cv2.resize(ep_g, (24, 10), interpolation=cv2.INTER_AREA).astype(np.float32)
            eye_hgs.append(float(np.mean(np.abs(np.diff(ep24, axis=1)))))

    real_closed = (len(eye_hgs) >= 2 and (sum(eye_hgs) / len(eye_hgs)) < 4.25 and min(eye_hgs) < 3.65)
    # Natural periodic VTuber micro-blink (0.14s every 3.8s) so character stays lively even on tiny distant faces
    auto_blink = ((t_sec + 1.15) % 3.80) < 0.14 if t_sec > 0.05 else False
    eye_state = "blink" if (real_closed or auto_blink) else "open"

    # 3) Real-time Lip-Sync Mouth Openness (`0=closed`, `1=half-open`, `2=wide speaking`)
    mcx = (rmouth[0] + lmouth[0]) * 0.5
    mcy = (rmouth[1] + lmouth[1]) * 0.5
    m_span = max(10.0, math.hypot(lmouth[0] - rmouth[0], lmouth[1] - rmouth[1]))
    mrx = max(5, int(round(m_span * 0.42)))
    mry = max(4, int(round(max(m_span * 0.30, bh * 0.068))))
    mx0, mx1 = max(0, int(round(mcx)) - mrx), min(fw, int(round(mcx)) + mrx + 1)
    my0, my1 = max(0, int(round(mcy)) - mry), min(fh, int(round(mcy)) + mry + 1)
    mouth_score = 0.0
    if mx1 - mx0 >= 6 and my1 - my0 >= 5:
        mp_bgr = frame_bgr[my0:my1, mx0:mx1]
        mp_hsv = cv2.cvtColor(mp_bgr, cv2.COLOR_BGR2HSV)
        s_ch = mp_hsv[:, :, 1].astype(np.float32)
        v_ch = mp_hsv[:, :, 2].astype(np.float32)
        v_p78 = max(40.0, float(np.percentile(v_ch, 78)))
        teeth_ratio = float(np.mean((v_ch > 142.0) & (s_ch < 76.0)))
        cavity_ratio = float(np.mean(v_ch < (v_p78 * 0.55)))
        v_spread = float(np.percentile(v_ch, 94) - np.percentile(v_ch, 6))
        jaw_ratio = (mcy - nose[1]) / max(1.0, bh)

        motion_boost = 0.0
        if track_state is not None:
            tiny_m = cv2.resize(mp_hsv[:, :, 2], (12, 8), interpolation=cv2.INTER_AREA).astype(np.float32)
            prev_m = track_state.get("prev_mouth_tiny")
            if isinstance(prev_m, np.ndarray) and prev_m.shape == tiny_m.shape:
                motion_boost = min(0.45, float(np.mean(np.abs(tiny_m - prev_m))) / 26.0)
            track_state["prev_mouth_tiny"] = tiny_m

        mouth_score = (
            teeth_ratio * 3.4
            + cavity_ratio * 2.8
            + max(0.0, (v_spread - 54.0) / 72.0)
            + max(0.0, (jaw_ratio - 0.162) * 5.5)
            + motion_boost
        )
        if track_state is not None:
            prev_sc = float(track_state.get("mouth_ema") or mouth_score)
            mouth_score = prev_sc * 0.35 + mouth_score * 0.65
            track_state["mouth_ema"] = mouth_score

    if mouth_score >= 0.66:
        mouth_level = 2
    elif mouth_score >= 0.28:
        mouth_level = 1
    else:
        mouth_level = 0

    return eye_state, mouth_level, luma_gain


def _apply_anime_face_effect(
    frame_bgr: np.ndarray,
    box: list[float],
    kps: list[list[float]],
    *,
    t_sec: float = 0.0,
    track_state: dict[str, Any] | None = None,
    avatar_id: str = "",
) -> None:
    """100% Full-Face Occluding 2D Anime Character Head Rig with live eye-blink & speech lip-sync (`<1ms/frame`)."""
    fx, fy, bw, bh = box
    if bw < 14 or bh < 14:
        return
    pts = kps if len(kps) >= 5 else _default_landmarks_for_box(fx, fy, bw, bh)
    eye_state, mouth_level, luma_gain = _measure_anime_rig_expression(
        frame_bgr,
        box,
        pts,
        t_sec=t_sec,
        track_state=track_state,
    )
    char_key = "anime_boy" if str(avatar_id or "") == "av_anime_boy" else "anime_girl"
    sprites = _get_anime_rig_sprites(char_key)
    sprite_bgra = sprites[(eye_state, mouth_level)] if (eye_state, mouth_level) in sprites else sprites[("open", 0)]

    # Inner anime skin covers 0.62 of sprite width and 0.68 of sprite height -> 1.94*bw / 1.54*bh seals 100% of real face
    head_sz = int(round(max(bw * 1.94, bh * 1.54)))
    cx = int(round(fx + bw * 0.50))
    cy = int(round(fy + bh * 0.36))
    roll_deg = _compute_head_roll_deg(pts)
    _alpha_blit_bgra(
        frame_bgr,
        sprite_bgra,
        cx,
        cy,
        head_sz,
        head_sz,
        angle_deg=roll_deg,
        luma_gain=luma_gain,
    )


def _apply_privacy_face_effect(frame_bgr: np.ndarray, x: int, y: int, bw: int, bh: int, mode: str) -> None:
    """High-security full-head frosted blur (`soft`) or chunky privacy mosaic (`pixel`) destroying 100% of facial identity."""
    fh, fw = frame_bgr.shape[:2]
    pad_x = int(round(bw * 0.26))
    pad_top = int(round(bh * 0.32))
    pad_bot = int(round(bh * 0.24))
    x0 = max(0, x - pad_x)
    y0 = max(0, y - pad_top)
    x1 = min(fw, x + bw + pad_x)
    y1 = min(fh, y + bh + pad_bot)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return

    roi = frame_bgr[y0:y1, x0:x1]
    rh, rw = roi.shape[:2]
    if mode == "pixel":
        grid_w = 7
        grid_h = max(7, min(12, int(round(7.0 * rh / max(1.0, float(rw))))))
        tiny = cv2.resize(roi, (grid_w, grid_h), interpolation=cv2.INTER_AREA)
        effect = cv2.resize(tiny, (rw, rh), interpolation=cv2.INTER_NEAREST)
    else:
        # Heavy frosted-glass privacy occlusion via pyramid downscale (effective sigma ~48px at 1080p, 30x faster!)
        sw = max(8, min(13, rw // 24))
        sh = max(10, min(16, rh // 24))
        tiny = cv2.resize(roi, (sw, sh), interpolation=cv2.INTER_AREA)
        tiny = cv2.GaussianBlur(tiny, (5, 5), 1.4)
        effect = cv2.resize(tiny, (rw, rh), interpolation=cv2.INTER_CUBIC)

    # Solid 100%-opaque privacy core across entire face (`dist <= 0.84`) + smooth feathered outer halo
    yy, xx = np.ogrid[:rh, :rw]
    nx = (xx - rw * 0.5) / max(1.0, rw * 0.49)
    ny = (yy - rh * 0.5) / max(1.0, rh * 0.49)
    dist = np.sqrt(nx * nx + ny * ny)
    alpha_u16 = np.clip(((1.02 - dist) / 0.18) * 255.0, 0.0, 255.0).astype(np.uint16)[:, :, None]
    frame_bgr[y0:y1, x0:x1] = (
        (effect.astype(np.uint16) * alpha_u16 + roi.astype(np.uint16) * (255 - alpha_u16) + 127) // 255
    ).astype(np.uint8)


def resolve_avatar_sticker_path(avatar_id: str = "") -> str:
    catalog = ensure_builtin_stickers()["avatars"]
    if avatar_id:
        for item in catalog:
            if item["id"] == avatar_id and Path(item["path"]).is_file():
                return item["path"]
    return catalog[0]["path"] if catalog else ""


def _stop_failed_encoder(proc: Any) -> None:
    """Terminate a failed FFmpeg encoder and release its pipes so the CPU retry can overwrite the same output file on Windows."""
    for pipe_name in ("stdin", "stderr"):
        pipe_obj = getattr(proc, pipe_name, None)
        if pipe_obj is not None:
            try:
                pipe_obj.close()
            except Exception:
                pass
            try:
                setattr(proc, pipe_name, None)
            except Exception:
                pass
    try:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5.0)
    except Exception:
        pass


def render_video_with_stickers_and_face_shield(
    input_video: str | Path,
    output_video: str | Path,
    *,
    ambient_enabled: bool = False,
    ambient_frequency: str = "advanced",
    ambient_count: int = 3,
    ambient_pick_mode: str = "smart",
    ambient_place_mode: str = "smart",
    ambient_selected_ids: list[str] | None = None,
    ambient_scale_ratio: float = 0.22,
    face_shield_enabled: bool = False,
    face_shield_style: str = "avatar",  # "big_head" | "crying" | "anime" | "avatar" | "soft" | "pixel"
    face_avatar_id: str = "av_shorthair_cat",
    face_shield_coverage: str = "full",  # "full" | "first_3s" | "first_quarter" | "first_third" | "first_half"
    face_scale: float = 1.86,
    preserve_first_frame: bool = False,
    seed: int = 0,
    maxrate_kbps: int = 0,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    _allow_gpu: bool = True,
) -> dict[str, Any]:
    """Apply smart-corner ambient stickers and/or local face-tracking occlusion onto `input_video` -> `output_video`."""
    if (cancel_event is not None and cancel_event.is_set()) or (is_cancelled is not None and is_cancelled()):
        raise RuntimeError("任务已由用户手动取消")
    src = Path(input_video).resolve()
    dst = Path(output_video).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    meta = probe_media(src)
    width = max(2, (int(meta.get("width") or 1080) // 2) * 2)
    height = max(2, (int(meta.get("height") or 1920) // 2) * 2)
    fps = max(12.0, min(60.0, float(meta.get("fps") or 30.0)))
    duration = max(0.5, float(meta.get("duration") or 5.0))
    has_audio = bool(meta.get("has_audio"))
    audio_codec = str(meta.get("audio_codec") or "").strip().lower()
    can_copy_audio = (
        audio_codec in {"aac", "mp3"}
        and src.suffix.lower() in {".mp4", ".mov", ".m4v"}
        and dst.suffix.lower() in {".mp4", ".mov", ".m4v"}
    )
    safe_audio_codec_flags = ["-c:a", "copy"] if can_copy_audio else ["-c:a", "aac", "-b:a", "160k"]

    planned_stickers: list[dict[str, Any]] = []
    if ambient_enabled:
        if progress_cb:
            progress_cb(10, "正在采样画面亮度与肤色，规划智能避脸贴纸角落...")
        planned_stickers = plan_smart_ambient_stickers(
            src,
            duration_sec=duration,
            width=width,
            height=height,
            frequency=ambient_frequency,
            max_stickers=ambient_count,
            pick_mode=ambient_pick_mode,
            place_mode=ambient_place_mode,
            selected_ids=ambient_selected_ids,
            scale_ratio=ambient_scale_ratio,
            seed=seed,
        )

    if not planned_stickers and not face_shield_enabled:
        if src != dst:
            shutil.copy2(src, dst)
        return {"ok": True, "stickers_applied": 0, "face_frames_shielded": 0, "planned_stickers": []}

    ffmpeg_bin = find_ffmpeg()

    # Build deterministic irregular keyframe & prime GOP flags so sticker/face-shield re-encode keeps keyframe diversity
    st_rng = random.Random(int(seed or 0) ^ 0x5A3C9E17)
    st_gop = st_rng.choice((53, 59, 61, 67, 71, 73))
    st_kfs: list[str] = []
    if float(duration or 0.0) >= 1.05:
        t_kf = st_rng.uniform(0.38, min(0.84, float(duration) * 0.42))
        lim_kf = float(duration) - 0.16
        step_scale = max(1.0, (float(duration) / 0.95) / 160.0)
        while t_kf < lim_kf and len(st_kfs) < 160:
            st_kfs.append(f"{t_kf:.3f}")
            t_kf += st_rng.uniform(0.62 * step_scale, 1.32 * step_scale)
    st_enc_base = list(video_encode_args(prefer_gpu=bool(_allow_gpu), executable=ffmpeg_bin))
    using_hw_enc = any(hw in st_enc_base for hw in ("h264_nvenc", "h264_qsv", "h264_amf"))
    if "h264_nvenc" in st_enc_base:
        # Use p2 on NVENC for >350fps streaming encode with identical VBR CQ quality
        st_enc_base = ["p2" if x in ("p4", "p5") else x for x in st_enc_base]
        if "-forced-idr" not in st_enc_base:
            st_enc_base.extend(["-forced-idr", "1"])
    elif "h264_qsv" in st_enc_base and "-forced_idr" not in st_enc_base:
        st_enc_base.extend(["-forced_idr", "1"])
    elif "libx264" in st_enc_base:
        st_enc_base = ["superfast" if x == "veryfast" else x for x in st_enc_base]
    cpu_fallback_base: list[str] = ["-c:v", "libx264", "-preset", "superfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    if int(maxrate_kbps or 0) >= 600:
        mk = int(maxrate_kbps)
        st_enc_base.extend(["-maxrate", f"{mk}k", "-bufsize", f"{mk * 2}k"])
        cpu_fallback_base.extend(["-maxrate", f"{mk}k", "-bufsize", f"{mk * 2}k"])
    st_kf_flags: list[str] = ["-g", str(st_gop)]
    if st_kfs:
        st_kf_flags.extend(["-force_key_frames", ",".join(st_kfs)])

    # Fast FFmpeg-only overlay path when ONLY ambient stickers are enabled (no per-frame CV face tracking needed)
    if not face_shield_enabled and planned_stickers:
        inputs: list[str] = ["-y", "-i", str(src)]
        filter_parts: list[str] = []
        last_v = "0:V:0"
        for idx, st in enumerate(planned_stickers, start=1):
            inputs.extend(["-i", str(st["path"])])
            st_lbl = f"st{idx}"
            out_lbl = f"v{idx}"
            filter_parts.append(f"[{idx}:v]scale={st['w']}:{st['h']}:flags=lanczos,format=rgba[{st_lbl}]")
            filter_parts.append(
                f"[{last_v}][{st_lbl}]overlay=x={st['x']}:y={st['y']}:"
                f"enable='between(t,{st['start']:.3f},{st['end']:.3f})':format=auto[{out_lbl}]"
            )
            last_v = out_lbl

        filter_parts.append(f"[{last_v}]format=yuv420p[vout]")
        base_cmd: list[str | Path] = [
            *inputs,
            "-filter_complex", ";".join(filter_parts),
            "-map", "[vout]",
        ]
        if has_audio:
            base_cmd.extend(["-map", "0:a:0", *safe_audio_codec_flags])
        else:
            base_cmd.append("-an")
        enc_choices = [st_enc_base, cpu_fallback_base] if using_hw_enc else [st_enc_base]
        last_amb_exc: Exception | None = None
        for cur_enc in enc_choices:
            try:
                run_ffmpeg([*base_cmd, *cur_enc, *st_kf_flags, *SDR_COLOR_TAGS, "-movflags", "+faststart", str(dst)], timeout=600.0, executable=ffmpeg_bin)
                last_amb_exc = None
                break
            except Exception as amb_exc:
                last_amb_exc = amb_exc
        if last_amb_exc is not None:
            raise last_amb_exc
        return {
            "ok": True,
            "stickers_applied": len(planned_stickers),
            "face_frames_shielded": 0,
            "planned_stickers": planned_stickers,
        }

    # Streaming OpenCV + FFmpeg zero-copy rawvideo pipe with direct single-pass audio mux
    clean_style = str(face_shield_style or "avatar").strip().lower()
    avatar_bgra: np.ndarray | None = None
    if clean_style == "avatar":
        av_path = resolve_avatar_sticker_path(face_avatar_id)
        if av_path and Path(av_path).is_file():
            with Image.open(av_path) as av_im:
                rgba = np.asarray(av_im.convert("RGBA"), dtype=np.uint8)
                avatar_bgra = cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)
    elif clean_style == "anime":
        _get_anime_rig_sprites("anime_boy" if str(face_avatar_id or "") == "av_anime_boy" else "anime_girl")

    preloaded_ambient: list[dict[str, Any]] = []
    for st in planned_stickers:
        try:
            with Image.open(st["path"]) as sim:
                s_rgba = np.asarray(sim.convert("RGBA"), dtype=np.uint8)
                s_bgra = cv2.cvtColor(s_rgba, cv2.COLOR_RGBA2BGRA)
                preloaded_ambient.append({**st, "bgra": s_bgra})
        except Exception:
            continue

    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise RuntimeError(f"无法解码源视频进行人脸检测：{src.name}")

    # Direct single-pass audio mux when src != dst (eliminates intermediate silent_mp4 disk write + 3rd FFmpeg mux pass!)
    in_place = (src == dst)
    with tempfile.TemporaryDirectory(
        prefix=".gs_faceshield_",
        dir=str(dst.parent),
        ignore_cleanup_errors=True,
    ) as tmp_dir:
        mux_out = (Path(tmp_dir) / f"shielded_mux{dst.suffix or '.mp4'}") if in_place else dst
        audio_codec_flags = safe_audio_codec_flags
        enc_cmd: list[str] = [
            str(ffmpeg_bin),
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-thread_queue_size", "64",
            "-f", "rawvideo",
            "-pix_fmt", "bgr24",
            "-s", f"{width}x{height}",
            "-r", f"{fps:.3f}",
            "-i", "pipe:0",
        ]
        if has_audio:
            enc_cmd.extend([
                "-i", str(src),
                "-map", "0:v:0",
                "-map", "1:a:0?",
                *st_enc_base,
                *st_kf_flags,
                *SDR_COLOR_TAGS,
                *audio_codec_flags,
                "-shortest",
                "-movflags", "+faststart",
                str(mux_out),
            ])
        else:
            enc_cmd.extend([
                "-an",
                *st_enc_base,
                *st_kf_flags,
                *SDR_COLOR_TAGS,
                "-movflags", "+faststart",
                str(mux_out),
            ])

        enc_proc = subprocess.Popen(
            enc_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=CREATE_NO_WINDOW,
        )

        # Drain FFmpeg stderr continuously on a daemon thread so pipe buffer never fills & deadlocks long 10m+ videos
        stderr_tail: list[bytes] = []
        stderr_bytes_kept = 0

        def _drain_enc_stderr() -> None:
            nonlocal stderr_bytes_kept
            pipe_err = enc_proc.stderr
            if pipe_err is None:
                return
            try:
                while True:
                    chunk_e = pipe_err.read(4096)
                    if not chunk_e:
                        break
                    stderr_tail.append(chunk_e)
                    stderr_bytes_kept += len(chunk_e)
                    while stderr_bytes_kept > 32768 and len(stderr_tail) > 1:
                        dropped = stderr_tail.pop(0)
                        stderr_bytes_kept -= len(dropped)
            except Exception:
                pass

        stderr_thread = threading.Thread(target=_drain_enc_stderr, daemon=True, name="gs-faceshield-stderr")
        stderr_thread.start()

        # Native YuNet 320px long-side inference (~2.2ms) + 3-frame velocity-extrapolated zero-lag tracking
        det_scale = min(1.0, 320.0 / max(width, height, 1))
        det_w = max(64, int(round(width * det_scale)))
        det_h = max(64, int(round(height * det_scale)))
        inv_scale = 1.0 / det_scale
        detect_stride = 3
        hold_limit = max(6, int(round(fps * 0.45)))

        cov_key = str(face_shield_coverage or "full").strip().lower()
        if cov_key == "first_3s":
            shield_end_sec = min(duration, 3.0)
        elif cov_key == "first_quarter":
            shield_end_sec = duration * 0.25
        elif cov_key == "first_third":
            shield_end_sec = duration / 3.0
        elif cov_key == "first_half":
            shield_end_sec = duration * 0.50
        else:
            shield_end_sec = duration + 5.0

        active_tracks: list[dict[str, Any]] = []
        frame_idx = 0
        shielded_frames = 0
        est_total = max(1, int(round(duration * fps)))
        t_loop0 = time.perf_counter()

        try:
            while True:
                if (cancel_event is not None and cancel_event.is_set()) or (is_cancelled is not None and is_cancelled()):
                    if cancel_event is not None:
                        cancel_event.set()
                    enc_proc.kill()
                    raise RuntimeError("任务已由用户手动取消")
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_LINEAR)

                t_sec = frame_idx / fps
                in_shield_window = (t_sec <= shield_end_sec) and not (preserve_first_frame and frame_idx == 0)

                if in_shield_window:
                    is_det_frame = (frame_idx % detect_stride == 0) or (preserve_first_frame and frame_idx == 1)
                    if is_det_frame:
                        small = cv2.resize(frame, (det_w, det_h), interpolation=cv2.INTER_AREA)
                        dets_small = _detect_faces_and_landmarks(small)
                        dets_full = [
                            {
                                "box": [
                                    d["box"][0] * inv_scale,
                                    d["box"][1] * inv_scale,
                                    d["box"][2] * inv_scale,
                                    d["box"][3] * inv_scale,
                                ],
                                "kps": [[pt[0] * inv_scale, pt[1] * inv_scale] for pt in d["kps"]],
                            }
                            for d in dets_small
                        ]
                        used_det: set[int] = set()
                        next_tracks: list[dict[str, Any]] = []
                        for tr in active_tracks:
                            bx, by, bw, bh = tr["box"]
                            tcx, tcy = bx + bw * 0.5, by + bh * 0.5
                            best_j = -1
                            best_dist = 1e9
                            for j, df in enumerate(dets_full):
                                if j in used_det:
                                    continue
                                dx, dy, dw, dh = df["box"]
                                dist = math.hypot((dx + dw * 0.5) - tcx, (dy + dh * 0.5) - tcy)
                                if dist < max(bw, dw) * 1.25 and dist < best_dist:
                                    best_dist = dist
                                    best_j = j
                            if best_j >= 0:
                                used_det.add(best_j)
                                dx, dy, dw, dh = dets_full[best_j]["box"]
                                dkps = dets_full[best_j]["kps"]
                                prev_det = tr.get("last_det_box") or [bx, by, bw, bh]
                                dt_frames = float(max(1, frame_idx - int(tr.get("last_det_f", frame_idx - detect_stride))))
                                tr["vel_box"] = [
                                    ((dx - prev_det[0]) / dt_frames) * 0.55,
                                    ((dy - prev_det[1]) / dt_frames) * 0.55,
                                    ((dw - prev_det[2]) / dt_frames) * 0.35,
                                    ((dh - prev_det[3]) / dt_frames) * 0.35,
                                ]
                                # Adaptive EMA: responsive (0.88) during fast head nods, silky smooth (0.72) when steady
                                motion_ratio = best_dist / max(16.0, bw)
                                alpha_ema = min(0.92, 0.72 + motion_ratio * 0.45)
                                tr["box"] = [
                                    bx * (1 - alpha_ema) + dx * alpha_ema,
                                    by * (1 - alpha_ema) + dy * alpha_ema,
                                    bw * (1 - alpha_ema) + dw * alpha_ema,
                                    bh * (1 - alpha_ema) + dh * alpha_ema,
                                ]
                                old_kps = tr.get("kps") or dkps
                                prev_det_kps = tr.get("last_det_kps") or old_kps
                                n_kp = min(len(old_kps), len(dkps))
                                tr["vel_kps"] = [
                                    [
                                        ((dkps[ki][0] - prev_det_kps[ki][0]) / dt_frames) * 0.55,
                                        ((dkps[ki][1] - prev_det_kps[ki][1]) / dt_frames) * 0.55,
                                    ]
                                    for ki in range(n_kp)
                                ]
                                tr["kps"] = [
                                    [
                                        old_kps[ki][0] * (1 - alpha_ema) + dkps[ki][0] * alpha_ema,
                                        old_kps[ki][1] * (1 - alpha_ema) + dkps[ki][1] * alpha_ema,
                                    ]
                                    for ki in range(n_kp)
                                ]
                                tr["last_det_box"] = [dx, dy, dw, dh]
                                tr["last_det_kps"] = [list(pt) for pt in dkps]
                                tr["last_det_f"] = frame_idx
                                tr["miss"] = 0
                                next_tracks.append(tr)
                            elif tr["miss"] + detect_stride <= hold_limit:
                                tr["miss"] += detect_stride
                                tr["vel_box"] = [v * 0.4 for v in (tr.get("vel_box") or [0.0, 0.0, 0.0, 0.0])]
                                tr["vel_kps"] = [[vk[0] * 0.4, vk[1] * 0.4] for vk in (tr.get("vel_kps") or [])]
                                next_tracks.append(tr)

                        for j, df in enumerate(dets_full):
                            if j not in used_det:
                                next_tracks.append({
                                    "box": list(df["box"]),
                                    "kps": [list(pt) for pt in df["kps"]],
                                    "last_det_box": list(df["box"]),
                                    "last_det_kps": [list(pt) for pt in df["kps"]],
                                    "last_det_f": frame_idx,
                                    "vel_box": [0.0, 0.0, 0.0, 0.0],
                                    "vel_kps": [[0.0, 0.0] for _ in df["kps"]],
                                    "miss": 0,
                                })
                        active_tracks = next_tracks[:4]
                    else:
                        # Linear velocity extrapolation on non-detection frames -> zero head-nod lag!
                        # Decay velocity smoothly when face is temporarily turned away (`miss > 0`) so mask never drifts.
                        for tr in active_tracks:
                            is_missing = int(tr.get("miss") or 0) > 0
                            vb = tr.get("vel_box")
                            if vb:
                                if is_missing:
                                    vb = [v * 0.60 for v in vb]
                                    tr["vel_box"] = vb
                                tr["box"] = [
                                    tr["box"][0] + vb[0],
                                    tr["box"][1] + vb[1],
                                    max(14.0, tr["box"][2] + vb[2]),
                                    max(14.0, tr["box"][3] + vb[3]),
                                ]
                            vk = tr.get("vel_kps")
                            if vk and tr.get("kps"):
                                if is_missing:
                                    vk = [[p[0] * 0.60, p[1] * 0.60] for p in vk]
                                    tr["vel_kps"] = vk
                                tr["kps"] = [
                                    [tr["kps"][ki][0] + vk[ki][0], tr["kps"][ki][1] + vk[ki][1]]
                                    for ki in range(min(len(tr["kps"]), len(vk)))
                                ]

                    if active_tracks:
                        shielded_frames += 1
                        # Render smaller background faces first so foreground primary host always sits cleanly on top
                        ordered_tracks = (
                            sorted(active_tracks, key=lambda t: float(t["box"][2]) * float(t["box"][3]))
                            if len(active_tracks) > 1
                            else active_tracks
                        )
                        for tr in ordered_tracks:
                            tbox = tr["box"]
                            fx, fy, fw_box, fh_box = tbox
                            tkps = tr.get("kps") or _default_landmarks_for_box(fx, fy, fw_box, fh_box)
                            if clean_style == "big_head":
                                _apply_big_head_effect(frame, tbox, tkps)
                            elif clean_style == "crying":
                                _apply_crying_face_effect(frame, tbox, tkps, t_sec)
                            elif clean_style == "anime":
                                _apply_anime_face_effect(
                                    frame,
                                    tbox,
                                    tkps,
                                    t_sec=t_sec,
                                    track_state=tr,
                                    avatar_id=face_avatar_id,
                                )
                            elif clean_style == "avatar" and avatar_bgra is not None:
                                cx = int(round(fx + fw_box * 0.50))
                                is_anime_av = str(face_avatar_id or "") in ("av_anime_girl", "av_anime_boy")
                                cy = int(round(fy + fh_box * (0.36 if is_anime_av else 0.44)))
                                eff_sc = max(float(face_scale), 1.54)
                                av_sz = int(round(max(fw_box * eff_sc, fh_box * (1.52 if is_anime_av else 1.46))))
                                roll_d = _compute_head_roll_deg(tkps)
                                _alpha_blit_bgra(frame, avatar_bgra, cx, cy, av_sz, av_sz, angle_deg=roll_d)
                            else:
                                _apply_privacy_face_effect(
                                    frame,
                                    int(round(fx)),
                                    int(round(fy)),
                                    int(round(fw_box)),
                                    int(round(fh_box)),
                                    mode="pixel" if clean_style == "pixel" else "soft",
                                )
                elif active_tracks:
                    active_tracks = []

                for st in preloaded_ambient:
                    if st["start"] <= t_sec <= st["end"]:
                        _alpha_blit_bgra(
                            frame,
                            st["bgra"],
                            int(st["x"] + st["w"] // 2),
                            int(st["y"] + st["h"] // 2),
                            int(st["w"]),
                            int(st["h"]),
                        )

                if enc_proc.stdin is not None:
                    buf = frame if frame.flags["C_CONTIGUOUS"] else np.ascontiguousarray(frame)
                    try:
                        enc_proc.stdin.write(memoryview(buf))
                    except (BrokenPipeError, OSError) as pipe_exc:
                        stderr_thread.join(timeout=2.0)
                        err_msg = b"".join(stderr_tail).decode("utf-8", errors="replace")[-320:]
                        if _allow_gpu and using_hw_enc:
                            cap.release()
                            _stop_failed_encoder(enc_proc)
                            return render_video_with_stickers_and_face_shield(
                                input_video,
                                output_video,
                                ambient_enabled=ambient_enabled,
                                ambient_frequency=ambient_frequency,
                                ambient_count=ambient_count,
                                ambient_pick_mode=ambient_pick_mode,
                                ambient_place_mode=ambient_place_mode,
                                ambient_selected_ids=ambient_selected_ids,
                                ambient_scale_ratio=ambient_scale_ratio,
                                face_shield_enabled=face_shield_enabled,
                                face_shield_style=face_shield_style,
                                face_avatar_id=face_avatar_id,
                                face_scale=face_scale,
                                face_shield_coverage=face_shield_coverage,
                                preserve_first_frame=preserve_first_frame,
                                seed=seed,
                                maxrate_kbps=maxrate_kbps,
                                progress_cb=progress_cb,
                                cancel_event=cancel_event,
                                is_cancelled=is_cancelled,
                                _allow_gpu=False,
                            )
                        raise RuntimeError(f"人脸遮挡视频编码流提前中断: {err_msg or pipe_exc}") from pipe_exc
                frame_idx += 1
                if progress_cb and (frame_idx % 24 == 0 or frame_idx == est_total):
                    pct = min(98, 12 + int(round((frame_idx / est_total) * 84)))
                    el = max(0.01, time.perf_counter() - t_loop0)
                    cur_fps = frame_idx / el
                    try:
                        progress_cb(
                            pct,
                            f"正在执行 YuNet 人脸追踪遮挡渲染 ({frame_idx}/{est_total} 帧 · {cur_fps:.0f}fps · 已遮挡 {shielded_frames} 帧)...",
                        )
                    except Exception as cb_exc:
                        if "手动取消" in str(cb_exc) or isinstance(cb_exc, InterruptedError):
                            if cancel_event is not None:
                                cancel_event.set()
                            enc_proc.kill()
                            raise RuntimeError("任务已由用户手动取消") from cb_exc

            if enc_proc.stdin is not None:
                try:
                    enc_proc.stdin.close()
                except Exception:
                    pass
                enc_proc.stdin = None
            wait_sec = max(120.0, float(duration) * 0.55)
            rc = enc_proc.wait(timeout=wait_sec)
            stderr_thread.join(timeout=3.0)
            stderr_txt = b"".join(stderr_tail).decode("utf-8", errors="replace")
            if enc_proc.stderr is not None:
                try:
                    enc_proc.stderr.close()
                except Exception:
                    pass
                enc_proc.stderr = None
            if (cancel_event is not None and cancel_event.is_set()) or (is_cancelled is not None and is_cancelled()):
                raise RuntimeError("任务已由用户手动取消")
            if rc != 0 or not mux_out.is_file():
                if _allow_gpu and using_hw_enc:
                    cap.release()
                    _stop_failed_encoder(enc_proc)
                    return render_video_with_stickers_and_face_shield(
                        input_video,
                        output_video,
                        ambient_enabled=ambient_enabled,
                        ambient_frequency=ambient_frequency,
                        ambient_count=ambient_count,
                        ambient_pick_mode=ambient_pick_mode,
                        ambient_place_mode=ambient_place_mode,
                        ambient_selected_ids=ambient_selected_ids,
                        ambient_scale_ratio=ambient_scale_ratio,
                        face_shield_enabled=face_shield_enabled,
                        face_shield_style=face_shield_style,
                        face_avatar_id=face_avatar_id,
                        face_scale=face_scale,
                        face_shield_coverage=face_shield_coverage,
                        preserve_first_frame=preserve_first_frame,
                        seed=seed,
                        maxrate_kbps=maxrate_kbps,
                        progress_cb=progress_cb,
                        cancel_event=cancel_event,
                        is_cancelled=is_cancelled,
                        _allow_gpu=False,
                    )
                raise RuntimeError(f"人脸遮挡视频编码失败 (rc={rc}): {stderr_txt[-300:]}")
        finally:
            cap.release()
            if enc_proc.stdin is not None:
                try:
                    enc_proc.stdin.close()
                except Exception:
                    pass
            if enc_proc.stderr is not None:
                try:
                    enc_proc.stderr.close()
                except Exception:
                    pass
            if enc_proc.poll() is None:
                try:
                    enc_proc.kill()
                except Exception:
                    pass
            try:
                enc_proc.wait(timeout=5.0)
            except Exception:
                pass

        if in_place and mux_out.is_file():
            shutil.move(str(mux_out), str(dst))

    return {
        "ok": True,
        "stickers_applied": len(planned_stickers),
        "face_frames_shielded": shielded_frames,
        "total_frames": frame_idx,
        "planned_stickers": planned_stickers,
    }
