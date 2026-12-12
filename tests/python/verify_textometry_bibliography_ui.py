"""Windows functional validation: read only, no original text or metadata rows exported."""
from __future__ import annotations
import argparse,csv,json,math,os,pathlib,sys,tomllib,traceback

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--instance',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);args=ap.parse_args()
    engine=pathlib.Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';instance=args.instance.resolve();page=gui/'pages/09_Textometrie.py'
    sys.path.insert(0,str(gui));os.chdir(gui);os.environ.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(instance),STREAMLIT_SERVER_ADDRESS='127.0.0.1')
    from streamlit import config
    from streamlit.testing.v1 import AppTest
    from koa_mediatheque.services import textometry_service as svc,textometry_bibliography as bib
    config.set_option('server.address','127.0.0.1')
    report={'version':'0.7','checks':[],'errors':[],'browser_clicks_tested':False};phase='data'
    def check(name,condition):
        report['checks'].append({'name':name,'ok':bool(condition)});print(name,'OK' if condition else 'ERROR',flush=True)
        if not condition:raise AssertionError(name)
    def run(at):
        at.run()
        if len(at.exception) or len(at.error):raise RuntimeError('AppTest error; inspect local console.')
        return at
    def start():
        at=run(AppTest.from_file(str(page),default_timeout=180));at.checkbox(key='txt_rights').check();return run(at)
    try:
        with (instance/'textometry.instance.toml').open('rb') as f:root=pathlib.Path(tomllib.load(f)['textometry']['corpus_root'])
        review=instance/'03_IMPORTS/textometry-bibliography-reviewed.csv';dbpath=instance/'01_DB/thematic-local-la.sqlite'
        with svc.connection(dbpath) as db:
            meta,_=svc.validate(db);catalog=svc.catalog(db);rows=bib.metadata(db,review);stats=bib.summary(rows);by={r['id']:r for r in rows};report.update(index_version=meta['index_version'],bibliography=stats)
            check('Couverture des documents et mots',len(rows)==meta['documents']==8714 and stats['words']==meta['words']==211909301)
            check('Identités sources uniques',len({r['reference_id'] for r in rows})==len({r['sha256'] for r in rows})==len(rows))
            manifest=root/'04_EXPORTS/catholiccorpus-latin/document-manifest.csv'
            with manifest.open(encoding='utf-8-sig',newline='') as f:
                refs={r['reference_id']:(r['text_path'],r['sha256'],int(r['word_count']),r['raw_url']) for r in csv.DictReader(f,delimiter=';') if r['language_state']=='latin_candidate' and not r['duplicate_of']}
            check('Concordance manifeste source',refs=={r['reference_id']:(r['text_path'],r['sha256'],r['words'],r['raw_url']) for r in rows})
            # Independent grouping conservation: no anonymous label merged and no document duplicated in same grouping.
            gs=bib.groups(rows,'author_key');families=[(k,rs) for k,rs in bib.groups(rows,'work_key') if len(rs)>1]
            check('Conservation des groupes d’attribution',sum(len(rs) for _,rs in gs)==stats['groupable_authors'] and len({r['id'] for _,rs in gs for r in rs})==stats['groupable_authors'])
            check('Familles sans fusion',all(len({r['id'] for r in rs})==len(rs) and all(r['work_key']==k for r in rs) for k,rs in families))
            check('Dates uniquement documentées',all(r['date'] is None or (r['method']=='révision locale documentée' and r['date_evidence']) for r in rows))
            if stats['reviewed']==0:
                check('Effectifs de référence du manifeste',all(stats[k]==v for k,v in {'author_labels':8339,'author_groups':2703,'groupable_authors':6757,'work_groups':6604,'multi_document_work_groups':146,'collections':30,'genre_labels':1127,'date_hints':121,'dated':0}.items()))
            else:check('Révisions locales présentes',stats['reviewed']>0)
            # Independent SQL count, group membership and denominator for all 128 themes.
            members=gs[0][1];ids=[r['id'] for r in members];marks=','.join('?' for _ in ids);profile=bib.aggregate(db,catalog,members)
            totals={t:(int(n),int(c)) for t,n,c in db.execute(f'SELECT target,sum(n),count(*) FROM stat_profiles WHERE doc IN ({marks}) GROUP BY target',ids)}
            check('Profil agrégé conforme à SQLite',len(profile['profiles'])==128 and all((x['n'],x['documents'])==totals.get(x['target'],(0,0)) and math.isclose(x['density'],1000*x['n']/profile['words']) for x in profile['profiles']))
            pair=None
            for fi,(_,rs) in enumerate(families):
                eligible=[r for r in rs if 5<=r['words']<=500000]
                if len(eligible)>=2:pair=(fi,rs,eligible[0]['id'],eligible[1]['id']);break
            check('Paire locale admissible',pair is not None)
            fi,rs,a,b=pair;expected=bib.compare_texts(db,root,a,b)
            check('Bornes de recouvrement',all(0<=expected[k]<=1 for k in ('jaccard','containment_a','containment_b')))
        phase='catalogue';at=start();at.radio(key='mesh_view').set_value('Bibliographie');run(at)
        check('Catalogue dans l’interface',any(x.value=='8714 notices candidates' for x in at.subheader))
        at.text_input(key='bib_query').set_value(by[2721]['reference_id']);run(at)
        check('Recherche par référence exacte',at.selectbox(key='bib_pick').value==2721 and any(x.value=='1 notices candidates' for x in at.subheader))
        at.button(key='bib_open').click();run(at);target=at.session_state['mesh_direct']['target']
        check('Notice vers profil',at.session_state['mesh_direct']['doc']==2721 and any(x.value=='Profil documentaire' for x in at.subheader))
        at.button(key=f'bib_from_doc_2721_{target}').click();run(at)
        check('Profil vers notice exacte',at.radio(key='mesh_view').value=='Bibliographie' and at.selectbox(key='bib_pick').value==2721)
        at.button(key='bib_related').click();run(at)
        check('Notice vers similarité',at.radio(key='mesh_view').value=='Relations' and at.number_input(key='rel_doc').value==2721)
        phase='groups';at=start();at.radio(key='mesh_view').set_value('Bibliographie');run(at);at.radio(key='bib_scope').set_value('Groupes et profils');run(at);at.button(key='bib_compute').click();run(at)
        check('Profil de groupe dans l’interface',at.session_state['bib_profiles'][3][0]==profile and any(x.value=='Comparaison des profils' for x in at.subheader))
        at.button(key='bib_member_open').click();run(at);check('Groupe vers notice',at.radio(key='bib_scope').value=='Catalogue' and at.selectbox(key='bib_pick').value==members[0]['id'])
        phase='chronology';at.radio(key='bib_scope').set_value('Chronologie');run(at)
        check('Chronologie sans dates inventées',any(x.label=='Dates de composition renseignées' and int(x.value)==stats['dated'] for x in at.metric))
        phase='family';at.radio(key='bib_scope').set_value('Familles et comparaison textuelle');run(at);at.selectbox(key='bib_family').set_value(fi);run(at)
        at.selectbox(key='bib_a_'+str(rs[0]['id'])).set_value(a);run(at);at.selectbox(key='bib_b_'+str(a)).set_value(b);run(at);at.button(key='bib_compare').click();run(at)
        check('Comparaison textuelle dans l’interface',at.session_state['bib_comparison'][3]==expected and any(x.value=='Recouvrement textuel' for x in at.subheader))
        at.button(key='bib_compare_open').click();run(at);check('Famille vers notice',at.radio(key='bib_scope').value=='Catalogue' and at.selectbox(key='bib_pick').value==a)
    except Exception as exc:
        report['errors'].append({'phase':phase,'type':type(exc).__name__,'last_check':report['checks'][-1]['name'] if report['checks'] else None});traceback.print_exc()
    finally:
        report['complete']=len(report['checks'])==20 and all(x['ok'] for x in report['checks']) and not report['errors'];args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
