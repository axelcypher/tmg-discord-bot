from dataclasses import dataclass

import pytest

from bot import config, picker


def env(**kw):
    base = {"DISCORD_TOKEN": "t", "ROLE_CHANNEL": "#rollen", "PICKER_ROLES": "⛏️=Minecraft, 🪓 = 2"}
    base.update(kw)
    return base


def test_load():
    cfg = config.load(env())
    assert cfg.channel == "rollen"
    assert cfg.roles == (("⛏️", "Minecraft"), ("🪓", "2"))


@pytest.mark.parametrize(
    "key,value",
    [("DISCORD_TOKEN", ""), ("ROLE_CHANNEL", " "), ("PICKER_ROLES", " , "), ("PICKER_ROLES", "Minecraft"), ("PICKER_ROLES", "⛏=A,⛏️=B")],
)
def test_load_rejects(key, value):
    with pytest.raises(ValueError):
        config.load(env(**{key: value}))


@dataclass(frozen=True)
class Role:
    id: int
    name: str


def test_resolve_and_lookup_ignores_variation_selector():
    roles = [Role(1, "Admin"), Role(2, "Valheim"), Role(3, "Minecraft")]
    mapping = picker.resolve((("⛏️", "Minecraft"), ("🪓", "2"), ("❓", "Fehlt")), roles)
    assert mapping == [("⛏️", roles[2]), ("🪓", roles[1])]
    assert picker.role_for("⛏", mapping) == roles[2]
    assert picker.role_for("❓", mapping) is None


def test_description_lists_roles():
    text = picker.description([("⛏️", Role(3, "Minecraft"))])
    assert "⛏️ **Minecraft**" in text
