"""
Failover test for voicelink.

Spins up fake Lavalink nodes on localhost, turns them on and off, and checks that:
  1. a node that is down at startup stays in the pool and reconnects on its own,
  2. a player on a dead node moves to another node and resumes the same track,
  3. if every node is down, players wait and resume when a node comes back.

Usage:  python tests/failover_test.py <path-to-bot-root>
"""
import asyncio
import logging
import sys
import time
import types

from aiohttp import web

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
from voicelink.pool import NodePool  # noqa: E402
from voicelink.player import Player  # noqa: E402
from voicelink.filters import Filters  # noqa: E402
from voicelink.config import Config  # noqa: E402
from voicelink.enums import RequestMethod as voicelink_RequestMethod  # noqa: E402

Config({"client_id": 1})  # minimal bot config, no settings.json needed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("vocard")


class FakeLavalink:
    """Just enough of the Lavalink v4 API for voicelink to connect and play."""

    def __init__(self, name: str, port: int):
        self.name, self.port = name, port
        self.runner = None
        self.patches: list = []
        self.deletes: list = []
        self.sockets: list = []
        self.search_mode = "ok"  # ok | error | empty
        self.reject_prefix = None  # reject tracks whose encoded id starts with this (can't decode them)

    async def ws(self, req):
        ws = web.WebSocketResponse()
        await ws.prepare(req)
        self.sockets.append(ws)
        await ws.send_json({"op": "ready", "sessionId": f"sess-{self.name}", "resumed": False})
        async for _ in ws:
            pass
        return ws

    async def info(self, req):
        return web.json_response({"version": {"semver": "4.0.0"}, "plugins": []})

    async def patch(self, req):
        body = await req.json()
        if self.reject_prefix and str(body.get("encodedTrack", "")).startswith(self.reject_prefix):
            return web.json_response({"status": 400, "error": "Bad Request", "message": "Failed to decode track"}, status=400)
        self.patches.append(body)
        return web.json_response({})

    async def delete(self, req):
        self.deletes.append(req.match_info["gid"])
        return web.Response(status=204)

    async def loadtracks(self, req):
        if self.search_mode == "error":
            return web.json_response({"loadType": "error", "data": {"message": "Sign in to confirm you're not a bot", "severity": "common"}})
        if self.search_mode == "empty":
            return web.json_response({"loadType": "empty", "data": {}})
        info = {"identifier": "abc", "isSeekable": True, "author": "Cat", "length": 200000, "isStream": False,
                "position": 0, "title": f"found on {self.name}", "uri": "https://example.com/abc",
                "sourceName": "youtube", "artworkUrl": None, "isrc": None}
        return web.json_response({"loadType": "search", "data": [{"encoded": f"ENC-{self.name}", "info": info, "pluginInfo": {}}]})

    async def start(self):
        app = web.Application()
        app.router.add_get("/v4/websocket", self.ws)
        app.router.add_get("/v4/info", self.info)
        app.router.add_get("/v4/loadtracks", self.loadtracks)
        app.router.add_patch("/v4/sessions/{sid}/players/{gid}", self.patch)
        app.router.add_delete("/v4/sessions/{sid}/players/{gid}", self.delete)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", self.port).start()
        log.info(f"[fake] {self.name} UP")

    async def stop(self):
        for ws in self.sockets:
            await ws.close()
        self.sockets.clear()
        await self.runner.cleanup()
        log.info(f"[fake] {self.name} DOWN")

    async def send_event(self, payload: dict):
        for ws in self.sockets:
            await ws.send_json(payload)


class FakeBot:
    user = types.SimpleNamespace(id=1)
    loop = None

    def add_listener(self, *a):
        pass

    def dispatch(self, *a, **k):
        FakeBot.dispatched.append(a[0])

    async def wait_until_ready(self):
        pass


FakeBot.dispatched = []


class StubPlayer:
    """A tiny stand-in for voicelink.Player that borrows the real methods under test."""

    change_node = Player.change_node
    send = Player.send
    play = Player.play
    _dispatch_voice_update = Player._dispatch_voice_update
    _dispatch_event = Player._dispatch_event
    _try_playback_failover = Player._try_playback_failover
    _run_playback_failover = Player._run_playback_failover
    _play_on_other_node = Player._play_on_other_node
    _switch_node = Player._switch_node

    def __init__(self, node, bot):
        self._node = node
        node._players[42] = self
        self._bot = bot
        self.guild = self._guild = types.SimpleNamespace(id=42, name="test")
        self.channel = types.SimpleNamespace(id=7)
        self._voice_state = {"sessionId": "v", "event": {"token": "t", "endpoint": "e"}}
        self._volume = 80
        self._filters = Filters()
        self._paused = False
        self._current = types.SimpleNamespace(track_id="ENCODED", end_time=None, length=200000, title="x", uri="u")
        self._ending_track = None
        self._failover_track = None
        self._failover_tried = set()
        self._failover_pending = False
        self.position = 65000
        self._last_position = 0
        self._last_update = 0
        self._logger = log

    @property
    def current(self):
        return self._current

    @property
    def is_paused(self):
        return self._paused

    async def set_pause(self, v):
        self._paused = v

    async def teardown(self):
        log.error("TEARDOWN (should not happen)")
        check(False, "teardown was called")


def check(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg)
    if not cond:
        check.failed = True


check.failed = False


async def wait_for(pred, timeout):
    start = time.time()
    while time.time() - start < timeout:
        if pred():
            return True
        await asyncio.sleep(0.2)
    return False


async def main():
    bot = FakeBot()
    bot.loop = asyncio.get_running_loop()
    a, b = FakeLavalink("A", 23331), FakeLavalink("B", 23332)
    await a.start()  # B starts offline
    for name, port in (("A", 23331), ("B", 23332)):
        await NodePool.create_node(bot=bot, host="127.0.0.1", port=port, password="x", identifier=name)
    na, nb = NodePool._nodes["A"], NodePool._nodes["B"]

    print("\n1) A node that is down at startup stays in the pool and is retried")
    check("B" in NodePool._nodes and not nb._available, "B is in the pool, marked as unavailable")
    check(NodePool.get_node() is na, "get_node() returns A (never a dead node)")
    await b.start()
    check(await wait_for(lambda: nb._available, 30), "B reconnects on its own when it comes back")

    print("\n2) Search falls back to another node")
    a.search_mode = "error"
    tracks = await na.get_tracks("some song", requester=None, search_type="ytsearch")
    check(tracks and tracks[0].title == "found on B", "A fails the search -> results come from B")
    a.search_mode = "empty"
    tracks = await na.get_tracks("some song", requester=None, search_type="ytsearch")
    check(tracks and tracks[0].title == "found on B", "A returns nothing -> results come from B")
    a.search_mode = b.search_mode = "empty"
    check(await na.get_tracks("some song", requester=None, search_type="ytsearch") is None, "every node returns nothing -> None")
    a.search_mode = b.search_mode = "ok"

    print("\n3) A track that fails to play moves to another node")
    p = StubPlayer(na, bot)
    FakeBot.dispatched.clear()
    await a.send_event({"op": "event", "type": "TrackExceptionEvent", "guildId": "42",
                        "track": {"encoded": "ENCODED", "info": {}},
                        "exception": {"message": "Sign in to confirm you're not a bot", "severity": "common", "cause": ""}})
    await a.send_event({"op": "event", "type": "TrackEndEvent", "guildId": "42",
                        "track": {"encoded": "ENCODED", "info": {}}, "reason": "loadFailed"})
    moved = await wait_for(lambda: p._node is nb and any(x.get("encodedTrack") == "ENCODED" for x in b.patches), 10)
    check(moved, "the player moved to B and replays the same track")
    check("42" in a.deletes, "the player was removed from A (no double audio)")
    check(not any("track_exception" in d or "track_end" in d for d in FakeBot.dispatched),
          "the error did not skip the song")
    check(p._current is not None, "the current track was kept")

    # The same track now fails on B as well: no node left to try -> normal behaviour, no ping-pong
    FakeBot.dispatched.clear()
    await b.send_event({"op": "event", "type": "TrackExceptionEvent", "guildId": "42",
                        "track": {"encoded": "ENCODED", "info": {}},
                        "exception": {"message": "Still blocked", "severity": "common", "cause": ""}})
    got = await wait_for(lambda: any("track_exception" in d for d in FakeBot.dispatched), 5)
    check(got and p._node is nb, "if every node fails the track, it is skipped as usual (no loop)")

    print("\n4) The node with music dies -> the player moves to another node")
    b.patches.clear()
    p._failover_tried.clear()
    # put the player back on A
    await p.change_node(node=na)
    a.patches.clear()
    await b.stop()  # B is not playing: nothing should move
    await asyncio.sleep(0.5)
    check(p._node is na, "a node without players dies -> nothing moves")
    await b.start()
    check(await wait_for(lambda: nb._available, 70), "B comes back")
    await a.stop()
    moved = await wait_for(lambda: p._node is nb and any("encodedTrack" in x for x in b.patches), 10)
    check(moved, "the player moved to B")
    check(42 in nb._players and 42 not in na._players, "B owns the player, A does not")
    check(any("voice" in x for x in b.patches), "B received the voice connection")
    check(any(x.get("volume") == 80 for x in b.patches), "B received the volume (80)")
    plays = [x for x in b.patches if "encodedTrack" in x]
    check(plays and plays[-1]["encodedTrack"] == "ENCODED" and plays[-1]["position"] == "65000",
          "B resumes the same track at the same position (65 s)")

    print("\n5) Every node is down -> the player waits instead of being destroyed")
    await b.stop()
    await asyncio.sleep(2)
    check(p._node is nb and 42 in nb._players, "the player waits on B (no teardown)")
    before = len(b.patches)
    await b.start()
    check(await wait_for(lambda: nb._available, 70), "B comes back and reconnects")
    restored = await wait_for(lambda: any("encodedTrack" in x for x in b.patches[before:]), 20)
    check(restored, "when B returns, the track resumes")

    print("\n6) Odd payloads from Lavalink-compatible servers don't crash anything")
    loop = asyncio.get_running_loop()
    errors = []
    loop.set_exception_handler(lambda _loop, ctx: errors.append(ctx))
    await b.send_event({"op": "event", "type": "TrackStartEvent", "track": {"encoded": "X", "info": {}}})  # no guildId
    await b.send_event({"op": "event", "type": "SomeCustomEvent", "guildId": "42"})  # unknown event type
    await b.send_event({"op": "somethingNew", "data": 1})  # unknown op
    await asyncio.sleep(1)
    check(not errors, "no exceptions for events without guildId, unknown events or unknown ops")
    check(p._node is nb and p._current is not None, "the player is unaffected")

    print("\n7) A node that can't decode a track from another node -> play it on the node that loaded it")
    await a.start()
    check(await wait_for(lambda: na._available, 70), "A is back")
    await p._switch_node(na)
    a.search_mode, a.reject_prefix = "error", "ENC-B"   # A can't load it, and can't decode B's tracks
    tracks = await na.get_tracks("a youtube mix", requester=None, search_type="ytsearch")
    check(tracks and tracks[0].origin_node == "B", "the track was loaded by B and remembers it")
    b.patches.clear()
    try:
        await p.play(tracks[0])
        played = True
    except Exception as e:
        played = False
        log.error(f"play failed: {e}")
    check(played and p._node is nb, "A rejects it -> the player moves to B instead of skipping the song")
    check(any(x.get("encodedTrack") == "ENC-B" for x in b.patches), "B plays the track")
    try:
        await na.send(voicelink_RequestMethod.PATCH, "sessions/sess-A/players/42", {"encodedTrack": "ENC-B"})
    except Exception as e:
        check("answered 400" in str(e) and "Failed to decode track" in str(e), f"errors say what the node answered: {e}")
    a.search_mode, a.reject_prefix = "ok", None

    print("\nRESULT:", "FAILED" if check.failed else "ALL OK")
    for t in asyncio.all_tasks():
        if t is not asyncio.current_task():
            t.cancel()
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
