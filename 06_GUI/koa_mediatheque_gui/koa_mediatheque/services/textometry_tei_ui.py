"""Local TEI evidence, source catalogue, and verified section navigation."""
import array, urllib.parse
import pandas as pd
import streamlit as st
from . import textometry_tei as tei,textometry_service as svc
from . import textometry_structure_ui as structure_ui
from . import textometry_structure_search_ui as str_ui

def bound(root,r,meta):
    d=dict(r);prefix=tei.BASE+'blob/'+tei.REV+'/'
    if not d['raw_url'].startswith(prefix):return None
    d.update(raw_path=urllib.parse.unquote(d['raw_url'][len(prefix):]),index_version=meta['index_version'])
    return tei.read_receipt(root,d)

def open_section(root,prof,a,target,jump_doc):
    text=svc.local_text(root,prof);starts=array.array('I',(m.start() for m in svc.WORD.finditer(text)))
    i,j=a['first'],a['end']
    if len(starts)!=prof['words'] or not 0<=i<j<=len(starts) or starts[i]!=a['start_char'] or (starts[j] if j<len(starts) else len(text))!=a['end_char']:raise ValueError('Division incompatible')
    end=min(i+200,j);jump_doc(prof['id'],target,dict(first=i,end=end,start_char=starts[i],end_char=starts[end] if end<len(starts) else len(text)))

def notice(db,root,meta,r,label,jump_doc):
    with st.expander('Métadonnées et divisions TEI (source originale)'):
        if not st.checkbox('Consulter le XML enrichi',key='tei_show_'+str(r['id'])):return
        x=bound(root,r,meta)
        if x is None:st.info('XML non acquis : lancer le module TEI.');return
        st.caption('Assertion du document source, distincte de la révision bibliographique humaine. Aucune fusion d’identités.')
        st.text('Révision XML : '+x['raw_revision']);st.text('SHA-256 XML : '+x['raw_sha256']);st.text(x['raw_url'])
        if x['status']!='parsed':st.warning('XML conservé, extraction non terminée : '+x['status']);return
        st.text('Titres TEI : '+(' | '.join(x['titles']) or 'Non renseigné'));st.text('Auteurs titleStmt : '+(' | '.join(x['authors']) or 'Non renseigné'))
        facts=x['facts'];st.caption('Les dates restent des assertions sources : chemin XML et attributs distinguent les contextes. Aucun siècle de composition n’est attribué automatiquement.')
        if facts:
            field=st.selectbox('Champs TEI',['Tous']+sorted({a['field'] for a in facts}),key='tei_field_'+str(r['id']))
            fs=[a for a in facts if field=='Tous' or a['field']==field];st.dataframe(pd.DataFrame([{'Champ':a['field'],'Valeur':a['value'],'Chemin':a['path'],'Attributs':str(a['attributes'])} for a in fs]),hide_index=True,width='stretch')
        st.subheader('Divisions XML');st.caption(f"Alignement : {x['alignment']} · {len(x['sections'])} éléments structurels (premier corps XML)")
        if x['alignment'] in ('exact_substring','exact_insertion','exact_xml_prefix'):st.caption('Alignement raffiné : seules les plages de mots vérifiées sont navigables ; les divisions traversant une divergence ne sont pas rattachées.')
        if x['body_count']>1:st.warning('Plusieurs corps détectés ; seul le premier corps correspondant à la méthode d’extraction est cartographié.')
        if not x['sections']:return
        tags=sorted({a['tag'] for a in x['sections']});kind=st.selectbox('Type de division',tags,key='tei_kind_'+str(r['id']));ss=[a for a in x['sections'] if a['tag']==kind]
        pages=(len(ss)+49)//50;page=st.number_input('Page des divisions',1,pages,1,key='tei_page_'+str(r['id'])+'_'+kind) if pages>1 else 1;shown=ss[(page-1)*50:page*50]
        st.dataframe(pd.DataFrame([{'Chemin':a['path'],'Titre':a['heading'],'Attributs':str(a['attributes']),'Alignement':a.get('mapping','non aligné'),'Premier mot (base 0)':a.get('first',a.get('anchor_word')),'Fin exclusive':a.get('end')} for a in shown]),hide_index=True,width='stretch')
        selectable=[i for i,a in enumerate(shown) if a.get('mapping')=='range']
        if x['alignment'] not in ('exact_whitespace','exact_substring','exact_insertion','exact_xml_prefix') or not selectable:return
        i=st.selectbox('Division alignée',selectable,format_func=lambda i:shown[i]['path']+' '+shown[i]['heading'],key=f'tei_section_{r["id"]}_{kind}_{page}');a=shown[i]
        prof=dict(db.execute('SELECT * FROM documents WHERE id=?',(r['id'],)).fetchone())
        structure_ui.render(db,root,prof,x,a,kind,label)
        st.button('Explorer la hiérarchie de cette division',key='str_from_tei_'+str(r['id']),on_click=str_ui.jump_structure,args=(r['id'],a['path']))
        targets=[v[0] for v in db.execute("SELECT p.target FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE p.doc=? AND t.kind='theme' ORDER BY p.n DESC,p.target",(r['id'],))]
        if targets:
            t=st.selectbox('Cible à surligner (peut être absente de cette division)',targets,format_func=label,key='tei_target_'+str(r['id']))
            st.button('Ouvrir les 200 premiers mots de la division',key='tei_open_'+str(r['id']),on_click=open_section,args=(root,prof,a,t,jump_doc))

def catalogue(root,meta,rows,jump_bib):
    path=tei.store(root)/'catalog.json';st.caption('Catalogue des assertions TEI extraites localement. Le catalogue candidat et les révisions humaines v0.7 ne sont pas remplacés.')
    if not path.is_file():st.info('Aucun enrichissement TEI local. Exécuter Plan, Pilot, puis Build.');return
    x=tei.load(path)
    if x['version']!=tei.VERSION or x['index_version']!=meta['index_version']:raise ValueError('Catalogue TEI incompatible')
    st.json(x['report']);by={r['reference_id']:r for r in rows};q=st.text_input('Recherche titre ou auteur TEI',key='tei_query').casefold().split()
    # Only source records that match current document identities are shown.
    rs=[r for r in x['rows'] if r['reference_id'] in by and r['text_sha256']==by[r['reference_id']]['sha256'] and all(t in ' '.join(r['titles']+r['authors']).casefold() for t in q)]
    st.caption(f'{len(rs)} notices XML disponibles pour cette recherche')
    if not rs:return
    pages=(len(rs)+49)//50;page=st.number_input('Page TEI',1,pages,1,key='tei_catalog_page_'+str(len(rs))) if pages>1 else 1;shown=rs[(page-1)*50:page*50]
    st.dataframe(pd.DataFrame([{'ID':by[r['reference_id']]['id'],'Titres TEI':' | '.join(r['titles']),'Auteurs TEI':' | '.join(r['authors']),'État':r['status'],'Alignement':r['alignment'],'Divisions alignées':r['mapped']} for r in shown]),hide_index=True,width='stretch')
    doc=st.selectbox('Ouvrir une notice TEI',[by[r['reference_id']]['id'] for r in shown],key='tei_catalog_doc_'+str(page)+'_'+str(shown[0]['reference_id']));st.button('Voir la notice source',key='tei_catalog_open',on_click=jump_bib,args=(doc,))
