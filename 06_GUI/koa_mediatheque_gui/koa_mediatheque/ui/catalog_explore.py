"""Read projections of existing local documentary objects; no new authorities."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3
import tomllib
from uuid import UUID

from koa_mediatheque.repositories.library_rows_repository import (
    get_library_row_by_version_uuid, get_library_rows_by_media_uuid, list_library_rows,
)
from koa_mediatheque.ui.reference_ui import collection_names, safe_url
from koa_mediatheque.validation.blocking_rules import is_public_export_safe


@contextmanager
def read_connection(db_path):
    db = sqlite3.connect(Path(db_path).expanduser().resolve().as_uri()+"?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA query_only=ON")
        yield db
    finally:
        db.close()


def table_names(db):
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _dicts(db, sql, params=()):
    return [dict(r) for r in db.execute(sql, params)]


def _uuid(value):
    try:
        return str(UUID(value)) == value.lower()
    except (TypeError, ValueError, AttributeError):
        return False


def relation_values(row):
    raw = row.get("relations_json")
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return [str(raw)] if raw else []
    if not isinstance(value, list):
        return [json.dumps(value, ensure_ascii=False)] if value is not None else []
    return list(dict.fromkeys(x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,sort_keys=True) for x in value))


def source_detail(db, source_uuid):
    t = table_names(db)
    if "source_registry" not in t:
        return None
    rows = _dicts(db, "SELECT * FROM source_registry WHERE source_uuid=?", (source_uuid,))
    if not rows:
        return None
    source = rows[0]
    source["bindings"] = _dicts(db, "SELECT consumer_system,consumer_instance,external_source_id,role,evidence_class,authority_class,category,declared_in_current_consumer FROM source_bindings WHERE source_uuid=? ORDER BY consumer_system,consumer_instance,external_source_id", (source_uuid,)) if "source_bindings" in t else []
    source["snapshots"] = _dicts(db, "SELECT snapshot_uuid,snapshot_id,retrieved_at,status,http_status,acquisition_method,final_url,error FROM source_snapshots WHERE source_uuid=? ORDER BY retrieved_at DESC,snapshot_id",(source_uuid,)) if "source_snapshots" in t else []
    source["representations"] = _dicts(db, """SELECT r.representation_uuid,r.snapshot_uuid,r.version_uuid,r.representation_kind,
        r.declared_sha256,r.declared_size_bytes,l.title,l.status,l.media_uuid
        FROM source_representations r JOIN source_snapshots s ON s.snapshot_uuid=r.snapshot_uuid
        JOIN library_rows l ON l.version_uuid=r.version_uuid WHERE s.source_uuid=?
        ORDER BY r.snapshot_uuid,r.representation_kind,r.version_uuid""",(source_uuid,)) if {"source_representations","source_snapshots"} <= t else []
    # Explicit reference bindings on catalogue rows; never equate an URL with a snapshot.
    source["linked_rows"] = _dicts(db, """SELECT DISTINCT l.version_uuid,l.media_uuid,l.title,l.status
        FROM library_rows l, json_each(CASE WHEN json_valid(l.relations_json)
           THEN CASE WHEN json_type(l.relations_json)='array' THEN l.relations_json ELSE '[]' END ELSE '[]' END) j
        WHERE j.type='text' AND j.value=? ORDER BY l.title,l.version_uuid LIMIT 1001""",
        ("source:"+source_uuid,))
    return source


def object_detail(db, row):
    t = table_names(db)
    vid = str(row["version_uuid"])
    versions = get_library_rows_by_media_uuid(db,str(row["media_uuid"])) if row.get("media_uuid") else []
    relations, source_ids = [], []
    for raw in relation_values(row):
        if raw.startswith("source:") and _uuid(raw[7:]):
            target = raw[7:]
            found = _dicts(db,"SELECT title FROM source_registry WHERE source_uuid=?",(target,)) if "source_registry" in t else []
            if found and target not in source_ids:
                source_ids.append(target)
            relations.append({"kind":"Source déclarée","ref":raw,"label":found[0]["title"] if found else target,"resolved":bool(found),"source_uuid":target if found else None})
        elif raw.startswith("koa-media://version/") and _uuid(raw[len("koa-media://version/"):]):
            target=raw[len("koa-media://version/"):]
            found=get_library_row_by_version_uuid(db,target)
            relations.append({"kind":"Version média","ref":raw,"label":found["title"] if found else target,"resolved":bool(found),"version_uuid":target if found else None})
        elif raw.startswith("kristal:"):
            bits=raw.split(":",2)
            target=bits[2] if len(bits)==3 else ""
            found=_dicts(db,"SELECT title,kristal_id,kristal_uuid,lifecycle_status FROM kristal_artifacts WHERE kristal_id=? OR canonical_locator=?",(target,target)) if target and "kristal_artifacts" in t else []
            label=found[0]["title"] if len(found)==1 else target or raw
            relations.append({"kind":"Référence Kristal","ref":raw,"label":label,"resolved":len(found)==1,"kristal":found[0] if len(found)==1 else None})
        else:
            relations.append({"kind":"Relation conservée","ref":raw,"label":raw,"resolved":False})
    if {"source_representations","source_snapshots","source_registry"} <= t:
        rows=_dicts(db,"""SELECT DISTINCT s.source_uuid,q.title FROM source_representations r
                           JOIN source_snapshots s ON s.snapshot_uuid=r.snapshot_uuid
                           JOIN source_registry q ON q.source_uuid=s.source_uuid
                           WHERE r.version_uuid=? ORDER BY s.source_uuid""",(vid,))
        for v in rows:
            sid=v["source_uuid"]
            if sid not in source_ids:
                source_ids.append(sid)
            relations.append({"kind":"Représentation acquise","ref":"source:"+sid,"label":v["title"],"resolved":True,"source_uuid":sid})
    return {"versions":versions,"relations":relations,"source_ids":source_ids}


def public_readiness(row):
    # The conservative review gate complements (never weakens) native policy.
    reasons=[]
    if str(row.get("export_to_public","")).lower() != "yes": reasons.append("Export public non autorisé")
    if row.get("public_state") != "public": reasons.append("État public non confirmé")
    if row.get("visibility") != "public": reasons.append("Visibilité non publique")
    if str(row.get("human_review_required")) not in ("0","False","0.0"): reasons.append("Revue humaine requise ou inconnue")
    if row.get("rights_status") in (None,"","unknown","third_party"): reasons.append("Droits non établis")
    if row.get("restriction_state") != "none": reasons.append("Restriction ou état inconnu")
    if str(row.get("redaction_required")) not in ("0","False","0.0"): reasons.append("Caviardage requis ou inconnu")
    if row.get("status") != "active": reasons.append("Fiche non active")
    metadata=dict(row)
    raw_flags=metadata.get("content_flags_json")
    try:
        metadata["content_flags"]=json.loads(raw_flags) if isinstance(raw_flags,str) else raw_flags or []
        if not isinstance(metadata["content_flags"],list):
            raise ValueError("flags")
    except (ValueError,TypeError):
        reasons.append("Indicateurs de contenu illisibles")
    if not is_public_export_safe(metadata): reasons.append("Politique native non satisfaite")
    return reasons


def instance_profile(content_root):
    root=Path(content_root).resolve()
    manifest=root/"mediatheque.instance.toml"
    profile={"id":root.name,"name":root.name,"backend":"local","visibility":"unknown","textometry":(root/"textometry.instance.toml").is_file(),"manifest_error":False}
    if manifest.is_file():
        try:
            data=tomllib.loads(manifest.read_text(encoding="utf-8"))
            meta=data.get("mediatheque",{})
            for key in ("id","name","backend","visibility"):
                if isinstance(meta.get(key),str) and meta[key]:
                    profile[key]=meta[key]
        except (OSError,ValueError,TypeError):
            profile["manifest_error"]=True
    return profile


def exact_export_filters(ids):
    if not ids or len(ids)>10000 or len(set(ids))!=len(ids) or not all(isinstance(x,str) and x.strip() for x in ids):
        raise ValueError("Sélection vide, dupliquée ou supérieure à la limite native de 10 000.")
    return {"version_uuid":list(ids),"limit":len(ids)}


def export_exact(db_path, output_path, ids):
    """Private local XLSX, native service and native audit, never publication."""
    from contextlib import closing
    from koa_mediatheque.db import get_db_connection
    from koa_mediatheque.services.xlsx_export_service import export_library_to_xlsx
    filters=exact_export_filters(ids)
    output=Path(output_path)
    if output.exists() or output.suffix.lower()!=".xlsx":
        raise ValueError("Le fichier d’export doit être inédit et au format XLSX.")
    with closing(get_db_connection(db_path)) as db:
        if len(ids)+2 > db.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER):
            raise ValueError("La sélection dépasse la limite SQLite de cette installation.")
        db.execute("BEGIN IMMEDIATE")
        actual=list_library_rows(db,filters)
        if {r["version_uuid"] for r in actual} != set(ids) or len(actual)!=len(ids):
            raise ValueError("La sélection a changé. Actualiser le catalogue.")
        result=export_library_to_xlsx(db,output,filters=filters)
        if not result.success or result.data.get("row_count")!=len(ids):
            if output.is_file(): output.unlink()
            raise ValueError("L’export natif a échoué ou sa portée ne correspond pas.")
        db.commit()
    return result


def graph_edges(row, detail):
    """Exact observed edges; no semantic inference or source/representation equivalence."""
    edges=[]
    for relation in detail["relations"]:
        edges.append({"kind":relation["kind"],"ref":relation["ref"],"label":str(relation["label"]),"resolved":relation["resolved"]})
    for version in detail["versions"]:
        if version["version_uuid"] != row["version_uuid"]:
            edges.append({"kind":"Même média", "ref":"koa-media://version/"+version["version_uuid"],
                          "label":str(version.get("title") or version["version_uuid"]), "resolved":True})
    return edges
