"""Exploration statistique en lecture seule. Aucune relation sémantique inférée."""
from __future__ import annotations
import heapq, math
import numpy as np
from . import textometry_map as cm, textometry_mesh as mesh


def discriminant(edges, minimum=100, min_lift=1.0, shrink=100.):
    """Positive log-lift with descriptive support shrinkage, not a p-value."""
    if minimum<1 or min_lift<1 or shrink<0 or not all(map(math.isfinite,(minimum,min_lift,shrink))):raise ValueError('Filtres relationnels invalides.')
    return [dict(r,weight=math.log(r['lift'])*r['blocks']/(r['blocks']+shrink)) for r in edges if r['blocks']>=minimum and r['lift']>=min_lift and r['lift']>1]


def graph(themes,edges):
    adj={t:{} for t in sorted(themes)}
    for r in edges:
        a,b,w=r['a'],r['b'],r['weight']
        if a not in adj or b not in adj or a==b or b in adj[a] or not math.isfinite(w) or w<=0:raise ValueError('Lien relationnel invalide.')
        adj[a][b]=adj[b][a]=w
    return adj


def communities(themes,edges):
    """Deterministic greedy agglomeration maximizing weighted modularity (resolution 1).
    Isolates remain singleton groups. Not a globally optimal partition."""
    adj=graph(themes,edges); groups={t:[t] for t in adj}; degree={t:sum(a.values()) for t,a in adj.items()}; m=sum(degree.values())/2
    internal={t:0. for t in adj}
    if m:
        while True:
            best=None;gain=1e-12
            for a in sorted(adj):
                for b,w in sorted(adj[a].items()):
                    if a>=b:continue
                    d=w/m-degree[a]*degree[b]/(2*m*m)
                    if d>gain:best=(a,b);gain=d
            if best is None:break
            a,b=best;internal[a]+=internal.pop(b)+adj[a].pop(b);adj[b].pop(a)
            for c,w in list(adj[b].items()):
                adj[c].pop(b);adj[a][c]=adj[c][a]=adj[a].get(c,0.)+w
            adj.pop(b);degree[a]+=degree.pop(b);groups[a]+=groups.pop(b)
    q=sum(internal[t]/m-(degree[t]/(2*m))**2 for t in groups) if m else 0.
    rows=sorted((sorted(g) for g in groups.values()),key=lambda g:(-len(g),g))
    return rows,q


def shortest_path(themes,edges,a,b):
    """Exact least-cost path with edge cost 1/weight; no path if disconnected."""
    adj=graph(themes,edges)
    if a not in adj or b not in adj:raise ValueError('Thème inconnu.')
    heap=[(0.,(a,))];best={a:(0.,(a,))}
    while heap:
        cost,path=heapq.heappop(heap);u=path[-1]
        if (cost,path)!=best[u]:continue
        if u==b:return list(path),cost
        for v,w in sorted(adj[u].items()):
            candidate=(cost+1/w,path+(v,))
            if v not in best or candidate<best[v]:best[v]=candidate;heapq.heappush(heap,candidate)
    return [],None


def document_matrix(db,catalog):
    """All completed documents × themes, zero for missing profiles; no writes."""
    themes=sorted(r['target'] for r in catalog if r['kind']=='theme');cols={t:i for i,t in enumerate(themes)}
    docs=[dict(r) for r in db.execute('SELECT d.id,d.words,d.text_path,d.reference_id FROM documents d JOIN stat_docs s ON s.doc=d.id ORDER BY d.id')]
    indices={d['id']:i for i,d in enumerate(docs)};mat=np.zeros((len(docs),len(themes)),dtype=np.float64)
    for doc,t,n in db.execute("SELECT p.doc,p.target,p.n FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE t.kind='theme'"):
        if not 0<n<=docs[indices[doc]]['words']:raise ValueError('Profil documentaire invalide.')
        mat[indices[doc],cols[t]]=n
    return themes,docs,mat


def idf(matrix):
    return 1+np.log((1+len(matrix))/(1+np.count_nonzero(matrix,axis=0)))


def weighted(matrix,weights):
    return np.sqrt(matrix)*weights


def cosine(matrix,query,weights):
    x=weighted(matrix,weights);q=weighted(query,weights);norm=float(np.linalg.norm(q))
    if not norm:raise ValueError('Aucun thème dans le profil de départ.')
    den=np.linalg.norm(x,axis=1)*norm
    return np.clip(np.divide(x@q,den,out=np.zeros(len(x)),where=den>0),0,1)


def ranked_indices(matrix,query,weights,docs,exclude,minimum,limit):
    scores=cosine(matrix,query,weights);shared=np.count_nonzero((matrix>0)&(query>0),axis=1)
    indices=[i for i,d in enumerate(docs) if d['id']!=exclude and shared[i]>=minimum and scores[i]>0]
    indices.sort(key=lambda i:(-float(scores[i]),-int(shared[i]),docs[i]['id']))
    return [(i,float(scores[i]),int(shared[i])) for i in indices[:limit]]


def document_similarity(db,catalog,doc,limit=50,minimum=2,weighting='idf'):
    if not 1<=limit<=200 or not 1<=minimum<=128 or weighting not in ('idf','uniform'):raise ValueError('Paramètres de similarité invalides.')
    themes,docs,matrix=document_matrix(db,catalog);indices={d['id']:i for i,d in enumerate(docs)}
    if doc not in indices:raise ValueError('Document inconnu.')
    q=matrix[indices[doc]];weights=idf(matrix) if weighting=='idf' else np.ones(len(themes))
    ranked=ranked_indices(matrix,q,weights,docs,doc,minimum,limit)
    return dict(source=docs[indices[doc]],themes=len(themes),compared=len(docs)-1,results=[dict(docs[i],score=s,shared=n,common=[themes[j] for j in sorted(np.flatnonzero((matrix[i]>0)&(q>0)),key=lambda j:(-float(math.sqrt(matrix[i,j]*q[j])*weights[j]**2),themes[j]))]) for i,s,n in ranked])


def passage_similarity(db,catalog,source_doc,local_counts,doc_limit=40,limit=50,minimum=2,min_words=100):
    """Two-stage retrieval: exact document ranking then exact block ranking within shortlist.
    Fixed blocks, source document excluded. No original text read during search."""
    if not 1<=doc_limit<=100 or not 1<=limit<=200 or not 1<=minimum<=128 or not 1<=min_words<=200:raise ValueError('Paramètres de passages invalides.')
    themes,docs,matrix=document_matrix(db,catalog);cols={t:i for i,t in enumerate(themes)}
    if source_doc not in {d['id'] for d in docs}:raise ValueError('Document source inconnu.')
    q=np.zeros(len(themes));
    for t,n in local_counts.items():
        if t in cols:
            if type(n)!=int or n<0:raise ValueError('Comptage local invalide.')
            q[cols[t]]=n
    weights=idf(matrix);ranked=ranked_indices(matrix,q,weights,docs,source_doc,minimum,doc_limit)
    # Read one candidate document at a time, including all themes in denominator.
    heap=[];scanned=eligible=0
    for i,_,_ in ranked:
        d=docs[i];words=d['words'];nb=(words+199)//200;scanned+=nb
        counts=np.zeros((nb,len(themes)),dtype=np.float64)
        for t,n,blob in db.execute("SELECT p.target,p.n,p.blocks FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE p.doc=? AND t.kind='theme'",(d['id'],)):
            for block,k in mesh._counts(blob,words,n).items():counts[block,cols[t]]=k
        scores=cosine(counts,q,weights);shared=np.count_nonzero((counts>0)&(q>0),axis=1)
        for b in np.flatnonzero((scores>0)&(shared>=minimum)):
            b=int(b);length=min(200,words-b*200)
            if length<min_words:continue
            eligible+=1;s=float(scores[b]);n=int(shared[b]);key=(s,n,-d['id'],-b)
            if len(heap)>=limit and key<=heap[0][0]:continue
            common=sorted(np.flatnonzero((counts[b]>0)&(q>0)),key=lambda j:(-float(math.sqrt(counts[b,j]*q[j])*weights[j]**2),themes[j]))
            row=dict(d,score=s,shared=n,first=b*200,end=b*200+length,common=[themes[j] for j in common],block=b+1)
            if len(heap)<limit:heapq.heappush(heap,(key,row))
            else:heapq.heapreplace(heap,(key,row))
    return dict(compared_documents=len(docs)-1,shortlisted_documents=len(ranked),blocks_scanned=scanned,eligible_blocks=eligible,results=[r for _,r in sorted(heap,key=lambda x:x[0],reverse=True)])
