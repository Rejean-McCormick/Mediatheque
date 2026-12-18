"""Native Médiathèque page, activated by the current instance's local config."""
from __future__ import annotations
import csv, math, tomllib, json
from pathlib import Path
import pandas as pd
import streamlit as st
from koa_mediatheque.workspace import get_workspace_paths
from koa_mediatheque.services import textometry_service as svc
from koa_mediatheque.services import textometry_mesh as mesh
from koa_mediatheque.services import textometry_map_ui as map_ui
from koa_mediatheque.services import textometry_relations_ui as rel_ui
from koa_mediatheque.services import textometry_bibliography_ui as bib_ui
from koa_mediatheque.services import textometry_structure_search_ui as str_ui



KIND={'theme':'Thème universel','lemma':'Lemme latin','notion':'Notion catholique'}
VIEWS=('Recherche simple','Recherche croisée','Explorer un document','Références et historique','Cartographie','Relations','Bibliographie','Structure')

def kind_of(target):
    return 'lemma' if target.startswith('lemma:') else 'notion' if target.startswith('notion:') else 'theme'

def jump_search(target):
    kind=kind_of(target)
    st.session_state['mesh_view']='Recherche simple'
    st.session_state['txt_kind']=kind
    st.session_state['txt_target_'+kind]=target
    st.session_state['txt_mode_'+target]='Exhaustive'
    for k,v in [('txt_min',1),('txt_density',0.),('txt_cov',0),('txt_peak',0)]:st.session_state[k]=v

def jump_doc(doc,target,window=None):
    st.session_state['mesh_view']='Explorer un document'
    st.session_state['mesh_direct']=dict(doc=int(doc),target=target,window=window)
    st.session_state['txt_show_'+str(doc)+'_'+target+'_direct']=True if window else False
    if window:
        st.session_state[f"txt_block_{doc}_{target}_direct_{window['first']}_{window['end']}"]='Passage demandé'

def remember(ref):
    h=st.session_state.setdefault('mesh_history',[])
    h[:]=[r for r in h if r!=ref]
    h.append(ref);del h[:-100]

def display_targets(rows,label):
    if not rows:st.info('Aucune correspondance dans cette catégorie.');return
    df=pd.DataFrame(rows).copy();df['target']=df['target'].map(label)
    if 'coverage' in df:df['coverage']*=100
    st.dataframe(df.rename(columns={'target':'Cible','kind':'Type','n':'Occurrences','density':'Densité / 1 000','coverage':'Couverture %','dp':'Dispersion DP','peak200':'Pic 200','ambiguous':'Ambiguïtés'}),hide_index=True,width='stretch')

def choose_target(rows,label,doc,window,key):
    if not rows:return
    t=st.selectbox('Naviguer vers une cible', [r['target'] for r in rows],format_func=label,key=key)
    a,b=st.columns(2)
    a.button('Autres documents',key=key+'_global',on_click=jump_search,args=(t,))
    b.button('Dans ce document',key=key+'_local',on_click=jump_doc,args=(doc,t,window))

def render_related(db,meta,target,label):
    with st.expander('Thèmes associés dans le corpus'):
        st.caption('Cooccurrences compilées sur des départs distincts dans un même bloc de 200 mots. Association statistique, non sémantique.')
        if st.button('Calculer le classement des associations',key='mesh_related_'+target):
            st.session_state['mesh_related_result']=(meta['index_version'],target,mesh.related_themes(db,target))
        cached=st.session_state.get('mesh_related_result')
        if not cached or cached[:2]!=(meta['index_version'],target):return
        rows=cached[2]
        if not rows:st.info('Aucune paire.');return
        order=st.radio('Classer les associations',('Surreprésentation','Blocs communs'),key='mesh_related_sort_'+target)
        rows=sorted(rows,key=lambda r:(-r['lift'] if order=='Surreprésentation' else -r['blocks'],r['target']))
        df=pd.DataFrame(rows);df['target']=df['target'].map(label)
        st.dataframe(df.rename(columns={'target':'Thème associé','blocks':'Blocs communs','lift':'Surrepr. ×'}),hide_index=True,width='stretch')
        other=st.selectbox('Thème associé',[r['target'] for r in rows],format_func=label,key='mesh_related_select_'+target)
        st.button('Explorer ce thème',key='mesh_related_go_'+target,on_click=jump_search,args=(other,))
        st.button('Croiser les deux thèmes',key='mesh_related_cross_'+target,on_click=jump_cross,args=(target,other))

def jump_cross(a,b):
    st.session_state['mesh_view']='Recherche croisée'
    st.session_state['mesh_cross_targets']=[a,b]
    st.session_state.pop('mesh_cross_result',None)

def render_cross(db,meta,catalog,label):
    st.subheader('Recherche croisée')
    st.caption('Intersection de 2 à 8 cibles : thèmes, notions ou lemmes. Une même position ambiguë peut satisfaire plusieurs cibles. Ce filtre ne prouve pas une relation sémantique.')
    with st.form('mesh_cross_form'):
        targets=st.multiselect('Cibles à retrouver ensemble',[r['target'] for r in catalog],format_func=label,max_selections=8,key='mesh_cross_targets')
        scope=st.radio('Localisation commune',('block','document'),format_func={'block':'Même bloc statistique de 200 mots','document':'Même document (positions libres)'}.get,key='mesh_cross_scope')
        minimum=st.number_input('Occurrences minimales pour chaque cible',1,200,1,key='mesh_cross_min')
        submit=st.form_submit_button('Rechercher ensemble')
    if submit:
        st.session_state.pop('mesh_cross_result',None)
        if len(targets)<2:st.warning('Sélectionner au moins deux cibles.');return
        rows=mesh.cross_search(db,targets,scope,int(minimum))
        st.session_state['mesh_cross_result']=(meta['index_version'],tuple(targets),scope,int(minimum),rows)
        st.session_state['mesh_cross_page']=1
    cached=st.session_state.get('mesh_cross_result')
    if not cached or cached[:4]!=(meta['index_version'],tuple(targets),scope,int(minimum)):return
    rows=cached[4]
    st.subheader(f'{len(rows):,} documents en intersection'.replace(',',' '))
    if not rows:return
    if scope=='block':st.caption('Les blocs sont fixes et disjoints, non des chapitres ni des fenêtres glissantes. Un rapprochement à cheval sur deux blocs peut ne pas être détecté.')
    size=50;np=math.ceil(len(rows)/size)
    p=1 if np==1 else st.number_input('Page des intersections',1,np,step=1,key='mesh_cross_page')
    page=rows[(int(p)-1)*size:int(p)*size]
    table=[]
    for r in page:
        row={'ID':r['doc'],'Référence source':r['text_path'],'Mots':r['words'],**{t:r['counts'][t] for t in targets}}
        if scope=='block':row.update({'Blocs communs':r['matching_blocks'],'Meilleur bloc':r['best_block'],'Min. commun':r['best_min']})
        table.append(row)
    st.dataframe(pd.DataFrame(table),hide_index=True,width='stretch')
    by={r['doc']:r for r in page}
    doc=st.selectbox('Document en intersection',list(by),format_func=lambda i:f"{i} — {by[i]['text_path']}",key='mesh_cross_doc_'+str(p))
    t=st.selectbox('Cible à surligner',targets,format_func=label,key='mesh_cross_highlight')
    window=None
    if scope=='block':
        hits=mesh.shared_blocks(db,doc,targets,int(minimum));counts=dict(hits)
        blocks=sorted(counts,key=lambda i:(-counts[i],i))
        block=st.selectbox('Bloc commun à ouvrir',blocks,format_func=lambda i:f'Bloc {i} — au moins {counts[i]} par cible',key=f'mesh_cross_block_{doc}_{minimum}_'+str(len(blocks)))
        first=(block-1)*200;window=dict(first=first,end=min(first+200,by[doc]['words']),cross_targets=list(targets))
    st.button('Ouvrir le document sélectionné',key='mesh_cross_open',on_click=jump_doc,args=(doc,t,window))

def render_history(db,meta,label):
    st.subheader('Références et historique')
    st.caption('Historique des 100 derniers passages de cette session. Pour conserver un passage durablement, copier sa référence JSON (sans texte).')
    raw=st.text_area('Référence de passage à rouvrir',key='mesh_ref_input',max_chars=8192)
    if st.button('Ouvrir la référence',key='mesh_ref_open'):
        try:
            doc,r=mesh.resolve_reference(db,meta,raw);st.session_state['mesh_pending']=(doc,r['target'],r);st.rerun()
        except (ValueError,TypeError) as exc:st.warning(str(exc))
    h=list(reversed(st.session_state.get('mesh_history',[])))
    if not h:return
    i=st.selectbox('Passages consultés',list(range(len(h))),format_func=lambda i:f"{label(h[i]['target'])} · {h[i]['reference_id']} · mots {h[i]['first']+1}–{h[i]['end']}",key='mesh_history_item')
    r=h[i];st.code(json.dumps(r,ensure_ascii=False,separators=(',',':')),language='json')
    doc,r=mesh.resolve_reference(db,meta,json.dumps(r))
    st.button('Revenir à ce passage',key='mesh_history_open',on_click=jump_doc,args=(doc,r['target'],r))
    st.button('Effacer l’historique de session',key='mesh_history_clear',on_click=lambda:st.session_state.pop('mesh_history',None))


def render_document(db,root,meta,doc,target,label,direct=None):
    prof,blocks,sections=svc.profile(db,doc,target)
    st.subheader('Profil documentaire');st.text(prof['text_path']);st.text(prof['attribution']);st.caption('Référence stable : '+prof['reference_id']+' · SHA-256 : '+prof['sha256'])
    if prof['text_url']:st.text(prof['text_url'])
    st.button('Notice bibliographique',key=f'bib_from_doc_{doc}_{target}',on_click=bib_ui.jump_bib,args=(doc,))
    st.button('Cartographier ce document',key=f'map_from_doc_{doc}_{target}',on_click=map_ui.jump_map,args=('Documents comparés',doc))
    st.button('Trouver des documents apparentés',key=f'rel_from_doc_{doc}_{target}',on_click=rel_ui.jump_relation,args=('Documents apparentés',doc))
    a,b,d,e=st.columns(4);a.metric('Occurrences',prof['n']);b.metric('Pic 50 mots',prof['peak50']);d.metric('Pic 200 mots',prof['peak200']);e.metric('Pic 1 000 mots',prof['peak1000'])
    chart=pd.DataFrame(sections).set_index('section');st.caption('Densité par section synthétique de 1 000 mots');st.bar_chart(chart['density'])
    st.caption('Progression cumulative par bloc de 200 mots');st.line_chart(pd.DataFrame(blocks).set_index('block')['cumulative'])
    st.dataframe(pd.DataFrame(sections).rename(columns={'section':'Section','words':'Mots','n':'Occurrences','density':'Densité / 1 000'}),hide_index=True,width='stretch')
    with st.expander('Tous les thèmes, notions et lemmes du document'):
        kinds=st.radio('Profil du document',('theme','notion','lemma'),format_func=KIND.get,horizontal=True,key=f'mesh_doc_kind_{doc}_{target}')
        dt=mesh.document_targets(db,doc,kinds)
        display_targets(dt,label)
        choose_target(dt,label,doc,None,f'mesh_doc_jump_{doc}_{target}_{kinds}')
    show_key='txt_show_'+str(doc)+'_'+target+('_direct' if direct is not None else '')
    if show_key not in st.session_state:st.session_state[show_key]=direct is not None
    show=st.checkbox('Afficher le texte local et ses occurrences',key=show_key)
    if not show:return
    text=svc.local_text(root,prof);occ,starts=svc.occurrences(db,doc,target,text,prof['n'])
    if len(starts)!=prof['words']:raise ValueError('Nombre de mots non concordant.')
    bmap={r['block']:r['n'] for r in blocks if r['n']}
    opts=['Pic 200 mots']+list(bmap)
    if direct is not None:opts=['Passage demandé']+opts
    selection=st.selectbox('Passage',opts,format_func=lambda x:x if isinstance(x,str) else f'Bloc {x} — {bmap[x]} occurrences',key='txt_block_'+str(doc)+'_'+target+(f"_direct_{direct['first']}_{direct['end']}" if direct is not None else ''))
    if selection=='Passage demandé':
        first=direct['first'];end=direct['end']
        if 'start_char' in direct:mesh.verify_reference(direct,starts,text)
    else:
        first=prof['at200'] if isinstance(selection,str) else (selection-1)*200
        end=min(first+200,len(starts))
    a=starts[first];b=starts[end] if end<len(starts) else len(text)
    visible=[r for r in occ if a<=r['start']<b]; overlaps=[r for r in occ if r['start']<b and r['end']>a]
    st.caption(f'Mots {first+1}–{end} · {len(set(r["start"] for r in visible))} occurrences distinctes · offsets caractères [{a}, {b}[ (base 0)')
    st.markdown(svc.highlighted(text,overlaps,a,b),unsafe_allow_html=True)
    st.dataframe(pd.DataFrame(visible),hide_index=True,width='stretch')
    ref=mesh.make_reference(meta,prof,target,first,end,starts,text)
    remember(ref)
    st.button('Retrouver le contexte éditorial',key=f'str_from_passage_{doc}_{target}_{first}_{end}',on_click=str_ui.jump_structure,args=(doc,None,ref,[target]))
    st.button('Cartographier ce passage',key=f'map_from_passage_{doc}_{target}_{first}_{end}',on_click=map_ui.jump_map,args=('Passage',doc,ref))
    st.button('Trouver des passages apparentés',key=f'rel_from_passage_{doc}_{target}_{first}_{end}',on_click=rel_ui.jump_relation,args=('Passages apparentés',doc,ref))
    with st.expander('Référence persistante du passage (sans texte)'):
        st.code(json.dumps(ref,ensure_ascii=False,separators=(',',':')),language='json')
        st.caption('Copier cette référence pour rouvrir exactement le passage. Elle ne contient aucun extrait.')
    cross_targets=direct.get('cross_targets',[]) if direct is not None and selection=='Passage demandé' else []
    if cross_targets:
        local,spans=mesh.local_targets(db,doc,text,starts,first,end)
        bytarget={r['target']:r['n'] for r in local}
        st.caption('Cibles de la recherche croisée dans ce bloc : '+ ' · '.join(f'{label(t)} : {bytarget.get(t,0)}' for t in cross_targets))
        if st.checkbox('Surligner toutes les cibles croisées',value=True,key=f'mesh_cross_marks_{doc}_{first}'):
            marks=[r for r in spans if set(r['targets']).intersection(cross_targets)]
            st.markdown(svc.highlighted(text,marks,a,b),unsafe_allow_html=True)
    if st.checkbox('Explorer tous les thèmes et mots de ce passage',key=f'mesh_local_{doc}_{target}'):
        if not cross_targets:local,spans=mesh.local_targets(db,doc,text,starts,first,end)
        local_kind=st.radio('Profil local',('theme','notion','lemma'),format_func=KIND.get,horizontal=True,key=f'mesh_local_kind_{doc}_{target}')
        local=[r for r in local if kind_of(r['target'])==local_kind]
        display_targets(local,label)
        choose_target(local,label,doc,ref,f'mesh_local_jump_{doc}_{target}_{first}_{local_kind}')
        if spans:
            pos=st.selectbox('Mot ou expression originale',list(range(len(spans))),format_func=lambda i:f"{spans[i]['form']} · caractère {spans[i]['start']}",key=f'mesh_word_{doc}_{target}_{first}')
            selected=spans[pos];st.caption('Cibles candidates à cet emplacement (pas une désambiguïsation).')
            candidates=[dict(target=t,n=1) for t in selected['targets']]
            choose_target(candidates,label,doc,ref,f'mesh_word_jump_{doc}_{target}_{first}_{pos}')
    with st.expander('Toutes les occurrences de cette cible dans le document (paginées)'):
        np=max(1,math.ceil(len(occ)/100));op=1 if np==1 else st.number_input('Page des occurrences',1,np,1,key='txt_occ_page_'+str(doc)+'_'+target)
        st.caption(f'{len(occ)} étendues distinctes, {prof["n"]} positions de départ comptées. Plusieurs étendues peuvent partager une position.')
        st.dataframe(pd.DataFrame(occ[(int(op)-1)*100:int(op)*100]),hide_index=True,width='stretch')

def render():
    if not st.session_state.get('_koa_ui_router'):
        st.set_page_config(page_title='Médiathèque kOA — Textométrie',layout='wide')
        from koa_mediatheque.ui.brand import render_identity
        render_identity(st)
    st.title('Textométrie · Médiathèque kOA')
    paths=get_workspace_paths(); config=paths.content_root/'textometry.instance.toml'
    if not config.is_file():
        st.info('La textométrie n’est pas activée dans cette instance.');return
    # The source collection is licensed for local non-commercial research only.
    if st.get_option('server.address') not in ('127.0.0.1','localhost','::1'):
        st.error('Cette page exige un serveur lié à une adresse de boucle locale.');return
    st.caption('Latin · correspondances lexicales candidates · sections statistiques, non chapitres éditoriaux.')
    if not st.checkbox('Recherche locale non commerciale uniquement. Aucun texte redistribué.',key='txt_rights'):
        return
    with config.open('rb') as f: root=Path(tomllib.load(f)['textometry']['corpus_root'])
    if not root.is_absolute():raise ValueError('Le chemin corpus_root doit être absolu.')
    dbpath=paths.content_root/'01_DB/thematic-local-la.sqlite'
    calpath=paths.exports_root/'thematic-local-la/textometry/calibration'
    with svc.connection(dbpath) as db:
        meta,source=svc.validate(db);catalog=svc.catalog(db)
        try:cal=svc.read_calibration(calpath,meta,catalog)
        except (OSError,ValueError,KeyError) as exc:
            cal={};st.warning(f'Calibration indisponible : {exc}. Recherche exhaustive et spécifique disponibles.')
        labels={}
        ref=root/'tools/latin_lexicon/theme-reference.csv'
        if ref.is_file():
            with ref.open(encoding='utf-8-sig',newline='') as f:
                labels={r['theme_id']:r['previous_english_signal'] for r in csv.DictReader(f,delimiter=';')}
        st.caption(f"{meta['documents']:,} documents · {meta['words']:,} mots · {len(catalog)} cibles".replace(',',' '))
        def label(t):
            return (t+' — '+labels[t]) if t in labels else t.removeprefix('lemma:').removeprefix('notion:').replace('-',' ')
        if st.session_state.get('mesh_index')!=meta['index_version']:
            for k in ('mesh_history','mesh_direct','mesh_cross_result','mesh_related_result'):
                st.session_state.pop(k,None)
            st.session_state['mesh_index']=meta['index_version']
        if 'mesh_pending' in st.session_state:jump_doc(*st.session_state.pop('mesh_pending'))
        view=st.radio('Navigation',VIEWS,horizontal=True,key='mesh_view')
        if view=='Structure':
            str_ui.render(db,root,meta,catalog,label,jump_doc);return
        if view=='Bibliographie':
            bib_ui.render(db,root,meta,catalog,label,jump_search,jump_doc,paths.content_root/'03_IMPORTS/textometry-bibliography-reviewed.csv');return
        if view=='Relations':
            rel_ui.render(db,root,meta,catalog,label,jump_search,jump_cross,jump_doc);return
        if view=='Cartographie':
            map_ui.render(db,root,meta,catalog,cal,label,jump_search,jump_cross,jump_doc);return
        if view=='Recherche croisée':
            render_cross(db,meta,catalog,label);return
        if view=='Références et historique':
            render_history(db,meta,label);return
        if view=='Explorer un document':
            route=st.session_state.get('mesh_direct')
            if not route:st.info('Ouvrir un résultat ou une référence depuis les autres vues.');return
            render_document(db,root,meta,route['doc'],route['target'],label,route.get('window'));return
        kind=st.radio('Type de recherche',('theme','lemma','notion'),format_func=KIND.get,horizontal=True,key='txt_kind')
        by={r['target']:r for r in catalog if r['kind']==kind}
        options=list(by); default=options.index('lemma:veritas') if 'lemma:veritas' in options else 0
        target=st.selectbox('Cible (saisir pour rechercher)',options,index=default,format_func=label,key='txt_target_'+kind)
        if target is None:return
        g=by[target];c=cal.get(target)
        if kind=='theme':
            st.button('Cartographier ce thème',key='map_from_theme_'+target,on_click=map_ui.jump_map,kwargs={'view':'Corpus','theme':target})
            render_related(db,meta,target,label)
        m=st.columns(4);m[0].metric('Occurrences',f"{g['n']:,}".replace(',',' '));m[1].metric('Documents',g['docs']);m[2].metric('Densité / 1 000',f"{g['density']:.3f}");m[3].metric('Ambiguïtés lexicales',g['ambiguous'] if kind=='lemma' else '—')
        modes=['Exhaustive','Spécifique']
        if c and c['rare_or_small_sample']=='False':modes=list(svc.MODES)
        else:st.info('Pas de seuil percentile fiable pour cette cible. Une mention isolée reste consultable.')
        mode=st.radio('Mode',modes,horizontal=True,key='txt_mode_'+target)
        if mode in svc.MODES[1:4]:
            st.caption(f"Seuils : densité P90 = {float(c['density_p90']):.3f}/1 000 ; pic 200 = {c['local_min']} ; couverture P75 = {100*float(c['coverage_p75']):.1f} %. Documents ≥ 200 mots. Essentielle = densité OU concentration.")
        if mode=='Spécifique':st.caption('Rapport de densités observée/globale, non un score probabiliste.')
        sort=st.selectbox('Classer par',list(svc.SORT),index={'Exhaustive':0,'Essentielle':1,'Concentrée':2,'Transversale':3,'Spécifique':5}[mode],key='txt_sort_'+mode)
        lift=st.number_input('Surreprésentation minimale (×)',min_value=1.,value=2.,step=.5,key='txt_lift') if mode=='Spécifique' else 2.
        with st.expander('Filtres supplémentaires (combinés par ET)'):
            a,b,d,e=st.columns(4)
            minimum=a.number_input('Occurrences ≥',min_value=1,value=1,step=1,key='txt_min')
            density=b.number_input('Densité / 1 000 ≥',min_value=0.,value=0.,step=.1,key='txt_density')
            coverage=d.slider('Couverture ≥ %',0,100,0,key='txt_cov')/100
            peak=e.number_input('Pic 200 mots ≥',min_value=0,value=0,step=1,key='txt_peak')
        count,_=svc.search(db,target,mode,c,sort,minimum=minimum,density=density,coverage=coverage,peak=peak,lift=lift)
        st.subheader(f'{count:,} documents candidats'.replace(',',' '))
        if not count:return
        size=50; pages=math.ceil(count/size);fingerprint=(target,mode,sort,minimum,density,coverage,peak,lift)
        if st.session_state.get('txt_previous')!=fingerprint:
            st.session_state['txt_page']=1;st.session_state['txt_previous']=fingerprint
        p=1 if pages==1 else st.number_input('Page',min_value=1,max_value=pages,step=1,key='txt_page')
        _,rows=svc.search(db,target,mode,c,sort,page=int(p)-1,page_size=size,minimum=minimum,density=density,coverage=coverage,peak=peak,lift=lift)
        df=pd.DataFrame(rows);df['coverage']=df['coverage']*100
        st.dataframe(df[['doc','text_path','n','density','peak200','coverage','sections','lift','ambiguous','words']].rename(columns={'doc':'ID','text_path':'Référence source','n':'Occurrences','density':'Densité / 1 000','peak200':'Pic 200','coverage':'Couverture %','sections':'Sections positives','lift':'Surrepr. ×','ambiguous':'Ambiguïtés','words':'Mots'}),hide_index=True,width='stretch')
        names={r['doc']:r['text_path'] for r in rows}
        doc=st.selectbox('Ouvrir un document',list(names),index=None,format_func=lambda i:f'{i} — {names[i]}',key='txt_doc_'+target+'_'+str(p),placeholder='Choisir un résultat')
        if doc is None:return
        render_document(db,root,meta,doc,target,label)

try:
    render()
except (OSError,ValueError,KeyError,TypeError,svc.sqlite3.Error,svc.zlib.error) as exc:
    st.error(f'Textométrie indisponible : {exc}')
