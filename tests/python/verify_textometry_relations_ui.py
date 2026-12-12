"""Local Windows validation, no original text in the diagnostic."""
from __future__ import annotations
import argparse, json, math, os, pathlib, sys, traceback, collections


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--instance',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);args=ap.parse_args()
    engine=pathlib.Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';instance=args.instance.resolve();page=gui/'pages/09_Textometrie.py'
    sys.path.insert(0,str(gui));os.chdir(gui)
    os.environ.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(instance),STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    from koa_mediatheque.services import textometry_service as svc,textometry_map as cm,textometry_relations as rel,textometry_mesh as mesh
    config.set_option('server.address','127.0.0.1')
    report={'version':'0.6','checks':[],'errors':[],'browser_clicks_tested':False}
    phase='data'
    def check(name,condition):
        report['checks'].append({'name':name,'ok':bool(condition)});print(name,'OK' if condition else 'ERROR',flush=True)
        if not condition:raise AssertionError(name)
    def run(at):
        at.run()
        if len(at.exception) or len(at.error):raise RuntimeError('AppTest error; inspect local console.')
        return at
    def start():
        at=run(AppTest.from_file(str(page),default_timeout=180));at.checkbox(key='txt_rights').check();return run(at)
    dbpath=instance/'01_DB/thematic-local-la.sqlite'
    try:
        with svc.connection(dbpath) as db:
            meta,_=svc.validate(db);catalog=svc.catalog(db);edges=cm.corpus_edges(db);themes=sorted(r['target'] for r in catalog if r['kind']=='theme');selected=rel.discriminant(edges,100,1.1,100);groups,q=rel.communities(themes,selected)
            report.update(index_version=meta['index_version'],links=len(selected),community_sizes=[len(g) for g in groups],modularity=q)
            check('Partition complète',sorted(t for g in groups for t in g)==themes and len(themes)==128)
            check('Poids des relations',len(selected)==3093 and all(math.isclose(e['weight'],math.log(e['lift'])*e['blocks']/(e['blocks']+100),rel_tol=1e-12) for e in selected))
            check('Communautés déterministes',groups==rel.communities(themes[::-1],selected[::-1])[0] and sorted(map(len,groups))==[38,42,48])
            path,cost=rel.shortest_path(themes,selected,'T01.01','T16.08');report['path']=path
            check('Chemin de coût minimal',path==['T01.01','T13.04','T16.08'] and math.isclose(cost,4.078409109607741,rel_tol=1e-12))
            ts,docs,mat=rel.document_matrix(db,catalog)
            check('Matrice documentaire',mat.shape==(8714,128) and list(ts)==themes)
            totals={t:int(n) for t,n in db.execute("SELECT p.target,sum(p.n) FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE t.kind='theme' GROUP BY p.target")}
            check('Totaux matriciels conformes à SQLite',all(int(mat[:,i].sum())==totals[t] for i,t in enumerate(ts)))
            expected=rel.document_similarity(db,catalog,2721,50,2,'idf')
            # Independent plain-Python cosine ranking from SQL counts, without NumPy.
            counts=collections.defaultdict(dict)
            for d,t,n in db.execute("SELECT p.doc,p.target,p.n FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE t.kind='theme'"):counts[d][t]=n
            idf={t:1+math.log((len(docs)+1)/(1+sum(t in m for m in counts.values()))) for t in ts}
            def vector(m):return {t:math.sqrt(n)*idf[t] for t,n in m.items()}
            query=vector(counts[2721]);qn=math.sqrt(sum(x*x for x in query.values()));rank=[]
            for d,m in counts.items():
                common=set(query)&set(m)
                if d==2721 or len(common)<2:continue
                v=vector(m);score=sum(query[t]*v[t] for t in common)/(qn*math.sqrt(sum(x*x for x in v.values())))
                rank.append((min(1.,score),len(common),d))
            rank.sort(key=lambda x:(-x[0],-x[1],x[2]));scores={d:s for s,n,d in rank}
            # Near ties may have different floating-point ordering, so validate score and cutoff.
            check('Similarité documentaire indépendante',len(expected['results'])==50 and all(math.isclose(x['score'],scores[x['id']],rel_tol=1e-12) and x['score']>=rank[49][0]-1e-12 for x in expected['results']))
        phase='communities';at=start();at.radio(key='mesh_view').set_value('Relations');run(at)
        check('Communautés dans l’interface',any(x.label=='Communautés' and int(x.value)==len(groups) for x in at.metric))
        at.button(key='rel_group_map').click();run(at);check('Communauté vers cartographie',at.radio(key='mesh_view').value=='Cartographie')
        at.radio(key='mesh_view').set_value('Relations');run(at);at.radio(key='rel_scope').set_value('Chemins relationnels');run(at);at.selectbox(key='rel_from').set_value('T01.01');at.selectbox(key='rel_to').set_value('T16.08');run(at)
        check('Chemin dans l’interface',any(x.value=='Chemin de coût minimal' for x in at.subheader))
        at.button(key='rel_path_cross').click();run(at);check('Chemin vers intersection',set(at.multiselect(key='mesh_cross_targets').value)==set(path[:2]))
        phase='documents';at=start();at.radio(key='txt_kind').set_value('lemma');run(at);at.selectbox(key='txt_target_lemma').set_value('lemma:veritas');run(at);at.radio(key='txt_mode_lemma:veritas').set_value('Concentrée');run(at)
        doc=int(at.dataframe[0].value.iloc[0]['ID']);check('Document de référence',doc==2721)
        at.selectbox(key='txt_doc_lemma:veritas_1').set_value(doc);run(at);at.button(key=f'rel_from_doc_{doc}_lemma:veritas').click();run(at)
        check('Profil vers similarité',at.radio(key='mesh_view').value=='Relations' and at.number_input(key='rel_doc').value==doc)
        at.button(key='rel_calculate').click();run(at);actual=at.session_state['rel_result'][1]
        check('Résultats documentaires UI',actual==expected and len(at.dataframe[0].value)==50)
        at.button(key='rel_open_rel_result_doc').click();run(at);check('Similarité vers profil',at.session_state['mesh_direct']['doc']==expected['results'][0]['id'] and any(x.value=='Profil documentaire' for x in at.subheader))
        phase='passages';at=start();at.radio(key='txt_kind').set_value('lemma');run(at);at.selectbox(key='txt_target_lemma').set_value('lemma:veritas');run(at);at.radio(key='txt_mode_lemma:veritas').set_value('Concentrée');run(at);at.selectbox(key='txt_doc_lemma:veritas_1').set_value(2721);run(at);at.checkbox(key='txt_show_2721_lemma:veritas').check();run(at)
        ref=dict(at.session_state['mesh_history'][-1]);at.button(key=f'rel_from_passage_2721_lemma:veritas_{ref["first"]}_{ref["end"]}').click();run(at)
        check('Passage vers similarité',at.session_state['rel_ref']==ref and at.radio(key='rel_scope').value=='Passages apparentés')
        # Use a modest shortlist for the UI smoke test. A single shared theme is enough.
        at.number_input(key='rel_shared_True').set_value(1);at.number_input(key='rel_shortlist').set_value(5);at.number_input(key='rel_minwords').set_value(1);at.button(key='rel_calculate').click();run(at)
        result=at.session_state['rel_result'][1];report['passage_search']={k:result[k] for k in ('compared_documents','shortlisted_documents','blocks_scanned','eligible_blocks')}
        check('Recherche de passages bornée',result['compared_documents']==8713 and 0<result['shortlisted_documents']<=5 and result['blocks_scanned']>0 and bool(result['results']))
        row=result['results'][0];check('Passage distinct de la source',all(x['id']!=2721 and 0<=x['first']<x['end']<=x['words'] and x['end']-x['first']<=200 for x in result['results']))
        at.button(key='rel_open_rel_result_passage').click();run(at);opened=at.session_state['mesh_history'][-1]
        check('Ouverture du passage apparenté',at.session_state['mesh_direct']['doc']==row['id'] and (opened['first'],opened['end'])==(row['first'],row['end']) and any('<mark>' in x.value for x in at.markdown))
        with svc.connection(dbpath) as db:
            check('Cible effectivement présente dans le bloc',any(b==row['block'] for b,_ in mesh.shared_blocks(db,row['id'],[opened['target']])))
    except Exception as exc:
        report['errors'].append({'phase':phase,'type':type(exc).__name__,'last_check':report['checks'][-1]['name'] if report['checks'] else None});traceback.print_exc()
    finally:
        report['complete']=len(report['checks'])==20 and all(x['ok'] for x in report['checks']) and not report['errors']
        args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
