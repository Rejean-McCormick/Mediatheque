"""Windows/local AppTest diagnostic. Exports counts and booleans, never source text."""
from __future__ import annotations
import argparse, json, os, pathlib, sys, traceback


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--instance',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);args=ap.parse_args()
    engine=pathlib.Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';instance=args.instance.resolve();page=gui/'pages/09_Textometrie.py'
    sys.path.insert(0,str(gui));os.chdir(gui)
    os.environ.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(instance),STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    from koa_mediatheque.services import textometry_service as svc,textometry_mesh as mesh
    config.set_option('server.address','127.0.0.1')
    report={'version':'0.4','checks':[],'errors':[]}
    def check(name,condition):
        report['checks'].append({'name':name,'ok':bool(condition)});print(name, 'OK' if condition else 'ERROR',flush=True)
        if not condition:raise AssertionError(name)
    def run(at):
        at.run()
        if len(at.exception) or len(at.error):raise RuntimeError('AppTest error; inspect local console.')
        return at
    def start():
        at=run(AppTest.from_file(str(page),default_timeout=180));at.checkbox(key='txt_rights').check();return run(at)
    def count(at,suffix):
        values=[x.value for x in at.subheader if suffix in x.value]
        return int(values[0].split(suffix)[0].replace(' ','').replace(',',''))
    def target(at,t):
        kind=t.split(':')[0] if ':' in t else 'theme';at.radio(key='txt_kind').set_value(kind);run(at);at.selectbox(key='txt_target_'+kind).set_value(t);run(at)
    def find_button(at,label):return next(x for x in at.button if x.label==label)
    def get_ref(at):
        # Code elements may be exposed as UnknownElement depending on Streamlit version.
        for x in list(at.get('code'))+list(at.get('markdown')):
            for v in (getattr(x,'value',None),getattr(x.proto,'code_text',None),getattr(x.proto,'body',None)):
                if isinstance(v,str) and 'koa:textometry:passage:1' in v:
                    try:return json.loads(v.strip().removeprefix('```json').removesuffix('```').strip())
                    except ValueError:pass
        # The same generated reference is recorded in the session history.
        return dict(at.session_state['mesh_history'][-1])
    def captions(at):
        return [str(getattr(x,'value','')) for x in list(at.get('caption'))+list(at.get('markdown'))]
    cases={'lemma:veritas':[4774,789,514,829],'notion:trinity':[2566,399,277,351],'notion:immaculate-conception':[38,7,7,6]}
    try:
        for t,expected in cases.items():
            try:
                at=start();target(at,t)
                for mode,n in zip(svc.MODES[:4],expected):
                    at.radio(key='txt_mode_'+t).set_value(mode);run(at);check(t+' '+mode,count(at,'documents candidats')==n)
                at.radio(key='txt_mode_'+t).set_value('Concentrée');run(at);doc=int(at.dataframe[0].value.iloc[0]['ID']);at.selectbox(key=f'txt_doc_{t}_1').set_value(doc);run(at)
                check(t+' profil',any(x.value=='Profil documentaire' for x in at.subheader));at.checkbox(key=f'txt_show_{doc}_{t}').check();run(at)
                check(t+' surlignage',any('<mark>' in x.value for x in at.markdown))
            except Exception as e:report['errors'].append({'phase':t,'type':type(e).__name__});traceback.print_exc()
        # Independent comparison of intersection counts against the v0.2 sparse block tables.
        ts=['lemma:veritas','notion:trinity'];dbpath=instance/'01_DB/thematic-local-la.sqlite'
        with svc.connection(dbpath) as db:
            import zlib
            maps=[]
            for t in ts:maps.append({r['doc']:set(i for i,n in json.loads(zlib.decompress(r['blocks'])) if n>=1) for r in db.execute('SELECT doc,blocks FROM stat_profiles WHERE target=?',(t,))})
            common=set(maps[0])&set(maps[1]);expected={d:maps[0][d]&maps[1][d] for d in common};expected={d:b for d,b in expected.items() if b}
            actual=mesh.cross_search(db,ts);check('Intersection SQLite/blocs',len(actual)==len(expected) and all(r['matching_blocks']==len(expected[r['doc']]) for r in actual))
            check('Intersection documentaire',len(mesh.cross_search(db,ts,'document'))==len(common))
        at=start();at.radio(key='mesh_view').set_value('Recherche croisée');run(at)
        at.multiselect(key='mesh_cross_targets').set_value(ts);find_button(at,'Rechercher ensemble').click();run(at)
        check('Intersection interface',count(at,'documents en intersection')==len(expected))
        doc=at.selectbox(key='mesh_cross_doc_1').value;block=next(x.value for x in at.selectbox if x.label=='Bloc commun à ouvrir');check('Bloc commun exact',block-1 in expected[doc])
        at.button(key='mesh_cross_open').click();run(at)
        check('Ouverture bloc croisé',any('Cibles de la recherche croisée dans ce bloc' in v for v in captions(at)) or at.session_state['mesh_direct']['window']['cross_targets']==ts)
        check('Surlignage croisé',any('<mark>' in x.value for x in at.markdown))
        ref=get_ref(at)
        check('Référence exacte',ref['first']==(block-1)*200 and ref['target']==ts[0])
        at.checkbox(key=f'mesh_local_{doc}_{ts[0]}').check();run(at)
        check('Profil local',any(x.label=='Mot ou expression originale' for x in at.selectbox))
        word=next(x for x in at.selectbox if x.label=='Mot ou expression originale');pos=word.value
        key=f'mesh_word_jump_{doc}_{ts[0]}_{ref["first"]}_{pos}'
        chosen=at.selectbox(key=key).value;at.button(key=key+'_local').click();run(at)
        current=get_ref(at)
        check('Navigation lexicale locale',current['target']==chosen and current['start_char']==ref['start_char'] and current['end_char']==ref['end_char'])
        at.radio(key='mesh_view').set_value('Références et historique');run(at)
        at.text_area(key='mesh_ref_input').set_value(json.dumps(ref));at.button(key='mesh_ref_open').click();run(at)
        reopened=get_ref(at)
        check('Réouverture référence',reopened==ref)
        at.radio(key='mesh_view').set_value('Recherche simple');run(at);target(at,'T01.01')
        at.button(key='mesh_related_T01.01').click();run(at)
        check('Associations thématiques',any(x.label=='Thème associé' for x in at.selectbox))
        at.button(key='mesh_related_cross_T01.01').click();run(at)
        check('Navigation vers recherche croisée',len(at.multiselect(key='mesh_cross_targets').value)==2)
    except Exception as e:
        report['errors'].append({'phase':'mesh','type':type(e).__name__});traceback.print_exc()
    finally:
        report['complete']=bool(report['checks']) and all(x['ok'] for x in report['checks']) and not report['errors'];args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2));
    return 0 if report['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
