"""Bibliographic exploration integrated into the native Textometrie view."""
from __future__ import annotations
import math
import pandas as pd
import streamlit as st
from . import textometry_bibliography as bib, textometry_relations as rel, textometry_relations_ui as rel_ui, textometry_map_ui as map_ui

from . import textometry_tei_ui as tei_ui

VIEWS=('Catalogue','Groupes et profils','Familles et comparaison textuelle','Chronologie','Sources TEI')
FIELDS={'Attributions candidates':'author_key','Œuvres candidates':'work_key','Collections sources':'collection','Genres de collection':'genre','Siècles de composition documentés':'period'}

def jump_bib(doc):
    st.session_state['mesh_view']='Bibliographie';st.session_state['bib_scope']='Catalogue';st.session_state['bib_focus']=int(doc);st.session_state['bib_query']='';st.session_state['bib_collection']='Toutes';st.session_state['bib_page']=1

def display_doc(db,r,label,jump_doc,root=None,meta=None):
    st.subheader('Notice documentaire');st.text(r['title']);st.text('Attribution : '+(r['author'] or bib.UNKNOWN));st.text('Édition / complément du fichier : '+(r['edition'] or bib.UNKNOWN));st.caption('Méthode : '+r['method']+' · '+r['collection']+' · '+r['genre'])
    if r['flags']:st.warning(' ; '.join(r['flags']))
    st.caption('Date de composition : '+str(r['date'] if r['date'] is not None else bib.UNKNOWN)+' · mentions de dates dans le titre : '+(', '.join(r['date_hints']) or 'aucune'))
    if r['evidence']:st.text('Justificatif de révision : '+r['evidence'])
    for k in ('text_path','reference_id','sha256','source_url','text_url','raw_url','attribution','rights','redistribution'):st.text(k+' : '+str(r[k]))
    ts=[v[0] for v in db.execute("SELECT p.target FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE p.doc=? AND t.kind='theme' ORDER BY p.n DESC,p.target",(r['id'],))]
    if ts:
        target=st.selectbox('Thème à ouvrir',ts,format_func=label,key='bib_target_'+str(r['id']))
        st.button('Ouvrir le profil et ses passages',key='bib_open',on_click=jump_doc,args=(r['id'],target,None))
    st.button('Cartographie du document',key='bib_map',on_click=map_ui.jump_map,args=('Documents comparés',r['id']))
    st.button('Documents apparentés',key='bib_related',on_click=rel_ui.jump_relation,args=('Documents apparentés',r['id']))
    if root is not None:tei_ui.notice(db,root,meta,r,label,jump_doc)

def table(rows):
    return pd.DataFrame([{'ID':r['id'],'Titre candidat':r['title'],'Attribution candidate':r['author'] or bib.UNKNOWN,'Collection':r['collection'],'Mots':r['words'],'Année documentée':str(r['date']) if r['date'] is not None else '', 'Méthode':r['method']} for r in rows])

def group_label(field,k,rows):
    if field=='work_key':return rows[0]['title']+' — '+rows[0]['author']
    if field=='author_key':return rows[0]['author']
    return str(k)

def render(db,root,meta,catalog,label,jump_search,jump_doc,review_path):
    rows=bib.metadata(db,review_path);stats=bib.summary(rows);by={r['id']:r for r in rows}
    st.caption('Attributions et titres candidats dérivés des noms de fichiers. Les rôles auteur, traducteur, éditeur et destinataire ne sont pas résolus. Les groupes ne fusionnent aucun document. Les genres désignent des collections sources, pas une classification doctrinale.')
    cols=st.columns(4)
    for c,k,n in zip(cols,('documents','author_labels','author_groups','dated'),('Documents','Attributions extraites','Libellés groupés','Dates documentées')):c.metric(n,stats[k])
    scope=st.radio('Exploration bibliographique',VIEWS,horizontal=True,key='bib_scope')
    if scope=='Sources TEI':
        tei_ui.catalogue(root,meta,rows,jump_bib);return
    if scope=='Catalogue':
        q=st.text_input('Rechercher un titre, une attribution ou une référence',key='bib_query');coll=st.selectbox('Collection',['Toutes']+sorted({r['collection'] for r in rows}),key='bib_collection')
        terms=bib.key(q).split();matched=[r for r in rows if (coll=='Toutes' or r['collection']==coll) and all(t in bib.key(' '.join([r['title'],r['author'],r['reference_id'],r['text_path']])) for t in terms)]
        focus=st.session_state.pop('bib_focus',None)
        st.subheader(f'{len(matched)} notices candidates')
        if focus in by and any(r['id']==focus for r in matched):
            i=next(i for i,r in enumerate(matched) if r['id']==focus);st.session_state['bib_page']=i//50+1;st.session_state['bib_pick']=focus
        if not matched:return
        fp=(q,coll);pages=math.ceil(len(matched)/50)
        if st.session_state.get('bib_filter')!=fp:
            st.session_state['bib_filter']=fp
            if focus is None:st.session_state['bib_page']=1;st.session_state.pop('bib_pick',None)
        if not 1<=st.session_state.get('bib_page',1)<=pages:st.session_state['bib_page']=1
        p=st.number_input('Page bibliographique',1,pages,key='bib_page') if pages>1 else 1
        displayed=matched[(p-1)*50:p*50];options=[r['id'] for r in displayed]
        if st.session_state.get('bib_pick') not in options:st.session_state.pop('bib_pick',None)
        st.dataframe(table(displayed),hide_index=True,width='stretch')
        doc=st.selectbox('Notice à ouvrir',options,format_func=lambda i:f'{i} — {by[i]["title"]}',key='bib_pick');display_doc(db,by[doc],label,jump_doc,root,meta);return
    if scope=='Chronologie':
        st.caption('Seules les dates de composition explicitement renseignées dans la révision locale alimentent cette chronologie. Une année dans un titre ou dans un nom d’édition ne date pas le texte.')
        dated=[r for r in rows if r['date'] is not None]
        st.metric('Dates de composition renseignées',len(dated))
        if dated:st.dataframe(pd.DataFrame([{'Siècle':k,'Documents':len(rs),'Mots':sum(r['words'] for r in rs)} for k,rs in sorted(bib.groups(dated,'period'),key=lambda g:min(r['date'] for r in g[1]))]),hide_index=True,width='stretch')
        else:st.info('Aucune date de composition documentée dans les données locales actuelles.')
        hints=[r for r in rows if r['date_hints']];st.subheader('Mentions de dates à vérifier');st.caption(f'{len(hints)} documents. Ce ne sont pas des dates de composition.')
        st.dataframe(pd.DataFrame([{'ID':r['id'],'Titre':r['title'],'Mentions':' | '.join(r['date_hints'])} for r in hints]),hide_index=True,width='stretch');return
    if scope=='Groupes et profils':
        mode=st.radio('Regrouper par',list(FIELDS),key='bib_group_field');field=FIELDS[mode];gs=bib.groups(rows,field)
        if field=='period':gs=[(k,rs) for k,rs in gs if k!=bib.UNKNOWN]
        if not gs:st.info('Aucun groupe documenté.');return
        labels={i:group_label(field,k,rs)+f' ({len(rs)} documents)' for i,(k,rs) in enumerate(gs)}
        st.caption(f'{len(gs)} groupes. Densités calculées sur tous les mots du groupe ; absences comprises. Plusieurs éditions/fragments peuvent influer sur les résultats.')
        selected=st.multiselect('Comparer jusqu’à quatre groupes',list(labels),default=[0],max_selections=4,format_func=labels.get,key='bib_groups_'+field)
        if not selected:return
        if st.button('Calculer les profils des groupes',key='bib_compute'):
            mat=rel.document_matrix(db,catalog);profiles=[bib.aggregate(db,catalog,gs[i][1],mat) for i in selected];st.session_state['bib_profiles']=(meta['index_version'],field,[(gs[i][0],tuple(r['id'] for r in gs[i][1])) for i in selected],profiles)
        cache=st.session_state.get('bib_profiles');fingerprint=(meta['index_version'],field,[(gs[i][0],tuple(r['id'] for r in gs[i][1])) for i in selected])
        if cache and cache[:3]==fingerprint:
            profiles=cache[3];measure=st.radio('Mesure comparative',('density','n','coverage','lift'),format_func={'density':'Densité / 1 000','n':'Occurrences','coverage':'Part des documents','lift':'Surreprésentation'}.get,key='bib_measure')
            df=pd.DataFrame({labels[i]:{label(r['target']):r[measure] for r in p['profiles']} for i,p in zip(selected,profiles)});st.subheader('Comparaison des profils');st.dataframe(df,width='stretch');st.bar_chart(df.loc[df.max(axis=1).nlargest(20).index]);st.caption('Graphique : 20 thèmes ayant la plus forte valeur dans au moins un groupe. Tableau : tous les thèmes.')
            t=st.selectbox('Thème du groupe',[r['target'] for r in profiles[0]['profiles']],format_func=label,key='bib_group_theme');st.button('Rechercher ce thème dans le corpus',key='bib_group_search',on_click=jump_search,args=(t,))
        group=st.selectbox('Documents du groupe',selected,format_func=labels.get,key='bib_members_'+field);members=gs[group][1];st.dataframe(table(members[:100]),hide_index=True,width='stretch');st.caption('Les 100 premières notices sont affichées ; toutes sont sélectionnables.')
        doc=st.selectbox('Ouvrir une notice du groupe',[r['id'] for r in members],format_func=lambda i:f'{i} — {by[i]["title"]}',key='bib_member_'+field+'_'+str(group));st.button('Voir la notice',key='bib_member_open',on_click=jump_bib,args=(doc,));return
    gs=[(k,rs) for k,rs in bib.groups(rows,'work_key') if len(rs)>1];st.subheader('Familles d’œuvres candidates');st.caption(f'{len(gs)} regroupements par libellé de titre et attribution (marqueurs d’édition connus retirés). Aucun rapprochement ne prouve une identité d’œuvre ni un doublon.')
    if gs:
        i=st.selectbox('Famille candidate',list(range(len(gs))),format_func=lambda i:group_label('work_key',*gs[i])+f' ({len(gs[i][1])})',key='bib_family');members=gs[i][1];st.dataframe(table(members),hide_index=True,width='stretch');options=[r['id'] for r in members]
    else:options=list(by)
    all_docs=st.checkbox('Comparer deux documents quelconques',key='bib_any_pair');options=list(by) if all_docs else options
    if len(options)<2:return
    a=st.selectbox('Document A',options,format_func=lambda i:f'{i} — {by[i]["title"]}',key='bib_a_'+str(options[0]));b=st.selectbox('Document B',[i for i in options if i!=a],format_func=lambda i:f'{i} — {by[i]["title"]}',key='bib_b_'+str(a));st.caption('Comparaison exacte des ensembles de suites de cinq mots (casse neutralisée, accents conservés) ; maximum 500 000 mots par texte. Ce test local ne parcourt pas toutes les paires du corpus.')
    if st.button('Comparer les textes locaux',key='bib_compare'):
        st.session_state['bib_comparison']=(meta['index_version'],a,b,bib.compare_texts(db,root,a,b))
    result=st.session_state.get('bib_comparison');
    if result and result[:3]==(meta['index_version'],a,b):
        st.subheader('Recouvrement textuel');st.json(result[3]);st.caption('Jaccard : intersection / union. Containment A/B : part des suites de chaque texte retrouvée dans l’autre. Valeurs descriptives ; aucune fusion automatique.')
    st.button('Ouvrir la notice A',key='bib_compare_open',on_click=jump_bib,args=(a,))
