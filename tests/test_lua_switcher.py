"""Run the shipped Lua modules with a minimal Rime API in Lua 5.4."""
import tempfile
import time
import unittest
from pathlib import Path

from lupa.lua54 import LuaRuntime

PROJECT = Path(__file__).resolve().parents[1]


class LuaSwitcherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "weasel_skin_themes.tsv").write_text("chino_cafe\tChino\t1\n", encoding="utf-8")
        (self.root / "weasel_skin_heartbeat.txt").write_text(str(int(time.time())), encoding="ascii")
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().ROOT = self.root.as_posix()
        self.lua.execute('''
            rime_api = {get_user_data_dir = function(self) return ROOT end}
            context = {
                input = "/skin", clear_count = 0, properties = {},
                is_composing = function(self) return true end,
                has_menu = function(self) return true end,
                get_selected_candidate = function(self) return {type="skin_switch:chino_cafe"} end,
                clear = function(self) self.input=""; self.clear_count=self.clear_count+1 end,
                push_input = function(self, text) self.input=self.input..text end,
                set_property = function(self, key, value) self.properties[key]=value end,
                get_property = function(self, key) return self.properties[key] or "" end
            }
            context.select_notifier = {connect=function(self, fn)
                context.on_select=fn
                return {disconnect=function(self) context.on_select=nil end}
            end}
            env = {engine={context=context, schema={page_size=7}}}
            key = {
                release=function(self) return false end, repr=function(self) return "space" end,
                ctrl=function(self) return false end, alt=function(self) return false end,
                super=function(self) return false end
            }
            Candidate = function(kind, start, finish, text, comment)
                return {type=kind, text=text, comment=comment}
            end
        ''')
        self.processor = self.lua.execute((PROJECT / "rime_lua/skin_switcher_processor.lua").read_text(encoding="utf-8"))

    def tearDown(self):
        self.temp.cleanup()

    def select(self):
        return self.processor.func(self.lua.globals().key, self.lua.globals().env)

    def test_atomic_request_in_rime_directory_then_clear(self):
        self.assertEqual(self.select(), 1)
        requests = list(self.root.glob("weasel_skin_switch_request_*.txt"))
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].read_text(encoding="utf-8"), "chino_cafe")
        self.assertFalse(list(self.root.glob("*.tmp")))
        self.assertEqual(self.lua.globals().context.input, "")

    def test_failed_write_shows_error_and_keeps_switch_menu(self):
        self.lua.execute('''
            local original_open = io.open
            io.open = function(path, mode)
                if path:sub(-4)==".tmp" then return nil, "access denied" end
                return original_open(path, mode)
            end
        ''')
        self.assertEqual(self.select(), 1)
        self.assertIn("权限", self.lua.globals().context.properties.weasel_skin_error)
        self.assertEqual(self.lua.globals().context.input, "/skin")
        self.assertFalse(list(self.root.glob("weasel_skin_switch_request_*.txt")))

    def test_failed_rename_cleans_temp_and_reports_error(self):
        self.lua.execute('os.rename=function(a,b) return nil, "access denied" end')
        self.assertEqual(self.select(), 1)
        self.assertIn("权限", self.lua.globals().context.properties.weasel_skin_error)
        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_unknown_theme_rejected_before_request(self):
        self.lua.execute('context.get_selected_candidate=function(self) return {type="skin_switch:unknown"} end')
        self.select()
        self.assertIn("未安装", self.lua.globals().context.properties.weasel_skin_error)
        self.assertFalse(list(self.root.glob("weasel_skin_switch_request_*.txt")))

    def test_stopped_overlay_is_visible_failure(self):
        (self.root / "weasel_skin_heartbeat.txt").unlink()
        self.select()
        self.assertIn("未运行", self.lua.globals().context.properties.weasel_skin_error)
        self.assertFalse(list(self.root.glob("weasel_skin_switch_request_*.txt")))

    def test_mouse_selection_and_notifier_cleanup(self):
        self.processor.init(self.lua.globals().env)
        self.lua.globals().context.on_select(self.lua.globals().context)
        self.assertEqual(len(list(self.root.glob("weasel_skin_switch_request_*.txt"))), 1)
        self.processor.fini(self.lua.globals().env)
        self.assertIsNone(self.lua.globals().context.on_select)

    def test_translator_displays_local_and_async_failure(self):
        translator = self.lua.execute((PROJECT / "rime_lua/skin_switcher_translator.lua").read_text(encoding="utf-8"))
        seen = []
        self.lua.globals()["yield"] = lambda candidate: seen.append((candidate.type, candidate.text))
        self.lua.globals().context.properties.weasel_skin_error = "请求写入失败"
        segment = self.lua.table_from({"start": 0, "_end": 5})
        translator.func("/skin", segment, self.lua.globals().env)
        self.assertEqual(seen[0], ("skin_err", "请求写入失败"))
        self.assertIn(("skin_switch:chino_cafe", "Chino"), seen)
        (self.root / "weasel_skin_status.tsv").write_text(f"{int(time.time())}\terror\t部署失败\n", encoding="utf-8")
        seen.clear()
        translator.func("/skin", segment, self.lua.globals().env)
        self.assertEqual(seen[0], ("skin_err", "部署失败"))


if __name__ == "__main__":
    unittest.main()
