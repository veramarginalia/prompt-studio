"""prompt-studio settings: one JSON file per profile under plugin-data/prompt-studio/."""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

PLUGIN_ID = "prompt-studio"
_LOCK = threading.Lock()
_PROFILE_RE = re.compile(r"^[a-z0-9_-]{1,64}$")

DEFAULTS: dict = {
    "enabled": True,
    "pre_history": "",
    "system_append": "",
    "post_history": "",
    "max_output_tokens": 0,   # 0 = leave the request's own value alone
    "temperature": None,      # null = leave alone
    "top_p": None,
    # Never inject into background jobs: their prompts are operational, not conversational.
    "disabled_platforms": ["cron", "kanban", "subagent", "batch", "webhook", "system"],
    "debug_dump": False,
}

MAX_SLOT_CHARS = 40_000


def hermes_home() -> Path:
    try:
        from hermes_constants import get_hermes_home
        return Path(get_hermes_home())
    except Exception:  # noqa: BLE001
        return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")


def _profiles_root() -> Path | None:
    for cand in (hermes_home() / "profiles", hermes_home().parent / "profiles"):
        if cand.is_dir():
            return cand
    return None


def settings_path(profile: str = "") -> Path:
    """Resolve the settings file for a profile name ('' / 'default' = this HERMES_HOME)."""
    name = (profile or "").strip()
    if name in ("", "default"):
        base = hermes_home()
    else:
        if not _PROFILE_RE.match(name):
            raise ValueError(f"invalid profile name: {name!r}")
        root = _profiles_root()
        base = root / name if root and (root / name).is_dir() else None
        if base is None:
            raise ValueError(f"unknown profile: {name}")
    folder = base / "plugin-data" / PLUGIN_ID
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "settings.json"


def load(profile: str = "") -> dict:
    out = dict(DEFAULTS)
    try:
        raw = json.loads(settings_path(profile).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key in out:
                if key in raw:
                    out[key] = raw[key]
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001 — corrupt file must not break requests
        pass
    return out


def validate(data: dict) -> dict:
    """Clamp an incoming settings dict to sane values. Raises ValueError on junk."""
    if not isinstance(data, dict):
        raise ValueError("settings must be an object")
    out = dict(DEFAULTS)
    for slot in ("pre_history", "system_append", "post_history"):
        text = data.get(slot, out[slot])
        if not isinstance(text, str):
            raise ValueError(f"{slot} must be a string")
        out[slot] = text[:MAX_SLOT_CHARS]
    out["enabled"] = bool(data.get("enabled", True))
    out["debug_dump"] = bool(data.get("debug_dump", False))
    max_out = data.get("max_output_tokens", 0)
    if isinstance(max_out, bool) or not isinstance(max_out, (int, float)):
        raise ValueError("max_output_tokens must be a number")
    out["max_output_tokens"] = max(0, min(int(max_out), 200_000))
    for key, hi in (("temperature", 2.0), ("top_p", 1.0)):
        value = data.get(key, None)
        if value is None or value == "":
            out[key] = None
        elif isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be a number")
        else:
            out[key] = max(0.0, min(float(value), hi))
    platforms = data.get("disabled_platforms", out["disabled_platforms"])
    if not isinstance(platforms, list):
        raise ValueError("disabled_platforms must be a list")
    out["disabled_platforms"] = [str(p) for p in platforms][:20]
    return out


def save(profile: str, data: dict) -> dict:
    clean = validate(data)
    path = settings_path(profile)
    with _LOCK:
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    return clean


def last_request_path(profile: str = "") -> Path:
    return settings_path(profile).parent / "last-request.json"
