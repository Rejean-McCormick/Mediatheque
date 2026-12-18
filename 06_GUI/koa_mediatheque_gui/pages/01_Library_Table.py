from __future__ import annotations

import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st


APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


from koa_mediatheque.ui.width_compat import full_width, metadata_rows
from koa_mediatheque.ui.brand import plain_markdown
from koa_mediatheque.db import get_db_connection
from koa_mediatheque.models import OperationResult
from koa_mediatheque.repositories.library_rows_repository import (
    get_library_row_by_version_uuid,
    list_library_rows,
    soft_delete_library_row,
    update_library_row_by_version_uuid,
)
from koa_mediatheque.ui.file_preview import render_file_actions, render_file_preview
from koa_mediatheque.ui.layout import (
    configure_page,
    render_operation_result,
    render_sidebar_settings,
)
from koa_mediatheque.ui.row_editor import render_row_editor
from koa_mediatheque.ui.table_filters import apply_dataframe_filters, render_library_filters
from koa_mediatheque.ui.widgets import render_result_messages
from koa_mediatheque.ui.catalog_explore import read_connection, object_detail, public_readiness
from koa_mediatheque.ui.catalog_views import (
    FOCUS, WIDGET, JUMP, table_view, card_view, graph_view,
    relations_panel, versions_panel, readiness_panel, export_panel,
)


PAGE_TITLE = "Library Table"

SS_SELECTED_VERSION_UUID = "koa_selected_version_uuid"
SS_SELECTED_MEDIA_UUID = "koa_selected_media_uuid"
SS_SELECTED_FILE_PATH = "koa_selected_file_path"
SS_CURRENT_FILTERS = "koa_current_filters"
SS_LAST_OPERATION_RESULT = "koa_last_operation_result"


DEFAULT_VISIBLE_COLUMNS = [
    "title",
    "filename",
    "media_type",
    "status",
    "uckk_relevance",
    "target_system",
    "public_state",
    "visibility",
    "rights_status",
    "human_review_required",
    "canonical_validation_state",
    "updated_at",
    "version_uuid",
]


PROTECTED_DISPLAY_COLUMNS = [
    "id",
    "media_uuid",
    "version_uuid",
    "sha256",
    "filesize",
    "mimetype",
    "original_path",
    "storage_path",
    "created_at",
    "updated_at",
]


def _safe_get_settings() -> dict[str, Any]:
    settings = render_sidebar_settings()
    if not isinstance(settings, dict):
        return {}
    return settings


def _get_db_path(settings: dict[str, Any]) -> Path | None:
    db_path = (
        settings.get("db_path")
        or settings.get("koa_db_path")
        or st.session_state.get("koa_db_path")
    )

    if not db_path:
        return None

    return Path(str(db_path)).expanduser()


def _load_rows(db_path: Path) -> tuple[list[dict[str, Any]], OperationResult | None]:
    if not db_path.exists():
        return [], OperationResult(
            success=False,
            operation="LibraryTable",
            result="db_not_found",
            path=str(db_path),
            warnings=[],
            errors=[
                {
                    "code": "ERR_DB_NOT_FOUND",
                    "severity": "error",
                    "message": f"Base SQLite introuvable : {db_path}",
                    "field": None,
                    "row_number": None,
                    "details": {},
                }
            ],
        )

    try:
        with read_connection(db_path) as connection:
            rows = list_library_rows(connection, {"limit": 10000})
        return rows, None
    except Exception as exc:
        return [], OperationResult(
            success=False,
            operation="LibraryTable",
            result="load_failed",
            path=str(db_path),
            warnings=[],
            errors=[
                {
                    "code": "ERR_LIBRARY_TABLE_LOAD",
                    "severity": "error",
                    "message": str(exc),
                    "field": None,
                    "row_number": None,
                    "details": {},
                }
            ],
        )


def _to_dataframe(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)

    if "updated_at" in df.columns:
        df = df.sort_values("updated_at", ascending=False, na_position="last")

    return df.reset_index(drop=True)


def _filter_catalog(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    filters = render_library_filters(df)
    st.session_state[SS_CURRENT_FILTERS] = filters
    return apply_dataframe_filters(df, filters)


def _build_row_label(row: dict[str, Any]) -> str:
    title = str(row.get("title") or "(sans titre)")
    filename = str(row.get("filename") or "")
    version_uuid = str(row.get("version_uuid") or "")[:8]

    if filename and filename != "external-reference":
        return f"{title} — {filename} — {version_uuid}"
    from koa_mediatheque.ui.reference_ui import reference_url
    url = reference_url(row)
    if url:
        from urllib.parse import urlsplit
        return f"{title} — {urlsplit(url).hostname} — {version_uuid}"

    return f"{title} — {version_uuid}"


def _select_row(db_path, filtered_df):
    # Preserve a UUID focus independently from presentation mode and active filters.
    records = {str(r["version_uuid"]):r for r in filtered_df.to_dict("records") if r.get("version_uuid")}
    active = st.session_state.pop(JUMP, None) or st.session_state.get(FOCUS)
    with read_connection(db_path) as db:
        pinned = get_library_row_by_version_uuid(db,str(active)) if active else None
    if pinned and str(pinned["version_uuid"]) not in records:
        records = {str(pinned["version_uuid"]):pinned, **records}
        st.caption("Fiche active hors du résultat filtré ; les filtres restent inchangés.")
    if not records:
        st.session_state[FOCUS] = None
        return None
    ids=list(records)
    if active not in ids:
        active=ids[0]
    if st.session_state.get(WIDGET) != active:
        st.session_state[WIDGET]=active
    def changed():
        st.session_state[FOCUS]=st.session_state[WIDGET]
    vid=st.selectbox("Fiche active",ids,format_func=lambda x:_build_row_label(records[x]),key=WIDGET,on_change=changed)
    st.session_state[FOCUS]=vid
    with read_connection(db_path) as db:
        row=get_library_row_by_version_uuid(db,vid)
    if not row:
        st.warning("Fiche absente de la base active.")
        return None
    st.session_state[SS_SELECTED_MEDIA_UUID]=row.get("media_uuid")
    st.session_state[SS_SELECTED_FILE_PATH]=row.get("storage_path") or row.get("original_path")
    return row


def _render_selected_summary(row: dict[str, Any]) -> None:
    from koa_mediatheque.ui.reference_ui import collection_names, external_row, render_reference_panel
    description = row.get("description") or row.get("summary")
    if description:
        st.markdown(plain_markdown(description))
    collections = collection_names(row.get("collections_json"))
    if collections:
        st.caption("Collections : " + plain_markdown(" · ".join(collections)))
    if external_row(row):
        render_reference_panel(row)

    metadata_columns = [
        "media_type",
        "status",
        "library_scope",
        "uckk_relevance",
        "target_system",
        "public_state",
        "visibility",
        "access_level",
        "rights_status",
        "restriction_state",
        "audience_suitability",
        "canonical_validation_state",
        "ai_validation_state",
        "human_review_required",
        "review_queue",
        "review_reason",
    ]

    summary_data = {
        column: row.get(column)
        for column in metadata_columns
        if column in row
    }

    with st.expander("Métadonnées détaillées"):
        st.dataframe(
            pd.DataFrame(metadata_rows(summary_data)),
            **full_width(st.dataframe),
            hide_index=True,
            column_config={"champ": "Champ", "valeur": "Valeur"},
        )

    with st.expander("Identifiants techniques"):
        for key in ("version_uuid","media_uuid","sha256"):
            st.caption(key)
            st.code(str(row.get(key) or "—"),language=None)


def _render_file_panel(row: dict[str, Any]) -> None:
    from koa_mediatheque.ui.reference_ui import external_row, render_reference_panel
    if external_row(row):
        render_reference_panel(row)
        return
    st.markdown("#### Fichier")

    path_value = row.get("storage_path") or row.get("original_path")

    if not path_value:
        st.caption("Aucun chemin de fichier disponible.")
        return

    path = Path(str(path_value)).expanduser()

    st.code(str(path), language=None)
    render_file_actions(path)
    render_file_preview(path)


def _render_edit_panel(db_path: Path, row: dict[str, Any]) -> None:
    st.markdown("#### Édition metadata")

    version_uuid = row.get("version_uuid")
    if not version_uuid:
        st.warning("Impossible d’éditer : `version_uuid` manquant.")
        return

    updates = render_row_editor(row)

    if not isinstance(updates, dict):
        updates = {}

    if not updates:
        st.caption("Aucune modification détectée.")
        return

    with st.expander("Modifications proposées", expanded=False):
        st.json(updates)

    if st.button("Enregistrer modifications", type="primary", **full_width(st.button)):
        try:
            with closing(get_db_connection(db_path)) as connection, connection:
                result = update_library_row_by_version_uuid(
                    connection,
                    str(version_uuid),
                    updates,
                    actor="local_user",
                )
            st.session_state[SS_LAST_OPERATION_RESULT] = result
            render_result_messages(result)

            if getattr(result, "success", False):
                st.rerun()
        except Exception as exc:
            result = OperationResult(
                success=False,
                operation="LibraryTableUpdate",
                result="update_failed",
                version_uuid=str(version_uuid),
                warnings=[],
                errors=[
                    {
                        "code": "ERR_LIBRARY_ROW_UPDATE",
                        "severity": "error",
                        "message": str(exc),
                        "field": None,
                        "row_number": None,
                        "details": {},
                    }
                ],
            )
            st.session_state[SS_LAST_OPERATION_RESULT] = result
            render_result_messages(result)


def _render_archive_panel(db_path: Path, row: dict[str, Any]) -> None:
    version_uuid = row.get("version_uuid")
    if not version_uuid:
        return

    with st.expander("Archiver / soft delete", expanded=False):
        st.warning(
            "Cette action doit seulement changer le statut local. "
            "Elle ne doit pas supprimer le fichier physique."
        )

        confirm = st.checkbox(
            "Confirmer l’archivage local de cette ligne",
            key=f"confirm_archive_{version_uuid}",
        )

        if st.button(
            "Archiver la ligne",
            disabled=not confirm,
            **full_width(st.button),
        ):
            try:
                with closing(get_db_connection(db_path)) as connection, connection:
                    result = soft_delete_library_row(
                        connection,
                        str(version_uuid),
                        actor="local_user",
                    )

                st.session_state[SS_LAST_OPERATION_RESULT] = result
                render_result_messages(result)

                if getattr(result, "success", False):
                    st.rerun()
            except Exception as exc:
                result = OperationResult(
                    success=False,
                    operation="LibraryTableArchive",
                    result="archive_failed",
                    version_uuid=str(version_uuid),
                    warnings=[],
                    errors=[
                        {
                            "code": "ERR_LIBRARY_ROW_ARCHIVE",
                            "severity": "error",
                            "message": str(exc),
                            "field": None,
                            "row_number": None,
                            "details": {},
                        }
                    ],
                )
                st.session_state[SS_LAST_OPERATION_RESULT] = result
                render_result_messages(result)


def _render_export_selection_hint(row: dict[str, Any]) -> None:
    with st.expander("Contexte export", expanded=False):
        export_fields = [
            "export_to_uckk",
            "export_to_public",
            "target_export_allowed",
            "target_system",
            "export_policy_note",
        ]

        export_data = {
            field: row.get(field)
            for field in export_fields
            if field in row
        }

        st.json(export_data)


def render_page() -> None:
    configure_page()
    st.title("Catalogue")
    settings = _safe_get_settings()
    db_path = _get_db_path(settings)
    render_operation_result(st.session_state.get(SS_LAST_OPERATION_RESULT))
    if db_path is None or not db_path.is_file():
        st.warning("Base SQLite non configurée ou introuvable.")
        return
    db_identity=str(db_path.resolve())
    if st.session_state.get("koa_catalog_db") != db_identity:
        # A focus may never silently cross to another database.
        previous=st.session_state.get("koa_catalog_db")
        if previous is not None:
            for key in (FOCUS,WIDGET,JUMP,SS_SELECTED_MEDIA_UUID,SS_SELECTED_FILE_PATH):
                st.session_state.pop(key,None)
        st.session_state["koa_catalog_db"]=db_identity
    rows, load_result = _load_rows(db_path)
    if load_result is not None:
        render_result_messages(load_result)
        return
    df=_to_dataframe(rows)
    if df.empty:
        st.info("Le catalogue de cette instance est vide.")
        return

    filtered_df=_filter_catalog(df)
    review_count=sum(str(v) in ("1","True","1.0") for v in filtered_df["human_review_required"]) if "human_review_required" in filtered_df else 0
    if len(df)>=10000:
        st.warning("Limite native de 10 000 fiches chargées. Les vues et l’export portent sur le résultat chargé, pas sur l’ensemble de la base.")
    left,right=st.columns([2,1], gap="medium")
    with left:
        st.caption(f"{len(filtered_df)} / {len(df)} fiches · {review_count} revues requises dans ces résultats")
        toolbar, options = st.columns([3,2])
        view=toolbar.radio("Présentation",["Table","Mosaïque","Relations"],horizontal=True,key="koa_catalog_view",label_visibility="collapsed")
        technical=options.checkbox("Colonnes techniques",key="koa_catalog_technical") if view=="Table" else False

    # Build the inspector selection before rendering the graph (which needs that focus).
    selected_mode=None
    detail=None
    with right:
        st.subheader("Fiche active")
        selected_row=_select_row(db_path,filtered_df)
        if selected_row:
            try:
                with read_connection(db_path) as db:
                    detail=object_detail(db,selected_row)
            except Exception as exc:
                st.warning("Relations ou versions indisponibles : "+str(exc))

    with left:
        if view=="Table":
            table_view(filtered_df,technical=technical)
        elif view=="Mosaïque":
            card_view(filtered_df, selected_row["version_uuid"] if selected_row else None)
        else:
            if detail:
                graph_view(selected_row,detail)
            else:
                st.info("Aucune fiche ou aucun registre résolu.")
        export_panel(db_path,filtered_df,settings.get("exports_root"))
        with st.expander("État de projection publique (résultats)"):
            eligible=sum(not public_readiness(row) for row in filtered_df.to_dict("records"))
            st.metric("Contrôles locaux satisfaits",eligible)
            st.caption("Lecture uniquement. Ne publie ni ne synchronise les références. La qualification du destinataire reste nécessaire.")
    with right:
        if selected_row:
            with st.container(border=True):
                st.markdown("**" + plain_markdown(selected_row.get("title") or "(sans titre)") + "**")
                fields = [selected_row.get("status"), selected_row.get("visibility")]
                status_line = " · ".join(str(x) for x in fields if x not in (None, ""))
                if str(selected_row.get("human_review_required")) in ("1","True","1.0"):
                    status_line = " · ".join(x for x in (status_line, "Revue requise") if x)
                if status_line:
                    st.caption(plain_markdown(status_line))
                selected_mode=st.radio("Consulter",["Fiche","Document","Sources et relations","Versions","Édition","Droits et export"],key="koa_catalog_inspector",horizontal=True,label_visibility="collapsed")
                if selected_mode=="Fiche":
                    _render_selected_summary(selected_row)
                elif selected_mode=="Document":
                    _render_file_panel(selected_row)
                elif selected_mode=="Sources et relations":
                    if detail:
                        relations_panel(db_path,selected_row,detail)
                    else:
                        st.warning("Relations indisponibles.")
                elif selected_mode=="Versions":
                    if detail:
                        versions_panel(selected_row,detail)
                    else:
                        st.warning("Versions indisponibles.")
                elif selected_mode=="Droits et export":
                    readiness_panel(selected_row)
                    _render_export_selection_hint(selected_row)
                elif selected_mode=="Édition":
                    st.caption("Formulaire d’édition sous le catalogue.")
        else:
            st.info("Sélectionner une fiche.")
    if selected_row and selected_mode=="Édition":
        st.divider()
        _render_edit_panel(db_path,selected_row)
        _render_archive_panel(db_path,selected_row)


if __name__ == "__main__":
    render_page()
