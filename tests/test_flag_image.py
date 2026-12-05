"""Flag / celebrity / landmark are V1: one message, real Embed. Other games stay V2."""
import asyncio, sys, types, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cogs import arcade

class FakeDest:
    def __init__(self):
        self.author = types.SimpleNamespace(display_name="Host", name="Host", display_avatar=None)
        self.channel = types.SimpleNamespace(id=1); self.sent = []
    async def send(self, *a, **k):
        self.sent.append(k); return types.SimpleNamespace(id=99)

class FakeFile:
    def __init__(self, filename):
        self.filename = filename

async def _begin(game, dest):
    try:
        await game.begin(dest)
    finally:
        if game.task is not None:
            game.task.cancel(); await asyncio.gather(game.task, return_exceptions=True)

class V1ImageGameTests(unittest.IsolatedAsyncioTestCase):
    async def test_flag_v1_one_message_embed_plus_file(self):
        dest = FakeDest(); marker = FakeFile("bd.png")
        game = arcade.ChatGuessGame(types.SimpleNamespace(), types.SimpleNamespace(id=1), 10,
            title="Flag", prompt="Which country?", answers=["Bangladesh"], reveal="Bangladesh",
            image_file=marker, timeout=120, v1=True)
        await _begin(game, dest)
        self.assertEqual(len(dest.sent), 1)
        sent = dest.sent[0]
        self.assertNotIn("view", sent)
        self.assertIn("embed", sent)
        self.assertIs(sent.get("files")[0], marker)
        emb = sent["embed"]
        self.assertEqual(getattr(getattr(emb, "image", None), "url", None), "attachment://bd.png")
        self.assertIn("Flag", (emb.title or "") + (emb.description or ""))

    async def test_celebrity_v1_embed_with_url_no_file(self):
        dest = FakeDest()
        game = arcade.ChatGuessGame(types.SimpleNamespace(), types.SimpleNamespace(id=1), 10,
            title="Guess the Celebrity", prompt="Who is this?", answers=["Ada"], reveal="Ada",
            image_url="https://example.com/ada.jpg", timeout=120, v1=True)
        await _begin(game, dest)
        self.assertEqual(len(dest.sent), 1)
        sent = dest.sent[0]
        self.assertNotIn("view", sent); self.assertNotIn("files", sent)
        self.assertEqual(getattr(getattr(sent["embed"], "image", None), "url", None), "https://example.com/ada.jpg")

    async def test_landmark_v1_embed_with_url_no_file(self):
        dest = FakeDest()
        game = arcade.ChatGuessGame(types.SimpleNamespace(), types.SimpleNamespace(id=1), 10,
            title="Guess the Landmark", prompt="What landmark?", answers=["X"], reveal="X",
            image_url="https://example.com/x.jpg", timeout=120, v1=True)
        await _begin(game, dest)
        self.assertEqual(len(dest.sent), 1)
        self.assertEqual(getattr(getattr(dest.sent[0]["embed"], "image", None), "url", None), "https://example.com/x.jpg")

    async def test_v2_default_still_two_messages_file_then_card(self):
        # Any other ChatGuessGame (no v1) stays on V2: file message + card view.
        dest = FakeDest(); marker = FakeFile("bd.png")
        game = arcade.ChatGuessGame(types.SimpleNamespace(), types.SimpleNamespace(id=1), 10,
            title="Flag", prompt="Which country?", answers=["Bangladesh"], reveal="Bangladesh",
            image_file=marker, timeout=120)
        await _begin(game, dest)
        self.assertEqual(len(dest.sent), 2)
        first, second = dest.sent
        self.assertIs(first.get("file"), marker); self.assertNotIn("view", first)
        self.assertIn("view", second); self.assertNotIn("file", second)

    async def test_v1_refresh_edits_embed_not_view(self):
        dest = FakeDest(); marker = FakeFile("bd.png")
        game = arcade.ChatGuessGame(types.SimpleNamespace(), types.SimpleNamespace(id=1), 10,
            title="Flag", prompt="Which country?", answers=["Bangladesh"], reveal="Bangladesh",
            hint="Starts with B.", image_file=marker, timeout=120, v1=True)
        edits = []
        class Msg:
            async def edit(self, *a, **k):
                edits.append(k)
        game.message = Msg(); game.hinted = True; game._hint_shown = False
        await game.refresh()
        self.assertEqual(len(edits), 1)
        self.assertIn("embed", edits[0]); self.assertNotIn("view", edits[0])
        emb = edits[0]["embed"]
        text = (emb.description or "") + " ".join(f.value for f in (emb.fields or []))
        self.assertIn("Starts with B.", text)

    @unittest.skipUnless(
        (Path(__file__).resolve().parents[1] / "data" / "flags" / "bd.png").exists(),
        "Flag PNGs are deployment data (data/flags/*.png) and are not in the repo; "
        "the game already falls back to a text-only prompt when they are missing.",
    )
    def test_resolve_existing(self):
        self.assertTrue(arcade._resolve_flag_path("bd").exists())
    def test_resolve_missing_no_crash(self):
        self.assertEqual(arcade._resolve_flag_path("zz-no-such-flag"), Path("data") / "flags" / "zz-no-such-flag.png")
if __name__ == "__main__":
    unittest.main()
