"""
100% Data-Driven Multi-Theme Visual FX Engine for Weasel Skins.
All colors, labels, particle shapes/colors, and feature switches can be defined
declaratively inside each theme's `theme.json` (`overlay.fx`) with zero Python changes.
Accepts `#RRGGBB`, `#RRGGBBAA`, or `[R, G, B, A]` color values.
"""

import math
import random
from PIL import Image, ImageDraw, ImageFilter, ImageFont


def parse_rgba(val, default=(255, 255, 255, 255)) -> tuple[int, int, int, int]:
    if val is None:
        return default
    if isinstance(val, (list, tuple)) and len(val) in (3, 4):
        r, g, b = int(val[0]), int(val[1]), int(val[2])
        a = int(val[3]) if len(val) == 4 else 255
        return (r, g, b, a)
    if isinstance(val, str):
        s = val.strip().lstrip("#")
        if s.lower().startswith("0x"):
            s = s[2:]
        if len(s) == 6:
            s += "FF"
        if len(s) == 8:
            return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4, 6))
    return default


def _load_ui_font(size: int = 11):
    for p in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\segoeui.ttf",
    ):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _make_petal_sprite(size: int = 14, col=(248, 210, 222, 225)) -> Image.Image:
    ss = 2
    im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.ellipse([w * 0.22, h * 0.12, w * 0.78, h * 0.88], fill=col)
    d.polygon([(w * 0.44, h * 0.10), (w * 0.50, h * 0.26), (w * 0.56, h * 0.10)], fill=(0, 0, 0, 0))
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _make_snowflake_sprite(size: int = 14, col=(234, 238, 255, 225)) -> Image.Image:
    ss = 2
    im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = (size * ss) / 2.0
    r = c * 0.78
    for k in range(3):
        ang = k * math.pi / 3.0
        dx, dy = math.cos(ang) * r, math.sin(ang) * r
        d.line([(c - dx, c - dy), (c + dx, c + dy)], fill=col, width=2)
    d.ellipse([c - 2.5, c - 2.5, c + 2.5, c + 2.5], fill=col)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _make_starlet_sprite(size: int = 13, col=(165, 204, 242, 230)) -> Image.Image:
    ss = 2
    im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = (size * ss) / 2.0
    r1, r2 = c * 0.82, c * 0.24
    pts = []
    for k in range(8):
        ang = k * math.pi / 4.0
        rr = r1 if k % 2 == 0 else r2
        pts.append((c + math.cos(ang) * rr, c + math.sin(ang) * rr))
    d.polygon(pts, fill=col)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _make_mini_bunny_sprite(size: int = 15, col=(255, 250, 244, 220)) -> Image.Image:
    ss = 2
    im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.ellipse([w * 0.24, h * 0.12, w * 0.44, h * 0.56], fill=col)
    d.ellipse([w * 0.56, h * 0.12, w * 0.76, h * 0.56], fill=col)
    d.ellipse([w * 0.18, h * 0.40, w * 0.82, h * 0.86], fill=col)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _make_steam_curl_sprite(size: int = 20, col=(255, 252, 246, 155)) -> Image.Image:
    ss = 2
    im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = im.size
    pts = [(w * 0.5 + math.sin((i / 13.0) * math.pi * 1.8) * (w * 0.16), h * (0.86 - (i / 13.0) * 0.72)) for i in range(14)]
    d.line(pts, fill=col, width=4, joint="curve")
    return im.filter(ImageFilter.GaussianBlur(2.4)).resize((size, size), Image.Resampling.LANCZOS)


def _make_dust_sprite(size: int = 11, col=(255, 249, 245, 235)) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([3, 3, size - 4, size - 4], fill=col)
    return im.filter(ImageFilter.GaussianBlur(1.4))


def _make_heart_sprite(size: int = 15, col=(244, 162, 184, 225)) -> Image.Image:
    ss = 2
    im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.ellipse([w * 0.14, h * 0.18, w * 0.54, h * 0.58], fill=col)
    d.ellipse([w * 0.46, h * 0.18, w * 0.86, h * 0.58], fill=col)
    d.polygon([(w * 0.17, h * 0.46), (w * 0.83, h * 0.46), (w * 0.50, h * 0.86)], fill=col)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _make_note_sprite(size: int = 15, col=(238, 160, 186, 220)) -> Image.Image:
    ss = 2
    im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.ellipse([w * 0.22, h * 0.62, w * 0.54, h * 0.86], fill=col)
    d.rectangle([w * 0.48, h * 0.18, w * 0.57, h * 0.74], fill=col)
    d.polygon([(w * 0.54, h * 0.18), (w * 0.82, h * 0.30), (w * 0.80, h * 0.44), (w * 0.54, h * 0.32)], fill=col)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _make_double_note_sprite(size: int = 17, col=(238, 160, 186, 215)) -> Image.Image:
    ss = 2
    im = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w, h = im.size
    d.ellipse([w * 0.12, h * 0.64, w * 0.38, h * 0.86], fill=col)
    d.ellipse([w * 0.56, h * 0.56, w * 0.82, h * 0.78], fill=col)
    d.rectangle([w * 0.32, h * 0.24, w * 0.40, h * 0.74], fill=col)
    d.rectangle([w * 0.76, h * 0.16, w * 0.84, h * 0.66], fill=col)
    d.polygon([(w * 0.32, h * 0.24), (w * 0.84, h * 0.15), (w * 0.84, h * 0.28), (w * 0.32, h * 0.36)], fill=col)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _make_halo(col=(246, 202, 214, 95), size: int = 180) -> Image.Image:
    h = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(h).ellipse([26, 26, size - 26, size - 26], fill=col)
    return h.filter(ImageFilter.GaussianBlur(24))


SHAPE_BUILDERS = {
    "petal": _make_petal_sprite,
    "snowflake": _make_snowflake_sprite,
    "starlet": _make_starlet_sprite,
    "bunny": _make_mini_bunny_sprite,
    "steam": _make_steam_curl_sprite,
    "dust": _make_dust_sprite,
    "heart": _make_heart_sprite,
    "note": _make_note_sprite,
    "dnote": _make_double_note_sprite,
}

# Minimal fallback defaults if a new theme omits optional FX fields
DEFAULT_FX_SPEC = {
    "max_particles": 10,
    "halo_rgba": "#F6CAD65F",
    "pulse_rgba": "#F0AEBF9B",
    "border_outer": "#F4C9D06E",
    "border_inner": "#FFFAF8B4",
    "bead_a": "#FFFCFAC3",
    "bead_b": "#F4C9D0A0",
    "badge_bg": "#FAF6F4D7",
    "badge_border": "#F0BECCBE",
    "badge_text": "#6E4B53EB",
    "stage2_label": "落笔生花",
    "stage3_label": "灵感满溢",
    "main_shape": "petal",
    "main_color": "#F8D2DEE1",
    "dust_shape": "dust",
    "dust_color": "#FFF9F5EB",
    "accent_shape": "heart",
    "accent_color": "#F4A2B8E1",
    "note_color": "#EEA0BADC",
    "enable_steam": False,
    "steam_idle_color": "#FFFCF68C",
    "steam_flow_color": "#FFF2D6A5",
    "enable_spirit_orbs": False,
    "orb_colors": ["#AADAFEFF", "#CEB8FCFF", "#E2F0FFFF"],
    "enable_magic_ring": False,
    "magic_ring_color": "#B6DEFFA5",
    "enable_pet_sparkle": False,
}


class _Particle:
    __slots__ = ("kind", "x", "y", "vx", "vy", "age", "life", "rot", "vrot", "scale", "max_y", "sway")

    def __init__(self, kind, x, y, vx, vy, life, rot=0.0, vrot=0.0, scale=1.0, max_y=9999.0, sway=0.0):
        self.kind = kind
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.age = 0.0
        self.life = life
        self.rot = rot
        self.vrot = vrot
        self.scale = scale
        self.max_y = max_y
        self.sway = sway


class FxEngine:
    def __init__(self):
        self.enabled = True
        self.show_badge = True
        self.spec: dict = {}
        self._cfg_signature = ""

        self.particles: list[_Particle] = []
        self.select_pulse_age = 99.0
        self.select_pulse_dur = 0.30
        self.magic_ring_age = 99.0
        self.magic_ring_dur = 0.42
        self.magic_ring_center: tuple[float, float] | None = None

        self._key_emit_counter = 0
        self._ambient_timer = 0.0
        self._steam_timer = 0.0
        self._bubble_timer = 0.0
        self._font = _load_ui_font(11)

        self.sprites: dict[str, Image.Image] = {}
        self.halo_sprite: Image.Image = _make_halo()
        self.configure({})

    def configure(self, fx_cfg: dict | None):
        cfg = fx_cfg or {}
        sig = repr(sorted(cfg.items()))
        self.show_badge = bool(cfg.get("show_badge", True))
        if sig == self._cfg_signature and self.sprites:
            return
        self._cfg_signature = sig
        self.particles.clear()

        merged = dict(DEFAULT_FX_SPEC)
        merged.update(cfg)

        # Parse all color fields uniformly
        self.spec = {
            "max_particles": int(merged["max_particles"]),
            "halo_rgba": parse_rgba(merged["halo_rgba"]),
            "pulse_rgba": parse_rgba(merged["pulse_rgba"]),
            "border_outer": parse_rgba(merged["border_outer"]),
            "border_inner": parse_rgba(merged["border_inner"]),
            "bead_a": parse_rgba(merged["bead_a"]),
            "bead_b": parse_rgba(merged["bead_b"]),
            "badge_bg": parse_rgba(merged["badge_bg"]),
            "badge_border": parse_rgba(merged["badge_border"]),
            "badge_text": parse_rgba(merged["badge_text"]),
            "stage2_label": str(merged["stage2_label"]),
            "stage3_label": str(merged["stage3_label"]),
            "enable_steam": bool(merged["enable_steam"]),
            "enable_spirit_orbs": bool(merged["enable_spirit_orbs"]),
            "orb_colors": [parse_rgba(c) for c in merged.get("orb_colors", DEFAULT_FX_SPEC["orb_colors"])],
            "enable_magic_ring": bool(merged["enable_magic_ring"]),
            "magic_ring_color": parse_rgba(merged["magic_ring_color"]),
            "enable_pet_sparkle": bool(merged["enable_pet_sparkle"]),
            "commit_from_steam": bool(merged.get("commit_from_steam", merged["enable_steam"])),
        }

        self.halo_sprite = _make_halo(self.spec["halo_rgba"])

        main_fn = SHAPE_BUILDERS.get(str(merged["main_shape"]), _make_petal_sprite)
        dust_fn = SHAPE_BUILDERS.get(str(merged["dust_shape"]), _make_dust_sprite)
        acc_fn = SHAPE_BUILDERS.get(str(merged["accent_shape"]), _make_heart_sprite)
        note_col = parse_rgba(merged["note_color"])

        self.sprites = {
            "main": main_fn(14, parse_rgba(merged["main_color"])),
            "dust": dust_fn(11, parse_rgba(merged["dust_color"])),
            "accent": acc_fn(15, parse_rgba(merged["accent_color"])),
            "note": _make_note_sprite(15, note_col),
            "dnote": _make_double_note_sprite(16, note_col),
        }
        if self.spec["enable_steam"]:
            self.sprites["steam"] = _make_steam_curl_sprite(20, parse_rgba(merged["steam_idle_color"]))
            self.sprites["steam_gold"] = _make_steam_curl_sprite(22, parse_rgba(merged["steam_flow_color"]))
            if "bunny_color" in merged:
                self.sprites["bunny"] = _make_mini_bunny_sprite(15, parse_rgba(merged["bunny_color"]))

    def clear(self):
        self.particles.clear()
        self.select_pulse_age = 99.0
        self.magic_ring_age = 99.0

    def trigger_pet_sparkle(self, pet_center: tuple[float, float] | None):
        if not self.enabled or not self.spec.get("enable_pet_sparkle") or pet_center is None:
            return
        if len(self.particles) >= self.spec["max_particles"] + 2:
            return
        cx, cy = pet_center
        ang = random.uniform(0.0, 2.0 * math.pi)
        dist = random.uniform(10.0, 20.0)
        self.particles.append(
            _Particle(
                "dust", cx + math.cos(ang) * dist, cy + math.sin(ang) * dist,
                math.cos(ang) * 14.0, math.sin(ang) * 10.0 - 12.0,
                0.38, random.uniform(0, 90), random.uniform(-60, 60),
                random.uniform(0.75, 1.05), max_y=cy + 30.0,
            )
        )

    def trigger_magic_ring(self, pet_center: tuple[float, float] | None):
        if not self.enabled or not self.spec.get("enable_magic_ring") or pet_center is None:
            return
        self.magic_ring_age = 0.0
        self.magic_ring_center = pet_center

    def trigger_commit_burst(self, pill_cx: float, pill_top_y: float, steam_origin: tuple[float, float] | None = None):
        if not self.enabled:
            return
        max_p = self.spec["max_particles"] + 2
        count = random.choice([1, 2])
        for i in range(count):
            if len(self.particles) >= max_p:
                break
            if self.spec.get("commit_from_steam") and steam_origin is not None and (i == 1 or random.random() < 0.45):
                ox, oy = steam_origin
                choices = [k for k in ("bunny", "main", "steam") if k in self.sprites]
                self.particles.append(_Particle(random.choice(choices), ox + random.uniform(-16, 16), oy + random.uniform(-2, 2), random.uniform(-8, 8), random.uniform(-44, -34), 0.42, random.uniform(-18, 18), random.uniform(-35, 35), random.uniform(0.85, 1.05), max_y=oy + 6.0, sway=6.0))
            else:
                choices = [k for k in ("bunny", "main", "dust") if k in self.sprites]
                px = pill_cx + random.uniform(-28.0, 28.0)
                py = pill_top_y + random.uniform(-2.0, 3.0)
                self.particles.append(_Particle(random.choice(choices), px, py, random.uniform(-10, 10), random.uniform(-46, -34), 0.42, random.uniform(-35, 35), random.uniform(-65, 65), random.uniform(0.75, 1.05), max_y=pill_top_y + 4.0))

    def trigger_select_pulse(self):
        if self.enabled:
            self.select_pulse_age = 0.0

    def on_key_in_flow(self, flow_stage: int, card_left: float, card_right: float, card_top: float, pet_top: tuple[float, float] | None, steam_origin: tuple[float, float] | None):
        if not self.enabled or flow_stage < 2:
            return
        self._key_emit_counter += 1
        if self._key_emit_counter >= random.choice([3, 4]):
            self._key_emit_counter = 0
            if len(self.particles) >= self.spec["max_particles"]:
                return
            if self.spec.get("enable_steam"):
                anchor = random.choice([p for p in (pet_top, steam_origin) if p is not None] or [(card_right - 90.0, card_top - 10.0)])
                kind = random.choice(["dust", "note", "dnote"])
                self.particles.append(_Particle(kind, anchor[0] + random.uniform(-18, 18), anchor[1] - 4.0, random.uniform(-10, 10), random.uniform(-32, -20), random.uniform(0.70, 1.0), random.uniform(-12, 12), random.uniform(-20, 20), random.uniform(0.85, 1.0), max_y=card_top - 2.0, sway=8.0))
            else:
                kind = random.choice(["main", "dust", "note", "dnote"])
                px = random.uniform(card_left + 36.0, max(card_left + 80.0, card_right - 130.0))
                py = card_top - random.uniform(3.0, 9.0)
                self.particles.append(_Particle(kind, px, py, random.uniform(-14, 14), random.uniform(-32, -18), random.uniform(0.68, 1.0), random.uniform(-30, 30), random.uniform(-45, 45), random.uniform(0.78, 1.0), max_y=card_top - 1.0))

    def tick(self, dt: float, flow_stage: int, card_left: float, card_right: float, card_top: float, pet_top: tuple[float, float] | None, steam_origin: tuple[float, float] | None):
        if self.select_pulse_age < self.select_pulse_dur:
            self.select_pulse_age += dt
        if self.magic_ring_age < self.magic_ring_dur:
            self.magic_ring_age += dt

        max_p = self.spec["max_particles"]

        # Continuous wispy steam (if enabled in theme.json)
        if self.enabled and self.spec.get("enable_steam") and steam_origin is not None:
            self._steam_timer += dt
            interval = 0.65 if flow_stage == 1 else (0.38 if flow_stage == 2 else 0.28)
            if self._steam_timer >= interval:
                self._steam_timer = 0.0
                steam_cnt = sum(1 for p in self.particles if p.kind in ("steam", "steam_gold"))
                if steam_cnt < (2 if flow_stage == 1 else 4) and len(self.particles) < max_p:
                    sx, sy = steam_origin
                    skind = "steam_gold" if flow_stage >= 2 else "steam"
                    self.particles.append(_Particle(skind, sx + random.uniform(-10, 10), sy - 2.0, random.uniform(-4, 5), random.uniform(-22, -15), random.uniform(0.95, 1.35), random.uniform(-8, 8), random.uniform(-8, 8), random.uniform(0.85, 1.15), max_y=sy + 4.0, sway=9.0))

        # Stage 3 ambient particles strictly above text zone
        if self.enabled and flow_stage >= 3:
            self._ambient_timer += dt
            if self._ambient_timer >= 0.36:
                self._ambient_timer = 0.0
                if len(self.particles) < max_p:
                    if self.spec.get("enable_steam") and steam_origin is not None:
                        sx, sy = steam_origin
                        kind = random.choice(["steam_gold", "note", "dnote", "main"])
                        self.particles.append(_Particle(kind, sx + random.uniform(-24, 34), sy - 6.0, random.uniform(-10, 12), random.uniform(-28, -18), random.uniform(0.95, 1.45), random.uniform(-15, 15), random.uniform(-25, 25), random.uniform(0.8, 1.05), max_y=card_top - 3.0, sway=10.0))
                    else:
                        px = random.uniform(card_left + 20.0, max(card_left + 80.0, card_right - 20.0))
                        py = max(6.0, card_top - random.uniform(52.0, 92.0))
                        self.particles.append(_Particle("main", px, py, random.uniform(-18, 22), random.uniform(14, 24), random.uniform(1.4, 2.0), random.uniform(0, 360), random.uniform(-70, 70), random.uniform(0.8, 1.08), max_y=card_top - 4.0, sway=14.0))

            if pet_top is not None:
                self._bubble_timer += dt
                if self._bubble_timer >= 1.15:
                    self._bubble_timer = 0.0
                    if sum(1 for p in self.particles if p.kind in ("accent", "note", "dnote")) < 2 and len(self.particles) < max_p:
                        cx, cy = pet_top
                        self.particles.append(_Particle(random.choice(["accent", "note", "dnote"]), cx + random.uniform(-10, 10), cy - 6.0, random.uniform(-6, 6), -22.0, 1.05, random.uniform(-10, 10), random.uniform(-14, 14), 0.95, max_y=cy + 4.0))

        alive = []
        for p in self.particles:
            p.age += dt
            if p.age >= p.life:
                continue
            p.x += p.vx * dt
            if p.sway > 0.0:
                p.x += math.sin(p.age * 4.2 + p.rot * 0.06) * p.sway * dt
            p.y += p.vy * dt
            p.rot += p.vrot * dt
            if p.y > p.max_y:
                continue
            alive.append(p)
        self.particles = alive

    def render_background_fx(self, canvas: Image.Image, stage2_alpha: float, char_center: tuple[int, int]):
        if not self.enabled or stage2_alpha <= 0.02:
            return
        hw, hh = self.halo_sprite.size
        sw, sh = int(hw * 1.35), int(hh * 0.95)
        halo = self.halo_sprite.resize((sw, sh), Image.Resampling.BILINEAR)
        halo.putalpha(halo.getchannel("A").point(lambda v: int(v * stage2_alpha * 0.85)))
        cx, cy = char_center
        canvas.alpha_composite(halo, (max(0, cx - sw // 2), max(0, cy - sh // 2)))

    def render_foreground_fx(
        self,
        canvas: Image.Image,
        now: float,
        stage2_alpha: float,
        stage3_alpha: float,
        cpm: float,
        card_box: tuple[int, int, int, int],
        pill_box: tuple[int, int, int, int],
        badge_pos: tuple[int, int] | None = None,
        pet_center: tuple[float, float] | None = None,
        glint_pos: tuple[float, float] | None = None,
    ):
        if not self.enabled:
            return
        cl, ct, cr, cb = card_box
        sp_cfg = self.spec

        # 0. Optional declarative features: commit magic ring, orbiting spirit orbs, idle hairclip glint
        if sp_cfg.get("enable_magic_ring") and self.magic_ring_age < self.magic_ring_dur and self.magic_ring_center is not None:
            u = self.magic_ring_age / self.magic_ring_dur
            rad = int(10 + (1.0 - (1.0 - u) ** 2) * 24)
            mr, mg, mb, ma = sp_cfg["magic_ring_color"]
            a_r = int((1.0 - u) * ma)
            if a_r > 4:
                rx, ry = int(self.magic_ring_center[0]), int(self.magic_ring_center[1])
                ImageDraw.Draw(canvas).ellipse([rx - rad, ry - rad, rx + rad, ry + rad], outline=(mr, mg, mb, a_r), width=2)

        if sp_cfg.get("enable_spirit_orbs") and stage2_alpha > 0.04 and pet_center is not None:
            px, py = pet_center
            d = ImageDraw.Draw(canvas)
            orb_cols = sp_cfg["orb_colors"]
            for idx, (ph0, rx_o, ry_o) in enumerate([(0.0, 22.0, 14.0), (2.094, 25.0, 16.0), (4.188, 20.0, 13.0)]):
                cr_o, cg_o, cb_o, _ = orb_cols[idx % len(orb_cols)]
                ang = now * 1.65 + ph0
                ox, oy = int(px + math.cos(ang) * rx_o), int(py + math.sin(ang) * ry_o)
                a_o = int((130 + 60 * math.sin(now * 4.0 + ph0)) * stage2_alpha)
                d.ellipse([ox - 4, oy - 4, ox + 4, oy + 4], fill=(cr_o, cg_o, cb_o, int(a_o * 0.45)))
                d.ellipse([ox - 2, oy - 2, ox + 2, oy + 2], fill=(250, 252, 255, a_o))

        if glint_pos is not None:
            cyc = now % 5.5
            if cyc < 0.75:
                gu = math.sin(math.pi * (cyc / 0.75))
                gsp = self.sprites.get("dust")
                if gsp is not None and gu > 0.08:
                    g_im = gsp.copy()
                    g_im.putalpha(g_im.getchannel("A").point(lambda v: int(v * gu * 0.75)))
                    gx, gy = int(glint_pos[0] - g_im.width // 2), int(glint_pos[1] - g_im.height // 2)
                    if 0 <= gx <= canvas.width - g_im.width and 0 <= gy <= canvas.height - g_im.height:
                        canvas.alpha_composite(g_im, (gx, gy))

        # 1. Selection pulse around 1st candidate pill
        if self.select_pulse_age < self.select_pulse_dur:
            u = self.select_pulse_age / self.select_pulse_dur
            r, g, b, pa = sp_cfg["pulse_rgba"]
            ap = int(math.sin(math.pi * u) * pa)
            if ap > 4:
                expand = int(u * 4.0)
                pl, pt, pr, pb = pill_box
                ImageDraw.Draw(canvas).rounded_rectangle(
                    [pl - expand, pt - expand, pr + expand, pb + expand],
                    radius=14 + expand, outline=(r, g, b, ap), width=2,
                )

        # 2. Stage 3 outer shimmer border
        if stage3_alpha > 0.02:
            d = ImageDraw.Draw(canvas)
            pulse = 0.65 + 0.35 * math.sin(now * 3.4)
            ro, go, bo, ao = sp_cfg["border_outer"]
            ri, gi, bi, ai = sp_cfg["border_inner"]
            d.rounded_rectangle([cl - 2, ct - 2, cr + 2, cb + 2], radius=21, outline=(ro, go, bo, int(ao * stage3_alpha * pulse)), width=3)
            d.rounded_rectangle([cl, ct, cr, cb], radius=19, outline=(ri, gi, bi, int(ai * stage3_alpha * (0.75 + 0.25 * math.cos(now * 4.2)))), width=1)

            perim = max(40, cr - cl - 36)
            t_pos = (now * 0.45) % 1.0
            ra, ga, ba, aa = sp_cfg["bead_a"]
            rb, gb, bb, ab = sp_cfg["bead_b"]
            bx = int(cl + 18 + t_pos * perim)
            d.ellipse([bx - 12, ct - 2, bx + 12, ct + 3], fill=(ra, ga, ba, int(aa * stage3_alpha)))
            bx2 = int(cr - 18 - t_pos * perim)
            d.ellipse([bx2 - 10, cb - 2, bx2 + 10, cb + 2], fill=(rb, gb, bb, int(ab * stage3_alpha)))

        # 3. Storybook flow badge pill
        if self.show_badge and stage2_alpha > 0.08 and badge_pos is not None:
            bx, by = badge_pos
            lbl = sp_cfg["stage3_label"] if stage3_alpha > 0.4 else sp_cfg["stage2_label"]
            cpm_i = max(160, int(round(cpm / 10.0) * 10))
            txt = f"{cpm_i}+  //  {lbl}"
            d = ImageDraw.Draw(canvas)
            tb = d.textbbox((0, 0), txt, font=self._font)
            bw, bh = (tb[2] - tb[0]) + 22, (tb[3] - tb[1]) + 10
            x0 = max(6, min(canvas.width - bw - 6, bx - bw // 2))
            y0 = max(4, by)
            bg_r, bg_g, bg_b, bg_a = sp_cfg["badge_bg"]
            bd_r, bd_g, bd_b, bd_a = sp_cfg["badge_border"]
            tx_r, tx_g, tx_b, tx_a = sp_cfg["badge_text"]
            d.rounded_rectangle(
                [x0, y0, x0 + bw, y0 + bh], radius=bh // 2,
                fill=(bg_r, bg_g, bg_b, int(bg_a * stage2_alpha)),
                outline=(bd_r, bd_g, bd_b, int(bd_a * stage2_alpha)), width=1,
            )
            d.text((x0 + 11, y0 + 4), txt, font=self._font, fill=(tx_r, tx_g, tx_b, int(tx_a * stage2_alpha)))

        # 4. Active particles
        cw, ch = canvas.size
        for p in self.particles:
            base = self.sprites.get(p.kind)
            if base is None:
                continue
            u = p.age / p.life
            fade = (u / 0.18) if u < 0.18 else (max(0.0, (1.0 - u) / 0.48) if u > 0.52 else 1.0)
            if fade <= 0.02:
                continue
            sp = base
            if abs(p.scale - 1.0) > 0.04:
                ns = max(6, int(round(base.width * p.scale)))
                sp = sp.resize((ns, ns), Image.Resampling.BILINEAR)
            if abs(p.rot) > 2.0:
                sp = sp.rotate(p.rot, resample=Image.Resampling.BILINEAR, expand=True)
            if fade < 0.98:
                sp = sp.copy()
                sp.putalpha(sp.getchannel("A").point(lambda v: int(v * fade)))
            px, py = int(round(p.x - sp.width / 2)), int(round(p.y - sp.height / 2))
            if px + sp.width <= 0 or py + sp.height <= 0 or px >= cw or py >= ch:
                continue
            sx0, sy0 = max(0, -px), max(0, -py)
            sx1, sy1 = min(sp.width, cw - px), min(sp.height, ch - y0 if False else ch - py)
            if sx1 > sx0 and sy1 > sy0:
                crop = sp if (sx0 == 0 and sy0 == 0 and sx1 == sp.width and sy1 == sp.height) else sp.crop((sx0, sy0, sx1, sy1))
                canvas.alpha_composite(crop, (max(0, px), max(0, py)))
