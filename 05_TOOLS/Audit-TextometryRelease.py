"""Read-only release integrity and large-document measurements. No text export."""
import argparse,json,sys,time,tomllib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_service as svc,textometry_tei as tei,textometry_structure as st,textometry_structure_compare as sc
INDEX='80329ec5447758630124fda145c17f7289ef5096d47872a0fe629c7db6b1efdc'
MANIFEST='53eea2850a7888a56f0d1f09a711d38c75c7346590f91e83639ab762784dc15a'
def main():
    p=argparse.ArgumentParser();p.add_argument('--instance',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--non-commercial-research',action='store_true');a=p.parse_args()
    if not a.non_commercial_research:p.error('Recherche locale non commerciale requise')
    r=dict(version='1.0',checks=[],errors=[],large_documents=[])
    def check(name,ok):
        r['checks'].append(dict(name=name,ok=bool(ok)));print(name,'OK' if ok else 'ERROR',flush=True)
    try:
        root=Path(tomllib.loads((a.instance/'textometry.instance.toml').read_text(encoding='utf-8-sig'))['textometry']['corpus_root']);dbpath=a.instance/'01_DB/thematic-local-la.sqlite'
        with svc.connection(dbpath) as db:
            check('SQLite quick_check', [x[0] for x in db.execute('PRAGMA quick_check')]==['ok'])
            meta,source=svc.validate(db);r['index_version']=meta['index_version'];check('Index de référence',meta['index_version']==INDEX)
            check('Effectifs source',tuple(meta[k] for k in ('documents','words','associations'))==(8714,211909301,26460321))
            manifest=root/'04_EXPORTS/catholiccorpus-latin/document-manifest.csv';r['manifest_sha256']=tei.sha(manifest);check('Manifeste de référence',r['manifest_sha256']==MANIFEST==source.get('manifest_sha256'))
            r['bank_sha256']=tei.sha(root/'04_EXPORTS/latin-lexicon-v01/lexicon.csv');check('Banque lexicale de référence',r['bank_sha256']==source.get('bank_sha256')=='736049dece87f743b77ec5de4d16215efca2a31e8843ae7fea2a5584e1903855')
            check('Charte et révision TXT',source.get('charter_sha')=='4a4758678f636f15825682aa98b3bc2a89720fc5c864ee36c02998502313ed76' and source.get('source_revision')==tei.TEXT_REV)
            catalog=svc.catalog(db);check('Cibles et profils',len(catalog)==910 and sum(x['docs'] for x in catalog)==2262189)
            check('128 thèmes',sum(x['kind']=='theme' for x in catalog)==128)
            svc.read_calibration(a.instance/'04_EXPORTS/thematic-local-la/textometry/calibration',meta,catalog);check('Calibration compatible',True)
            docs=tei.plan(db,root,meta);cat=tei.load(tei.store(root)/'catalog.json');check('Catalogue TEI compatible',cat['index_version']==INDEX and cat['version']==tei.VERSION and len(cat['rows'])==8714)
            aligned={x['reference_id'] for x in cat['rows'] if x['alignment'] in st.ALIGNED};check('Alignements de référence',len(aligned)==8691 and cat['report']['mapped_ranges']==4450589)
            # Audit-Structure verifies all aligned objects; independently check the 23 excluded objects here.
            n=0
            for d in docs:
                if d['reference_id'] in aligned:continue
                receipt=tei.read_receipt(root,d);raw=tei.rawfile(root,d['reference_id']);svc.local_text(root,d)
                if receipt is None or raw.stat().st_size!=receipt['raw_bytes'] or tei.sha(raw)!=receipt['raw_sha256']:raise ValueError('Objet exclu altéré')
                n+=1
            r['excluded_objects_verified']=n;check('Objets exclus intacts',n==23)
            # Deterministic selection, no performance pass/fail threshold invented.
            selected=sorted((d for d in docs if d['reference_id'] in aligned),key=lambda d:(-d['words'],d['id']))[:3]
            refs=[]
            for d in selected:
                started=time.perf_counter();receipt=tei.read_receipt(root,d);ranges,pos=st.prepare(db,root,d,receipt);prepare=time.perf_counter()-started
                s=max(ranges,key=lambda x:x['end']-x['first']);started=time.perf_counter();prof=st.profile(pos,s,d['words']);duration=time.perf_counter()-started
                if len(prof)!=128:raise ValueError('Profil incomplet')
                refs.append(sc.reference(meta,d,receipt,s));r['large_documents'].append(dict(doc=d['id'],words=d['words'],ranges=len(ranges),division_words=s['end']-s['first'],prepare_seconds=round(prepare,3),profile_seconds=round(duration,3)))
                print('Grande œuvre',d['id'],d['words'],round(prepare,3),'s',flush=True)
            started=time.perf_counter();cmp=sc.compare(db,root,meta,{d['id']:d for d in docs},refs,'idf');r['large_comparison_seconds']=round(time.perf_counter()-started,3);check('Comparaison des trois grandes œuvres',len(cmp['profiles'])==128 and len(cmp['pairs'])==3)
    except Exception as e:r['errors'].append(dict(type=type(e).__name__,phase=r['checks'][-1]['name'] if r['checks'] else 'initialisation'))
    r['complete']=len(r['checks'])==13 and all(x['ok'] for x in r['checks']) and not r['errors'];tei.save(a.out,r);print(json.dumps(r,ensure_ascii=False,indent=2));return 0 if r['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
