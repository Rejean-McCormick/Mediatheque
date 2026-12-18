"""Médiathèque kOA • entrypoint and navigation for existing native pages."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import streamlit as st

from koa_mediatheque.ui.width_compat import full_width
from koa_mediatheque.ui.layout import configure_page, render_sidebar_settings, render_operation_result
from koa_mediatheque.ui.reference_ui import summary_counts
from koa_mediatheque.ui.catalog_explore import instance_profile
from koa_mediatheque.workspace import get_workspace_paths

GROUPS = {
    "Bibliothèque": [
        ("01_Library_Table.py", "Catalogue", "Library_Table"),
        ("02_File_Preview.py", "Aperçu autonome", "File_Preview"),
    ],
    "Connaissances": [
        ("07_Sources.py", "Sources", "Sources"),
        ("08_Local_Content.py", "Contenu local", "Local_Content"),
        ("09_Textometrie.py", "Textométrie", "Textometrie"),
        ("07_Kristal_Sources.py", "Sources Kristal", "Kristal_Sources"),
    ],
    "Imports et exports": [
        ("03_ChatGPT_Intake.py", "Import ChatGPT", "ChatGPT_Intake"),
        ("04_XLSX_Export_Import.py", "Import / export XLSX", "XLSX_Export_Import"),
    ],
    "Administration": [
        ("00_Dashboard.py", "Tableau de bord", "Dashboard"),
        ("05_Settings.py", "Paramètres", "Settings"),
        ("06_Logs.py", "Journaux", "Logs"),
    ],
}


def render_home(pages=None):
    settings = render_sidebar_settings()
    root = get_workspace_paths().content_root
    st.title("Médiathèque kOA")
    profile = instance_profile(root)
    st.caption(profile["name"] + " · " + profile["visibility"])
    if profile["manifest_error"]:
        st.warning("Manifeste illisible ; les outils natifs restent accessibles.")
    db_path = settings["db_path"]
    try:
        stats = summary_counts(db_path)
    except (OSError, sqlite3.Error, ValueError) as exc:
        stats = None
        st.warning("Le catalogue ne peut pas être lu. Vérifier la base active dans Paramètres.")
        with st.expander("Diagnostic"):
            st.code(str(exc), language=None)

    def link(filename, label):
        st.page_link(pages[filename] if pages else "pages/" + filename, label=label, **full_width(st.page_link))

    # An entry point for the dominant task, not a duplicate administration dashboard.
    with st.container(border=True):
        st.subheader("Catalogue")
        if stats is not None:
            st.caption(
                f"{stats['records']} fiches · {stats['references']} références web · "
                f"{stats['review']} revues requises"
            )
        c1, c2 = st.columns([2,1])
        with c1:
            link("01_Library_Table.py", "Explorer le catalogue")
        with c2:
            link("02_File_Preview.py", "Aperçu autonome")

    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.subheader("Sources et connaissances")
            if stats is not None and stats["sources"] is not None:
                st.caption(f"{stats['sources']} sources enregistrées")
            link("07_Sources.py", "Sources")
            link("08_Local_Content.py", "Contenu local")
            if profile["textometry"]:
                link("09_Textometrie.py", "Textométrie")
            link("07_Kristal_Sources.py", "Sources Kristal")
    with right:
        with st.container(border=True):
            st.subheader("Imports et exports")
            link("03_ChatGPT_Intake.py", "Importer depuis ChatGPT")
            link("04_XLSX_Export_Import.py", "Importer ou exporter XLSX")
    with st.expander("Administration et diagnostic"):
        link("00_Dashboard.py", "Tableau de bord détaillé")
        link("05_Settings.py", "Paramètres")
        link("06_Logs.py", "Journaux")
        if not profile["textometry"]:
            link("09_Textometrie.py", "Textométrie (non configurée)")
        st.caption("Base active")
        st.code(db_path, language=None)
    render_operation_result(st.session_state.get("koa_last_operation_result"))


def main():
    modern = hasattr(st, "navigation") and hasattr(st, "Page")
    st.session_state["_koa_ui_router"] = modern
    configure_page(root=True)
    if not modern:
        render_home()
        return
    pages = {}
    groups = {}
    profile = instance_profile(get_workspace_paths().content_root)
    effective_groups = {group:list(items) for group,items in GROUPS.items()}
    if not profile["textometry"]:
        first = next(item for item in effective_groups["Connaissances"] if item[0]=="09_Textometrie.py")
        effective_groups["Connaissances"].remove(first)
        effective_groups["Administration"].append((first[0], "Textométrie (non configurée)", first[2]))
    for group, items in effective_groups.items():
        groups[group] = []
        for filename, title, route in items:
            page = st.Page("pages/" + filename, title=title, url_path=route)
            pages[filename] = page
            groups[group].append(page)
    groups["Bibliothèque"].insert(0, st.Page(lambda: render_home(pages), title="Accueil", default=True))
    st.navigation(groups).run()


if __name__ == "__main__":
    main()
