"""Streamlit views for local knowledge maps; no remote data or custom JS."""
from __future__ import annotations
import array, json, re
import pandas as pd
import streamlit as st
from . import textometry_map as cm, textometry_mesh as mesh, textometry_service as svc

VIEWS=('Corpus','Documents comparés','Passage')
METRIC={'density':'Densité / 1 000','n':'Occurrences','coverage':'Couverture (fraction)','peak200':'Pic 200 mots','lift':'Surreprésentation ×'}

def jump_map(view,doc=None,ref=None,theme=None):
    st.session_state['mesh_view']='Cartographie'
    st.session_state['map_scope']=view
    if doc is not None:st.session_state['map_docs']=str(doc)
    if ref is not None:st.session_state['map_ref']=ref
    if theme is not None:st.session_state['map_focus']=theme

def set_focus(theme):
    st.session_state['map_focus']=theme

def group(t):
    return cm.domain(t) if cm.THEME.fullmatch(t) else 'Lemme' if t.startswith('lemma:') else 'Notion' if t.startswith('notion:') else 'Contexte'

def chart(nodes,edges,key,weight='weight',overview=False,metric='Mesure',edge_metric='Poids du lien'):
    spec=cm.graph_spec(nodes,edges,weight,height=740 if overview else 520,overview=overview,metric_label=metric,edge_label=edge_metric)
    event=st.vega_lite_chart(spec=spec,width='stretch',key=key,on_select='rerun',selection_mode='node_pick')
    return cm.selected_node(event,{n['id'] for n in nodes})

def pick(nodes,label,key,clicked=None,default=None):
    ids=[n['id'] for n in nodes];valid=clicked if clicked in ids else default if default in ids else ids[0]
    # The chart selection is not itself writable. Only a changed event changes the fallback menu.
    last=key+'_last_event'
    if clicked and st.session_state.get(last)!=clicked:st.session_state[key]=clicked
    st.session_state[last]=clicked
    if st.session_state.get(key) not in ids:st.session_state[key]=valid
    return st.selectbox('Nœud à explorer',ids,format_func=label,key=key)

def corpus(db,meta,catalog,label,jump_search,jump_cross):
    themes=[r for r in catalog if r['kind']=='theme'];by={r['target']:r for r in themes}
    if not themes:return
    st.subheader('Cartographie du corpus')
    st.caption('128 thèmes du référentiel existant, organisés par identifiant T01 à T16. Les noms officiels des dimensions ne sont pas disponibles dans ce snapshot. La taille des nœuds représente une présence documentaire, non une importance doctrinale.')
    if st.checkbox('Afficher la carte des 128 thèmes',value=True,key='map_show_grid'):
        nodes=cm.grid_nodes(themes,label)
        clicked=chart(nodes,[],'map_grid_chart',overview=True,metric='Documents')
        grid_choice=pick(nodes,label,'map_grid_pick',clicked,st.session_state.get('map_focus'))
        st.button('Développer ce thème',key='map_grid_open',on_click=set_focus,args=(grid_choice,))
    if st.session_state.get('map_focus') not in by:st.session_state['map_focus']=next(iter(by))
    focus=st.selectbox('Thème central',list(by),format_func=label,key='map_focus')
    a,b,c=st.columns(3)
    limit=a.slider('Voisins maximum',4,24,12,key='map_limit')
    blocks=b.number_input('Blocs communs ≥',min_value=1,value=100,step=100,key='map_min_blocks')
    lift=c.number_input('Surreprésentation ≥ ×',min_value=0.,value=1.,step=.1,key='map_min_lift')
    d,e=st.columns(2)
    domain=d.selectbox('Domaine des voisins',['Tous']+sorted({cm.domain(t) for t in by}),key='map_group')
    order=e.radio('Épaisseur et classement',('lift','blocks'),format_func={'lift':'Surreprésentation','blocks':'Blocs communs'}.get,key='map_edge_order')
    # Cache only aggregated metadata, keyed by index version, not original text.
    cache=st.session_state.get('map_edge_cache')
    if not cache or cache[0]!=meta['index_version']:
        cache=(meta['index_version'],cm.corpus_edges(db));st.session_state['map_edge_cache']=cache
    rows=cm.neighbors(cache[1],focus,limit,int(blocks),float(lift),domain,order)
    nodes=cm.radial(dict(id=focus,docs=by[focus]['docs']),[dict(id=r['target'],docs=by[r['target']]['docs']) for r in rows],label,group,'docs')
    edges=[dict(a=focus,b=r['target'],weight=r[order]) for r in rows]
    st.caption(f'{len(cache[1]):,} paires mesurées · {len(rows)} voisins affichés. Les liens proviennent des blocs avec départs distincts ; le lift utilise les marges de présence. Ce ne sont pas des relations sémantiques.'.replace(',',' '))
    clicked=chart(nodes,edges,'map_corpus_chart',metric='Documents',edge_metric='Surreprésentation ×' if order=='lift' else 'Blocs communs')
    chosen=pick(nodes,label,'map_corpus_pick',clicked,focus)
    a,b,c=st.columns(3)
    a.button('Recentrer le graphe',key='map_recenter',on_click=set_focus,args=(chosen,),disabled=chosen==focus)
    b.button('Rechercher cette cible',key='map_corpus_search',on_click=jump_search,args=(chosen,))
    c.button('Croiser avec le thème central',key='map_corpus_cross',on_click=jump_cross,args=(focus,chosen),disabled=chosen==focus)
    if rows:
        st.dataframe(pd.DataFrame([{'Thème':label(r['target']),'Blocs communs':r['blocks'],'Surrepr. ×':r['lift'],'Blocs du thème central':r['a_blocks'] if r['a']==focus else r['b_blocks'],'Blocs du voisin':r['b_blocks'] if r['a']==focus else r['a_blocks']} for r in rows]),hide_index=True,width='stretch')
    else:st.info('Aucun voisin ne satisfait les filtres. La cible centrale reste accessible.')

def documents(db,catalog,cal,label,jump_doc,jump_search):
    st.subheader('Cartographie et comparaison documentaires')
    raw=st.text_input('Identifiants de documents (1 à 4, séparés par des virgules)',key='map_docs',placeholder='2721, 7345, 48')
    if not raw.strip():st.info('Entrer un ID de résultat ou utiliser « Cartographier ce document » depuis un profil.');return
    if not re.fullmatch(r'\s*\d{1,10}(\s*,\s*\d{1,10}){0,3}\s*',raw):st.warning('Entrer de 1 à 4 identifiants numériques.');return
    docs=list(map(int,raw.split(',')))
    try:identities,rows=cm.profiles(db,docs,catalog)
    except ValueError as exc:st.warning(str(exc));return
    st.dataframe(pd.DataFrame(identities).rename(columns={'id':'ID','text_path':'Référence source','words':'Mots','reference_id':'Identité stable'}),hide_index=True,width='stretch')
    a,b,c=st.columns(3)
    metric=a.selectbox('Mesure du profil',list(METRIC),format_func=METRIC.get,key='map_doc_metric')
    minimum=b.number_input('Occurrences minimales (graphe)',min_value=1,value=1,key='map_doc_min')
    limit=c.slider('Thèmes affichés (graphe)',4,24,12,key='map_doc_limit')
    doc=st.selectbox('Document à cartographier',docs,key='map_doc_focus')
    mode=st.radio('Filtre de pertinence du graphe',list(svc.MODES) if cal else ['Exhaustive','Spécifique'],horizontal=True,key='map_doc_mode')
    lift=st.number_input('Surreprésentation minimale ×',min_value=1.,value=2.,step=.5,key='map_doc_lift') if mode=='Spécifique' else 2.
    available=cm.eligible_profiles(db,[r for r in rows if r['doc']==doc],mode,cal,catalog,lift);top=cm.ranked(available,metric,int(minimum),limit)
    center='document:'+str(doc)
    def node_label(t):return 'Document '+str(doc) if t==center else label(t)
    nodes=cm.radial(dict(id=center,value=0),[dict(id=r['target'],value=r[metric]) for r in top],node_label,group,'value')
    edges=[dict(a=center,b=r['target'],weight=r[metric]) for r in top]
    st.caption('Le nœud central identifie le document, sa taille est décorative. Les liens rayonnants indiquent la présence d’une cible dans le document ; ils ne sont pas des cooccurrences entre thèmes.')
    clicked=chart(nodes,edges,'map_doc_chart',metric=METRIC[metric],edge_metric=METRIC[metric])
    if top:
        chosen=pick(nodes[1:],label,'map_doc_pick',clicked)
        a,b=st.columns(2);a.button('Ouvrir le profil et le passage',key='map_doc_open',on_click=jump_doc,args=(doc,chosen));b.button('Autres documents de ce thème',key='map_doc_search',on_click=jump_search,args=(chosen,))
    # Compare all themes, not just the top list. Zero = no detected candidate.
    group_filter=st.selectbox('Domaine de comparaison',['Tous']+sorted({cm.domain(r['target']) for r in rows}),key='map_compare_group')
    filtered=[r for r in rows if group_filter=='Tous' or cm.domain(r['target'])==group_filter]
    df=pd.DataFrame(filtered);df['Thème']=df['target'].map(label);df['Document']=df['doc'].astype(str)
    wide=df.pivot(index='target',columns='Document',values=metric).sort_index()
    st.caption('Comparaison non filtrée des profils sur les mêmes thèmes, y compris les absences (zéro). Les lignes ne représentent pas une progression chronologique.')
    st.line_chart(wide,x_label='Identifiant thématique',y_label=METRIC[metric])
    st.dataframe(df[['doc','target','Thème','n','density','coverage','peak200','lift']].rename(columns={'doc':'ID','target':'Cible','n':'Occurrences','density':'Densité / 1 000','coverage':'Couverture (fraction)','peak200':'Pic 200','lift':'Surrepr. ×'}),hide_index=True,width='stretch')

def passage(db,root,meta,catalog,label,jump_doc,jump_search):
    st.subheader('Cartographie d’un passage original')
    h=st.session_state.get('mesh_history',[])
    ref=st.session_state.get('map_ref')
    if not ref and h:ref=h[-1]
    if not ref:st.info('Ouvrir un passage depuis la recherche, puis choisir « Cartographier ce passage ».');return
    doc,ref=mesh.resolve_reference(db,meta,json.dumps(ref));target=ref['target']
    p,_,_=svc.profile(db,doc,target);text=svc.local_text(root,p)
    starts=array.array('I',(m.start() for m in svc.WORD.finditer(text)))
    if len(starts)!=p['words']:raise ValueError('Nombre de mots non concordant.')
    mesh.verify_reference(ref,starts,text)
    first,end=ref['first'],ref['end'];local,spans=mesh.local_targets(db,doc,text,starts,first,end)
    known={r['target'] for r in catalog};local=[r for r in local if r['target'] in known]
    st.text(p['text_path']);st.caption(f'Mots {first+1}–{end} · {len(local)} cibles candidates · SHA-256 {p["sha256"]}')
    st.button('Revenir au passage original',key='map_passage_back',on_click=jump_doc,args=(doc,target,ref))
    kind=st.radio('Cibles affichées',('Tous','Thèmes','Lemmes','Notions'),horizontal=True,key='map_local_kind')
    limit=st.slider('Cibles maximum',4,24,16,key='map_local_limit')
    top=[r for r in local if kind=='Tous' or (kind=='Thèmes' and cm.THEME.fullmatch(r['target'])) or (kind=='Lemmes' and r['target'].startswith('lemma:')) or (kind=='Notions' and r['target'].startswith('notion:'))][:limit]
    if not top:st.info('Aucune cible dans cette catégorie.');return
    ids=[r['target'] for r in top];pairs=cm.local_links(spans,ids)
    def node_label(t):return 'Passage' if t=='passage' else label(t)
    nodes=cm.radial(dict(id='passage',n=0),[dict(id=r['target'],n=r['n']) for r in top],node_label,group,'n')
    show=st.checkbox('Liens entre cibles partageant une même étendue lexicale',value=False,key='map_local_shared')
    edges=[dict(a=r['a'],b=r['b'],weight=r['shared']) for r in pairs] if show else [dict(a='passage',b=r['target'],weight=r['n']) for r in top]
    st.caption('Le nœud central identifie le passage, sa taille est décorative.')
    st.caption('Liens = mêmes étendues lexicales (départs distincts par paire), et non relations sémantiques.' if show else 'Liens = nombre de départs distincts dans le passage.')
    clicked=chart(nodes,edges,'map_local_chart',metric='Occurrences',edge_metric='Départs partagés' if show else 'Occurrences')
    chosen=pick(nodes[1:],label,'map_local_pick',clicked)
    a,b=st.columns(2);a.button('Explorer cette cible dans le passage',key='map_local_open',on_click=jump_doc,args=(doc,chosen,ref));b.button('Rechercher dans tout le corpus',key='map_local_search',on_click=jump_search,args=(chosen,))
    a0,b0=ref['start_char'],ref['end_char'];marks=[r for r in spans if chosen in r['targets']]
    st.markdown(svc.highlighted(text,marks,a0,b0),unsafe_allow_html=True)
    st.dataframe(pd.DataFrame([{'Cible':label(r['target']),'Occurrences':r['n'],'Densité / 1 000':r['density']} for r in top]),hide_index=True,width='stretch')
    if show and pairs:st.dataframe(pd.DataFrame([{'A':label(r['a']),'B':label(r['b']),'Départs partagés':r['shared']} for r in pairs]),hide_index=True,width='stretch')

def render(db,root,meta,catalog,cal,label,jump_search,jump_cross,jump_doc):
    st.subheader('Cartographie des connaissances')
    if st.session_state.get('map_index')!=meta['index_version']:
        # Preserve a just-issued jump in the same validated index, reset stale references on index change.
        if 'map_index' in st.session_state:
            for k in ('map_ref','map_edge_cache','map_docs','map_focus','map_scope'):st.session_state.pop(k,None)
        st.session_state['map_index']=meta['index_version']
    view=st.radio('Échelle cartographique',VIEWS,horizontal=True,key='map_scope')
    if view=='Corpus':corpus(db,meta,catalog,label,jump_search,jump_cross)
    elif view=='Documents comparés':documents(db,catalog,cal,label,jump_doc,jump_search)
    else:passage(db,root,meta,catalog,label,jump_doc,jump_search)
