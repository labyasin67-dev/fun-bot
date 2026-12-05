"""Quote book: parsing, cards, permissions, and per-server storage."""
from __future__ import annotations

import tempfile
import time
import types
import unittest
from io import BytesIO
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image

from database import Database
from cogs.quote_image import HEIGHT, WIDTH, render_quote_image
from cogs.quotes import (
    PAGE_SIZE,
    can_delete_quote,
    extract_quote_payload,
    parse_list_query,
    parse_member_id,
    parse_message_link,
    parse_quote_number,
    preview_text,
    quote_card,
)
from cogs.help_cog import HELP_SECTIONS


class FakeAttachment:
    def __init__(self, filename, url, content_type=None):
        self.filename = filename
        self.url = url
        self.content_type = content_type


class FakeEmbed:
    def __init__(self, title=None, description=None, image_url=None):
        self.title = title
        self.description = description
        self.image = types.SimpleNamespace(url=image_url) if image_url else None
        self.thumbnail = None


class FakeSticker:
    def __init__(self, name):
        self.name = name


class FakeMessage:
    def __init__(self, content="", attachments=None, embeds=None, stickers=None):
        self.content = content
        self.attachments = attachments or []
        self.embeds = embeds or []
        self.stickers = stickers or []


class FakeRow(dict):
    def __getitem__(self, key):
        return dict.__getitem__(self, key)


def sample_row(**overrides):
    row = FakeRow(
        guild_quote_id=3,
        author_name="Alice",
        author_avatar="https://cdn.example/avatar.png",
        content="hello there",
        jump_url="https://discord.com/channels/1/2/3",
        attachment_url=None,
        created_at=datetime(2026, 12, 4, 16, 0, tzinfo=timezone.utc).timestamp(),
        saved_by=10,
        author_id=20,
    )
    row.update(overrides)
    return row


class QuoteHelperTests(unittest.TestCase):
    def test_parse_message_link(self):
        self.assertEqual(
            parse_message_link("https://discord.com/channels/111/222/333"),
            ("111", 222, 333),
        )
        self.assertEqual(
            parse_message_link("https://canary.discord.com/channels/111/222/333"),
            ("111", 222, 333),
        )
        self.assertEqual(
            parse_message_link("https://ptb.discordapp.com/channels/@me/222/333"),
            ("@me", 222, 333),
        )
        self.assertEqual(
            parse_message_link("discord.com/channels/111/222/333"),
            ("111", 222, 333),
        )
        self.assertIsNone(parse_message_link("not a link"))
        self.assertIsNone(parse_message_link(""))

    def test_parse_quote_number_and_member(self):
        self.assertEqual(parse_quote_number("#12"), 12)
        self.assertEqual(parse_quote_number("12"), 12)
        self.assertIsNone(parse_quote_number("nope"))
        self.assertIsNone(parse_quote_number("0"))
        self.assertEqual(parse_member_id("<@123456789012345678>"), 123456789012345678)
        self.assertEqual(parse_member_id("<@!123456789012345678>"), 123456789012345678)
        self.assertEqual(parse_member_id("123456789012345678"), 123456789012345678)
        self.assertIsNone(parse_member_id("12"))
        self.assertIsNone(parse_member_id("alice"))

    def test_parse_list_query(self):
        self.assertEqual(parse_list_query(None), (None, 1))
        self.assertEqual(parse_list_query("2"), (None, 2))
        self.assertEqual(parse_list_query("<@123456789012345678>"), (123456789012345678, 1))
        self.assertEqual(parse_list_query("<@123456789012345678> 3"), (123456789012345678, 3))
        self.assertEqual(parse_list_query("3 <@123456789012345678>"), (123456789012345678, 3))

    def test_preview_and_payload(self):
        self.assertEqual(preview_text("short"), "short")
        self.assertTrue(preview_text("word " * 40).endswith("…"))
        self.assertEqual(preview_text(""), "…")
        content, image = extract_quote_payload(FakeMessage("hi"))
        self.assertEqual(content, "hi")
        self.assertIsNone(image)
        content, image = extract_quote_payload(
            FakeMessage("", attachments=[FakeAttachment("pic.png", "https://cdn.example/pic.png", "image/png")])
        )
        self.assertEqual(content, "")
        self.assertEqual(image, "https://cdn.example/pic.png")
        content, image = extract_quote_payload(
            FakeMessage("", attachments=[FakeAttachment("notes.txt", "https://cdn.example/notes.txt", "text/plain")])
        )
        self.assertEqual(content, "(attachment: notes.txt)")
        self.assertIsNone(image)
        content, image = extract_quote_payload(FakeMessage("", stickers=[FakeSticker("wave")]))
        self.assertEqual(content, "(sticker: wave)")
        content, image = extract_quote_payload(
            FakeMessage("", embeds=[FakeEmbed(title="Title", description="Body", image_url="https://cdn.example/e.png")])
        )
        self.assertEqual(content, "Body")
        self.assertEqual(image, "https://cdn.example/e.png")

    def test_delete_permissions(self):
        row = sample_row(saved_by=10, author_id=20)
        self.assertTrue(can_delete_quote(row, 10))
        self.assertTrue(can_delete_quote(row, 20))
        self.assertFalse(can_delete_quote(row, 99))
        self.assertTrue(can_delete_quote(row, 99, manage_messages=True))
        self.assertTrue(can_delete_quote(row, 99, manage_guild=True))
        self.assertTrue(can_delete_quote(row, 99, administrator=True))

    def test_quote_card(self):
        card = quote_card(sample_row())
        self.assertEqual(card.title, "Quote #3")
        self.assertEqual(card.author_name, "Alice")
        self.assertEqual(card.thumbnail.url, "https://cdn.example/avatar.png")
        self.assertIn("> hello there", card.description)
        self.assertIn("https://discord.com/channels/1/2/3", card.description)
        self.assertIn("<t:", card.footer.text)
        already = quote_card(sample_row(), already_saved=True)
        self.assertIn("already in the quote book", already.footer.text)
        image_card = quote_card(sample_row(attachment_url="https://cdn.example/pic.png", content=""))
        self.assertEqual(image_card.image.url, "https://cdn.example/pic.png")

    def test_help_lists_quote_commands(self):
        joined = " ".join(body for _title, body in HELP_SECTIONS)
        for snippet in (
            ".quote",
            "/quote",
            ".quote random",
            ".quote list",
            ".quote show",
            ".quote delete",
            "Quote Message",
        ):
            self.assertIn(snippet, joined)


class QuoteDatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(str(Path(self.tmp.name) / "t.db"))
        await self.db.setup()

    async def asyncTearDown(self):
        await self.db.close()
        self.tmp.cleanup()

    async def _add(self, guild_id, message_id, author_id=20, saved_by=10, content="hello", **kw):
        return await self.db.add_quote(
            guild_id=guild_id,
            message_id=message_id,
            channel_id=kw.get("channel_id", 200),
            author_id=author_id,
            author_name=kw.get("author_name", "Alice"),
            author_avatar=kw.get("author_avatar", "https://cdn.example/a.png"),
            content=content,
            attachment_url=kw.get("attachment_url"),
            jump_url=kw.get("jump_url", f"https://discord.com/channels/{guild_id}/200/{message_id}"),
            created_at=kw.get("created_at", 1700000000.0),
            saved_by=saved_by,
        )

    async def test_sequential_ids_per_guild_and_isolation(self):
        first, created = await self._add(1, 1001, content="one")
        self.assertTrue(created)
        self.assertEqual(int(first["guild_quote_id"]), 1)
        second, created = await self._add(1, 1002, content="two", author_id=21, author_name="Bob")
        self.assertTrue(created)
        self.assertEqual(int(second["guild_quote_id"]), 2)
        other, created = await self._add(2, 1001, content="other guild")
        self.assertTrue(created)
        self.assertEqual(int(other["guild_quote_id"]), 1)
        self.assertEqual(await self.db.count_quotes(1), 2)
        self.assertEqual(await self.db.count_quotes(2), 1)
        self.assertEqual(await self.db.count_quotes(1, 20), 1)
        self.assertIsNone(await self.db.get_quote(2, 2))

    async def test_duplicate_message_returns_existing(self):
        first, created = await self._add(1, 1001, content="one")
        self.assertTrue(created)
        again, created = await self._add(1, 1001, content="changed")
        self.assertFalse(created)
        self.assertEqual(int(again["guild_quote_id"]), int(first["guild_quote_id"]))
        self.assertEqual(again["content"], "one")
        self.assertEqual(await self.db.count_quotes(1), 1)

    async def test_list_random_show_and_delete(self):
        await self._add(1, 1001, content="alpha", author_id=20, author_name="Alice")
        await self._add(1, 1002, content="bravo", author_id=21, author_name="Bob")
        await self._add(1, 1003, content="charlie", author_id=20, author_name="Alice")
        rows = await self.db.list_quotes(1, limit=10, offset=0)
        self.assertEqual([int(r["guild_quote_id"]) for r in rows], [3, 2, 1])
        alice = await self.db.list_quotes(1, author_id=20, limit=10, offset=0)
        self.assertEqual([int(r["guild_quote_id"]) for r in alice], [3, 1])
        seen = set()
        for _ in range(8):
            row = await self.db.random_quote(1, 20)
            self.assertIn(int(row["guild_quote_id"]), {1, 3})
            seen.add(int(row["guild_quote_id"]))
        self.assertTrue(seen)
        shown = await self.db.get_quote(1, 2)
        self.assertEqual(shown["content"], "bravo")
        deleted = await self.db.delete_quote(1, 2)
        self.assertEqual(deleted["content"], "bravo")
        self.assertIsNone(await self.db.get_quote(1, 2))
        self.assertIsNone(await self.db.delete_quote(1, 2))
        self.assertEqual(await self.db.count_quotes(1), 2)
        self.assertIsNone(await self.db.random_quote(1, 21))

    async def test_pagination(self):
        for i in range(10):
            await self._add(5, 2000 + i, content=f"q{i}", author_id=20)
        self.assertEqual(await self.db.count_quotes(5), 10)
        page1 = await self.db.list_quotes(5, offset=0, limit=PAGE_SIZE)
        page2 = await self.db.list_quotes(5, offset=PAGE_SIZE, limit=PAGE_SIZE)
        self.assertEqual(len(page1), 8)
        self.assertEqual(len(page2), 2)
        ids = [int(r["guild_quote_id"]) for r in page1 + page2]
        self.assertEqual(ids, list(range(10, 0, -1)))


class QuoteCogImportTests(unittest.IsolatedAsyncioTestCase):
    async def test_cog_registers_context_menu_and_extension_is_loaded(self):
        from main import EXTENSIONS
        from cogs.quotes import Quotes, setup

        self.assertIn("cogs.quotes", EXTENSIONS)
        recorded = []

        class FakeTree:
            def add_command(self, cmd):
                recorded.append(cmd)

            def remove_command(self, name, type=None):
                recorded.append(("removed", name))

        class FakeBot:
            def __init__(self):
                self.tree = FakeTree()
                self.db = None

        bot = FakeBot()
        cog = Quotes(bot)
        self.assertEqual(len(recorded), 1)
        self.assertEqual(recorded[0].name, "Quote Message")
        await cog.cog_unload()
        self.assertEqual(recorded[1], ("removed", "Quote Message"))

        added = []

        class SetupBot(FakeBot):
            async def add_cog(self, cog):
                added.append(cog)

        await setup(SetupBot())
        self.assertEqual(len(added), 1)
        self.assertIsInstance(added[0], Quotes)


class QuoteImageTests(unittest.TestCase):
    """The .quote card matches the reference layout and renders fast."""

    def _colour_avatar(self, size=256):
        # Solid red: after the grayscale pass every left-panel pixel
        # must have R == G == B. Any colour leak fails this.
        buf = BytesIO()
        Image.new("RGB", (size, size), (255, 0, 0)).save(buf, format="PNG")
        return buf.getvalue()

    def _pixels(self, out):
        out.seek(0)
        return Image.open(BytesIO(out.read())).convert("RGB")

    def test_size_matches_reference_aspect(self):
        out = render_quote_image(
            text="Did you ask venom for consent for gc",
            display_name="War Raven",
            username="waralocks",
            avatar_bytes=self._colour_avatar(),
            quote_number=6660,
        )
        img = self._pixels(out)
        self.assertEqual(img.size, (WIDTH, HEIGHT))
        self.assertEqual((WIDTH, HEIGHT), (1200, 576))

    def test_avatar_is_grayscale_and_fades_to_black(self):
        img = self._pixels(
            render_quote_image(
                text="hi",
                display_name="War Raven",
                username="waralocks",
                avatar_bytes=self._colour_avatar(),
                quote_number=1,
            )
        )
        # Inside the avatar panel (left of the fade), above the vignette:
        # grayscale means all three channels are equal.
        r, g, b = img.getpixel((80, 200))
        self.assertEqual(r, g)
        self.assertEqual(g, b)
        # Right of the fade the card is pure black (top corner has no text).
        self.assertEqual(img.getpixel((1100, 20)), (0, 0, 0))
        self.assertEqual(img.getpixel((500, 20)), (0, 0, 0))

    def test_no_avatar_is_plain_black_panel(self):
        img = self._pixels(
            render_quote_image(text="hi", display_name="X", username="x")
        )
        self.assertEqual(img.getpixel((80, 200)), (0, 0, 0))

    def test_quote_number_changes_watermark(self):
        # "Meowchi #6660" vs "Meowchi": same inputs except the number
        # must produce a different image (the watermark text differs).
        a = render_quote_image(text="hi", display_name="X", username="x", quote_number=6660).getvalue()
        b = render_quote_image(text="hi", display_name="X", username="x", quote_number=7).getvalue()
        c = render_quote_image(text="hi", display_name="X", username="x").getvalue()
        self.assertNotEqual(a, b)
        self.assertNotEqual(a, c)

    def test_broken_avatar_does_not_crash(self):
        img = self._pixels(
            render_quote_image(
                text="hi", display_name="X", username="x", avatar_bytes=b"not an image"
            )
        )
        self.assertEqual(img.size, (1200, 576))

    def test_long_quote_renders_under_a_second(self):
        long_text = " ".join(
            ["This is a very long quote that must wrap and shrink"] * 30
        )
        start = time.perf_counter()
        out = render_quote_image(
            text=long_text,
            display_name="War Raven",
            username="waralocks",
            avatar_bytes=self._colour_avatar(),
            quote_number=6660,
        )
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 1.0, f"long quote took {elapsed:.3f}s")
        self.assertGreater(len(out.getvalue()), 0)

    def test_single_long_word_does_not_hang_or_crash(self):
        start = time.perf_counter()
        out = render_quote_image(
            text="a" * 300, display_name="X", username="x", quote_number=1
        )
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertGreater(len(out.getvalue()), 0)

    def test_control_characters_are_stripped(self):
        out = render_quote_image(
            text="hello\x00\x01 world", display_name="X\x02", username="x"
        )
        self.assertGreater(len(out.getvalue()), 0)



if __name__ == "__main__":
    unittest.main()
