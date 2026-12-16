"""Exhaustive read-only search diagnostic; no source text exported."""
import argparse,sys,tomllib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_service as svc,textometry_tei as tei,textometry_structure_search as ss,textometry_structure as structure

def main():
    p=argparse.ArgumentParser();p.add_argument('--instance',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--targets',nargs='+',default=['T01.01','T01.02']);p.add_argument('--non-commercial-research',action='store_true');a=p.parse_args()
    if not a.non_commercial_research:p.error('Consentement recherche non commerciale requis')
    root=Path(tomllib.loads((a.instance/'textometry.instance.toml').read_text(encoding='utf-8-sig'))['textometry']['corpus_root'])
    with svc.connection(a.instance/'01_DB/thematic-local-la.sqlite') as db:
        meta,_=svc.validate(db);docs=tei.plan(db,root,meta);by={d['id']:d for d in docs}
        def progress(i,n):
            if i%100==0 or i==n:print(f'{i}/{n} candidats examinés',flush=True)
        r=ss.search(db,root,docs,a.targets,ss.TAGS,limit=100,progress=progress)
        # Independent token counts via v0.3 occurrence reader on a bounded sample.
        checks=0;sample_errors=[]
        for x in r['rows'][:20]:
            try:
                d=by[x['doc']];text=svc.local_text(root,d)
                for t,n in x['counts'].items():
                    expected=db.execute('SELECT n FROM stat_profiles WHERE doc=? AND target=?',(d['id'],t)).fetchone()[0]
                    occ,_=svc.occurrences(db,d['id'],t,text,expected)
                    actual=len({v['token'] for v in occ if x['first']<=v['token']<x['end']})
                    if actual!=n:raise ValueError('Comptage indépendant divergent')
                    checks+=1
            except Exception as e:sample_errors.append(dict(doc=x['doc'],type=type(e).__name__))
        r.update(index_version=meta['index_version'],sample_counts_checked=checks,sample_errors=sample_errors,retained=len(r['rows']))
        r.pop('rows');r['complete']=r['complete'] and not sample_errors
    tei.save(a.out,r);print(r);return 0 if r['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
