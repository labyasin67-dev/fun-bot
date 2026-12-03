"""Premium Tickets: storage, unique IDs, premium gating and the Moderation → Tickets page (no Discord)."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from cogs import tickets as tk  # noqa: E402
from database import Database  # noqa: E402
from dashboard import ADMINISTRATOR, create_app  # noqa: E402


class StoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))
        await self.db.setup()
        self.store = tk.TicketStore(self.db.db)
        await self.store.setup()

    async def asyncTearDown(self):
        await self.db.close()

    async def test_defaults_and_category_edits(self):
        cats = await self.store.list_categories(1)
        self.assertEqual([c["name"] for c in cats], ["Report", "Premium Help", "General Help"])
        self.assertEqual([c["premium_only"] for c in cats], [0, 1, 0])
        new = await self.store.add_category(1, "  Billing   help ")
        self.assertEqual(new["name"], "Billing help")
        with self.assertRaises(tk.TicketError):
            await self.store.add_category(1, "billing HELP")
        await self.store.update_category(1, new["id"], name="Payments", premium_only=1)
        self.assertEqual((await self.store.find_category(1, "payments"))["premium_only"], 1)
        self.assertEqual((await self.store.find_category(1, "prem"))["name"], "Premium Help")
        for c in await self.store.list_categories(1):
            await self.store.delete_category(1, c["id"])
        self.assertEqual(await self.store.list_categories(1), [])  # not re-seeded after an admin clears them

    async def test_unique_codes_per_guild(self):
        cat = (await self.store.list_categories(1))[0]
        a = await self.store.create_ticket(1, category=cat, opener_id=10, opener_name="amy", subject="hi")
        b = await self.store.create_ticket(1, category=cat, opener_id=11, opener_name="bob", subject=None)
        other = await self.store.create_ticket(2, category=None, opener_id=10, opener_name="amy", subject=None)
        self.assertEqual((a["code"], b["code"], other["code"]), ("MEOW-0001", "MEOW-0002", "MEOW-0001"))
        await self.store.set_settings(1, prefix=tk.clean_prefix("help!"))
        c = await self.store.create_ticket(1, category=cat, opener_id=12, opener_name="cat", subject=None)
        self.assertEqual(c["code"], "HELP-0003")
        with self.assertRaises(tk.TicketError):
            tk.clean_prefix("x")
        self.assertEqual((await self.store.get_ticket_by_code(1, "meow-0002"))["id"], b["id"])

    async def test_open_closed_lists_counts_and_transcript(self):
        cats = await self.store.list_categories(1)
        a = await self.store.create_ticket(1, category=cats[0], opener_id=10, opener_name="amy", subject="spam bot")
        b = await self.store.create_ticket(1, category=cats[2], opener_id=11, opener_name="bob", subject="how do levels work")
        await self.store.update_ticket(a["id"], channel_id=555)
        self.assertEqual(await self.store.open_ticket_channels(), {555})
        self.assertEqual(await self.store.count_open_for(1, 10), 1)
        await self.store.add_message(a["id"], message_id=1, author_id=10, author_name="amy", is_bot=False, content="hello", attachments=None, created_at=time.time())
        await self.store.add_message(a["id"], message_id=1, author_id=10, author_name="amy", is_bot=False, content="hello", attachments=None, created_at=time.time())
        self.assertEqual(len(await self.store.messages(a["id"])), 1)  # de-duplicated by message id
        await self.store.update_ticket(a["id"], status="closed", closed_at=time.time(), closed_by_name="mod", close_reason="done")
        self.assertEqual(await self.store.counts(1), {"open": 1, "closed": 1})
        self.assertEqual([r["code"] for r in await self.store.list_tickets(1, state="closed")], ["MEOW-0001"])
        self.assertEqual([r["code"] for r in await self.store.list_tickets(1, state="open", query="levels")], ["MEOW-0002"])
        self.assertEqual(await self.store.list_tickets(1, state="open", category_id=cats[0]["id"]), [])
        text = tk.transcript_text(await self.store.get_ticket(1, a["id"]), await self.store.messages(a["id"]))
        self.assertIn("MEOW-0001", text)
        self.assertIn("amy: hello", text)
        self.assertIn("Close reason: done", text)
        self.assertEqual(b["status"], "open")


def _member(uid, *, admin=False, roles=()):
    perms = types.SimpleNamespace(administrator=admin, manage_guild=False, manage_messages=False, kick_members=False, moderate_members=False)
    return types.SimpleNamespace(id=uid, name=f"user{uid}", guild_permissions=perms, roles=[types.SimpleNamespace(id=r) for r in roles])


class GateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        os.environ["PREMIUM_REQUIRED"] = "true"
        self.db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))
        await self.db.setup()
        self.cog = tk.Tickets.__new__(tk.Tickets)
        self.cog.store = tk.TicketStore(self.db.db)
        await self.cog.store.setup()
        self.guild = types.SimpleNamespace(id=1, owner_id=999, get_role=lambda i: None)
        self.cog.bot = types.SimpleNamespace(db=self.db, app_owner_ids=set(), guilds=[self.guild])

    async def asyncTearDown(self):
        await self.db.close()

    async def test_premium_help_gate(self):
        cats = {c["name"]: c for c in await self.cog.store.list_categories(1)}
        free = _member(5)
        self.assertIsNone(await self.cog.can_open(self.guild, free, cats["General Help"]))
        self.assertIn("Premium", await self.cog.can_open(self.guild, free, cats["Premium Help"]))
        self.assertIsNone(await self.cog.can_open(self.guild, _member(6, admin=True), cats["Premium Help"]))
        await self.db.add_premium_grant(grant_type="user", user_id=5, note="test")
        self.assertIsNone(await self.cog.can_open(self.guild, free, cats["Premium Help"]))
        locked = await self.cog.store.update_category(1, cats["General Help"]["id"], required_role_id=77)
        self.assertIn("role", await self.cog.can_open(self.guild, _member(7), locked))
        self.assertIsNone(await self.cog.can_open(self.guild, _member(7, roles=(77,)), locked))
        await self.cog.store.set_settings(1, max_open=1)
        await self.cog.store.create_ticket(1, category=cats["Report"], opener_id=8, opener_name="x", subject=None)
        self.assertIn("open ticket", await self.cog.can_open(self.guild, _member(8), cats["Report"]))
        await self.cog.store.set_settings(1, enabled=0)
        self.assertIn("off", await self.cog.can_open(self.guild, _member(9), cats["Report"]))

    def test_staff_check(self):
        settings = {"staff_role_id": 50}
        self.assertTrue(tk.is_ticket_staff(_member(1, roles=(50,)), settings))
        self.assertTrue(tk.is_ticket_staff(_member(1, roles=(60,)), settings, {"staff_role_id": 60}))
        self.assertFalse(tk.is_ticket_staff(_member(1), settings))


class Chan:
    def __init__(self, cid, name):
        self.id, self.name, self.category, self.position = cid, name, None, 0

    def permissions_for(self, me):
        return types.SimpleNamespace(view_channel=True)


class Guild:
    id = 5
    name = "Test Guild"
    owner_id = 1
    me = None
    roles: list = []
    categories: list = []

    def __init__(self):
        self.text_channels = [Chan(10, "support"), Chan(11, "ticket-logs")]

    def get_member(self, i):
        return None

    def get_channel(self, i):
        return next((c for c in self.text_channels if c.id == i), None)


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        os.environ.setdefault("SESSION_SECRET", "x" * 40)
        self.db = Database(os.path.join(tempfile.mkdtemp(), "t.db"))
        await self.db.setup()
        self.guild = Guild()
        cog = tk.Tickets.__new__(tk.Tickets)
        cog.store = tk.TicketStore(self.db.db)
        await cog.store.setup()

        async def refresh_panel(guild):
            return False

        cog.refresh_panel = refresh_panel
        self.cog = cog
        self.bot = types.SimpleNamespace(
            db=self.db, guilds=[self.guild], get_guild=lambda i: self.guild if i == 5 else None,
            get_cog=lambda n: cog if n == "Tickets" else None, app_owner_ids=set(),
        )
        cog.bot = self.bot
        self.app = create_app(self.bot)

    async def asyncTearDown(self):
        await self.db.close()

    async def test_tickets_page(self):
        from starlette.responses import PlainTextResponse
        from starlette.routing import Route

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

        self.assertEqual(client(2).get("/servers/5/tickets").status_code, 302)  # non-managers are sent away
        admin = client(1)
        page = admin.get("/servers/5/tickets")
        self.assertEqual(page.status_code, 200)
        self.assertIn("No open tickets", page.text)
        self.assertIn("/servers/5/tickets", page.text)  # sidebar entry under Moderation & Safety

        cats = await self.cog.store.list_categories(5)
        t = await self.cog.store.create_ticket(5, category=cats[1], opener_id=3, opener_name="sam", subject="Premium role not syncing")
        await self.cog.store.add_message(t["id"], message_id=9, author_id=3, author_name="sam", is_bot=False, content="it broke again", attachments=None, created_at=time.time())
        page = admin.get("/servers/5/tickets?tab=open")
        self.assertIn("MEOW-0001", page.text)
        self.assertIn("Premium role not syncing", page.text)
        detail = admin.get(f"/servers/5/tickets?tab=open&ticket={t['id']}")
        self.assertIn("it broke again", detail.text)
        self.assertIn("Close ticket", detail.text)

        setup = admin.get("/servers/5/tickets?tab=setup")
        self.assertIn("Premium Help", setup.text)
        self.assertIn("#support", setup.text)
        admin.post("/servers/5/tickets", data={"csrf_token": "tok", "action": "cat_add", "name": "Billing"})
        bill = await self.cog.store.find_category(5, "Billing")
        self.assertIsNotNone(bill)
        admin.post("/servers/5/tickets", data={
            "csrf_token": "tok", "action": "cat_save", "category_id": str(bill["id"]), "name": "Billing", "parent_id": "10",
            "premium_only": "1", "enabled": "1",
        })
        bill = await self.cog.store.get_category(5, bill["id"])
        self.assertEqual((bill["parent_id"], bill["premium_only"]), (10, 1))
        admin.post("/servers/5/tickets", data={"csrf_token": "tok", "action": "cat_save", "category_id": str(bill["id"]), "name": "Billing", "parent_id": "999"})
        self.assertIsNone((await self.cog.store.get_category(5, bill["id"]))["parent_id"])  # unknown channel ids are dropped
        admin.post("/servers/5/tickets", data={"csrf_token": "tok", "action": "settings", "prefix": "sup", "log_channel_id": "11", "max_open": "2", "enabled": "1"})
        s = await self.cog.store.get_settings(5)
        self.assertEqual((s["prefix"], s["log_channel_id"], s["max_open"]), ("SUP", 11, 2))
        self.assertEqual(client(2).post("/servers/5/tickets", data={"csrf_token": "tok", "action": "cat_delete", "category_id": str(bill["id"])}).status_code, 302)
        self.assertIsNotNone(await self.cog.store.get_category(5, bill["id"]))
        admin.post("/servers/5/tickets", data={"csrf_token": "tok", "action": "cat_delete", "category_id": str(bill["id"])})
        self.assertIsNone(await self.cog.store.get_category(5, bill["id"]))


if __name__ == "__main__":
    unittest.main()
