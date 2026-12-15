"""Reaction roles: one message in a fixed channel; reacting gives the role, removing the reaction takes it away.

The bot finds its own message by the embed title, keeps it up to date with the configuration and adds the
reactions itself, so players only click. No state is stored.
"""

from __future__ import annotations

from typing import Protocol

import discord

from .config import emoji_key

TITLE = "Rollen wählen"
COLOR = 0x2B7FFF


class RoleLike(Protocol):
    id: int
    name: str


def resolve(pairs: tuple[tuple[str, str], ...], roles: list[RoleLike]) -> list[tuple[str, RoleLike]]:
    """(emoji, role) for every configured role that exists in the guild (by id or exact name), in config order."""
    found: list[tuple[str, RoleLike]] = []
    for emoji, entry in pairs:
        match = next((r for r in roles if str(r.id) == entry or r.name == entry), None)
        if match is not None:
            found.append((emoji, match))
    return found


def role_for(emoji: str, mapping: list[tuple[str, RoleLike]]) -> RoleLike | None:
    key = emoji_key(emoji)
    return next((role for e, role in mapping if emoji_key(e) == key), None)


def description(mapping: list[tuple[str, RoleLike]]) -> str:
    lines = [f"{emoji} **{role.name}**" for emoji, role in mapping]
    return (
        "Reagiere mit dem Emoji, um die Rolle zu bekommen. Nimmst du die Reaktion weg, ist die Rolle wieder weg.\n"
        "Manche Rollen schalten eigene Kanäle frei, z. B. **Minecraft** den Minecraft-Kanal.\n\n" + "\n".join(lines)
    )


def embed(mapping: list[tuple[str, RoleLike]]) -> discord.Embed:
    return discord.Embed(title=TITLE, description=description(mapping), color=COLOR)
