import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from engine.config_safety import (
    MAX_CACHED_IMAGE_BYTES,
    validate_asset_plan,
    validate_image_dimensions,
    validate_overlay_config,
)

ROOT = Path(__file__).resolve().parents[1]


class ConfigSafetyTests(unittest.TestCase):
    def test_shared_module_import_does_not_load_runtime_dependencies(self):
        result = subprocess.run(
            [sys.executable, "-c", "import sys; import engine.config_safety; "
             "assert not any(x in sys.modules for x in ('numpy', 'scipy', 'sounddevice', 'overlay'))"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_all_installed_theme_configs_pass_header_preflight(self):
        for path in sorted((ROOT / "themes").glob("*/theme.json")):
            with self.subTest(theme=path.parent.name):
                cfg = json.loads(path.read_text(encoding="utf-8"))["overlay"]
                validate_overlay_config(cfg)
                estimated = validate_asset_plan(cfg, ROOT)
                self.assertLessEqual(estimated, MAX_CACHED_IMAGE_BYTES)

    def test_bad_numeric_and_nested_fields_are_rejected(self):
        cases = (
            {"scale": True}, {"scale": "0.5"}, {"scale": float("nan")},
            {"offset_y": -1000000}, {"opacity": 256}, {"enabled": "false"},
            {"animation": {"fps": 1000000}},
            {"animation": {"blinking": {"min_interval_sec": 10, "max_interval_sec": 1}}},
            {"animation": {"blinking": {"double_blink_prob": float("inf")}}},
            {"layers": {"pet_breath_amp": 100000}},
            {"fx": {"max_particles": 1000000}}, {"fx": {"max_particles": True}},
            {"fx": {"orb_colors": []}}, {"fx": {"orb_colors": ["nonsense"]}},
            {"fx": {"halo_rgba": [300, 0, 0, 255]}},
            {"fx": {"steam_anchor_rel": [0, float("nan")]}},
            {"decorations": [None]}, {"decorations": [{"image": "x", "scale": -1}]},
            {"window_detection": {"min_width": 1000, "max_width": 100}},
            {"window_detection": {"max_height": 1000000}},
        )
        for cfg in cases:
            with self.subTest(config=cfg), self.assertRaises(ValueError):
                validate_overlay_config(cfg)

    def test_oversized_metadata_and_budget_fail_before_rgba_decode(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / "sprite.png"
            Image.new("RGBA", (600, 600)).save(image)
            metadata = root / "meta.json"
            metadata.write_text(json.dumps({"full_size": [600, 600], "cat_rel_to_girl": [0, 0]}), encoding="utf-8")
            cfg = {
                "scale": 1.5,
                "animation": {"breathing": {"steps": 48}},
                "layers": {"enabled": True, "meta": "meta.json", **{
                    key: "sprite.png" for key in ("girl_open", "girl_half", "girl_closed", "cat_open", "cat_happy", "cat_ear")
                }},
            }
            with patch.object(Image.Image, "convert", side_effect=AssertionError("must not decode")):
                with self.assertRaisesRegex(ValueError, "cache"):
                    validate_asset_plan(cfg, root)
                invalid = copy.deepcopy(cfg)
                metadata.write_text(json.dumps({"full_size": [-1, 600], "cat_rel_to_girl": [0, 0]}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    validate_asset_plan(invalid, root)

    def test_canvas_dimensions_have_a_total_pixel_limit(self):
        with self.assertRaisesRegex(ValueError, "pixels"):
            validate_image_dimensions(4096, 4096)
        with self.assertRaises(ValueError):
            validate_image_dimensions(100000, 10)

    def test_header_failure_during_reload_preserves_live_objects(self):
        from overlay import WeaselOverlayApp

        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "config.json"
            config_path.write_text(json.dumps({
                "scale": 0.5,
                "frames": {"fallback_static": str(Path(temporary) / "missing.png")},
            }), encoding="utf-8")
            app = WeaselOverlayApp.__new__(WeaselOverlayApp)
            app.debug = False
            app.cfg = {"theme_id": "retained"}
            app.cfg_mtime = None
            app.cfg_failed_mtime = None
            old_assets, old_fx = object(), object()
            app.assets, app.fx, app.audio = old_assets, old_fx, object()
            app.enabled, app.anim_enabled = True, True
            with patch("overlay.CONFIG_PATH", config_path):
                app.load_config()
            self.assertEqual(app.cfg, {"theme_id": "retained"})
            self.assertIs(app.assets, old_assets)
            self.assertIs(app.fx, old_fx)
            self.assertIsNotNone(app.cfg_failed_mtime)


if __name__ == "__main__":
    unittest.main()
