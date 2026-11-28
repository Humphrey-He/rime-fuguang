"""
Generic Reusable Asset Builder for Weasel Anime Overlay Skins
Reads `asset_pipeline` + `weasel.colors_rgba` from any `themes/<id>/theme.json`:
  1. Segments main character via local ONNX model (isnet-anime / rmbg / u2netp) + guided filter
  2. Unions optional crisp sidekick silhouettes (`extra_polygons`, e.g., cat / Puck)
  3. Decontaminates bright background fringe for clean display on both light & dark apps
  4. Generates natural 3-stage blinking frames (open / half / closed)
  5. Outputs 3 visual verification previews into `themes/<id>/preview/`

Usage:
    python scripts/make_assets.py themes/emilia_frost/theme.json
"""

import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageFilter

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE_DIR / "assets" / "models"


def detect_model() -> tuple[str, Path]:
    for kind, fname, min_sz in [
        ("isnet", "isnet-anime.onnx", 50_000_000),
        ("rmbg", "rmbg14_q8.onnx", 20_000_000),
        ("u2netp", "u2netp.onnx", 3_000_000),
    ]:
        p = MODEL_DIR / fname
        if p.is_file() and p.stat().st_size > min_sz:
            return kind, p
    raise FileNotFoundError(f"No ONNX segmentation model found in {MODEL_DIR}")


def run_seg_model(pil_rgb: Image.Image, sess: ort.InferenceSession, kind: str) -> np.ndarray:
    orig_w, orig_h = pil_rgb.size
    if kind in ("isnet", "rmbg"):
        resized = pil_rgb.resize((1024, 1024), Image.Resampling.LANCZOS)
        arr = (np.asarray(resized, dtype=np.float32) / 255.0 - 0.5) / 1.0
    else:
        resized = pil_rgb.resize((320, 320), Image.Resampling.LANCZOS)
        arr = np.asarray(resized, dtype=np.float32)
        mx = float(arr.max())
        if mx > 0:
            arr = arr / mx
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        arr = (arr - mean) / std

    inp = np.transpose(arr, (2, 0, 1))[None, :, :, :].astype(np.float32)
    out = sess.run(None, {sess.get_inputs()[0].name: inp})[0]
    mask = np.squeeze(out).astype(np.float32)
    mn, mx = float(mask.min()), float(mask.max())
    if mx > mn:
        mask = (mask - mn) / (mx - mn)
    mask_u8 = np.clip(mask * 255.0, 0, 255).astype(np.uint8)
    mask_resized = cv2.resize(mask_u8, (orig_w, orig_h), interpolation=cv2.INTER_LANCZOS4)
    return mask_resized.astype(np.float32) / 255.0


def guided_filter_gray(guide: np.ndarray, src: np.ndarray, radius: int = 5, eps: float = 3e-4) -> np.ndarray:
    ksize = (2 * radius + 1, 2 * radius + 1)
    mean_I = cv2.boxFilter(guide, cv2.CV_32F, ksize)
    mean_p = cv2.boxFilter(src, cv2.CV_32F, ksize)
    corr_I = cv2.boxFilter(guide * guide, cv2.CV_32F, ksize)
    corr_Ip = cv2.boxFilter(guide * src, cv2.CV_32F, ksize)
    var_I = corr_I - mean_I * mean_I
    cov_Ip = corr_Ip - mean_I * mean_p
    a = cov_Ip / (var_I + eps)
    b = mean_p - a * mean_I
    mean_a = cv2.boxFilter(a, cv2.CV_32F, ksize)
    mean_b = cv2.boxFilter(b, cv2.CV_32F, ksize)
    return np.clip(mean_a * guide + mean_b, 0.0, 1.0)


def build_polygon_mask(w: int, h: int, polys: list, gray_guide: np.ndarray) -> np.ndarray:
    if not polys:
        return np.zeros((h, w), dtype=np.float32)
    ss = 4
    hi = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(hi)
    for pts in polys:
        d.polygon([(int(x * ss), int(y * ss)) for x, y in pts], fill=255)
    lo = hi.resize((w, h), Image.Resampling.LANCZOS)
    m = np.asarray(lo, dtype=np.float32) / 255.0
    m = cv2.GaussianBlur(m, (3, 3), 0.7)
    snapped = guided_filter_gray(gray_guide, m, radius=3, eps=4e-4)
    return np.clip(0.55 * m + 0.45 * snapped, 0.0, 1.0)


def decontaminate_fringe(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    out = rgb.astype(np.float32).copy()
    core = (alpha > 0.85).astype(np.float32)
    num = cv2.GaussianBlur(out * core[:, :, None], (9, 9), 2.5)
    den = cv2.GaussianBlur(core, (9, 9), 2.5) + 1e-5
    est_fg = num / den[:, :, None]
    fringe = np.clip((0.92 - alpha) / 0.87, 0.0, 1.0) * (alpha > 0.02).astype(np.float32)
    w_blend = (fringe * 0.65)[:, :, None]
    out = out * (1.0 - w_blend) + est_fg * w_blend
    return np.clip(out, 0, 255).astype(np.uint8)


def apply_eye_blink(img: np.ndarray, eye_cfg: dict, close_ratio: float):
    h_img, w_img, _ = img.shape
    x0, x1 = int(eye_cfg["x0"]), int(eye_cfg["x1"])
    xc = 0.5 * (x0 + x1)
    rx = 0.5 * (x1 - x0)
    y_top = float(eye_cfg["y_top"])
    y_bot = float(eye_cfg["y_bot"])
    arch_h = float(eye_cfg["arch_h"])
    tilt = float(eye_cfg["tilt"])

    skin_top = np.array(eye_cfg["skin_top"], dtype=np.float32)
    skin_mid = np.array(eye_cfg["skin_mid"], dtype=np.float32)
    lash_col = np.array(eye_cfg["lash_color"], dtype=np.float32)
    crease_col = np.array(eye_cfg["crease_color"], dtype=np.float32)

    cover_mask = np.zeros((h_img, w_img), dtype=np.float32)
    inpaint_u8 = np.zeros((h_img, w_img), dtype=np.uint8)

    for x in range(max(0, x0 - 6), min(w_img, x1 + 7)):
        t = (x - xc) / rx
        if abs(t) > 1.22:
            continue
        arch = max(0.0, 1.0 - min(1.0, t * t))
        y_shift = tilt * t
        y_u = y_top + y_shift - arch_h * arch - 3.5
        y_l = y_bot + y_shift + 2.0 * arch
        y_cut = (y_l + 2.5) if close_ratio >= 0.99 else (y_u + (y_l - y_u) * (close_ratio + 0.08))

        hx = min(1.0, max(0.0, (1.20 - abs(t)) / 0.26))
        for y in range(max(0, int(math.floor(y_u - 2))), min(h_img, int(math.ceil(y_cut + 2)))):
            if y < y_u:
                vy = max(0.0, 1.0 - (y_u - y) / 2.2)
            elif y <= y_cut:
                vy = 1.0
            else:
                vy = max(0.0, 1.0 - (y - y_cut) / 2.0)
            m = hx * vy
            if m > cover_mask[y, x]:
                cover_mask[y, x] = m
            if m > 0.35:
                inpaint_u8[y, x] = 255

    pad = 22
    ry0, ry1 = max(0, int(y_top - arch_h - abs(tilt) - pad)), min(h_img, int(y_bot + abs(tilt) + pad))
    rx0, rx1 = max(0, x0 - pad), min(w_img, x1 + pad)
    roi_bgr = cv2.cvtColor(img[ry0:ry1, rx0:rx1, :3], cv2.COLOR_RGB2BGR)
    roi_mask = inpaint_u8[ry0:ry1, rx0:rx1]
    inpainted_bgr = cv2.inpaint(roi_bgr, roi_mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
    inpainted_rgb = cv2.cvtColor(inpainted_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)

    out = img.astype(np.float32)
    for y in range(ry0, ry1):
        for x in range(rx0, rx1):
            m = cover_mask[y, x]
            if m <= 0.01:
                continue
            t = (x - xc) / rx
            arch = max(0.0, 1.0 - min(1.0, t * t))
            y_u = y_top + tilt * t - arch_h * arch - 3.5
            y_l = y_bot + tilt * t + 2.0 * arch
            vf = min(1.0, max(0.0, (y - y_u) / max(1.0, y_l - y_u)))
            skin_px = skin_top * (1.0 - vf) + skin_mid * vf
            inp_px = inpainted_rgb[y - ry0, x - rx0]
            fill_px = 0.58 * skin_px + 0.42 * inp_px
            out[y, x, :3] = out[y, x, :3] * (1.0 - m) + fill_px * m

    for x in range(max(0, x0 - 3), min(w_img, x1 + 4)):
        t = (x - xc) / rx
        if abs(t) > 1.02:
            continue
        arch = max(0.0, 1.0 - t * t)
        y_shift = tilt * t
        y_u = y_top + y_shift - arch_h * arch
        y_l = y_bot + y_shift + 1.5 * arch

        if close_ratio >= 0.99:
            y_lid = y_l - 3.0 + 2.5 * (t * t)
            thickness = 1.65 * (0.45 + 0.55 * arch)
            strength = 0.86
        else:
            y_lid = y_u + (y_l - y_u) * close_ratio
            thickness = 1.95 * (0.45 + 0.55 * arch)
            strength = 0.88

        hx = min(1.0, max(0.0, (1.02 - abs(t)) / 0.18))
        for y in range(max(0, int(y_lid - 5)), min(h_img, int(y_lid + 5))):
            d = abs(y - y_lid)
            if d < thickness + 1.4:
                w_l = math.exp(-0.5 * (d / max(0.55, thickness * 0.55)) ** 2) * hx * strength
                out[y, x, :3] = out[y, x, :3] * (1.0 - w_l) + lash_col * w_l

        if abs(t) < 0.72:
            y_cr = y_lid - (5.0 if close_ratio >= 0.99 else 4.0) - 1.0 * arch
            chx = min(1.0, (0.72 - abs(t)) / 0.24)
            for y in range(max(0, int(y_cr - 2)), min(h_img, int(y_cr + 3))):
                d = abs(y - y_cr)
                if d < 1.2:
                    wc = (1.0 - d / 1.2) * 0.22 * chx
                    out[y, x, :3] = out[y, x, :3] * (1.0 - wc) + crease_col * wc

    img[:, :, :3] = np.clip(out[:, :, :3], 0, 255).astype(np.uint8)


def hex_to_rgba_tuple(s: str, default=(246, 241, 238, 255)) -> tuple[int, int, int, int]:
    if not s:
        return default
    h = s.strip().lstrip("#")
    if h.lower().startswith("0x"):
        h = h[2:]
    if len(h) == 6:
        h += "FF"
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4, 6))


def make_checkerboard(w: int, h: int, tile: int = 16, c1=(48, 50, 58), c2=(66, 68, 78)) -> Image.Image:
    ys, xs = np.mgrid[0:h, 0:w]
    pat = ((xs // tile) + (ys // tile)) % 2
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[pat == 0] = c1
    img[pat == 1] = c2
    return Image.fromarray(img, mode="RGB")


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/make_assets.py themes/<id>/theme.json")
        sys.exit(1)

    theme_path = Path(sys.argv[1])
    if not theme_path.is_absolute():
        theme_path = BASE_DIR / theme_path
    with open(theme_path, "r", encoding="utf-8") as f:
        theme = json.load(f)

    theme_dir = theme_path.parent
    pipe = theme["asset_pipeline"]
    src_path = BASE_DIR / pipe["source_image"]
    assets_dir = theme_dir / "assets"
    frames_dir = assets_dir / "frames"
    preview_dir = theme_dir / "preview"
    frames_dir.mkdir(parents=True, exist_ok=True)
    preview_dir.mkdir(parents=True, exist_ok=True)

    kind, model_path = detect_model()
    print(f"[Seg] Theme={theme['id']} | Model={kind} ({model_path.name})")

    src_pil = Image.open(src_path).convert("RGB")
    w, h = src_pil.size
    src_np = np.asarray(src_pil, dtype=np.uint8)
    gray_guide = cv2.cvtColor(src_np, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0

    sess = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])

    # 1. Segment character (full + focused crop)
    mask_full = run_seg_model(src_pil, sess, kind)
    fx0, fy0, fx1, fy1 = pipe.get("focus_crop", [0, 0, w, h])
    mask_focus_crop = run_seg_model(src_pil.crop((fx0, fy0, fx1, fy1)), sess, kind)
    mask_focus = np.zeros((h, w), dtype=np.float32)
    mask_focus[fy0:fy1, fx0:fx1] = mask_focus_crop

    ramp_lo, ramp_hi = pipe.get("alpha_ramp", [0.40, 0.85])
    char_a = np.maximum(mask_full * 0.80, mask_focus)
    char_a = np.clip((char_a - ramp_lo) / max(0.05, ramp_hi - ramp_lo), 0.0, 1.0)
    char_a = guided_filter_gray(gray_guide, char_a, radius=4, eps=2.5e-4)
    char_a = np.clip((char_a - 0.14) / 0.70, 0.0, 1.0)

    yy, xx = np.mgrid[0:h, 0:w]

    # Optional top-right clutter exclusion
    if "top_right_exclude" in pipe:
        ex_x, ex_y = pipe["top_right_exclude"]
        rx_w = np.clip((xx - ex_x) / 10.0, 0.0, 1.0)
        ry_w = np.clip((ex_y - yy) / 10.0, 0.0, 1.0)
        char_a *= (1.0 - rx_w * ry_w)

    # Optional left fade [x_zero, x_full]
    if "left_fade" in pipe:
        lx0, lx1 = pipe["left_fade"]
        char_a *= np.clip((xx - lx0) / max(1.0, lx1 - lx0), 0.0, 1.0)

    # 2. Union extra sidekick / body polygons (cat / Puck / full upper body)
    extra_a = build_polygon_mask(w, h, pipe.get("extra_polygons", []), gray_guide)
    alpha = np.maximum(char_a, extra_a)

    # Optional bottom fade [y_zero, y_full] applied smoothly across combined silhouette
    if "bottom_fade" in pipe:
        by0, by1 = pipe["bottom_fade"]
        alpha *= np.clip((by0 - yy) / max(1.0, by0 - by1), 0.0, 1.0)

    # Remove tiny noise islands
    bin_mask = (alpha > 0.15).astype(np.uint8)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(bin_mask, connectivity=8)
    keep = np.zeros((h, w), dtype=np.uint8)
    for lbl in range(1, num_labels):
        if stats[lbl, cv2.CC_STAT_AREA] >= 200:
            keep[labels == lbl] = 1
    keep_soft = cv2.GaussianBlur(keep.astype(np.float32), (5, 5), 1.0)
    alpha = np.clip(alpha * np.clip(keep_soft * 1.4, 0.0, 1.0), 0.0, 1.0)

    clean_rgb = decontaminate_fringe(src_np, alpha)
    alpha_u8 = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    rgba_full = np.dstack([clean_rgb, alpha_u8])

    # Tight bounding box
    ys_nz, xs_nz = np.where(alpha_u8 > 8)
    pad = 6
    x0 = max(0, int(xs_nz.min()) - pad)
    y0 = max(0, int(ys_nz.min()) - pad)
    x1 = min(w, int(xs_nz.max()) + pad + 1)
    y1 = min(h, int(ys_nz.max()) + pad + 1)
    print(f"[Crop] Cutout bbox: ({x0}, {y0}) -> ({x1}, {y1}), size={x1-x0}x{y1-y0}")

    open_full = rgba_full.copy()
    half_full = rgba_full.copy()
    closed_full = rgba_full.copy()
    for eye_cfg in pipe.get("eyes", []):
        apply_eye_blink(half_full, eye_cfg, 0.56)
        apply_eye_blink(closed_full, eye_cfg, 1.0)

    open_im = Image.fromarray(open_full[y0:y1, x0:x1], mode="RGBA")
    half_im = Image.fromarray(half_full[y0:y1, x0:x1], mode="RGBA")
    closed_im = Image.fromarray(closed_full[y0:y1, x0:x1], mode="RGBA")

    open_im.save(assets_dir / "cutout.png")
    open_im.save(frames_dir / "open.png")
    half_im.save(frames_dir / "half.png")
    closed_im.save(frames_dir / "closed.png")

    # --- Previews ---
    cw, ch = open_im.size
    dark_bg = make_checkerboard(cw + 40, ch + 40, 16).convert("RGBA")
    dark_bg.alpha_composite(open_im, (20, 20))
    dark_bg.convert("RGB").save(preview_dir / "cutout_dark_check.png")

    # Mockup with theme's actual Weasel colors
    cols = theme["weasel"]["colors_rgba"]
    c_back = hex_to_rgba_tuple(cols.get("back_color"), (231, 224, 244, 245))
    c_border = hex_to_rgba_tuple(cols.get("border_color"), (207, 196, 235, 255))
    c_shadow = hex_to_rgba_tuple(cols.get("shadow_color"), (184, 166, 219, 185))
    c_hi_bg = hex_to_rgba_tuple(cols.get("hilited_candidate_back_color"), (191, 170, 242, 255))
    c_hi_bd = hex_to_rgba_tuple(cols.get("hilited_candidate_border_color"), (221, 212, 255, 255))

    sim_w, sim_h = 780, 320
    sim = Image.new("RGBA", (sim_w, sim_h), (242, 240, 248, 255))
    ImageDraw.Draw(sim).rectangle([sim_w // 2, 0, sim_w, sim_h], fill=(32, 34, 44, 255))

    card_x, card_y, card_w, card_h = 85, 195, 590, 66
    shadow = Image.new("RGBA", (sim_w, sim_h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [card_x, card_y + 5, card_x + card_w, card_y + card_h + 5],
        radius=20, fill=c_shadow
    )
    sim.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)))

    cd = ImageDraw.Draw(sim)
    cd.rounded_rectangle([card_x, card_y, card_x + card_w, card_y + card_h], radius=20, fill=c_back, outline=c_border, width=1)
    # Optional glow behind pill
    glow = Image.new("RGBA", (sim_w, sim_h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle([card_x + 12, card_y + 9, card_x + 132, card_y + card_h - 9], radius=16, fill=c_hi_bd)
    sim.alpha_composite(glow.filter(ImageFilter.GaussianBlur(5)))
    cd = ImageDraw.Draw(sim)
    cd.rounded_rectangle([card_x + 14, card_y + 11, card_x + 130, card_y + card_h - 11], radius=16, fill=c_hi_bg, outline=c_hi_bd, width=1)

    ov = theme.get("overlay", {})
    scale = float(ov.get("scale", 0.45))
    ox = int(ov.get("offset_x", 0))
    oy = int(ov.get("offset_y", 24))
    m_scaled = open_im.resize((int(cw * scale), int(ch * scale)), Image.Resampling.LANCZOS)
    mx = card_x + card_w - m_scaled.width + ox
    my = card_y - m_scaled.height + oy
    sim.alpha_composite(m_scaled, (mx, my))
    sim.convert("RGB").save(preview_dir / "mockup.png")

    # 2x blink strip
    fb = pipe.get("face_preview_box")
    if fb:
        fx_rel0, fy_rel0 = max(0, fb[0] - x0), max(0, fb[1] - y0)
        fx_rel1, fy_rel1 = min(cw, fb[2] - x0), min(ch, fb[3] - y0)
        strip_w = (fx_rel1 - fx_rel0) * 2
        strip_h = (fy_rel1 - fy_rel0) * 2
        blink_strip = Image.new("RGB", (strip_w * 3 + 20, strip_h + 30), c_back[:3])
        bd = ImageDraw.Draw(blink_strip)
        for idx, (lbl, fim) in enumerate([("OPEN", open_im), ("HALF", half_im), ("CLOSED", closed_im)]):
            crop_f = fim.crop((fx_rel0, fy_rel0, fx_rel1, fy_rel1)).resize((strip_w, strip_h), Image.Resampling.LANCZOS)
            bg_cell = Image.new("RGBA", (strip_w, strip_h), (*c_back[:3], 255))
            bg_cell.alpha_composite(crop_f)
            px = idx * (strip_w + 10)
            blink_strip.paste(bg_cell.convert("RGB"), (px, 25))
            bd.text((px + 8, 5), lbl, fill=(78, 62, 110))
        blink_strip.save(preview_dir / "blink_frames_check.png")

    print(f"[OK] Built assets & previews for {theme['id']}!")


if __name__ == "__main__":
    main()
