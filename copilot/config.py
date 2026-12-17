"""Settings: config/default.yaml (in the repo) overlaid with config/settings.yaml (yours, git-ignored)."""
from __future__ import annotations

import copy
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DEFAULT_FILE = CONFIG_DIR / "default.yaml"
USER_FILE = Path(os.environ.get("COPILOT_SETTINGS", CONFIG_DIR / "settings.yaml"))
DATA_DIR = Path(os.environ.get("COPILOT_DATA", ROOT / "data"))
DB_FILE = DATA_DIR / "copilot.db"

# True in the online demo (the app running inside the browser on GitHub Pages): demo data, live features off.
DEMO = os.environ.get("COPILOT_DEMO") == "1" or sys.platform == "emscripten"
REPO_URL = "https://github.com/Nassaux/job-hunt-copilot"


def _merge(base: dict, over: dict) -> dict:
    """Dicts merge key by key; lists and values from `over` replace those in `base`."""
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def defaults() -> dict:
    return yaml.safe_load(DEFAULT_FILE.read_text(encoding="utf-8")) or {}


def user_overrides() -> dict:
    if USER_FILE.exists():
        return yaml.safe_load(USER_FILE.read_text(encoding="utf-8")) or {}
    return {}


def load() -> dict:
    return _merge(defaults(), user_overrides())


def get(path: str, default=None):
    """get('pipeline.stages') → value from the merged settings."""
    node = load()
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _diff(base: dict, new: dict) -> dict:
    """Only the keys where `new` differs from `base`, so settings.yaml stays short and readable."""
    out = {}
    for k, v in new.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            d = _diff(base[k], v)
            if d:
                out[k] = d
        elif base.get(k) != v:
            out[k] = v
    return out


def set_value(path: str, value) -> None:
    """Change one setting and save it to config/settings.yaml."""
    merged = load()
    node = merged
    parts = path.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value
    save(merged)


def save(merged: dict) -> None:
    USER_FILE.parent.mkdir(parents=True, exist_ok=True)
    diff = _diff(defaults(), merged)
    header = ("# Your personal settings. Only what differs from config/default.yaml is stored here.\n"
              "# Edit on the Settings page or by hand. Delete this file to go back to the defaults.\n")
    USER_FILE.write_text(header + yaml.safe_dump(diff, sort_keys=False, allow_unicode=True), encoding="utf-8")


def reset() -> None:
    if USER_FILE.exists():
        USER_FILE.unlink()


# ── shortcuts used everywhere ────────────────────────────────────────────────
def stages() -> list[str]:
    return list(get("pipeline.stages") or ["Applied"])


def statuses() -> list[str]:
    return list(get("pipeline.statuses") or ["Active", "Rejected", "Ghosted", "Withdrawn"])


def app_fields() -> list[dict]:
    return list(get("applications.fields") or [])
