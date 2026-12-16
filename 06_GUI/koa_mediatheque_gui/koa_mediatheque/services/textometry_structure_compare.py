"""Editorial reference validation and bounded cross-work similarity, read only."""
import heapq
import math
from bisect import bisect_left
from collections import Counter
import numpy as np
from . import textometry_structure as structure, textometry_tei as tei, textometry_relations as rel, textometry_structure_search as ss

VERSION='structure-compare-0.9.2'
SCHEMA='koa.editorial-reference/1'
FIELDS=('schema','index_version','raw_revision','reference_id','doc','text_sha256','raw_sha256','path','tag','first','end','start_char','end_char')

def reference(meta,d,receipt,section):
    return dict(schema=SCHEMA,index_version=meta['index_version'],raw_revision=tei.REV,reference_id=d['reference_id'],doc=d['id'],text_sha256=d['sha256'],raw_sha256=receipt['raw_sha256'],**{k:section[k] for k in ('path','tag','first','end','start_char','end_char')})

def validate_reference(ref):
    if not isinstance(ref,dict) or set(ref)!=set(FIELDS) or ref['schema']!=SCHEMA or ref['raw_revision']!=tei.REV:raise ValueError('Schéma de référence incompatible')
    for k in ('index_version','text_sha256','raw_sha256'):
        if not isinstance(ref[k],str) or not tei.HEX.fullmatch(ref[k]):raise ValueError('Empreinte invalide')
    if not isinstance(ref['reference_id'],str) or not tei.RID.fullmatch(ref['reference_id']):raise ValueError('Référence source invalide')
    if not isinstance(ref['path'],str) or not ref['path'].startswith('/') or len(ref['path'])>16384 or ref['tag'] not in ss.TAGS:raise ValueError('Chemin TEI invalide')
    if any(type(ref[k]) is not int for k in ('doc','first','end','start_char','end_char')) or not (ref['doc']>0 and 0<=ref['first']<ref['end'] and 0<=ref['start_char']<ref['end_char']):raise ValueError('Positions invalides')
    return ref

def resolve(db,root,meta,ref,docs,cache=None):
    validate_reference(ref)
    if ref['index_version']!=meta['index_version']:raise ValueError('Référence d’un autre index')
    d=docs.get(ref['doc'])
    if d is None or d['reference_id']!=ref['reference_id'] or d['sha256']!=ref['text_sha256']:raise ValueError('Identité documentaire incompatible')
    # Cache only within a single operation; never reuse validated bytes across reruns.
    if cache is not None and d['id'] in cache:r,ranges,pos=cache[d['id']]
    else:
        r=tei.read_receipt(root,d)
        if r is None or r['status']!='parsed' or r['alignment'] not in structure.ALIGNED:raise ValueError('Alignement indisponible')
        ranges,pos=structure.prepare(db,root,d,r)
        if cache is not None:cache[d['id']]=(r,ranges,pos)
    s=next((s for s in ranges if s['path']==ref['path']),None)
    if s is None or reference(meta,d,r,s)!=ref:raise ValueError('Référence modifiée ou périmée')
    return d,s,pos

def counts(pos,s):
    a,b=s['first'],s['end']
    return {t:bisect_left(p,b)-bisect_left(p,a) for t,p in pos.items()}

def bundle(refs):
    if not 1<=len(refs)<=4:raise ValueError('Une à quatre références requises')
    for r in refs:validate_reference(r)
    if len({(r['doc'],r['path']) for r in refs})!=len(refs):raise ValueError('Division dupliquée')
    return dict(schema='koa.editorial-selection/1',references=refs)

def import_bundle(data):
    import json
    if len(data)>262144:raise ValueError('Sélection trop volumineuse')
    x=json.loads(data)
    if not isinstance(x,dict) or set(x)!= {'schema','references'} or x['schema']!='koa.editorial-selection/1' or not isinstance(x['references'],list):raise ValueError('Sélection incompatible')
    return bundle(x['references'])['references']

def compare(db,root,meta,docs,refs,weighting='idf'):
    bundle(refs)
    if len(refs)<2 or weighting not in ('idf','uniform'):raise ValueError('Deux à quatre divisions et pondération valide requises')
    catalog=[dict(target=t,kind='theme') for t, in db.execute("SELECT target FROM stat_targets WHERE kind='theme'")]
    themes,_,matrix=rel.document_matrix(db,catalog);weights=rel.idf(matrix) if weighting=='idf' else np.ones(len(themes))
    values=[];lengths=[];cache={}
    for ref in refs:
        _,s,pos=resolve(db,root,meta,ref,docs,cache);c=counts(pos,s);values.append([c[t] for t in themes]);lengths.append(s['end']-s['first'])
    arr=np.asarray(values,dtype=float);dens=arr/np.array(lengths)[:,None]*1000
    pairs=[]
    for i in range(len(refs)):
        for j in range(i+1,len(refs)):
            score=float(rel.cosine(arr[j:j+1],arr[i],weights)[0]) if arr[i].any() and arr[j].any() else None
            pairs.append(dict(a=i+1,b=j+1,cosine=score,common=int(np.count_nonzero((arr[i]>0)&(arr[j]>0))),only_a=int(np.count_nonzero((arr[i]>0)&(arr[j]==0))),only_b=int(np.count_nonzero((arr[i]==0)&(arr[j]>0)))))
    rows=[dict(target=t,counts=[int(n) for n in arr[:,i]],densities=[float(n) for n in dens[:,i]],spread=float(np.ptp(dens[:,i])),present=int(np.count_nonzero(arr[:,i]))) for i,t in enumerate(themes)]
    return dict(version=VERSION,references=refs,weighting=weighting,lengths=lengths,pairs=pairs,profiles=rows)

def scan_ranges(ranges,pos,themes,q,weights,tags,min_words,minimum):
    """Score all filtered ranges in bounded batches, exact counts from start tokens."""
    positions=[np.asarray(pos[t],dtype=np.int64) for t in themes]
    batch=[]
    def run(batch):
        a=np.array([s['first'] for s in batch]);b=np.array([s['end'] for s in batch]);mat=np.column_stack([np.searchsorted(p,b)-np.searchsorted(p,a) for p in positions])
        scores=rel.cosine(mat,q,weights);shared=np.count_nonzero((mat>0)&(q>0),axis=1)
        for i in np.flatnonzero((scores>0)&(shared>=minimum)):
            yield batch[int(i)],float(scores[i]),int(shared[i])
    for s in ranges:
        if s['tag'] not in tags or s['end']-s['first']<min_words:continue
        batch.append(s)
        if len(batch)==512:yield from run(batch);batch=[]
    if batch:yield from run(batch)

def related(db,root,meta,docs,ref,tags,min_words=100,minimum=2,doc_limit=40,limit=100,weighting='idf',progress=None):
    tags=set(tags)
    if not tags or not tags<=set(ss.TAGS) or any(type(v) is not int for v in (min_words,minimum,doc_limit,limit)) or not (1<=min_words<=1000000 and 1<=minimum<=128 and 1<=doc_limit<=100 and 1<=limit<=200) or weighting not in ('idf','uniform'):raise ValueError('Filtres invalides')
    d,s,pos=resolve(db,root,meta,ref,docs);c=counts(pos,s)
    catalog=[dict(target=t,kind='theme') for t, in db.execute("SELECT target FROM stat_targets WHERE kind='theme'")]
    themes,ds,matrix=rel.document_matrix(db,catalog);q=np.array([c[t] for t in themes],dtype=float);weights=rel.idf(matrix) if weighting=='idf' else np.ones(len(themes))
    if not q.any():raise ValueError('Division source sans thème')
    ranked=rel.ranked_indices(matrix,q,weights,ds,d['id'],minimum,doc_limit)
    report=dict(version=VERSION,source=ref,weighting=weighting,compared_documents=len(ds)-1,shortlisted_documents=len(ranked),scanned_documents=0,excluded=Counter(),ranges=0,matches=0,errors=[],results=[],scope='bounded_document_shortlist',tags=sorted(tags),min_words=min_words,minimum=minimum,doc_limit=doc_limit,limit=limit)
    heap=[];seq=0
    for j,(i,_,_) in enumerate(ranked,1):
        candidate=docs[ds[i]['id']]
        try:
            r=tei.read_receipt(root,candidate)
            if r is None:report['excluded']['missing']+=1
            elif r['status']!='parsed':report['excluded'][r['status']]+=1
            elif r['alignment'] not in structure.ALIGNED:report['excluded'][r['alignment']]+=1
            else:
                ranges,positions=structure.prepare(db,root,candidate,r);report['scanned_documents']+=1
                report['ranges']+=sum(x['tag'] in tags and x['end']-x['first']>=min_words for x in ranges)
                for section,score,shared in scan_ranges(ranges,positions,themes,q,weights,tags,min_words,minimum):
                    report['matches']+=1;seq+=1;key=(score,shared,-candidate['id'],-section['first'],-seq)
                    if len(heap)>=limit and key<=heap[0][0]:continue
                    item=(key,dict(reference=reference(meta,candidate,r,section),score=score,shared=shared,words=section['end']-section['first']))
                    if len(heap)<limit:heapq.heappush(heap,item)
                    else:heapq.heapreplace(heap,item)
        except Exception as e:report['errors'].append(dict(reference_id=candidate['reference_id'],type=type(e).__name__))
        if progress:progress(j,len(ranked))
    report['results']=[r for _,r in sorted(heap,key=lambda x:x[0],reverse=True)]
    report['complete']=not report['errors'] and report['scanned_documents']+sum(report['excluded'].values())==len(ranked)
    return report
