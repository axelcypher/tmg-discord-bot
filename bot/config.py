"""Configuration from environment variables (see README)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def emoji_key(emoji: str) -> str:
    """Comparable form of an emoji: Discord sends some emoji without the variation selector U+FE0F."""
    return emoji.replace("️", "").strip()


@dataclass(frozen=True)
class Config:
    token: str
    channel: str  # name or id of the channel with the role message
    roles: tuple[tuple[str, tuple[str, ...]], ...]  # (emoji, role names or ids), in display order
    hint: str = ""  # extra line under the role list


def parse_roles(raw: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """``emoji=role[+role…]`` pairs, comma separated, e.g. ``✅=Spieler+verified``; a role is a name or an id.

    The first role of a pair is the one shown in the message, further roles are given and taken along (markers)."""
    pairs: list[tuple[str, tuple[str, ...]]] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        emoji, sep, role = part.partition("=")
        emoji = emoji.strip()
        roles = tuple(r.strip() for r in role.split("+") if r.strip())
        if not sep or not emoji or not roles:
            raise ValueError(f"PICKER_ROLES: expected emoji=role, got {part!r}")
        if any(emoji_key(e) == emoji_key(emoji) for e, _ in pairs):
            raise ValueError(f"PICKER_ROLES: emoji {emoji} used twice")
        pairs.append((emoji, roles))
    return tuple(pairs)


def load(env: dict[str, str] | None = None) -> Config:
    env = dict(os.environ) if env is None else env
    token = env.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise ValueError("DISCORD_TOKEN is missing")
    channel = env.get("ROLE_CHANNEL", "").strip().lstrip("#")
    if not channel:
        raise ValueError("ROLE_CHANNEL is missing")
    roles = parse_roles(env.get("PICKER_ROLES", ""))
    if not roles:
        raise ValueError("PICKER_ROLES is empty")
    if len(roles) > 20:
        raise ValueError("PICKER_ROLES: at most 20 roles (Discord allows 20 reactions per message)")
    return Config(token=token, channel=channel, roles=roles, hint=env.get("ROLE_HINT", "").strip())
