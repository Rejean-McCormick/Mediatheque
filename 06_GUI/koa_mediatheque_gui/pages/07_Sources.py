from __future__ import annotations

import sys
from contextlib import closing
from pathlib import Path

import pandas as pd
import streamlit as st

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from koa_mediatheque.ui.width_compat import full_width
from koa_mediatheque.db import get_db_connection
from koa_mediatheque.services.source_catalog_service import (
    get_source_stats,
    list_source_snapshots,
    list_sources,
)
from koa_mediatheque.ui.layout import configure_page, render_sidebar_settings
from koa_mediatheque.ui.reference_ui import safe_url
from koa_mediatheque.ui.catalog_explore import read_connection, source_detail
from koa_mediatheque.ui.catalog_views import FOCUS, JUMP, WIDGET

PAGE_TITLE = "Sources"
PAGE_ICON = "🔗"


def _db_path(settings: dict) -> Path | None:
    raw = settings.get("db_path") or settings.get("koa_db_path") or st.session_state.get("koa_db_path")
    return Path(str(raw)).expanduser() if raw else None


def render_page() -> None:
    configure_page()
    settings = render_sidebar_settings()
    st.title("Sources")
    st.caption("Sources déclarées, acquisitions et représentations conservées.")
    with st.expander("Rôles et provenance"):
        st.caption("Autorité Médiathèque : Source → Snapshot → Représentation. Kristal, EncyK et les autres systèmes restent des consommateurs/bindings.")

    db_path = _db_path(settings if isinstance(settings, dict) else {})
    if db_path is None or not db_path.exists():
        st.warning("Configure une base Médiathèque kOA existante dans la barre latérale.")
        return

    with closing(get_db_connection(db_path)) as connection, connection:
        stats = get_source_stats(connection)
        st.caption(f'{stats["sources"]} sources · {stats["consumers"]} consommateurs · {stats["snapshots"]} snapshots · {stats["physical_files"]} fichiers physiques')

        inventory = list_sources(connection, limit=5000)
        if not inventory:
            st.info("Aucune source n'est encore enregistrée dans le catalogue commun.")
            st.code(
                "python 05_TOOLS/KoaKristalSources.py import-all --db <db> "
                "--storage-root <02_STORAGE> --root <racine-des-Kristals>",
                language="text",
            )
            return

        systems = sorted({str(row["consumer_system"]) for row in inventory})
        instances = sorted({str(row["consumer_instance"]) for row in inventory})
        statuses = sorted({str(row["status"]) for row in inventory})
        search_col, col_a, col_b, col_c = st.columns([3,1.5,1.5,1.2])
        search = search_col.text_input("Rechercher une source", placeholder="Titre, éditeur, URL, identifiant…")
        selected_system = col_a.selectbox("Système", ["Tous", *systems])
        selected_instance = col_b.selectbox("Consommateur", ["Tous", *instances])
        selected_status = col_c.selectbox("Statut", ["Tous", *statuses])


        rows = list_sources(
            connection,
            consumer_system=None if selected_system == "Tous" else selected_system,
            consumer_instance=None if selected_instance == "Tous" else selected_instance,
            status=None if selected_status == "Tous" else selected_status,
            search=search or None,
            limit=5000,
        )
        df = pd.DataFrame(rows)
        visible = [
            "title",
            "canonical_url",
            "status",
            "consumer_system",
            "consumer_instance",
            "publisher",
            "source_kind",
            "external_source_id",
            "snapshot_count",
            "available_snapshot_count",
            "representation_count",
            "source_uuid",
        ]
        if "canonical_url" in df:
            df["canonical_url"] = df["canonical_url"].map(safe_url)
        st.caption(f"{len(rows)} liaison(s) affichée(s) · limite native de 5 000 liaisons par lecture.")
        if len(inventory) >= 5000:
            st.warning("Inventaire des filtres limité aux 5 000 premières liaisons.")
        st.dataframe(
            df[[c for c in visible if c in df.columns]],
            column_config={
                "title": st.column_config.TextColumn("Titre", width="large"),
                "canonical_url": st.column_config.LinkColumn("Adresse déclarée", display_text="Ouvrir"),
                "consumer_system": "Système", "consumer_instance": "Instance",
                "external_source_id": "Identifiant externe", "publisher": "Éditeur",
                "source_kind": "Type", "status": "Statut", "snapshot_count": "Acquisitions",
                "available_snapshot_count": "Acquisitions disponibles", "representation_count": "Représentations",
                "source_uuid": "UUID",
            },
            **full_width(st.dataframe),
            hide_index=True,
            height=min(460, max(75, 38 + 35*len(df))),
        )

        if rows:
            options = {
                f"{row['consumer_system']}:{row['consumer_instance']} · {row['title']} · "
                f"{row['external_source_id']}": row
                for row in rows
            }
            selected = st.selectbox("Détail d'une source", list(options))
            details = options[selected]
            source_uuid = details["source_uuid"]
            st.subheader(str(details["title"]))
            url = safe_url(details.get("canonical_url"))
            if url:
                st.link_button("Ouvrir l’adresse de la source", url)
                st.code(url, language=None)
            st.caption("Adresse déclarée ; disponibilité et droits non déduits de la présence d’un lien.")
            with read_connection(db_path) as readonly:
                full = source_detail(readonly, source_uuid)
            if full:
                linked = full["linked_rows"]
                targets = {r["version_uuid"]:r["title"] for r in [*linked[:1000],*full["representations"]]}
                if targets:
                    v = st.selectbox("Fiches et représentations liées", list(targets), format_func=lambda k: str(targets[k])+" · "+k)
                    if st.button("Ouvrir dans le catalogue"):
                        st.session_state["koa_catalog_db"] = str(db_path.resolve())
                        st.session_state[FOCUS] = v
                        st.session_state[JUMP] = v
                        st.session_state.pop(WIDGET, None)
                        st.switch_page("pages/01_Library_Table.py")
                else:
                    st.caption("Aucune fiche reliée dans le catalogue local.")
                if len(linked)>1000:
                    st.caption("Références directes limitées à 1 000 fiches.")
            snapshots = list_source_snapshots(connection, source_uuid)
            st.markdown("#### Snapshots")
            if snapshots:
                snap_df = pd.DataFrame(snapshots)
                snap_cols = [
                    "snapshot_id",
                    "retrieved_at",
                    "status",
                    "http_status",
                    "acquisition_method",
                    "representation_count",
                    "final_url",
                    "error",
                ]
                st.dataframe(
                    snap_df[[c for c in snap_cols if c in snap_df.columns]],
                    **full_width(st.dataframe),
                    hide_index=True,
                )
            else:
                st.caption("Source déclarée, pas encore téléchargée.")


if __name__ == "__main__":
    render_page()
