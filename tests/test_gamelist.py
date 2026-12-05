"""The .games menu must not have blank lines / stray ** lines between games."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cogs.arcade import MENU_GAMES, build_menu_embed
from utils import V2Card
class GamelistTests(unittest.TestCase):
    def test_menu_has_no_gaps_between_entries(self):
        card=build_menu_embed(list(MENU_GAMES)); text=card._text(); lines=text.splitlines()
        first_game=next(i for i,l in enumerate(lines) if l.startswith("<:") or l.startswith("\U0001F0CF"))
        game_block="\n".join(lines[first_game:])
        self.assertNotIn("\n\n",game_block)
        self.assertNotIn("\n**\n",text)
        self.assertTrue(lines[0].startswith("## "))
    def test_empty_name_field_renders_value_only(self):
        card=V2Card(title="T",description="D"); card.add_field(name="",value="just the value",inline=False)
        text=card._text(); self.assertIn("just the value",text); self.assertNotIn("**\njust the value",text)
if __name__=="__main__": unittest.main()
