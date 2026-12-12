"""Plan/Pilot/Build/Status; receipts are per document, no corpus data in reports."""
import argparse, concurrent.futures, contextlib, json, os, pathlib, sys, time, tomllib
ENGINE=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ENGINE/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_tei as tei,textometry_service as svc

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--instance',type=pathlib.Path,required=True);ap.add_argument('--command',choices=['Plan','Pilot','Build','Status'],required=True);ap.add_argument('--non-commercial-research',action='store_true');ap.add_argument('--workers',type=int,choices=[1,2,3,4],default=2);a=ap.parse_args()
    if not a.non_commercial_research:ap.error('Confirmer --non-commercial-research ; pas de redistribution.')
    instance=a.instance.resolve();root=pathlib.Path(tomllib.loads((instance/'textometry.instance.toml').read_text(encoding='utf-8-sig'))['textometry']['corpus_root'])
    if not root.is_absolute():raise ValueError('corpus_root doit être absolu')
    with svc.connection(instance/'01_DB/thematic-local-la.sqlite') as db:meta,_=svc.validate(db);docs=tei.plan(db,root,meta)
    folder=instance/'04_EXPORTS/thematic-local-la/textometry/tei';folder.mkdir(parents=True,exist_ok=True)
    print(f"{len(docs)} sources XML · {meta['words']} mots · révision {tei.REV}",flush=True)
    if a.command=='Plan':
        result=dict(version=tei.VERSION,index_version=meta['index_version'],raw_revision=tei.REV,documents=len(docs),collections=len({d['raw_path'].split('/')[1] for d in docs}),words=meta['words'],scope='local non-commercial; no redistribution',raw_bytes=None)
        tei.save(folder/'plan.json',result);print(json.dumps(result,indent=2));return 0
    lock=tei.store(root)/'build.lock';lock.parent.mkdir(parents=True,exist_ok=True)
    try:fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL)
    except FileExistsError:raise RuntimeError('Acquisition déjà en cours ou verrou résiduel : vérifier les processus avant suppression manuelle.')
    with os.fdopen(fd,'w') as f:f.write(str(os.getpid()))
    issues={};stop=None;attempted=0;good=0;bad_batches=0;t=time.monotonic()
    try:
        if a.command in ('Pilot','Build'):
            if a.command=='Pilot':
                # One smallest file per collection (30 on current corpus); representative access test, not statistical sample.
                by={}
                for d in sorted(docs,key=lambda d:(d['bytes'],d['reference_id'])):by.setdefault(d['raw_path'].split('/')[1],d)
                selected=list(by.values())
            else:selected=docs
            print(f'{a.command}: {len(selected)} sources, {a.workers} workers',flush=True)
            with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
                for i in range(0,len(selected),a.workers):
                    futures=[(d,pool.submit(tei.process,root,d)) for d in selected[i:i+a.workers]];batch_good=0
                    for d,f in futures:
                        attempted+=1
                        try:
                            r=f.result();batch_good+=1
                            if r['status']=='parsed':good+=1
                            else:issues[d['reference_id']]=r.get('error_type','parse_error')
                        except tei.NetworkStop as e:stop=str(e);issues[d['reference_id']]=str(e)
                        except tei.FetchError as e:issues[d['reference_id']]=str(e)
                        except (OSError,ValueError,KeyError,TypeError) as e:issues[d['reference_id']]=type(e).__name__
                    bad_batches=0 if batch_good else bad_batches+1
                    if attempted%100<a.workers or attempted==len(selected) or stop:print(f'{attempted}/{len(selected)} parsed={good} issues={len(issues)} elapsed={int(time.monotonic()-t)}s',flush=True)
                    if stop or bad_batches>=3:stop=stop or 'Trois lots sans acquisition valide';break
        # Catalog rebuilt from local receipts even on partial runs.
    except KeyboardInterrupt:stop='Interruption utilisateur'
    finally:
        try:
            report,errors=tei.collect(root,docs,meta,issues);report.update(command=a.command,attempted=attempted,parsed_this_run=good,stop=stop,elapsed_seconds=round(time.monotonic()-t,2))
            tei.save(folder/'report.json',report);tei.save(folder/'errors.json',errors);print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
        finally:lock.unlink(missing_ok=True)
    if stop:return 2
    if a.command=='Pilot' and not good:return 3
    # Partial metadata/parse coverage is legitimate, report it without blocking the remaining diagnostic.
    return 0
if __name__=='__main__':raise SystemExit(main())
