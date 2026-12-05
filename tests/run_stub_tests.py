"""Run one test module with dependency stubs (discord / aiosqlite / fastapi / ...).

Usage: python stub_runner.py tests.test_audit_logs
No network, no real discord.py needed. Stubs live only in this process;
the delivered tree is not modified.
"""
import sqlite3
import sys
import subprocess
import os
import types
import unittest


# ---------------------------------------------------------------- discord
def _make_discord():
    d = types.ModuleType("discord")
    d.__path__ = []

    class _Base:
        def __init__(self, *a, **k):
            for key, val in k.items():
                setattr(self, key, val)
            self._args = a

        def __repr__(self):
            return f"<{type(self).__name__} {getattr(self, 'id', '')}>"

    class Colour(_Base):
        def __init__(self, value=0):
            self.value = value

        @classmethod
        def blurple(cls):
            return cls(0x5865F2)

        @classmethod
        def green(cls):
            return cls(0x57F287)

        @classmethod
        def red(cls):
            return cls(0xED4245)

        @classmethod
        def gold(cls):
            return cls(0xFEE75C)

    d.Colour = Colour
    d.Color = Colour
    d.colour = Colour

    class AllowedMentions(_Base):
        def __init__(self, *, everyone=True, users=True, roles=True, replied_user=True):
            self.everyone = everyone
            self.users = users
            self.roles = roles
            self.replied_user = replied_user

        @classmethod
        def none(cls):
            return cls(everyone=False, users=False, roles=False)

        @classmethod
        def all(cls):
            return cls()

    d.AllowedMentions = AllowedMentions

    class File(_Base):
        def __init__(self, fp=None, filename=None, *, spoiler=False, description=None):
            self.fp = fp
            self.filename = filename
            self.spoiler = spoiler
            self.description = description

    d.File = File

    class Embed:
        """Minimal discord.Embed stand-in so V1 (to_embed) is testable."""
        def __init__(self, title=None, description=None, *, colour=None, color=None, url=None, timestamp=None):
            self.title = title
            self.description = description
            self.colour = colour if colour is not None else color
            self.color = self.colour
            self.url = url
            self.timestamp = timestamp
            self.fields = []
            self.footer = types.SimpleNamespace(text=None, icon_url=None)
            self.thumbnail = types.SimpleNamespace(url=None)
            self.image = types.SimpleNamespace(url=None)
            self.author = types.SimpleNamespace(name=None, icon_url=None, url=None)

        def set_footer(self, *, text=None, icon_url=None):
            self.footer = types.SimpleNamespace(text=text, icon_url=icon_url)
            return self

        def set_thumbnail(self, *, url=None):
            self.thumbnail = types.SimpleNamespace(url=url)
            return self

        def set_image(self, *, url=None):
            self.image = types.SimpleNamespace(url=url)
            return self

        def set_author(self, *, name=None, icon_url=None, url=None):
            self.author = types.SimpleNamespace(name=name, icon_url=icon_url, url=url)
            return self

        def add_field(self, *, name, value, inline=False):
            self.fields.append(types.SimpleNamespace(name=name, value=value, inline=inline))
            return self

        def set_field_at(self, index, *, name, value, inline=False):
            if 0 <= index < len(self.fields):
                self.fields[index] = types.SimpleNamespace(name=name, value=value, inline=inline)
            return self

        def remove_field(self, index):
            if 0 <= index < len(self.fields):
                del self.fields[index]
            return self

        def copy(self):
            e = Embed(title=self.title, description=self.description, colour=self.colour, url=self.url)
            e.fields = [types.SimpleNamespace(name=f.name, value=f.value, inline=f.inline) for f in self.fields]
            e.footer = types.SimpleNamespace(text=self.footer.text, icon_url=self.footer.icon_url)
            e.thumbnail = types.SimpleNamespace(url=self.thumbnail.url)
            e.image = types.SimpleNamespace(url=self.image.url)
            e.author = types.SimpleNamespace(name=self.author.name, icon_url=self.author.icon_url, url=self.author.url)
            return e

    d.Embed = Embed

    class Object(_Base):
        def __init__(self, id):
            self.id = int(id)

    d.Object = Object

    class Permissions(_Base):
        @classmethod
        def none(cls):
            return cls()

        @classmethod
        def all(cls):
            return cls(administrator=True)

        def __init__(self, **k):
            self._perms = k
            for key in ("administrator", "manage_guild", "manage_roles", "manage_channels",
                        "kick_members", "ban_members", "moderate_members", "manage_messages",
                        "view_audit_log", "send_messages", "embed_links", "mention_everyone",
                        "view_channel", "read_messages", "attach_files", "use_application_commands",
                        "manage_nicknames", "change_nickname"):
                setattr(self, key, k.get(key, False))

        def __iter__(self):
            return iter([])

        def __getattr__(self, name):
            if name.startswith("_"):
                raise AttributeError(name)
            return False

    d.Permissions = Permissions

    class Intents(_Base):
        def __init__(self, **k):
            for key in ("guilds", "members", "messages", "message_content", "voice_states",
                        "reactions", "presences", "guild_messages"):
                setattr(self, key, k.get(key, True))

        @classmethod
        def default(cls):
            return cls()

        @classmethod
        def all(cls):
            return cls()

        @classmethod
        def none(cls):
            return cls(guilds=False, members=False, messages=False, message_content=False,
                       voice_states=False, reactions=False, presences=False)

    d.Intents = Intents

    class Status:
        online = "online"
        idle = "idle"
        dnd = "dnd"
        offline = "offline"
        invisible = "invisible"

    d.Status = Status

    class Activity(_Base):
        pass

    d.Activity = Activity
    d.Game = Activity
    d.CustomActivity = Activity

    class Asset(_Base):
        def __init__(self, url=None, *, key=None):
            self.url = url
            self.key = key

        def __str__(self):
            return str(self.url or "")

    d.Asset = Asset

    class User(_Base):
        pass

    class Member(User):
        pass

    d.User = User
    d.Member = Member
    d.ABC = _Base

    class Role(_Base):
        pass

    d.Role = Role

    class Guild(_Base):
        pass

    d.Guild = Guild

    class Message(_Base):
        pass

    d.Message = Message

    class TextChannel(_Base):
        pass

    class VoiceChannel(_Base):
        pass

    class CategoryChannel(_Base):
        pass

    class Thread(_Base):
        pass

    class DMChannel(_Base):
        pass

    d.TextChannel = TextChannel
    d.VoiceChannel = VoiceChannel
    d.CategoryChannel = CategoryChannel
    d.Thread = Thread
    d.DMChannel = DMChannel
    d.abc = types.SimpleNamespace(User=User, Messageable=_Base, GuildChannel=_Base,
                                  PrivateChannel=_Base)

    class Emoji(_Base):
        pass

    d.Emoji = Emoji
    d.PartialEmoji = Emoji

    class SelectOption(_Base):
        def __init__(self, *, label, value=None, description=None, emoji=None, default=False):
            self.label = label
            self.value = value if value is not None else label
            self.description = description
            self.emoji = emoji
            self.default = default

    d.SelectOption = SelectOption

    class ButtonStyle:
        primary = 1
        secondary = 2
        success = 3
        danger = 4
        link = 5

    d.ButtonStyle = ButtonStyle

    class TextStyle:
        short = 1
        paragraph = 2

    d.TextStyle = TextStyle

    class ChannelType:
        text = 0
        voice = 2
        category = 4
        news = 5
        thread = 11
        private = 1

    d.ChannelType = ChannelType

    class AuditLogAction:
        ban = "ban"
        unban = "unban"
        kick = "kick"
        member_update = "member_update"
        member_role_update = "member_role_update"
        message_delete = "message_delete"
        message_bulk_delete = "message_bulk_delete"
        channel_create = "channel_create"
        channel_update = "channel_update"
        channel_delete = "channel_delete"
        role_create = "role_create"
        role_update = "role_update"
        role_delete = "role_delete"

    d.AuditLogAction = AuditLogAction

    class AuditLogEntry(_Base):
        pass

    d.AuditLogEntry = AuditLogEntry

    class Interaction(_Base):
        pass

    d.Interaction = Interaction
    d.InteractionResponse = _Base
    d.InteractionFollowup = _Base

    class HTTPException(Exception):
        def __init__(self, response=None, message=None, *a, **k):
            super().__init__(message or "HTTPException")
            self.response = response
            self.status = getattr(response, "status", 0)
            self.code = getattr(response, "code", 0)
            self.text = message or ""

    class Forbidden(HTTPException):
        pass

    class NotFound(HTTPException):
        pass

    class LoginFailure(Exception):
        pass

    d.HTTPException = HTTPException
    d.Forbidden = Forbidden
    d.NotFound = NotFound
    d.LoginFailure = LoginFailure
    d.DiscordException = Exception
    d.ClientException = Exception
    d.GatewayNotFound = Exception
    d.ConnectionClosed = Exception
    d.InvalidData = Exception
    d.PrivilegedIntentsRequired = Exception

    class _MISSING:
        def __bool__(self):
            return False

        def __repr__(self):
            return "MISSING"

    d.MISSING = _MISSING()

    def _get(obj, key, default=None):
        return default

    d.utils = types.SimpleNamespace(get=_get, find=lambda p, s: next((x for x in s if p(x)), None),
                                    escape_markdown=lambda t: t, format_dt=lambda dt, s=None: str(dt),
                                    oauth_url=lambda *a, **k: "https://discord.com/oauth2/authorize",
                                    MISSING=d.MISSING)

    # ------------------------------------------------------------ ui
    ui = types.ModuleType("discord.ui")

    def _decorator(*a, **k):
        def wrap(f):
            return f
        return wrap

    class LayoutView:
        def __init__(self, *, timeout=None):
            self.timeout = timeout
            self.children = []

        def add_item(self, item):
            self.children.append(item)
            # Real discord.py wires the item back to its view; confirm
            # buttons read self.view in their callbacks.
            try:
                item.view = self
            except Exception:
                pass
            return item

        def walk_children(self):
            for child in list(self.children):
                yield child
                for sub in getattr(child, "children", []) or []:
                    yield sub
                    for sub2 in getattr(sub, "children", []) or []:
                        yield sub2

        def stop(self):
            pass

        def __iter__(self):
            return iter(self.children)

    class ActionRow:
        def __init__(self, *children, **k):
            self.children = list(children)

        def add_item(self, item):
            self.children.append(item)
            return item

        def button(self, *a, **k):
            return _decorator(*a, **k)

        def select(self, *a, **k):
            return _decorator(*a, **k)

    class TextDisplay:
        def __init__(self, content=""):
            self.content = content
            self.children = []

    class Container:
        def __init__(self, *children, accent_colour=None, accent_color=None, spoiler=False):
            self.children = list(children)
            self.accent_colour = accent_colour if accent_colour is not None else accent_color
            self.spoiler = spoiler

        def add_item(self, item):
            self.children.append(item)

    class Section:
        def __init__(self, *components, accessory=None):
            self.children = list(components)
            self.accessory = accessory

    class Thumbnail:
        def __init__(self, media=None, url=None, **k):
            self.media = media
            self.url = url if url is not None else (media if isinstance(media, str) else getattr(media, "url", None))
            self.children = []

    class MediaGalleryItem:
        def __init__(self, media=None, url=None, description=None, spoiler=False, **k):
            self.media = media
            self.url = url if url is not None else (media if isinstance(media, str) else getattr(media, "url", None))
            self.description = description
            self.spoiler = spoiler

    class MediaGallery:
        def __init__(self, *items):
            self.children = list(items)

    class Separator:
        def __init__(self, *, divider=True, spacing=None):
            self.divider = divider
            self.spacing = spacing
            self.children = []

    class Label:
        def __init__(self, text=None, component=None, *, description=None):
            self.text = text
            self.component = component
            self.description = description
            self.children = [component] if component is not None else []

    class TextInput:
        def __init__(self, *, label=None, style=None, placeholder=None, default=None,
                     required=True, min_length=None, max_length=None, custom_id=None):
            self.label = label
            self.style = style
            self.placeholder = placeholder
            self.value = default or ""
            self.required = required
            self.custom_id = custom_id

    class Modal:
        def __init_subclass__(cls, title=None, **kw):
            super().__init_subclass__()
            cls._modal_title = title

        def __init__(self, *, title=None, timeout=None, custom_id=None):
            self.title = title
            self.timeout = timeout
            self.custom_id = custom_id
            self.children = []

        def add_item(self, item):
            self.children.append(item)

    class Button:
        def __init__(self, *, label=None, style=None, custom_id=None, disabled=False,
                     emoji=None, url=None, row=None):
            self.label = label
            self.style = style
            self.custom_id = custom_id
            self.disabled = disabled
            self.emoji = emoji
            self.url = url
            self.row = row

        async def callback(self, interaction):
            pass

    class Select:
        def __init__(self, *, placeholder=None, options=None, custom_id=None, disabled=False,
                     min_values=1, max_values=1, row=None):
            self.placeholder = placeholder
            self.options = list(options or [])
            self.custom_id = custom_id
            self.disabled = disabled
            self.min_values = min_values
            self.max_values = max_values
            self.values = []

        async def callback(self, interaction):
            pass

    ui.LayoutView = LayoutView
    ui.View = LayoutView

    class DynamicItem:
        template = None

        def __class_getitem__(cls, item):
            return cls

        def __init_subclass__(cls, template=None, **kw):
            super().__init_subclass__()
            cls.template = template

        def __init__(self, item=None, *a, **k):
            self.item = item

    ui.DynamicItem = DynamicItem
    ui.ActionRow = ActionRow
    ui.TextDisplay = TextDisplay
    ui.Container = Container
    ui.Section = Section
    ui.Thumbnail = Thumbnail
    ui.MediaGallery = MediaGallery
    ui.MediaGalleryItem = MediaGalleryItem
    ui.Separator = Separator
    ui.Label = Label
    ui.TextInput = TextInput
    class UserSelect(Select):
        pass

    class ChannelSelect(Select):
        pass

    class RoleSelect(Select):
        pass

    class MentionableSelect(Select):
        pass

    ui.UserSelect = UserSelect
    ui.ChannelSelect = ChannelSelect
    ui.RoleSelect = RoleSelect
    ui.MentionableSelect = MentionableSelect
    ui.Modal = Modal
    ui.Button = Button
    ui.Select = Select
    ui.button = _decorator
    ui.select = _decorator
    ui.Item = _Base
    d.ui = ui

    # ------------------------------------------------------------ ext.commands
    ext = types.ModuleType("discord.ext")
    ext.__path__ = []
    commands = types.ModuleType("discord.ext.commands")

    class CheckFailure(Exception):
        pass

    class MissingPermissions(CheckFailure):
        pass

    class CommandNotFound(CheckFailure):
        pass

    class Command:
        def __init__(self, func, **k):
            self.callback = func
            self.name = k.get("name") or getattr(func, "__name__", "cmd")
            self.aliases = k.get("aliases", [])
            self.__doc__ = getattr(func, "__doc__", None)
            self.params = {}
            self._checks = []

        def __call__(self, *a, **k):
            return self.callback(*a, **k)

    class Group(Command):
        def command(self, *a, **k):
            def wrap(f):
                return Command(f, **k)
            return wrap

        def group(self, *a, **k):
            def wrap(f):
                return Group(f, **k)
            return wrap

    def _command_deco(*a, **k):
        if a and callable(a[0]) and not k:
            return Command(a[0])
        def wrap(f):
            return Command(f, **k)
        return wrap

    def _group_deco(*a, **k):
        if a and callable(a[0]) and not k:
            return Group(a[0])
        def wrap(f):
            return Group(f, **k)
        return wrap

    class Cog:
        def __init__(self, bot=None, *a, **k):
            self.bot = bot

        async def cog_load(self):
            pass

        def cog_unload(self):
            pass

        @classmethod
        def listener(cls, name=None):
            def wrap(f):
                return f
            return wrap

    class Context(_Base):
        pass

    class Bot(_Base):
        def __init__(self, *a, **k):
            self._cogs = {}

        async def add_cog(self, cog):
            self._cogs[type(cog).__name__] = cog

        def get_cog(self, name):
            return self._cogs.get(name)

        def command(self, *a, **k):
            return _command_deco(*a, **k)

        def event(self, f):
            return f

        def listen(self, name=None):
            def wrap(f):
                return f
            return wrap

    def _check_deco(*a, **k):
        if a and callable(a[0]):
            return a[0]
        def wrap(f):
            return f
        return wrap

    class BucketType:
        user = "user"
        guild = "guild"
        channel = "channel"
        member = "member"
        category = "category"
        role = "role"
        global_ = "global"

    commands.__getattr__ = lambda name: _check_deco  # type: ignore[attr-defined]
    commands.Cog = Cog
    commands.Bot = Bot
    commands.Context = Context
    commands.Command = Command
    commands.Group = Group
    commands.command = _command_deco
    commands.group = _group_deco
    commands.hybrid_command = _command_deco
    commands.guild_only = _check_deco
    commands.is_owner = _check_deco
    commands.dm_only = _check_deco
    commands.is_nsfw = _check_deco
    commands.has_guild_permissions = _check_deco
    commands.bot_has_guild_permissions = _check_deco
    commands.max_concurrency = _check_deco
    commands.hybrid_group = _group_deco
    commands.has_permissions = _check_deco
    commands.has_role = _check_deco
    commands.has_any_role = _check_deco
    commands.bot_has_permissions = _check_deco
    commands.check = _check_deco
    commands.cooldown = _check_deco
    commands.CheckFailure = CheckFailure
    commands.MissingPermissions = MissingPermissions
    commands.CommandNotFound = CommandNotFound
    commands.MissingRequiredArgument = CheckFailure
    commands.BadArgument = CheckFailure
    commands.CommandError = CheckFailure
    commands.CommandInvokeError = CheckFailure
    commands.NoPrivateMessage = CheckFailure
    commands.BucketType = BucketType
    commands.when_mentioned_or = lambda *a: (lambda m, *x: [])
    commands.when_mentioned = lambda *a: (lambda m, *x: [])
    ext.commands = commands

    # ------------------------------------------------------------ app_commands
    app = types.ModuleType("discord.app_commands")

    class Choice(_Base):
        def __init__(self, *, name, value):
            self.name = name
            self.value = value

    def _app_command(*a, **k):
        if a and callable(a[0]) and not k:
            return Command(a[0])
        def wrap(f):
            return Command(f, **k)
        return wrap

    class AppGroup:
        def __init_subclass__(cls, **kw):
            super().__init_subclass__()

        def __init__(self, *, name=None, description=None, **k):
            self.name = name
            self.description = description

        def command(self, *a, **k):
            return _app_command(*a, **k)

    class ContextMenu(_Base):
        # Real discord.py: ContextMenu(name=..., callback=...), with a
        # .type attribute (message/user) and .callback. The Quotes cog
        # registers one; the stub must expose the same constructor.
        def __init__(self, *, name=None, callback=None, type=None, **k):
            super().__init__(name=name, callback=callback, **k)
            self.name = name
            self.callback = callback
            self.type = type

    app.ContextMenu = ContextMenu
    app.command = _app_command
    app.describe = _check_deco
    app.choices = _check_deco
    app.Choice = Choice
    app.Group = AppGroup
    app.checks = types.SimpleNamespace(has_permissions=_check_deco, has_role=_check_deco)
    app.AppCommandError = CheckFailure
    app.CheckFailure = CheckFailure
    app.MissingPermissions = MissingPermissions
    app.Transformer = _Base
    app.Range = lambda *a, **k: int
    app.AllowedInstalls = _Base
    app.AllowedContexts = _Base
    d.app_commands = app

    d.ext = ext
    sys.modules["discord"] = d
    sys.modules["discord.ui"] = ui
    sys.modules["discord.ext"] = ext
    sys.modules["discord.ext.commands"] = commands
    sys.modules["discord.app_commands"] = app

    # discord.ext.tasks
    tasks = types.ModuleType("discord.ext.tasks")

    class Loop:
        def __init__(self, func, **k):
            self.func = func
            self.coro = func
            self._before = []
            self._after = []

        def before_loop(self, f):
            self._before.append(f)
            return f

        def after_loop(self, f):
            self._after.append(f)
            return f

        def error(self, f):
            return f

        def start(self, *a, **k):
            pass

        def stop(self):
            pass

        def cancel(self):
            pass

        def is_running(self):
            return False

        def change_interval(self, *a, **k):
            pass

        async def __call__(self, *a, **k):
            return await self.func(*a, **k)

    def _loop_deco(*a, **k):
        if a and callable(a[0]) and not k:
            return Loop(a[0])
        def wrap(f):
            return Loop(f, **k)
        return wrap

    tasks.loop = _loop_deco
    tasks.Loop = Loop
    ext.tasks = tasks
    sys.modules["discord.ext.tasks"] = tasks
    return d


# ---------------------------------------------------------------- aiosqlite
def _make_aiosqlite():
    m = types.ModuleType("aiosqlite")

    class Cursor:
        def __init__(self, cur):
            self._cur = cur

        @property
        def lastrowid(self):
            return self._cur.lastrowid

        @property
        def rowcount(self):
            return self._cur.rowcount

        @property
        def description(self):
            return self._cur.description

        async def fetchone(self):
            return self._cur.fetchone()

        async def fetchall(self):
            return self._cur.fetchall()

        async def fetchmany(self, size=None):
            return self._cur.fetchmany(size) if size else self._cur.fetchmany()

        async def execute(self, sql, params=()):
            self._cur.execute(sql, params)
            return self

        async def close(self):
            self._cur.close()

        def __aiter__(self):
            return self

        async def __anext__(self):
            row = self._cur.fetchone()
            if row is None:
                raise StopAsyncIteration
            return row

    class Connection:
        def __init__(self, path):
            self._conn = sqlite3.connect(path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self.row_factory = sqlite3.Row

        async def execute(self, sql, params=()):
            cur = self._conn.execute(sql, params)
            return Cursor(cur)

        async def executemany(self, sql, seq):
            cur = self._conn.executemany(sql, seq)
            return Cursor(cur)

        async def executescript(self, sql):
            self._conn.executescript(sql)
            return Cursor(self._conn.cursor())

        async def commit(self):
            self._conn.commit()

        async def rollback(self):
            self._conn.rollback()

        async def close(self):
            self._conn.close()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            await self.close()

        @property
        def total_changes(self):
            return self._conn.total_changes

    async def connect(path, **k):
        return Connection(path)

    m.connect = connect
    m.Connection = Connection
    m.Cursor = Cursor
    m.Row = sqlite3.Row
    m.Error = sqlite3.Error
    sys.modules["aiosqlite"] = m
    return m


# ---------------------------------------------------------------- dummy modules
def _dummy_module(name, attrs=None):
    m = types.ModuleType(name)
    m.__path__ = []
    for k, v in (attrs or {}).items():
        setattr(m, k, v)

    class _Dummy:
        def __init__(self, *a, **k):
            self._args = a
            self._kwargs = k
            for key, val in k.items():
                setattr(self, key, val)

        def __call__(self, *a, **k):
            return _Dummy(*a, **k)

        def __await__(self):
            async def _coro():
                return _Dummy()
            return _coro().__await__()

        def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def __getattr__(self, item):
            if item.startswith("__"):
                raise AttributeError(item)
            return _Dummy()

        def __iter__(self):
            return iter([])

        def __repr__(self):
            return f"<dummy {name}>"

    def _getattr(item):
        return _Dummy()

    m.__getattr__ = _getattr  # type: ignore[attr-defined]
    m._Dummy = _Dummy
    sys.modules[name] = m
    return m


def _make_fastapi():
    fa = types.ModuleType("fastapi")
    fa.__path__ = []

    class HTTPException(Exception):
        def __init__(self, status_code=400, detail=None, headers=None):
            super().__init__(detail or "HTTPException")
            self.status_code = status_code
            self.detail = detail
            self.headers = headers

    class Request:
        def __init__(self, *a, **k):
            self.session = {}
            self.base_url = "http://127.0.0.1:8080"
            self.query_params = {}
            self.headers = {}

    class Response:
        def __init__(self, content=None, status_code=200, headers=None, media_type=None):
            self.body = content
            self.status_code = status_code
            self.headers = headers or {}
            self.media_type = media_type

    def _route_deco(*a, **k):
        def wrap(f):
            return f
        return wrap

    class FastAPI:
        def __init__(self, *a, **k):
            self.state = types.SimpleNamespace()
            self.routes = []

        get = staticmethod(_route_deco)
        post = staticmethod(_route_deco)
        put = staticmethod(_route_deco)
        delete = staticmethod(_route_deco)
        patch = staticmethod(_route_deco)
        head = staticmethod(_route_deco)
        options = staticmethod(_route_deco)

        def include_router(self, *a, **k):
            pass

        def mount(self, *a, **k):
            pass

        def add_middleware(self, *a, **k):
            pass

        def middleware(self, *a, **k):
            def wrap(f):
                return f
            return wrap

        def on_event(self, *a, **k):
            def wrap(f):
                return f
            return wrap

    fa.FastAPI = FastAPI
    fa.Request = Request
    fa.Response = Response
    fa.HTTPException = HTTPException
    fa.Depends = lambda *a, **k: None
    fa.Query = lambda *a, **k: None
    fa.Form = lambda *a, **k: None
    fa.Cookie = lambda *a, **k: None
    fa.Header = lambda *a, **k: None
    fa.BackgroundTasks = _dummy_module("fastapi.background")._Dummy
    fa.UploadFile = _dummy_module("fastapi.upload")._Dummy
    fa.status = types.SimpleNamespace(HTTP_200_OK=200, HTTP_302_FOUND=302,
                                      HTTP_403_FORBIDDEN=403, HTTP_404_NOT_FOUND=404)
    sys.modules["fastapi"] = fa

    responses = _dummy_module("fastapi.responses")
    for nm in ("HTMLResponse", "JSONResponse", "RedirectResponse", "PlainTextResponse", "FileResponse"):
        setattr(responses, nm, Response)
    sys.modules["fastapi.responses"] = responses

    staticfiles = _dummy_module("fastapi.staticfiles")
    staticfiles.StaticFiles = object
    sys.modules["fastapi.staticfiles"] = staticfiles

    templating = _dummy_module("fastapi.templating")

    class Jinja2Templates:
        def __init__(self, *a, **k):
            self.env = types.SimpleNamespace(globals={}, filters={}, loader=None)

        def TemplateResponse(self, *a, **k):
            return Response("")

    templating.Jinja2Templates = Jinja2Templates
    sys.modules["fastapi.templating"] = templating

    _dummy_module("fastapi.security")
    _dummy_module("fastapi.middleware")
    _dummy_module("fastapi.middleware.cors")
    _dummy_module("fastapi.middleware.sessions")
    return fa


def _make_starlette():
    st = types.ModuleType("starlette")
    st.__path__ = []
    st.status = types.SimpleNamespace(HTTP_200_OK=200, HTTP_302_FOUND=302,
                                      HTTP_403_FORBIDDEN=403, HTTP_404_NOT_FOUND=404)
    sys.modules["starlette"] = st
    _dummy_module("starlette.middleware")
    _dummy_module("starlette.middleware.sessions")
    _dummy_module("starlette.middleware.base")
    _dummy_module("starlette.responses")
    _dummy_module("starlette.requests")
    _dummy_module("starlette.datastructures")
    _dummy_module("starlette.templating")
    return st


def _make_aiohttp():
    m = types.ModuleType("aiohttp")
    m.__path__ = []

    class ClientError(Exception):
        pass

    class ClientConnectorError(ClientError):
        pass

    class ClientTimeout:
        def __init__(self, *a, **k):
            pass

    class _Resp:
        def __init__(self, text="", status=200):
            self._text = text
            self.status = status

        async def text(self):
            return self._text

        async def json(self):
            import json as _json
            return _json.loads(self._text)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class ClientSession:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def close(self):
            pass

        def get(self, *a, **k):
            return _Resp()

        def post(self, *a, **k):
            return _Resp()

    m.ClientSession = ClientSession
    m.ClientTimeout = ClientTimeout
    m.ClientError = ClientError
    m.ClientConnectorError = ClientConnectorError
    m.ClientResponseError = ClientError
    sys.modules["aiohttp"] = m
    return m


def install():
    _make_discord()
    _make_aiosqlite()
    _make_fastapi()
    _make_starlette()
    _make_aiohttp()
    _dummy_module("dotenv", {"load_dotenv": lambda *a, **k: None, "find_dotenv": lambda *a, **k: ""})
    _dummy_module("stripe")
    _dummy_module("uvicorn")
    _dummy_module("jinja2", {"Template": object, "Environment": object, "FileSystemLoader": object,
                             "select_jinja_autoescape": lambda *a, **k: None})
    _dummy_module("markupsafe", {"escape": lambda s: s, "Markup": str})
    _dummy_module("youtube_search", {"YoutubeSearch": object})
    fh = _dummy_module("fasthtml")
    fh_common = _dummy_module("fasthtml.common")
    fh.common = fh_common
    mu = _dummy_module("monsterui")
    mu_all = _dummy_module("monsterui.all")
    mu.all = mu_all
    _dummy_module("python_multipart")
    _dummy_module("multipart")
    _dummy_module("itsdangerous")


STANDALONE = ["tests.test_end_game_message", "tests.test_flag_game", "tests.test_game_ui"]
STUBBED = ["tests.test_audit_logs", "tests.test_creator_alerts", "tests.test_customroles_reports",
           "tests.test_dashboard_auth", "tests.test_flag_image", "tests.test_sessions", "tests.test_gamelist", "tests.test_fun_commands", "tests.test_help", "tests.test_levels_switch",
           "tests.test_premium", "tests.test_pricing_stripe", "tests.test_warnings", "tests.test_new_features", "tests.test_alts_page"]


def main():
    # One suite under stubs: python tests/run_stub_tests.py tests.test_help
    if len(sys.argv) > 1:
        install()
        sys.path.insert(0, os.getcwd())
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromName(sys.argv[1])
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    # No args: run everything. The three self-stubbing suites run in plain
    # subprocesses (they install their own discord/utils fakes); the rest run
    # under this file's dependency stubs.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    failed = []
    for name in STANDALONE:
        r = subprocess.run([sys.executable, "-m", "unittest", name], cwd=root)
        print(f"{name}: {'OK' if r.returncode == 0 else 'FAIL'}")
        if r.returncode: failed.append(name)
    for name in STUBBED:
        r = subprocess.run([sys.executable, __file__, name], cwd=root)
        print(f"{name}: {'OK' if r.returncode == 0 else 'FAIL'}")
        if r.returncode: failed.append(name)
    print("ALL GREEN" if not failed else f"FAILED: {failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
