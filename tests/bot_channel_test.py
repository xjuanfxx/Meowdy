"""
Tests for the bot channel (/settings botchannel): messages are routed to the configured channel.

Usage:  python tests/bot_channel_test.py <path-to-bot-root>
"""
import asyncio
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
import discord  # noqa: E402
from discord.ext import commands  # noqa: E402
import voicelink  # noqa: E402
from voicelink import utils  # noqa: E402
from voicelink.utils import TempCtx, dispatch_message  # noqa: E402

voicelink.Config({"client_id": 1})
failed = False


def check(cond, msg):
    global failed
    print(("  OK   " if cond else "  FAIL ") + msg)
    failed |= not cond


class FakeChannel:
    def __init__(self, cid, guild):
        self.id, self.guild, self.sent = cid, guild, []

    async def send(self, content=None, embed=None, allowed_mentions=None, silent=False, view=None, file=None, delete_after=None):
        self.sent.append(content)
        return content


class FakeGuild:
    id = 1

    def __init__(self):
        self.channels = {}

    def get_channel(self, cid):
        return self.channels.get(cid)


guild = FakeGuild()
general, bots, requests = (FakeChannel(i, guild) for i in (10, 20, 30))
guild.channels = {10: general, 20: bots, 30: requests}
SETTINGS = {}


async def fake_get_settings(guild_id, **kwargs):
    return SETTINGS


utils.MongoDBHandler.get_settings = fake_get_settings


def prefix_ctx(channel, interaction=None):
    ctx = commands.Context.__new__(commands.Context)
    ctx.__dict__.update(guild=guild, channel=channel, author=None, interaction=interaction)
    ctx.calls = []

    async def send(content=None, embed=None, allowed_mentions=None, silent=False, view=None, file=None, delete_after=None, ephemeral=False):
        ctx.calls.append((content, ephemeral))
    ctx.send = send
    return ctx


async def main():
    print("\n1) No bot channel: everything stays where it was used")
    await dispatch_message(TempCtx(None, general), "a")
    check(general.sent == ["a"] and not bots.sent, "player message sent in its own channel")

    SETTINGS.update(bot_channel=20, music_request_channel={"text_channel_id": 30})
    print("\n2) With a bot channel")
    await dispatch_message(TempCtx(None, general), "b")
    check(bots.sent == ["b"] and general.sent == ["a"], "player messages go to the bot channel")
    ctx = prefix_ctx(general)
    await dispatch_message(ctx, "c")
    check(bots.sent[-1] == "c" and not ctx.calls, "prefix command replies go to the bot channel")
    ctx = prefix_ctx(general, interaction=object())
    await dispatch_message(ctx, "d")
    check(ctx.calls == [("d", True)], "slash commands used elsewhere get a private (ephemeral) reply")
    ctx = prefix_ctx(bots, interaction=object())
    await dispatch_message(ctx, "e")
    check(ctx.calls == [("e", False)], "commands used in the bot channel answer normally")
    await dispatch_message(TempCtx(None, requests), "f")
    check(requests.sent == ["f"], "the song request channel keeps working")

    print("\n3) Bot channel deleted")
    SETTINGS.update(bot_channel=99)
    await dispatch_message(TempCtx(None, general), "g")
    check(general.sent[-1] == "g", "falls back to the original channel")


asyncio.run(main())
print("\nRESULT:", "FAILED" if failed else "ALL OK")
sys.exit(1 if failed else 0)
