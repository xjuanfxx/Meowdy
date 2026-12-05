"""
Tests for leaving after inactivity: a paused player leaves after a while unless 24/7 is on.

Usage:  python tests/inactivity_test.py <path-to-bot-root>
"""
import asyncio
import logging
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
import voicelink  # noqa: E402
from voicelink.player import Player  # noqa: E402
from voicelink.queue import Queue  # noqa: E402

voicelink.Config({"client_id": 1})
voicelink.Config().timer_settings = {"inactive_player_cleanup": 0.2}
failed = False


def check(cond, msg):
    global failed
    print(("  OK   " if cond else "  FAIL ") + msg)
    failed |= not cond


class Member:
    def __init__(self, bot):
        self.bot = bot
        self.voice = type("V", (), {"self_deaf": bot})()


def make_player(mode247=False):
    p = Player.__new__(Player)
    loop = asyncio.get_running_loop()
    p.client = p._bot = type("B", (), {"loop": loop})()
    p._logger = logging.getLogger("test")
    p._guild = type("G", (), {"name": "test", "id": 1})()
    p._node = type("N", (), {"_players": {1: p}})()
    p.channel = type("C", (), {"members": [Member(True), Member(False)]})()
    p.settings = {"24/7": mode247}
    p.queue = Queue(1000, True, lambda *a: "")
    p.pause_votes, p.resume_votes = set(), set()
    p._paused = False
    p._is_connected = True
    p._current = None
    p._ipc_connection = False
    p._ipc_client = type("I", (), {"_is_connected": False})()
    p._inactive_cleanup_task = None
    p.torn_down = False

    async def send(**kwargs):
        return {}

    async def teardown():
        p.torn_down = True
    p.send, p.teardown = send, teardown
    return p


async def main():
    print("\n1) Paused, 24/7 off")
    p = make_player()
    await p.set_pause(True)
    await asyncio.sleep(0.4)
    check(p.torn_down, "leaves the channel after the inactivity time")

    print("\n2) Paused, then resumed")
    p = make_player()
    await p.set_pause(True)
    await asyncio.sleep(0.05)
    await p.set_pause(False)
    await asyncio.sleep(0.4)
    check(not p.torn_down, "resuming cancels the timer")

    print("\n3) Paused, 24/7 on")
    p = make_player(mode247=True)
    await p.set_pause(True)
    await asyncio.sleep(0.4)
    check(not p.torn_down, "stays in the channel")


asyncio.run(main())
print("\nRESULT:", "FAILED" if failed else "ALL OK")
sys.exit(1 if failed else 0)
