"""Tests for the end_game_message helper used at every game ending."""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

discord_stub = types.ModuleType("discord")
class _User:
    pass
discord_stub.Interaction = _User
discord_stub.abc = types.SimpleNamespace(User=_User, Messageable=_User)
class _AM:
    def __init__(self, *a, **k):
        self.everyone = k.get("everyone", True)
        self.users = k.get("users", True)
        self.roles = k.get("roles", True)
    @classmethod
    def none(cls):
        return cls(everyone=False, users=False, roles=False)
discord_stub.AllowedMentions = _AM
discord_stub.Colour = type("Colour", (), {"__init__": lambda self, v=0: setattr(self, "value", v)})
class _TD:
    def __init__(self, content=""):
        self.content = content
        self.children = []
class _Cont:
    def __init__(self, *a, **k):
        self.children = list(a)
    def add_item(self, item):
        self.children.append(item)
class _LV:
    def __init__(self, *a, **k):
        self.children = []
        self.timeout = k.get("timeout")
    def add_item(self, item):
        self.children.append(item)
discord_stub.ui = types.SimpleNamespace(TextDisplay=_TD, Container=_Cont, LayoutView=_LV, ActionRow=type("ActionRow", (), {"__init__": lambda self, *a, **k: setattr(self, "children", list(a))}), Separator=type("Separator", (), {}), Thumbnail=type("Thumbnail", (), {"__init__": lambda self, url=None: setattr(self, "url", url)}), MediaGallery=type("MediaGallery", (), {"__init__": lambda self, *a: setattr(self, "children", list(a))}), MediaGalleryItem=type("MediaGalleryItem", (), {"__init__": lambda self, url=None: setattr(self, "url", url)}), Section=type("Section", (), {"__init__": lambda self, *a, **k: setattr(self, "children", list(a))}), Label=type("Label", (), {"__init__": lambda self, *a, **k: setattr(self, "component", k.get("component"))}), TextInput=type("TextInput", (), {"__init__": lambda self, *a, **k: setattr(self, "value", "")}), Modal=type("Modal", (), {"__init__": lambda self, *a, **k: None}))
sys.modules.setdefault("discord", discord_stub)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cogs.sessions import end_game_message  # noqa: E402

class FakeButton:
    def __init__(self) -> None:
        self.disabled = False
class FakeChild(FakeButton):
    pass
discord_stub.ui.Button = FakeButton

class FakeView:
    def __init__(self) -> None:
        self._children = [FakeChild(), FakeChild()]
    def walk_children(self):
        return list(self._children)

class FakeCard:
    def __init__(self, text="result") -> None:
        self.text = text
    def to_layout(self):
        return ("layout", self.text)

class FakeMessage:
    def __init__(self, channel) -> None:
        self.channel = channel
        self.edit_calls: list[tuple] = []
    async def edit(self, *, view=None, **kw) -> None:
        self.edit_calls.append((view,))

class FakeChannel:
    def __init__(self) -> None:
        self.sent: list = []
    async def send(self, *, view=None, **kw) -> None:
        self.sent.append(view)

class EndGameMessageTests(unittest.IsolatedAsyncioTestCase):
    async def test_disables_controls_keeps_embed_posts_result_separately(self):
        channel = FakeChannel()
        view = FakeView()
        message = FakeMessage(channel)
        result_card = FakeCard("win")
        await end_game_message(message, result_card, view)
        self.assertTrue(all(child.disabled for child in view.walk_children()))
        self.assertEqual(message.edit_calls, [(view,)])
        self.assertEqual(channel.sent, [("layout", "win")])
    async def test_without_view_still_posts_result(self):
        channel = FakeChannel()
        message = FakeMessage(channel)
        result_card = FakeCard("win")
        await end_game_message(message, result_card)
        self.assertEqual(message.edit_calls, [])
        self.assertEqual(channel.sent, [("layout", "win")])
    async def test_failures_are_swallowed(self):
        channel = FakeChannel()
        message = FakeMessage(channel)
        async def boom(**kwargs):
            raise RuntimeError("boom")
        message.edit = boom  # type: ignore[assignment]
        channel.send = boom  # type: ignore[assignment]
        await end_game_message(message, FakeCard())  # must not raise

if __name__ == "__main__":
    unittest.main()
