"""Mighty Gaming Discord bot. Start: python -m bot"""

from __future__ import annotations

import asyncio
import logging
import pathlib
import time
import weakref

import aiohttp
import discord

from . import config, picker

log = logging.getLogger("tmg-bot")
HEARTBEAT = pathlib.Path("/tmp/heartbeat")


class Bot(discord.Client):
    def __init__(self, cfg: config.Config) -> None:
        # default intents (guilds, guild reactions) are enough: no member list, no message content
        super().__init__(intents=discord.Intents.default())
        self.cfg = cfg
        self.message_id: int | None = None
        self.mapping: list = []
        self._setup_lock = asyncio.Lock()
        self._setup_done = False
        self._setup_retry = False  # Discord failed during the setup, the heartbeat tries again
        # one lock per player with a click being handled; unused ones disappear by themselves
        self._member_locks: weakref.WeakValueDictionary[int, asyncio.Lock] = weakref.WeakValueDictionary()

    async def setup_hook(self) -> None:
        self._heartbeat_task = asyncio.create_task(self._heartbeat())

    async def _heartbeat(self) -> None:
        while True:
            # is_ready() stays true when the connection breaks
            if self.is_ready() and not self.is_closed() and self.ws.open:
                if self.message_id is not None:  # without the role message the bot does nothing: not healthy
                    HEARTBEAT.write_text(str(int(time.time())))
                if self._setup_retry:
                    self._setup_retry = False
                    self._retry_task = asyncio.create_task(self._try_setup())
            await asyncio.sleep(30)

    def _channel(self) -> discord.TextChannel | None:
        for guild in self.guilds:
            for ch in guild.text_channels:
                if str(ch.id) == self.cfg.channel or ch.name == self.cfg.channel:
                    return ch
        return None

    async def on_ready(self) -> None:
        log.info("logged in as %s", self.user)
        for guild in self.guilds:
            log.info("roles on %s: %s", guild.name, ", ".join(f"{r.name} ({r.id})" for r in guild.roles))
            log.info("channels on %s: %s", guild.name, ", ".join(f"{c.name} ({c.id})" for c in guild.text_channels))
        self._setup_done = False
        await self._try_setup()

    async def on_guild_available(self, _: discord.Guild) -> None:
        """During a disturbance Discord sends the server only after READY."""
        if self.is_ready():
            await self._try_setup()

    async def _try_setup(self) -> None:
        async with self._setup_lock:
            if self._setup_done:
                return
            try:
                self._setup_done = await self._setup()
            except (discord.DiscordServerError, aiohttp.ClientError, OSError) as err:
                log.warning("setup failed, trying again: %s", err)
                self._setup_retry = True

    async def _setup(self) -> bool:
        """Finds or posts the role message; False if channel or roles are missing."""
        channel = self._channel()
        if channel is None:
            log.error("channel %s not found", self.cfg.channel)
            return False
        guild_roles = list(channel.guild.roles)
        self.mapping = picker.resolve(self.cfg.roles, guild_roles)
        missing = picker.missing(self.cfg.roles, guild_roles)
        if missing:
            log.error("roles not found: %s", ", ".join(missing))
        if not self.mapping:
            return False
        message = None
        async for m in channel.history(limit=None):
            if m.author == self.user and m.embeds and m.embeds[0].title == picker.TITLE:
                message = m
                break
        embed = picker.embed(self.mapping, self.cfg.hint)
        if message is None:
            message = await channel.send(embed=embed)
            log.info("role message posted in #%s", channel.name)
        elif message.embeds[0].description != embed.description:
            await message.edit(embed=embed)
            log.info("role message updated in #%s", channel.name)
        self.message_id = message.id
        present = {config.emoji_key(str(r.emoji)) for r in message.reactions if r.me}
        for emoji, _ in self.mapping:
            if config.emoji_key(emoji) not in present:
                try:
                    await message.add_reaction(emoji)
                except discord.DiscordServerError:
                    raise  # a disturbance: the whole setup is tried again
                except discord.HTTPException as err:
                    log.error("reaction %s not added: %s", emoji, err)
        await self._catch_up(message)
        log.info("reaction roles ready: %s", ", ".join(f"{e} {'+'.join(r.name for r in rs)}" for e, rs in self.mapping))
        return True

    async def _catch_up(self, message: discord.Message) -> None:
        """Give roles for reactions added while the bot was offline (removals then are not visible afterwards)."""
        message = await message.channel.fetch_message(message.id)
        disturbance: discord.DiscordServerError | None = None
        for reaction in message.reactions:
            roles = picker.roles_for(str(reaction.emoji), self.mapping)
            if not roles:
                continue
            async for user in reaction.users():
                if user.bot:
                    continue
                try:
                    await self._set(message.guild, user.id, roles, True)
                except discord.HTTPException as err:
                    log.warning("catching up %s failed: %s", user, err)
                    if isinstance(err, discord.DiscordServerError):
                        disturbance = err
        if disturbance:
            raise disturbance  # everyone else is done; the setup is tried again for those who failed

    async def _set(self, guild: discord.Guild, user_id: int, roles: list, add: bool) -> None:
        """One click of a player after the other, otherwise a quick second one still sees the old roles."""
        lock = self._member_locks.setdefault(user_id, asyncio.Lock())
        async with lock:
            await self._change_roles(guild, user_id, roles, add)

    async def _change_roles(self, guild: discord.Guild, user_id: int, roles: list, add: bool) -> None:
        try:
            # not guild.get_member(): without the members intent it only knows members in voice channels, with the
            # roles they had when they joined
            member = await guild.fetch_member(user_id)
        except discord.NotFound:
            return
        todo = [r for r in roles if (r in member.roles) != add]
        if member.bot or not todo:
            return
        try:
            if add:
                await member.add_roles(*todo, reason="Reaction Role")
            else:
                await member.remove_roles(*todo, reason="Reaction Role")
        except discord.Forbidden:
            names = ", ".join(f"{r.name} ({r.id})" for r in todo)
            log.error("no permission for %s: bot role must be above them and have Manage Roles", names)
            return
        log.info("%s %s %s", member, "took" if add else "dropped", ", ".join(r.name for r in todo))

    async def _on_reaction(self, payload: discord.RawReactionActionEvent, add: bool) -> None:
        if payload.message_id != self.message_id or payload.user_id == self.user.id or payload.guild_id is None:
            return
        roles = picker.roles_for(str(payload.emoji), self.mapping)
        guild = self.get_guild(payload.guild_id)
        if not roles or guild is None:
            return
        await self._set(guild, payload.user_id, roles, add)

    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        await self._on_reaction(payload, True)

    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent) -> None:
        await self._on_reaction(payload, False)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config.load()
    Bot(cfg).run(cfg.token, log_handler=None)


if __name__ == "__main__":
    main()
