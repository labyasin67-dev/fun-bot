"""Image games: one V2 message. TextDisplay -> MediaGallery (photo, once) -> TextDisplay (timer + who started).

The discord.File object itself goes into MediaGalleryItem, and the same File goes
out in files=[...] (canonical discord.py pattern). The gallery never gets a
hand-built attachment:// string. Remote photos use their URL directly.
Text-only games keep a single TextDisplay (timer + starter stay in the main text).
"""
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
def gallery_urls(view):
    urls=[]
    def walk(item):
        url=getattr(item,"url",None)
        if not isinstance(url,str):
            media=getattr(item,"media",None)
            if isinstance(media,str): url=media
            elif media is not None:
                url=getattr(media,"url",None)
                if not isinstance(url,str):
                    fn=getattr(media,"filename",None)
                    if isinstance(fn,str): url=f"attachment://{fn}"
        if isinstance(url,str): urls.append(url)
        for child in getattr(item,"children",[]) or []: walk(child)
    walk(view); return urls
def container_children(view):
    for child in getattr(view,"children",[]) or []:
        if type(child).__name__=="Container":
            return getattr(child,"children",[]) or []
    return []
def text_displays(view):
    return [getattr(c,"content","") for c in container_children(view) if type(c).__name__=="TextDisplay"]
class FakeDest:
    def __init__(self):
        self.author=types.SimpleNamespace(display_name="Host",name="Host",display_avatar=None)
        self.channel=types.SimpleNamespace(id=1); self.sent=[]
    async def send(self,*a,**k):
        self.sent.append(k); return types.SimpleNamespace(id=99)
class FlagImageTests(unittest.IsolatedAsyncioTestCase):
    async def test_flag_one_message_file_in_gallery_and_files(self):
        dest=FakeDest(); marker=types.SimpleNamespace(filename="bd.png")
        game=arcade.ChatGuessGame(types.SimpleNamespace(),types.SimpleNamespace(id=1),10,title="Flag",prompt="Which country is this flag from? Type the country name.",answers=["Bangladesh"],reveal="Bangladesh",image_file=marker,timeout=120)
        try: await game.begin(dest)
        finally:
            if game.task is not None:
                game.task.cancel(); await asyncio.gather(game.task,return_exceptions=True)
        self.assertEqual(len(dest.sent),1); only=dest.sent[0]
        self.assertEqual(only.get("files"),[marker]); self.assertNotIn("file",only); self.assertIn("view",only)
        self.assertFalse(any("attachment://" in x for x in view_strings(only["view"])))
        self.assertEqual(gallery_urls(only["view"]),["attachment://bd.png"])
        self.assertEqual([type(c).__name__ for c in container_children(only["view"])],["TextDisplay","MediaGallery","TextDisplay"])
        texts=text_displays(only["view"]); self.assertIn("Flag",texts[0])
        self.assertIn("Ends",texts[1]); self.assertIn("Started by Host",texts[1])
        self.assertNotIn("Started by",texts[0])
    async def test_url_game_one_message_photo_once_then_timer_starter(self):
        dest=FakeDest()
        game=arcade.ChatGuessGame(types.SimpleNamespace(),types.SimpleNamespace(id=1),10,title="Guess the Celebrity",prompt="Who is this?",answers=["Ada"],reveal="Ada",image_url="https://example.com/ada.jpg",timeout=120)
        try: await game.begin(dest)
        finally:
            if game.task is not None:
                game.task.cancel(); await asyncio.gather(game.task,return_exceptions=True)
        self.assertEqual(len(dest.sent),1); only=dest.sent[0]
        self.assertNotIn("files",only); self.assertNotIn("file",only); self.assertIn("view",only)
        self.assertEqual(gallery_urls(only["view"]),["https://example.com/ada.jpg"])
        self.assertFalse(any("example.com" in x for x in view_strings(only["view"])))
        self.assertEqual([type(c).__name__ for c in container_children(only["view"])],["TextDisplay","MediaGallery","TextDisplay"])
        texts=text_displays(only["view"]); self.assertIn("Ends",texts[1]); self.assertIn("Started by Host",texts[1])
    async def test_text_only_game_single_text_display(self):
        dest=FakeDest()
        game=arcade.ChatGuessGame(types.SimpleNamespace(),types.SimpleNamespace(id=1),10,title="Pattern Puzzle",prompt="What comes next?",answers=["X"],reveal="X",timeout=120)
        try: await game.begin(dest)
        finally:
            if game.task is not None:
                game.task.cancel(); await asyncio.gather(game.task,return_exceptions=True)
        self.assertEqual(len(dest.sent),1); only=dest.sent[0]
        self.assertNotIn("files",only); self.assertNotIn("file",only); self.assertEqual(gallery_urls(only["view"]),[])
        self.assertEqual([type(c).__name__ for c in container_children(only["view"])],["TextDisplay"])
        s=" ".join(view_strings(only["view"])); self.assertIn("Ends",s); self.assertIn("Started by Host",s)
    def test_resolve_existing(self):
        self.assertTrue(arcade._resolve_flag_path("bd").exists())
    def test_resolve_missing_no_crash(self):
        self.assertEqual(arcade._resolve_flag_path("zz-no-such-flag"),Path("data")/"flags"/"zz-no-such-flag.png")
if __name__=="__main__": unittest.main()
