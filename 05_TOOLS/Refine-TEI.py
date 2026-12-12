"""Offline repair of mismatched TEI receipts only, with rollback and provenance."""
import argparse, collections, json, os, pathlib, re, shutil, sys, tempfile, time, tomllib
from xml.parsers import expat
ENGINE=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ENGINE/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_tei as tei,textometry_service as svc


def diagnose(path):
    # No content, entities or surrounding text is exported. No DTD expansion.
    raw=path.read_bytes();r={'internal_entity_declarations':len(re.findall(rb'<!ENTITY\s',raw))}
    try:
        encoding='utf-8-sig'
        if raw.startswith((b'\xff\xfe',b'\xfe\xff')):encoding='utf-16'
        elif raw.startswith(b'\x00<'):encoding='utf-16-be'
        elif raw.startswith(b'<\x00'):encoding='utf-16-le'
        else:
            m=re.search(rb'<\?xml[^>]{0,300}\bencoding\s*=\s*[\"\']([A-Za-z0-9._-]+)',raw[:512])
            if m:encoding=m.group(1).decode('ascii')
        text=raw.decode(encoding)
        r['forbidden_xml10_codepoints']={f'U+{ord(c):04X}':n for c,n in collections.Counter(text).items() if not (c in '\t\r\n' or 0x20<=ord(c)<=0xd7ff or 0xe000<=ord(c)<=0xfffd or 0x10000<=ord(c)<=0x10ffff)}
        r['decoding']='ok'
    except (LookupError,UnicodeError) as e:r['decoding']=type(e).__name__
    return r


def main():
    p=argparse.ArgumentParser();p.add_argument('--instance',type=pathlib.Path,required=True);p.add_argument('--non-commercial-research',action='store_true');p.add_argument('--apply',action='store_true');a=p.parse_args()
    if not a.non_commercial_research:p.error('Confirmer la recherche locale non commerciale.')
    instance=a.instance.resolve();root=pathlib.Path(tomllib.loads((instance/'textometry.instance.toml').read_text(encoding='utf-8-sig'))['textometry']['corpus_root'])
    with svc.connection(instance/'01_DB/thematic-local-la.sqlite') as db:meta,_=svc.validate(db);docs=tei.plan(db,root,meta)
    folder=instance/'04_EXPORTS/thematic-local-la/textometry/tei';folder.mkdir(parents=True,exist_ok=True)
    catpath=tei.store(root)/'catalog.json';lock=tei.store(root)/'build.lock';fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL)
    with os.fdopen(fd,'w') as f:f.write(str(os.getpid()))
    backups=[];backup=None;t=time.monotonic()
    try:
        cat=tei.load(catpath);by={d['reference_id']:d for d in docs};rows=cat['rows']
        if cat['version']!=tei.VERSION or cat['index_version']!=meta['index_version'] or len(rows)!=len(by) or len({r['reference_id'] for r in rows})!=len(by) or any(r['reference_id'] not in by or r['text_sha256']!=by[r['reference_id']]['sha256'] for r in rows):raise ValueError('Catalogue incomplet ou incompatible')
        todo=[r for r in rows if r['status']!='parsed' or r['alignment'] not in ('exact_whitespace','exact_substring','exact_insertion','exact_xml_prefix')]
        if a.apply:
            bdir=instance/'07_BACKUPS';bdir.mkdir(parents=True,exist_ok=True);backup=pathlib.Path(tempfile.mkdtemp(prefix='tei-refinement-',dir=bdir))
        def preserve(path):
            if backup is None:return
            dest=backup/f'{len(backups):05d}-{path.name}'
            if path.exists():shutil.copy2(path,dest);backups.append((path,dest))
            else:backups.append((path,None))
            tei.save(backup/'restore-manifest.json',[{'path':str(p),'backup':str(s) if s else None} for p,s in backups])
        results=[];applied=0
        for old in todo:
            rid=old['reference_id'];d=by[rid];r=tei.read_receipt(root,d);path=tei.rawfile(root,rid)
            if not r or r['raw_sha256']!=old['raw_sha256'] or r['status']!=old['status'] or r.get('alignment','')!=old['alignment'] or path.stat().st_size!=r['raw_bytes'] or tei.sha(path)!=r['raw_sha256']:raise ValueError('Reçu ou XML incohérent : '+rid)
            x=dict(reference_id=rid,collection=d['raw_path'].split('/')[1],old_alignment=old['alignment'],status=r['status'],mapped_before=old['mapped'],xml_sha256_ok=True)
            try:tree=tei.parse_xml(path)
            except (ValueError,expat.ExpatError,UnicodeError) as e:
                x.update(error_type=type(e).__name__,xml_diagnostic=diagnose(path))
                if isinstance(e,expat.ExpatError):x.update(error_code=e.code,error_line=e.lineno,error_column=e.offset)
                results.append(x);print(f'{len(results)}/{len(todo)} parse_error {rid}',flush=True);continue
            text=svc.local_text(root,d);ex=tei.extract(tree,text,d['words']);mapped=sum(s.get('mapping')=='range' for s in ex['sections'])
            x.update(new_alignment=ex['alignment'],mapped_after=mapped,sections=len(ex['sections']))
            if mapped>old['mapped'] or (r['status']!='parsed'):
                # Never replace established mappings or source identity.
                if r['status']=='parsed' and old['mapped']!=0:raise ValueError('Plages antérieures non nulles')
                if a.apply:
                    rp=tei.receipt(root,rid);preserve(rp);new={**r,**ex,'status':'parsed','refinement':'tei-0.8.1-exact'};new.pop('error_type',None);tei.save(rp,new);applied+=1
            results.append(x);print(f'{len(results)}/{len(todo)} {ex["alignment"]} {mapped} {rid}',flush=True)
        if a.apply:
            for path in (catpath,folder/'report.json',folder/'errors.json'):preserve(path)
            rep,errs=tei.collect(root,docs,meta);rep.update(command='Refine',stop=None,elapsed_seconds=round(time.monotonic()-t,2));tei.save(folder/'report.json',rep);tei.save(folder/'errors.json',errs)
        else:rep=cat['report']
        report=dict(version='tei-refinement-0.8.1',index_version=meta['index_version'],examined=len(todo),applied=applied,dry_run=not a.apply,alignment_candidates=dict(collections.Counter(x.get('new_alignment','parse_error') for x in results)),coverage=rep,results=results)
        tei.save(folder/'refinement.json',report);print(json.dumps({k:v for k,v in report.items() if k!='results'},ensure_ascii=False,indent=2));return 0
    except BaseException:
        for path,src in reversed(backups):
            if src is None:path.unlink(missing_ok=True)
            else:tei.atomic(path,src.read_bytes())
        raise
    finally:lock.unlink(missing_ok=True)
if __name__=='__main__':raise SystemExit(main())
