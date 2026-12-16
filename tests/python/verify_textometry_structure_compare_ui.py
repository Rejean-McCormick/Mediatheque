"""Actual AppTest navigation using the verified audit's two divisions."""
import argparse,json,os,pathlib,sys,traceback

def main():
    p=argparse.ArgumentParser();p.add_argument('--instance',type=pathlib.Path,required=True);p.add_argument('--audit',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);a=p.parse_args()
    engine=pathlib.Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';sys.path.insert(0,str(gui));os.chdir(gui);os.environ.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(a.instance.resolve()),STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    from koa_mediatheque.services import textometry_structure_compare as sc,textometry_structure_compare_ui as ui
    config.set_option('server.address','127.0.0.1');report=dict(version=sc.VERSION,checks=[],errors=[],browser_clicks_tested=False,download_clicks_tested=False,upload_widget_tested=False)
    def check(name,ok):
        report['checks'].append(dict(name=name,ok=bool(ok)));print(name,'OK' if ok else 'ERROR',flush=True)
        if not ok:raise AssertionError(name)
    def run(at):
        at.run()
        if len(at.error) or len(at.exception):raise RuntimeError('AppTest error; inspect console')
        return at
    try:
        audit=json.loads(a.audit.read_text(encoding='utf-8-sig'));refs=audit['references'];check('Audit réel disponible',audit['complete'] and len(refs)==2)
        at=run(AppTest.from_file(str(gui/'pages/09_Textometrie.py'),default_timeout=300));at.checkbox(key='txt_rights').check();run(at);at.radio(key='mesh_view').set_value('Structure');run(at)
        # Seed the same pending route used by the existing navigation callbacks; then interact with real widgets.
        for i,r in enumerate(refs):
            at.session_state['str_pending']=(r['doc'],r['path'],None,[]);at.session_state['str_mode']='Explorer une œuvre';run(at)
            check(f'Division {i+1} exacte',at.session_state['str_focus']==r['path'] and at.number_input(key='str_doc').value==r['doc'])
            at.button(key='cmp_add').click();run(at);check(f'Ajout {i+1} exact',at.session_state['cmp_refs']==refs[:i+1])
        at.button(key='cmp_go').click();run(at);check('Navigation vers comparaisons',at.radio(key='str_mode').value==ui.MODE)
        at.button(key='cmp_run').click();run(at);r=at.session_state['cmp_result'][1]
        check('128 profils affichés',len(r['profiles'])==128 and any(len(x.value)==128 and 'Écart de densité' in x.value.columns for x in at.dataframe));check('Cosinus conforme à audit',abs(r['pairs'][0]['cosine']-audit['cosine'])<1e-10)
        check('Références JSON exactes',sc.import_bundle(ui.dumps(sc.bundle(at.session_state['cmp_refs'])).encode())==refs)
        at.button(key='cmp_open_0').click();run(at);check('Réouverture exacte',at.radio(key='str_mode').value=='Explorer une œuvre' and at.session_state['str_focus']==refs[0]['path'] and at.number_input(key='str_doc').value==refs[0]['doc'])
        at.button(key='cmp_go').click();run(at);at.number_input(key='cmp_doc_limit').set_value(audit['retrieval']['doc_limit']);at.number_input(key='cmp_words').set_value(20)
        next(b for b in at.button if b.label=='Rechercher les divisions apparentées').click();run(at);r=at.session_state['cmp_related'][1]
        check('Recherche apparentée UI conforme',r['complete'] and r['matches']==audit['retrieval']['matches'] and r['results'][0]['reference']==refs[1]);at.button(key='cmp_related_open').click();run(at)
        check('Résultat apparenté vers division exacte',at.session_state['str_focus']==refs[1]['path'] and at.number_input(key='str_doc').value==refs[1]['doc'])
        at.button(key='cmp_go').click();run(at);at.button(key='cmp_remove_1').click();run(at);check('Retrait et invalidation',at.session_state['cmp_refs']==refs[:1] and 'cmp_result' not in at.session_state and 'cmp_related' not in at.session_state)
    except Exception as e:report['errors'].append(dict(type=type(e).__name__,last_check=report['checks'][-1]['name'] if report['checks'] else None));traceback.print_exc()
    finally:
        report['complete']=len(report['checks'])==13 and all(x['ok'] for x in report['checks']) and not report['errors'];a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
