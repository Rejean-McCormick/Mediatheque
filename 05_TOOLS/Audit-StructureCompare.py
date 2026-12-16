"""Real-corpus comparison/related-division audit, no source content exported."""
import argparse,json,math,sys,tomllib,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_service as svc,textometry_tei as tei,textometry_structure as structure,textometry_structure_compare as sc,textometry_structure_search as ss

def main():
    p=argparse.ArgumentParser();p.add_argument('--instance',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--doc-limit',type=int,default=5);p.add_argument('--non-commercial-research',action='store_true');a=p.parse_args()
    if not a.non_commercial_research:p.error('Consentement recherche non commerciale requis')
    start=time.monotonic();report=dict(version=sc.VERSION,checks=[],errors=[])
    def check(name,ok):
        report['checks'].append(dict(name=name,ok=bool(ok)));print(name,'OK' if ok else 'ERROR',flush=True)
        if not ok:raise AssertionError(name)
    try:
        root=Path(tomllib.loads((a.instance/'textometry.instance.toml').read_text(encoding='utf-8-sig'))['textometry']['corpus_root'])
        with svc.connection(a.instance/'01_DB/thematic-local-la.sqlite') as db:
            meta,catalog=svc.validate(db);docs={d['id']:d for d in tei.plan(db,root,meta)};report['index_version']=meta['index_version'];cat=tei.load(tei.store(root)/'catalog.json');aligned={r['reference_id'] for r in cat['rows'] if r['mapped'] and r['alignment'] in structure.ALIGNED};source=None
            for d in sorted((d for d in docs.values() if d['reference_id'] in aligned and 200<=d['words']<=5000),key=lambda d:(d['words'],d['id'])):
                r=tei.read_receipt(root,d);ranges,pos=structure.prepare(db,root,d,r)
                for s in ranges:
                    if s['end']-s['first']>=100 and sum(v>0 for v in sc.counts(pos,s).values())>=2:
                        source=sc.reference(meta,d,r,s);break
                if source:break
            check('Division source réelle, au moins 100 mots et deux thèmes',source is not None)
            result=sc.related(db,root,meta,docs,source,ss.TAGS,min_words=20,minimum=2,doc_limit=a.doc_limit,limit=20,weighting='idf',progress=lambda i,n:print(f'{i}/{n} documents présélectionnés',flush=True))
            report['retrieval']={k:v for k,v in result.items() if k not in ('results','source')};report['retrieval']['retained']=len(result['results'])
            check('Recherche apparentée sans erreur',result['complete']);check('Au moins une autre division',bool(result['results']))
            check('Ordre décroissant et document source exclu',all(x['reference']['doc']!=source['doc'] for x in result['results']) and all(x['score']>=y['score'] for x,y in zip(result['results'],result['results'][1:])))
            refs=[source,result['results'][0]['reference']];report['references']=refs
            check('Aller-retour JSON',sc.import_bundle(json.dumps(sc.bundle(refs)).encode())==refs)
            cmp=sc.compare(db,root,meta,docs,refs,'idf');check('128 dimensions',len(cmp['profiles'])==128)
            independent=0
            # Independent occurrence reader on a bounded set of high-frequency and absent themes.
            for i,ref in enumerate(refs):
                d=docs[ref['doc']];text=svc.local_text(root,d)
                rows=sorted(cmp['profiles'],key=lambda r:(-r['counts'][i],r['target']))
                for row in rows[:8]+rows[-2:]:
                    found=db.execute('SELECT n FROM stat_profiles WHERE doc=? AND target=?',(d['id'],row['target'])).fetchone();occ,_=svc.occurrences(db,d['id'],row['target'],text,found[0] if found else 0)
                    actual=len({x['token'] for x in occ if ref['first']<=x['token']<ref['end']})
                    if actual!=row['counts'][i]:raise ValueError('Effectif indépendant divergent')
                    independent+=1
            report['independent_counts']=independent;check('Comptages indépendants conformes',independent==20)
            # Independent scalar cosine: IDF is computed from the positive-document counts.
            n=db.execute('SELECT count(*) FROM stat_docs').fetchone()[0];freq=dict(db.execute("SELECT p.target,count(*) FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE t.kind='theme' AND p.n>0 GROUP BY p.target"));x=[];y=[]
            for r in cmp['profiles']:
                w=1+math.log((1+n)/(1+freq.get(r['target'],0)));x.append(math.sqrt(r['counts'][0])*w);y.append(math.sqrt(r['counts'][1])*w)
            expected=sum(u*v for u,v in zip(x,y))/math.sqrt(sum(u*u for u in x)*sum(v*v for v in y));report['cosine']=expected
            check('Cosinus indépendant concordant',abs(expected-cmp['pairs'][0]['cosine'])<1e-10 and abs(expected-result['results'][0]['score'])<1e-10)
            report['lengths']=cmp['lengths'];report['shared']=cmp['pairs'][0]['common'];report['complete']=True
    except Exception as e:report['errors'].append(type(e).__name__);report['complete']=False
    finally:
        report['elapsed_seconds']=round(time.monotonic()-start,2);tei.save(a.out,report);print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
