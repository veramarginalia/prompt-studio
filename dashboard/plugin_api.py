"""Prompt Studio backend routes — mounted at /api/plugins/prompt-studio/.

Loaded by the host via spec_from_file_location (no package), so sibling modules
load by path. Read/write the per-profile settings.json under plugin-data.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException

_log = logging.getLogger(__name__)
router = APIRouter()

_SETTINGS_MODULE = "prompt_studio_settings"
_CORE_MODULE = "prompt_studio_core"
_LOAD_LOCK = threading.Lock()


def _sibling(name: str, filename: str):
    mod = sys.modules.get(name)
    if mod is not None:
        return mod
    with _LOAD_LOCK:
        mod = sys.modules.get(name)
        if mod is not None:
            return mod
        path = Path(__file__).resolve().parent.parent / filename
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:  # pragma: no cover
            raise ImportError(f"cannot load prompt-studio module from {path}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except Exception:
            sys.modules.pop(name, None)
            raise
        return mod


def _settings():
    return _sibling(_SETTINGS_MODULE, "settings.py")


def _core():
    return _sibling(_CORE_MODULE, "core.py")


@router.get("/profiles")
async def profiles():
    s = _settings()
    names = ["default"]
    root = s._profiles_root()
    if root:
        names += sorted(p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))
    return {"profiles": names}


@router.get("/settings")
async def get_settings(profile: str = ""):
    s = _settings()
    try:
        path = s.settings_path(profile)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"profile": profile or "default", "path": str(path), "settings": s.load(profile)}


@router.post("/settings")
async def put_settings(body: dict, profile: str = ""):
    s = _settings()
    try:
        saved = s.save(profile, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"profile": profile or "default", "settings": saved}


@router.post("/probe")
async def probe(body: dict):
    """Honest sampling gate: will this model/route actually accept the knobs?"""
    allowed, reason = _core().sampling_gate(
        body.get("model"), body.get("base_url"), body.get("provider"))
    return {"allowed": allowed, "reason": reason}


@router.get("/last-request")
async def last_request(profile: str = "", limit: int = 6000):
    s = _settings()
    path = s.last_request_path(profile)
    if not path.is_file():
        return {"found": False, "hint": "set debug_dump=true in settings to capture one"}
    try:
        import json
        report = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"unreadable report: {exc}")
    preview = report.get("assembled_preview") or ""
    if len(preview) > limit:
        report["assembled_preview"] = preview[:limit] + f"\n… [{len(preview) - limit} more chars]"
    return {"found": True, "report": report}