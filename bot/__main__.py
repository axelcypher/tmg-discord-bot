"""Mighty Gaming Discord bot. Start: python -m bot"""

from __future__ import annotations

import asyncio
import logging
import pathlib
import time

import discord
from discord import app_commands

from . import config, picker

log = logging.getLogger("tmg-bot")
HEARTBEAT = pathlib.Path("/tmp/heartbeat")


class Bot(discord.Client):
    def __init__(self, cfg: config.Config) -> None:
        # default intents are enough: no member list, no message content
        super().__init__(intents=discord.Intents.default())
        self.cfg = cfg
        self.tree = app_commands.CommandTree(self)
        self._register_commands()

    def _register_commands(self) -> None:
        @self.tree.command(name="rollenwahl", description="Postet hier die Rollenwahl (Knöpfe zum Selbstwählen)")
        @app_commands.default_permissions(manage_roles=True)
        @app_commands.guild_only()
        async def rollenwahl(interaction: discord.Interaction) -> None:
            roles = picker.resolve(self.cfg.picker_roles, list(interaction.guild.roles))
            if not roles:
                await interaction.response.send_message("Keine der eingestellten Rollen gibt es auf diesem Server.", ephemeral=True)
                return
            await interaction.channel.send(embed=picker.panel_embed(), view=picker.panel_view(roles))
            await interaction.response.send_message("Rollenwahl gepostet.", ephemeral=True)
            log.info("panel posted in #%s by %s (%d roles)", interaction.channel, interaction.user, len(roles))

    async def setup_hook(self) -> None:
        # global command: the bot is on one server only, no server id to configure
        await self.tree.sync()
        self._heartbeat_task = asyncio.create_task(self._heartbeat())

    async def _heartbeat(self) -> None:
        while True:
            if self.is_ready() and not self.is_closed():
                HEARTBEAT.write_text(str(int(time.time())))
            await asyncio.sleep(30)

    async def on_ready(self) -> None:
        for guild in self.guilds:
            found = picker.resolve(self.cfg.picker_roles, list(guild.roles))
            log.info("logged in as %s on %s, picker roles: %s", self.user, guild.name, ", ".join(r.name for r in found) or "none found")

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        role_id = picker.role_id_from((interaction.data or {}).get("custom_id", ""))
        if role_id is None:
            return
        member = interaction.user
        guild = interaction.guild
        allowed = picker.resolve(self.cfg.picker_roles, list(guild.roles)) if guild else []
        role = next((r for r in allowed if r.id == role_id), None)
        if role is None or not isinstance(member, discord.Member):
            await interaction.response.send_message("Diese Rolle kann man hier nicht (mehr) wählen.", ephemeral=True)
            return
        added = role not in member.roles
        try:
            if added:
                await member.add_roles(role, reason="Rollenwahl")
            else:
                await member.remove_roles(role, reason="Rollenwahl")
        except discord.Forbidden:
            log.error("no permission for role %s (%s): bot role must be above it and have Manage Roles", role.name, role.id)
            await interaction.response.send_message("Das darf ich gerade nicht. Sag bitte einem Admin Bescheid.", ephemeral=True)
            return
        log.info("%s %s role %s", member, "took" if added else "dropped", role.name)
        await interaction.response.send_message(picker.toggle_text(role.name, added), ephemeral=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config.load()
    Bot(cfg).run(cfg.token, log_handler=None)


if __name__ == "__main__":
    main()
