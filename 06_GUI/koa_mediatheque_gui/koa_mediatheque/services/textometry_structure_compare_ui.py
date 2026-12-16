"""Editorial selection, comparison and related-division navigation."""
import json
import pandas as pd
import streamlit as st
from . import textometry_structure_compare as sc, textometry_tei as tei, textometry_structure_search as ss

MODE='Comparaisons et références éditoriales'

def reset(meta):
    if st.session_state.get('cmp_index')!=meta['index_version']:
        for k in ('cmp_refs','cmp_result','cmp_related','cmp_message','cmp_pending_open','cmp_source'):st.session_state.pop(k,None)
        st.session_state['cmp_index']=meta['index_version']

def add(ref):
    refs=st.session_state.get('cmp_refs',[])
    if ref in refs:st.session_state['cmp_message']='Division déjà sélectionnée.';return
    if len(refs)>=4:st.session_state['cmp_message']='Sélection pleine : retirer une division avant d’ajouter.';return
    st.session_state['cmp_refs']=refs+[ref];st.session_state['cmp_message']='Division ajoutée.'
    st.session_state.pop('cmp_result',None);st.session_state.pop('cmp_related',None)

def remove(i):
    refs=st.session_state.get('cmp_refs',[]);st.session_state['cmp_refs']=refs[:i]+refs[i+1:];st.session_state['cmp_source']=0
    st.session_state.pop('cmp_result',None);st.session_state.pop('cmp_related',None)

def open_mode():st.session_state['str_mode']=MODE

def dumps(obj):return json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)

def render(db,root,meta,label):
    reset(meta);st.subheader('Comparaisons et références éditoriales')
    st.caption('Sélection de 1 à 4 divisions. Les références JSON contiennent seulement des identifiants, chemins, positions et empreintes ; aucun texte original.')
    msg=st.session_state.pop('cmp_message',None)
    if msg:st.info(msg)
    docs={d['id']:d for d in tei.plan(db,root,meta)}
    uploaded=st.file_uploader('Réimporter une sélection JSON',type=['json'],key='cmp_upload')
    if uploaded is not None and st.button('Vérifier et charger la sélection',key='cmp_import'):
        try:
            refs=sc.import_bundle(uploaded.getvalue());cache={}
            for r in refs:sc.resolve(db,root,meta,r,docs,cache)
            st.session_state['cmp_refs']=refs;st.session_state['cmp_source']=0;st.session_state.pop('cmp_result',None);st.session_state.pop('cmp_related',None)
        except (ValueError,TypeError,KeyError,OSError) as e:st.error(f'Sélection refusée : {type(e).__name__}')
    refs=st.session_state.get('cmp_refs',[])
    st.caption(f'{len(refs)} / 4 divisions sélectionnées. Ajouter depuis Explorer une œuvre.')
    if not refs:return
    for i,r in enumerate(refs):
        st.text(f"{i+1}. Document {r['doc']} · {r['tag']} · mots {r['first']+1}–{r['end']}")
        st.text(r['path'])
        c=st.columns(2)
        # Revalidate before jumping, not just the claimed path in an imported file.
        if c[0].button('Vérifier et rouvrir',key='cmp_open_'+str(i)):
            try:
                sc.resolve(db,root,meta,r,docs);st.session_state['cmp_pending_open']=r
                st.rerun()
            except (ValueError,TypeError,KeyError,OSError):st.error('Référence périmée ou incompatible.')
        c[1].button('Retirer',key='cmp_remove_'+str(i),on_click=remove,args=(i,))
    st.download_button('Exporter les références JSON',dumps(sc.bundle(refs)),file_name='koa-editorial-selection.json',mime='application/json',key='cmp_export_refs')
    weight=st.radio('Pondération',('idf','uniform'),format_func=lambda x:'IDF documentaire' if x=='idf' else 'Uniforme',key='cmp_weight')
    st.caption('Cosinus sur racine carrée des effectifs, pondérée par IDF documentaire (facultatif). Un profil vide n’a pas de cosinus défini. La densité est calculée séparément.')
    query=(refs,weight)
    if len(refs)>=2 and st.button('Comparer les divisions',key='cmp_run'):
        st.session_state.pop('cmp_result',None)
        try:st.session_state['cmp_result']=(query,sc.compare(db,root,meta,docs,refs,weight))
        except (ValueError,TypeError,KeyError,OSError):st.error('Comparaison refusée : vérifier les références et données locales.')
    cached=st.session_state.get('cmp_result')
    if cached and cached[0]==query:
        r=cached[1];st.dataframe(pd.DataFrame(r['pairs']),hide_index=True,width='stretch')
        st.caption('Écart de densité = maximum moins minimum entre les divisions. Les profils absents sont inclus.')
        rows=[]
        for x in sorted(r['profiles'],key=lambda x:(-x['spread'],x['target'])):
            row={'Thème':label(x['target']),'Écart de densité':x['spread'],'Divisions avec thème':x['present']}
            for i,(n,density) in enumerate(zip(x['counts'],x['densities']),1):row.update({f'N {i}':n,f'Densité {i}':density})
            rows.append(row)
        st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        st.download_button('Exporter la comparaison JSON',dumps(r),file_name='koa-editorial-comparison.json',mime='application/json',key='cmp_export_compare')
    st.subheader('Divisions apparentées')
    st.caption('Recherche non exhaustive sur le corpus : classement documentaire global puis analyse exacte de toutes les divisions filtrées dans les documents présélectionnés. Le document source est exclu.')
    with st.form('cmp_related_form'):
        i=st.selectbox('Division de départ',list(range(len(refs))),format_func=lambda i:f"{i+1} — document {refs[i]['doc']}",key='cmp_source')
        tags=st.multiselect('Types TEI apparentés',ss.TAGS,default=ss.TAGS,key='cmp_tags')
        words=int(st.number_input('Longueur minimale (mots)',1,1000000,100,key='cmp_words'))
        minimum=int(st.number_input('Thèmes communs minimum',1,128,2,key='cmp_min'))
        doc_limit=int(st.number_input('Documents présélectionnés au maximum',1,100,40,key='cmp_doc_limit'))
        submit=st.form_submit_button('Rechercher les divisions apparentées')
    q=(refs[i],tuple(tags),words,minimum,doc_limit,weight)
    if submit:
        st.session_state.pop('cmp_related',None);bar=st.progress(0.,text='Classement documentaire')
        try:st.session_state['cmp_related']=(q,sc.related(db,root,meta,docs,refs[i],tags,words,minimum,doc_limit,weighting=weight,progress=lambda j,n:bar.progress(j/n if n else 1.,text=f'{j}/{n} documents présélectionnés')))
        except (ValueError,TypeError,KeyError,OSError):st.error('Recherche refusée : vérifier la division source et les filtres.')
        finally:bar.empty()
    cached=st.session_state.get('cmp_related')
    if not cached or cached[0]!=q:return
    r=cached[1];st.caption(f"{r['compared_documents']} documents comparés ; {r['shortlisted_documents']} présélectionnés ; {r['scanned_documents']} analysés ; {sum(r['excluded'].values())} exclus ; {r['ranges']} divisions filtrées ; {r['matches']} résultats ; {len(r['results'])} conservés.")
    if not r['complete']:st.error('Recherche incomplète : anomalies locales.')
    rows=r['results']
    if not rows:return
    st.dataframe(pd.DataFrame([{'ID':x['reference']['doc'],'Chemin TEI':x['reference']['path'],'Mots':x['words'],'Cosinus':x['score'],'Thèmes communs':x['shared']} for x in rows]),hide_index=True,width='stretch')
    j=st.selectbox('Division apparentée à explorer',list(range(len(rows))),format_func=lambda i:f"{rows[i]['reference']['doc']} — {rows[i]['reference']['path']}",key='cmp_related_pick')
    ref=rows[j]['reference']
    if st.button('Vérifier et ouvrir la division apparentée',key='cmp_related_open'):
        try:sc.resolve(db,root,meta,ref,docs);st.session_state['cmp_pending_open']=ref;st.rerun()
        except (ValueError,TypeError,KeyError,OSError):st.error('Référence périmée ou incompatible.')
    st.download_button('Exporter les similarités JSON',dumps(r),file_name='koa-editorial-related.json',mime='application/json',key='cmp_export_related')
