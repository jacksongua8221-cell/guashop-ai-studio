"""4-Layer High-Converting E-Commerce Sound Design & Auto-SFX Engine (`sfx_engine.py`).

Implements Douyin / Qianchuan conversion sound psychology:
  - Layer 1 (0-4s Pain Interrupt & Atmosphere): `hook_boom_whoosh` at 0.0s + ambient pain bed (e.g., `cold_wind_chill`) while BGM stays silent!
  - Layer 2 (Product Reveal & ASMR Tactile Foley): `savior_whoosh_chime` at pain->solution pivot + semantic physical Foley
    (`velcro_zip`, `tech_beep_triple`, `tech_beep_single`, `warm_power_hum`, `grip_thud`, `water_splash_shake`, `phone_tap_pop`, `scan_pay_ding`, `fabric_rub`).
  - Layer 3 (Visual & Keyword Rhythm Accents): rate-limited `keyword_pop` on key highlighted numbers/selling words + scene transition whooshes.
  - Layer 4 (Two-Stage Groove BGM & CTA Cash Closer): upbeat groove BGM drops in right at `pain_pivot_sec` + `cta_cash_chime` on bottom-left cart arrow!
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import wave
from typing import Any

import numpy as np

from .config import ASSETS

SR = 44100
SFX_DIR = ASSETS / "sfx"
MUSIC_DIR = ASSETS / "music"

PAIN_KEYWORDS = (
    "最怕", "冻", "冷", "冰凉", "硬邦邦", "僵", "疼", "痛", "烦", "难受",
    "踩坑", "不好骑", "不好用", "掉链子", "湿透", "刺骨", "寒风", "发愁",
)

SOLUTION_PIVOT_KEYWORDS = (
    "得亏", "幸好", "还好", "直到", "换了", "安利", "推荐", "入手", "这款",
    "这副", "救星", "一戴上", "用了它", "升级", "神器",
)

# Ordered semantic ASMR / Foley matchers: (sfx_name, gain, offset_sec, cooldown_sec, regex_pattern)
SEMANTIC_FOLEY_RULES: tuple[tuple[str, float, float, float, re.Pattern[str]], ...] = (
    ("velcro_zip", 0.68, 0.05, 4.5, re.compile(r"(一戴上|戴上|拉紧|魔术贴|腕带|穿戴|贴合手腕)")),
    ("tech_beep_triple", 0.68, 0.06, 4.5, re.compile(r"(40度.*50度|三档|换挡|切换档位|高中低)")),
    ("water_splash_shake", 0.72, 0.06, 4.5, re.compile(r"(防水|防泼水|雨雪|不湿手|水珠|泼水)")),
    ("scan_pay_ding", 0.70, 0.14, 4.5, re.compile(r"(扫码|付钱|买菜扫码|支付|收款)")),
    ("phone_tap_pop", 0.66, 0.08, 4.5, re.compile(r"(用手机|接电话|回消息|触屏|打字|滑屏)")),
    ("tech_beep_single", 0.64, 0.08, 4.0, re.compile(r"(长按开机|数显|亮屏|开关)")),
    ("grip_thud", 0.64, 0.08, 4.5, re.compile(r"(防滑|点胶|握车把|握把|抓握)")),
)


def _env_ad(n: int, attack_s: float, decay_rate: float) -> np.ndarray:
    t = np.arange(n, dtype=np.float64) / SR
    att = np.clip(t / max(0.001, attack_s), 0.0, 1.0)
    dec = np.exp(-t * decay_rate)
    return att * dec


def _one_pole_lp(sig: np.ndarray, cutoff_hz: float) -> np.ndarray:
    rc = 1.0 / (2.0 * math.pi * max(20.0, cutoff_hz))
    dt = 1.0 / SR
    alpha = dt / (rc + dt)
    out = np.empty_like(sig, dtype=np.float64)
    acc = 0.0
    for i in range(len(sig)):
        acc += alpha * (float(sig[i]) - acc)
        out[i] = acc
    return out


def _bandpass_fft(sig: np.ndarray, f_low: float, f_high: float) -> np.ndarray:
    n = len(sig)
    spec = np.fft.rfft(sig)
    freqs = np.fft.rfftfreq(n, d=1.0 / SR)
    mask = np.zeros_like(freqs)
    bw_taper = max(30.0, (f_high - f_low) * 0.18)
    in_band = (freqs >= f_low) & (freqs <= f_high)
    mask[in_band] = 1.0
    low_taper = (freqs >= max(0.0, f_low - bw_taper)) & (freqs < f_low)
    if np.any(low_taper):
        mask[low_taper] = 0.5 * (1.0 - np.cos(math.pi * (freqs[low_taper] - (f_low - bw_taper)) / bw_taper))
    hi_taper = (freqs > f_high) & (freqs <= f_high + bw_taper)
    if np.any(hi_taper):
        mask[hi_taper] = 0.5 * (1.0 + np.cos(math.pi * (freqs[hi_taper] - f_high) / bw_taper))
    return np.fft.irfft(spec * mask, n=n)


def _stereo_widen(mono: np.ndarray, delay_ms: float = 7.5, pan: float = 0.0) -> np.ndarray:
    d_samp = max(1, int(round(delay_ms * 0.001 * SR)))
    left = mono.copy()
    right = np.concatenate([np.zeros(d_samp, dtype=np.float64), mono[:-d_samp]]) if d_samp < len(mono) else mono.copy()
    g_l = math.cos((pan + 1.0) * math.pi * 0.25) * 1.35
    g_r = math.sin((pan + 1.0) * math.pi * 0.25) * 1.35
    st = np.stack([left * g_l, right * g_r], axis=0)
    peak = float(np.max(np.abs(st))) or 1.0
    if peak > 0.92:
        st = st * (0.92 / peak)
    return st


def _write_stereo_wav(path: Path, stereo: np.ndarray, peak_target: float = 0.86) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = float(np.max(np.abs(stereo))) or 1.0
    norm = np.clip(stereo * (peak_target / peak), -0.98, 0.98)
    pcm = (norm.T * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return path


def ensure_sfx_assets() -> dict[str, Path]:
    """Deterministically generate all 13 physical-modeled stereo e-commerce SFX `.wav` files if missing."""
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    expected = (
        "hook_boom_whoosh",
        "cold_wind_chill",
        "savior_whoosh_chime",
        "velcro_zip",
        "tech_beep_single",
        "tech_beep_triple",
        "warm_power_hum",
        "water_splash_shake",
        "phone_tap_pop",
        "scan_pay_ding",
        "grip_thud",
        "fabric_rub",
        "keyword_pop",
        "cta_cash_chime",
    )
    existing = {k: SFX_DIR / f"{k}.wav" for k in expected}
    if all(p.is_file() and p.stat().st_size > 1024 for p in existing.values()):
        return existing

    rng = np.random.default_rng(20261207)

    # 1. hook_boom_whoosh (0.58s): Deep sub-bass pitch drop + crisp air rush
    n = int(0.58 * SR)
    t = np.arange(n) / SR
    f_inst = 36.0 + 92.0 * np.exp(-t * 14.0)
    phase = 2.0 * math.pi * np.cumsum(f_inst) / SR
    sub = np.sin(phase) * _env_ad(n, 0.006, 5.8) + 0.35 * np.sin(2.0 * phase) * _env_ad(n, 0.004, 9.5)
    whoosh_noise = _bandpass_fft(rng.standard_normal(n), 380.0, 3400.0) * np.exp(-((t - 0.11) ** 2) / (2 * 0.065 ** 2))
    _write_stereo_wav(existing["hook_boom_whoosh"], _stereo_widen(sub * 0.82 + whoosh_noise * 0.45, 5.0), 0.88)

    # 2. cold_wind_chill (4.2s): Winter howling wind bed (resonant dual-band gust + crisp air)
    n = int(4.20 * SR)
    t = np.arange(n) / SR
    raw_n1 = rng.standard_normal(n)
    raw_n2 = rng.standard_normal(n)
    gust_env = (0.45 + 0.55 * np.sin(2 * math.pi * 0.42 * t + 0.3) ** 2) * np.sin(math.pi * np.clip(t / 4.20, 0, 1)) ** 0.65
    wind_low = _bandpass_fft(raw_n1, 220.0, 780.0) * gust_env
    wind_whistle = _bandpass_fft(raw_n2, 1050.0, 2350.0) * (0.28 * gust_env * (0.5 + 0.5 * np.sin(2 * math.pi * 0.85 * t)))
    st_wind = np.stack([wind_low + wind_whistle, np.roll(wind_low, 320) * 0.95 + np.roll(wind_whistle, -260) * 1.05], axis=0)
    _write_stereo_wav(existing["cold_wind_chill"], st_wind, 0.68)

    # 3. savior_whoosh_chime (0.72s): Fast stereo pan whoosh + warm shimmering major-9th bell chord
    n = int(0.72 * SR)
    t = np.arange(n) / SR
    wh = _bandpass_fft(rng.standard_normal(n), 500.0, 5200.0) * np.exp(-((t - 0.13) ** 2) / (2 * 0.055 ** 2))
    pan_l = np.clip(1.0 - t / 0.28, 0.2, 1.0)
    pan_r = np.clip(t / 0.28, 0.2, 1.0)
    chime_t = np.maximum(0.0, t - 0.11)
    chime_gate = (t >= 0.11).astype(np.float64) * np.exp(-chime_t * 5.2) * np.clip(chime_t / 0.008, 0.0, 1.0)
    notes = (1046.5, 1318.5, 1568.0, 2349.3)  # C6, E6, G6, D7
    chime = sum(np.sin(2 * math.pi * f * chime_t) * (0.32 / (i + 1) ** 0.35) for i, f in enumerate(notes)) * chime_gate
    st_sav = np.stack([wh * pan_l * 0.65 + chime * 0.85, wh * pan_r * 0.65 + np.roll(chime, 180) * 0.90], axis=0)
    _write_stereo_wav(existing["savior_whoosh_chime"], st_sav, 0.84)

    # 4. velcro_zip (0.42s): Crisp tactile micro-hook rip/fasten ASMR
    n = int(0.42 * SR)
    t = np.arange(n) / SR
    impulses = (rng.random(n) > 0.962).astype(np.float64) * rng.uniform(0.4, 1.0, n)
    vel = _bandpass_fft(impulses, 1800.0, 7600.0) * np.sin(math.pi * np.clip(t / 0.42, 0, 1)) ** 0.7 * (0.7 + 0.3 * np.sin(2 * math.pi * 22 * t))
    _write_stereo_wav(existing["velcro_zip"], _stereo_widen(vel, 3.2, pan=0.12), 0.78)

    # 5. tech_beep_single (0.20s): Tactile button click + clean glassy smart-LED tone
    def _make_beep(freq: float, dur_s: float = 0.20) -> np.ndarray:
        nb = int(dur_s * SR)
        tb = np.arange(nb) / SR
        click = _bandpass_fft(rng.standard_normal(nb), 1600.0, 5800.0) * np.exp(-tb * 140.0) * 0.55
        tone = (np.sin(2 * math.pi * freq * tb) + 0.28 * np.sin(2 * math.pi * freq * 2.0 * tb)) * _env_ad(nb, 0.003, 18.0)
        return click + tone * 0.75

    _write_stereo_wav(existing["tech_beep_single"], _stereo_widen(_make_beep(2093.0, 0.20), 4.0), 0.80)

    # 6. tech_beep_triple (0.98s): Stepping 40°C -> 50°C -> 60°C rising 3-gear LED confirmation beeps
    n = int(0.98 * SR)
    buf = np.zeros(n, dtype=np.float64)
    for onset_s, f_hz in ((0.02, 1760.0), (0.34, 2093.0), (0.66, 2637.0)):  # A6 -> C7 -> E7
        seg_b = _make_beep(f_hz, 0.22)
        i0 = int(onset_s * SR)
        i1 = min(n, i0 + len(seg_b))
        buf[i0:i1] += seg_b[: i1 - i0]
    _write_stereo_wav(existing["tech_beep_triple"], _stereo_widen(buf, 4.5, pan=0.08), 0.82)

    # 7. warm_power_hum (1.35s): Warm comforting thermal energy swell
    n = int(1.35 * SR)
    t = np.arange(n) / SR
    f_sw = 146.8 + 73.4 * (1.0 - np.exp(-t * 2.4))
    ph_sw = 2 * math.pi * np.cumsum(f_sw) / SR
    env_w = np.sin(math.pi * np.clip(t / 1.35, 0, 1)) ** 0.85
    hum = (0.65 * np.sin(ph_sw) + 0.35 * np.sin(1.5 * ph_sw) + 0.18 * np.sin(3.0 * ph_sw)) * env_w
    air_w = _bandpass_fft(rng.standard_normal(n), 600.0, 1900.0) * env_w * 0.16
    _write_stereo_wav(existing["warm_power_hum"], _stereo_widen(hum + air_w, 9.0), 0.72)

    # 8. water_splash_shake (0.85s): Crisp water droplets beading & brisk shake-off ASMR
    n = int(0.85 * SR)
    t = np.arange(n) / SR
    water = np.zeros(n, dtype=np.float64)
    for d_on, d_f in ((0.03, 1350.0), (0.11, 1820.0), (0.19, 1560.0), (0.32, 2150.0), (0.48, 1680.0), (0.61, 2380.0)):
        i0 = int(d_on * SR)
        nd = min(int(0.14 * SR), n - i0)
        td = np.arange(nd) / SR
        plink_f = d_f * (1.0 + 0.45 * (1.0 - np.exp(-td * 38.0)))
        plink = np.sin(2 * math.pi * np.cumsum(plink_f) / SR) * _env_ad(nd, 0.002, 28.0)
        water[i0 : i0 + nd] += plink * 0.55
    shake = _bandpass_fft(rng.standard_normal(n), 2200.0, 8200.0) * np.exp(-((t - 0.36) ** 2) / (2 * 0.09 ** 2)) * 0.52
    _write_stereo_wav(existing["water_splash_shake"], _stereo_widen(water + shake, 5.5, pan=-0.10), 0.80)

    # 9. phone_tap_pop (0.54s): 3 crisp touchscreen keyboard taps + message send pop
    n = int(0.54 * SR)
    buf = np.zeros(n, dtype=np.float64)
    for onset_s, f_tap in ((0.02, 1180.0), (0.14, 1320.0), (0.25, 1240.0)):
        i0 = int(onset_s * SR)
        nt = min(int(0.07 * SR), n - i0)
        tt = np.arange(nt) / SR
        tap = (np.sin(2 * math.pi * f_tap * np.exp(-tt * 45.0) * tt) * _env_ad(nt, 0.001, 55.0))
        buf[i0 : i0 + nt] += tap * 0.75
    # subtle send pop at 0.38s
    i0 = int(0.38 * SR)
    npop = n - i0
    tp = np.arange(npop) / SR
    f_pop = 520.0 + 680.0 * np.clip(tp / 0.06, 0, 1)
    buf[i0:] += np.sin(2 * math.pi * np.cumsum(f_pop) / SR) * _env_ad(npop, 0.003, 24.0) * 0.65
    _write_stereo_wav(existing["phone_tap_pop"], _stereo_widen(buf, 3.8), 0.78)

    # 10. scan_pay_ding (0.60s): Crisp two-note QR scan & payment success chime (B5 -> E6)
    n = int(0.60 * SR)
    buf = np.zeros(n, dtype=np.float64)
    for onset_s, f_hz, dec in ((0.01, 987.77, 14.0), (0.13, 1318.51, 6.8)):
        i0 = int(onset_s * SR)
        nd = n - i0
        td = np.arange(nd) / SR
        bell = (np.sin(2 * math.pi * f_hz * td) + 0.35 * np.sin(2 * math.pi * f_hz * 2.0 * td) + 0.12 * np.sin(2 * math.pi * f_hz * 3.0 * td)) * _env_ad(nd, 0.003, dec)
        buf[i0:] += bell * 0.75
    _write_stereo_wav(existing["scan_pay_ding"], _stereo_widen(buf, 5.2), 0.84)

    # 11. grip_thud (0.28s): Solid tactile anti-slip handlebar grip thud
    n = int(0.28 * SR)
    t = np.arange(n) / SR
    f_g = 75.0 + 110.0 * np.exp(-t * 32.0)
    thud = np.sin(2 * math.pi * np.cumsum(f_g) / SR) * _env_ad(n, 0.003, 18.0)
    rub = _bandpass_fft(rng.standard_normal(n), 400.0, 1800.0) * _env_ad(n, 0.005, 22.0) * 0.35
    _write_stereo_wav(existing["grip_thud"], _stereo_widen(thud + rub, 3.0), 0.78)

    # 12. fabric_rub (0.65s): Soft plush fleece / hand-rubbing tactile ASMR
    n = int(0.65 * SR)
    t = np.arange(n) / SR
    fleece = _bandpass_fft(rng.standard_normal(n), 900.0, 4600.0) * (0.5 + 0.5 * np.sin(2 * math.pi * 3.2 * t)) * np.sin(math.pi * np.clip(t / 0.65, 0, 1))
    _write_stereo_wav(existing["fabric_rub"], _stereo_widen(fleece, 6.0), 0.70)

    # 13. keyword_pop (0.14s): Clean organic bubble pop for red highlighted keywords
    n = int(0.14 * SR)
    t = np.arange(n) / SR
    f_kp = 380.0 + 540.0 * np.clip(t / 0.045, 0, 1.0)
    kp = np.sin(2 * math.pi * np.cumsum(f_kp) / SR) * _env_ad(n, 0.002, 32.0)
    _write_stereo_wav(existing["keyword_pop"], _stereo_widen(kp, 2.5), 0.74)

    # 14. cta_cash_chime (0.85s): Pop + bright coin/register shimmer for bottom-left cart CTA
    n = int(0.85 * SR)
    buf = np.zeros(n, dtype=np.float64)
    # Initial pop
    npop = int(0.12 * SR)
    tp = np.arange(npop) / SR
    buf[:npop] += np.sin(2 * math.pi * np.cumsum(440.0 + 620.0 * (tp / 0.12)) / SR) * _env_ad(npop, 0.002, 28.0) * 0.65
    # Register double bell + coin shimmer (E6 -> B6 + high overtone)
    for onset_s, f_hz, dec in ((0.09, 1318.5, 9.0), (0.18, 1975.5, 5.2), (0.24, 2637.0, 6.0)):
        i0 = int(onset_s * SR)
        nd = n - i0
        td = np.arange(nd) / SR
        shimmer = (np.sin(2 * math.pi * f_hz * td) + 0.42 * np.sin(2 * math.pi * f_hz * 2.01 * td)) * _env_ad(nd, 0.002, dec)
        buf[i0:] += shimmer * 0.52
    _write_stereo_wav(existing["cta_cash_chime"], _stereo_widen(buf, 6.2, pan=-0.18), 0.86)

    return existing


def ensure_groove_bgm_track() -> Path:
    """Return `00_爆款带货律动鼓点.mp3` if present, or synthesize `00_爆款带货律动鼓点.wav` (116-BPM pop-funk种草 groove)."""
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    mp3_target = MUSIC_DIR / "00_爆款带货律动鼓点.mp3"
    if mp3_target.is_file() and mp3_target.stat().st_size > 50_000:
        return mp3_target
    target = MUSIC_DIR / "00_爆款带货律动鼓点.wav"
    if target.is_file() and target.stat().st_size > 100_000:
        return target

    rng = np.random.default_rng(20260888)
    bpm = 116.0
    beat_s = 60.0 / bpm
    bars = 16  # ~33.1 seconds seamless 16-bar loop
    total_s = bars * 4 * beat_s
    n = int(round(total_s * SR))
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    # Warm uplifting 4-bar chord progression: Fmaj7 -> G6 -> Em7 -> Am7
    chords = [
        (174.61, (349.23, 440.00, 523.25, 659.25)),  # Fmaj7
        (196.00, (392.00, 493.88, 587.33, 659.25)),  # G6
        (164.81, (329.63, 392.00, 493.88, 587.33)),  # Em7
        (220.00, (440.00, 523.25, 659.25, 783.99)),  # Am7
    ]

    def _add(buf_l: np.ndarray, buf_r: np.ndarray, start_s: float, sig_l: np.ndarray, sig_r: np.ndarray) -> None:
        i0 = int(round(start_s * SR))
        if i0 < 0 or i0 >= n:
            return
        m = min(len(sig_l), n - i0)
        buf_l[i0 : i0 + m] += sig_l[:m]
        buf_r[i0 : i0 + m] += sig_r[:m]

    # Pre-build drum one-shots
    nk = int(0.22 * SR)
    tk = np.arange(nk) / SR
    fk = 48.0 + 115.0 * np.exp(-tk * 36.0)
    kick = np.sin(2 * math.pi * np.cumsum(fk) / SR) * _env_ad(nk, 0.002, 16.0) * 0.78

    nc = int(0.16 * SR)
    clap_n = _bandpass_fft(rng.standard_normal(nc), 1100.0, 4800.0) * _env_ad(nc, 0.003, 24.0) * 0.42
    clap_r = np.roll(clap_n, 140)

    nh = int(0.065 * SR)
    hat = _bandpass_fft(rng.standard_normal(nh), 5500.0, 13500.0) * _env_ad(nh, 0.001, 55.0) * 0.20

    for bar in range(bars):
        bar_t0 = bar * 4.0 * beat_s
        bass_root, chord_freqs = chords[bar % 4]

        # 1) Warm Rhodes electric piano syncopated stabs (beats 0, 1.5, 2.5)
        for sub_b, stab_dur, vel in ((0.0, beat_s * 1.35, 0.22), (1.5, beat_s * 0.9, 0.18), (2.5, beat_s * 1.35, 0.20)):
            ns = int(stab_dur * SR)
            ts = np.arange(ns) / SR
            env_s = _env_ad(ns, 0.008, 3.2)
            chord_sig = sum(
                (np.sin(2 * math.pi * cf * ts) + 0.18 * np.sin(2 * math.pi * cf * 2.0 * ts) * np.exp(-ts * 8.0))
                for cf in chord_freqs
            ) * (vel / len(chord_freqs)) * env_s
            _add(left, right, bar_t0 + sub_b * beat_s, chord_sig * 0.95, np.roll(chord_sig, 210) * 1.05)

        # 2) Funky plucked warm bassline
        for sub_b, b_mult, b_dur in ((0.0, 1.0, 0.42), (0.75, 1.0, 0.22), (1.5, 1.5, 0.35), (2.0, 1.0, 0.42), (3.0, 1.25, 0.38), (3.5, 1.5, 0.25)):
            nb = int(b_dur * SR)
            tb = np.arange(nb) / SR
            bf = bass_root * b_mult * 0.5
            bsig = (np.sin(2 * math.pi * bf * tb) + 0.35 * np.sin(2 * math.pi * bf * 2.0 * tb) * np.exp(-tb * 10.0)) * _env_ad(nb, 0.005, 7.5) * 0.36
            _add(left, right, bar_t0 + sub_b * beat_s, bsig, bsig)

        # 3) Tight Pop-Groove Drums (4-on-the-floor + syncopated kick, crisp clap on 2 & 4, 8th hats)
        for kb in (0.0, 1.75, 2.0, 3.5) if (bar % 2 == 1) else (0.0, 2.0, 2.75):
            _add(left, right, bar_t0 + kb * beat_s, kick, kick)
        for cb in (1.0, 3.0):
            _add(left, right, bar_t0 + cb * beat_s, clap_n, clap_r)
        for hb in range(8):
            h_vel = 1.0 if hb % 2 == 1 else 0.58
            _add(left, right, bar_t0 + hb * 0.5 * beat_s, hat * h_vel * 0.9, hat * h_vel * 1.1)

    stereo = np.stack([_one_pole_lp(left, 11500.0), _one_pole_lp(right, 11500.0)], axis=0)
    return _write_stereo_wav(target, stereo, peak_target=0.82)


def detect_pain_to_solution_pivot(captions: list[dict[str, Any]], total_duration: float) -> float:
    """Detect the exact timestamp (usually 3.2s - 5.5s) where the pain hook pivots into the product solution."""
    if total_duration < 8.0 or not captions:
        return 0.0

    sorted_caps = sorted(captions, key=lambda c: float(c.get("start", c.get("start_sec", 0.0)) or 0.0))
    has_early_pain = False
    for cap in sorted_caps:
        st = float(cap.get("start", cap.get("start_sec", 0.0)) or 0.0)
        txt = str(cap.get("text") or "")
        if st <= 5.5 and any(pk in txt for pk in PAIN_KEYWORDS):
            has_early_pain = True
        if 2.2 <= st <= min(9.0, total_duration * 0.42):
            if any(sk in txt for sk in SOLUTION_PIVOT_KEYWORDS):
                return round(st, 3)

    if has_early_pain:
        # Default to the first caption boundary after 3.8s
        for cap in sorted_caps:
            st = float(cap.get("start", cap.get("start_sec", 0.0)) or 0.0)
            if 3.6 <= st <= 6.2:
                return round(st, 3)
        return round(min(4.5, total_duration * 0.25), 3)
    return 0.0


def plan_ecommerce_sfx_events(
    captions: list[dict[str, Any]],
    *,
    total_duration: float,
    cta_windows: list[tuple[float, float, str]] | None = None,
    preset: str = "full_4layer",
    hard_cuts_sec: list[float] | None = None,
) -> dict[str, Any]:
    """Plan deterministic 4-layer SFX cues aligned to spoken captions, semantic actions, and CTA triggers."""
    dur = max(0.5, float(total_duration))
    mode = str(preset or "full_4layer").strip().lower()
    sorted_caps = sorted(captions or [], key=lambda c: float(c.get("start", c.get("start_sec", 0.0)) or 0.0))
    pivot_sec = detect_pain_to_solution_pivot(sorted_caps, dur)

    events: list[dict[str, Any]] = []

    # Layer 1: Crisp studio whoosh+hit at 0.03s (-5 dBFS in mix, clearly audible!)
    events.append({"time": 0.03, "sfx": "hook_boom_whoosh", "gain": 0.72, "reason": "开场破空重音抓耳"})

    # Layer 2a: Pain -> Solution studio swipe + sparkle transition
    if pivot_sec >= 2.0:
        events.append({
            "time": max(0.5, round(pivot_sec - 0.06, 3)),
            "sfx": "savior_whoosh_chime",
            "gain": 0.70,
            "reason": "好物出场高光转场",
        })

    # Layer 2b: Real Studio Foley (~2.1s min spacing so key actions like waterproof + phone + scan all fire cleanly!)
    last_by_sfx: dict[str, float] = {}
    occupied_times: list[float] = [0.03] + ([pivot_sec] if pivot_sec >= 2.0 else [])

    for w_s, _w_e, matched_kw in (cta_windows or []):
        cta_t = round(min(dur - 0.3, max(0.3, float(w_s))), 3)
        events.append({"time": cta_t, "sfx": "cta_cash_chime", "gain": 0.74, "reason": f"挂车收银促单音:{matched_kw}"})
        occupied_times.append(cta_t)

    if mode in ("full_4layer", "asmr_focus"):
        for cap in sorted_caps:
            st = float(cap.get("start", cap.get("start_sec", 0.0)) or 0.0)
            txt = str(cap.get("text") or "")
            if not txt:
                continue
            for sfx_name, base_gain, offset_s, cd_s, pat in SEMANTIC_FOLEY_RULES:
                if pat.search(txt):
                    fire_t = round(min(dur - 0.35, max(0.3, st + offset_s)), 3)
                    if fire_t - last_by_sfx.get(sfx_name, -99.0) < cd_s:
                        break
                    if any(abs(fire_t - ot) < 2.05 for ot in occupied_times):
                        break
                    events.append({"time": fire_t, "sfx": sfx_name, "gain": base_gain, "reason": f"真实拟音:{txt[:10]}"})
                    last_by_sfx[sfx_name] = fire_t
                    occupied_times.append(fire_t)
                    break

    # Layer 2c (Popost `video-sfx.md` Cut-Point Rhythm Alignment): subtle transition accents right on real hard cuts
    if hard_cuts_sec and mode in ("full_4layer", "rhythm_punch", "clone_1to1_cuts"):
        cut_cycle = ("fabric_rub", "keyword_pop", "phone_tap_pop")
        for c_idx, raw_ct in enumerate(hard_cuts_sec):
            ct = float(raw_ct or 0.0)
            if ct < 0.75 or ct > dur - 0.55:
                continue
            fire_ct = round(max(0.25, ct - 0.04), 3)
            if any(abs(fire_ct - ot) < 1.25 for ot in occupied_times):
                continue
            sfx_pick = "savior_whoosh_chime" if (c_idx == 0 and pivot_sec < 2.0) else cut_cycle[c_idx % len(cut_cycle)]
            gain_pick = 0.58 if sfx_pick == "savior_whoosh_chime" else 0.48
            events.append({"time": fire_ct, "sfx": sfx_pick, "gain": gain_pick, "reason": f"1:1原片硬切卡点@{ct:.2f}s"})
            occupied_times.append(fire_ct)

    # Layer 3: Organic bubble pop on highlighted numbers in >3.8s gaps
    if mode in ("full_4layer", "rhythm_punch"):
        hi_pat = re.compile(r"(\d+\s*(?:度|℃|分钟|档|双)|整片发热|不湿手|不用摘)")
        for cap in sorted_caps:
            st = float(cap.get("start", cap.get("start_sec", 0.0)) or 0.0)
            txt = str(cap.get("text") or "")
            if st < 2.2 or st > dur - 1.8:
                continue
            if hi_pat.search(txt) and not any(abs(st - ot) < 3.6 for ot in occupied_times):
                events.append({"time": round(st + 0.04, 3), "sfx": "keyword_pop", "gain": 0.56, "reason": f"气泡卡点:{txt[:8]}"})
                occupied_times.append(st)

    events.sort(key=lambda x: x["time"])
    return {
        "pain_pivot_sec": pivot_sec,
        "event_count": len(events),
        "events": events,
    }


def _read_wav_stereo_float(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        frames = wf.readframes(wf.getnframes())
    pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32768.0
    if ch == 1:
        return np.stack([pcm, pcm], axis=0)
    reshaped = pcm.reshape(-1, ch).T
    return reshaped[:2]


def render_sfx_bus_wav(
    out_wav: str | Path,
    *,
    total_duration: float,
    captions: list[dict[str, Any]],
    cta_windows: list[tuple[float, float, str]] | None = None,
    preset: str = "full_4layer",
    master_volume: float = 0.78,
    hard_cuts_sec: list[float] | None = None,
) -> dict[str, Any]:
    """Render a full-timeline stereo 44.1kHz WAV track containing all planned 4-layer e-commerce SFX events."""
    assets = ensure_sfx_assets()
    plan = plan_ecommerce_sfx_events(
        captions,
        total_duration=total_duration,
        cta_windows=cta_windows,
        preset=preset,
        hard_cuts_sec=hard_cuts_sec,
    )
    dur = max(0.5, float(total_duration))
    total_samples = int(round(dur * SR))
    mix = np.zeros((2, total_samples), dtype=np.float64)
    vol = max(0.0, min(2.0, float(master_volume)))

    cache_pcm: dict[str, np.ndarray] = {}
    for ev in plan["events"]:
        sname = ev["sfx"]
        spath = assets.get(sname)
        if not spath or not spath.is_file():
            continue
        if sname not in cache_pcm:
            cache_pcm[sname] = _read_wav_stereo_float(spath)
        clip = cache_pcm[sname]
        max_d = ev.get("max_dur")
        if max_d is not None:
            max_n = min(clip.shape[1], int(round(float(max_d) * SR)))
            clip = clip[:, :max_n].copy()
            fade_n = min(max_n // 3, int(0.35 * SR))
            if fade_n > 16:
                clip[:, -fade_n:] *= np.linspace(1.0, 0.0, fade_n)

        i0 = max(0, int(round(float(ev["time"]) * SR)))
        if i0 >= total_samples:
            continue
        m = min(clip.shape[1], total_samples - i0)
        mix[:, i0 : i0 + m] += clip[:, :m] * (float(ev["gain"]) * vol)

    # Clean ceiling without extra attenuation so -5 dBFS SFX transients stay crisp and audible
    mix = np.clip(mix, -0.96, 0.96)
    dest = Path(out_wav)
    dest.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(mix, -0.98, 0.98).T * 32767.0).astype(np.int16)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    return {
        "sfx_wav": str(dest),
        "pain_pivot_sec": plan["pain_pivot_sec"],
        "event_count": plan["event_count"],
        "events": plan["events"],
    }
