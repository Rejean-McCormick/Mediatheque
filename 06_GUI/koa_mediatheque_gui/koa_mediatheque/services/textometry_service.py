"""Read-only textometry 0.2 adapter; no text export or database migration."""
from __future__ import annotations
import array, bisect, collections, contextlib, csv, hashlib, html, json, math, re, sqlite3, struct, zlib
from pathlib import Path

WORD = re.compile(r'[^\W\d_]+', re.UNICODE)
MODES = ('Exhaustive', 'Essentielle', 'Concentrée', 'Transversale', 'Spécifique')
SORT = {'Occurrences':'s.n DESC', 'Densité':'s.density DESC', 'Concentration (200 mots)':'s.peak200 DESC', 'Couverture':'s.coverage DESC', 'Dispersion':'s.dp ASC', 'Surreprésentation':'s.density DESC'}

@contextlib.contextmanager
def connection(path):
    with contextlib.closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True, timeout=15)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        yield db

def validate(db):
    meta = {k:json.loads(v) for k,v in db.execute('SELECT k,v FROM stat_meta')}
    source = {k:json.loads(v) for k,v in db.execute('SELECT k,v FROM metadata')}
    state = db.execute('SELECT finalized FROM stat_state WHERE id=1').fetchone()
    actual = tuple(db.execute('SELECT count(*),coalesce(sum(words),0),coalesce(sum(associations),0) FROM stat_docs').fetchone())
    if (meta.get('version')!='textometry-0.2.0' or source.get('version')!='latin-mesh-0.1.0' or meta.get('language')!='la' or not state or state[0]!=1 or source.get('index_version')!=meta.get('index_version') or actual!=(meta.get('documents'),meta.get('words'),meta.get('associations')) or db.execute('SELECT count(*) FROM stat_errors').fetchone()[0]):
        raise ValueError('Index/statistiques incomplets ou incompatibles.')
    return meta,source

def read_calibration(folder, meta, catalog):
    folder=Path(folder)
    report=json.loads((folder/'calibration-report.json').read_text(encoding='utf-8-sig'))
    if (report.get('index_version')!=meta['index_version'] or report.get('targets')!=len(catalog) or report.get('profiles_checked')!=sum(r['docs'] for r in catalog) or report.get('min_words_for_ranked_presets')!=200 or report.get('min_positive_eligible_docs_for_percentiles_used_in_presets')!=20 or report.get('percentile_method')!='nearest rank among present documents of >=200 words'):
        raise ValueError('Calibration incompatible avec cet index.')
    with (folder/'calibration.csv').open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f,delimiter=';'))
    by={r['target']:r for r in rows}
    if len(by)!=len(rows) or set(by)!={r['target'] for r in catalog}:raise ValueError('Cibles de calibration incohérentes.')
    for r in catalog:
        c=by[r['target']]; eligible=int(c['docs_200plus']); rare=c['rare_or_small_sample']=='True'
        if c['kind']!=r['kind'] or int(c['docs_present'])!=r['docs'] or eligible+int(c['docs_short'])!=r['docs'] or rare!=(eligible<20):raise ValueError('Effectifs de calibration incohérents.')
        if not rare:
            for k in ('density_p90','coverage_p75','local_min'):
                v=float(c[k]);
                if not math.isfinite(v) or v<0:raise ValueError('Seuil invalide.')
            if not 0<=float(c['coverage_p75'])<=1 or int(c['local_min'])<2 or int(c['local_min'])!=max(2,int(c['peak200_p90'])):raise ValueError('Seuil incohérent.')
    return by

def catalog(db):
    return [dict(r) for r in db.execute('SELECT t.target,t.kind,g.n,g.docs,g.ambiguous,g.density FROM stat_targets t JOIN stat_global g USING(target) ORDER BY t.target')]

def predicate(mode,c,minimum=1,density=0.,coverage=0.,peak=0,lift=1.,global_density=0.):
    if mode not in MODES or minimum<1 or density<0 or not 0<=coverage<=1 or peak<0 or lift<1 or not all(math.isfinite(v) for v in (density,coverage,lift)):raise ValueError('Filtres invalides.')
    terms=['s.n>=?','s.density>=?','s.coverage>=?','s.peak200>=?']; args=[minimum,density,coverage,peak]
    if mode in MODES[1:4]:
        if not c or c['rare_or_small_sample']=='True':raise ValueError('Échantillon insuffisant pour ce mode calibré.')
        terms.append('d.words>=200')
        if mode=='Essentielle':terms.append('((s.n>=2 AND s.density>=?) OR s.peak200>=?)');args.extend([float(c['density_p90']),int(c['local_min'])])
        elif mode=='Concentrée':terms.append('s.peak200>=?');args.append(int(c['local_min']))
        else:terms.append('s.n>=2 AND s.sections>=2 AND s.coverage>=?');args.append(float(c['coverage_p75']))
    elif mode=='Spécifique':
        terms.append('s.density>=? AND s.n>=2');args.append(global_density*lift)
    return ' AND '.join(terms),args

def search(db,target,mode,c,sort='Densité',page=0,page_size=50,minimum=1,density=0.,coverage=0.,peak=0,lift=2.):
    if sort not in SORT or page<0 or not 1<=page_size<=200:raise ValueError('Pagination invalide.')
    g=db.execute('SELECT * FROM stat_global WHERE target=?',(target,)).fetchone()
    if not g:raise ValueError('Cible inconnue.')
    where,args=predicate(mode,c,minimum,density,coverage,peak,lift,g['density']);args=[target,*args]
    base=' FROM stat_profiles s JOIN documents d ON d.id=s.doc WHERE s.target=? AND '+where
    count=db.execute('SELECT count(*)'+base,args).fetchone()[0]
    sql='SELECT s.doc,s.n,s.ambiguous,s.density,s.coverage,s.dp,s.peak50,s.peak200,s.peak1000,s.sections,d.words,d.text_path,d.reference_id'+base+' ORDER BY '+SORT[sort]+',s.doc LIMIT ? OFFSET ?'
    rows=[dict(r) for r in db.execute(sql,(*args,page_size,page*page_size))]
    for r in rows:r['lift']=r['density']/g['density'] if g['density'] else 0
    return count,rows

def profile(db,doc,target):
    p=db.execute('SELECT s.*,d.words,d.text_path,d.reference_id,d.sha256,d.bytes,d.attribution,d.source_url,d.text_url,d.rights,d.redistribution FROM stat_profiles s JOIN documents d ON d.id=s.doc WHERE s.doc=? AND s.target=?',(doc,target)).fetchone()
    if not p:raise ValueError('Profil absent.')
    p=dict(p);counts=dict(json.loads(zlib.decompress(p.pop('blocks'))));nblocks=(p['words']+199)//200
    if sum(counts.values())!=p['n'] or any(not isinstance(i,int) or not 0<=i<nblocks or not 0<n<=min(200,p['words']-200*i) for i,n in counts.items()):raise ValueError('Profil de blocs invalide.')
    cumulative=0;blocks=[]
    for i in range(nblocks):
        n=counts.get(i,0);length=min(200,p['words']-i*200);cumulative+=n
        blocks.append(dict(block=i+1,words=length,n=n,density=1000*n/length,cumulative=cumulative))
    sections=[]
    for i in range(0,nblocks,5):
        part=blocks[i:i+5];n=sum(x['n'] for x in part);w=sum(x['words'] for x in part);sections.append(dict(section=i//5+1,words=w,n=n,density=1000*n/w))
    return p,blocks,sections

def decode(blob,n):
    raw=zlib.decompress(blob)
    if len(raw)!=8*n:raise ValueError('Postings invalides.')
    start=0
    for delta,length in struct.iter_unpack('<II',raw):
        start+=delta
        if length==0:raise ValueError('Position vide.')
        yield start,start+length

def local_text(root,p):
    h=p['sha256']
    if not re.fullmatch('[0-9a-f]{64}',h) or p['rights']!='research_noncommercial' or p['redistribution']!='review':raise ValueError('Objet ou politique incompatible.')
    base=(Path(root)/'02_STORAGE/catholiccorpus-latin/objects').resolve();path=(base/h[:2]/(h+'.txt')).resolve()
    if not path.is_relative_to(base):raise ValueError('Objet hors du stockage.')
    raw=path.read_bytes()
    if len(raw)!=p['bytes'] or hashlib.sha256(raw).hexdigest()!=h:raise ValueError('Objet local modifié : empreinte incorrecte.')
    return raw.decode('utf-8-sig')

def occurrences(db,doc,target,text,expected):
    # Exactly the v0.2 rulemap semantics: all candidates for a single normalized key.
    candidates=set()
    if target.startswith('lemma:'):
        lemma=target[6:]
        for key,lemmas in db.execute("SELECT match_key,lemmas FROM rules WHERE instr(match_key,' ')=0"):
            if lemma in lemmas.split('|'):candidates.add(key)
    spans=collections.defaultdict(set)
    for r in db.execute('SELECT r.rule_id,r.theme_id,r.notion_id,r.match_key,p.n,p.positions FROM postings p JOIN rules r ON r.id=p.rule WHERE p.doc=?',(doc,)):
        t='notion:'+r['notion_id'] if r['notion_id'] else r['theme_id']
        if target!=t and r['match_key'] not in candidates:continue
        for a,b in decode(r['positions'],r['n']):
            if not 0<=a<b<=len(text):raise ValueError('Position hors texte.')
            spans[a,b].add(r['rule_id'])
    if len({a for a,b in spans})!=expected:raise ValueError('Positions et profil statistique non concordants.')
    starts=array.array('I',(m.start() for m in WORD.finditer(text)))
    breaks=[m.end() for m in re.finditer(r'\r?\n[ \t]*\r?\n+',text)]
    rows=[]
    for (a,b),rules in sorted(spans.items()):
        i=bisect.bisect_left(starts,a)
        if i==len(starts) or starts[i]!=a:raise ValueError('Position non alignée.')
        rows.append(dict(token=i,start=a,end=b,form=text[a:b],block=i//200+1,section=i//1000+1,paragraph=bisect.bisect_right(breaks,a)+1,rules=' | '.join(sorted(rules))))
    return rows,starts

def highlighted(text, rows, a,b):
    """Escaped HTML only; merge overlapping spans for legibility."""
    spans=[]
    for r in rows:
        x,y=max(a,r['start']),min(b,r['end'])
        if x>=y:continue
        if spans and x<=spans[-1][1]:spans[-1][1]=max(y,spans[-1][1])
        else:spans.append([x,y])
    out=[];last=a
    for x,y in spans:out.extend((html.escape(text[last:x]),'<mark>'+html.escape(text[x:y])+'</mark>'));last=y
    out.append(html.escape(text[last:b]))
    return '<div style="white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7">'+''.join(out)+'</div>'
