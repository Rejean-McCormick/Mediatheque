"""Native structure explorer. Expensive corpus scans run only on submit."""
import json
import pandas as pd
import streamlit as st
from . import textometry_structure_search as ss, textometry_structure as structure, textometry_tei as tei, textometry_service as svc, textometry_mesh as mesh, textometry_map as cm, textometry_map_ui as map_ui

from . import textometry_structure_compare as sc, textometry_structure_compare_ui as compare_ui

MODES=('Explorer une œuvre','Recherche structurelle croisée',compare_ui.MODE)
SORTS={'frequency':'Fréquence minimale','density':'Densité minimale','lift':'Ratio interne minimal'}

def jump_structure(doc,path=None,passage=None,targets=()):
    # Callback from another view: the outer navigation widget is not yet instantiated.
    st.session_state['mesh_view']='Structure'
    queue_structure(doc,path,passage,targets)

def queue_structure(doc,path=None,passage=None,targets=()):
    # Internal transition: never write mesh_view, which may already be instantiated.
    st.session_state['str_mode']=MODES[0]
    st.session_state['str_pending']=(int(doc),path,passage,list(targets))

def choose_path(path):
    st.session_state['str_focus']=path

def render(db,root,meta,catalog,label,jump_doc):
    st.subheader('Intelligence structurelle')
    st.caption('Divisions TEI authentiques ; associations lexicales candidates, non preuve sémantique. Les divisions imbriquées ne sont pas additives.')
    if st.session_state.get('str_index')!=meta['index_version']:
        for k in ('str_result','str_focus','str_context','str_doc_loaded','str_chosen_targets'):
            st.session_state.pop(k,None)
        st.session_state['str_index']=meta['index_version']
    compare_ui.reset(meta)
    ref=st.session_state.pop('cmp_pending_open',None)
    # Already inside Structure; str_mode has not been instantiated in this run.
    if ref is not None:queue_structure(ref['doc'],ref['path'])
    pending=st.session_state.pop('str_pending',None)
    if pending:
        doc,path,passage,targets=pending
        st.session_state['str_doc']=doc;st.session_state['str_focus']=path;st.session_state['str_context']=passage;st.session_state['str_chosen_targets']=targets;st.session_state['str_doc_loaded']=doc
    mode=st.radio('Exploration structurelle',MODES,horizontal=True,key='str_mode')
    themes=[r['target'] for r in catalog if r['kind']=='theme']
    if mode==MODES[2]:
        compare_ui.render(db,root,meta,label);return
    if mode==MODES[1]:
        render_search(db,root,meta,themes,label);return
    doc=int(st.number_input('Identifiant du document',min_value=1,step=1,key='str_doc'))
    if st.session_state.get('str_doc_loaded')!=doc:
        st.session_state.update(str_doc_loaded=doc,str_focus=None,str_context=None,str_chosen_targets=[])
    row=db.execute('SELECT * FROM documents WHERE id=?',(doc,)).fetchone()
    if row is None:st.info('Document inconnu.');return
    d=dict(row)
    # Same receipt binding as v0.8, no network or manifest scan on rerun.
    from .textometry_tei_ui import bound
    receipt=bound(root,d,meta)
    if not receipt or receipt['status']!='parsed' or receipt['alignment'] not in structure.ALIGNED:st.info('Document sans alignement structurel admissible.');return
    ranges,pos=structure.prepare(db,root,d,receipt);aligned={s['path']:s for s in ranges}
    by,parents,children=ss.hierarchy(receipt['sections'])
    st.text(d['text_path']);st.caption(f'{len(by)} éléments structurels · {len(ranges)} plages admissibles')
    if not by:return
    passage=st.session_state.get('str_context')
    if passage:
        if passage.get('schema'):
            ref_doc,_=mesh.resolve_reference(db,meta,json.dumps(passage))
            if ref_doc!=doc:raise ValueError('Référence hors document')
            text=svc.local_text(root,d);starts,_=structure.token_offsets(text,d['words']);mesh.verify_reference(passage,starts,text)
        first,end=passage['first'],passage['end']
        if not 0<=first<end<=d['words']:raise ValueError('Passage hors document')
        full,partial=ss.context(ranges,first,end)
        st.caption(f'Passage demandé : mots {first+1}–{end} · {len(full)} divisions englobantes · {len(partial)} recouvrements partiels')
        options=full or partial
        if options:
            paths=[s['path'] for s in options]
            if st.session_state.get('str_focus') is None:st.session_state['str_focus']=paths[0]
            p=st.selectbox('Contexte éditorial (englobant si disponible)',paths,key='str_context_pick_'+str(doc)+'_'+str(first)+'_'+str(end))
            st.button('Explorer ce contexte',on_click=choose_path,args=(p,),key='str_context_open')
        else:st.info('Aucune division alignée ne couvre ce passage.')
    focus=st.session_state.get('str_focus')
    if focus not in by:focus=None
    if focus is not None:
        section=by[focus];parent=parents[focus];siblings=children[parent];i=siblings.index(focus)
        st.text(focus);st.caption(section.get('heading',''))
        cols=st.columns(3)
        cols[0].button('Parent',on_click=choose_path,args=(parent,),key='str_parent')
        cols[1].button('Précédente',on_click=choose_path,args=(siblings[max(0,i-1)],),disabled=i==0,key='str_prev')
        cols[2].button('Suivante',on_click=choose_path,args=(siblings[min(len(siblings)-1,i+1)],),disabled=i==len(siblings)-1,key='str_next')
        if focus in aligned:
            s=aligned[focus]
            ref=sc.reference(meta,d,receipt,s)
            st.button('Ajouter aux comparaisons',on_click=compare_ui.add,args=(ref,),key='cmp_add')
            st.caption(f"{len(st.session_state.get('cmp_refs',[]))} / 4 divisions sélectionnées")
            msg=st.session_state.pop('cmp_message',None)
            if msg:st.info(msg)
            st.button('Ouvrir les comparaisons',on_click=compare_ui.open_mode,key='cmp_go')
            prof=structure.profile(pos,s,d['words']);present=[r for r in prof if r['n']]
            st.caption(f'{s["end"]-s["first"]} mots · {len(present)} thèmes présents')
            st.dataframe(pd.DataFrame([{'Thème':label(r['target']),'Occurrences':r['n'],'Densité / 1000':r['density'],'Ratio interne':r['lift_rest']} for r in sorted(prof,key=lambda r:(-r['n'],r['target']))]),hide_index=True,width='stretch')
            if present:
                ts=[r['target'] for r in present];defaults=[t for t in st.session_state.get('str_chosen_targets',[]) if t in ts]
                t=st.selectbox('Thème à ouvrir',ts,index=ts.index(defaults[0]) if defaults else 0,format_func=label,key='str_highlight_'+str(doc)+'_'+focus)
                w=ss.window(s,pos,t,defaults)
                # Window is derived from verified positions; existing passage renderer checks text.
                st.button('Ouvrir une occurrence dans la division',on_click=jump_doc,args=(doc,t,w),key='str_open')
                pair_targets=st.multiselect('Cartographie locale : thèmes à comparer',ts,default=defaults[:8] if defaults else ts[:2],max_selections=8,format_func=label,key='str_pairs_'+str(doc)+'_'+focus)
                if len(pair_targets)>=2:
                    pairs=ss.local_pairs(pos,s,pair_targets)
                    st.caption('Co-présence dans la division, sans contrainte de proximité ; positions communes et positions distinctes sont différenciées.')
                    st.dataframe(pd.DataFrame(pairs),hide_index=True,width='stretch')
                    if st.checkbox('Afficher la carte de présence',key='str_graph_'+str(doc)+'_'+focus):
                        center='division';counts={r['target']:r['n'] for r in present}
                        nodes=cm.radial(dict(id=center,value=0),[dict(id=t,value=counts[t]) for t in pair_targets],lambda t:'Division' if t==center else label(t),map_ui.group,'value')
                        edges=[dict(a=center,b=t,weight=counts[t]) for t in pair_targets]
                        st.caption('Les liens indiquent la présence dans la division, et non des relations entre thèmes.')
                        map_ui.chart(nodes,edges,'str_graph_chart_'+str(doc)+'_'+focus,metric='Occurrences',edge_metric='Occurrences')
        else:st.info('Structure source conservée, mais sans plage de mots admissible.')
    kids=children.get(focus,[])
    st.caption(f'{len(kids)} enfants structurels directs (ancêtre enregistré le plus proche)')
    if kids:
        page=int(st.number_input('Page des enfants',1,(len(kids)+49)//50,key='str_child_page_'+str(doc)+'_'+str(focus))) if len(kids)>50 else 1
        shown=kids[(page-1)*50:page*50]
        st.dataframe(pd.DataFrame([{'Chemin':p,'Type':by[p]['tag'],'Aligné':p in aligned,'Titre':by[p].get('heading','')} for p in shown]),hide_index=True,width='stretch')
        p=st.selectbox('Enfant à explorer',shown,key='str_child_'+str(doc)+'_'+str(focus)+'_'+str(page))
        st.button('Explorer cet enfant',on_click=choose_path,args=(p,),key='str_child_open')

def render_search(db,root,meta,themes,label):
    with st.form('str_search_form'):
        targets=st.multiselect('Thèmes à retrouver ensemble',themes,max_selections=8,format_func=label,key='str_targets')
        scope=st.radio('Périmètre',('Corpus entier','Un document'),key='str_scope')
        doc=int(st.number_input('ID du document (si périmètre local)',min_value=1,step=1,key='str_search_doc'))
        tags=st.multiselect('Types TEI',ss.TAGS,default=ss.TAGS,key='str_tags')
        minimum=int(st.number_input('Minimum par thème',1,200,key='str_min'))
        words=int(st.number_input('Longueur minimale (mots)',1,1000000,key='str_words'))
        sort=st.selectbox('Classement',ss.SORTS,format_func=SORTS.get,key='str_sort')
        submit=st.form_submit_button('Rechercher dans les divisions')
    query=(meta['index_version'],tuple(targets),scope,doc if scope=='Un document' else None,tuple(tags),minimum,words,sort)
    if submit:
        st.session_state.pop('str_result',None)
        if len(targets)<2 or not tags:st.warning('Choisir au moins deux thèmes et un type TEI.');return
        docs=tei.plan(db,root,meta)
        if scope=='Un document':docs=[d for d in docs if d['id']==doc]
        if not docs:st.warning('Document inconnu.');return
        bar=st.progress(0.,text='Analyse des documents candidats')
        result=ss.search(db,root,docs,targets,tags,minimum,words,sort,progress=lambda i,n:bar.progress(i/n if n else 1.,text=f'{i}/{n} documents candidats'))
        bar.empty();st.session_state['str_result']=(query,result);st.session_state['str_result_page']=1
    cached=st.session_state.get('str_result')
    if not cached or cached[0]!=query:return
    r=cached[1];st.subheader(f"{r['matches']} divisions en intersection")
    st.caption(f"{r['examined']} / {r['candidates']} documents candidats examinés ; {r['matching_docs']} documents avec résultat ; {r['ranges']} plages filtrées ; {sum(r['excluded'].values())} candidats sans alignement ; {len(r['rows'])} meilleurs résultats conservés. {r['elapsed_seconds']} s.")
    st.caption('Chaque thème doit atteindre le minimum de positions de départ distinctes. Une position lexicalement ambiguë peut satisfaire plusieurs thèmes. Le ratio interne minimal est indéfini si un des ratios l’est.')
    if not r['complete']:st.error('Recherche incomplète : erreurs de contrôle. Ne pas interpréter les effectifs comme exhaustifs.')
    rows=r['rows']
    if not rows:return
    pages=(len(rows)+49)//50;page=int(st.number_input('Page des résultats',1,pages,key='str_result_page')) if pages>1 else 1
    shown=rows[(page-1)*50:page*50]
    st.dataframe(pd.DataFrame([{'ID':x['doc'],'Chemin TEI':x['path'],'Mots':x['words'],**x['counts'],'Densité minimale':x['density'],'Ratio minimal':x['lift']} for x in shown]),hide_index=True,width='stretch')
    idx=st.selectbox('Division à explorer',list(range(len(shown))),format_func=lambda i:f"{shown[i]['doc']} — {shown[i]['path']}",key='str_result_pick_'+str(page))
    x=shown[idx];st.button('Explorer la division trouvée',on_click=jump_structure,args=(x['doc'],x['path'],None,targets),key='str_result_open')
