"""Native Streamlit views of the same catalogue and inspector. No network fetch."""
from __future__ import annotations
import hashlib
import inspect
import math
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pandas as pd
import streamlit as st

from koa_mediatheque.ui.width_compat import full_width
from koa_mediatheque.ui.brand import plain_markdown
from urllib.parse import urlsplit
from koa_mediatheque.ui.catalog_explore import export_exact, graph_edges, public_readiness, read_connection, source_detail
from koa_mediatheque.ui.reference_ui import collection_names, reference_url, safe_url

FOCUS="koa_selected_version_uuid"
WIDGET="koa_catalog_focus_widget"
JUMP="koa_catalog_requested_focus"


def focus(vid):
    # Called as a widget callback, before the next script execution.
    st.session_state[FOCUS]=vid
    st.session_state[JUMP]=vid
    st.session_state.pop(WIDGET,None)


def result_key(ids):
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()[:16]


def table_view(df, *, technical=False):
    if df.empty:
        st.info("Aucune fiche ne correspond à ces filtres.")
        return
    table=df.copy()
    ids=[str(x) for x in df["version_uuid"]]
    columns={}
    if not technical:
        table["collections"]=table["collections_json"].map(lambda v:", ".join(collection_names(v))) if "collections_json" in table else ""
        table["tags"]=table["tags_json"].map(lambda v:", ".join(collection_names(v))) if "tags_json" in table else ""
        table["reference"]=table.apply(lambda r:reference_url(r),axis=1)
        table["human_review_required"]=table["human_review_required"].map(lambda v:"Oui" if str(v) in ("1","True","1.0") else "Non" if str(v) in ("0","False","0.0") else "—")
        visible=["title","reference","human_review_required","collections","media_type","status","visibility","tags","canonical_validation_state","rights_status"]
        table=table[[name for name in visible if name in table]]
        columns={"title":st.column_config.TextColumn("Titre",width="medium"),"reference":st.column_config.LinkColumn("Lien",display_text="Ouvrir",width="small"),"collections":"Collections","tags":"Tags","media_type":"Type","status":"Statut","visibility":"Visibilité","human_review_required":st.column_config.TextColumn("Revue",width="small"),"canonical_validation_state":"Validation","rights_status":"Droits"}
    kwargs={**full_width(st.dataframe),"hide_index":True,"column_config":columns,"height":min(520, 38+35*len(table))}
    key="koa_catalog_table_"+result_key(ids)+("_tech" if technical else "")
    if "on_select" in inspect.signature(st.dataframe).parameters:
        def pick():
            state=st.session_state.get(key)
            selected=(state.get("selection",{}).get("rows",[]) if hasattr(state,"get") else [])
            if selected and 0<=selected[0]<len(ids):
                focus(ids[selected[0]])
        kwargs.update(key=key,on_select=pick,selection_mode="single-row")
    st.dataframe(table,**kwargs)


def _stored_image_preview(row):
    from koa_mediatheque.workspace import get_workspace_paths, resolve_content_path
    if row.get("media_type")!="image" or not row.get("storage_path"):
        return
    raw=str(row["storage_path"])
    if raw.startswith(("\\","//")) or "://" in raw:
        return
    try:
        path=resolve_content_path(raw).resolve()
        root=get_workspace_paths().storage_root.resolve()
        if path.is_relative_to(root) and path.suffix.lower() in {".png",".jpg",".jpeg",".webp"} and path.is_file() and path.stat().st_size<=2_000_000:
            st.image(str(path),**full_width(st.image))
    except (OSError,ValueError):
        return


def card_view(df, selected):
    if df.empty:
        st.info("Aucune fiche ne correspond à ces filtres.")
        return
    size=12
    count=(len(df)+size-1)//size
    key="koa_cards_page_"+result_key([str(x) for x in df["version_uuid"]])
    label, pager = st.columns([3,1])
    page=int(pager.number_input("Page",min_value=1,max_value=count,value=1,step=1,key=key)) if count>1 else 1
    label.caption(f"{(page-1)*size+1}–{min(page*size,len(df))} sur {len(df)} fiches")
    rows=df.iloc[(page-1)*size:page*size].to_dict("records")
    icons={"image":"Image","video":"Vidéo","audio":"Audio","external_reference":"Référence web","pdf":"PDF","document":"Document","spreadsheet":"Tableur","presentation":"Présentation"}
    for i in range(0,len(rows),2):
        cols=st.columns(2)
        for col,row in zip(cols,rows[i:i+2]):
            vid=str(row["version_uuid"])
            with col:
                with st.container(border=True):
                    _stored_image_preview(row)
                    kind=icons.get(row.get("media_type"),str(row.get("media_type") or "Fiche"))
                    url=reference_url(row)
                    domain=urlsplit(url).hostname if url else None
                    st.caption(plain_markdown(" · ".join(x for x in (kind,domain) if x)))
                    st.markdown("**" + plain_markdown(row.get("title") or "(sans titre)") + "**")
                    tags=collection_names(row.get("collections_json"))
                    if tags: st.caption(plain_markdown(" · ".join(tags)))
                    if str(row.get("human_review_required")) in ("1","True","1.0"): st.caption("Revue requise")
                    st.button("Sélectionnée" if vid==selected else "Consulter",key="koa_card_"+vid,disabled=vid==selected,on_click=focus,args=(vid,),**full_width(st.button))


def graph_view(row, detail):
    if not row:
        st.info("Sélectionner une fiche pour explorer ses relations.")
        return
    edges=graph_edges(row,detail)
    if not edges:
        st.info("Aucune relation ni autre version déclarée pour cette fiche.")
        return
    st.caption("Relations enregistrées pour la fiche active. Les références non résolues restent visibles, sans inférence.")
    displayed=edges[:16]
    try:
        import altair as alt
        nodes=[{"id":"center","x":0.0,"y":0.0,"label":str(row.get("title") or row["version_uuid"])[:50],"kind":"Fiche active","ref":str(row["version_uuid"])}]
        lines=[]
        for i,e in enumerate(displayed):
            a=2*math.pi*i/len(displayed)
            x,y=math.cos(a),math.sin(a)
            nodes.append({"id":str(i),"x":x,"y":y,"label":e["label"][:30],"kind":e["kind"],"ref":e["ref"]})
            lines.extend([{"edge":i,"x":0.0,"y":0.0,"order":0},{"edge":i,"x":x,"y":y,"order":1}])
        common={"x":alt.X("x:Q",axis=None,scale=alt.Scale(domain=[-1.5,1.5])),"y":alt.Y("y:Q",axis=None,scale=alt.Scale(domain=[-1.25,1.25]))}
        line=alt.Chart(pd.DataFrame(lines)).mark_line(color="#7B8584",strokeWidth=1.5).encode(**common,detail="edge:N",order="order:Q")
        points=alt.Chart(pd.DataFrame(nodes)).mark_circle(size=200,color="#1E6864").encode(**common,tooltip=["label:N","kind:N","ref:N"])
        labels=alt.Chart(pd.DataFrame(nodes)).mark_text(dy=-12,fontSize=10,limit=130).encode(**common,text="label:N")
        st.altair_chart((line+points+labels).properties(height=340).configure_view(strokeWidth=0),**full_width(st.altair_chart))
    except Exception:
        st.caption("Graphe visuel indisponible ; toutes les relations restent consultables ci-dessous.")
    if len(edges)>16: st.caption(f"16 relations représentées sur {len(edges)} ; liste complète ci-dessous.")
    st.dataframe(pd.DataFrame(edges),hide_index=True,**full_width(st.dataframe),column_config={"kind":"Lien","ref":"Identifiant déclaré","label":"Objet","resolved":"Résolu localement"})


def _show_table(rows, labels):
    if rows:
        df=pd.DataFrame(rows)
        st.dataframe(df[[x for x in labels if x in df]],hide_index=True,**full_width(st.dataframe),column_config=labels)
    else:
        st.caption("Aucun enregistrement.")


def relations_panel(db_path,row,detail):
    relations=detail["relations"]
    if relations:
        _show_table(relations,{"kind":"Nature","label":"Objet","ref":"Référence exacte","resolved":"Résolu localement"})
        targets={r["version_uuid"]:r["label"] for r in relations if r.get("version_uuid")}
        if targets:
            sel=st.selectbox("Version média liée",list(targets),format_func=lambda x:targets[x]+" · "+x,key="rel_media_"+row["version_uuid"])
            st.button("Ouvrir la fiche liée",key="rel_open_"+row["version_uuid"],on_click=focus,args=(sel,))
        for rel in relations:
            if rel.get("kristal"):
                with st.expander("Kristal · "+str(rel["label"])):
                    st.json(rel["kristal"])
                    st.caption("Catalogue local de l’artefact ; aucune identité sémantique réinterprétée.")
    else:
        st.caption("Aucune relation explicite sur cette fiche.")
    sources=detail["source_ids"]
    if not sources:
        st.info("Aucune source résolue dans le registre local.")
        return
    with read_connection(db_path) as db:
        records={sid:source_detail(db,sid) for sid in sources}
    records={k:v for k,v in records.items() if v}
    if not records:return
    sid=st.selectbox("Source liée",list(records),format_func=lambda k:str(records[k]["title"])+" · "+k,key="src_"+row["version_uuid"])
    source=records[sid]
    st.subheader("Source")
    st.text(str(source["title"]))
    st.caption("Statut déclaré : "+str(source["status"]))
    url=safe_url(source.get("canonical_url"))
    if url:
        st.link_button("Ouvrir la source déclarée",url)
        st.code(url,language=None)
    st.caption("Une adresse déclarée ne signifie ni acquisition ni validation.")
    with st.expander("Identité et provenance"):
        st.json({k:source.get(k) for k in ("source_uuid","publisher","source_kind","source_family","rights_note","created_at","updated_at")})
    st.markdown("**Consommateurs**")
    _show_table(source["bindings"],{"consumer_system":"Système","consumer_instance":"Instance","external_source_id":"Identifiant externe","role":"Rôle déclaré","evidence_class":"Preuve déclarée","authority_class":"Autorité déclarée","declared_in_current_consumer":"Déclaré actuellement"})
    st.markdown("**Acquisitions**")
    _show_table(source["snapshots"],{"snapshot_id":"Snapshot","retrieved_at":"Date","status":"Statut","http_status":"HTTP","acquisition_method":"Méthode","final_url":"URL finale"})
    st.markdown("**Représentations conservées**")
    _show_table(source["representations"],{"title":"Titre","representation_kind":"Type","version_uuid":"Version physique","declared_sha256":"Empreinte déclarée"})
    st.markdown("**Fiches référant cette source**")
    linked=source["linked_rows"]
    _show_table(linked[:1000],{"title":"Titre","version_uuid":"Version","status":"Statut"})
    if len(linked)>1000: st.caption("Liste des références directes limitée à 1 000 fiches.")
    targets={r["version_uuid"]:r["title"] for r in [*linked[:1000],*source["representations"]]}
    if targets:
        sel=st.selectbox("Fiche ou représentation liée",list(targets),format_func=lambda x:targets[x]+" · "+x,key="src_rep_"+row["version_uuid"])
        st.button("Ouvrir sa fiche",key="src_open_"+row["version_uuid"],on_click=focus,args=(sel,))


def versions_panel(row,detail):
    versions=detail["versions"]
    st.caption("Versions partageant le même media_uuid. Aucune version courante n’est déduite de la date seule.")
    _show_table(versions,{"title":"Titre","version_uuid":"Version","created_at":"Création","status":"Statut déclaré","sha256":"SHA-256","filesize":"Octets"})
    if versions:
        options={r["version_uuid"]:r for r in versions}
        vid=st.selectbox("Version à consulter",list(options),index=list(options).index(row["version_uuid"]) if row["version_uuid"] in options else 0,format_func=lambda x:str(options[x].get("created_at") or "")+" · "+x,key="version_"+row["version_uuid"])
        st.button("Consulter cette version",key="open_version_"+row["version_uuid"],disabled=vid==row["version_uuid"],on_click=focus,args=(vid,))


def readiness_panel(row):
    reasons=public_readiness(row)
    st.markdown("**Projection publique — revue locale**")
    if reasons:
        for reason in reasons: st.caption("• "+reason)
    else:
        st.info("Contrôles locaux satisfaits. Une projection et une qualification explicites restent nécessaires.")
    st.caption("Aucune publication ou synchronisation vers InitkOA, Audit ou Mosaic depuis cette vue.")


def export_panel(db_path,df,exports_root):
    with st.expander("Exporter les résultats filtrés (XLSX privé)"):
        ids=[str(x) for x in df["version_uuid"]] if "version_uuid" in df else []
        st.caption(f"{len(ids)} versions exactes. Export natif éditable ; peut contenir des métadonnées privées.")
        if st.button("Créer le XLSX de cette sélection",disabled=not ids or not exports_root,key="koa_export_exact"):
            try:
                name="catalogue-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+uuid4().hex[:8]+".xlsx"
                path=Path(exports_root).expanduser()/"xlsx"/name
                result=export_exact(db_path,path,ids)
                st.success(f"{result.data['row_count']} versions exportées.")
                st.code(str(path),language=None)
                st.download_button("Télécharger le XLSX",data=path.read_bytes(),file_name=path.name,mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            except Exception as exc:
                st.error(str(exc))
