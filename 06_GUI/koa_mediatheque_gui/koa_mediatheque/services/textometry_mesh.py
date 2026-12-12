"""Read-only navigation over the existing textometry 0.2 tables.
No new schema; candidate start-token counts, not semantic relations.
"""
from __future__ import annotations
import bisect, collections, json, re, zlib
from . import textometry_service as svc

BLOCK = 200
REF_VERSION = 'koa:textometry:passage:1'


def document_targets(db, doc, kind=None):
    sql = '''SELECT p.target,t.kind,p.n,p.density,p.coverage,p.dp,p.peak200,p.ambiguous
             FROM stat_profiles p JOIN stat_targets t USING(target) WHERE p.doc=?'''
    args = [doc]
    if kind is not None:
        sql += ' AND t.kind=?'; args.append(kind)
    return [dict(r) for r in db.execute(sql+' ORDER BY p.n DESC,p.target', args)]


def _rule_lemmas(db):
    out = collections.defaultdict(set)
    for key, lemmas in db.execute("SELECT match_key,lemmas FROM rules WHERE instr(match_key,' ')=0"):
        out[key].update('lemma:'+l for l in lemmas.split('|') if l)
    return out


def local_targets(db, doc, text, starts, first, end):
    """All candidate targets whose start token is in [first,end).
    Count each start once per target, preserve each original span and its candidates.
    Only retain the selected window's positions in memory.
    """
    if not 0 <= first < end <= len(starts) or end-first > 1000:
        raise ValueError('Fenêtre locale invalide.')
    a = starts[first]; b = starts[end] if end < len(starts) else len(text)
    lemmas = _rule_lemmas(db)
    byspan = collections.defaultdict(set)
    target_starts = collections.defaultdict(set)
    for r in db.execute('''SELECT r.theme_id,r.notion_id,r.match_key,p.n,p.positions
                           FROM postings p JOIN rules r ON r.id=p.rule WHERE p.doc=?''', (doc,)):
        target = 'notion:'+r['notion_id'] if r['notion_id'] else r['theme_id']
        targets = {target} | lemmas.get(r['match_key'], set())
        for x,y in svc.decode(r['positions'], r['n']):
            if x >= b: break
            if x < a: continue
            if not x < y <= len(text): raise ValueError('Position hors texte.')
            i = bisect.bisect_left(starts, x, first, end)
            if i == end or starts[i] != x: raise ValueError('Position non alignée.')
            byspan[x,y].update(targets)
            for t in targets: target_starts[t].add(x)
    profiles = [dict(target=t,n=len(s),density=1000*len(s)/(end-first)) for t,s in target_starts.items()]
    profiles.sort(key=lambda r:(-r['n'],r['target']))
    spans = [dict(start=x,end=y,form=text[x:y],targets=sorted(ts)) for (x,y),ts in sorted(byspan.items())]
    return profiles,spans


def _counts(blob, words, expected):
    entries = json.loads(zlib.decompress(blob)); counts = dict(entries)
    nblocks = (words+BLOCK-1)//BLOCK
    if len(entries)!=len(counts) or sum(counts.values())!=expected or any(type(i)!=int or type(n)!=int or not 0<=i<nblocks or not 0<n<=min(BLOCK,words-i*BLOCK) for i,n in counts.items()):
        raise ValueError('Profil de blocs invalide.')
    return counts


def cross_search(db, targets, scope='block', minimum=1):
    """Exact intersection of stored target profiles; fixed block start co-presence.
    In block mode every target has >=minimum starts in the SAME 200-word block.
    A shared ambiguous start may satisfy more than one target, explicitly labelled.
    Document mode requires >=minimum starts in the document for each target.
    """
    targets=tuple(targets)
    if not 2<=len(targets)<=8 or len(set(targets))!=len(targets) or type(minimum)!=int or not 1<=minimum<=200 or scope not in ('block','document'):
        raise ValueError('Recherche croisée invalide (2 à 8 cibles distinctes).')
    marks=','.join('?' for _ in targets)
    if db.execute(f'SELECT count(*) FROM stat_targets WHERE target IN ({marks})',targets).fetchone()[0]!=len(targets):raise ValueError('Cible inconnue.')
    # Use the primary (target,doc) index for intersection, then only read blobs for matching docs.
    sql=f'''WITH eligible AS (SELECT doc FROM stat_profiles WHERE target IN ({marks}) AND n>=? GROUP BY doc HAVING count(*)=?)
      SELECT p.doc,p.target,p.n,{"p.blocks" if scope=='block' else "NULL AS blocks"},d.words,d.text_path,d.reference_id
      FROM eligible e JOIN stat_profiles p ON p.doc=e.doc JOIN documents d ON d.id=e.doc
      WHERE p.target IN ({marks}) ORDER BY p.doc,p.target'''
    cur=db.execute(sql,(*targets,minimum,len(targets),*targets))
    import itertools
    results=[]
    for doc,group in itertools.groupby(cur,key=lambda r:r['doc']):
        rows={r['target']:r for r in group}; first=rows[targets[0]]
        counts={t:rows[t]['n'] for t in targets}; hits=[]
        if scope=='block':
            maps={t:_counts(rows[t]['blocks'],first['words'],counts[t]) for t in targets}
            common=set.intersection(*(set(i for i,n in m.items() if n>=minimum) for m in maps.values()))
            if not common:continue
            hits=[(i,min(m[i] for m in maps.values())) for i in common]
            hits.sort(key=lambda x:(-x[1],x[0]))
        results.append(dict(doc=doc,text_path=first['text_path'],reference_id=first['reference_id'],words=first['words'],counts=counts,matching_blocks=len(hits),best_block=hits[0][0]+1 if hits else None,best_min=hits[0][1] if hits else min(counts.values())))
    results.sort(key=lambda r:(-r['best_min'],-r['matching_blocks'],-min(r['counts'].values()),r['doc']))
    return results


def shared_blocks(db, doc, targets, minimum=1):
    maps=[]
    for t in targets:
        r=db.execute('SELECT p.n,p.blocks,d.words FROM stat_profiles p JOIN documents d ON d.id=p.doc WHERE p.doc=? AND p.target=?',(doc,t)).fetchone()
        if r is None:return []
        maps.append(_counts(r['blocks'],r['words'],r['n']))
    common=set.intersection(*(set(i for i,n in m.items() if n>=minimum) for m in maps))
    return sorted((i+1,min(m[i] for m in maps)) for i in common)


def related_themes(db,target,minimum=1):
    if not re.fullmatch(r'T\d{2}\.\d{2}',target): return []
    rows=[dict(r) for r in db.execute('''SELECT CASE WHEN a=? THEN b ELSE a END AS target,blocks FROM stat_pairs
      WHERE (a=? OR b=?) AND blocks>=? ORDER BY blocks DESC,target''',(target,target,target,minimum))]
    if not rows:return rows
    # Exact positive block margins from existing coverage × number of blocks.
    total=db.execute('SELECT sum(blocks) FROM stat_docs').fetchone()[0]
    margins={t:n for t,n in db.execute('''SELECT p.target,sum(round(p.coverage*d.blocks)) FROM stat_profiles p
           JOIN stat_docs d ON d.doc=p.doc JOIN stat_targets t ON t.target=p.target
           WHERE t.kind='theme' GROUP BY p.target''')}
    for r in rows:
        a,b=margins.get(target,0),margins.get(r['target'],0)
        if not 0<r['blocks']<=min(a,b)<=total:raise ValueError('Marges de cooccurrence incohérentes.')
        r['lift']=r['blocks']*total/(a*b)
    return rows


def make_reference(meta,p,target,first,end,starts,text):
    if not 0<=first<end<=len(starts) or end-first>1000:raise ValueError('Fenêtre invalide.')
    a=starts[first]; b=starts[end] if end<len(starts) else len(text)
    return dict(schema=REF_VERSION,index=meta['index_version'],reference_id=p['reference_id'],sha256=p['sha256'],target=target,first=first,end=end,start_char=a,end_char=b)


def resolve_reference(db,meta,raw):
    if not isinstance(raw,str) or len(raw)>8192:raise ValueError('Référence invalide.')
    r=json.loads(raw)
    if not isinstance(r,dict) or set(r)!={'schema','index','reference_id','sha256','target','first','end','start_char','end_char'} or r['schema']!=REF_VERSION or r['index']!=meta['index_version']:raise ValueError('Référence ou version incompatible.')
    if not all(isinstance(r[k],str) for k in ('reference_id','sha256','target')) or not re.fullmatch('[0-9a-f]{64}',r['sha256']):raise ValueError('Identité invalide.')
    if any(type(r[k])!=int for k in ('first','end','start_char','end_char')) or not 0<=r['first']<r['end']<=r['first']+1000 or not 0<=r['start_char']<r['end_char']:raise ValueError('Positions invalides.')
    d=db.execute('SELECT id,words FROM documents WHERE reference_id=? AND sha256=?',(r['reference_id'],r['sha256'])).fetchone()
    if not d or r['end']>d['words'] or not db.execute('SELECT 1 FROM stat_profiles WHERE doc=? AND target=?',(d['id'],r['target'])).fetchone():raise ValueError('Document ou cible indisponible.')
    return d['id'],r


def verify_reference(r,starts,text):
    a=starts[r['first']]; b=starts[r['end']] if r['end']<len(starts) else len(text)
    if (a,b)!=(r['start_char'],r['end_char']):raise ValueError('Offsets de la référence non concordants.')
