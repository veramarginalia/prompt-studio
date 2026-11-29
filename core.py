"""prompt-studio wire transformer: prompt slots + sampling knobs at the llm_request layer.

Handles three request shapes (whatever transport built the kwargs):
- chat-completions: {messages: [{role, content}, ...], max_tokens, temperature, ...}
- anthropic:        {system: str|blocks, messages: [...], max_tokens, ...}
- codex responses:  {instructions: str, input: [...], max_output_tokens, ...}

Slot order in the system text (SillyTavern semantics):
  [assembled prompt] + [system_append] + [pre_history] ... [history] ... [post-history suffix]

Everything fails soft: on any error the request passes through untouched.
"""

from __future__ import annotations

import logging
import time
from typing import Any

logger = logging.getLogger(__name__)

SYSTEM_APPEND_NOTE = "\n\n"
MAX_REPORT_CHARS = 60_000


# ── shape detection ───────────────────────────────────────────────────────────

def detect_shape(request: dict) -> str:
    if not isinstance(request, dict):
        return "unknown"
    if "instructions" in request and "input" in request:
        return "codex"
    if "system" in request and "messages" in request:
        return "anthropic"
    if isinstance(request.get("messages"), list):
        return "chat"
    return "unknown"


# ── system slots (system_append then pre_history, appended after the assembled prompt) ──

def append_system(request: dict, shape: str, text: str) -> bool:
    """Append `text` to the system prompt WITHOUT replacing any of it."""
    if not text.strip():
        return False
    chunk = SYSTEM_APPEND_NOTE + text.strip()
    if shape == "anthropic":
        system = request.get("system")
        if isinstance(system, str):
            request["system"] = system + chunk
            return True
        if isinstance(system, list):
            system.append({"type": "text", "text": chunk.strip()})
            return True
        request["system"] = chunk.strip()
        return True
    if shape == "codex":
        base = request.get("instructions")
        request["instructions"] = (base or "") + chunk
        return True
    if shape == "chat":
        messages = request.get("messages")
        for i in range(len(messages) - 1, -1, -1):
            m = messages[i]
            if isinstance(m, dict) and m.get("role") == "system":
                content = m.get("content")
                if isinstance(content, str):
                    messages[i] = {**m, "content": content + chunk}
                    return True
        messages.insert(0, {"role": "system", "content": chunk.strip()})
        return True
    return False


# ── post-history (suffix to the newest user turn) ─────────────────────────────

def _suffix_user_content(item: dict, text: str) -> bool:
    content = item.get("content")
    if isinstance(content, str):
        item["content"] = content + "\n\n" + text
        return True
    if isinstance(content, list):
        block_type = "input_text" if any(b.get("type") == "input_text" for b in content if isinstance(b, dict)) else "text"
        content.append({"type": block_type, "text": "\n\n" + text})
        return True
    return False


def append_post_history(request: dict, shape: str, text: str) -> bool:
    if not text.strip():
        return False
    entries = request.get("input") if shape == "codex" else request.get("messages")
    if not isinstance(entries, list):
        return False
    for i in range(len(entries) - 1, -1, -1):
        item = entries[i]
        if isinstance(item, dict) and item.get("role") == "user":
            candidate = dict(item)
            if _suffix_user_content(candidate, text):
                entries[i] = candidate
                return True
            return False
    # No user turn at all (tool-loop tail) — append one rather than let the slot vanish.
    if shape == "codex":
        entries.append({"role": "user", "content": [{"type": "input_text", "text": text}]})
    else:
        entries.append({"role": "user", "content": text})
    return True


# ── sampling knobs ────────────────────────────────────────────────────────────

def sampling_gate(model: str | None, base_url: str | None, provider: str | None) -> tuple[bool, str]:
    """Honest gate: can this model/route accept non-default temperature/top_p at all?"""
    try:
        from agent.auxiliary_client import OMIT_TEMPERATURE, _fixed_temperature_for_model
        fixed = _fixed_temperature_for_model(model, base_url, provider)
        if fixed is OMIT_TEMPERATURE:
            return False, "model/route strips sampling upstream (Hermes omits it)"
    except Exception:  # noqa: BLE001 — unknown family: send and let the provider judge
        pass
    try:
        from agent.anthropic_adapter import _forbids_sampling_params
        if _forbids_sampling_params(model):
            return False, "Claude 4.7+ rejects non-default temperature/top_p"
    except Exception:  # noqa: BLE001
        pass
    return True, "sent"


def _set_first_present(request: dict, keys: tuple[str, ...], new_key: str, value: Any) -> str:
    for key in keys:
        if key in request:
            request[key] = value
            return key
    request[new_key] = value
    return new_key


def apply_sampling(request: dict, cfg: dict, shape: str, model: str | None,
                   base_url: str | None, provider: str | None) -> dict:
    report: dict[str, Any] = {}
    allowed, reason = sampling_gate(model, base_url, provider)

    temp = cfg.get("temperature")
    top_p = cfg.get("top_p")
    if temp is None and top_p is None:
        report["temperature"] = {"requested": None, "applied": False, "reason": "not set"}
        report["top_p"] = {"requested": None, "applied": False, "reason": "not set"}
    elif not allowed:
        for key, value in (("temperature", temp), ("top_p", top_p)):
            report[key] = {"requested": value, "applied": False, "reason": reason}
    else:
        if temp is not None:
            used = _set_first_present(request, ("temperature",), "temperature", float(temp))
            report["temperature"] = {"requested": temp, "applied": True, "key": used, "reason": reason}
        else:
            report["temperature"] = {"requested": None, "applied": False, "reason": "not set"}
        if top_p is not None:
            used = _set_first_present(request, ("top_p", "topP"), "top_p", float(top_p))
            report["top_p"] = {"requested": top_p, "applied": True, "key": used, "reason": reason}
        else:
            report["top_p"] = {"requested": None, "applied": False, "reason": "not set"}

    max_out = int(cfg.get("max_output_tokens") or 0)
    if max_out > 0:
        used = _set_first_present(
            request,
            ("max_tokens", "max_output_tokens", "maxOutputTokens"),
            "max_output_tokens" if shape == "codex" else "max_tokens",
            max_out,
        )
        report["max_output_tokens"] = {"requested": max_out, "applied": True, "key": used, "reason": "sent"}
    else:
        report["max_output_tokens"] = {"requested": None, "applied": False, "reason": "not set"}
    return report


# ── entry point ───────────────────────────────────────────────────────────────

def apply(request: dict, cfg: dict, context: dict) -> tuple[dict, dict]:
    """Return (possibly modified request, report). Never raises; never mutates the caller's dict."""
    shape = detect_shape(request)
    report: dict[str, Any] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "shape": shape,
        "model": context.get("model"),
        "provider": context.get("provider"),
        "api_mode": context.get("api_mode"),
        "platform": context.get("platform"),
        "slots": {},
        "sampling": {},
    }
    if shape == "unknown":
        report["slots"] = {"skipped": "unrecognized request shape"}
        return request, report

    out = {**request}
    if "messages" in request:
        out["messages"] = [dict(m) if isinstance(m, dict) else m for m in request["messages"]]
    if "input" in request and isinstance(request["input"], list):
        out["input"] = [dict(m) if isinstance(m, dict) else m for m in request["input"]]
    if isinstance(request.get("system"), list):
        out["system"] = [dict(b) if isinstance(b, dict) else b for b in request["system"]]

    system_append = str(cfg.get("system_append") or "")
    pre_history = str(cfg.get("pre_history") or "")
    post_history = str(cfg.get("post_history") or "")

    report["system_append_chars"] = len(system_append.strip())
    report["pre_history_chars"] = len(pre_history.strip())
    report["post_history_chars"] = len(post_history.strip())

    system_text = system_append.strip()
    if pre_history.strip():
        system_text = (system_text + "\n\n" if system_text else "") + pre_history.strip()
    if system_text:
        report["slots"]["system"] = append_system(out, shape, system_text)
    if post_history.strip():
        report["slots"]["post_history"] = append_post_history(out, shape, post_history.strip())

    report["sampling"] = apply_sampling(
        out, cfg, shape, context.get("model"), context.get("base_url"), context.get("provider"))
    return out, report


def assembled_system_preview(request: dict, shape: str) -> str:
    """Read-only view of the system text as it will go on the wire (for the panel)."""
    try:
        if shape == "anthropic":
            system = request.get("system")
            if isinstance(system, str):
                return system[:MAX_REPORT_CHARS]
            if isinstance(system, list):
                return "\n".join(b.get("text", "") for b in system if isinstance(b, dict))[:MAX_REPORT_CHARS]
            return ""
        if shape == "codex":
            return str(request.get("instructions") or "")[:MAX_REPORT_CHARS]
        messages = request.get("messages") or []
        for m in messages:
            if isinstance(m, dict) and m.get("role") == "system" and isinstance(m.get("content"), str):
                return m["content"][:MAX_REPORT_CHARS]
        return ""
    except Exception:  # noqa: BLE001
        return ""