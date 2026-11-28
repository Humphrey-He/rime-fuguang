"""
Phase 4 Builder: Split interactive pet layers (Puck for Emilia, Tippy for Chino)
and synthesize dedicated themed low-pass acoustic sound packs for both themes.
"""

import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy.io import wavfile
from scipy.signal import butter, filtfilt

BASE_DIR = Path(__file__).resolve().parent.parent
SR = 44100


def lowpass(sig: np.ndarray, cutoff_hz: float, order: int = 3) -> np.ndarray:
    nyq = 0.5 * SR
    b, a = butter(order, min(0.95, cutoff_hz / nyq), btype="low")
    return filtfilt(b, a, sig)


def bandpass(sig: np.ndarray, lo_hz: float, hi_hz: float, order: int = 3) -> np.ndarray:
    nyq = 0.5 * SR
    b, a = butter(order, [max(0.001, lo_hz / nyq), min(0.95, hi_hz / nyq)], btype="band")
    return filtfilt(b, a, sig)


def save_wav(path: Path, sig: np.ndarray, peak: float = 0.60):
    sig = sig.astype(np.float64)
    sig -= np.mean(sig)
    mx = np.max(np.abs(sig))
    if mx > 1e-9:
        sig = sig / mx * peak
    n_fade = min(len(sig) // 4, int(0.002 * SR))
    if n_fade > 1:
        sig[:n_fade] *= np.linspace(0.0, 1.0, n_fade)
        sig[-n_fade:] *= np.linspace(1.0, 0.0, n_fade)
    wavfile.write(path, SR, np.clip(sig * 32767.0, -32767, 32767).astype(np.int16))


def draw_pet_happy(pet_rgba: np.ndarray, eyes_local: list[tuple[float, float, float]], fur_col, blush_col, arc_col) -> np.ndarray:
    out = pet_rgba.astype(np.float32).copy()
    h, w, _ = out.shape
    fur = np.array(fur_col, dtype=np.float32)
    blush = np.array(blush_col, dtype=np.float32)
    arc = np.array(arc_col, dtype=np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    for cx, cy, rad in eyes_local:
        dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        erase_w = np.clip((rad + 1.8 - dist) / 2.0, 0.0, 1.0)
        out[:, :, :3] = out[:, :, :3] * (1.0 - erase_w[:, :, None]) + fur * erase_w[:, :, None]

        bx = cx + (-rad * 1.1 if cx < w / 2 else rad * 1.1)
        by = cy + rad * 1.3
        bdist = np.sqrt(((xx - bx) / (rad * 1.35)) ** 2 + ((yy - by) / (rad * 0.85)) ** 2)
        bw = np.clip(1.0 - bdist, 0.0, 1.0) ** 1.6 * 0.42 * (out[:, :, 3] / 255.0)
        out[:, :, :3] = out[:, :, :3] * (1.0 - bw[:, :, None]) + blush * bw[:, :, None]

        span = int(math.ceil(rad * 1.3))
        for dx_i in range(-span, span + 1):
            x = int(round(cx + dx_i))
            if not (0 <= x < w):
                continue
            t = dx_i / max(2.0, rad * 1.1)
            if abs(t) > 1.08:
                continue
            y_arc = (cy + 1.4) - (rad * 0.72) * max(0.0, 1.0 - t * t)
            hx = min(1.0, max(0.0, (1.08 - abs(t)) / 0.24))
            for y in range(max(0, int(y_arc - 3)), min(h, int(y_arc + 4))):
                d = abs(y - y_arc)
                if d < 2.1:
                    wa = math.exp(-0.5 * (d / 0.82) ** 2) * hx * 0.90
                    out[y, x, :3] = out[y, x, :3] * (1.0 - wa) + arc * wa
    return np.clip(out, 0, 255).astype(np.uint8)


def draw_pet_ear_twitch(pet_rgba: np.ndarray, ears_local: list[tuple[float, float, float, float, float]]) -> np.ndarray:
    h, w, _ = pet_rgba.shape
    map_x, map_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    for ex, ey, dx, dy, sigma in ears_local:
        dist2 = (map_x - ex) ** 2 + (map_y - ey) ** 2
        inf = np.exp(-dist2 / (2.0 * sigma ** 2))
        map_x -= dx * inf
        map_y -= dy * inf
    return cv2.remap(pet_rgba, map_x, map_y, interpolation=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


def split_theme_pet(
    theme_id: str,
    cutout_origin: tuple[int, int],
    pet_poly_src: list[tuple[int, int]],
    eyes_src: list[tuple[float, float, float]],
    ears_src: list[tuple[float, float, float, float, float]],
    fur_col, blush_col, arc_col,
    erase_protect_fn=None,
):
    tdir = BASE_DIR / "themes" / theme_id
    fdir = tdir / "assets" / "frames"
    ldir = tdir / "assets" / "layers"
    pdir = tdir / "preview"
    ldir.mkdir(parents=True, exist_ok=True)

    open_im = Image.open(fdir / "open.png").convert("RGBA")
    half_im = Image.open(fdir / "half.png").convert("RGBA")
    closed_im = Image.open(fdir / "closed.png").convert("RGBA")
    w, h = open_im.size
    ox0, oy0 = cutout_origin

    # Pet mask at 4x supersampling
    ss = 4
    hi = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(hi).polygon([((x - ox0) * ss, (y - oy0) * ss) for x, y in pet_poly_src], fill=255)
    pet_mask = cv2.GaussianBlur(np.asarray(hi.resize((w, h), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0, (3, 3), 0.7)

    # Erase pet cleanly from main character layer
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    erase = cv2.GaussianBlur(cv2.dilate(pet_mask, kernel, iterations=1), (5, 5), 1.0)
    if erase_protect_fn is not None:
        erase *= erase_protect_fn(w, h)
    girl_mask = 1.0 - np.clip(erase * 1.35, 0.0, 1.0)

    open_np = np.asarray(open_im, dtype=np.uint8)
    g_alpha = np.clip(open_np[:, :, 3].astype(np.float32) * girl_mask, 0, 255).astype(np.uint8)
    ys_g, xs_g = np.where(g_alpha > 8)
    gx0, gy0 = max(0, int(xs_g.min()) - 4), max(0, int(ys_g.min()) - 4)
    gx1, gy1 = min(w, int(xs_g.max()) + 5), min(h, int(ys_g.max()) + 5)

    for name, fim in [("girl_open.png", open_im), ("girl_half.png", half_im), ("girl_closed.png", closed_im)]:
        arr = np.asarray(fim, dtype=np.uint8).copy()
        arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * girl_mask, 0, 255).astype(np.uint8)
        Image.fromarray(arr[gy0:gy1, gx0:gx1], mode="RGBA").save(ldir / name)

    pet_np = open_np.copy()
    pet_np[:, :, 3] = np.clip(pet_np[:, :, 3].astype(np.float32) * pet_mask, 0, 255).astype(np.uint8)
    ys_c, xs_c = np.where(pet_np[:, :, 3] > 8)
    pad = 8
    cx0, cy0 = max(0, int(xs_c.min()) - pad), max(0, int(ys_c.min()) - pad)
    cx1, cy1 = min(w, int(xs_c.max()) + pad + 1), min(h, int(ys_c.max()) + pad + 1)

    pet_open = pet_np[cy0:cy1, cx0:cx1].copy()
    eyes_local = [(ex - ox0 - cx0, ey - oy0 - cy0, r) for ex, ey, r in eyes_src]
    ears_local = [(ex - ox0 - cx0, ey - oy0 - cy0, dx, dy, sig) for ex, ey, dx, dy, sig in ears_src]
    pet_happy = draw_pet_happy(pet_open, eyes_local, fur_col, blush_col, arc_col)
    pet_ear = draw_pet_ear_twitch(pet_open, ears_local)

    Image.fromarray(pet_open, mode="RGBA").save(ldir / "cat_open.png")
    Image.fromarray(pet_happy, mode="RGBA").save(ldir / "cat_happy.png")
    Image.fromarray(pet_ear, mode="RGBA").save(ldir / "cat_ear.png")

    meta = {
        "full_size": [w, h],
        "girl_box": [gx0, gy0, gx1, gy1],
        "cat_box": [cx0, cy0, cx1, cy1],
        "cat_rel_to_girl": [cx0 - gx0, cy0 - gy0],
    }
    (ldir / "layers_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    # Save visual verification sheet
    pw, ph = pet_open.shape[1], pet_open.shape[0]
    sc = 2
    sw = max(gx1 - gx0 + 40, (pw * sc + 16) * 3 + 24)
    sh = (gy1 - gy0) + ph * sc + 80
    sheet = Image.new("RGBA", (sw, sh), (44, 46, 56, 255))
    d = ImageDraw.Draw(sheet)
    d.text((20, 8), f"{theme_id}: MAIN LAYER", fill=(240, 240, 250, 255))
    sheet.alpha_composite(Image.open(ldir / "girl_open.png"), (20, 28))
    py = (gy1 - gy0) + 46
    for idx, (lbl, arr) in enumerate([("PET OPEN", pet_open), ("PET HAPPY", pet_happy), ("PET EAR", pet_ear)]):
        im_p = Image.fromarray(arr, mode="RGBA").resize((pw * sc, ph * sc), Image.Resampling.LANCZOS)
        px = 20 + idx * (pw * sc + 16)
        d.text((px, py - 18), lbl, fill=(220, 210, 255, 255))
        sheet.alpha_composite(im_p, (px, py))
    sheet.convert("RGB").save(pdir / "layers_check.png")
    print(f"[OK] Split layers for {theme_id}: {meta}")


def build_emilia_frost_sounds():
    """
    Emilia Frost Acoustic Pack (300Hz~5500Hz smooth bandpass, 20~40ms crisp-soft taps):
      - key_soft_{0..2}.wav   : frosted crystal marimba / light ice touch (26~34ms)
      - commit_celesta.wav    : clear ice windchime / ethereal harp note (~165ms airy reverb tail)
      - backspace_eraser.wav  : crisp-soft footsteps on fine snow / frost mist dissipation (~38ms)
      - page_flip.wav         : light ice glide / breeze over frost crystals (~34ms)
      - penta_{0..4}.wav      : mid-high airy windchime / harp pentatonic (D5, E5, F#5, A5, B5)
      - flow_shimmer.wav      : ultra-soft icy windchime air harmony
      - cooldown_chord.wav    : clear crystalline Dmaj9 resolution chord
      - cat_meow.wav / cat_purr.wav : 2~3-note sparkling micro-spirit fairy chime cascade
    """
    sdir = BASE_DIR / "themes" / "emilia_frost" / "sounds"
    sdir.mkdir(parents=True, exist_ok=True)

    # 1. Frosted crystal marimba / light ice touch (26~34ms, 300~5200Hz smooth bandpass)
    for i, (f0, dur) in enumerate([(620.0, 27.0), (680.0, 31.0), (585.0, 34.0)]):
        rng = np.random.default_rng(110 + i)
        n = int(SR * dur / 1000.0)
        t = np.arange(n) / SR
        att = 1.0 - np.exp(-t / 0.0012)
        body = np.sin(2 * np.pi * f0 * (1.0 + 0.25 * np.exp(-t / 0.0025)) * t) * np.exp(-t / 0.0075)
        crystal = 0.44 * np.sin(2 * np.pi * (f0 * 2.48) * t) * np.exp(-t / 0.0055)
        spark = 0.16 * np.sin(2 * np.pi * (f0 * 4.02) * t) * np.exp(-t / 0.0032)
        frost = bandpass(rng.normal(0, 1, n), 1200.0, 4600.0, 2) * np.exp(-t / 0.0022) * 0.18
        sig = (body + crystal + spark + frost) * att
        save_wav(sdir / f"key_soft_{i}.wav", bandpass(sig, 300.0, 5200.0, 2), peak=0.52)

    # 2. Commit: clear ice windchime / ethereal harp note with ~165ms airy reverb tail
    n = int(SR * 0.185)
    t = np.arange(n) / SR
    att = 1.0 - np.exp(-t / 0.002)
    harp = (
        0.95 * np.sin(2 * np.pi * 1174.66 * t) * np.exp(-t / 0.062)   # D6
        + 0.42 * np.sin(2 * np.pi * 2349.32 * t) * np.exp(-t / 0.042) # D7 overtone
        + 0.22 * np.sin(2 * np.pi * 1760.00 * t) * np.exp(-t / 0.055) # A6 fifth halo
        + 0.15 * np.sin(2 * np.pi * 3520.00 * t) * np.exp(-t / 0.025) # shimmer
    ) * att
    # Add light micro-echo tail (18ms + 38ms delayed reflections)
    rev = harp.copy()
    for dly_ms, g in [(18, 0.28), (38, 0.15)]:
        sh = int(dly_ms * SR / 1000.0)
        if sh < n:
            rev[sh:] += harp[: n - sh] * g
    save_wav(sdir / "commit_celesta.wav", bandpass(rev, 300.0, 5400.0, 2), peak=0.46)

    # 3. Backspace: soft snow-crunch / frost mist dissipation (40ms)
    rng = np.random.default_rng(205)
    n = int(SR * 0.040)
    t = np.arange(n) / SR
    snow = bandpass(rng.normal(0, 1, n), 380.0, 2200.0, 3) * (np.sin(np.pi * t / 0.040) ** 1.2)
    mist = bandpass(rng.normal(0, 1, n), 2200.0, 4600.0, 2) * np.exp(-t / 0.012) * 0.25
    save_wav(sdir / "backspace_eraser.wav", bandpass(snow + mist, 300.0, 4800.0, 2), peak=0.42)

    # 4. Page flip: smooth ice glide / breeze over frost crystals (35ms)
    n2 = int(SR * 0.035)
    t2 = np.arange(n2) / SR
    f_glide = 1600.0 + 1400.0 * (t2 / 0.035)
    glide = np.sin(2 * np.pi * np.cumsum(f_glide) / SR) * (np.sin(np.pi * t2 / 0.035) ** 1.4) * 0.30
    breeze = bandpass(rng.normal(0, 1, n2), 1400.0, 4400.0, 2) * np.exp(-t2 / 0.011) * 0.70
    save_wav(sdir / "page_flip.wav", bandpass(glide + breeze, 320.0, 5000.0, 2), peak=0.38)

    # 5. Mid-high ethereal windchime / harp D-major pentatonic: D5, E5, F#5, A5, B5
    for idx, freq in enumerate([587.33, 659.25, 739.99, 880.00, 987.77]):
        n = int(SR * 0.20)
        t = np.arange(n) / SR
        att = 1.0 - np.exp(-t / 0.0022)
        tone = (
            1.00 * np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.072)
            + 0.34 * np.sin(2 * np.pi * freq * 2.0 * t) * np.exp(-t / 0.038)
            + 0.14 * np.sin(2 * np.pi * freq * 3.004 * t) * np.exp(-t / 0.020)
        ) * att
        save_wav(sdir / f"penta_{idx}.wav", bandpass(tone, 300.0, 5200.0, 2), peak=0.44)

    # 6. Stage 3 airy frost windchime pad harmony
    n = int(SR * 0.34)
    t = np.arange(n) / SR
    att = 1.0 - np.exp(-t / 0.018)
    shim = (
        0.50 * np.sin(2 * np.pi * 880.00 * t) * np.exp(-t / 0.14)
        + 0.42 * np.sin(2 * np.pi * 1174.66 * t) * np.exp(-t / 0.12)
        + 0.30 * np.sin(2 * np.pi * 1479.98 * t) * np.exp(-t / 0.10)
    ) * att
    save_wav(sdir / "flow_shimmer.wav", bandpass(shim, 300.0, 5200.0, 2), peak=0.30)

    # 7. Cooldown crystalline Dmaj9 resolution chord
    n = int(SR * 0.56)
    out = np.zeros(n)
    for freq, dly, amp in [(587.33, 0.0, 0.72), (739.99, 0.034, 0.62), (880.0, 0.068, 0.58), (1174.66, 0.104, 0.50), (1318.51, 0.142, 0.40)]:
        st = int(dly * SR)
        t = np.arange(n - st) / SR
        out[st:] += (np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.155) + 0.25 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t / 0.072)) * (1 - np.exp(-t / 0.0035)) * amp
    save_wav(sdir / "cooldown_chord.wav", bandpass(out, 300.0, 5200.0, 2), peak=0.40)

    # 8. Easter egg: 2~3-note sparkling micro-spirit twinkling chime cascade
    for fname, notes in [
        ("cat_meow.wav", [(987.77, 0.0, 0.65), (1174.66, 0.065, 0.72), (1479.98, 0.130, 0.60)]),
        ("cat_purr.wav", [(880.00, 0.0, 0.68), (1174.66, 0.075, 0.70)]),
    ]:
        n = int(SR * 0.36)
        ch = np.zeros(n)
        for freq, dly, amp in notes:
            st = int(dly * SR)
            t = np.arange(n - st) / SR
            att = 1.0 - np.exp(-t / 0.0018)
            ch[st:] += (np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.085) + 0.32 * np.sin(2 * np.pi * freq * 2.0 * t) * np.exp(-t / 0.042)) * att * amp
        save_wav(sdir / fname, bandpass(ch, 350.0, 5400.0, 2), peak=0.38)
    print(f"[OK] Built upgraded Emilia Frost sounds (300-5500Hz Crystal + Harp + Spirit Chimes) in {sdir}")


def build_chino_cafe_sounds():
    """
    Cafe Acoustic Pack (250Hz~4500Hz warm low-mid focus):
      - key_soft_{0..2}.wav   : walnut wood / roasted coffee bean tap (30~40ms)
      - commit_celesta.wav    : porcelain spoon clinking coffee cup rim (~130ms resonance)
      - backspace_eraser.wav  : milk foam fizz / napkin brushing wood table (~42ms)
      - page_flip.wav         : kraft paper menu turn (~36ms)
      - penta_{0..4}.wav      : warm Rhodes electric piano pentatonic (Bossa Nova low-mid register)
      - flow_shimmer.wav      : ultra-soft warm jazz pad harmonic
      - cooldown_chord.wav    : porcelain cup gently placed on wooden coaster + warm jazz Maj9 chord
      - cat_meow.wav / cat_purr.wav : cafe wooden-door small brass welcome bell (3~5% easter egg)
    """
    sdir = BASE_DIR / "themes" / "chino_cafe" / "sounds"
    sdir.mkdir(parents=True, exist_ok=True)

    # 1. Warm walnut wood / roasted coffee bean taps (30~40ms, 250~4000Hz)
    for i, (f0, dur) in enumerate([(290.0, 32.0), (320.0, 35.0), (275.0, 39.0)]):
        rng = np.random.default_rng(310 + i)
        n = int(SR * dur / 1000.0)
        t = np.arange(n) / SR
        f_env = f0 * (1.0 + 0.58 * np.exp(-t / 0.0038))
        body = np.sin(2 * np.pi * np.cumsum(f_env) / SR) * np.exp(-t / 0.0085)
        bean = 0.36 * np.sin(2 * np.pi * (f0 * 2.85) * t) * np.exp(-t / 0.0042)
        wood_air = bandpass(rng.normal(0, 1, n), 400.0, 2600.0, 3) * np.exp(-t / 0.0032) * 0.24
        save_wav(sdir / f"key_soft_{i}.wav", bandpass(body + bean + wood_air, 220.0, 3800.0, 2), peak=0.58)

    # 2. Commit: porcelain spoon touching coffee cup rim (~135ms delicate ceramic ring)
    n = int(SR * 0.145)
    t = np.arange(n) / SR
    att = 1.0 - np.exp(-t / 0.0014)
    clink = (
        0.95 * np.sin(2 * np.pi * 1567.98 * t) * np.exp(-t / 0.044)   # G6 ceramic fundamental
        + 0.48 * np.sin(2 * np.pi * 3135.96 * t) * np.exp(-t / 0.022) # gentle porcelain ring
        + 0.24 * np.sin(2 * np.pi * 2349.32 * t) * np.exp(-t / 0.030) # cup body mode
        + 0.18 * np.sin(2 * np.pi * 783.99 * t) * np.exp(-t / 0.055)  # warm sub body
    ) * att
    save_wav(sdir / "commit_celesta.wav", bandpass(clink, 250.0, 4400.0, 2), peak=0.45)

    # 3. Backspace: soft milk foam fizz / napkin wiping walnut table (44ms)
    rng = np.random.default_rng(404)
    n = int(SR * 0.044)
    t = np.arange(n) / SR
    napkin = bandpass(rng.normal(0, 1, n), 300.0, 1850.0, 3) * (np.sin(np.pi * t / 0.044) ** 1.25)
    save_wav(sdir / "backspace_eraser.wav", napkin, peak=0.44)

    # 4. Page flip: kraft paper menu turn (36ms)
    n2 = int(SR * 0.036)
    t2 = np.arange(n2) / SR
    menu_flip = bandpass(rng.normal(0, 1, n2), 700.0, 3000.0, 3) * ((t2 / 0.036) ** 0.65) * np.exp(-t2 / 0.011)
    save_wav(sdir / "page_flip.wav", menu_flip, peak=0.40)

    # 5. Warm Rhodes Electric Piano pentatonic (Bossa Nova warm low-mid: F4, G4, A4, C5, D5)
    for idx, freq in enumerate([349.23, 392.00, 440.00, 523.25, 587.33]):
        n = int(SR * 0.23)
        t = np.arange(n) / SR
        att = 1.0 - np.exp(-t / 0.003)
        # Classic Rhodes bell tine transient + warm sine fundamental + subtle tremolo warmth
        rhodes = (
            1.00 * np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.095)
            + 0.28 * np.sin(2 * np.pi * freq * 2.0 * t) * np.exp(-t / 0.045)
            + 0.14 * np.sin(2 * np.pi * freq * 3.0 * t) * np.exp(-t / 0.018)
            + 0.10 * np.sin(2 * np.pi * freq * 7.0 * t) * np.exp(-t / 0.009)  # tine kiss
        ) * att
        save_wav(sdir / f"penta_{idx}.wav", bandpass(rhodes, 220.0, 3600.0, 2), peak=0.46)

    # 6. Stage 3 ultra-soft warm Bossa pad chord shimmer (Fmaj7 low-mid)
    n = int(SR * 0.36)
    t = np.arange(n) / SR
    att = 1.0 - np.exp(-t / 0.025)
    pad = (
        0.50 * np.sin(2 * np.pi * 349.23 * t)
        + 0.42 * np.sin(2 * np.pi * 440.00 * t)
        + 0.36 * np.sin(2 * np.pi * 523.25 * t)
        + 0.28 * np.sin(2 * np.pi * 659.25 * t)
    ) * att * np.exp(-t / 0.14)
    save_wav(sdir / "flow_shimmer.wav", lowpass(pad, 2600.0, 2), peak=0.30)

    # 7. Cooldown: porcelain cup gently set back on wooden coaster + warm jazz Fmaj9 resolve
    n = int(SR * 0.56)
    out = np.zeros(n)
    # Soft wooden coaster set-down thud at t=0..35ms
    tc = np.arange(int(0.045 * SR)) / SR
    coaster = (np.sin(2 * np.pi * 235.0 * tc) * np.exp(-tc / 0.009) + 0.35 * np.sin(2 * np.pi * 880.0 * tc) * np.exp(-tc / 0.006)) * 0.55
    out[: len(coaster)] += coaster
    # Gentle rolled Rhodes Fmaj9 (F4 - A4 - C5 - E5 - G5)
    for freq, dly, amp in [(349.23, 0.025, 0.65), (440.0, 0.060, 0.58), (523.25, 0.095, 0.55), (659.25, 0.132, 0.45), (783.99, 0.168, 0.38)]:
        st = int(dly * SR)
        t = np.arange(n - st) / SR
        out[st:] += (np.sin(2 * np.pi * freq * t) * np.exp(-t / 0.16) + 0.22 * np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t / 0.065)) * (1 - np.exp(-t / 0.004)) * amp
    save_wav(sdir / "cooldown_chord.wav", lowpass(out, 3200.0, 2), peak=0.42)

    # 8. Easter egg: Cafe wooden-door small brass welcome bell (warm twin-chime)
    n = int(SR * 0.42)
    bell = np.zeros(n)
    for dly, f_base, amp in [(0.0, 1174.66, 0.75), (0.095, 1396.91, 0.60)]:
        st = int(dly * SR)
        t = np.arange(n - st) / SR
        att = 1.0 - np.exp(-t / 0.002)
        b = (
            1.0 * np.sin(2 * np.pi * f_base * t) * np.exp(-t / 0.11)
            + 0.45 * np.sin(2 * np.pi * (f_base * 2.02) * t) * np.exp(-t / 0.065)
            + 0.22 * np.sin(2 * np.pi * (f_base * 2.96) * t) * np.exp(-t / 0.035)
        ) * att * amp
        bell[st:] += b
    bell_filt = bandpass(bell, 400.0, 4200.0, 2)
    save_wav(sdir / "cat_meow.wav", bell_filt, peak=0.38)
    save_wav(sdir / "cat_purr.wav", bell_filt, peak=0.34)
    print(f"[OK] Built upgraded Chino Cafe sounds (Rhodes + Coaster + Brass Doorbell) in {sdir}")


def main():
    # 1. Emilia + Puck layers (origin of open.png is (549, 64))
    puck_poly = [
        (932, 226), (938, 228), (944, 233), (954, 232), (963, 235),
        (972, 231), (975, 233), (974, 245), (969, 255), (967, 263),
        (963, 269), (966, 279), (970, 293), (972, 306), (971, 316),
        (958, 318), (943, 316), (931, 313), (928, 300), (929, 286),
        (934, 273), (935, 267), (929, 259), (927, 248), (929, 237),
    ]
    split_theme_pet(
        theme_id="emilia_frost",
        cutout_origin=(549, 64),
        pet_poly_src=puck_poly,
        eyes_src=[(937.0, 250.0, 3.6), (956.0, 252.0, 3.6)],
        ears_src=[(934.0, 229.0, -2.0, 2.0, 7.5), (971.0, 234.0, 2.0, 1.8, 7.5)],
        fur_col=[244, 244, 250],
        blush_col=[236, 194, 235],
        arc_col=[92, 80, 118],
        erase_protect_fn=lambda w, h: np.clip((np.arange(w, dtype=np.float32)[None, :] - 368.0) / 10.0, 0.0, 1.0),
    )

    # 2. Chino + Tippy layers (origin of open.png is (511, 44))
    tippy_poly = [
        (708, 144), (707, 128), (716, 106), (732, 92), (728, 70),
        (734, 50), (745, 55), (758, 78), (782, 76), (806, 80),
        (824, 88), (842, 74), (857, 74), (854, 89), (840, 104),
        (849, 122), (853, 142), (845, 154), (826, 156), (798, 145),
        (755, 141), (722, 148),
    ]
    split_theme_pet(
        theme_id="chino_cafe",
        cutout_origin=(511, 44),
        pet_poly_src=tippy_poly,
        eyes_src=[(744.0, 108.5, 5.2), (791.0, 112.5, 5.2)],
        ears_src=[(736.0, 58.0, -3.2, 2.8, 13.0), (845.0, 80.0, 3.2, 2.6, 13.0)],
        fur_col=[251, 248, 250],
        blush_col=[252, 200, 212],
        arc_col=[106, 88, 92],
        erase_protect_fn=lambda w, h: np.clip((108.0 - np.arange(h, dtype=np.float32)[:, None]) / 10.0, 0.0, 1.0),
    )

    # 3. Build themed sound packs for Emilia & Chino
    build_emilia_frost_sounds()
    build_chino_cafe_sounds()


if __name__ == "__main__":
    main()
