"""
Render realistic high-DPI 2-layer card (inline_preedit: false) previews for all 3 themes
with preedit row, candidate row, 1st-pill highlight, left corner decoration sticker,
and perched character + pet so visual balance can be inspected and fine-tuned.
"""

import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent


def parse_rgba(val, default=(246, 241, 238, 255)):
    s = str(val).strip().lstrip("#")
    if s.lower().startswith("0x"):
        s = s[2:]
    if len(s) == 6:
        s += "FF"
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4, 6))


def load_font(size: int, bold: bool = False):
    for p in ([r"C:\Windows\Fonts\msyhbd.ttc"] if bold else []) + [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\segoeui.ttf",
    ]:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


SAMPLE_TEXTS = {
    "mashiro_light": ("zhen'bai", ["真白", "真白酱", "真白色", "真白的", "真白了"]),
    "emilia_frost": ("ai'mi'li'ya", ["爱蜜莉雅", "爱米莉亚", "艾米莉亚", "艾蜜莉雅", "爱美莉娅"]),
    "chino_cafe": ("xiang'feng'zhi'nai", ["香风智乃", "智乃", "香风", "咖啡", "兔子", "轻小说"]),
}


def render_theme_double_card(tid: str) -> Image.Image:
    tpath = BASE_DIR / "themes" / tid / "theme.json"
    theme = json.loads(tpath.read_text(encoding="utf-8"))
    cols = theme["weasel"]["colors_rgba"]
    ov = theme["overlay"]

    c_back = parse_rgba(cols["back_color"])
    c_border = parse_rgba(cols["border_color"])
    c_shadow = parse_rgba(cols["shadow_color"])
    c_text = parse_rgba(cols["text_color"])
    c_label = parse_rgba(cols["label_color"])
    c_cand = parse_rgba(cols["candidate_text_color"])
    c_hi_txt = parse_rgba(cols["hilited_candidate_text_color"])
    c_hi_bg = parse_rgba(cols["hilited_candidate_back_color"])
    c_hi_bd = parse_rgba(cols["hilited_candidate_border_color"])

    w_img, h_img = 820, 310
    canvas = Image.new("RGBA", (w_img, h_img), (244, 241, 246, 255))
    # Right half dark IDE background to inspect edge cleanliness on both light & dark!
    ImageDraw.Draw(canvas).rectangle([w_img // 2, 0, w_img, h_img], fill=(34, 36, 46, 255))

    # Realistic 2-layer Weasel card dimensions (125% DPI: ~620 x 92 px)
    card_x, card_y, card_w, card_h = 90, 178, 640, 92
    card_r = card_x + card_w
    card_b = card_y + card_h

    # Card soft drop shadow
    sh_im = Image.new("RGBA", (w_img, h_img), (0, 0, 0, 0))
    ImageDraw.Draw(sh_im).rounded_rectangle([card_x, card_y + 5, card_r, card_b + 5], radius=20, fill=c_shadow)
    canvas.alpha_composite(sh_im.filter(ImageFilter.GaussianBlur(10)))

    # Card body
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([card_x, card_y, card_r, card_b], radius=20, fill=c_back, outline=c_border, width=1)

    f_pre = load_font(15)
    f_cand = load_font(16)
    f_lbl = load_font(14)

    preedit, cands = SAMPLE_TEXTS.get(tid, ("pin'yin", ["候选一", "候选二", "候选三"]))

    # Row 1: Preedit pinyin + subtle cursor
    d.text((card_x + 20, card_y + 13), preedit, font=f_pre, fill=c_text)
    pre_w = d.textbbox((0, 0), preedit, font=f_pre)[2]
    d.line([(card_x + 23 + pre_w, card_y + 14), (card_x + 23 + pre_w, card_y + 32)], fill=c_hi_bg, width=2)

    # Row 2: Candidates + 1st pill highlight
    first_txt = f"1  {cands[0]}"
    fb = d.textbbox((0, 0), first_txt, font=f_cand)
    pill_w = (fb[2] - fb[0]) + 28
    pill_l, pill_t, pill_r, pill_b = card_x + 14, card_b - 46, card_x + 14 + pill_w, card_b - 10
    d.rounded_rectangle([pill_l, pill_t, pill_r, pill_b], radius=15, fill=c_hi_bg, outline=c_hi_bd, width=1)
    d.text((pill_l + 14, pill_t + 6), first_txt, font=f_cand, fill=c_hi_txt)

    cx_cur = pill_r + 24
    for idx, word in enumerate(cands[1:], start=2):
        d.text((cx_cur, pill_t + 8), str(idx), font=f_lbl, fill=c_label)
        d.text((cx_cur + 14, pill_t + 6), word, font=f_cand, fill=c_cand)
        wb = d.textbbox((0, 0), word, font=f_cand)
        cx_cur += 14 + (wb[2] - wb[0]) + 24
        if cx_cur > card_r - 70:
            break

    # Page arrows on bottom right
    d.text((card_r - 48, pill_t + 7), "<  >", font=f_lbl, fill=c_label)

    # Corner decoration stickers
    for dec in ov.get("decorations", []):
        dp = BASE_DIR / dec["image"]
        if dp.is_file():
            dim = Image.open(dp).convert("RGBA")
            sc = float(dec.get("scale", 1.0))
            if abs(sc - 1.0) > 0.02:
                dim = dim.resize((int(dim.width * sc), int(dim.height * sc)), Image.Resampling.LANCZOS)
            op = float(dec.get("opacity", 1.0))
            if op < 0.99:
                dim.putalpha(dim.getchannel("A").point(lambda v: int(v * op)))
            anc = dec.get("anchor", "top_left")
            ox, oy = int(dec.get("offset_x", 0)), int(dec.get("offset_y", 0))
            if anc == "bottom_left":
                dx, dy = card_x + ox, card_b - dim.height + oy
            elif anc == "left_center":
                dx, dy = card_x + ox, (card_y + card_b - dim.height) // 2 + oy
            else:
                dx, dy = card_x + ox, card_y + oy
            canvas.alpha_composite(dim, (dx, dy))

    # Perched Character + Pet (note: in overlay.py target_rect includes 12px shadow pad around visible card!)
    shadow_pad = int(ov.get("weasel_shadow_pad", 12))
    target_top = card_y - shadow_pad
    target_right = card_r + shadow_pad

    char_im = Image.open(BASE_DIR / ov["frames"]["open"]).convert("RGBA")
    scale = float(ov.get("scale", 0.54))
    c_scaled = char_im.resize((int(char_im.width * scale), int(char_im.height * scale)), Image.Resampling.LANCZOS)
    mx = target_right - c_scaled.width + int(ov.get("offset_x", -12))
    my = target_top - c_scaled.height + int(ov.get("offset_y", 52))
    canvas.alpha_composite(c_scaled, (mx, my))

    out_p = BASE_DIR / "themes" / tid / "preview" / "double_card_mockup.png"
    rgb = canvas.convert("RGB")
    rgb.save(out_p)
    # Also update mockup.png used by Weasel settings preview!
    rgb.save(BASE_DIR / "themes" / tid / "preview" / "mockup.png")
    return rgb


def main():
    imgs = [render_theme_double_card(t) for t in ("mashiro_light", "emilia_frost", "chino_cafe")]
    # Stack all 3 into one master overview sheet for instant side-by-side comparison
    w, h = imgs[0].size
    sheet = Image.new("RGB", (w, h * 3), (244, 241, 246))
    for i, im in enumerate(imgs):
        sheet.paste(im, (0, i * h))
    sheet.save(BASE_DIR / "preview" / "all_double_cards_overview.png")
    print("[OK] Rendered all 3 double-card mockups -> preview/all_double_cards_overview.png")


if __name__ == "__main__":
    main()
