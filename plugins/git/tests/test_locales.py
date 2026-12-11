"""Check dynamically prefixed helper messages as well as ordinary Bash keys."""

import ast
from collections import Counter
from pathlib import Path
import string
import sys
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parents[1] / "lib"))
from atm_plugin_i18n import LOCALES, read_catalog


class LocaleTests(unittest.TestCase):
    def test_helpers_have_translations_and_preserve_every_format_field(self):
        tree = ast.parse((PLUGIN / "packages.py").read_text())
        keys = {"ATM_PLUGIN_GIT_" + node.args[0].value for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr"
                and node.args and isinstance(node.args[0], ast.Constant)}
        config = ast.parse((PLUGIN / "config_state.py").read_text())
        for node in config.body:
            if isinstance(node, ast.Assign) and any(isinstance(name, ast.Name) and name.id == "DEFAULT_MESSAGES" for name in node.targets):
                keys.update("ATM_PLUGIN_GIT_CONFIG_" + key for key in ast.literal_eval(node.value))
        formatter = string.Formatter()
        english = read_catalog(PLUGIN / "lang/en-us.lang")
        self.assertFalse(keys - english.keys())
        for locale in LOCALES:
            translated = read_catalog(PLUGIN / "lang" / (locale + ".lang"))
            self.assertEqual(set(translated), set(english))
            for key in keys:
                with self.subTest(locale=locale, key=key):
                    source = Counter((f, s, c) for _, f, s, c in formatter.parse(english[key]) if f is not None)
                    target = Counter((f, s, c) for _, f, s, c in formatter.parse(translated[key]) if f is not None)
                    self.assertEqual(target, source)


if __name__ == "__main__":
    unittest.main()
