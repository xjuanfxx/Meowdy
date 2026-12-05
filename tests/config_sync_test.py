"""
Tests for config_sync.py: new settings are added, existing ones are never changed.

Usage:  python tests/config_sync_test.py <path-to-bot-root>
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
import config_sync  # noqa: E402

failed = False


def check(cond, msg):
    global failed
    print(("  OK   " if cond else "  FAIL ") + msg)
    failed |= not cond


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


example = {
    "token": "YOUR_BOT_TOKEN",
    "client_id": "YOUR_BOT_CLIENT_ID",
    "nodes": {"DEFAULT": {"host": "lavalink", "port": 2333, "password": "youshallnotpass", "identifier": "DEFAULT"}},
    "prefix": "?",
    "embed_color": "0xf5c2e7",
    "activity": [{"type": "listening", "name": "/help 🐾", "status": "online"}],
    "logging": {"file": {"path": "./logs", "enable": True}, "level": {"discord": "INFO", "vocard": "INFO", "ipc_client": "INFO"}},
    "ipc_client": {"host": "127.0.0.1", "port": 8000, "password": "YOUR_PASSWORD", "enable": False},
    "timer_settings": {"inactive_player_cleanup": 600},
}

# An old settings.json: real values, missing newer options, an extra custom key
old = {
    "token": "real-token-123",
    "client_id": 42,
    "nodes": {"MY-NODE": {"host": "free.node.example", "port": 443, "password": "pw", "identifier": "MY-NODE"}},
    "prefix": "!",
    "embed_color": "0xb3b3b3",
    "activity": [{"type": "playing", "name": "music", "status": "idle"}],
    "logging": {"file": {"path": "./logs", "enable": False}, "level": {"discord": "WARNING"}},
    "my_custom_key": "keep me",
}

with tempfile.TemporaryDirectory() as tmp:
    ex_path, st_path = os.path.join(tmp, "settings Example.json"), os.path.join(tmp, "settings.json")
    write(ex_path, example)
    write(st_path, old)

    print("\n1) Old settings.json gets the new settings")
    added = config_sync.sync_file(ex_path, st_path, ("nodes",))
    new = read(st_path)
    check(set(added) == {"logging.level.vocard", "logging.level.ipc_client", "ipc_client", "timer_settings"},
          f"added exactly the missing settings: {added}")
    check(new["token"] == "real-token-123" and new["client_id"] == 42 and new["prefix"] == "!", "existing values unchanged")
    check(new["embed_color"] == "0xb3b3b3", "your colour is kept (not replaced by the new default)")
    check(new["activity"] == old["activity"], "lists are kept as they are")
    check(new["logging"]["file"]["enable"] is False and new["logging"]["level"]["discord"] == "WARNING", "nested values unchanged")
    check(new["logging"]["level"]["vocard"] == "INFO", "missing nested settings added with their default")
    check(new["nodes"] == old["nodes"], "nodes untouched (the example DEFAULT node is not added)")
    check(new["ipc_client"]["password"] == "", "placeholders are added empty, not as 'YOUR_PASSWORD'")
    check(new["my_custom_key"] == "keep me", "settings that aren't in the example are kept")
    check(list(new)[:len(example)] == list(example), "keys follow the example's order")
    check(read(st_path + ".backup") == old, "a backup of the previous file was saved")

    print("\n2) Running it again changes nothing")
    os.remove(st_path + ".backup")
    check(config_sync.sync_file(ex_path, st_path, ("nodes",)) == [], "nothing added the second time")
    check(not os.path.exists(st_path + ".backup"), "no backup when nothing changes")

    print("\n3) Broken or missing files")
    with open(st_path, "w") as f:
        f.write("{ not json")
    check(config_sync.sync_file(ex_path, st_path) == [] and open(st_path).read() == "{ not json", "invalid JSON is left untouched")
    os.remove(st_path)
    config_sync.sync_file(ex_path, st_path, create=False)
    check(not os.path.exists(st_path), "not created when create=False (dashboard)")
    os.environ.pop("TOKEN", None)
    config_sync.sync_file(ex_path, st_path, create=True)
    created = read(st_path)
    check(created["token"] == "" and created["prefix"] == "?", "created from the example with empty placeholders")

print("\nRESULT:", "FAILED" if failed else "ALL OK")
sys.exit(1 if failed else 0)
