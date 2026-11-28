"""
Build crisp-bottom-trimmed Emilia + Puck layers for `emilia_refined` (cloned from emilia_frost).
Removes the 50px smoky lower fade so Emilia's shoulders/arms & collar crystal sit FLUSH
with a razor-clean anti-aliased edge right on top of the candidate card's 1px top border!
"""

import json
import shutil
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_THEME = BASE_DIR / "themes" / "emilia_frost"
DST_THEME = BASE_DIR / "themes" / "emilia_refined"


def crisp_bottom_crop(im: Image.Image, cut_y: int) -> Image.Image:
    """Slice cleanly at cut_y with a tiny 2px anti-aliased bevel — zero smoky haze!"""
    arr = np.asarray(im.convert("RGBA"), dtype=np.uint8).copy()
    cut_y = min(cut_y, arr.shape[0])
    out = arr[:cut_y, :, :].copy()
    # 2px clean anti-aliased bottom edge
    if cut_y >= 3:
        out[-1, :, 3] = (out[-1, :, 3].astype(np.float32) * 0.45).astype(np.uint8)
        out[-2, :, 3] = (out[-2, :, 3].astype(np.float32) * 0.85).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def main():
    fdir = DST_THEME / "assets" / "frames"
    ldir = DST_THEME / "assets" / "layers"
    pdir = DST_THEME / "preview"
    fdir.mkdir(parents=True, exist_ok=True)
    ldir.mkdir(parents=True, exist_ok=True)
    pdir.mkdir(parents=True, exist_ok=True)

    # In emilia_frost open.png (434x346, origin y0=64):
    #   chin hands & purple crystal collar sit cleanly at local y=200..286;
    #   smoky bottom fade started around y=294..346.
    #   Cutting crisply at local y=286 removes 100% of the smoky fade while keeping
    #   hands, shoulders, purple ribbon, crystal brooch, and full Puck (y=154..263) intact!
    CUT_Y = 286

    for fname in ("open.png", "half.png", "closed.png"):
        im = Image.open(SRC_THEME / "assets" / "frames" / fname).convert("RGBA")
        trimmed = crisp_bottom_crop(im, CUT_Y)
        trimmed.save(fdir / fname)
        if fname == "open.png":
            trimmed.save(DST_THEME / "assets" / "cutout.png")

    for gname in ("girl_open.png", "girl_half.png", "girl_closed.png"):
        im = Image.open(SRC_THEME / "assets" / "layers" / gname).convert("RGBA")
        # girl_box started at y=2 inside open.png -> corresponding cut_y is CUT_Y - 2
        crisp_bottom_crop(im, CUT_Y - 2).save(ldir / gname)

    for cname in ("cat_open.png", "cat_happy.png", "cat_ear.png"):
        shutil.copy2(SRC_THEME / "assets" / "layers" / cname, ldir / cname)

    src_meta = json.loads((SRC_THEME / "assets" / "layers" / "layers_meta.json").read_text(encoding="utf-8"))
    meta = {
        "full_size": [src_meta["full_size"][0], CUT_Y],
        "girl_box": [src_meta["girl_box"][0], src_meta["girl_box"][1], src_meta["girl_box"][2], CUT_Y],
        "cat_box": src_meta["cat_box"],
        "cat_rel_to_girl": src_meta["cat_rel_to_girl"],
    }
    (ldir / "layers_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("[OK] Built crisp-bottom emilia_refined layers:", meta)

    # Render realistic preview mockup comparing against dark & light desktop
    theme = json.loads((DST_THEME / "theme.json").read_text(encoding="utf-8"))
    cols = theme["weasel"]["colors_rgba"]
    ov = theme["overlay"]

    def rgba(s):
        s = s.lstrip("#")
        if len(s) == 6:
            s += "FF"
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4, 6))

    w_img, h_img = 820, 300
    canvas = Image.new("RGBA", (w_img, h_img), (244, 242, 248, 255))
    ImageDraw.Draw(canvas).rectangle([w_img // 2, 0, w_img, h_img], fill=(32, 34, 44, 255))

    card_x, card_y, card_w, card_h = 90, 174, 620, 86
    card_r, card_b = card_x + card_w, card_y + card_h

    # Light purple shadow (radius=6, offset_y=3)
    sh = Image.new("RGBA", (w_img, h_img), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([card_x, card_y + 3, card_r, card_b + 3], radius=16, fill=rgba(cols["shadow_color"]))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))

    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([card_x, card_y, card_r, card_b], radius=16, fill=rgba(cols["back_color"]), outline=rgba(cols["border_color"]), width=1)

    try:
        f_pre = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)
        f_cand = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 15)
        f_lbl = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 12)
    except Exception:
        f_pre = f_cand = f_lbl = ImageFont.load_default()

    # Row 1 preedit
    d.text((card_x + 15, card_y + 11), "ai'mi'li'ya", font=f_pre, fill=rgba(cols["hilited_text_color"]))

    # Row 2 candidates + concentric 10px pill with 30% #9D8AE6 glow shadow!
    pill_l, pill_t, pill_r, pill_b = card_x + 12, card_b - 42, card_x + 118, card_b - 10
    glow = Image.new("RGBA", (w_img, h_img), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle([pill_l, pill_t + 2, pill_r, pill_b + 2], radius=10, fill=rgba(cols["hilited_candidate_shadow_color"]))
    canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(5)))

    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([pill_l, pill_t, pill_r, pill_b], radius=10, fill=rgba(cols["hilited_candidate_back_color"]))
    d.text((pill_l + 11, pill_t + 7), "1", font=f_lbl, fill=rgba(cols["hilited_label_color"]))
    d.text((pill_l + 24, pill_t + 5), "爱蜜莉雅", font=f_cand, fill=rgba(cols["hilited_candidate_text_color"]))

    cx = pill_r + 18
    for idx, word in enumerate(["爱米莉亚", "艾米莉亚", "艾蜜莉雅", "爱美莉娅"], start=2):
        d.text((cx, pill_t + 8), str(idx), font=f_lbl, fill=rgba(cols["label_color"]))
        d.text((cx + 12, pill_t + 5), word, font=f_cand, fill=rgba(cols["candidate_text_color"]))
        cx += 12 + d.textbbox((0, 0), word, font=f_cand)[2] + 18

    d.text((card_r - 40, card_y + 11), "<  >", font=f_lbl, fill=rgba(cols["nextpage_color"]))

    # Flush perched Emilia + Puck (scale=0.44, crisp bottom aligned directly onto card_y!)
    shadow_pad = int(ov["weasel_shadow_pad"])
    char_im = Image.open(fdir / "open.png").convert("RGBA")
    sc = float(ov["scale"])
    c_sc = char_im.resize((int(char_im.width * sc), int(char_im.height * sc)), Image.Resampling.LANCZOS)
    mx = (card_r + shadow_pad) - c_sc.width + int(ov["offset_x"])
    my = (card_y - shadow_pad) - c_sc.height + int(ov["offset_y"])
    canvas.alpha_composite(c_sc, (mx, my))

    out = canvas.convert("RGB")
    out.save(pdir / "double_card_mockup.png")
    out.save(pdir / "mockup.png")
    print("[OK] Saved emilia_refined preview mockup!")


if __name__ == "__main__":
    main()
