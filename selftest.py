"""Self-test for prompt-studio core + settings. Run bare:
    env -i PATH="$PATH" HOME=/tmp PYTHONPATH= python3 selftest.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import settings  # noqa: E402


def test_detect_shape():
    assert core.detect_shape({"messages": []}) == "chat"
    assert core.detect_shape({"system": "x", "messages": []}) == "anthropic"
    assert core.detect_shape({"instructions": "i", "input": []}) == "codex"
    assert core.detect_shape({}) == "unknown"


def test_append_system_chat():
    req = {"messages": [{"role": "system", "content": "BASE"}, {"role": "user", "content": "hi"}]}
    out = {**req, "messages": [dict(m) for m in req["messages"]]}
    changed = core.append_system(out, "chat", "EXTRA")
    assert changed
    assert out["messages"][0]["content"] == "BASE\n\nEXTRA"
    assert req["messages"][0]["content"] == "BASE"  # no mutation


def test_append_system_chat_no_system():
    req = {"messages": [{"role": "user", "content": "hi"}]}
    out = {**req, "messages": [dict(m) for m in req["messages"]]}
    assert core.append_system(out, "chat", "EXTRA")
    assert out["messages"][0]["role"] == "system"
    assert out["messages"][0]["content"] == "EXTRA"


def test_append_system_anthropic():
    req = {"system": "BASE", "messages": [{"role": "user", "content": "hi"}]}
    out = dict(req)
    assert core.append_system(out, "anthropic", "EXTRA")
    assert out["system"] == "BASE\n\nEXTRA"

    req2 = {"system": [{"type": "text", "text": "BASE"}], "messages": []}
    out2 = {**req2, "system": [dict(b) for b in req2["system"]]}
    assert core.append_system(out2, "anthropic", "EXTRA")
    assert out2["system"][1]["text"] == "EXTRA"


def test_append_system_codex():
    req = {"instructions": "BASE", "input": [{"role": "user", "content": [{"type": "input_text", "text": "hi"}]}]}
    out = dict(req)
    assert core.append_system(out, "codex", "EXTRA")
    assert out["instructions"] == "BASE\n\nEXTRA"


def test_append_post_history_chat():
    req = {"messages": [{"role": "user", "content": "hello"}]}
    out = {**req, "messages": [dict(m) for m in req["messages"]]}
    assert core.append_post_history(out, "chat", "POST")
    assert out["messages"][0]["content"] == "hello\n\nPOST"
    assert req["messages"][0]["content"] == "hello"


def test_append_post_history_list_content():
    req = {"messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]}
    out = {**req, "messages": [dict(m) for m in req["messages"]]}
    assert core.append_post_history(out, "chat", "POST")
    assert out["messages"][0]["content"][1]["text"] == "\n\nPOST"


def test_append_post_history_codex():
    req = {"input": [{"role": "user", "content": [{"type": "input_text", "text": "hi"}]}]}
    out = {**req, "input": [dict(m) for m in req["input"]]}
    assert core.append_post_history(out, "codex", "POST")
    assert out["input"][0]["content"][1]["text"] == "\n\nPOST"


def test_append_post_history_no_user():
    req = {"messages": [{"role": "assistant", "content": "a"}]}
    out = {**req, "messages": [dict(m) for m in req["messages"]]}
    assert core.append_post_history(out, "chat", "POST")
    assert out["messages"][-1]["role"] == "user"


def test_sampling_applied():
    req = {"messages": [], "max_tokens": 4096, "temperature": 0.7}
    cfg = {"temperature": 0.95, "top_p": 0.9, "max_output_tokens": 2048}
    report = core.apply_sampling(req, cfg, "chat", "glm-5.3-flash", None, "custom")
    assert report["temperature"]["applied"] is True
    assert req["temperature"] == 0.95
    assert req["top_p"] == 0.9
    assert req["max_tokens"] == 2048
    assert report["max_output_tokens"]["key"] == "max_tokens"


def test_sampling_codex_key():
    req = {"instructions": "", "input": [], "max_output_tokens": 1024}
    cfg = {"max_output_tokens": 8192, "temperature": None, "top_p": None}
    report = core.apply_sampling(req, cfg, "codex", "gpt-5-codex", None, "codex")
    assert req["max_output_tokens"] == 8192
    assert report["max_output_tokens"]["key"] == "max_output_tokens"


def test_sampling_leaves_alone():
    req = {"messages": [], "max_tokens": 4096}
    cfg = {"temperature": None, "top_p": None, "max_output_tokens": 0}
    core.apply_sampling(req, cfg, "chat", "m", None, None)
    assert req["max_tokens"] == 4096
    assert "temperature" not in req


def test_sampling_gate_anthropic_refusal():
    allowed, reason = core.sampling_gate("claude-opus-4-7", None, "anthropic")
    assert allowed is False, reason
    allowed2, _ = core.sampling_gate("glm-5.3-flash", None, "custom")
    assert allowed2 is True


def test_apply_end_to_end():
    cfg = {
        "enabled": True,
        "pre_history": "PRE",
        "system_append": "SYS",
        "post_history": "POST",
        "max_output_tokens": 2048,
        "temperature": 0.9,
        "top_p": 0.85,
    }
    req = {
        "messages": [
            {"role": "system", "content": "BASE"},
            {"role": "user", "content": "hello"},
        ],
        "max_tokens": 4096,
    }
    out, report = core.apply(req, cfg, {"model": "glm-5.3-flash", "provider": "custom"})
    sys_text = out["messages"][0]["content"]
    assert "BASE" in sys_text and "SYS" in sys_text and "PRE" in sys_text
    assert out["messages"][1]["content"].endswith("POST")
    assert out["max_tokens"] == 2048
    assert out["temperature"] == 0.9
    assert report["shape"] == "chat"
    assert report["sampling"]["temperature"]["applied"] is True
    assert req["messages"][0]["content"] == "BASE"  # original untouched


def test_settings_roundtrip():
    os.environ["HERMES_HOME"] = tempfile.mkdtemp()
    import importlib
    importlib.reload(settings)
    saved = settings.save("", {"pre_history": "hi", "temperature": 0.7, "max_output_tokens": 1024})
    assert saved["pre_history"] == "hi"
    assert saved["temperature"] == 0.7
    loaded = settings.load("")
    assert loaded["pre_history"] == "hi"
    assert loaded["max_output_tokens"] == 1024


def test_settings_validate():
    try:
        settings.validate({"pre_history": 42})
        assert False, "should have raised"
    except ValueError:
        pass
    out = settings.validate({"temperature": 99, "top_p": -1})
    assert out["temperature"] == 2.0
    assert out["top_p"] == 0.0


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"  FAIL {name}: {exc}")
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"  ERROR {name}: {type(exc).__name__}: {exc}")
    print(f"\n{'ALL GREEN' if failures == 0 else f'{failures} FAILURE(S)'}")
    sys.exit(1 if failures else 0)