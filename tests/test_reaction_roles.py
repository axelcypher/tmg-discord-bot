"""The running bot against a fake Discord: who gets which role, and what restarts and disturbances do to it."""

import asyncio
import contextlib

import pytest
from fake_discord import ALICE, BOB, BOT, OTHER_BOT, story

from bot import picker


def bug(text):
    return pytest.mark.xfail(raises=AssertionError, strict=True, reason=f"BUG {text}")


# giving and taking roles


@story
async def test_reaction_gives_all_roles_of_the_pair_and_takes_only_these_away(server):
    await server.start_bot(roles="⛏️=Minecraft+verified,🪓=Valheim")
    await server.react(ALICE, "🪓")
    await server.react(ALICE, "⛏️")
    await server.settle()
    assert server.members[ALICE] == {"Minecraft", "verified", "Valheim"}

    await server.unreact(ALICE, "⛏️")
    await server.settle()
    assert server.members[ALICE] == {"Valheim"}
    assert server.members[BOB] == set()


@story
async def test_only_players_reacting_to_the_role_message_get_a_role(server):
    chat = server.post(ALICE)
    await server.start_bot()
    await server.react(ALICE, "🎉")
    await server.react(ALICE, "⛏️", message=chat)
    await server.react(OTHER_BOT, "⛏️")
    await server.settle()
    assert server.members == {BOT: set(), OTHER_BOT: set(), ALICE: set(), BOB: set()}


@story
async def test_emoji_of_the_server_itself(server):
    await server.start_bot(roles="<:pick:123>=Minecraft")
    assert server.role_message["reactions"] == {"pick:123": [BOT]}
    await server.react(ALICE, "<:pick:123>")
    await server.settle()
    assert server.members[ALICE] == {"Minecraft"}


@story
async def test_player_who_left_does_not_disturb_the_others(server):
    await server.start_bot()
    await server.react(ALICE, "⛏️")
    await server.settle()
    del server.members[ALICE]
    await server.unreact(ALICE, "⛏️")
    await server.react(BOB, "⛏️")
    await server.settle()
    assert server.members[BOB] == {"Minecraft", "verified"}


@story
async def test_refused_role_is_logged_and_the_bot_carries_on(server):
    await server.start_bot()
    server.fail_once("PUT .*/roles/.*", 403, 50013, "Missing Permissions")
    await server.react(ALICE, "🪓")
    await server.settle()
    assert server.members[ALICE] == set()
    assert "no permission for Valheim (702)" in server.log.text

    await server.react(BOB, "🪓")
    await server.settle()
    assert server.members[BOB] == {"Valheim"}


@story
async def test_role_arrives_in_spite_of_the_rate_limit(server):
    await server.start_bot()
    for _ in range(2):
        server.fail_once("PUT .*/roles/.*", 429, text="You are being rate limited.", retry_after=0.01)
    await server.react(ALICE, "🪓")
    await server.settle()
    assert server.members[ALICE] == {"Valheim"}


@bug("DB-1: a member in a voice channel keeps the role, the cached roles are from the moment of joining")
@story
async def test_player_in_a_voice_channel_can_take_the_reaction_back(server):
    await server.start_bot(roles="⛏️=Minecraft")
    await server.join_voice(ALICE)
    await server.react(ALICE, "⛏️")
    await server.settle()
    assert server.members[ALICE] == {"Minecraft"}

    await server.unreact(ALICE, "⛏️")
    await server.settle()
    assert server.members[ALICE] == set()


@bug("DB-4: a reaction taken back while the role is still being given leaves the role behind")
@story
async def test_last_click_wins(server):
    """The reaction is taken back while Discord is still busy giving the role."""
    await server.start_bot(roles="⛏️=Minecraft")
    done = server.hold("PUT .*/roles/.*")
    await server.react(ALICE, "⛏️")
    await server.unreact(ALICE, "⛏️")
    with contextlib.suppress(TimeoutError):  # a bot that handles one click after the other does not ask yet
        async with asyncio.timeout(5):
            while server.calls.count(f"GET /guilds/500/members/{ALICE}") < 2:
                await asyncio.sleep(0.01)
    done.set()
    await server.settle()
    assert server.members[ALICE] == set()


# restart


@story
async def test_restart_keeps_the_message_and_changes_nothing(server):
    await server.start_bot()
    await server.react(ALICE, "⛏️")
    await server.settle()
    for _ in range(10):  # newer messages of an admin
        server.post(BOB)
    await server.restart_bot()
    assert len(server.role_messages) == 1
    assert server.writes == []

    await server.react(BOB, "🪓")
    await server.unreact(ALICE, "⛏️")
    await server.settle()
    assert server.members[BOB] == {"Valheim"}
    assert server.members[ALICE] == set()


@story
async def test_new_session_while_running_keeps_the_message(server):
    await server.start_bot()
    await server.new_session()
    await server.react(ALICE, "🪓")
    await server.settle()
    assert len(server.role_messages) == 1
    assert server.members[ALICE] == {"Valheim"}


@story
async def test_reactions_added_while_offline_are_caught_up_for_everyone(server):
    await server.start_bot()
    await server.stop_bot()
    players = range(1001, 1151)  # more than Discord returns at once
    server.members |= {p: set() for p in players}
    for player in [*players, OTHER_BOT, ALICE]:
        await server.react(player, "⛏️")
    await server.react(ALICE, "🪓")
    await server.start_bot()
    assert all(server.members[p] == {"Minecraft", "verified"} for p in players)
    assert server.members[ALICE] == {"Minecraft", "verified", "Valheim"}
    assert server.members[OTHER_BOT] == set()


@story
async def test_changed_configuration_updates_the_same_message(server):
    await server.start_bot(roles="⛏️=Minecraft")
    old = server.role_message["id"]
    await server.restart_bot(roles="⛏️=Minecraft,🪓=Valheim", hint="Danach verknüpfen.")
    assert server.role_message["id"] == old
    assert server.role_message["embeds"][0]["description"].endswith("⛏️ **Minecraft**\n🪓 **Valheim**\n\nDanach verknüpfen.")
    assert server.role_message["reactions"] == {"⛏": [BOT], "🪓": [BOT]}


@story
async def test_deleted_message_is_posted_again(server):
    await server.start_bot()
    server.messages.clear()
    await server.restart_bot()
    assert server.role_message["reactions"] == {"⛏": [BOT], "🪓": [BOT]}


@story
async def test_message_of_someone_else_with_the_same_title_is_left_alone(server):
    foreign = server.post(OTHER_BOT, title=picker.TITLE, text="⛏️ **Minecraft**")
    await server.start_bot()
    assert foreign["embeds"][0]["description"] == "⛏️ **Minecraft**"
    assert foreign["reactions"] == {}
    assert len(server.role_messages) == 1


@bug("DB-5: a second role message is posted when 50 newer messages follow")
@story
async def test_message_is_found_again_below_many_newer_ones(server):
    await server.start_bot()
    for _ in range(50):
        server.post(ALICE)
    await server.restart_bot()
    assert len(server.role_messages) == 1


# wrong settings


@story
async def test_unknown_role_is_logged_and_the_others_work(server):
    await server.start_bot(roles="❓=Fehlt,⛏️=Minecraft+Weg,🪓=Valheim")
    assert "roles not found: Fehlt, Weg" in server.log.text
    assert server.role_message["reactions"] == {"🪓": [BOT]}
    assert "Minecraft" not in server.role_message["embeds"][0]["description"]

    await server.react(ALICE, "🪓")
    await server.react(ALICE, "⛏️")
    await server.settle()
    assert server.members[ALICE] == {"Valheim"}


@story
async def test_nothing_is_written_without_channel_or_roles(server):
    await server.start_bot()
    for settings in {"channel": "gibtsnicht"}, {"roles": "❓=Fehlt"}:
        await server.restart_bot(**settings)
        await server.react(ALICE, "⛏️")
        await server.settle()
        assert server.writes == []


@story
async def test_channel_can_be_given_by_id(server):
    await server.start_bot(channel="600")
    assert len(server.role_messages) == 1


@story
async def test_largest_allowed_configuration_fits_into_the_limits_of_discord(server):
    emoji = [chr(0x1F600 + n) for n in range(20)]
    server.roles |= {f"{n:0100}": 800 + n for n in range(20)}
    await server.start_bot(roles=",".join(f"{e}={n:0100}" for n, e in enumerate(emoji)), hint="x" * 1500)
    assert list(server.role_message["reactions"]) == emoji


@bug("DB-6: one wrong emoji keeps all later ones from being added")
@story
async def test_one_wrong_emoji_does_not_stop_the_others(server):
    server.unknown_emoji = {"pick"}
    await server.start_bot(roles="⛏️=Minecraft,:pick:=verified,🪓=Valheim")
    server.errors.clear()
    assert list(server.role_message["reactions"]) == ["⛏", "🪓"]


# disturbances


@bug("DB-7: one failed player ends the catch-up for all others")
@story
async def test_catch_up_goes_on_after_one_player_failed(server):
    await server.start_bot()
    await server.stop_bot()
    await server.react(ALICE, "🪓")
    await server.react(BOB, "🪓")
    server.fail_once("PUT .*/roles/.*", 503, text="upstream connect error")
    await server.start_bot()
    server.errors.clear()
    assert [server.members[ALICE], server.members[BOB]].count({"Valheim"}) == 1


@bug("DB-2: the bot does nothing until the next start when its setup fails once")
@story
async def test_bot_sets_itself_up_when_the_server_arrives_late(server):
    server.guild_available = False
    await server.start_bot()
    await server.send("GUILD_CREATE", server.guild())
    await server.settle()
    assert len(server.role_messages) == 1
    await server.react(ALICE, "🪓")
    await server.settle()
    assert server.members[ALICE] == {"Valheim"}
