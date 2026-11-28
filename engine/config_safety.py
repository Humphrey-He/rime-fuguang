"""Pure configuration validation shared by installation and the runtime.

Asset preflight imports Pillow lazily and reads headers before any RGBA decoding.
This module deliberately does not import the Win32 overlay, NumPy, or audio code.
"""

import json
import math
import re
from pathlib import Path

MAX_IMAGE_DIMENSION = 8192
MAX_SOURCE_IMAGE_PIXELS = 32_000_000
MAX_FRAME_PIXELS = 8_000_000
MAX_CACHED_IMAGE_BYTES = 96 * 1024 * 1024
MIN_OVERLAY_SCALE = 0.10
MAX_OVERLAY_SCALE = 1.50
MAX_BREATHING_STEPS = 48


def finite_number(value, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a JSON number")
    try:
        result = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} is too large") from error
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return result


def _integer(value, name, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


def _object(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def _flags(obj, name, keys):
    for key in keys:
        if key in obj and not isinstance(obj[key], bool):
            raise ValueError(f"{name}.{key} must be a boolean")


def _string(value, name, maximum=1024):
    if not isinstance(value, str) or len(value) > maximum or "\x00" in value:
        raise ValueError(f"{name} must be a string of at most {maximum} characters")


def _color(value, name):
    if isinstance(value, str):
        if re.fullmatch(r"(?:#|0[xX])?[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", value):
            return
    elif isinstance(value, (list, tuple)) and len(value) in (3, 4):
        for channel in value:
            _integer(channel, name, 0, 255)
        return
    raise ValueError(f"{name} must be an RGB/RGBA hex color or 3/4 byte channels")


def validate_overlay_config(cfg: dict) -> None:
    _object(cfg, "Configuration root")
    _flags(cfg, "config", ("enabled", "clamp_to_screen"))
    finite_number(cfg.get("scale", 0.50), "scale", MIN_OVERLAY_SCALE, MAX_OVERLAY_SCALE)
    for key in ("offset_x", "offset_y"):
        _integer(cfg.get(key, 0), key, -1024, 1024)
    _integer(cfg.get("opacity", 255), "opacity", 0, 255)
    _integer(cfg.get("weasel_shadow_pad", 12), "weasel_shadow_pad", 0, 256)
    for key, maximum in (("fade_in_ms", 10000), ("fade_drop_px", 256), ("continuity_grace_ms", 10000)):
        finite_number(cfg.get(key, 0), key, 0, maximum)
    if "theme_id" in cfg:
        _string(cfg["theme_id"], "theme_id", 64)

    animation = _object(cfg.get("animation", {}), "animation")
    _flags(animation, "animation", ("enabled",))
    _integer(animation.get("fps", 30), "animation.fps", 15, 60)
    breathing = _object(animation.get("breathing", {}), "animation.breathing")
    _flags(breathing, "animation.breathing", ("enabled",))
    _integer(breathing.get("steps", 24), "animation.breathing.steps", 1, MAX_BREATHING_STEPS)
    finite_number(breathing.get("period_sec", 4.2), "animation.breathing.period_sec", 0.1, 3600)
    finite_number(breathing.get("scale_y_amp", 0.015), "animation.breathing.scale_y_amp", 0, 0.1)
    finite_number(breathing.get("shift_y_px", 1.5), "animation.breathing.shift_y_px", 0, 50)
    blinking = _object(animation.get("blinking", {}), "animation.blinking")
    _flags(blinking, "animation.blinking", ("enabled",))
    low = finite_number(blinking.get("min_interval_sec", 4), "blinking.min_interval_sec", 0.1, 3600)
    high = finite_number(blinking.get("max_interval_sec", 6.2), "blinking.max_interval_sec", 0.1, 3600)
    if low > high:
        raise ValueError("blinking.min_interval_sec cannot exceed max_interval_sec")
    finite_number(blinking.get("double_blink_prob", 0.2), "blinking.double_blink_prob", 0, 1)
    for key in ("half_ms", "closed_ms"):
        finite_number(blinking.get(key, 45 if key == "half_ms" else 95), f"blinking.{key}", 1, 10000)

    frames = _object(cfg.get("frames", {}), "frames")
    layers = _object(cfg.get("layers", {}), "layers")
    _flags(layers, "layers", ("enabled",))
    for obj, name, keys in (
        (frames, "frames", ("open", "half", "closed", "fallback_static")),
        (layers, "layers", ("meta", "girl_open", "girl_half", "girl_closed", "cat_open", "cat_happy", "cat_ear")),
    ):
        for key in keys:
            if key in obj:
                _string(obj[key], f"{name}.{key}")
    for key, default, lower, upper in (
        ("pet_float_period", 2.5, 0.1, 3600), ("pet_float_amp", 3.5, 0, 128),
        ("pet_hop_px", 3, 0, 128), ("pet_breath_amp", 0.018, 0, 0.2),
        ("pet_bounce_squash", 0.055, 0, 0.2),
    ):
        finite_number(layers.get(key, default), f"layers.{key}", lower, upper)
    if layers.get("pet_motion", "squash") not in ("squash", "float"):
        raise ValueError("layers.pet_motion must be squash or float")

    decorations = cfg.get("decorations", [])
    if not isinstance(decorations, list) or len(decorations) > 16:
        raise ValueError("decorations must be an array with at most 16 items")
    for index, decoration in enumerate(decorations):
        name = f"decorations[{index}]"
        _object(decoration, name)
        _string(decoration.get("image", ""), f"{name}.image")
        finite_number(decoration.get("scale", 1), f"{name}.scale", 0.05, 3)
        finite_number(decoration.get("opacity", 1), f"{name}.opacity", 0, 1)
        for key in ("offset_x", "offset_y"):
            _integer(decoration.get(key, 0), f"{name}.{key}", -1024, 1024)
        if decoration.get("anchor", "top_left") not in ("top_left", "top_right", "bottom_left", "left_center"):
            raise ValueError(f"{name}.anchor is unsupported")

    audio = _object(cfg.get("audio", {}), "audio")
    _flags(audio, "audio", ("enabled", "easter_egg_enabled"))
    finite_number(audio.get("master_volume", 0.65), "audio.master_volume", 0, 1)
    if audio.get("sound_dir") is not None:
        _string(audio["sound_dir"], "audio.sound_dir")

    fx = _object(cfg.get("fx", {}), "fx")
    _flags(fx, "fx", ("enabled", "show_badge", "enable_steam", "enable_spirit_orbs", "enable_magic_ring", "enable_pet_sparkle", "commit_from_steam"))
    _integer(fx.get("max_particles", 10), "fx.max_particles", 0, 64)
    for key, value in fx.items():
        if key.endswith(("_rgba", "_color")) or key in ("border_outer", "border_inner", "bead_a", "bead_b", "badge_bg", "badge_border", "badge_text"):
            _color(value, f"fx.{key}")
    for key in ("stage2_label", "stage3_label"):
        if key in fx:
            _string(fx[key], f"fx.{key}", 64)
    for key in ("steam_anchor_rel", "glint_anchor_rel"):
        if key in fx:
            value = fx[key]
            if not isinstance(value, (list, tuple)) or len(value) != 2:
                raise ValueError(f"fx.{key} must contain two coordinates")
            for coordinate in value:
                finite_number(coordinate, f"fx.{key}", -MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION)
    if "orb_colors" in fx:
        if not isinstance(fx["orb_colors"], list) or not 1 <= len(fx["orb_colors"]) <= 8:
            raise ValueError("fx.orb_colors must contain 1 to 8 colors")
        for color in fx["orb_colors"]:
            _color(color, "fx.orb_colors")

    detection = _object(cfg.get("window_detection", {}), "window_detection")
    _string(detection.get("class_prefix", "ATL:"), "window_detection.class_prefix", 128)
    for axis, default_min, default_max in (("width", 60, 2400), ("height", 24, 800)):
        minimum = _integer(detection.get(f"min_{axis}", default_min), f"window_detection.min_{axis}", 1, 4096)
        maximum = _integer(detection.get(f"max_{axis}", default_max), f"window_detection.max_{axis}", 1, 4096)
        if minimum > maximum:
            raise ValueError(f"window_detection.min_{axis} cannot exceed max_{axis}")


def validate_image_dimensions(width: int, height: int, *, source=False) -> None:
    _integer(width, "image width", 1, MAX_IMAGE_DIMENSION)
    _integer(height, "image height", 1, MAX_IMAGE_DIMENSION)
    budget = MAX_SOURCE_IMAGE_PIXELS if source else MAX_FRAME_PIXELS
    if width * height > budget:
        raise ValueError(f"Image exceeds {budget} pixels: {width}x{height}")


def validate_asset_plan(cfg: dict, base_dir: Path) -> int:
    """Reject oversized assets/caches using image headers before decoding a theme.

    Returns a conservative byte estimate including source-sized sprite copies held
    during frame construction. Runtime allocation also checks every actual frame.
    """
    from PIL import Image

    validate_overlay_config(cfg)
    scale = cfg.get("scale", 0.5)
    animation = cfg.get("animation", {})
    breathing = animation.get("breathing", {})
    breathe = animation.get("enabled", True) and breathing.get("enabled", True)
    steps = max(4, breathing.get("steps", 24)) if breathe else 1
    amp = breathing.get("scale_y_amp", 0.015)
    dy = breathing.get("shift_y_px", 1.5)
    budget = 0

    def reserve(width, height, count=1):
        nonlocal budget
        validate_image_dimensions(width, height)
        budget += width * height * 4 * count
        if budget > MAX_CACHED_IMAGE_BYTES:
            raise ValueError(f"Theme image cache exceeds {MAX_CACHED_IMAGE_BYTES // (1024 * 1024)} MiB")

    def header(path, factor, minimum):
        with Image.open(path) as source:
            validate_image_dimensions(source.width, source.height, source=True)
            size = (max(minimum, round(source.width * factor)), max(minimum, round(source.height * factor)))
            validate_image_dimensions(*size)
            return size

    layers = cfg.get("layers", {})
    metadata_path = base_dir / layers.get("meta", "")
    layered = layers.get("enabled", False) and metadata_path.is_file()
    if layered:
        if metadata_path.stat().st_size > 65536:
            raise ValueError("Layer metadata exceeds 64 KiB")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        _object(metadata, "Layer metadata")
        full_size = metadata.get("full_size")
        if not isinstance(full_size, list) or len(full_size) != 2:
            raise ValueError("Layer metadata full_size must contain width and height")
        validate_image_dimensions(*full_size, source=True)
        relative = metadata.get("cat_rel_to_girl")
        if not isinstance(relative, list) or len(relative) != 2:
            raise ValueError("Layer metadata cat_rel_to_girl must contain two coordinates")
        for coordinate in relative:
            _integer(coordinate, "Layer metadata pet coordinate", -MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION)
        sizes = [header(base_dir / layers[key], scale, 8) for key in ("girl_open", "girl_half", "girl_closed")]
        pad = math.ceil(sizes[0][1] * amp + dy + 4) if breathe else 0
        for width, height in sizes:
            reserve(width, height)
            if breathe:
                reserve(width, height + pad, steps)
        for key in ("cat_open", "cat_happy", "cat_ear"):
            pet_width, pet_height = header(base_dir / layers[key], scale, 8)
            reserve(pet_width, pet_height)
            if layers.get("pet_motion", "squash") == "squash":
                # Runtime squashing temporarily stretches the other axis.
                squash = layers.get("pet_bounce_squash", 0.055)
                pet_breath = layers.get("pet_breath_amp", 0.018)
                validate_image_dimensions(
                    math.ceil(pet_width * (1 + squash * 0.68)),
                    math.ceil(pet_height * (1 + pet_breath)),
                )
        full_w, full_h = max(16, round(full_size[0] * scale)), max(16, round(full_size[1] * scale)) + pad
    else:
        frames = cfg.get("frames", {})
        fallback = base_dir / frames.get("fallback_static", "assets/mashiro_cutout.png")
        sizes = []
        for key in ("open", "half", "closed"):
            path = base_dir / frames.get(key, "")
            sizes.append(header(path if path.is_file() else fallback, scale, 16))
        pad = math.ceil(sizes[0][1] * amp + dy + 4) if breathe else 0
        for width, height in sizes:
            reserve(width, height)
            if breathe:
                reserve(width, height + pad, steps)
        full_w, full_h = sizes[0][0], sizes[0][1] + pad
    validate_image_dimensions(full_w, full_h)
    for decoration in cfg.get("decorations", []):
        path = base_dir / decoration.get("image", "")
        if path.is_file():
            reserve(*header(path, decoration.get("scale", 1), 4))
    return budget
