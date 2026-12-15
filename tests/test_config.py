from dataclasses import dataclass

import pytest

from bot import config, picker


def env(**kw):
    base = {"DISCORD_TOKEN": "t", "PICKER_ROLES": "Minecraft, 2,,2"}
    base.update(kw)
    return base


def test_load():
    assert config.load(env()).picker_roles == ("Minecraft", "2")


@pytest.mark.parametrize("key,value", [("DISCORD_TOKEN", ""), ("PICKER_ROLES", " , ")])
def test_load_rejects(key, value):
    with pytest.raises(ValueError):
        config.load(env(**{key: value}))


@dataclass(frozen=True)
class Role:
    id: int
    name: str


def test_resolve_by_name_and_id_in_config_order():
    roles = [Role(1, "Admin"), Role(2, "Valheim"), Role(3, "Minecraft")]
    assert picker.resolve(("Minecraft", "2", "Fehlt", "3"), roles) == [roles[2], roles[1]]


def test_custom_id_roundtrip():
    assert picker.role_id_from(picker.custom_id(42)) == 42
    assert picker.role_id_from("other:42") is None
    assert picker.role_id_from("rolle:x") is None
