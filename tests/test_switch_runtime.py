import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import overlay


class SwitchRuntimeTests(unittest.TestCase):
    def test_failed_child_reports_error_and_releases_log(self):
        with tempfile.TemporaryDirectory() as directory:
            app = overlay.WeaselOverlayApp.__new__(overlay.WeaselOverlayApp)
            app._switch_log_path = Path(directory) / "apply.log"
            app._switch_log_path.write_text("[ERROR] deploy failed\n", encoding="utf-8")
            app._switch_log = app._switch_log_path.open("ab")
            app._switch_process = Mock()
            app._switch_process.poll.return_value = 1
            app._queued_theme = None
            app._report_switch_error = Mock()
            app._poll_theme_switch()
            app._report_switch_error.assert_called_once_with("[ERROR] deploy failed")
            self.assertIsNone(app._switch_log)
            self.assertIsNone(app._switch_log_path)
            self.assertIsNone(app._switch_process)
            self.assertFalse(list(Path(directory).glob("*.log")))

    def test_rapid_switches_queue_latest_theme_instead_of_spawning_concurrently(self):
        app = overlay.WeaselOverlayApp.__new__(overlay.WeaselOverlayApp)
        app._discover_themes = lambda: [("alpha", "Alpha"), ("beta", "Beta")]
        app._switch_process = Mock()
        app._queued_theme = None
        with patch("overlay.subprocess.Popen") as spawn:
            app._switch_theme("alpha")
            app._switch_theme("beta")
        spawn.assert_not_called()
        self.assertEqual(app._queued_theme, "beta")

    def test_suspended_timer_does_no_work(self):
        app = overlay.WeaselOverlayApp.__new__(overlay.WeaselOverlayApp)
        app._suspended = True
        app.audio = Mock()
        app._check_switch_request = Mock()
        result = app._on_wndproc(None, overlay.WM_TIMER, overlay.TIMER_TICK_ID, 0)
        self.assertEqual(result, 0)
        app.audio.tick.assert_not_called()
        app._check_switch_request.assert_not_called()

    def test_actual_win32_hook_released_and_reinstalled_on_power_notifications(self):
        # Register a forwarding-only hook in this isolated test process. No input is injected.
        app = overlay.WeaselOverlayApp.__new__(overlay.WeaselOverlayApp)
        app.debug = False
        app._kb_hook = None
        app._kb_cb = overlay.HOOKPROC(
            lambda code, message, data: overlay.user32.CallNextHookEx(None, code, message, data)
        )
        app.audio = Mock()
        try:
            for _ in range(5):
                app._install_keyboard_hook()
                self.assertTrue(app._kb_hook, "Windows did not install the keyboard hook")
                app._handle_power_event(overlay.PBT_APMSUSPEND)
                self.assertIsNone(app._kb_hook)
                self.assertTrue(app._suspended)
                app._handle_power_event(overlay.PBT_APMRESUMEAUTOMATIC)
                self.assertTrue(app._kb_hook)
                self.assertFalse(app._suspended)
                app._remove_keyboard_hook()
                self.assertIsNone(app._kb_hook)
        finally:
            app._remove_keyboard_hook()
        self.assertEqual(app.audio.close.call_count, 5)
        self.assertEqual(app.audio.resume.call_count, 5)


if __name__ == "__main__":
    unittest.main()
