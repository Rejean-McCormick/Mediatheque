"""Mass read-only audit: all eligible receipts, ranges and thematic postings."""
import argparse, json, sys, time, tomllib
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_service as svc, textometry_tei as tei, textometry_structure as st

def audit(db,root,meta,docs,target):
    targets={t for (t,) in db.execute("SELECT target FROM stat_targets WHERE kind='theme'")}
    if target not in targets:raise ValueError('Thème inconnu')
    report=dict(version=st.VERSION,index_version=meta['index_version'],target=target,documents=len(docs),examined=0,aligned=0,excluded=Counter(),ranges=0,mapped_receipt_ranges=0,excluded_milestone_ranges=0,union_words=0,theme_totals_verified=0,by_tag={},errors=[])
    start=time.monotonic()
    for d in docs:
        try:
            r=tei.read_receipt(root,d)
            if r is None:report['excluded']['missing']+=1
            elif r['status']!='parsed':report['excluded'][r['status']]+=1
            elif r['alignment'] not in st.ALIGNED:report['excluded'][r['alignment']]+=1
            else:
                sections,pos=st.prepare(db,root,d,r)
                mapped=sum(s.get('mapping')=='range' for s in r['sections'])
                counts={}
                for s in sections:
                    c=counts.setdefault(s['tag'],Counter());c['ranges']+=1
                    n=st.measure(pos[target],s['first'],s['end'],d['words'],False)['n']
                    c['ranges_with_target']+=bool(n)
                for tag,c in counts.items():
                    out=report['by_tag'].setdefault(tag,Counter());out.update(c)
                report['mapped_receipt_ranges']+=mapped;report['ranges']+=len(sections);report['excluded_milestone_ranges']+=mapped-len(sections)
                report['union_words']+=st.covered_words(sections);report['theme_totals_verified']+=len(pos);report['aligned']+=1
        except Exception as e:report['errors'].append(dict(reference_id=d['reference_id'],type=type(e).__name__));print('ERROR',d['reference_id'],type(e).__name__,flush=True)
        report['examined']+=1
        if report['examined']%100==0 or report['examined']==len(docs):print(f"{report['examined']}/{len(docs)} aligned={report['aligned']} ranges={report['ranges']} errors={len(report['errors'])} elapsed={time.monotonic()-start:.0f}s",flush=True)
    report['complete']=report['examined']==len(docs) and not report['errors'] and report['aligned']+sum(report['excluded'].values())==len(docs)
    report['elapsed_seconds']=round(time.monotonic()-start,2)
    report['scope']='All theme totals checked per aligned document; one selected theme counted per admissible range; nested ranges not additive; no textual export.'
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument('--instance',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--target',default='T01.01');p.add_argument('--non-commercial-research',action='store_true');a=p.parse_args()
    if not a.non_commercial_research:p.error('Consentement recherche non commerciale requis')
    root=Path(tomllib.loads((a.instance/'textometry.instance.toml').read_text(encoding='utf-8-sig'))['textometry']['corpus_root'])
    with svc.connection(a.instance/'01_DB/thematic-local-la.sqlite') as db:
        meta,_=svc.validate(db);docs=tei.plan(db,root,meta);r=audit(db,root,meta,docs,a.target)
        cat=tei.load(tei.store(root)/'catalog.json');c=cat['report'];r['catalog_consistent']=cat['index_version']==meta['index_version'] and cat['version']==tei.VERSION and r['mapped_receipt_ranges']==c['mapped_ranges'] and r['aligned']==sum(c['alignment'].get(x,0) for x in st.ALIGNED)
        r['complete']=r['complete'] and r['catalog_consistent']
    tei.save(a.out,r);print(json.dumps(r,ensure_ascii=False,indent=2));return 0 if r['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
