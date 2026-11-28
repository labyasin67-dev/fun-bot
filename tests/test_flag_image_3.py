"""Image games render as ONE V2 message: MediaGallery on top, text in the middle, same image at the end.

Flag files go out as the message attachment (MediaGallery references attachment://...);
celebrity / landmark photos use their remote URL directly in the MediaGallery.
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
            elif media is not None: url=getattr(media,"url",None)
        if isinstance(url,str): urls.append(url)
        for child in getattr(item,"children",[]) or []: walk(child)
    walk(view); return urls
def container_children(view):
    for child in getattr(view,"children",[]) or []:
        if type(child).__name__=="Container":
            return getattr(child,"children",[]) or []
    return []
class FakeDest:
    def __init__(self):
        self.author=types.SimpleNamespace(display_name="Host",name="Host",display_avatar=None)
        self.channel=types.SimpleNamespace(id=1); self.sent=[]
    async def send(self,*a,**k):
        self.sent.append(k); return types.SimpleNamespace(id=99)
class FlagImageTests(unittest.IsolatedAsyncioTestCase):
    async def test_begin_sends_one_message_with_file_and_gallery_top_bottom(self):
        dest=FakeDest(); marker=object()
        game=arcade.ChatGuessGame(types.SimpleNamespace(),types.SimpleNamespace(id=1),10,title="Flag",prompt="Which country is this flag from? Type the country name.",answers=["Bangladesh"],reveal="Bangladesh",image_file=marker,timeout=120)
        try: await game.begin(dest)
        finally:
            if game.task is not None:
                game.task.cancel(); await asyncio.gather(game.task,return_exceptions=True)
        self.assertEqual(len(dest.sent),1); only=dest.sent[0]
        self.assertIs(only.get("file"),marker); self.assertIn("view",only)
        s=view_strings(only["view"]); self.assertTrue(any("Flag" in x for x in s))
        self.assertFalse(any("attachment://" in x for x in s))
        urls=gallery_urls(only["view"]); self.assertEqual(len(urls),2); self.assertTrue(all(u.startswith("attachment://") for u in urls))
        kids=container_children(only["view"])
        self.assertEqual(type(kids[0]).__name__,"MediaGallery"); self.assertEqual(type(kids[-1]).__name__,"MediaGallery")
        self.assertTrue(any(type(c).__name__=="TextDisplay" for c in kids))
    async def test_url_game_sends_one_message_with_remote_gallery(self):
        dest=FakeDest()
        game=arcade.ChatGuessGame(types.SimpleNamespace(),types.SimpleNamespace(id=1),10,title="Guess the Celebrity",prompt="Who is this?",answers=["Ada"],reveal="Ada",image_url="https://example.com/ada.jpg",timeout=120)
        try: await game.begin(dest)
        finally:
            if game.task is not None:
                game.task.cancel(); await asyncio.gather(game.task,return_exceptions=True)
        self.assertEqual(len(dest.sent),1); only=dest.sent[0]
        self.assertNotIn("file",only); self.assertIn("view",only)
        self.assertEqual(gallery_urls(only["view"]),["https://example.com/ada.jpg","https://example.com/ada.jpg"])
        self.assertFalse(any("example.com" in x for x in view_strings(only["view"])))
    async def test_text_only_game_has_no_gallery(self):
        dest=FakeDest()
        game=arcade.ChatGuessGame(types.SimpleNamespace(),types.SimpleNamespace(id=1),10,title="Pattern Puzzle",prompt="What comes next?",answers=["X"],reveal="X",timeout=120)
        try: await game.begin(dest)
        finally:
            if game.task is not None:
                game.task.cancel(); await asyncio.gather(game.task,return_exceptions=True)
        self.assertEqual(len(dest.sent),1); only=dest.sent[0]
        self.assertNotIn("file",only); self.assertEqual(gallery_urls(only["view"]),[])
    def test_resolve_existing(self):
        self.assertTrue(arcade._resolve_flag_path("bd").exists())
    def test_resolve_missing_no_crash(self):
        self.assertEqual(arcade._resolve_flag_path("zz-no-such-flag"),Path("data")/"flags"/"zz-no-such-flag.png")
if __name__=="__main__": unittest.main()
