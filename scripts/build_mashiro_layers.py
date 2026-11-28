"""
Stage 1 Asset Builder for Mashiro Interactive Layered Skin
Splits Mashiro (quiet resting girl: open / half / closed) and the White Cat
(independent interactive pet: open / happy ^ ^ / ear-twitch) into separate
aligned RGBA PNG layers, saving exact relative anchor offset and visual check sheet.
"""

import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

BASE_DIR = Path(__file__).resolve().parent.parent
THEME_DIR = BASE_DIR / "themes" / "mashiro_light"
FRAMES_DIR = THEME_DIR / "assets" / "frames"
LAYERS_DIR = THEME_DIR / "assets" / "layers"
PREVIEW_DIR = THEME_DIR / "preview"

# Original mashiro_cutout.png bbox in 1024x512 source_bg.jpg:
# x0=466, y0=70 -> cat sits at local x=(916-466)=450..558, y=(236-70)=166..238
CUTOUT_X0 = 466
CUTOUT_Y0 = 70


def make_cat_split_mask(w: int, h: int) -> np.ndarray:
    """Clean anti-aliased mask isolating ONLY the white cat inside mashiro_cutout.png."""
    ss = 4
    poly_src = [
        (917, 293), (916, 281), (919, 268), (924, 256),
        (927, 245), (931, 239), (936, 240), (944, 249),
        (958, 248), (971, 251), (981, 245), (985, 246),
        (988, 258), (991, 267), (1006, 268), (1017, 272),
        (1022, 281), (1022, 294), (1012, 298), (993, 299),
        (974, 300), (954, 301), (935, 301), (924, 298),
    ]
    pts = [((x - CUTOUT_X0) * ss, (y - CUTOUT_Y0) * ss) for x, y in poly_src]
    hi = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(hi).polygon(pts, fill=255)
    lo = hi.resize((w, h), Image.Resampling.LANCZOS)
    m = np.asarray(lo, dtype=np.float32) / 255.0
    return cv2.GaussianBlur(m, (3, 3), 0.7)


def draw_cat_happy(cat_rgba: np.ndarray, cat_x0: int, cat_y0: int) -> np.ndarray:
    """Turn the cat's round dot eyes into cute ^ ^ happy squinting arcs + rosy blush."""
    out = cat_rgba.astype(np.float32).copy()
    h, w, _ = out.shape

    # Eye centers in source_bg coordinates -> local cat crop coordinates
    eyes = [
        (940 - CUTOUT_X0 - cat_x0, 274 - CUTOUT_Y0 - cat_y0),
        (971 - CUTOUT_X0 - cat_x0, 275 - CUTOUT_Y0 - cat_y0),
    ]
    fur_col = np.array([251.0, 246.0, 247.0], dtype=np.float32)
    blush_col = np.array([250.0, 198.0, 212.0], dtype=np.float32)
    arc_col = np.array([108.0, 90.0, 96.0], dtype=np.float32)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    for cx, cy in eyes:
        # 1. Softly erase round black eye dot with local creamy fur color
        dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        erase_w = np.clip((6.2 - dist) / 2.2, 0.0, 1.0)
        out[:, :, :3] = out[:, :, :3] * (1.0 - erase_w[:, :, None]) + fur_col * erase_w[:, :, None]

        # 2. Add tiny soft pink cheek blush just below & outward of each eye
        bx = cx + (-5.5 if cx < w / 2 else 5.5)
        by = cy + 6.5
        bdist = np.sqrt(((xx - bx) / 6.2) ** 2 + ((yy - by) / 3.8) ** 2)
        bw = np.clip((1.0 - bdist), 0.0, 1.0) ** 1.6 * 0.45 * (out[:, :, 3] / 255.0)
        out[:, :, :3] = out[:, :, :3] * (1.0 - bw[:, :, None]) + blush_col * bw[:, :, None]

        # 3. Draw cute gentle ^ arch (parabolic smiling squint)
        for dx_i in range(-6, 7):
            x = int(round(cx + dx_i))
            if not (0 <= x < w):
                continue
            t = dx_i / 5.2
            if abs(t) > 1.08:
                continue
            y_arc = (cy + 1.8) - 3.6 * max(0.0, 1.0 - t * t)
            hx = min(1.0, max(0.0, (1.08 - abs(t)) / 0.22))
            for y in range(max(0, int(y_arc - 3)), min(h, int(y_arc + 4))):
                d = abs(y - y_arc)
                if d < 2.2:
                    w_a = math.exp(-0.5 * (d / 0.85) ** 2) * hx * 0.90
                    out[y, x, :3] = out[y, x, :3] * (1.0 - w_a) + arc_col * w_a

    return np.clip(out, 0, 255).astype(np.uint8)


def draw_cat_ear_twitch(cat_rgba: np.ndarray, cat_x0: int, cat_y0: int) -> np.ndarray:
    """Create a subtle playful ear-twitch frame by gently tilting both ear tips."""
    h, w, _ = cat_rgba.shape
    map_x, map_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))

    # Left ear tip & right ear tip in local cat coordinates
    ears = [
        (932 - CUTOUT_X0 - cat_x0, 241 - CUTOUT_Y0 - cat_y0, -2.4, 2.2),  # twitch slightly out/down
        (983 - CUTOUT_X0 - cat_x0, 247 - CUTOUT_Y0 - cat_y0, 2.2, 2.0),
    ]
    for ex, ey, dx, dy in ears:
        dist2 = (map_x - ex) ** 2 + (map_y - ey) ** 2
        influence = np.exp(-dist2 / (2.0 * 9.5 ** 2))
        map_x -= dx * influence
        map_y -= dy * influence

    warped = cv2.remap(
        cat_rgba, map_x, map_y,
        interpolation=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    return warped


def main():
    LAYERS_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    open_im = Image.open(FRAMES_DIR / "open.png").convert("RGBA")
    half_im = Image.open(FRAMES_DIR / "half.png").convert("RGBA")
    closed_im = Image.open(FRAMES_DIR / "closed.png").convert("RGBA")

    w, h = open_im.size
    cat_mask = make_cat_split_mask(w, h)
    # Dilate cat mask slightly when erasing from girl layer so zero 1px ghost rim remains
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    cat_erase = cv2.dilate(cat_mask, kernel, iterations=1)
    cat_erase = cv2.GaussianBlur(cat_erase, (5, 5), 1.0)
    # Protect Mashiro's hair/sleeve left of x=446
    xx_grid = np.arange(w, dtype=np.float32)[None, :]
    protect_girl = np.clip((xx_grid - 442.0) / 10.0, 0.0, 1.0)
    girl_mask = 1.0 - np.clip(cat_erase * 1.4, 0.0, 1.0) * protect_girl

    # Extract girl-only frames (same bbox width trimmed tightly without cat)
    open_np = np.asarray(open_im, dtype=np.uint8)
    girl_alpha = np.clip(open_np[:, :, 3].astype(np.float32) * girl_mask, 0, 255).astype(np.uint8)
    ys_g, xs_g = np.where(girl_alpha > 8)
    gx0, gy0 = max(0, int(xs_g.min()) - 4), max(0, int(ys_g.min()) - 4)
    gx1, gy1 = min(w, int(xs_g.max()) + 5), min(h, int(ys_g.max()) + 5)

    for name, fim in [("girl_open.png", open_im), ("girl_half.png", half_im), ("girl_closed.png", closed_im)]:
        arr = np.asarray(fim, dtype=np.uint8).copy()
        arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * girl_mask, 0, 255).astype(np.uint8)
        Image.fromarray(arr[gy0:gy1, gx0:gx1], mode="RGBA").save(LAYERS_DIR / name)

    # Extract cat-only layer with clean padding for squash/bounce & ear-twitch
    cat_np = open_np.copy()
    cat_np[:, :, 3] = np.clip(cat_np[:, :, 3].astype(np.float32) * cat_mask, 0, 255).astype(np.uint8)
    ys_c, xs_c = np.where(cat_np[:, :, 3] > 8)
    pad = 8
    cx0, cy0 = max(0, int(xs_c.min()) - pad), max(0, int(ys_c.min()) - pad)
    cx1, cy1 = min(w, int(xs_c.max()) + pad + 1), min(h, int(ys_c.max()) + pad + 1)

    cat_open_np = cat_np[cy0:cy1, cx0:cx1].copy()
    cat_happy_np = draw_cat_happy(cat_open_np, cx0, cy0)
    cat_ear_np = draw_cat_ear_twitch(cat_open_np, cx0, cy0)

    Image.fromarray(cat_open_np, mode="RGBA").save(LAYERS_DIR / "cat_open.png")
    Image.fromarray(cat_happy_np, mode="RGBA").save(LAYERS_DIR / "cat_happy.png")
    Image.fromarray(cat_ear_np, mode="RGBA").save(LAYERS_DIR / "cat_ear.png")

    meta = {
        "full_size": [w, h],
        "girl_box": [gx0, gy0, gx1, gy1],
        "cat_box": [cx0, cy0, cx1, cy1],
        "cat_rel_to_girl": [cx0 - gx0, cy0 - gy0],
    }
    (LAYERS_DIR / "layers_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("[OK] Split Mashiro layers:", meta)

    # Build visual check sheet (girl alone + 3x zoomed cat open / happy / ear-twitch)
    cw, ch = cat_open_np.shape[1], cat_open_np.shape[0]
    sc = 2
    sheet_w = max(gx1 - gx0 + 40, (cw * sc + 20) * 3 + 20)
    sheet_h = (gy1 - gy0) + ch * sc + 80
    sheet = Image.new("RGBA", (sheet_w, sheet_h), (48, 50, 58, 255))
    d = ImageDraw.Draw(sheet)

    girl_only = Image.open(LAYERS_DIR / "girl_open.png")
    d.text((20, 8), "GIRL LAYER (Quiet Resting)", fill=(246, 241, 238, 255))
    sheet.alpha_composite(girl_only, (20, 28))

    cat_y = (gy1 - gy0) + 46
    for idx, (lbl, arr) in enumerate([
        ("CAT OPEN", cat_open_np),
        ("CAT HAPPY (^ ^)", cat_happy_np),
        ("CAT EAR TWITCH", cat_ear_np),
    ]):
        im_c = Image.fromarray(arr, mode="RGBA").resize((cw * sc, ch * sc), Image.Resampling.LANCZOS)
        ox = 20 + idx * (cw * sc + 20)
        d.text((ox, cat_y - 18), lbl, fill=(244, 201, 208, 255))
        sheet.alpha_composite(im_c, (ox, cat_y))

    sheet.convert("RGB").save(PREVIEW_DIR / "mashiro_layers_check.png")
    print("[OK] Saved preview/mashiro_layers_check.png")


if __name__ == "__main__":
    main()
