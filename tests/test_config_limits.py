"""Settings as they come from the env file of the container."""

import pytest

from bot import config, picker


def env(**kw):
    return {"DISCORD_TOKEN": "not-a-real-token", "ROLE_CHANNEL": "rollen", "PICKER_ROLES": "🪓=Valheim"} | kw


def test_twenty_roles_are_the_limit():
    pairs = [f"{chr(0x1F600 + n)}=Rolle {n}" for n in range(21)]
    assert len(config.load(env(PICKER_ROLES=",".join(pairs[:20]))).roles) == 20
    with pytest.raises(ValueError, match="at most 20"):
        config.load(env(PICKER_ROLES=",".join(pairs)))


def test_env_file_with_windows_line_endings():
    values = {"DISCORD_TOKEN": "t\r", "ROLE_CHANNEL": "#rollen\r", "PICKER_ROLES": "🪓=Valheim+verified\r", "ROLE_HINT": "Hinweis\r"}
    assert config.load(values) == config.Config("t", "rollen", (("🪓", ("Valheim", "verified")),), "Hinweis")


def test_emoji_of_the_server_role_id_and_equals_sign_in_a_name():
    assert config.parse_roles("<:pick:123>=456,") == (("<:pick:123>", ("456",)),)
    assert config.parse_roles("🪓=Rang=1") == (("🪓", ("Rang=1",)),)


@pytest.mark.parametrize(
    "roles,named", [("🪓=Valheim,Minecraft", "'Minecraft'"), ("🪓=Valheim,⛏️=+", "'⛏️=[+]'"), ("🪓=A,🪓=B", "🪓 used twice")]
)
def test_error_names_the_wrong_pair_and_never_the_token(roles, named):
    with pytest.raises(ValueError, match=named) as error:
        config.load(env(PICKER_ROLES=roles))
    assert "not-a-real-token" not in str(error.value)


def test_same_role_twice_in_a_pair_counts_once():
    class Role:
        id, name = 3, "Minecraft"

    assert picker.resolve(config.parse_roles("⛏️=Minecraft+minecraft+3"), [Role]) == [("⛏️", [Role])]
