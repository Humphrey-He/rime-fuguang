import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import apply_theme


class ApplyAdditionalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.theme = {
            "id": "alpha", "name": 'Alpha "quoted" \\ skin', "author": "Author",
            "weasel": {"inline_preedit": False, "layout": {"min_width": 320},
                       "colors_rgba": {"back_color": "#010203FF"}},
            "overlay": {"theme_id": "alpha", "scale": 0.5},
        }
        self.themes = {"alpha": (self.root, self.theme)}

    def tearDown(self):
        self.temp.cleanup()

    def test_generator_quotes_strings_and_preserves_color_integer(self):
        result = apply_theme.make_yaml().load(apply_theme.generate_multi_theme_yaml(self.theme, self.themes))
        scheme = result["patch"]["preset_color_schemes/alpha"]
        self.assertEqual(scheme["name"], self.theme["name"])
        self.assertEqual(scheme["back_color"], 0x010203FF)

    def test_nested_style_and_same_scheme_extras_survive(self):
        source = '''# keep this comment
patch:
  style:
    color_scheme: old
    layout:
      min_width: 20
      user_layout_option: 7
    custom_option: true
  "preset_color_schemes/alpha":
    name: old
    back_color: 0x00000000
    user_scheme_option: preserve
  "preset_color_schemes/other":
    name: User theme
'''
        merged_text = apply_theme.merge_custom_yaml(source, self.theme, self.themes)
        doc = apply_theme.make_yaml().load(merged_text)
        self.assertIn("# keep this comment", merged_text)
        self.assertEqual(doc["patch"]["style"]["color_scheme"], "alpha")
        self.assertEqual(doc["patch"]["style"]["layout"]["min_width"], 320)
        self.assertEqual(doc["patch"]["style"]["layout"]["user_layout_option"], 7)
        self.assertTrue(doc["patch"]["style"]["custom_option"])
        self.assertEqual(doc["patch"]["preset_color_schemes/alpha"]["user_scheme_option"], "preserve")
        self.assertEqual(doc["patch"]["preset_color_schemes/other"]["name"], "User theme")

    def test_ambiguous_patch_is_rejected_before_write(self):
        with self.assertRaisesRegex(ValueError, "Ambiguous duplicate"):
            apply_theme.merge_custom_yaml(
                'patch:\n  style:\n    color_scheme: a\n  "style/color_scheme": b\n', self.theme, self.themes
            )

    def test_schema_rejects_bad_values(self):
        for field, value in (("name", "bad\nname"), ("weasel", [])):
            bad = dict(self.theme)
            bad[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                apply_theme.validate_theme(bad)
        bad = json.loads(json.dumps(self.theme))
        bad["weasel"]["font_point"] = float("inf")
        with self.assertRaises(ValueError):
            apply_theme.validate_theme(bad)

    def test_second_process_cannot_enter_active_theme_operation(self):
        code = (
            "import sys; from pathlib import Path; from scripts.apply_theme import theme_operation_lock; "
            "ctx=theme_operation_lock(Path(sys.argv[1])); ctx.__enter__(); "
            "print('locked', flush=True); sys.stdin.readline(); ctx.__exit__(None,None,None)"
        )
        process = subprocess.Popen(
            [sys.executable, "-c", code, str(self.root)], cwd=apply_theme.BASE_DIR,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            self.assertEqual(process.stdout.readline().strip(), "locked")
            with self.assertRaisesRegex(RuntimeError, "Another skin operation"):
                with apply_theme.theme_operation_lock(self.root, timeout=0.1):
                    self.fail("concurrent operation acquired lock")
        finally:
            process.communicate("done\n", timeout=10)
        with apply_theme.theme_operation_lock(self.root, timeout=0.1):
            pass

    def _write_compiled_output(self, timestamp):
        generated = apply_theme.make_yaml().load(apply_theme.generate_multi_theme_yaml(self.theme, self.themes))
        compiled = {"__build_info": {"timestamps": {"weasel.custom": timestamp}}}
        for path, (_parent, _key, value) in apply_theme.patch_leaves(generated["patch"]).items():
            current = compiled
            for part in path[:-1]:
                current = current.setdefault(part, {})
            current[path[-1]] = value
        output = io.StringIO()
        apply_theme.make_yaml().dump(compiled, output)
        (self.root / "build").mkdir(exist_ok=True)
        (self.root / "build" / "weasel.yaml").write_text(output.getvalue(), encoding="utf-8")

    def test_compiled_output_must_be_fresh_and_match_theme(self):
        custom = self.root / "weasel.custom.yaml"
        custom.write_text("patch: {}\n", encoding="utf-8")
        timestamp = int(custom.stat().st_mtime)
        self._write_compiled_output(timestamp - 1)
        with self.assertRaisesRegex(RuntimeError, "older"):
            apply_theme.verify_deployed_theme(self.root, self.theme, self.themes, timeout=0)
        self._write_compiled_output(timestamp)
        apply_theme.verify_deployed_theme(self.root, self.theme, self.themes, timeout=0)
        compiled_path = self.root / "build" / "weasel.yaml"
        compiled_path.write_text(compiled_path.read_text(encoding="utf-8").replace('color_scheme: "alpha"', 'color_scheme: "wrong"'), encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "compiled setting differs"):
            apply_theme.verify_deployed_theme(self.root, self.theme, self.themes, timeout=0)

    def test_rollback_preserves_a_concurrent_user_edit(self):
        target = self.root / "custom.yaml"
        target.write_bytes(b"user edited during deploy")
        apply_theme.restore_files({target: b"old original"}, {target: b"skin written value"})
        self.assertEqual(target.read_bytes(), b"user edited during deploy")


if __name__ == "__main__":
    unittest.main()
