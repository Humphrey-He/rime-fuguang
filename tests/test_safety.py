import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from engine import audio_engine
from overlay import (
    MAX_BREATHING_STEPS,
    PBT_APMRESUMEAUTOMATIC,
    PBT_APMSUSPEND,
    ThemeAssets,
    WeaselOverlayApp,
    drain_switch_requests,
    validate_overlay_config,
)
from scripts import apply_theme


class ApplyThemeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        self.rime = self.root / "Rime"
        theme_dir = self.project / "themes" / "alpha"
        theme_dir.mkdir(parents=True)
        (self.project / "rime_lua").mkdir()
        (self.rime / "lua").mkdir(parents=True)
        (self.project / "config.json").write_text('{"theme_id":"before"}\n', encoding="utf-8")
        (self.project / "rime_lua" / "skin_switcher_processor.lua").write_text("portable processor\n", encoding="utf-8")
        (self.project / "rime_lua" / "skin_switcher_translator.lua").write_text("portable translator\n", encoding="utf-8")
        (self.rime / "lua" / "skin_switcher_processor.lua").write_text("old processor\n", encoding="utf-8")
        (self.rime / "weasel.custom.yaml").write_text(
            "# user comment\ncustomization:\n  generator: User\n  retain: yes\n"
            "patch:\n  \"user/keep\": value\n  \"style/layout/min_height\": 99\n",
            encoding="utf-8",
        )
        (theme_dir / "theme.json").write_text(json.dumps({
            "id": "alpha",
            "name": "Alpha",
            "weasel": {
                "horizontal": True,
                "inline_preedit": False,
                "layout": {"min_width": 320},
                "colors_rgba": {"back_color": "#010203FF"},
            },
            "overlay": {"theme_id": "alpha", "scale": 0.5},
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_merge_preserves_unowned_yaml_and_updates_skin_keys(self):
        themes = apply_theme.load_all_themes(self.project / "themes")
        current = (self.rime / "weasel.custom.yaml").read_text(encoding="utf-8")
        merged = apply_theme.merge_custom_yaml(current, themes["alpha"][1], themes)
        doc = apply_theme.make_yaml().load(merged)
        self.assertIn("# user comment", merged)
        self.assertEqual(doc["customization"]["retain"], "yes")
        self.assertEqual(doc["patch"]["user/keep"], "value")
        self.assertEqual(doc["patch"]["style/color_scheme"], "alpha")
        self.assertEqual(doc["patch"]["style/layout/min_height"], 99)

    def test_apply_writes_atomic_outputs_and_backups(self):
        calls = []

        def runner(args, **kwargs):
            calls.append((args, kwargs))
            return subprocess.CompletedProcess(args, 0, "deployed", "")

        apply_theme.apply_theme(
            "alpha", self.rime, self.root / "WeaselDeployer.exe", self.project, runner
        )
        merged = apply_theme.make_yaml().load((self.rime / "weasel.custom.yaml").read_text(encoding="utf-8"))
        self.assertEqual(merged["patch"]["user/keep"], "value")
        self.assertEqual(json.loads((self.project / "config.json").read_text(encoding="utf-8"))["theme_id"], "alpha")
        self.assertEqual((self.rime / "lua" / "skin_switcher_processor.lua").read_text(encoding="utf-8"), "portable processor\n")
        self.assertIn("alpha\tAlpha\t1", (self.rime / "weasel_skin_themes.tsv").read_text(encoding="utf-8"))
        self.assertEqual(len(calls), 1)
        self.assertTrue(list((self.rime / "weasel_skin_backups").glob("*/weasel.custom.yaml")))
        self.assertFalse(list(self.root.rglob("*.tmp")))

    def test_failed_deploy_restores_all_files_and_attempts_rollback_deploy(self):
        before_yaml = (self.rime / "weasel.custom.yaml").read_bytes()
        before_lua = (self.rime / "lua" / "skin_switcher_processor.lua").read_bytes()
        before_config = (self.project / "config.json").read_bytes()
        results = [
            subprocess.CompletedProcess([], 1, "", "invalid yaml"),
            subprocess.CompletedProcess([], 0, "restored", ""),
        ]
        calls = []

        def runner(args, **kwargs):
            calls.append(args)
            return results.pop(0)

        with self.assertRaisesRegex(RuntimeError, "invalid yaml"):
            apply_theme.apply_theme(
                "alpha", self.rime, self.root / "WeaselDeployer.exe", self.project, runner
            )
        self.assertEqual((self.rime / "weasel.custom.yaml").read_bytes(), before_yaml)
        self.assertEqual((self.rime / "lua" / "skin_switcher_processor.lua").read_bytes(), before_lua)
        self.assertEqual((self.project / "config.json").read_bytes(), before_config)
        self.assertEqual(len(calls), 2)

    def test_missing_deployer_fails_before_configuration_changes(self):
        before = (self.rime / "weasel.custom.yaml").read_bytes()
        with self.assertRaisesRegex(RuntimeError, "not found"):
            apply_theme.apply_theme("alpha", self.rime, None, self.project)
        self.assertEqual((self.rime / "weasel.custom.yaml").read_bytes(), before)
        self.assertFalse((self.rime / "weasel_skin_themes.tsv").exists())


class RuntimeSafetyTests(unittest.TestCase):
    def test_config_bounds_and_cached_theme_budget(self):
        config = json.loads((Path(__file__).resolve().parents[1] / "config.json").read_text(encoding="utf-8"))
        validate_overlay_config(config)
        invalid = copy.deepcopy(config)
        invalid["scale"] = 1000000
        with self.assertRaises(ValueError):
            validate_overlay_config(invalid)
        invalid = copy.deepcopy(config)
        invalid["animation"]["breathing"]["steps"] = MAX_BREATHING_STEPS + 1
        with self.assertRaises(ValueError):
            validate_overlay_config(invalid)

        oversized = copy.deepcopy(config)
        oversized["scale"] = 1.5
        oversized["animation"]["breathing"]["steps"] = MAX_BREATHING_STEPS
        with self.assertRaisesRegex(ValueError, "cache|pixels"):
            ThemeAssets().load(oversized)

    def test_bad_hot_reload_keeps_previous_live_objects(self):
        with tempfile.TemporaryDirectory() as temp:
            config_path = Path(temp) / "config.json"
            config_path.write_text('{"scale": 99}', encoding="utf-8")
            app = WeaselOverlayApp.__new__(WeaselOverlayApp)
            app.debug = False
            app.cfg = {"theme_id": "previous"}
            app.cfg_mtime = None
            app.cfg_failed_mtime = None
            app.assets = object()
            app.fx = object()
            app.audio = object()
            app.enabled = True
            app.anim_enabled = True
            old_assets = app.assets
            old_fx = app.fx
            with patch("overlay.CONFIG_PATH", config_path):
                app.load_config()
            self.assertEqual(app.cfg["theme_id"], "previous")
            self.assertIs(app.assets, old_assets)
            self.assertIs(app.fx, old_fx)
            self.assertIsNone(app.cfg_mtime)
            self.assertIsNotNone(app.cfg_failed_mtime)

    def test_switch_request_validation_ignores_temps_and_rejects_unknown_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "weasel_skin_switch_request_1.txt").write_text("chino_cafe", encoding="utf-8")
            (directory / "weasel_skin_switch_request_2.txt").write_text("../../config", encoding="utf-8")
            (directory / "weasel_skin_switch_request_3.txt.tmp").write_text("emilia_frost", encoding="utf-8")
            selected = drain_switch_requests(directory, {"chino_cafe", "emilia_frost"})
            self.assertEqual(selected, "chino_cafe")
            self.assertTrue((directory / "weasel_skin_switch_request_3.txt.tmp").exists())
            self.assertFalse((directory / "weasel_skin_switch_request_2.txt").exists())

    def test_suspend_unhooks_and_resume_rehooks_keyboard_and_audio(self):
        class Audio:
            def __init__(self):
                self.closed = 0
                self.resumed = 0

            def close(self):
                self.closed += 1

            def resume(self):
                self.resumed += 1

        app = WeaselOverlayApp.__new__(WeaselOverlayApp)
        app.audio = Audio()
        calls = []
        app._remove_keyboard_hook = lambda: calls.append("unhook")
        app._install_keyboard_hook = lambda: calls.append("hook")
        self.assertTrue(app._handle_power_event(PBT_APMSUSPEND))
        self.assertTrue(app._handle_power_event(PBT_APMRESUMEAUTOMATIC))
        self.assertEqual(calls, ["unhook", "hook"])
        self.assertEqual((app.audio.closed, app.audio.resumed), (1, 1))

    def test_shutdown_unhooks_keyboard_hook_once(self):
        class Counter:
            def __init__(self):
                self.calls = 0

            def close(self):
                self.calls += 1

            def release(self):
                self.calls += 1

        app = WeaselOverlayApp.__new__(WeaselOverlayApp)
        app._cleaned = False
        app.hwnd = None
        app._hooks = []
        app._kb_hook = 123
        app._mutex = None
        app._switch_process = None
        app._switch_log = None
        app._switch_log_path = None
        app.debug = False
        app.audio = Counter()
        app.dib = Counter()
        app.remove_tray_icon = lambda: None
        with tempfile.TemporaryDirectory() as directory, patch("overlay.RIME_USER_DIR", Path(directory)), patch("overlay.user32.UnhookWindowsHookEx", return_value=True) as unhook:
            app.cleanup()
            app.cleanup()
        unhook.assert_called_once_with(123)
        self.assertIsNone(app._kb_hook)
        self.assertEqual(app.audio.calls, 1)
        self.assertEqual(app.dib.calls, 1)

    def test_audio_failure_closes_stream_retries_and_closes_even_if_stop_fails(self):
        class Stream:
            def __init__(self, fail_start=False):
                self.fail_start = fail_start
                self.closed = False

            def start(self):
                if self.fail_start:
                    raise RuntimeError("device unavailable")

            def stop(self):
                raise RuntimeError("device removed")

            def close(self):
                self.closed = True

        class FakeSoundDevice:
            streams = []

            @classmethod
            def OutputStream(cls, **_kwargs):
                stream = Stream(fail_start=not cls.streams)
                cls.streams.append(stream)
                return stream

        with tempfile.TemporaryDirectory() as temp:
            sounds = Path(temp) / "sounds"
            sounds.mkdir()
            (sounds / "key_soft_0.wav").write_bytes(b"fake")
            engine = audio_engine.AudioEngine(Path(temp))
            with patch.object(audio_engine, "sd", FakeSoundDevice), patch.object(
                audio_engine.wavfile, "read", return_value=(44100, np.zeros(32, dtype=np.int16))
            ):
                engine.load_pack("sounds")
                self.assertTrue(FakeSoundDevice.streams[0].closed)
                engine.load_pack("sounds")
                self.assertEqual(len(FakeSoundDevice.streams), 1)
                with patch.object(audio_engine.time, "monotonic", return_value=engine._stream_retry_at + 1):
                    engine.tick()
                self.assertEqual(len(FakeSoundDevice.streams), 2)
                engine.close()
                self.assertTrue(FakeSoundDevice.streams[1].closed)
                self.assertIsNone(engine._stream)


if __name__ == "__main__":
    unittest.main()
