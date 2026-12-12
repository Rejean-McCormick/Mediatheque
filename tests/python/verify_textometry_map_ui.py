"""Real local v0.5 verification. Report contains counts/booleans only, no original text."""
from __future__ import annotations
import argparse,csv,json,math,os,pathlib,sys,traceback

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--instance',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);args=ap.parse_args()
    engine=pathlib.Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';instance=args.instance.resolve();page=gui/'pages/09_Textometrie.py'
    sys.path.insert(0,str(gui));os.chdir(gui)
    os.environ.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(instance),STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    from koa_mediatheque.services import textometry_service as svc,textometry_map as cm,textometry_mesh as mesh
    config.set_option('server.address','127.0.0.1')
    report={'version':'0.5.1','checks':[],'errors':[],'browser_clicks_tested':False}
    def check(name,ok):
        report['checks'].append({'name':name,'ok':bool(ok)});print(name,'OK' if ok else 'ERROR',flush=True)
        if not ok:raise AssertionError(name)
    def run(at):
        at.run()
        if len(at.exception) or len(at.error):raise RuntimeError('AppTest error; inspect local console.')
        return at
    def start():
        at=run(AppTest.from_file(str(page),default_timeout=180));at.checkbox(key='txt_rights').check();return run(at)
    dbpath=instance/'01_DB/thematic-local-la.sqlite';exports=instance/'04_EXPORTS/thematic-local-la/textometry'
    try:
        with svc.connection(dbpath) as db:
            meta,_=svc.validate(db);catalog=svc.catalog(db);cal=svc.read_calibration(exports/'calibration',meta,catalog)
            edges=cm.corpus_edges(db);grid=cm.grid_nodes(catalog,str)
            report.update(index_version=meta['index_version'],theme_nodes=len(grid),pairs=len(edges))
            check('128 thèmes / 16 domaines',len(grid)==128 and len({n['group'] for n in grid})==16)
            expected={}
            with (exports/'cooccurrences.csv').open(encoding='utf-8-sig',newline='') as f:
                for r in csv.DictReader(f,delimiter=';'):expected[r['a'],r['b']]=r
            check('8 128 paires',len(edges)==len(expected)==8128 and {(r['a'],r['b']) for r in edges}==set(expected))
            check('Marges, blocs et lift des 8 128 paires',all(r['blocks']==int(expected[r['a'],r['b']]['blocks']) and r['a_blocks']==int(expected[r['a'],r['b']]['a_blocks']) and r['b_blocks']==int(expected[r['a'],r['b']]['b_blocks']) and math.isclose(r['lift'],float(expected[r['a'],r['b']]['lift_distinct_start']),rel_tol=1e-12) for r in edges))
            ids,profiles=cm.profiles(db,[2721,7345,48],catalog);check('384 profils comparés, absences incluses',len(profiles)==384 and len(ids)==3)
            check('Profils comparés conformes à SQLite',all(r['n']==(db.execute('SELECT n FROM stat_profiles WHERE doc=? AND target=?',(r['doc'],r['target'])).fetchone() or (0,))[0] for r in profiles))
            for mode in svc.MODES:
                selected=cm.eligible_profiles(db,profiles,mode,cal,catalog)
                report.setdefault('comparison_mode_counts',{})[mode]=len(selected)
        at=start();at.radio(key='mesh_view').set_value('Cartographie');run(at)
        check('Carte corpus affichée',any(x.value=='Cartographie du corpus' for x in at.subheader))
        at.selectbox(key='map_grid_pick').set_value('T01.02');run(at);at.button(key='map_grid_open').click();run(at)
        report['grid_navigation']={'expected':'T01.02','actual':at.selectbox(key='map_focus').value}
        check('Carte universelle vers graphe',report['grid_navigation']['actual']=='T01.02')
        other=next(r['target'] for r in cm.neighbors(edges,'T01.02',limit=12,min_blocks=100,min_lift=1.) if r['target']!='T01.02')
        at.selectbox(key='map_corpus_pick').set_value(other);run(at);at.button(key='map_recenter').click();run(at)
        check('Recentrage',at.selectbox(key='map_focus').value==other)
        at.button(key='map_corpus_search').click();run(at)
        check('Graphe vers recherche',at.radio(key='mesh_view').value=='Recherche simple' and at.radio(key='txt_kind').value=='theme')
        at.button(key='map_from_theme_'+at.selectbox(key='txt_target_theme').value).click();run(at)
        check('Recherche vers graphe',at.radio(key='mesh_view').value=='Cartographie')
        at.radio(key='map_scope').set_value('Documents comparés');run(at);at.text_input(key='map_docs').set_value('2721,7345,48');run(at)
        check('Comparaison documentaire UI',any(x.value=='Cartographie et comparaison documentaires' for x in at.subheader) and any(len(x.value)==384 for x in at.dataframe))
        at.radio(key='map_doc_mode').set_value('Concentrée');run(at)
        check('Filtre calibré UI',at.radio(key='map_doc_mode').value=='Concentrée')
        at.radio(key='map_doc_mode').set_value('Exhaustive');run(at)
        at.button(key='map_doc_open').click();run(at)
        check('Graphe vers profil',any(x.value=='Profil documentaire' for x in at.subheader))
        doc=at.session_state['mesh_direct']['doc'];target=at.session_state['mesh_direct']['target']
        at.checkbox(key=f'txt_show_{doc}_{target}').check();run(at)
        ref=dict(at.session_state['mesh_history'][-1]);at.button(key=f'map_from_passage_{doc}_{target}_{ref["first"]}_{ref["end"]}').click();run(at)
        check('Passage vers carte locale',at.radio(key='map_scope').value=='Passage')
        at.checkbox(key='map_local_shared').check();run(at)
        check('Carte locale avec surlignage',any('<mark>' in x.value for x in at.markdown))
        at.button(key='map_passage_back').click();run(at)
        check('Retour au passage exact',at.session_state['mesh_history'][-1]==ref)
        at.button(key=f'map_from_doc_{doc}_{target}').click();run(at)
        check('Profil vers carte documentaire',at.radio(key='map_scope').value=='Documents comparés' and at.text_input(key='map_docs').value==str(doc))
        at=start();at.radio(key='mesh_view').set_value('Cartographie');run(at)
        at.selectbox(key='map_focus').set_value('T01.02');run(at)
        at.selectbox(key='map_corpus_pick').set_value(other);run(at);at.button(key='map_corpus_cross').click();run(at)
        check('Graphe vers intersection',set(at.multiselect(key='mesh_cross_targets').value)=={'T01.02',other})
    except Exception as exc:
        report['errors'].append({'type':type(exc).__name__, 'last_check':report['checks'][-1]['name'] if report['checks'] else None, 'failed_check':str(exc) if isinstance(exc,AssertionError) and report['checks'] and not report['checks'][-1]['ok'] else None});traceback.print_exc()
    finally:
        report['complete']=len(report['checks'])==18 and all(r['ok'] for r in report['checks']) and not report['errors']
        args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
