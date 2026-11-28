"""
Build clean, high-DPI anti-aliased corner decoration stickers for the 3 installed themes
matching their original design prototypes:
  - mashiro_light : top-left delicate mini polaroid + soft sakura blossom
  - emilia_frost  : top-left crystalline snowflake + frost aura wisp
  - chino_cafe    : left-edge delicate mini bunny + tiny latte cup emblem
"""

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

BASE_DIR = Path(__file__).resolve().parent.parent


def build_mashiro_decor(out_path: Path):
    """Mini tilted soft sky polaroid + delicate 5-petal white-pink blossom (4x supersampled)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ss = 4
    w, h = 52 * ss, 52 * ss
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # 1. Tiny soft tilted sky polaroid card behind blossom (matches 01_mashiro_target.jpg)
    card = Image.new("RGBA", (26 * ss, 28 * ss), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle([2 * ss, 2 * ss, 24 * ss, 26 * ss], radius=2 * ss, fill=(252, 249, 247, 230), outline=(228, 218, 214, 210), width=ss)
    cd.rectangle([4 * ss, 4 * ss, 22 * ss, 19 * ss], fill=(198, 212, 226, 205))
    cd.rectangle([4 * ss, 13 * ss, 22 * ss, 19 * ss], fill=(238, 232, 236, 175))
    card_rot = card.rotate(16, resample=Image.Resampling.BICUBIC, expand=True)
    im.alpha_composite(card_rot, (14 * ss, 3 * ss))

    # 2. Delicate 5-petal warm-white / pale-sakura blossom in foreground
    d = ImageDraw.Draw(im)
    cx, cy = 20 * ss, 27 * ss
    for k in range(5):
        ang = -math.pi / 2 + k * (2 * math.pi / 5)
        px = cx + math.cos(ang) * 9.5 * ss
        py = cy + math.sin(ang) * 9.5 * ss
        r = 6.8 * ss
        d.ellipse([px - r, py - r, px + r, py + r], fill=(255, 250, 249, 242), outline=(240, 206, 214, 190), width=max(1, ss // 2))
    # Soft blush center + tiny golden stamen dots
    r_c = 4.2 * ss
    d.ellipse([cx - r_c, cy - r_c, cx + r_c, cy + r_c], fill=(246, 212, 220, 235))
    for k in range(5):
        ang = k * (2 * math.pi / 5)
        sx = cx + math.cos(ang) * 2.4 * ss
        sy = cy + math.sin(ang) * 2.4 * ss
        d.ellipse([sx - 1.1 * ss, sy - 1.1 * ss, sx + 1.1 * ss, sy + 1.1 * ss], fill=(238, 204, 152, 240))

    final = im.resize((52, 52), Image.Resampling.LANCZOS)
    final.save(out_path)
    return final


def build_emilia_decor(out_path: Path):
    """Translucent 6-point ice-blue/lilac frost crystal emblem (4x supersampled)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ss = 4
    w, h = 44 * ss, 44 * ss
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # Soft icy glow base
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([8 * ss, 8 * ss, 36 * ss, 36 * ss], fill=(192, 212, 255, 85))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(4 * ss)))

    d = ImageDraw.Draw(im)
    cx, cy = 22 * ss, 22 * ss
    r_main = 15 * ss
    for k in range(6):
        ang = k * math.pi / 3.0 - math.pi / 6.0
        ex, ey = cx + math.cos(ang) * r_main, cy + math.sin(ang) * r_main
        d.line([(cx, cy), (ex, ey)], fill=(236, 242, 255, 235), width=int(1.6 * ss))
        # Tiny crystalline side branches
        for frac, blen in [(0.52, 4.8 * ss), (0.76, 3.2 * ss)]:
            bx, by = cx + math.cos(ang) * r_main * frac, cy + math.sin(ang) * r_main * frac
            for side in (-1, 1):
                bang = ang + side * (math.pi / 3.2)
                d.line([(bx, by), (bx + math.cos(bang) * blen, by + math.sin(bang) * blen)], fill=(208, 224, 255, 215), width=int(1.1 * ss))

    # Lilac-white jewel center
    d.ellipse([cx - 3.5 * ss, cy - 3.5 * ss, cx + 3.5 * ss, cy + 3.5 * ss], fill=(216, 198, 252, 235), outline=(255, 255, 255, 240), width=ss)
    final = im.resize((44, 44), Image.Resampling.LANCZOS)
    final.save(out_path)
    return final


def build_chino_decor(out_path: Path):
    """Minimalist pastel bunny silhouette + tiny coffee cup emblem (matches 03_chino_target.jpg left edge)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ss = 4
    w, h = 28 * ss, 46 * ss
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    # Top: cute minimal creamy-beige bunny head silhouette
    col_b = (214, 200, 186, 215)
    d.ellipse([7 * ss, 3 * ss, 12.5 * ss, 14 * ss], fill=col_b)
    d.ellipse([15.5 * ss, 3 * ss, 21 * ss, 14 * ss], fill=col_b)
    d.ellipse([6 * ss, 10 * ss, 22 * ss, 21.5 * ss], fill=col_b)
    # Tiny inner sky-blue starlet accent on right ear
    d.ellipse([17.5 * ss, 6 * ss, 19.2 * ss, 10 * ss], fill=(248, 242, 236, 200))

    # Bottom: tiny warm coffee cup silhouette
    col_c = (196, 180, 166, 215)
    d.rounded_rectangle([7 * ss, 28 * ss, 20 * ss, 38.5 * ss], radius=3.5 * ss, fill=col_c)
    d.arc([17.5 * ss, 29.5 * ss, 23.5 * ss, 36.5 * ss], start=-90, end=90, fill=col_c, width=int(1.6 * ss))
    d.line([(6 * ss, 40.5 * ss), (21 * ss, 40.5 * ss)], fill=col_c, width=int(1.6 * ss))

    final = im.resize((28, 46), Image.Resampling.LANCZOS)
    final.save(out_path)
    return final


def main():
    m = build_mashiro_decor(BASE_DIR / "themes" / "mashiro_light" / "assets" / "decor" / "left_blossom.png")
    e = build_emilia_decor(BASE_DIR / "themes" / "emilia_frost" / "assets" / "decor" / "left_frost_crystal.png")
    c = build_chino_decor(BASE_DIR / "themes" / "chino_cafe" / "assets" / "decor" / "left_cafe_emblem.png")

    # Save quick side-by-side preview strip on dark + light backgrounds
    strip = Image.new("RGBA", (260, 140), (46, 48, 58, 255))
    d = ImageDraw.Draw(strip)
    d.rectangle([0, 70, 260, 140], fill=(246, 241, 238, 255))
    for idx, im in enumerate([m, e, c]):
        ox = 22 + idx * 82
        strip.alpha_composite(im, (ox, 10))
        strip.alpha_composite(im, (ox, 80))
    strip.convert("RGB").save(BASE_DIR / "preview" / "decorations_check.png")
    print("[OK] Built all 3 theme corner decoration stickers!")


if __name__ == "__main__":
    main()
