"""A small Discord on 127.0.0.1, so the tests run the real bot with the real discord.py and without a token.

One server with one role channel, and only what the bot uses: the REST calls for messages, reactions and member
roles, and the gateway. Like Discord it drops U+FE0F from emoji, enforces its limits, refuses privileged intents that
are not switched on and tells the bot about its own reactions too.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from collections.abc import Awaitable, Callable
from unittest import mock

import discord
import yarl
from aiohttp import web

import bot.__main__ as main
from bot import config

BOT, OTHER_BOT, ALICE, BOB = 1, 2, 11, 12
GUILD, CHANNEL, VOICE = 500, 600, 601
TOKEN = "not-a-real-token"


def story(func: Callable[[FakeDiscord], Awaitable[None]]) -> Callable[..., None]:
    """Runs an async test with a fresh FakeDiscord. An exception in one of the bot's event handlers fails the test."""

    def test(tmp_path, caplog) -> None:
        async def play() -> None:
            async with FakeDiscord(tmp_path / "heartbeat", caplog) as server:
                await asyncio.wait_for(func(server), 60)
                assert not server.errors, server.errors

        asyncio.run(play())

    test.__name__, test.__doc__ = func.__name__, func.__doc__
    return test


def key(emoji: str) -> str:
    """How Discord names an emoji: ⛏️ -> ⛏, <:pick:123> -> pick:123"""
    return emoji.replace("\ufe0f", "").strip("<:>")


def answer(data: object, status: int = 200) -> web.Response:
    return web.Response(body=json.dumps(data), status=status, content_type="application/json", headers={"Via": "1.1 fake"})


def error(status: int, code: int, text: str, **more: object) -> web.Response:
    return answer({"message": text, "code": code} | more, status)


class FakeDiscord:
    def __init__(self, heartbeat, log) -> None:
        self.roles = {"@everyone": GUILD, "Minecraft": 701, "Valheim": 702, "verified": 703}
        self.members: dict[int, set[str]] = {BOT: set(), OTHER_BOT: set(), ALICE: set(), BOB: set()}
        self.messages: list[dict] = []  # role channel, oldest first; reactions: {emoji: [user, …]}
        self.unknown_emoji: set[str] = set()
        self.guild_available = True
        self.reachable = True

        self.log = log
        self.heartbeat = heartbeat
        self.calls: list[str] = []  # every REST call of the bot, "METHOD path"
        self.errors: list[str] = []  # exceptions in the bot's event handlers
        self.bot: main.Bot | None = None

        self._failures: list[tuple[str, web.Response]] = []
        self._held: tuple[str, asyncio.Event] | None = None
        self._connection: asyncio.Task | None = None
        self._socket: web.WebSocketResponse | None = None
        self._sequence = 0

    # what a test does

    async def start_bot(self, roles: str = "⛏️=Minecraft+verified,🪓=Valheim", channel: str = "rollen", hint: str = "") -> None:
        """Starts the bot and waits until it has set itself up."""
        cfg = config.load({"DISCORD_TOKEN": TOKEN, "ROLE_CHANNEL": channel, "PICKER_ROLES": roles, "ROLE_HINT": hint})
        self.bot = main.Bot(cfg)
        self.bot._connection.guild_ready_timeout = 0  # READY already contains the server, see _ready
        self.bot.on_error = self._on_error
        await self.bot.login(cfg.token)
        self._connection = asyncio.create_task(self.bot.connect())
        await self.ready()

    async def stop_bot(self) -> None:
        if self.bot:
            await self.bot.close()
        if self._connection:
            self._connection.cancel()
            await asyncio.wait([self._connection])
        self.bot = self._connection = self._socket = None

    async def restart_bot(self, **settings: str) -> None:
        await self.stop_bot()
        self.calls.clear()
        await self.start_bot(**settings)

    async def ready(self) -> None:
        ready = asyncio.create_task(self.bot.wait_for("ready", timeout=30))
        await asyncio.wait([ready, self._connection], return_when=asyncio.FIRST_COMPLETED)
        if self._connection.done():
            ready.cancel()
            await self._connection  # raises what made the bot give up
        await ready
        await self.settle()

    async def settle(self) -> None:
        """Waits until the bot has handled everything Discord has sent so far."""
        seen = asyncio.create_task(self.bot.wait_for("socket_event_type", check=lambda name: name == "MARKER", timeout=30))
        await asyncio.sleep(0)
        await self.send("MARKER", {})
        await seen
        while handlers := [t for t in asyncio.all_tasks() if t.get_name().startswith("discord.py: on_")]:
            await asyncio.wait(handlers)

    async def react(self, user: int, emoji: str, message: dict | None = None) -> None:
        message = message or self.role_message
        message["reactions"].setdefault(key(emoji), []).append(user)
        await self.send("MESSAGE_REACTION_ADD", self._reaction(user, emoji, message) | {"member": self._member(user)})

    async def unreact(self, user: int, emoji: str) -> None:
        self.role_message["reactions"][key(emoji)].remove(user)
        await self.send("MESSAGE_REACTION_REMOVE", self._reaction(user, emoji, self.role_message))

    async def join_voice(self, user: int) -> None:
        state = dict.fromkeys(("deaf", "mute", "self_deaf", "self_mute", "suppress"), False) | {"session_id": "v"}
        state |= {"user_id": str(user), "channel_id": str(VOICE), "guild_id": str(GUILD), "member": self._member(user)}
        await self.send("VOICE_STATE_UPDATE", state)

    async def new_session(self) -> None:
        """Discord ends the session: the bot logs in again and gets a second READY."""
        ready = asyncio.create_task(self.ready())
        await asyncio.sleep(0)
        await self._socket.send_json({"op": 9, "d": False})
        await ready

    async def disappear(self) -> None:
        """The connection breaks and Discord cannot be reached any more."""
        noticed = asyncio.create_task(self.bot.wait_for("disconnect", timeout=30))
        await asyncio.sleep(0)
        self.reachable = False
        await self._socket.close(code=1001)
        await noticed

    def post(self, author: int, title: str = "", text: str = "") -> dict:
        embeds = [{"type": "rich", "title": title, "description": text}] if title else []
        self.messages.append({"id": 1000 + len(self.messages), "author": author, "embeds": embeds, "reactions": {}})
        return self.messages[-1]

    def fail_once(self, call: str, status: int, code: int = 0, text: str = "", **more: object) -> None:
        """The next REST call matching the pattern gets this error."""
        self._failures.append((call, error(status, code, text, **more)))

    def hold(self, call: str) -> asyncio.Event:
        """REST calls matching the pattern wait until the returned event is set."""
        self._held = (call, asyncio.Event())
        return self._held[1]

    @property
    def writes(self) -> list[str]:
        return [c for c in self.calls if not c.startswith("GET")]

    @property
    def role_messages(self) -> list[dict]:
        return [m for m in self.messages if m["author"] == BOT]

    @property
    def role_message(self) -> dict:
        (message,) = self.role_messages
        return message

    # REST

    async def __aenter__(self) -> FakeDiscord:
        messages, member = "/channels/{channel}/messages", "/guilds/{guild}/members/{user}"
        app = web.Application(middlewares=[self._middleware])
        app.add_routes(
            [
                web.get("/gateway", self._gateway),
                web.get("/users/@me", self._me),
                web.get("/oauth2/applications/@me", self._application),
                web.get(messages, self._history),
                web.post(messages, self._write_message),
                web.get(messages + "/{id}", self._get_message),
                web.patch(messages + "/{id}", self._write_message),
                web.put(messages + "/{id}/reactions/{emoji}/@me", self._add_reaction),
                web.get(messages + "/{id}/reactions/{emoji}", self._reaction_users),
                web.get(member, self._get_member),
                web.put(member + "/roles/{role}", self._change_role),
                web.delete(member + "/roles/{role}", self._change_role),
            ]
        )
        self._runner = web.AppRunner(app, shutdown_timeout=0, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", 0).start()
        address = f"127.0.0.1:{self._runner.addresses[0][1]}"
        self._gateway_url = f"ws://{address}/gateway"
        self._patches = [
            mock.patch.object(discord.http.Route, "BASE", f"http://{address}"),
            mock.patch.object(discord.gateway.DiscordWebSocket, "DEFAULT_GATEWAY", yarl.URL(self._gateway_url)),
            mock.patch.object(main, "HEARTBEAT", self.heartbeat),
        ]
        for patch in self._patches:
            patch.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.stop_bot()
        for patch in self._patches:
            patch.stop()
        await self._runner.cleanup()

    async def _on_error(self, event: str, *_: object) -> None:
        self.errors.append(f"{event}: {sys.exception()!r}")

    @web.middleware
    async def _middleware(self, request: web.Request, handler) -> web.StreamResponse:
        if request.path == "/gateway":
            return await handler(request)
        if request.headers.get("Authorization") != f"Bot {TOKEN}":
            return error(401, 0, "401: Unauthorized")
        call = f"{request.method} {request.path}"
        if self._held and re.fullmatch(self._held[0], call):
            await self._held[1].wait()
        self.calls.append(call)
        for failure in self._failures:
            if re.fullmatch(failure[0], call):
                self._failures.remove(failure)
                return failure[1]
        return await handler(request)

    async def _me(self, _: web.Request) -> web.Response:
        return answer(self._user(BOT))

    async def _application(self, _: web.Request) -> web.Response:
        data = {"id": str(BOT), "name": "bot", "description": "", "icon": None, "verify_key": "", "owner": self._user(ALICE)}
        return answer(data | {"bot_public": False, "bot_require_code_grant": False})

    async def _history(self, request: web.Request) -> web.Response:
        before = int(request.query.get("before", 10**9))
        found = [m for m in reversed(self.messages) if m["id"] < before]
        return answer([self._message(m) for m in found[: int(request.query["limit"])]])

    async def _get_message(self, request: web.Request) -> web.Response:
        return answer(self._message(self._find(request)))

    async def _write_message(self, request: web.Request) -> web.Response:
        embed = (await request.json())["embeds"][0]
        if len(embed["description"]) > 4096:
            return error(400, 50035, "Invalid Form Body: Must be 4096 or fewer in length.")
        message = self._find(request) if request.method == "PATCH" else self.post(BOT)
        message["embeds"] = [embed]
        return answer(self._message(message))

    async def _add_reaction(self, request: web.Request) -> web.Response:
        message, emoji = self._find(request), key(request.match_info["emoji"])
        if emoji in self.unknown_emoji:
            return error(400, 10014, "Unknown Emoji")
        if emoji not in message["reactions"] and len(message["reactions"]) == 20:
            return error(400, 30010, "Maximum number of reactions reached (20)")
        await self.react(BOT, emoji, message)
        return web.Response(status=204)

    async def _reaction_users(self, request: web.Request) -> web.Response:
        users = sorted(self._find(request)["reactions"][key(request.match_info["emoji"])])
        users = [u for u in users if u > int(request.query.get("after", 0))]
        return answer([self._user(u) for u in users[: int(request.query["limit"])]])

    async def _get_member(self, request: web.Request) -> web.Response:
        user = int(request.match_info["user"])
        return answer(self._member(user)) if user in self.members else error(404, 10007, "Unknown Member")

    async def _change_role(self, request: web.Request) -> web.Response:
        name = next(name for name, role in self.roles.items() if role == int(request.match_info["role"]))
        roles = self.members[int(request.match_info["user"])]
        roles.add(name) if request.method == "PUT" else roles.discard(name)
        return web.Response(status=204)

    def _find(self, request: web.Request) -> dict:
        return next(m for m in self.messages if m["id"] == int(request.match_info["id"]))

    # gateway

    async def _gateway(self, request: web.Request) -> web.StreamResponse:
        if not self.reachable:
            return web.Response(status=503)
        socket = web.WebSocketResponse()
        await socket.prepare(request)
        await socket.send_json({"op": 10, "d": {"heartbeat_interval": 45000}})
        async for frame in socket:
            data = frame.json()
            if data["op"] == 1:  # heartbeat
                await socket.send_json({"op": 11})
            elif data["op"] == 2:  # login
                self._intents = discord.Intents._from_value(data["d"]["intents"])
                if self._intents.members or self._intents.presences or self._intents.message_content:
                    await socket.close(code=4014)
                    break
                self._socket = socket
                await self.send("READY", self._ready())
        return socket

    async def send(self, event: str, data: dict) -> None:
        """Sends an event, if the bot is online and has asked for this kind."""
        if not self._socket:
            return
        if event.startswith("MESSAGE_REACTION") and not self._intents.guild_reactions:
            return
        if event.startswith("VOICE_STATE") and not self._intents.voice_states:
            return
        self._sequence += 1
        await self._socket.send_json({"op": 0, "t": event, "s": self._sequence, "d": data})

    # payloads

    def _ready(self) -> dict:
        # Discord sends the servers one by one after READY. Here READY contains the whole server, so that no test
        # depends on how fast the next message follows; guild_available = False is a server that comes too late.
        guild = self.guild() if self.guild_available else {"id": str(GUILD), "unavailable": True}
        ready = {"v": 10, "user": self._user(BOT), "session_id": "s", "resume_gateway_url": self._gateway_url}
        return ready | {"application": {"id": str(BOT), "flags": 0}, "guilds": [guild]}

    def guild(self) -> dict:
        channels = [{"id": str(CHANNEL), "type": 0, "name": "rollen"}, {"id": str(VOICE), "type": 2, "name": "Talk"}]
        defaults = {"position": 0, "permission_overwrites": [], "bitrate": 64000, "user_limit": 0}
        roles = [{"id": str(role), "name": name, "permissions": "0"} for name, role in self.roles.items()]
        guild = {"id": str(GUILD), "name": "Testserver", "unavailable": False, "member_count": len(self.members)}
        return guild | {"roles": roles, "channels": [c | defaults for c in channels], "members": [self._member(BOT)]}

    def _user(self, user: int) -> dict:
        return {"id": str(user), "username": f"user{user}", "discriminator": "0", "avatar": None, "bot": user in (BOT, OTHER_BOT)}

    def _member(self, user: int) -> dict:
        return {"user": self._user(user), "roles": [str(self.roles[r]) for r in self.members[user]], "flags": 0}

    def _message(self, message: dict) -> dict:
        reactions = [{"emoji": self._emoji(e), "count": len(u), "me": BOT in u} for e, u in message["reactions"].items() if u]
        data = {"id": str(message["id"]), "channel_id": str(CHANNEL), "author": self._user(message["author"]), "type": 0, "content": ""}
        data |= {"attachments": [], "mentions": [], "mention_roles": [], "mention_everyone": False, "pinned": False, "tts": False}
        return data | {"embeds": message["embeds"], "reactions": reactions, "edited_timestamp": None}

    def _reaction(self, user: int, emoji: str, message: dict) -> dict:
        ids = {"user_id": str(user), "channel_id": str(CHANNEL), "message_id": str(message["id"]), "guild_id": str(GUILD)}
        return ids | {"emoji": self._emoji(key(emoji)), "type": 0}

    @staticmethod
    def _emoji(emoji: str) -> dict:
        name, _, emoji_id = emoji.partition(":")
        return {"id": emoji_id or None, "name": name}
