"""Presentation helpers only: never fetch URLs or mutate the catalog."""
from __future__ import annotations
from koa_mediatheque.ui.width_compat import full_width

import json
import sqlite3
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit


def safe_url(value):
    if not isinstance(value, str) or not value or value != value.strip():
        return None
    if any(c.isspace() or unicodedata.category(c).startswith("C") for c in value) or "\\" in value:
        return None
    try:
        p = urlsplit(value)
        if p.scheme.lower() not in ("http", "https") or not p.hostname or p.username is not None or p.password is not None:
            return None
        _ = p.port
    except ValueError:
        return None
    return value


def external_row(row):
    return str(row.get("media_type") or "") == "external_reference" or bool(
        safe_url(row.get("original_path")) and not row.get("storage_path")
    )


def reference_url(row):
    if not external_row(row):
        return None
    return safe_url(row.get("original_path")) or safe_url(row.get("storage_path"))


def collection_names(value):
    try:
        items = json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError):
        return []
    if not isinstance(items, list):
        return []
    return [item.strip() for item in items if isinstance(item, str) and item.strip()]


def fold(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value or "").casefold())
                   if not unicodedata.combining(c))


def search_rows(df, query, columns):
    words = fold(query).split()
    if not words or df.empty:
        return df
    present = [name for name in columns if name in df.columns]
    if not present:
        return df.iloc[0:0]
    text = df[present].fillna("").astype(str).agg(" ".join, axis=1).map(fold)
    return df[text.map(lambda value: all(w in value for w in words))]


def summary_counts(db_path):
    # SQLite read-only connection; no schema installation or other side effects.
    from contextlib import closing
    uri = Path(db_path).expanduser().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        count, refs, review = db.execute(
            """SELECT COUNT(*),
               COALESCE(SUM(CASE WHEN media_type='external_reference' THEN 1 ELSE 0 END),0),
               COALESCE(SUM(CASE WHEN human_review_required=1 THEN 1 ELSE 0 END),0)
               FROM library_rows"""
        ).fetchone()
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        sources = db.execute("SELECT COUNT(*) FROM source_registry").fetchone()[0] if "source_registry" in tables else None
    return {"records": count, "references": refs, "review": review, "sources": sources}


def render_reference_panel(row=None, *, url=None):
    import streamlit as st
    row = row or {}
    url = safe_url(url) if url is not None else reference_url(row)
    from koa_mediatheque.ui.brand import plain_markdown
    from urllib.parse import urlsplit
    if url:
        st.caption("Référence web · " + plain_markdown(urlsplit(url).hostname or ""))
        st.link_button("Ouvrir la référence", url, **full_width(st.link_button))
        with st.expander("Adresse déclarée"):
            st.code(url, language=None)
    else:
        st.warning("Aucune adresse HTTP(S) utilisable dans cette fiche. Voir les champs d’origine.")
    st.caption("Lien déclaré : ni téléchargement, ni disponibilité, ni droit de diffusion attestés.")
    if row.get("review_reason"):
        st.markdown(plain_markdown(row["review_reason"]))
