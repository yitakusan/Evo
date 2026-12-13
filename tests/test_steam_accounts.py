"""Steam 启动项账号选择（临时登录列表、模拟注册表，不碰本机 Steam）。"""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from _bootstrap import CODE, ensure_path

ensure_path(CODE)
with patch.dict(sys.modules, winreg=MagicMock()):
    import steam_apex_options
    import steam_nicknames


USERS = '''"users" {
    "76561197960265729" { "MostRecent" "1" "PersonaName" "同名" "AccountName" "private" }
    "76561197960265730" { "PersonaName" "同名" "MostRecent" "0" }
}'''


class SteamAccountsTest(unittest.TestCase):
    def test_active_wins_even_if_most_recent_disagrees(self):
        accounts = steam_nicknames._accounts(USERS, "2")
        self.assertEqual(accounts, [("1", "同名", ""), ("2", "同名", "current")])

    def test_recent_is_not_current(self):
        for active in (None, "0", "3"):
            self.assertEqual(steam_nicknames._accounts(USERS, active),
                             [("1", "同名", "recent"), ("2", "同名", "")])

    def test_ambiguous_or_missing_recent(self):
        for text in (USERS.replace('"0"', '"1"'), USERS.replace('"1"', '"0"')):
            self.assertEqual(steam_nicknames._accounts(text), [("1", "同名", ""), ("2", "同名", "")])

    def test_unavailable_registry(self):
        registry = steam_nicknames.winreg
        with patch.object(registry, "OpenKey", side_effect=PermissionError):
            self.assertIsNone(steam_nicknames._active_user())
        for value in ((0, registry.REG_DWORD), ("2", registry.REG_SZ), (2**32, registry.REG_DWORD)):
            with patch.object(registry, "QueryValueEx", return_value=value):
                self.assertIsNone(steam_nicknames._active_user())

    def test_read_choices(self):
        registry = steam_nicknames.winreg
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config" / "loginusers.vdf"
            path.parent.mkdir()
            path.write_text(USERS, encoding="utf-8-sig")
            with (patch.object(registry, "OpenKey") as open_key,
                  patch.object(registry, "QueryValueEx", side_effect=[
                      (directory, registry.REG_SZ), (2, registry.REG_DWORD)]) as query):
                folder, choices = steam_apex_options.accounts("test")
            self.assertEqual(folder, Path(directory))
            open_key.assert_called_with(registry.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess")
            self.assertEqual(query.call_args.args[1], "ActiveUser")
            self.assertEqual(list(choices.values()), [("1", "同名", ""), ("2", "同名", "current")])
            self.assertTrue(all(len(key) == 64 for key in choices))
            self.assertEqual(path.read_text(encoding="utf-8-sig"), USERS)


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SteamAccountsTest)
    return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()


if __name__ == "__main__":
    unittest.main()
