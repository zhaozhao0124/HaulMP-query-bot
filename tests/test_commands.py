import unittest
from unittest.mock import patch

import hmp_bot.commands as commands
from hmp_bot.commands import COMMANDS, render_menu, render_usage


class CommandMenuTests(unittest.TestCase):
    def test_menu_lists_every_registered_command(self):
        text = render_menu()
        for spec in COMMANDS:
            self.assertIn(spec.title, text)
            self.assertIn(spec.description, text)
        self.assertIn("HMP查询", text)
        self.assertIn("HMP服务器", text)
        self.assertIn("HMP定位", text)
        self.assertIn("菜单", text)

    def test_menu_uses_configured_query_triggers(self):
        text = render_menu(["查一查"])
        self.assertIn("查一查 玩家名或 HMP ID", text)
        self.assertNotIn("HMP查询 / HaulMP查询", text)

    def test_menu_adds_new_command_spec_automatically(self):
        extra = commands.CommandSpec("demo", "示例新功能", "示例指令", "这是一条自动加入菜单的说明", "示例指令")
        with patch.object(commands, "COMMANDS", COMMANDS + (extra,)):
            text = commands.render_menu()
        self.assertIn("示例新功能", text)
        self.assertIn("这是一条自动加入菜单的说明", text)

    def test_usage_keeps_command_examples(self):
        text = render_usage()
        self.assertIn("HMP查询 kyyz", text)
        self.assertIn("HMP服务器", text)
        self.assertIn("HMP定位 kyyz", text)
        self.assertIn("菜单", text)


if __name__ == "__main__":
    unittest.main()
