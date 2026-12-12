"""Test source enrichment UI on locally acquired files; report aggregates only."""
import argparse,json,os,pathlib,sys,tomllib,traceback

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--instance',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);a=ap.parse_args()
    engine=pathlib.Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';instance=a.instance.resolve();sys.path.insert(0,str(gui));os.chdir(gui);os.environ.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(instance),STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    from koa_mediatheque.services import textometry_tei as tei,textometry_service as svc
    config.set_option('server.address','127.0.0.1');report=dict(version=tei.VERSION,checks=[],errors=[],skipped=[],browser_clicks_tested=False);phase='data'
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
            meta,_=svc.validate(db);docs=tei.plan(db,root,meta);by={d['reference_id']:d for d in docs};cat=tei.load(tei.store(root)/'catalog.json');rep=cat['report'];report['coverage']=rep
            check('Identité du catalogue TEI',cat['version']==tei.VERSION and cat['index_version']==meta['index_version'] and rep['documents']==len(docs)==8714)
            check('Conservation des références et empreintes',len({r['reference_id'] for r in cat['rows']})==len(cat['rows']) and all(r['reference_id'] in by and r['text_sha256']==by[r['reference_id']]['sha256'] for r in cat['rows']))
            check('Conservation des effectifs',sum(rep['states'].values())==len(docs) and sum(r['mapped'] for r in cat['rows'])==rep['mapped_ranges'])
            eligible=[r for r in cat['rows'] if r['status']=='parsed'];check('Au moins un XML analysé',bool(eligible))
            candidate=None;fallback=None
            for r in sorted(eligible,key=lambda r:(not bool(r['titles'] or r['authors']),not bool(r['mapped']),by[r['reference_id']]['words'])):
                d=by[r['reference_id']];x=tei.read_receipt(root,d)
                if fallback is None:fallback=(d,x,None)
                if r['mapped'] and db.execute("SELECT 1 FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE p.doc=? AND t.kind='theme' LIMIT 1",(d['id'],)).fetchone():
                    s=next(a for a in x['sections'] if a.get('mapping')=='range');candidate=(d,x,s);break
            d,x,section=candidate or fallback;raw=tei.rawfile(root,d['reference_id']);check('SHA-256 XML contrôlé',tei.sha(raw)==x['raw_sha256']);text=svc.local_text(root,d);again=tei.extract(tei.parse_xml(raw),text,d['words']);check('Extraction indépendante concordante',all(x[k]==v for k,v in again.items()))
        phase='ui';at=run(AppTest.from_file(str(gui/'pages/09_Textometrie.py'),default_timeout=180));at.checkbox(key='txt_rights').check();run(at);at.radio(key='mesh_view').set_value('Bibliographie');run(at);at.radio(key='bib_scope').set_value('Sources TEI');run(at)
        check('Catalogue source dans interface',any('Catalogue des assertions TEI' in v.value for v in at.caption))
        at.radio(key='bib_scope').set_value('Catalogue');run(at);at.text_input(key='bib_query').set_value(d['reference_id']);run(at)
        check('Notice source exacte',at.selectbox(key='bib_pick').value==d['id']);at.checkbox(key='tei_show_'+str(d['id'])).check();run(at)
        check('En-tête TEI affiché',any('SHA-256 XML : '+x['raw_sha256']==v.value for v in at.text));check('État d’alignement affiché',any('Alignement : '+x['alignment'] in v.value for v in at.caption))
        if section:
            kind=section['tag'];at.selectbox(key='tei_kind_'+str(d['id'])).set_value(kind);run(at)
            ss=[s for s in x['sections'] if s['tag']==kind];idx=ss.index(section);page=idx//50+1;pagekey='tei_page_'+str(d['id'])+'_'+kind
            if len(ss)>50:at.number_input(key=pagekey).set_value(page);run(at)
            at.selectbox(key=f'tei_section_{d["id"]}_{kind}_{page}').set_value(idx%50);run(at);at.button(key='tei_open_'+str(d['id'])).click();run(at);route=at.session_state['mesh_direct'];w=route['window'];check('Division vers passage exact',route['doc']==d['id'] and w['first']==section['first'] and w['end']==min(section['first']+200,section['end']) and any(v.value=='Profil documentaire' for v in at.subheader))
        else:report['skipped'].append('Navigation division : aucune division alignée avec profil thématique disponible')
    except Exception as e:report['errors'].append(dict(phase=phase,type=type(e).__name__,last_check=report['checks'][-1]['name'] if report['checks'] else None));traceback.print_exc()
    finally:
        report['complete']=bool(report['checks']) and all(x['ok'] for x in report['checks']) and not report['errors'] and not report['skipped'];a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if not report['errors'] else 1
if __name__=='__main__':raise SystemExit(main())
