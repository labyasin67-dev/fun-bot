"""Flag game image delivery: flag PNG as its own plain attachment message, then card."""
import asyncio, sys, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cogs import arcade
def view_strings(view):
    out=[]
    def walk(item):
        txt=getattr(item,"content",None)
        if isinstance(txt,str): out.append(txt)
        for child in getattr(item,"children",[]) or []: walk(child)
    walk(view); return out
class FakeDest:
    def __init__(self):
        self.author=types.SimpleNamespace(display_name="Host",name="Host",display_avatar=None)
        self.channel=types.SimpleNamespace(id=1); self.sent=[]
    async def send(self,*a,**k):
        self.sent.append(k); return types.SimpleNamespace(id=99)
class FlagImageTests(unittest.IsolatedAsyncioTestCase):
    async def test_begin_sends_image_first_then_card(self):
        dest=FakeDest(); marker=object()
        game=arcade.ChatGuessGame(types.SimpleNamespace(),types.SimpleNamespace(id=1),10,title="Flag",prompt="Which country is this flag from? Type the country name.",answers=["Bangladesh"],reveal="Bangladesh",image_file=marker,timeout=120)
        try: await game.begin(dest)
        finally:
            if game.task is not None:
                game.task.cancel(); await asyncio.gather(game.task,return_exceptions=True)
        self.assertEqual(len(dest.sent),2); first,second=dest.sent
        self.assertIs(first.get("file"),marker); self.assertNotIn("view",first)
        self.assertIn("view",second); self.assertNotIn("file",second)
        s=view_strings(second["view"]); self.assertTrue(any("Flag" in x for x in s))
        self.assertFalse(any("attachment://" in x for x in s))
    def test_resolve_existing(self):
        self.assertTrue(arcade._resolve_flag_path("bd").exists())
    def test_resolve_missing_no_crash(self):
        self.assertEqual(arcade._resolve_flag_path("zz-no-such-flag"),Path("data")/"flags"/"zz-no-such-flag.png")
if __name__=="__main__": unittest.main()
