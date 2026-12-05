"""
Keeps settings.json up to date with its example file 🐾

On startup, every setting in the example that your settings.json doesn't have yet
(new options added in an update) is added with its default value:

- existing values are never changed, and settings that aren't in the example are kept;
- keys follow the order of the example (your extra keys go at the end);
- placeholder values such as "YOUR_BOT_TOKEN" are added as empty strings,
  so they never override environment variables;
- the contents of "nodes" are never touched (your Lavalink nodes are yours);
- when something is added, the previous file is saved as settings.json.backup;
- if the bot's settings.json doesn't exist, it is created from the example
  (unless the bot is configured with a TOKEN environment variable).
  The dashboard's settings.json is never created: no file means no dashboard.

Used by start.py for the bot and the dashboard. Can also be run by hand:
    python config_sync.py
"""
import json
import os
import shutil
from typing import Any, Dict, List, Tuple

ROOT = os.path.dirname(os.path.abspath(__file__))

# (example file, settings file, keys whose contents must never be merged, create if missing)
TARGETS: List[Tuple[str, str, Tuple[str, ...], bool]] = [
    (os.path.join(ROOT, "settings Example.json"), os.path.join(ROOT, "settings.json"), ("nodes",), True),
    (os.path.join(ROOT, "dashboard", "settings Example.json"), os.path.join(ROOT, "dashboard", "settings.json"), (), False),
]


def log(msg: str) -> None:
    print(f"[meowdy] {msg}", flush=True)


def _default(value: Any) -> Any:
    """Default value to add for a missing setting: placeholders become empty strings."""
    if isinstance(value, str) and value.startswith("YOUR_"):
        return ""
    if isinstance(value, dict):
        return {k: _default(v) for k, v in value.items()}
    return value


def merge(example: Dict[str, Any], current: Dict[str, Any], skip_keys: Tuple[str, ...] = (), path: str = "") -> Tuple[Dict[str, Any], List[str]]:
    """Returns (merged settings, list of added setting paths). `current` is not modified."""
    merged: Dict[str, Any] = {}
    added: List[str] = []

    for key, ex_value in example.items():
        full = f"{path}.{key}" if path else key
        if key not in current:
            merged[key] = _default(ex_value)
            added.append(full)
        elif isinstance(ex_value, dict) and isinstance(current[key], dict) and key not in skip_keys:
            merged[key], sub_added = merge(ex_value, current[key], (), full)
            added += sub_added
        else:
            merged[key] = current[key]

    for key, value in current.items():  # settings that aren't in the example are kept
        if key not in merged:
            merged[key] = value

    return merged, added


def sync_file(example_path: str, settings_path: str, skip_keys: Tuple[str, ...] = (), create: bool = True) -> List[str]:
    """Syncs one settings file with its example. Returns the added setting paths."""
    if not os.path.isfile(example_path):
        return []

    name = os.path.relpath(settings_path, ROOT)
    try:
        with open(example_path, encoding="utf-8") as f:
            example = json.load(f)
    except (OSError, ValueError) as e:
        log(f"Could not read {os.path.basename(example_path)}: {e}")
        return []

    if not os.path.isfile(settings_path):
        if not create or os.getenv("TOKEN"):
            return []  # not wanted, or the bot is configured with environment variables
        try:
            with open(settings_path, "w", encoding="utf-8") as f:
                json.dump(_default(example), f, indent=4, ensure_ascii=False)
            log(f"Created {name} from the example. Fill it in and restart!")
        except OSError as e:
            log(f"Could not create {name}: {e}")
        return []

    try:
        with open(settings_path, encoding="utf-8") as f:
            current = json.load(f)
    except (OSError, ValueError) as e:
        log(f"{name} is not valid JSON, leaving it untouched: {e}")
        return []

    if not isinstance(current, dict):
        log(f"{name} is not a JSON object, leaving it untouched.")
        return []

    merged, added = merge(example, current, skip_keys)
    if not added:
        return []

    try:
        shutil.copy2(settings_path, settings_path + ".backup")
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=4, ensure_ascii=False)
        log(f"Added {len(added)} new setting(s) to {name}: {', '.join(added)}")
        log(f"Your previous file was saved as {name}.backup")
    except OSError as e:
        log(f"Could not update {name}, continuing without the new settings: {e}")
        return []
    return added


def sync_all() -> None:
    for example_path, settings_path, skip_keys, create in TARGETS:
        try:
            sync_file(example_path, settings_path, skip_keys, create)
        except Exception as e:  # never stop the bot because of this
            log(f"Settings sync failed for {os.path.relpath(settings_path, ROOT)}: {e}")


if __name__ == "__main__":
    sync_all()
