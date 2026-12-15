"""Mighty Gaming Discord bot. Start: python -m bot"""

from __future__ import annotations

import asyncio
import logging
import pathlib
import time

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

    async def setup_hook(self) -> None:
        self._heartbeat_task = asyncio.create_task(self._heartbeat())

    async def _heartbeat(self) -> None:
        while True:
            if self.is_ready() and not self.is_closed():
                HEARTBEAT.write_text(str(int(time.time())))
            await asyncio.sleep(30)

    def _channel(self) -> discord.TextChannel | None:
        for guild in self.guilds:
            for ch in guild.text_channels:
                if str(ch.id) == self.cfg.channel or ch.name == self.cfg.channel:
                    return ch
        return None

    async def on_ready(self) -> None:
        log.info("logged in as %s", self.user)
        channel = self._channel()
        if channel is None:
            log.error("channel %s not found", self.cfg.channel)
            return
        self.mapping = picker.resolve(self.cfg.roles, list(channel.guild.roles))
        missing = [entry for emoji, entry in self.cfg.roles if not picker.resolve(((emoji, entry),), list(channel.guild.roles))]
        if missing:
            log.error("roles not found: %s", ", ".join(missing))
        if not self.mapping:
            return
        message = None
        async for m in channel.history(limit=50):
            if m.author == self.user and m.embeds and m.embeds[0].title == picker.TITLE:
                message = m
                break
        embed = picker.embed(self.mapping)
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
                await message.add_reaction(emoji)
        await self._catch_up(message)
        log.info("reaction roles ready: %s", ", ".join(f"{e} {r.name}" for e, r in self.mapping))

    async def _catch_up(self, message: discord.Message) -> None:
        """Give roles for reactions added while the bot was offline (removals then are not visible afterwards)."""
        message = await message.channel.fetch_message(message.id)
        for reaction in message.reactions:
            role = picker.role_for(str(reaction.emoji), self.mapping)
            if role is None:
                continue
            async for user in reaction.users():
                if user.bot:
                    continue
                await self._set(message.guild, user.id, role, True)

    async def _set(self, guild: discord.Guild, user_id: int, role, add: bool) -> None:
        try:
            member = guild.get_member(user_id) or await guild.fetch_member(user_id)
        except discord.NotFound:
            return
        if member.bot or (role in member.roles) == add:
            return
        try:
            if add:
                await member.add_roles(role, reason="Reaction Role")
            else:
                await member.remove_roles(role, reason="Reaction Role")
        except discord.Forbidden:
            log.error("no permission for role %s (%s): bot role must be above it and have Manage Roles", role.name, role.id)
            return
        log.info("%s %s role %s", member, "took" if add else "dropped", role.name)

    async def _on_reaction(self, payload: discord.RawReactionActionEvent, add: bool) -> None:
        if payload.message_id != self.message_id or payload.user_id == self.user.id or payload.guild_id is None:
            return
        role = picker.role_for(str(payload.emoji), self.mapping)
        guild = self.get_guild(payload.guild_id)
        if role is None or guild is None:
            return
        await self._set(guild, payload.user_id, role, add)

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
