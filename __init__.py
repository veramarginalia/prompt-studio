"""prompt-studio — SillyTavern-style prompt slots + sampling knobs for Hermes.

Slots (per profile, editable from the desktop panel or /prompt):
  pre_history     → appended AFTER the assembled system prompt, BEFORE history
  system_append   → appended to the assembled system prompt (never replaces it)
  post_history    → suffixed to the newest user turn (classic ST post-history)
  max_output_tokens / temperature / top_p → applied at the wire

Everything fail-soft: an error passes the request through untouched.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from . import core, settings

logger = logging.getLogger(__name__)

PLUGIN_ID = "prompt-studio"


def register(ctx: Any) -> None:
    if os.environ.get("PROMPT_STUDIO_DISABLE", "").strip().lower() in {"1", "true", "yes", "on"}:
        logger.info("prompt-studio: PROMPT_STUDIO_DISABLE=1, skipping registration")
        return

    _register_middleware(ctx)
    _register_command(ctx)


# ── llm_request middleware ────────────────────────────────────────────────────

def _register_middleware(ctx: Any) -> None:
    try:
        ctx.register_middleware("llm_request", _llm_request)
        logger.info("prompt-studio: registered llm_request middleware")
    except Exception as exc:  # noqa: BLE001
        logger.warning("prompt-studio: failed to register llm_request middleware: %s", exc)


def _profile_name(ctx: Any = None) -> str:
    try:
        from hermes_constants import get_hermes_home
        home = Path(get_hermes_home())
        if home.name == "default":
            return ""
        parent = home.parent
        if parent.name == "profiles":
            return home.name
    except Exception:  # noqa: BLE001
        pass
    return ""


def _llm_request(request: dict, **context: Any) -> dict:
    """Apply this profile's prompt slots + sampling knobs. Always fail-soft."""
    try:
        if not isinstance(request, dict):
            return {"request": request}
        cfg = settings.load(_profile_name())
        if not cfg.get("enabled", True):
            return {"request": request}
        platform = str(context.get("platform") or "").strip().lower()
        if platform in {p.lower() for p in cfg.get("disabled_platforms", [])}:
            return {"request": request}

        out, report = core.apply(request, cfg, context)
        try:
            if cfg.get("debug_dump"):
                report["assembled_preview"] = core.assembled_system_preview(out, core.detect_shape(out))
                settings.last_request_path(_profile_name()).write_text(
                    json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        return {"request": out}
    except Exception as exc:  # noqa: BLE001
        logger.warning("prompt-studio: llm_request error (fail-soft): %s", exc)
        return {"request": request}


# ── /prompt slash command ─────────────────────────────────────────────────────

def _register_command(ctx: Any) -> None:
    try:
        ctx.register_command(
            "promptstudio",
            handler=_prompt_command,
            description="Prompt Studio: show/set prompt slots and sampling knobs for this profile.",
            args_hint="[show|set <slot> <text>|clear <slot>|temp <n>|topp <n>|max <n>|on|off]",
        )
        logger.info("prompt-studio: registered /promptstudio command")
    except Exception as exc:  # noqa: BLE001
        logger.warning("prompt-studio: failed to register /prompt command: %s", exc)


SLOTS = ("pre_history", "system_append", "post_history")


def _prompt_command(raw_args: str) -> str:
    profile = _profile_name()
    cfg = settings.load(profile)
    args = (raw_args or "").strip().split()
    if not args or args[0].lower() == "show":
        lines = [f"**Prompt Studio** — profile: `{profile or 'default'}`",
                 f"- enabled: `{cfg.get('enabled', True)}`"]
        for slot in SLOTS:
            text = str(cfg.get(slot) or "").strip()
            preview = (text[:80] + "…") if len(text) > 80 else text
            lines.append(f"- **{slot}**: {'(empty)' if not preview else preview}")
        for key in ("max_output_tokens", "temperature", "top_p"):
            lines.append(f"- **{key}**: `{cfg.get(key)}`")
        return "\n".join(lines)

    cmd = args[0].lower()
    if cmd in ("on", "off"):
        cfg["enabled"] = cmd == "on"
        settings.save(profile, cfg)
        return f"Prompt Studio is now **{cmd}** for this profile."
    # `set <slot> <text>` (documented) or bare `<slot> <text>`.
    tail = args[2:] if cmd == "set" and len(args) >= 3 else (args[1:] if cmd in SLOTS else [])
    if tail:
        slot = args[1] if cmd == "set" else cmd
        if slot not in SLOTS:
            return f"Unknown slot `{slot}`. Slots: {', '.join(SLOTS)}."
        text = " ".join(tail)
        cfg[slot] = text
        settings.save(profile, cfg)
        return f"**{slot}** set ({len(text)} chars)."
    if cmd == "clear" and len(args) >= 2 and args[1] in SLOTS:
        cfg[args[1]] = ""
        settings.save(profile, cfg)
        return f"**{args[1]}** cleared."
    if cmd in ("temp", "topp", "max") and len(args) >= 2:
        try:
            value = float(args[1])
        except ValueError:
            return f"Expected a number for {cmd}."
        if cmd == "temp":
            cfg["temperature"] = None if value < 0 else value
        elif cmd == "topp":
            cfg["top_p"] = None if value < 0 else value
        else:
            cfg["max_output_tokens"] = int(value)
        settings.save(profile, cfg)
        return f"**{cmd}** = `{cfg.get('temperature' if cmd == 'temp' else 'top_p' if cmd == 'topp' else 'max_output_tokens')}`."
    return ("Usage: `/promptstudio [show|set <slot> <text>|clear <slot>|temp <n>|topp <n>|max <n>|on|off]`")