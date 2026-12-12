"""Read-only bibliographic candidates from source paths; no automatic authority merges."""
from __future__ import annotations
import collections, csv, re, unicodedata
from pathlib import Path, PurePosixPath
from . import textometry_service as svc
from . import textometry_relations as rel

UNKNOWN='Non renseigné'
EDITION=re.compile(r'\s*\[(?:CSEL|CCSL|CCCM|PL|PG)\]\s*',re.I)
UNCERTAIN=re.compile(r'\b(?:anonym\w*|incert\w*|pseudo\w*|ignot\w*|sine nomine|unknown|auctores varii|auctor(?:es)? ignot\w*|s\.\s*n\.)',re.I)
YEAR=re.compile(r'(?<!\d)([1-9]\d{3})(?!\d)')
GENRE={'Poetica':'Poésie','Grammatici Latini':'Grammaire','Mathematica':'Mathématiques','Itinera':'Voyages','Philosophica':'Philosophie','Theologica':'Théologie','Historica':'Histoire','Hagiographica':'Hagiographie','Acta Sanctorum':'Hagiographie','Corpus epistolarum Bullingeri':'Correspondance','Dissertationes':'Dissertations','Encyclopediae':'Encyclopédies','Libri sacri':'Textes religieux','Versiones latinae':'Traductions latines'}

def key(s):return ' '.join(unicodedata.normalize('NFC',s).casefold().split())

def parse_path(path):
    p=PurePosixPath(path);collection=p.parts[1] if len(p.parts)>=3 else UNKNOWN
    stem=p.stem; title=stem; author=''; edition=''; flags=[]; depth=0; start=0; pair=None
    # Source filenames use Title (Author), edition. Nested name parentheses preserved.
    for i,ch in enumerate(stem):
        if ch=='(':
            if depth==0:start=i
            depth+=1
        elif ch==')':
            if not depth:flags.append('parenthèse isolée');continue
            depth-=1
            if depth==0:
                tail=stem[i+1:].strip()
                if stem[:start].strip() and (not tail or tail.startswith(',')):
                    pair=(start,i);break
    if pair:
        a,b=pair; title=stem[:a].strip();author=stem[a+1:b].strip();edition=stem[b+1:].strip().lstrip(',').strip()
        if not author or not any(c.isalpha() for c in author) or re.match(r'^(?:CSEL|CCSL|CCCM|PL|PG|vers\.|ed\.|publ\.)\b',author,re.I):
            flags.append('parenthèse non identifiante');author='';title=stem;edition=''
    else:flags.append('auteur non extractible')
    if depth or stem.count('(')!=stem.count(')') or stem.count('[')!=stem.count(']'):flags.append('délimiteurs incomplets')
    if len(stem)>=78:flags.append('nom possiblement tronqué')
    if author and UNCERTAIN.search(author):flags.append('attribution anonyme ou incertaine')
    if author and re.search(r'\?|\bet alii\b|\bet al\.',author,re.I):flags.append('attribution multiple ou incertaine')
    # Collection label only; no inferred date or religious affiliation.
    return dict(collection=collection,title=title,author=author,edition=edition,genre=GENRE.get(collection,UNKNOWN),date_hints=sorted(set(YEAR.findall(title))),flags=flags,method='nom du fichier',date=None,date_evidence='',evidence='')

def load_review(path,refs):
    """Optional locally reviewed assertions, exact reference and hash, evidence mandatory."""
    if not Path(path).is_file():return {}
    result={}
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f,delimiter=';');required={'reference_id','sha256','author','title','composition_year','evidence'}
        if not required.issubset(reader.fieldnames or []):raise ValueError('Colonnes bibliographiques de révision manquantes.')
        for r in reader:
            rid=r['reference_id'];evidence=r['evidence'].strip()
            if rid in result or rid not in refs or r['sha256'].lower()!=refs[rid] or not evidence:raise ValueError('Révision bibliographique non liée à une référence/empreinte unique ou sans preuve.')
            year=r['composition_year'].strip();year=int(year) if year else None
            if year is not None and (year==0 or not -4000<=year<=2100):raise ValueError('Année de composition hors limites.')
            result[rid]=dict(author=r['author'].strip(),title=r['title'].strip(),date=year,evidence=evidence)
    return result

def century(year):
    if year is None:return UNKNOWN
    return f'{(abs(year)-1)//100+1}e siècle '+('av. J.-C.' if year<0 else 'ap. J.-C.')

def identify(r,override=None):
    r=dict(r);r.update(parse_path(r['text_path']))
    if override:
        for field in ('title','author'):
            if override[field]:r[field]=override[field]
        r.update(method='révision locale documentée',date=override['date'],evidence=override['evidence'],date_evidence=override['evidence'] if override['date'] is not None else '')
    r['period']=century(r['date']);r['author_key']=key(r['author']) if r['author'] and not UNCERTAIN.search(r['author']) and not re.search(r'\?|\bet alii\b|\bet al\.',r['author'],re.I) else ''
    r['work_key']=(r['author_key'],key(EDITION.sub(' ',r['title']))) if r['author_key'] else None
    return r

def metadata(db,review_path):
    rows=[dict(r) for r in db.execute('SELECT d.id,d.reference_id,d.sha256,d.text_path,d.words,d.text_url,d.raw_url,d.source_url,d.attribution,d.rights,d.redistribution FROM documents d JOIN stat_docs s ON s.doc=d.id ORDER BY d.id')]
    review=load_review(review_path,{r['reference_id']:r['sha256'] for r in rows})
    return [identify(r,review.get(r['reference_id'])) for r in rows]

def groups(rows,field):
    if field not in ('author_key','work_key','collection','genre','period'):raise ValueError('Regroupement inconnu.')
    out=collections.defaultdict(list)
    for r in rows:
        k=r[field]
        if k:out[k].append(r)
    return sorted(out.items(),key=lambda v:(-len(v[1]),str(v[0])))

def summary(rows):
    return dict(documents=len(rows),words=sum(r['words'] for r in rows),author_labels=sum(bool(r['author']) for r in rows),groupable_authors=sum(bool(r['author_key']) for r in rows),author_groups=len(groups(rows,'author_key')),work_groups=len(groups(rows,'work_key')),multi_document_work_groups=sum(len(rs)>1 for _,rs in groups(rows,'work_key')),collections=len(groups(rows,'collection')),genre_labels=sum(r['genre']!=UNKNOWN for r in rows),dated=sum(r['date'] is not None for r in rows),reviewed=sum(r['method']=='révision locale documentée' for r in rows),date_hints=sum(bool(r['date_hints']) for r in rows))

def aggregate(db,catalog,rows,matrix_data=None):
    ids={r['id'] for r in rows}
    if not ids:raise ValueError('Groupe vide.')
    themes,docs,mat=matrix_data if matrix_data is not None else rel.document_matrix(db,catalog)
    idx=[i for i,r in enumerate(docs) if r['id'] in ids]
    if len(idx)!=len(ids):raise ValueError('Document absent de la matrice.')
    counts=mat[idx];words=sum(docs[i]['words'] for i in idx);global_words=sum(d['words'] for d in docs);glob=mat.sum(axis=0)
    result=[]
    for j,t in enumerate(themes):
        n=int(counts[:,j].sum());present=int((counts[:,j]>0).sum());density=1000*n/words if words else 0;baseline=1000*float(glob[j])/global_words if global_words else 0
        result.append(dict(target=t,n=n,documents=present,coverage=present/len(idx),density=density,lift=density/baseline if baseline else 0))
    return dict(documents=len(idx),words=words,profiles=result)

def compare_texts(db,root,a,b,max_words=500000):
    """Exact sets of normalized 5-token shingles, only selected pair. No text returned."""
    if a==b:raise ValueError('Choisir deux documents distincts.')
    sets=[];sizes=[]
    for doc in (a,b):
        r=db.execute('SELECT * FROM documents WHERE id=?',(doc,)).fetchone()
        if r is None or r['words']>max_words:raise ValueError('Document absent ou supérieur à la limite de comparaison.')
        text=svc.local_text(root,dict(r));tokens=[unicodedata.normalize('NFC',m.group()).casefold() for m in svc.WORD.finditer(text)]
        if len(tokens)!=r['words']:raise ValueError('Comptage source non concordant.')
        # Strings/tuples rather than hashes: exact set comparison, no hash collisions affecting equality.
        shingles=set(zip(tokens,tokens[1:],tokens[2:],tokens[3:],tokens[4:]));sets.append(shingles);sizes.append(len(tokens))
    n=len(sets[0]&sets[1]);x,y=map(len,sets);union=x+y-n
    return dict(words_a=sizes[0],words_b=sizes[1],shingles_a=x,shingles_b=y,shared=n,jaccard=n/union if union else None,containment_a=n/x if x else None,containment_b=n/y if y else None)
