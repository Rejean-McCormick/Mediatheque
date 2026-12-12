"""Read-only acceptance check against the actual local compiled instance."""
import argparse, json, pathlib, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_service as s
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--instance',required=True,type=pathlib.Path);a=p.parse_args()
with s.connection(a.instance/'01_DB/thematic-local-la.sqlite') as db:
    meta,_=s.validate(db);catalog=s.catalog(db);cal=s.read_calibration(a.instance/'04_EXPORTS/thematic-local-la/textometry/calibration',meta,catalog)
    checked=0;errors=[]
    for r in catalog:
        t=r['target'];c=cal[t];modes=[('Exhaustive','docs_present')]
        if c['rare_or_small_sample']=='False':modes.extend([('Essentielle','essential_docs'),('Concentrée','concentrated_docs'),('Transversale','transversal_docs')])
        for mode,key in modes:
            where,args=s.predicate(mode,c);actual=db.execute('SELECT count(*) FROM stat_profiles s JOIN documents d ON d.id=s.doc WHERE s.target=? AND '+where,(t,*args)).fetchone()[0];expected=int(c[key]);checked+=1
            if actual!=expected:errors.append(dict(target=t,mode=mode,expected=expected,actual=actual))
    print(json.dumps(dict(index_version=meta['index_version'],targets=len(catalog),profiles=sum(r['docs'] for r in catalog),counts_checked=checked,errors=errors),indent=2,ensure_ascii=False))
    if errors:raise SystemExit(1)
