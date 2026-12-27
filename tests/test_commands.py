import unittest
from unittest.mock import patch

import hmp_bot.commands as commands
from hmp_bot.commands import COMMANDS, render_menu, render_usage


class CommandMenuTests(unittest.TestCase):
    def test_menu_lists_every_registered_command(self):
        text = render_menu()
        self.assertEqual(text, "【HaulMP 查询机器人 · 指令菜单】\nHMP查询\nHaulMP查询\nHMP服务器\nHMP定位\nHMP菜单")
        self.assertNotIn("用法", text)
        self.assertNotIn("说明", text)
        self.assertNotIn("提示", text)

    def test_menu_uses_configured_query_triggers(self):
        text = render_menu(["查一查"])
        self.assertEqual(text.splitlines()[1:], ["查一查", "HMP服务器", "HMP定位", "HMP菜单"])

    def test_menu_adds_new_command_spec_automatically(self):
        extra = commands.CommandSpec("demo", "示例新指令", "示例新指令")
        with patch.object(commands, "COMMANDS", COMMANDS + (extra,)):
            text = commands.render_menu()
        self.assertIn("示例新指令", text)

    def test_usage_keeps_command_examples(self):
        text = render_usage()
        self.assertIn("HMP查询 kyyz", text)
        self.assertIn("HMP服务器", text)
        self.assertIn("HMP定位 kyyz", text)
        self.assertIn("HMP菜单", text)


if __name__ == "__main__":
    unittest.main()
