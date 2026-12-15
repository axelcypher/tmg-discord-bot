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


def find(entry: str, roles: list[RoleLike]) -> RoleLike | None:
    """A guild role by id or by name (case-insensitive)."""
    return next((r for r in roles if str(r.id) == entry or r.name.casefold() == entry.casefold()), None)


def resolve(pairs: tuple[tuple[str, tuple[str, ...]], ...], roles: list[RoleLike]) -> list[tuple[str, list[RoleLike]]]:
    """(emoji, roles) for every pair whose roles all exist in the guild, in config order; incomplete pairs are skipped."""
    found: list[tuple[str, list[RoleLike]]] = []
    for emoji, entries in pairs:
        matches = [find(e, roles) for e in entries]
        if all(m is not None for m in matches):
            found.append((emoji, list(dict.fromkeys(matches))))
    return found


def missing(pairs: tuple[tuple[str, tuple[str, ...]], ...], roles: list[RoleLike]) -> list[str]:
    return [e for _, entries in pairs for e in entries if find(e, roles) is None]


def roles_for(emoji: str, mapping: list[tuple[str, list[RoleLike]]]) -> list[RoleLike]:
    key = emoji_key(emoji)
    return next((rs for e, rs in mapping if emoji_key(e) == key), [])


def description(mapping: list[tuple[str, list[RoleLike]]], hint: str = "") -> str:
    lines = [f"{emoji} **{rs[0].name}**" for emoji, rs in mapping]
    text = "Reagiere mit dem Emoji, um die Rolle zu bekommen. Nimmst du die Reaktion weg, ist die Rolle wieder weg.\n\n"
    text += "\n".join(lines)
    return text + (f"\n\n{hint}" if hint else "")


def embed(mapping: list[tuple[str, list[RoleLike]]], hint: str = "") -> discord.Embed:
    return discord.Embed(title=TITLE, description=description(mapping, hint), color=COLOR)
