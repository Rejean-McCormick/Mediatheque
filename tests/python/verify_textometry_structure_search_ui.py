"""AppTest and independent local count, on a real small document."""
import argparse,json,os,pathlib,sys,tomllib,traceback

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--instance',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);a=ap.parse_args()
    engine=pathlib.Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';instance=a.instance.resolve();sys.path.insert(0,str(gui));os.chdir(gui);os.environ.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(instance),STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    from koa_mediatheque.services import textometry_tei as tei,textometry_service as svc,textometry_structure as structure,textometry_structure_search as ss
    config.set_option('server.address','127.0.0.1');report=dict(version=ss.VERSION,checks=[],errors=[],browser_clicks_tested=False);phase='data'
    def check(name,ok):
        report['checks'].append(dict(name=name,ok=bool(ok)));print(name,'OK' if ok else 'ERROR',flush=True)
        if not ok:raise AssertionError(name)
    def run(at):
        at.run()
        if len(at.error) or len(at.exception):raise RuntimeError('AppTest error; inspect local console')
        return at
    try:
        root=pathlib.Path(tomllib.loads((instance/'textometry.instance.toml').read_text(encoding='utf-8-sig'))['textometry']['corpus_root'])
        with svc.connection(instance/'01_DB/thematic-local-la.sqlite') as db:
            meta,_=svc.validate(db);docs=tei.plan(db,root,meta);by={d['reference_id']:d for d in docs};cat=tei.load(tei.store(root)/'catalog.json');candidate=None
            check('Catalogue compatible',cat['index_version']==meta['index_version'] and cat['version']==tei.VERSION)
            for row in sorted((r for r in cat['rows'] if r['mapped'] and r['alignment'] in structure.ALIGNED),key=lambda r:(by[r['reference_id']]['words'],r['reference_id'])):
                d=by[row['reference_id']];x=tei.read_receipt(root,d);rs,pos=structure.prepare(db,root,d,x)
                tree,parents,children=ss.hierarchy(x['sections'])
                for section in rs:
                    if parents[section['path']] is None:continue
                    present=[t for t,p in pos.items() if any(section['first']<=i<section['end'] for i in p)]
                    if len(present)>=2:candidate=(d,x,rs,pos,section,present[:2],parents,children);break
                if candidate:break
            check('Division réelle multithématique',candidate is not None);d,x,rs,pos,section,targets,parents,children=candidate
            result=ss.search(db,root,[d],targets,ss.TAGS,limit=1000)
            expected=[s for s in rs if all(any(s['first']<=i<s['end'] for i in pos[t]) for t in targets)]
            check('Intersection locale exhaustive',result['complete'] and result['matches']==len(expected)>0)
            check('Chemins de résultat exacts',{r['path'] for r in result['rows']}<={s['path'] for s in expected})
            chosen=result['rows'][0];parent=parents[chosen['path']]
            report['sample']=dict(doc=d['id'],words=d['words'],targets=targets,matches=result['matches'],ranges=len(rs))
        phase='ui';at=run(AppTest.from_file(str(gui/'pages/09_Textometrie.py'),default_timeout=180));at.checkbox(key='txt_rights').check();run(at);at.radio(key='mesh_view').set_value('Structure');run(at)
        at.radio(key='str_mode').set_value('Recherche structurelle croisée');run(at)
        at.multiselect(key='str_targets').set_value(targets);at.radio(key='str_scope').set_value('Un document');at.number_input(key='str_search_doc').set_value(d['id'])
        next(b for b in at.button if b.label=='Rechercher dans les divisions').click();run(at)
        check('Recherche UI conforme',at.session_state['str_result'][1]['matches']==result['matches'])
        at.button(key='str_result_open').click();run(at)
        check('Résultat vers division',at.session_state['str_focus']==chosen['path'] and at.number_input(key='str_doc').value==d['id'])
        check('Profil de 128 thèmes',any(len(v.value)==128 and 'Ratio interne' in v.value.columns for v in at.dataframe))
        check('Paires locales affichées',any('shared_starts' in v.value.columns for v in at.dataframe))
        at.button(key='str_parent').click();run(at);check('Navigation parent',at.session_state['str_focus']==parent)
        # Return to a known matching division via the exact child selector or root list.
        kids=children[parent];idx=kids.index(chosen['path']);page=idx//50+1
        if len(kids)>50:at.number_input(key='str_child_page_'+str(d['id'])+'_'+str(parent)).set_value(page);run(at)
        at.selectbox(key='str_child_'+str(d['id'])+'_'+str(parent)+'_'+str(page)).set_value(chosen['path']);run(at);at.button(key='str_child_open').click();run(at)
        check('Navigation enfant',at.session_state['str_focus']==chosen['path'])
        at.button(key='str_open').click();run(at);route=at.session_state['mesh_direct'];w=route['window']
        check('Division vers occurrence',route['doc']==d['id'] and chosen['first']<=w['first']<w['end']<=chosen['end'] and any(w['first']<=i<w['end'] for i in pos[route['target']]))
        at.button(key=f"str_from_passage_{d['id']}_{route['target']}_{w['first']}_{w['end']}").click();run(at)
        check('Passage vers contexte',at.radio(key='mesh_view').value=='Structure' and at.session_state['str_context']['first']==w['first'])
        full,_=ss.context(rs,w['first'],w['end']);check('Contexte englobant exact',at.session_state['str_focus']==full[0]['path'])
    except Exception as e:report['errors'].append(dict(phase=phase,type=type(e).__name__,last_check=report['checks'][-1]['name'] if report['checks'] else None));traceback.print_exc()
    finally:
        report['complete']=len(report['checks'])==13 and all(x['ok'] for x in report['checks']) and not report['errors'];a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
