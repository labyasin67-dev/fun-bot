"""GIF fetch + attach behaviour for the fun interaction commands.

The old code downloaded exactly one random GIF and gave up on any failure
(404 / timeout / non-GIF bytes), and its error paths passed
``ephemeral=True`` to a channel send, which discord.py rejects for prefix
commands. These tests cover the retry, the GIF validation, the remote-URL
fallback, and the ephemeral handling. Runs under tests/run_stub_tests.py.
"""

import io
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cogs import fun_commands  # noqa: E402

GIF_BYTES = b"GIF89a" + b"\x00" * 100
HTML_BYTES = b"<!DOCTYPE html><html>not a gif</html>"


class FakeResp:
    def __init__(self, status, data):
        self.status = status
        self._data = data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def read(self):
        return self._data


class FakeSession:
    """Returns scripted responses in call order: [(status, bytes), ...]."""

    def __init__(self, script):
        self.script = list(script)
        self.closed = False
        self.calls = 0

    def get(self, url, timeout=None):
        self.calls += 1
        if self.calls <= len(self.script):
            status, data = self.script[self.calls - 1]
        else:
            status, data = self.script[-1]
        return FakeResp(status, data)


class FakeMember:
    def __init__(self, user_id, name):
        self.id = user_id
        self.display_name = name
        self.mention = f"<@{user_id}>"


class FakeCtx:
    def __init__(self, *, interaction=None):
        self.guild = types.SimpleNamespace(id=1)
        self.author = FakeMember(10, "Author")
        self.interaction = interaction
        self.sent: list[dict] = []

    async def send(self, *args, **kwargs):
        self.sent.append(kwargs)


class FakeDb:
    async def add_fun_slap(self, *args):
        return None

    async def count_fun_slaps(self, *args):
        return 3


def collect_strings(obj, _seen=None):
    """Collect every string in an object graph (view children, media URLs)."""
    if _seen is None:
        _seen = set()
    out = []
    if id(obj) in _seen:
        return out
    _seen.add(id(obj))
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, (list, tuple, set, frozenset)):
        for item in obj:
            out += collect_strings(item, _seen)
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += collect_strings(k, _seen)
            out += collect_strings(v, _seen)
        return out
    if hasattr(obj, "__dict__"):
        for v in vars(obj).values():
            out += collect_strings(v, _seen)
    return out


class FunGifTests(unittest.IsolatedAsyncioTestCase):
    def _cog(self, script):
        cog = fun_commands.FunCommands(types.SimpleNamespace(db=FakeDb()))
        cog._session = FakeSession(script)
        return cog

    async def test_retry_after_404_then_attaches(self):
        cog = self._cog([(404, b""), (404, b""), (200, GIF_BYTES)])
        ctx = FakeCtx()
        await cog._do_action(ctx, "hug", FakeMember(20, "Target"))
        self.assertEqual(len(ctx.sent), 1)
        self.assertIn("file", ctx.sent[0])
        self.assertEqual(ctx.sent[0]["file"].filename, "fun.gif")
        strings = collect_strings(ctx.sent[0]["view"])
        self.assertIn("attachment://fun.gif", strings)
        self.assertGreaterEqual(cog._session.calls, 3)

    async def test_non_gif_bytes_rejected_then_retries(self):
        cog = self._cog([(200, HTML_BYTES), (200, GIF_BYTES)])
        ctx = FakeCtx()
        await cog._do_action(ctx, "hug", FakeMember(20, "Target"))
        self.assertIn("file", ctx.sent[0])
        payload = ctx.sent[0]["file"].fp.read()
        self.assertTrue(payload.startswith(b"GIF8"))

    async def test_all_downloads_fail_falls_back_to_remote_url(self):
        cog = self._cog([(404, b"")])
        ctx = FakeCtx()
        await cog._do_action(ctx, "hug", FakeMember(20, "Target"))
        self.assertEqual(len(ctx.sent), 1)
        self.assertNotIn("file", ctx.sent[0])
        strings = collect_strings(ctx.sent[0]["view"])
        self.assertTrue(any("giffycdn" in s for s in strings))

    async def test_missing_target_prefix_does_not_pass_ephemeral(self):
        cog = self._cog([])
        ctx = FakeCtx(interaction=None)
        await cog._do_action(ctx, "hug", None)
        self.assertEqual(len(ctx.sent), 1)
        self.assertNotIn("ephemeral", ctx.sent[0])

    async def test_missing_target_slash_passes_ephemeral(self):
        cog = self._cog([])
        ctx = FakeCtx(interaction=object())
        await cog._do_action(ctx, "hug", None)
        self.assertEqual(ctx.sent[0].get("ephemeral"), True)


if __name__ == "__main__":
    unittest.main()
