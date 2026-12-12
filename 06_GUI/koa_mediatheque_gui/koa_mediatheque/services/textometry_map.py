"""Read-only cartography over v0.2 statistics and v0.4 exact spans.
No graph database, no inferred semantic edges, no new index.
"""
from __future__ import annotations
import collections, itertools, math, re
from . import textometry_mesh as mesh, textometry_service as svc

THEME=re.compile(r'T(0[1-9]|1[0-6])\.0[1-8]$')
METRICS=('n','density','coverage','peak200','lift')

def domain(t):
    if not THEME.fullmatch(t): raise ValueError('Identifiant de thème invalide.')
    return t[:3]

def corpus_edges(db):
    """Exact compiled distinct-start pair numerator and original block margins."""
    total=db.execute('SELECT coalesce(sum(blocks),0) FROM stat_docs').fetchone()[0]
    margins={t:int(n) for t,n in db.execute('''SELECT p.target,sum(round(p.coverage*d.blocks)) FROM stat_profiles p
        JOIN stat_docs d ON d.doc=p.doc JOIN stat_targets t ON t.target=p.target
        WHERE t.kind='theme' GROUP BY p.target''')}
    result=[];seen=set()
    for a,b,n in db.execute('SELECT a,b,blocks FROM stat_pairs ORDER BY a,b'):
        ma,mb=margins.get(a,0),margins.get(b,0)
        if not THEME.fullmatch(a) or not THEME.fullmatch(b) or a>=b or (a,b) in seen or not 0<n<=min(ma,mb) or max(ma,mb)>total:
            raise ValueError('Paire ou marges incohérentes.')
        seen.add((a,b));result.append(dict(a=a,b=b,blocks=n,a_blocks=ma,b_blocks=mb,lift=n*total/(ma*mb)))
    return result

def neighbors(edges,focus,limit=12,min_blocks=1,min_lift=1.,group='Tous',order='lift'):
    domain(focus)
    if order not in ('lift','blocks') or not 1<=limit<=32 or min_blocks<1 or not math.isfinite(min_lift) or min_lift<0 or (group!='Tous' and not re.fullmatch(r'T(0[1-9]|1[0-6])',group)):
        raise ValueError('Filtre de graphe invalide.')
    rows=[]
    for r in edges:
        if focus not in (r['a'],r['b']) or r['blocks']<min_blocks or r['lift']<min_lift:continue
        t=r['b'] if r['a']==focus else r['a']
        if group!='Tous' and domain(t)!=group:continue
        rows.append(dict(r,target=t))
    return sorted(rows,key=lambda r:(-r[order],-r['blocks'],r['target']))[:limit]

def profiles(db,docs,catalog):
    """Dense theme vectors incl. zeros, preserving independent metric units."""
    docs=tuple(docs)
    if not 1<=len(docs)<=4 or len(set(docs))!=len(docs) or any(type(d)!=int or d<1 for d in docs):raise ValueError('Choisir de 1 à 4 documents distincts.')
    by={r['target']:r for r in catalog if r['kind']=='theme'}
    out=[];identities=[]
    for d in docs:
        identity=db.execute("SELECT d.id,d.text_path,d.words,d.reference_id FROM documents d JOIN stat_docs s ON s.doc=d.id WHERE d.id=?",(d,)).fetchone()
        if not identity:raise ValueError(f'Document {d} absent de la textométrie.')
        identities.append(dict(identity));present={r['target']:r for r in mesh.document_targets(db,d,'theme')}
        for t,g in sorted(by.items()):
            p=present.get(t,dict(n=0,density=0.,coverage=0.,dp=None,peak200=0,ambiguous=0))
            out.append(dict(p,doc=d,target=t,lift=p['density']/g['density'] if g['density'] else 0.))
    return identities,out

def ranked(rows,metric='density',minimum=1,limit=16,group='Tous'):
    if metric not in METRICS or minimum<1 or not 1<=limit<=128:raise ValueError('Classement invalide.')
    return sorted((r for r in rows if r['n']>=minimum and (group=='Tous' or domain(r['target'])==group)),key=lambda r:(-r[metric],-r['n'],r['target']))[:limit]

def eligible_profiles(db,rows,mode,cal,catalog,lift=2.):
    """Use the exact v0.3 predicates, not a second definition of relevance."""
    global_by={r['target']:r for r in catalog}
    eligible=[]
    for r in rows:
        if not r['n']:continue
        t=r['target'];c=cal.get(t)
        if mode in svc.MODES[1:4] and (not c or c['rare_or_small_sample']=='True'):continue
        where,args=svc.predicate(mode,c,lift=lift,global_density=global_by[t]['density'])
        if db.execute('SELECT 1 FROM stat_profiles s JOIN documents d ON d.id=s.doc WHERE s.doc=? AND s.target=? AND '+where,(r['doc'],t,*args)).fetchone():eligible.append(r)
    return eligible


def local_links(spans,targets):
    """Number of distinct exact start positions supporting the SAME span for both targets."""
    targets=set(targets); pairs=collections.defaultdict(set)
    for r in spans:
        for a,b in itertools.combinations(sorted(targets.intersection(r['targets'])),2):pairs[a,b].add(r['start'])
    return [dict(a=a,b=b,shared=len(s)) for (a,b),s in sorted(pairs.items())]

def radial(center,others,label,group,metric):
    """Deterministic layout: no spatial inference, no overlap of node IDs."""
    if center['id'] in {r['id'] for r in others} or len({r['id'] for r in others})!=len(others):raise ValueError('Nœuds dupliqués.')
    nodes=[dict(center,x=0.,y=0.,label=label(center['id']),group=group(center['id']),value=max(0.,float(center[metric])))]
    for i,r in enumerate(others):
        angle=math.pi/2-2*math.pi*i/max(1,len(others));radius=0.9
        nodes.append(dict(r,x=radius*math.cos(angle),y=radius*math.sin(angle),label=label(r['id']),group=group(r['id']),value=max(0.,float(r[metric]))))
    return nodes

def grid_nodes(catalog,label):
    nodes=[]
    for r in catalog:
        if r['kind']!='theme':continue
        t=r['target'];d=int(domain(t)[1:]);i=int(t[-2:]);
        nodes.append(dict(id=t,label=label(t),group=domain(t),x=i,y=17-d,value=r['docs'],n=r['n'],docs=r['docs']))
    return sorted(nodes,key=lambda r:r['id'])

def graph_spec(nodes,edges=(),weight='weight',height=520,overview=False,metric_label='Mesure',edge_label='Poids du lien'):
    """Vega-Lite layered spec. Node click selects stable id; no external assets."""
    by={r['id']:r for r in nodes}
    if len(by)!=len(nodes):raise ValueError('Nœud dupliqué.')
    lines=[]
    for e in edges:
        if e['a'] not in by or e['b'] not in by or e['a']==e['b'] or not math.isfinite(e[weight]) or e[weight]<0:raise ValueError('Lien invalide.')
        a,b=by[e['a']],by[e['b']];lines.append(dict(x=a['x'],y=a['y'],x2=b['x'],y2=b['y'],weight=e[weight],a=a['label'],b=b['label']))
    xd=[.4,8.6] if overview else [-1.22,1.22];yd=[.4,16.6] if overview else [-1.18,1.18]
    x={'field':'x','type':'quantitative','scale':{'domain':xd,'nice':False},'axis':None};y={'field':'y','type':'quantitative','scale':{'domain':yd,'nice':False},'axis':None}
    data=[{k:r[k] for k in ('id','label','group','x','y','value')} for r in nodes]
    for r in data:
        if not math.isfinite(r['value']) or r['value']<0:raise ValueError('Valeur invalide.')
        r['short']=r['id'] if overview else (r['label'][:23]+'…' if len(r['label'])>24 else r['label'])
    layers=[]
    if lines:layers.append({'data':{'values':lines},'mark':{'type':'rule','opacity':.42,'color':'#87939e'},'encoding':{'x':x,'y':y,'x2':{'field':'x2'},'y2':{'field':'y2'},'size':{'field':'weight','type':'quantitative','scale':{'range':[.7,6],'zero':True},'legend':None},'tooltip':[{'field':'a'},{'field':'b'},{'field':'weight','type':'quantitative','title':edge_label,'format':'.4g'}]}})
    layers.append({'data':{'values':data},'mark':{'type':'circle','opacity':.88,'stroke':'white','strokeWidth':1,'cursor':'pointer'},'params':[{'name':'node_pick','select':{'type':'point','fields':['id'],'toggle':False}}],'encoding':{'x':x,'y':y,'color':{'field':'group','type':'nominal','legend':None},'size':{'field':'value','type':'quantitative','scale':{'range':[130,700] if overview else [250,1700],'zero':True},'legend':None},'strokeWidth':{'condition':{'param':'node_pick','empty':False,'value':3},'value':1},'tooltip':[{'field':'label','title':'Cible'},{'field':'group','title':'Groupe'},{'field':'value','type':'quantitative','title':metric_label,'format':'.4g'}]}})
    layers.append({'data':{'values':data},'mark':{'type':'text','dy':-12 if overview else -24,'fontSize':10 if overview else 11,'fontWeight':'bold','color':'#777777' if overview else '#6f7882'},'encoding':{'x':x,'y':y,'text':{'field':'short'}}})
    return {'$schema':'https://vega.github.io/schema/vega-lite/v5.json','height':height,'layer':layers,'resolve':{'scale':{'size':'independent'}},'config':{'view':{'stroke':None}}}

def selected_node(event,allowed):
    try:rows=event['selection']['node_pick']
    except (KeyError,TypeError):return None
    if isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],dict):
        t=rows[0].get('id');return t if isinstance(t,str) and t in allowed else None
    return None
