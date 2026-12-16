"""Exact, on-demand editorial statistics over v0.2 postings and v0.8.1 receipts.
No new database, no text export. Counts are distinct start tokens per target.
"""
from __future__ import annotations
import array
from bisect import bisect_left
from collections import Counter
from . import textometry_service as svc, textometry_tei as tei

VERSION = 'structure-0.9.0'
ALIGNED = frozenset(('exact_whitespace','exact_substring','exact_insertion','exact_xml_prefix'))

def token_offsets(text, words):
    starts, ends = array.array('I'), array.array('I')
    for m in svc.WORD.finditer(text):
        starts.append(m.start()); ends.append(m.end())
    if len(starts) != words or not words:
        raise ValueError('Effectif lexical incompatible')
    return starts, ends

def validated_ranges(receipt, starts, text_length):
    if receipt['status'] != 'parsed' or receipt['alignment'] not in ALIGNED:
        if any(s.get('mapping') == 'range' for s in receipt.get('sections', [])):
            raise ValueError('Plages présentes malgré un alignement non admis')
        return []
    out=[]; paths=set()
    for s in receipt['sections']:
        if s.get('mapping') != 'range': continue
        # Milestones are not divisions of lexical content.
        if s['tag'] in tei.MILE: continue
        a,b=s['first'],s['end']
        if (type(a) is not int or type(b) is not int or not 0<=a<b<=len(starts)
            or s['start_char'] != starts[a] or s['end_char'] != (starts[b] if b<len(starts) else text_length)
            or not s['path'] or s['path'] in paths):
            raise ValueError('Plage TEI invalide ou dupliquée')
        paths.add(s['path']);out.append(s)
    return out

def theme_positions(db, doc, starts, ends):
    """Match v0.2 rulemap; verify all theme totals and both token boundaries."""
    targets={t for (t,) in db.execute("SELECT target FROM stat_targets WHERE kind='theme'")}
    expected=dict(db.execute("SELECT p.target,p.n FROM stat_profiles p JOIN stat_targets t ON t.target=p.target WHERE p.doc=? AND t.kind='theme'",(doc,)))
    found={t:set() for t in targets}
    for r in db.execute("""SELECT r.theme_id,r.match_key,p.n,p.positions FROM postings p JOIN rules r ON r.id=p.rule
        WHERE p.doc=? AND coalesce(r.notion_id,'')=''""",(doc,)):
        target,key,n,blob=r
        if target not in found: raise ValueError('Thème de règle inconnu')
        length=len(key.split())
        for a,b in svc.decode(blob,n):
            i=bisect_left(starts,a); j=i+length-1
            if i>=len(starts) or starts[i]!=a or j<i or j>=len(ends) or ends[j]!=b:
                raise ValueError('Position lexicale incompatible')
            found[target].add(i)
    if {t:len(p) for t,p in found.items() if p} != expected:
        raise ValueError('Effectifs thématiques non concordants avec v0.2')
    return {t:sorted(p) for t,p in sorted(found.items())}

def prepare(db, root, d, receipt):
    if receipt is None or receipt['status']!='parsed':raise ValueError('Notice TEI non analysée')
    if receipt['reference_id']!=d['reference_id'] or receipt['text_sha256']!=d['sha256']:
        raise ValueError('Identité documentaire incompatible')
    raw=tei.rawfile(root,d['reference_id'])
    if raw.stat().st_size!=receipt['raw_bytes'] or tei.sha(raw)!=receipt['raw_sha256']:
        raise ValueError('Empreinte XML incompatible')
    text=svc.local_text(root,d); starts,ends=token_offsets(text,d['words'])
    ranges=validated_ranges(receipt,starts,len(text))
    return ranges, theme_positions(db,d['id'],starts,ends)

def measure(positions,a,b,words, concentration=True):
    if not 0<=a<b<=words:raise ValueError('Intervalle de mots invalide')
    left,right=bisect_left(positions,a),bisect_left(positions,b)
    n=right-left; w=b-a; rest_words=words-w; rest_n=len(positions)-n
    density=1000*n/w; rest_density=1000*rest_n/rest_words if rest_words else None
    peak=None
    if concentration:
        peak=0; k=left
        for j in range(left,right):
            while positions[j]-positions[k]>=200:k+=1
            peak=max(peak,j-k+1)
    return dict(n=n,words=w,density=density,rest_n=rest_n,rest_words=rest_words,
                rest_density=rest_density,lift_rest=density/rest_density if rest_density else None,
                rest_zero=bool(rest_words and not rest_n),expected=w*len(positions)/words,
                peak200=peak)

def profile(positions, section, words):
    return [dict(target=t,**measure(p,section['first'],section['end'],words)) for t,p in positions.items()]

def progression(positions,sections,words):
    """Rows in source order. Rows may overlap; no summation across them."""
    return [dict(path=s['path'],tag=s['tag'],first=s['first'],end=s['end'],**measure(positions,s['first'],s['end'],words,False)) for s in sections]

def covered_words(sections):
    """Union length, never sum nested ranges."""
    total=0; end=0
    for a,b in sorted((s['first'],s['end']) for s in sections):
        if b>end:total+=b-max(a,end);end=b
    return total
