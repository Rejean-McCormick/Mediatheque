"""Render-only compatibility for new and legacy Streamlit width APIs."""
from __future__ import annotations

import inspect
import json
from typing import get_type_hints


def full_width(fn):
    """Choose the supported full-width keyword without mutating Streamlit."""
    try:
        signature = inspect.signature(fn)
    except (ValueError, TypeError):
        return {"use_container_width": True}
    parameters = signature.parameters
    width = parameters.get("width")
    if width is not None:
        if isinstance(width.default, str) and width.default in ("stretch", "content"):
            return {"width": "stretch"}
        annotation = width.annotation
        if "stretch" in str(annotation):
            return {"width": "stretch"}
        if isinstance(annotation, str):
            try:
                if "stretch" in str(get_type_hints(fn).get("width")):
                    return {"width": "stretch"}
            except Exception:
                pass
        # New APIs may have removed the old argument entirely.
        if "use_container_width" not in parameters:
            if width.default in ("stretch", "content"):
                return {"width": "stretch"}
            return {}
    if "use_container_width" in parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        return {"use_container_width": True}
    return {}


def metadata_rows(fields):
    """Only the displayed values are stringified; the database stays typed."""
    rows = []
    for name, value in fields.items():
        if value is None:
            displayed = "—"
        elif isinstance(value, (dict, list, tuple)):
            displayed = json.dumps(value, ensure_ascii=False, default=str)
        else:
            displayed = str(value)
        rows.append({"champ": str(name), "valeur": displayed})
    return rows
