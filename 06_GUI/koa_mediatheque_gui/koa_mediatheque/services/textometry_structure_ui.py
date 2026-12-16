"""Local structural profiles inside the existing source notice."""
import pandas as pd
import streamlit as st
from . import textometry_structure as structure

def render(db,root,d,receipt,section,kind,label):
    key='struct_'+str(d['id'])
    if not st.checkbox('Statistiques structurelles v0.9',key=key+'_show'):return
    st.subheader('Profil thématique de la division')
    st.caption('Occurrences par position de départ distincte et par thème, y compris les expressions qui commencent dans la division et se terminent au-delà. Les notions et lemmes ne sont pas agrégés aux thèmes.')
    ranges,positions=structure.prepare(db,root,d,receipt)
    selected=next((s for s in ranges if s['path']==section['path']),None)
    if selected is None:st.info('Élément sans plage de contenu admissible.');return
    rows=structure.profile(positions,selected,d['words'])
    st.text(selected['path']);st.caption(f"{selected['end']-selected['first']} mots · intervalle [{selected['first']}, {selected['end']}) · {len(rows)} thèmes · {sum(r['n']>0 for r in rows)} présents")
    st.caption('Spécificité descriptive : densité dans la division / densité dans le reste du document. Non définie si le reste est vide ou ne contient aucune occurrence. Aucun test de significativité.')
    sort=st.selectbox('Classer le profil',['Occurrences','Densité','Surreprésentation interne','Pic de 200 mots'],key=key+'_sort')
    col={'Occurrences':'n','Densité':'density','Surreprésentation interne':'lift_rest','Pic de 200 mots':'peak200'}[sort]
    rows.sort(key=lambda r:(r[col] is None,-(r[col] or 0),-r['n'],r['target']))
    st.dataframe(pd.DataFrame([{'Thème':label(r['target']),'Occurrences':r['n'],'Densité / 1000':r['density'],'Occurrences hors division':r['rest_n'],'Densité hors division':r['rest_density'],'Ratio interne':r['lift_rest'],'Reste sans occurrence':r['rest_zero'],'Attendu (uniforme)':r['expected'],'Pic ≤ 200 mots':r['peak200']} for r in rows]),hide_index=True,width='stretch')
    if not rows:return
    st.subheader('Progression éditoriale par type de division')
    t=st.selectbox('Thème de progression',list(positions),format_func=label,key=key+'_target')
    sections=[s for s in ranges if s['tag']==kind];total=len(sections)
    st.caption(f'{total} divisions alignées de type {kind} ; {structure.covered_words(sections)} mots couverts par leur union. Les lignes imbriquées ou superposées ne sont pas additives.')
    if not sections:return
    pages=(total+49)//50
    page=st.number_input('Page de progression',1,pages,key=key+'_page_'+kind) if pages>1 else 1
    result=structure.progression(positions[t],sections[(page-1)*50:page*50],d['words'])
    st.dataframe(pd.DataFrame([{'Chemin TEI':r['path'],'Premier mot':r['first'],'Fin exclusive':r['end'],'Mots':r['words'],'Occurrences':r['n'],'Densité / 1000':r['density'],'Ratio interne':r['lift_rest']} for r in result]),hide_index=True,width='stretch')
    st.bar_chart(pd.DataFrame({'Division':list(range((page-1)*50+1,(page-1)*50+1+len(result))),'Densité / 1000':[r['density'] for r in result]}).set_index('Division'))
