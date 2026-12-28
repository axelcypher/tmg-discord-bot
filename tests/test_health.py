"""The heartbeat of the bot together with the HEALTHCHECK of the Dockerfile."""

import asyncio
import contextlib
import json
import re
import subprocess
import sys
import time
import types
from pathlib import Path
from unittest import mock

from fake_discord import ALICE, BOB, main, story

IN_THE_IMAGE = main.HEARTBEAT.as_posix()


def healthy(heartbeat: Path) -> bool:
    """Runs the health check of the image on this heartbeat file."""
    dockerfile = (Path(__file__).parents[1] / "Dockerfile").read_text(encoding="utf-8")
    _, _, code = json.loads(re.search(r"^HEALTHCHECK.*?CMD (\[.*?\])$", dockerfile, re.S | re.M)[1])
    check = subprocess.run([sys.executable, "-c", code.replace(IN_THE_IMAGE, heartbeat.as_posix())], capture_output=True)
    return check.returncode == 0


@contextlib.contextmanager
def clock():
    """The bot's pauses end when the test calls the returned function, not after 30 seconds."""
    pauses: list[asyncio.Future] = []

    async def sleep(_: float) -> None:
        pauses.append(asyncio.get_running_loop().create_future())
        await pauses[-1]

    async def next_pause_over() -> None:
        while not pauses:
            await asyncio.sleep(0.001)
        pauses.pop().set_result(None)
        while not pauses:
            await asyncio.sleep(0.001)

    fake = types.ModuleType("asyncio")
    vars(fake).update(vars(asyncio) | {"sleep": sleep})
    with mock.patch.object(main, "asyncio", fake):
        yield next_pause_over


def test_only_a_fresh_heartbeat_is_healthy(tmp_path):
    heartbeat = tmp_path / "heartbeat"
    assert not healthy(heartbeat)
    heartbeat.write_text(str(int(time.time())))
    assert healthy(heartbeat)
    heartbeat.write_text(str(int(time.time()) - 121))
    assert not healthy(heartbeat)
    heartbeat.write_text("")
    assert not healthy(heartbeat)


@story
async def test_connected_bot_is_healthy(server):
    with clock() as half_a_minute_later:
        await server.start_bot()
        await half_a_minute_later()
        assert healthy(server.heartbeat)
        server.heartbeat.unlink()
        await half_a_minute_later()
        assert healthy(server.heartbeat)


@story
async def test_bot_without_its_message_is_not_healthy_and_tries_again(server):
    with clock() as half_a_minute_later:
        server.fail_once("GET .*/messages", 503, text="upstream connect error")
        await server.start_bot()
        assert server.role_messages == []
        await half_a_minute_later()
        assert not server.heartbeat.exists()
        async with asyncio.timeout(10):
            while not server.bot._setup_done:
                await asyncio.sleep(0.01)
        await server.react(ALICE, "🪓")
        await server.settle()
        assert server.members[ALICE] == {"Valheim"}
        await half_a_minute_later()
        assert healthy(server.heartbeat)


@story
async def test_bot_without_connection_sends_no_heartbeat(server):
    with clock() as half_a_minute_later:
        await server.start_bot()
        await server.disappear()
        server.heartbeat.unlink(missing_ok=True)
        await half_a_minute_later()
        assert not server.heartbeat.exists()


@story
async def test_player_who_failed_during_the_catch_up_is_tried_again(server):
    await server.start_bot()
    await server.stop_bot()
    await server.react(ALICE, "🪓")
    await server.react(BOB, "🪓")
    with clock() as half_a_minute_later:
        server.fail_once("PUT .*/roles/.*", 503, text="upstream connect error")
        await server.start_bot()
        assert [server.members[ALICE], server.members[BOB]].count({"Valheim"}) == 1
        await half_a_minute_later()
        async with asyncio.timeout(10):
            while not server.bot._setup_done:
                await asyncio.sleep(0.01)
    assert server.members[ALICE] == server.members[BOB] == {"Valheim"}
