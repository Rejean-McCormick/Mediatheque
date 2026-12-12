"""Native relation explorer: candidates, not semantic assertions."""
from __future__ import annotations
import json
import pandas as pd
import streamlit as st
from . import textometry_relations as rel, textometry_map as cm, textometry_map_ui as map_ui, textometry_mesh as mesh, textometry_service as svc

VIEWS=('Communautés et relations','Chemins relationnels','Documents apparentés','Passages apparentés')

def jump_relation(view,doc=None,ref=None):
    st.session_state['mesh_view']='Relations'
    st.session_state['rel_scope']=view
    if doc is not None:st.session_state['rel_doc']=int(doc)
    if ref is not None:st.session_state['rel_ref']=dict(ref)
    st.session_state.pop('rel_result',None)


def relation_graph(db,meta,themes,label,view,jump_search,jump_cross):
    minimum=st.number_input('Blocs communs minimum',1,1000000,100,key='rel_min_blocks')
    lift=st.number_input('Surreprésentation minimale',1.,100.,1.1,step=.1,key='rel_min_lift')
    shrink=st.number_input('Pénalisation des faibles effectifs (blocs)',0,1000000,100,key='rel_shrink')
    st.caption('Poids = ln(lift) × blocs / (blocs + pénalisation). Seuils descriptifs ajustables, non tests de significativité. Les liens compilés exigent des départs distincts.')
    cached=st.session_state.get('rel_edges')
    if not cached or cached[0]!=meta['index_version']:
        cached=(meta['index_version'],cm.corpus_edges(db));st.session_state['rel_edges']=cached
    edges=rel.discriminant(cached[1],minimum,lift,shrink);st.metric('Liens retenus',len(edges))
    if view==VIEWS[0]:
        groups,q=rel.communities(themes,edges)
        st.metric('Communautés',len(groups));st.caption(f'Modularité pondérée : {q:.4f}. Fusion gloutonne déterministe, résolution 1. Les groupes isolés sont conservés. Ce classement ne modifie pas la charte.')
        st.dataframe(pd.DataFrame([{'Groupe':i+1,'Thèmes':len(g),'Membres':' · '.join(label(t) for t in g)} for i,g in enumerate(groups)]),hide_index=True,width='stretch')
        i=st.selectbox('Communauté',list(range(len(groups))),format_func=lambda i:f'{i+1} — {len(groups[i])} thèmes',key='rel_group')
        focus=st.selectbox('Thème de la communauté',groups[i],format_func=label,key='rel_group_theme_'+str(i))
        st.button('Cartographier ce thème',key='rel_group_map',on_click=map_ui.jump_map,kwargs={'view':'Corpus','theme':focus})
        st.button('Rechercher ce thème',key='rel_group_search',on_click=jump_search,args=(focus,))
        ranked=sorted(edges,key=lambda r:(-r['weight'],r['a'],r['b']))
        if ranked:
            st.subheader('Relations discriminantes')
            st.dataframe(pd.DataFrame([{'A':label(r['a']),'B':label(r['b']),'Blocs':r['blocks'],'Lift':r['lift'],'Poids':r['weight']} for r in ranked[:200]]),hide_index=True,width='stretch')
            pair=st.selectbox('Relation à explorer',list(range(min(200,len(ranked)))),format_func=lambda i:label(ranked[i]['a'])+' ↔ '+label(ranked[i]['b']),key='rel_edge_pick')
            e=ranked[pair];st.button('Croiser cette relation',key='rel_edge_cross',on_click=jump_cross,args=(e['a'],e['b']))
    else:
        a=st.selectbox('Thème de départ',themes,format_func=label,key='rel_from');b=st.selectbox('Thème d’arrivée',themes,index=min(1,len(themes)-1),format_func=label,key='rel_to')
        path,cost=rel.shortest_path(themes,edges,a,b)
        if not path:st.info('Aucun chemin sous ces filtres.');return
        st.subheader('Chemin de coût minimal');st.write(' → '.join(label(t) for t in path));st.caption(f'{len(path)-1} liens · coût {cost:.4f} (somme des inverses des poids). Aucun raisonnement causal ou doctrinal.')
        by={frozenset((r['a'],r['b'])):r for r in edges}
        if len(path)>1:
            pairs=list(zip(path,path[1:]));st.dataframe(pd.DataFrame([{'A':label(x),'B':label(y),'Blocs':by[frozenset((x,y))]['blocks'],'Lift':by[frozenset((x,y))]['lift'],'Poids':by[frozenset((x,y))]['weight']} for x,y in pairs]),hide_index=True,width='stretch')
            i=st.selectbox('Lien du chemin',list(range(len(pairs))),format_func=lambda i:label(pairs[i][0])+' ↔ '+label(pairs[i][1]),key='rel_path_edge');st.button('Croiser ce lien',key='rel_path_cross',on_click=jump_cross,args=pairs[i])
        t=st.selectbox('Thème du chemin',path,format_func=label,key='rel_path_node');st.button('Rechercher ce thème',key='rel_path_search',on_click=jump_search,args=(t,))


def show_results(rows,view,label,jump_doc):
    if not rows:st.info('Aucun résultat sous ces critères.');return
    table=[]
    for r in rows:
        item={'ID':r['id'],'Référence source':r['text_path'],'Similarité cosinus':r['score'],'Thèmes communs':r['shared'],'Contributions principales':' · '.join(label(t) for t in r['common'][:5])}
        if 'block' in r:item.update({'Bloc':r['block'],'Premier mot':r['first']+1,'Dernier mot':r['end']})
        table.append(item)
    st.dataframe(pd.DataFrame(table),hide_index=True,width='stretch')
    key='rel_result_'+('passage' if view==VIEWS[3] else 'doc')
    i=st.selectbox('Résultat à ouvrir',list(range(len(rows))),format_func=lambda i:f"{rows[i]['id']} · {rows[i]['score']:.4f} · {rows[i]['text_path']}"+(f" · bloc {rows[i]['block']}" if 'block' in rows[i] else ''),key=key)
    r=rows[i];target=st.selectbox('Thème commun à consulter',r['common'],format_func=label,key=key+'_theme_'+str(i))
    window=dict(first=r['first'],end=r['end']) if 'block' in r else None
    st.button('Ouvrir le résultat apparenté',key='rel_open_'+key,on_click=jump_doc,args=(r['id'],target,window))
    if view==VIEWS[2]:st.button('Prendre ce document comme nouveau départ',key='rel_reseed_doc',on_click=jump_relation,args=(VIEWS[2],r['id']))


def similarity(db,root,meta,catalog,label,view,jump_doc):
    st.caption('Cosinus sur les 128 thèmes : racine carrée des effectifs, pondération IDF facultative pour les documents et active pour les passages. Les thèmes absents valent zéro. Similarité lexicale, non sémantique.')
    passage=view==VIEWS[3]
    if passage:
        ref=st.session_state.get('rel_ref')
        if not ref:st.info('Depuis un passage original, cliquer sur « Trouver des passages apparentés ».');return
        doc,ref=mesh.resolve_reference(db,meta,json.dumps(ref));st.caption(f"Document {doc} · mots {ref['first']+1}–{ref['end']} · {label(ref['target'])}")
        st.button('Revenir au passage source',key='rel_source_back',on_click=jump_doc,args=(doc,ref['target'],ref))
    else:doc=st.number_input('ID du document de départ',min_value=1,step=1,key='rel_doc')
    minimum=st.number_input('Thèmes communs minimum',1,128,2,key='rel_shared_'+str(passage));limit=st.number_input('Nombre de résultats',1,200,50,key='rel_limit_'+str(passage))
    if passage:
        shortlist=st.number_input('Documents présélectionnés',1,100,40,key='rel_shortlist');minwords=st.number_input('Mots minimum par bloc',1,200,100,key='rel_minwords')
        st.caption('Recherche en deux étapes : tous les documents sont comparés au profil local, puis tous les blocs des documents présélectionnés sont classés. Le document source est exclu. Recherche non exhaustive des blocs du corpus.')
        fingerprint=(meta['index_version'],view,json.dumps(ref,sort_keys=True),minimum,limit,shortlist,minwords)
    else:
        weighting=st.radio('Pondération',('idf','uniform'),format_func={'idf':'IDF documentaire','uniform':'Uniforme'}.get,key='rel_weighting');fingerprint=(meta['index_version'],view,doc,minimum,limit,weighting)
    if st.button('Calculer les similarités',key='rel_calculate'):
        st.session_state.pop('rel_result',None)
        with st.spinner('Calcul des profils statistiques…'):
            if passage:
                prof,_,_=svc.profile(db,doc,ref['target']);text=svc.local_text(root,prof);_,starts=svc.occurrences(db,doc,ref['target'],text,prof['n']);mesh.verify_reference(ref,starts,text)
                local,_=mesh.local_targets(db,doc,text,starts,ref['first'],ref['end']);result=rel.passage_similarity(db,catalog,doc,{r['target']:r['n'] for r in local},int(shortlist),int(limit),int(minimum),int(minwords))
            else:result=rel.document_similarity(db,catalog,int(doc),int(limit),int(minimum),weighting)
            st.session_state['rel_result']=(fingerprint,result)
    cached=st.session_state.get('rel_result')
    if not cached or cached[0]!=fingerprint:return
    r=cached[1]
    if passage:st.caption(f"{r['compared_documents']} documents comparés · {r['shortlisted_documents']} présélectionnés · {r['blocks_scanned']} blocs examinés · {r['eligible_blocks']} éligibles")
    else:st.caption(f"{r['compared']} autres documents comparés · {r['themes']} dimensions · {r['source']['text_path']}")
    st.subheader('Résultats apparentés');show_results(r['results'],view,label,jump_doc)


def render(db,root,meta,catalog,label,jump_search,jump_cross,jump_doc):
    st.subheader('Intelligence relationnelle du mesh')
    if st.session_state.get('rel_index')!=meta['index_version']:
        if 'rel_index' in st.session_state:
            for k in ('rel_edges','rel_result','rel_ref'):st.session_state.pop(k,None)
        st.session_state['rel_index']=meta['index_version']
    view=st.radio('Exploration relationnelle',VIEWS,horizontal=True,key='rel_scope')
    themes=sorted(r['target'] for r in catalog if r['kind']=='theme')
    if view in VIEWS[:2]:relation_graph(db,meta,themes,label,view,jump_search,jump_cross)
    else:similarity(db,root,meta,catalog,label,view,jump_doc)
