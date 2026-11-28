"""The .games menu must have no gaps: game lines on consecutive lines,
no stray blank lines between entries, no empty-name "**" lines.

The old build split the list into 1024-char fields and V2Card rendered each
empty-name field as "**\\n<lines>", joined with "\\n\\n" — a blank line
plus a stray "**" line between field groups. Runs under run_stub_tests.py.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import V2Card  # noqa: E402

from cogs.arcade import MENU_GAMES, build_menu_embed  # noqa: E402


class GamelistTests(unittest.TestCase):
    def test_menu_has_no_gaps_between_entries(self):
        card = build_menu_embed(MENU_GAMES)
        self.assertEqual(len(card.fields), 1)
        text = card._text()
        self.assertNotIn("**\n", text)
        for _key, _emoji, title, _blurb in MENU_GAMES:
            self.assertIn(f"**{title}**", text)
        ordered_titles = sorted(g[2] for g in MENU_GAMES)
        first = text.index(f"**{ordered_titles[0]}**")
        last = text.index(f"**{ordered_titles[-1]}**")
        block = text[first:last]
        self.assertNotIn("\n\n", block)

    def test_empty_field_name_renders_value_only(self):
        card = V2Card(title="T")
        card.add_field(name="", value="a\nb", inline=False)
        text = card._text()
        self.assertIn("a\nb", text)
        self.assertNotIn("**\n", text)


if __name__ == "__main__":
    unittest.main()
