"""Twitch dashboard pages: members only touch their own entry, admin-only actions are enforced (FastAPI TestClient, no Discord)."""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from cogs import twitch_alerts as ta  # noqa: E402
from database import Database  # noqa: E402
from dashboard import ADMINISTRATOR, create_app  # noqa: E402
from tests.test_twitch_alerts import FakeAPI, FakeChannel  # noqa: E402


class RouteChannel(FakeChannel):
    category = None  # type: ignore[assignment]
    position = 0  # type: ignore[assignment]

    def permissions_for(self, me):  # type: ignore[override]
        return types.SimpleNamespace(view_channel=True, send_messages=True, embed_links=True, mention_everyone=True)


class Guild:
    id = 5
    name = "Test Guild"
    owner_id = 1
    me = None
    roles: list = []

    def __init__(self):
        ch = RouteChannel(10, "creator-integration")
        self.text_channels = [ch]
        self._m = {i: types.SimpleNamespace(id=i, display_name=f"user{i}", guild_permissions=types.SimpleNamespace(administrator=(i == 1))) for i in (1, 2, 3)}

    def get_member(self, i):
        return self._m.get(i)

    def get_channel(self, i):
        return next((c for c in self.text_channels if c.id == i), None)

    def get_role(self, i):
        return None


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        os.environ.setdefault("SESSION_SECRET", "x" * 40)
        self.db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))
        await self.db.setup()
        await self.db.db.executescript(ta.SCHEMA)
        self.guild = Guild()
        cog = ta.TwitchAlerts.__new__(ta.TwitchAlerts)
        cog.api = FakeAPI()
        self.bot = types.SimpleNamespace(
            db=self.db, guilds=[self.guild], get_guild=lambda i: self.guild if i == 5 else None,
            get_cog=lambda n: cog if n == "TwitchAlerts" else None, app_owner_ids=set(),
        )
        cog.bot = self.bot
        self.cog = cog
        self.app = create_app(self.bot)

    async def asyncTearDown(self):
        await self.db.db.close()

    async def test_member_flow(self):
        # Test-only login: seed the signed session through a throwaway route.
        from starlette.routing import Route
        from starlette.responses import PlainTextResponse

        async def seed(request):
            uid = int(request.query_params["uid"])
            request.session["user"] = {"id": str(uid), "username": f"user{uid}"}
            request.session["guilds"] = [{"id": "5", "name": "G", "permissions": ADMINISTRATOR if uid == 1 else 0, "owner": uid == 1}]
            request.session["csrf_token"] = "tok"
            return PlainTextResponse("ok")

        self.app.router.routes.insert(0, Route("/__seed", seed))

        def client(uid):
            c = TestClient(self.app, follow_redirects=False)
            c.get(f"/__seed?uid={uid}")
            return c

        anon = TestClient(self.app, follow_redirects=False)
        self.assertEqual(anon.get("/servers/5/integrations?tab=twitch").status_code, 302)

        m2, m3 = client(2), client(3)
        page = m2.get("/servers/5/integrations?tab=twitch")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Link channel", page.text)
        self.assertNotIn("Server settings", page.text)  # members never see admin controls

        r = m2.post("/servers/5/twitch", data={"csrf_token": "tok", "action": "link", "channel": "https://twitch.tv/Alice"})
        self.assertEqual(r.status_code, 303)
        self.assertEqual((await self.cog.get_link(5, 2))["login"], "alice")
        self.assertIsNone(await self.cog.get_link(5, 3))
        page = m2.get("/servers/5/integrations?tab=twitch")
        self.assertIn("Stream ended update", page.text)

        # Switch off for me only; a forged user_id changes nothing for others.
        m2.post("/servers/5/twitch", data={"csrf_token": "tok", "action": "end_update"})
        self.assertEqual((await self.cog.get_link(5, 2))["end_update"], 0)
        m2.post("/servers/5/twitch", data={"csrf_token": "tok", "action": "end_update", "end_update": "1"})
        self.assertEqual((await self.cog.get_link(5, 2))["end_update"], 1)

        # Member 3 cannot remove member 2's entry or change server settings.
        m3.post("/servers/5/twitch", data={"csrf_token": "tok", "action": "admin_remove", "user_id": "2"})
        m3.post("/servers/5/twitch", data={"csrf_token": "tok", "action": "settings", "ping_type": "everyone", "enabled": "1"})
        self.assertIsNotNone(await self.cog.get_link(5, 2))
        self.assertEqual((await self.cog.get_settings(5))["ping_type"], "none")
        m3.post("/servers/5/twitch", data={"csrf_token": "tok", "action": "unlink"})
        self.assertIsNotNone(await self.cog.get_link(5, 2))

        # Bad CSRF is refused.
        self.assertEqual(m2.post("/servers/5/twitch", data={"csrf_token": "bad", "action": "unlink"}).status_code, 403)

        # Admin sees everything, sets the mention and removes any entry.
        admin = client(1)
        page = admin.get("/servers/5/integrations?tab=twitch")
        self.assertIn("Server settings", page.text)
        self.assertIn("user2", page.text)
        self.assertIn("#creator-integration", page.text)
        admin.post("/servers/5/twitch", data={"csrf_token": "tok", "action": "settings", "ping_type": "everyone", "enabled": "1"})
        self.assertEqual((await self.cog.get_settings(5))["ping_type"], "everyone")
        admin.post("/servers/5/twitch", data={"csrf_token": "tok", "action": "admin_remove", "user_id": "2"})
        self.assertIsNone(await self.cog.get_link(5, 2))

        # The old standalone page now redirects into Creator Integration.
        r = admin.get("/twitch")
        self.assertEqual((r.status_code, r.headers["location"]), (302, "/servers/5/integrations?tab=twitch"))
        self.assertEqual(admin.get("/servers/5/twitch").status_code, 302)
        self.assertIn("YouTube alerts", admin.get("/servers/5/integrations?tab=twitch").text)  # menu next to YouTube alerts
        self.assertNotIn("YouTube alerts", client(2).get("/servers/5/integrations?tab=twitch").text)  # members only get Twitch

        # Non-members get nothing.
        outsider = client(99)
        self.assertEqual(outsider.get("/servers/5/integrations?tab=twitch").status_code, 302)


if __name__ == "__main__":
    unittest.main()
