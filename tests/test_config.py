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
    assert cfg.roles == (("⛏️", ("Minecraft",)), ("🪓", ("2",)))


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


def test_parse_marker_roles():
    assert config.parse_roles("✅=Spieler + verified") == (("✅", ("Spieler", "verified")),)


def test_resolve_and_lookup_ignores_variation_selector():
    roles = [Role(1, "Admin"), Role(2, "Valheim"), Role(3, "Minecraft"), Role(4, "Verified")]
    pairs = (("⛏️", ("Minecraft", "verified")), ("🪓", ("2",)), ("❓", ("Fehlt",)))
    mapping = picker.resolve(pairs, roles)
    assert mapping == [("⛏️", [roles[2], roles[3]]), ("🪓", [roles[1]])]
    assert picker.missing(pairs, roles) == ["Fehlt"]
    assert picker.roles_for("⛏", mapping) == [roles[2], roles[3]]
    assert picker.roles_for("❓", mapping) == []


def test_description_shows_first_role_and_hint():
    text = picker.description([("✅", [Role(3, "Spieler"), Role(4, "verified")])], "Danach verknüpfen.")
    assert "✅ **Spieler**" in text and "verified" not in text and text.endswith("Danach verknüpfen.")
