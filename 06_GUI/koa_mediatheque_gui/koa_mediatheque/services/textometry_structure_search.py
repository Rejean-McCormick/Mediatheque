"""Read-only editorial intersection and hierarchy over validated v0.9 ranges."""
from bisect import bisect_left
from collections import Counter, defaultdict
from itertools import combinations
import heapq
import time
from . import textometry_structure as st, textometry_tei as tei, textometry_service as svc

VERSION='structure-search-0.9.1'
TAGS=sorted(tei.STRUCT-tei.MILE)
SORTS=('frequency','density','lift')

def hierarchy(sections):
    """Nearest recorded structural ancestor, never inferred from token intervals."""
    by={s['path']:s for s in sections if s['tag'] not in tei.MILE}
    if len(by)!=sum(s['tag'] not in tei.MILE for s in sections):raise ValueError('Chemin structurel dupliqué')
    children=defaultdict(list);parents={}
    for path in by:
        parent=path.rpartition('/')[0]
        while parent and parent not in by:parent=parent.rpartition('/')[0]
        parent=parent or None
        parents[path]=parent;children[parent].append(path)
    return by,parents,dict(children)

def context(ranges,first,end):
    if type(first) is not int or type(end) is not int or not 0<=first<end:raise ValueError('Passage invalide')
    contained=[];overlap=[]
    for s in ranges:
        a,b=s['first'],s['end']
        if a<=first and end<=b:contained.append(s)
        elif a<end and first<b:overlap.append(s)
    contained.sort(key=lambda s:(s['end']-s['first'],-s['path'].count('/'),s['path']))
    overlap.sort(key=lambda s:(-min(s['end'],end)+max(s['first'],first),s['end']-s['first'],s['path']))
    return contained,overlap

def candidates(db,targets,minimum):
    targets=tuple(targets)
    if not 2<=len(targets)<=8 or len(set(targets))!=len(targets) or type(minimum) is not int or not 1<=minimum<=200:raise ValueError('Deux à huit thèmes distincts requis')
    marks=','.join('?' for _ in targets)
    if db.execute(f"SELECT count(*) FROM stat_targets WHERE kind='theme' AND target IN ({marks})",targets).fetchone()[0]!=len(targets):raise ValueError('Thème inconnu')
    return {r[0] for r in db.execute(f'SELECT doc FROM stat_profiles WHERE target IN ({marks}) AND n>=? GROUP BY doc HAVING count(*)=?',(*targets,minimum,len(targets)))}

def intersections(ranges,pos,targets,words,tags,minimum,min_words):
    for s in ranges:
        a,b=s['first'],s['end'];w=b-a
        if s['tag'] not in tags or w<min_words:continue
        counts={t:bisect_left(pos[t],b)-bisect_left(pos[t],a) for t in targets}
        if min(counts.values())<minimum:continue
        density=min(counts.values())*1000/w
        lifts=[st.measure(pos[t],a,b,words,False)['lift_rest'] for t in targets]
        yield dict(path=s['path'],tag=s['tag'],first=a,end=b,words=w,counts=counts,frequency=min(counts.values()),density=density,lift=min(lifts) if all(x is not None for x in lifts) else None)

def search(db,root,docs,targets,tags,minimum=1,min_words=1,sort='frequency',limit=1000,progress=None):
    """Exhaustive eligible-document scan, exact count; only top limit retained."""
    targets=tuple(targets);tags=set(tags)
    if not tags or not tags<=set(TAGS) or type(min_words) is not int or min_words<1 or sort not in SORTS or type(limit) is not int or not 1<=limit<=5000:raise ValueError('Filtres structurels invalides')
    ids=candidates(db,targets,minimum);selected=[d for d in docs if d['id'] in ids]
    report=dict(version=VERSION,documents=len(docs),candidates=len(selected),examined=0,aligned=0,excluded=Counter(),ranges=0,matches=0,matching_docs=0,by_tag=Counter(),errors=[],rows=[],limit=limit,targets=list(targets),tags=sorted(tags),minimum=minimum,min_words=min_words,sort=sort)
    heap=[];seq=0;start=time.monotonic()
    for d in selected:
        try:
            receipt=tei.read_receipt(root,d)
            if receipt is None:report['excluded']['missing']+=1
            elif receipt['status']!='parsed':report['excluded'][receipt['status']]+=1
            elif receipt['alignment'] not in st.ALIGNED:report['excluded'][receipt['alignment']]+=1
            else:
                ranges,pos=st.prepare(db,root,d,receipt)
                report['aligned']+=1;report['ranges']+=sum(s['tag'] in tags and s['end']-s['first']>=min_words for s in ranges)
                hit=False
                for r in intersections(ranges,pos,targets,d['words'],tags,minimum,min_words):
                    hit=True;report['matches']+=1;report['by_tag'][r['tag']]+=1;seq+=1
                    r.update(doc=d['id'],reference_id=d['reference_id'],text_sha256=d['sha256'],raw_sha256=receipt['raw_sha256'])
                    score=r[sort];key=(score if score is not None else -1,-d['id'],-r['first'],-seq)
                    item=(key,r)
                    if len(heap)<limit:heapq.heappush(heap,item)
                    elif key>heap[0][0]:heapq.heapreplace(heap,item)
                report['matching_docs']+=hit
        except Exception as exc:report['errors'].append(dict(reference_id=d['reference_id'],type=type(exc).__name__))
        report['examined']+=1
        if progress:progress(report['examined'],len(selected))
    report['rows']=[r for _,r in sorted(heap,key=lambda item:item[0],reverse=True)]
    report['complete']=report['examined']==len(selected) and not report['errors'] and report['aligned']+sum(report['excluded'].values())==len(selected)
    report['elapsed_seconds']=round(time.monotonic()-start,2)
    return report

def window(section,positions,target,targets=()):
    a,b=section['first'],section['end'];p=positions[target];i=bisect_left(p,a)
    if i==len(p) or p[i]>=b:raise ValueError('Thème absent de la division')
    # Open around the first occurrence of selected theme, within the division.
    first=max(a,p[i]-50);end=min(b,first+200)
    return dict(first=first,end=end,cross_targets=list(targets))

def local_pairs(positions,section,targets):
    a,b=section['first'],section['end'];sets={t:set(positions[t][bisect_left(positions[t],a):bisect_left(positions[t],b)]) for t in targets}
    return [dict(a=x,b=y,n_a=len(sets[x]),n_b=len(sets[y]),shared_starts=len(sets[x]&sets[y]),distinct_starts=bool(sets[x] and sets[y] and len(sets[x]|sets[y])>1)) for x,y in combinations(targets,2)]
