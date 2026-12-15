"""Configuration from environment variables (see README)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    token: str
    picker_roles: tuple[str, ...]


def parse_roles(raw: str) -> tuple[str, ...]:
    """Comma separated role names or ids; spaces around entries and empty entries ignored, order kept, no duplicates."""
    roles: list[str] = []
    for part in raw.split(","):
        part = part.strip()
        if part and part not in roles:
            roles.append(part)
    return tuple(roles)


def load(env: dict[str, str] | None = None) -> Config:
    env = dict(os.environ) if env is None else env
    token = env.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise ValueError("DISCORD_TOKEN is missing")
    roles = parse_roles(env.get("PICKER_ROLES", ""))
    if not roles:
        raise ValueError("PICKER_ROLES is empty")
    if len(roles) > 25:
        raise ValueError("PICKER_ROLES: at most 25 roles (5 rows of 5 buttons)")
    return Config(token=token, picker_roles=roles)
