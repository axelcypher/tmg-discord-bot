"""Role picker: a panel message with one toggle button per role.

The buttons carry the role id in their custom_id (``rolle:<id>``) and are handled generically in
``on_interaction``, so every panel ever posted keeps working after a restart, without stored state.
"""

from __future__ import annotations

import discord

PREFIX = "rolle:"
COLOR = 0x2B7FFF


def custom_id(role_id: int) -> str:
    return f"{PREFIX}{role_id}"


def role_id_from(custom: str) -> int | None:
    if not custom.startswith(PREFIX):
        return None
    rest = custom[len(PREFIX) :]
    return int(rest) if rest.isdigit() else None


def resolve(entries: tuple[str, ...], roles: list[discord.Role]) -> list[discord.Role]:
    """Roles of the guild named in the config (by id or exact name), in config order; unknown entries are skipped."""
    found: list[discord.Role] = []
    for entry in entries:
        match = next((r for r in roles if str(r.id) == entry or r.name == entry), None)
        if match is not None and match not in found:
            found.append(match)
    return found


def panel_embed() -> discord.Embed:
    return discord.Embed(
        title="Rollen wählen",
        description=(
            "Klick auf eine Rolle, um sie zu bekommen. Noch ein Klick gibt sie wieder ab.\n"
            "Manche Rollen schalten eigene Kanäle frei, z. B. **Minecraft** den Minecraft-Kanal."
        ),
        color=COLOR,
    )


def panel_view(roles: list[discord.Role]) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for role in roles:
        view.add_item(
            discord.ui.Button(
                label=role.name[:80],
                style=discord.ButtonStyle.secondary,
                custom_id=custom_id(role.id),
            )
        )
    return view


def toggle_text(role_name: str, added: bool) -> str:
    if added:
        return f"Du hast jetzt die Rolle **{role_name}**."
    return f"Die Rolle **{role_name}** ist wieder weg."
