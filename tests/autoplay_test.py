"""
Tests for Meowdy's autoplay: no repeats, some variety, no streams or very long videos,
and a YouTube Music fallback for sources without recommendations.

Usage:  python tests/autoplay_test.py <path-to-bot-root>
"""
import asyncio
import logging
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
import voicelink  # noqa: E402
from voicelink.player import Player  # noqa: E402
from voicelink.objects import Track  # noqa: E402
from voicelink.queue import Queue  # noqa: E402

voicelink.Config({"client_id": 1})
failed = False


def check(cond, msg):
    global failed
    print(("  OK   " if cond else "  FAIL ") + msg)
    failed |= not cond


class Bot:
    class user:
        id = 1
        bot = True


def track(title, author, ident, source="youtube", length=200_000, stream=False):
    return Track(info={"title": title, "author": author, "identifier": ident, "uri": f"https://x/{ident}",
                       "sourceName": source, "length": length, "isStream": stream}, requester=Bot.user)


class FakeNode:
    _available = True

    def __init__(self, recs, search=None):
        self.recs, self.search, self.queries = recs, search or [], []
        self.bot = Bot

    async def get_tracks(self, query, *, requester, search_type=None):
        self.queries.append(query)
        if "list=RD" in query or query.startswith("sprec"):
            return self.recs.get(query.split("v=")[-1].split("&")[0], [])
        return self.search


def make_player(node, history):
    p = Player.__new__(Player)
    p.client = p._bot = Bot
    p._node = node
    p._logger = logging.getLogger("test")
    p._autoplay_task = None
    p._guild = type("G", (), {"name": "test", "id": 1})()
    p.settings = {}
    p.queue = Queue(1000, False, lambda *a: "")
    for t in history:
        p.queue.put(t)
    p.queue._position = len(history)
    p.added = []

    async def add_track(tracks, **kwargs):
        p.added += tracks
        return len(tracks)
    p.add_track = add_track
    return p


async def main():
    seed = track("Nine Lives", "The Tabbies", "seed")
    old = track("Moonlight Meow", "Lofi Cats", "old")
    recs = [seed,                                                    # the seed itself
            track("Nine Lives (Official Video)", "The Tabbies", "dup"),  # same song, other upload
            track("Moonlight Meow", "Lofi Cats", "old2"),            # already played
            track("Live radio 24/7", "Radio", "live", stream=True),
            track("10 hour loop", "Loops", "long", length=10 * 3600_000),
            track("A", "Cat Band", "a"), track("B", "Cat Band", "b"), track("C", "Cat Band", "c"),
            track("D", "Paws", "d"), track("E", "Purr", "e"), track("F", "Mew", "f"), track("G", "Nya", "g")]
    print("\n1) YouTube song")
    p = make_player(FakeNode({"seed": recs}), [old, seed])
    ok = await p.get_recommendations()
    titles = [t.title for t in p.added]
    check(ok and len(p.added) == Player.AUTOPLAY_BATCH, f"adds a batch of {Player.AUTOPLAY_BATCH}: {titles}")
    check("Nine Lives" not in titles and "Nine Lives (Official Video)" not in titles and "Moonlight Meow" not in titles,
          "skips songs already played, including other uploads of them")
    check("Live radio 24/7" not in titles and "10 hour loop" not in titles, "skips streams and very long videos")
    check(titles.count("C") == 0 and sum(t.author == "Cat Band" for t in p.added) == 2, "at most 2 songs of the same artist")

    print("\n2) SoundCloud song (no recommendations of its own)")
    sc = track("Catnip Dreams", "Whisker Beats", "sc1", source="soundcloud")
    node = FakeNode({"ytm1": [track("H", "Hiss", "h"), track("I", "Meowz", "i")]}, search=[track("Catnip Dreams", "Whisker Beats", "ytm1")])
    p = make_player(node, [sc])
    ok = await p.get_recommendations()
    check(ok and [t.title for t in p.added] == ["H", "I"], "found on YouTube Music and used its mix")
    check(any("Whisker Beats - Catnip Dreams" in q for q in node.queries), "searched by artist and title")

    print("\n3) Artist mode")
    artist_search = [track("Purr Song", "The Tabbies", "t1"), track("Tail Tales", "The Tabbies - Topic", "t2"),
                     track("Whisker Waltz", "TheTabbiesVEVO", "t3"), track("Nine Lives", "The Tabbies", "seed2"),
                     track("Cover of Nine Lives", "Someone Else", "x1"), track("Feline Fine", "The Tabbies", "t4"),
                     track("Mew Mew", "The Tabbies", "t5")]
    node = FakeNode({"seed": recs}, search=artist_search)
    p = make_player(node, [old, seed])
    p.settings["autoplay_mode"] = "artist"
    ok = await p.get_recommendations()
    authors = [Player._artist_key(t.author) for t in p.added]
    titles = [t.title for t in p.added]
    check(ok and len(p.added) == Player.AUTOPLAY_BATCH, f"adds a batch of {Player.AUTOPLAY_BATCH}: {titles}")
    check(authors.count("thetabbies") == Player.AUTOPLAY_BATCH - 1, "mostly the artist that is playing (also its Topic/VEVO channels)")
    check("Nine Lives" not in titles and "Cover of Nine Lives" not in titles, "not the song that just played, nor other artists' search results")
    check(any("The Tabbies" in q for q in node.queries), "searched the artist on YouTube Music")

    print("\n4) Nothing new to add")
    p = make_player(FakeNode({"seed": [seed]}), [seed])
    check(await p.get_recommendations() is False and not p.added, "returns False instead of looping on the same song")


asyncio.run(main())
print("\nRESULT:", "FAILED" if failed else "ALL OK")
sys.exit(1 if failed else 0)
