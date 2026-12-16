"""Real local DB plus Streamlit AppTest; aggregate diagnostic only."""
import argparse,json,os,pathlib,sys,tomllib,traceback

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--instance',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);a=ap.parse_args()
    engine=pathlib.Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';instance=a.instance.resolve();sys.path.insert(0,str(gui));os.chdir(gui);os.environ.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(instance),STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    from koa_mediatheque.services import textometry_tei as tei,textometry_service as svc,textometry_structure as structure
    config.set_option('server.address','127.0.0.1');report=dict(version=structure.VERSION,checks=[],errors=[],browser_clicks_tested=False);phase='data'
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
            meta,_=svc.validate(db);docs=tei.plan(db,root,meta);by={d['reference_id']:d for d in docs};cat=tei.load(tei.store(root)/'catalog.json')
            check('Catalogue compatible',cat['index_version']==meta['index_version'] and cat['version']==tei.VERSION)
            candidate=None
            for row in sorted((r for r in cat['rows'] if r['mapped'] and r['alignment'] in structure.ALIGNED),key=lambda r:(by[r['reference_id']]['words'],r['reference_id'])):
                d=by[row['reference_id']];x=tei.read_receipt(root,d);rs,pos=structure.prepare(db,root,d,x)
                if not rs or not any(pos.values()):continue
                for section in rs:
                    if any(structure.measure(p,section['first'],section['end'],d['words'],False)['n'] for p in pos.values()):candidate=(d,x,rs,pos,section);break
                if candidate:break
            check('Division réelle avec thème',candidate is not None);d,x,rs,pos,section=candidate
            check('128 thèmes incluant les absences',len(pos)==128)
            check('Union sans double comptage',0<structure.covered_words(rs)<=d['words'])
            prof=structure.profile(pos,section,d['words']);t=next(r['target'] for r in prof if r['n']);m=next(r for r in prof if r['target']==t)
            text=svc.local_text(root,d);occ,_=svc.occurrences(db,d['id'],t,text,len(pos[t]));expected=len({r['token'] for r in occ if section['first']<=r['token']<section['end']})
            check('Comptage indépendant par occurrences',m['n']==expected)
            check('Division plus reste égale document',all(r['n']+r['rest_n']==len(pos[r['target']]) for r in prof))
            report['sample']=dict(doc=d['id'],words=d['words'],division_words=m['words'],theme=t,n=m['n'],ranges=len(rs))
        phase='ui';at=run(AppTest.from_file(str(gui/'pages/09_Textometrie.py'),default_timeout=180));at.checkbox(key='txt_rights').check();run(at);at.radio(key='mesh_view').set_value('Bibliographie');run(at);at.text_input(key='bib_query').set_value(d['reference_id']);run(at)
        check('Notice exacte',at.selectbox(key='bib_pick').value==d['id']);at.checkbox(key='tei_show_'+str(d['id'])).check();run(at)
        kind=section['tag'];at.selectbox(key='tei_kind_'+str(d['id'])).set_value(kind);run(at);ss=[s for s in x['sections'] if s['tag']==kind];idx=ss.index(section);page=idx//50+1
        if len(ss)>50:at.number_input(key='tei_page_'+str(d['id'])+'_'+kind).set_value(page);run(at)
        at.selectbox(key=f'tei_section_{d["id"]}_{kind}_{page}').set_value(idx%50);run(at);key='struct_'+str(d['id']);at.checkbox(key=key+'_show').check();run(at)
        check('Profil structurel affiché',any(v.value=='Profil thématique de la division' for v in at.subheader));tables=[v.value for v in at.dataframe if 'Pic ≤ 200 mots' in v.value.columns];check('Table 128 thèmes',len(tables)==1 and len(tables[0])==128)
        check('Effectifs de la table conformes',sorted(tables[0]['Occurrences'].tolist())==sorted(r['n'] for r in prof))
        at.selectbox(key=key+'_target').set_value(t);run(at);tables=[v.value for v in at.dataframe if 'Chemin TEI' in v.value.columns];expected=structure.progression(pos[t],[s for s in rs if s['tag']==kind][:50],d['words']);check('Progression éditoriale exacte',len(tables)==1 and tables[0]['Occurrences'].tolist()==[r['n'] for r in expected]);at.selectbox(key=key+'_sort').set_value('Surreprésentation interne');run(at)
        check('Tri interne disponible',at.selectbox(key=key+'_sort').value=='Surreprésentation interne')
        at.button(key='tei_open_'+str(d['id'])).click();run(at);route=at.session_state['mesh_direct'];check('Navigation originale préservée',route['doc']==d['id'] and route['window']['first']==section['first'] and route['window']['end']==min(section['first']+200,section['end']))
    except Exception as e:report['errors'].append(dict(phase=phase,type=type(e).__name__,last_check=report['checks'][-1]['name'] if report['checks'] else None));traceback.print_exc()
    finally:
        report['complete']=bool(report['checks']) and all(x['ok'] for x in report['checks']) and not report['errors'];a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
