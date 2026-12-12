"""Pinned XML source enrichment, local only; no changes to the lexical database."""
from __future__ import annotations
import array, bisect, collections, csv, hashlib, json, os, re, tempfile, urllib.parse
from pathlib import Path
from xml.parsers import expat
from xml.etree import ElementTree as ET
from . import textometry_service as svc

VERSION='tei-0.8.0'
REV='cf8987c4b5cd2918a959800fa526a94fc0efcf24'
TEXT_REV='6d19399edce032b802c96b0f193e7ebae8c17a66'
BASE='https://huggingface.co/datasets/CatholicCorpus/catholiccorpus/'
COL='02_corpus_corporum/'
TEI='http://www.tei-c.org/ns/1.0'
MAX_BYTES=128*1024*1024
HEX=re.compile(r'[a-f0-9]{64}')
RID=re.compile(r'[a-f0-9]{32}')
FIELDS=set('title author editor translator respStmt persName orgName name date origDate idno ref ptr language lang term classCode publisher pubPlace bibl edition licence license availability change'.split())
STRUCT=set('div div0 div1 div2 div3 div4 div5 div6 div7 p ab head lg l pb cb lb milestone sp item'.split())
MILE=set('pb cb lb milestone'.split())

def store(root):return Path(root)/'02_STORAGE/catholiccorpus-latin/tei'/REV

def receipt(root,rid):
    if not RID.fullmatch(rid):raise ValueError('Identifiant invalide')
    return store(root)/'receipts'/rid[:2]/(rid+'.json')

def rawfile(root,rid):return receipt(root,rid).parent.parent.parent/'xml'/rid[:2]/(rid+'.xml')

def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def atomic(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def save(path,x):atomic(path,(json.dumps(x,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8'))
def load(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def plan(db,root,meta):
    folder=Path(root)/'04_EXPORTS/catholiccorpus-latin'
    side=load(folder/'source-sidecars.json').get('02_corpus_corporum/_source.json',{})
    if 'non-commercial' not in side.get('license_details','').lower() or not side.get('attribution_required'):raise ValueError('Politique source non concordante')
    with (folder/'document-manifest.csv').open(encoding='utf-8-sig',newline='') as f:
        rows=[r for r in csv.DictReader(f,delimiter=';') if r['language_state']=='latin_candidate' and not r['duplicate_of']]
    by={r['reference_id']:r for r in rows}
    if len(by)!=len(rows) or len(rows)!=meta['documents']:raise ValueError('Manifeste incompatible')
    out=[];seen=set()
    for d in db.execute('SELECT d.* FROM documents d JOIN stat_docs s ON s.doc=d.id ORDER BY d.id'):
        d=dict(d);rid=d['reference_id'];r=by.get(rid)
        if not r or not RID.fullmatch(rid) or not HEX.fullmatch(d['sha256']):raise ValueError('Identité source invalide')
        p=r['raw_path'];url=BASE+'blob/'+REV+'/'+urllib.parse.quote(p,safe='/')
        if not p.startswith(COL) or not p.endswith('.xml') or any(x in ('','.','..') or re.search(r'[\\:\x00-\x1f]',x) for x in p.split('/')):raise ValueError('Chemin XML invalide')
        if p in seen or r['raw_revision']!=REV or r['text_revision']!=TEXT_REV or r['state']!='ready_nc' or any(r[k]!=d[k] for k in ('sha256','text_path','raw_url','rights','redistribution','attribution','source_url')) or r['raw_url']!=url or r['rights']!='research_noncommercial' or r['redistribution']!='review' or int(r['word_count'])!=d['words'] or int(r['bytes'])!=d['bytes'] or r['source_sidecars']!="['02_corpus_corporum/_source.json']":raise ValueError('Provenance source incompatible')
        seen.add(p);d.update(raw_path=p,download_url=BASE+'resolve/'+REV+'/'+urllib.parse.quote(p,safe='/'),index_version=meta['index_version']);out.append(d)
    if len(out)!=len(rows) or sum(d['words'] for d in out)!=meta['words']:raise ValueError('Couverture incomplète')
    return out

def binding(d):return dict(version=VERSION,reference_id=d['reference_id'],text_sha256=d['sha256'],index_version=d['index_version'],raw_revision=REV,raw_url=d['raw_url'],raw_path=d['raw_path'],rights=d['rights'],redistribution=d['redistribution'],source_url=d['source_url'],attribution=d['attribution'])

def read_receipt(root,d):
    p=receipt(root,d['reference_id'])
    if not p.exists():return None
    r=load(p)
    for k,v in binding(d).items():
        if r.get(k)!=v:raise ValueError('Reçu XML incompatible')
    if not HEX.fullmatch(r.get('raw_sha256','')) or not isinstance(r.get('raw_bytes'),int):raise ValueError('Empreinte XML invalide')
    return r

class NetworkStop(Exception):pass
class FetchError(Exception):pass

def fetch(d,path):
    import requests
    path.parent.mkdir(parents=True,exist_ok=True)
    # No credentials, no direct crawling of Zurich. Respect throttling/access denial.
    with requests.Session() as session:
        session.trust_env=False
        try:
            with session.get(d['download_url'],stream=True,timeout=(20,90),headers={'User-Agent':'KatholiK-TEI/0.8 (local non-commercial research)','Accept-Encoding':'identity'},allow_redirects=True) as res:
                if res.status_code in (401,403,429,503):raise NetworkStop('HTTP '+str(res.status_code))
                if res.status_code!=200:raise FetchError('HTTP '+str(res.status_code))
                if any(not u.url.startswith('https://') for u in [*res.history,res]):raise NetworkStop('Redirection non HTTPS')
                length=res.headers.get('Content-Length');expected=int(length) if length and not res.headers.get('Content-Encoding') else None
                if expected is not None and not 0<expected<=MAX_BYTES:raise FetchError('Taille XML hors limites')
                h=hashlib.sha256();n=0
                with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                    tmp=Path(f.name)
                    try:
                        for chunk in res.iter_content(1024*1024):
                            n+=len(chunk)
                            if n>MAX_BYTES:raise FetchError('Taille XML hors limites')
                            h.update(chunk);f.write(chunk)
                    except BaseException:
                        f.close();tmp.unlink(missing_ok=True);raise
                try:
                    if not n or (expected is not None and n!=expected):raise FetchError('Taille reçue non concordante')
                    # HF X-Linked-Etag is a SHA256 for LFS objects, when supplied.
                    etag=next((x.headers.get('X-Linked-Etag','').strip('"') for x in [*res.history,res] if x.headers.get('X-Linked-Etag')), '')
                    if HEX.fullmatch(etag) and h.hexdigest()!=etag:raise FetchError('Empreinte distante non concordante')
                    os.replace(tmp,path);return h.hexdigest(),n,etag if HEX.fullmatch(etag) else None
                finally:tmp.unlink(missing_ok=True)
        except requests.RequestException as e:raise FetchError(type(e).__name__) from None

def parse_xml(path):
    """Expat with no DTD expansion, external entities, network, or recovery."""
    parser=expat.ParserCreate(namespace_separator='}');tree=ET.TreeBuilder();depth=0
    def q(s):return '{'+s if '}' in s else s
    def start(name,attrs):
        nonlocal depth
        depth+=1
        if depth>128:raise ValueError('XML trop profond')
        tree.start(q(name),{q(k):v for k,v in attrs.items()})
    def end(name):
        nonlocal depth
        tree.end(q(name));depth-=1
    def reject(*args):raise ValueError('Entités XML/DTD interne interdites')
    def doctype(name,sysid,pubid,internal):
        if internal:reject()
    parser.StartElementHandler=start;parser.EndElementHandler=end;parser.CharacterDataHandler=tree.data
    parser.StartDoctypeDeclHandler=doctype;parser.EntityDeclHandler=reject;parser.ExternalEntityRefHandler=reject;parser.SkippedEntityHandler=reject
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    with Path(path).open('rb') as f:parser.ParseFile(f)
    return tree.close()

def tag(e):return e.tag.rsplit('}',1)[-1]
def norm(s):return re.sub(r'\s+',' ',s).strip()
def val(e):return norm(''.join(e.itertext()))
def nodes(e,path):
    yield e,path
    counts=collections.Counter()
    for c in e:
        t=tag(c);counts[t]+=1;yield from nodes(c,f'{path}/{t}[{counts[t]}]')

def extract(tree,text,words):
    if tag(tree).lower() in ('html','error'):raise ValueError('Réponse non documentaire')
    headers=[];standard=[];plain=[]
    for e,p in nodes(tree,'/'+tag(tree)+'[1]'):
        if tag(e)=='teiHeader':headers.append((e,p))
        elif e.tag=='{'+TEI+'}body':standard.append((e,p))
        elif e.tag=='body':plain.append((e,p))
    facts=[]
    for h,hp in headers:
        for e,p in nodes(h,hp):
            t=tag(e)
            if t in FIELDS:
                value=val(e)
                if value or e.attrib:facts.append(dict(field=t,path=p,value=value,attributes=dict(e.attrib)))
    # Keep dates as source assertions; no automatic chronological assignment.
    titles=[r['value'] for r in facts if r['field']=='title' and '/titleStmt[' in r['path'] and r['value']]
    authors=[r['value'] for r in facts if r['field']=='author' and '/titleStmt[' in r['path'] and r['value']]
    ids=[r for r in facts if r['field'] in ('idno','ref','ptr','persName','author') and (r['field']=='idno' or any(k.rsplit('}',1)[-1] in ('ref','key','target') for k in r['attributes']))]
    dates=[r for r in facts if r['field'] in ('date','origDate')]
    candidates=standard or plain
    if not candidates:return dict(header_count=len(headers),facts=facts,titles=titles,authors=authors,authority_facts=len(ids),date_facts=len(dates),alignment='no_body',sections=[],body_count=0)
    body,bp=candidates[0];chunks=[];size=0;sections=[]
    def add(s):
        nonlocal size
        if s:chunks.append(s);size+=len(s)
    def visit(e,p):
        t=tag(e);a=size;add(e.text);counts=collections.Counter()
        row=None
        if t in STRUCT:
            row=dict(tag=t,path=p,attributes=dict(e.attrib),heading=val(e) if t=='head' else next((val(c) for c in e if tag(c)=='head'),''),xml_first=a,xml_end=None);sections.append(row)
        for c in e:
            ct=tag(c);counts[ct]+=1;visit(c,f'{p}/{ct}[{counts[ct]}]');add(c.tail)
        if row is not None:row['xml_end']=size
    visit(body,bp);raw=''.join(chunks);del chunks
    # Independent equality gate: no fuzzy alignment and no normalization of words.
    alignment='mismatch'
    if norm(raw)==norm(text):
        rawstarts=array.array('I');rawends=array.array('I');starts=array.array('I')
        for m in svc.WORD.finditer(raw):rawstarts.append(m.start());rawends.append(m.end())
        starts.extend(m.start() for m in svc.WORD.finditer(text))
        if len(starts)==len(rawstarts)==words:
            alignment='exact_whitespace'
            def splits(x,i):return i>0 and rawstarts[i-1]<x<rawends[i-1]
            for row in sections:
                a,b=row['xml_first'],row['xml_end'];i=bisect.bisect_left(rawstarts,a);j=bisect.bisect_left(rawstarts,b)
                if splits(a,i) or splits(b,j):row['mapping']='split_token';continue
                if i==j:
                    row['mapping']='anchor' if row['tag'] in MILE else 'empty';row['anchor_word']=i;continue
                row.update(mapping='range',first=i,end=j,start_char=starts[i],end_char=starts[j] if j<len(starts) else len(text))
        else:alignment='token_count_mismatch'
    if alignment=='mismatch':
        from .textometry_tei_alignment import refine_mapping
        alignment=refine_mapping(raw,text,words,sections,svc.WORD)
    return dict(header_count=len(headers),facts=facts,titles=list(dict.fromkeys(titles)),authors=list(dict.fromkeys(authors)),authority_facts=len(ids),date_facts=len(dates),alignment=alignment,sections=sections,body_count=len(candidates))

def process(root,d,download=True):
    rp=receipt(root,d['reference_id']);path=rawfile(root,d['reference_id']);r=read_receipt(root,d)
    if r:
        if not path.is_file() or path.stat().st_size!=r['raw_bytes'] or sha(path)!=r['raw_sha256']:raise ValueError('XML local modifié ou absent')
        if r['status']=='parsed':return r
    else:
        if not download:raise FileNotFoundError('XML non acquis')
        h,n,remote=fetch(d,path);r={**binding(d),'raw_sha256':h,'raw_bytes':n,'remote_sha256':remote,'status':'downloaded'};save(rp,r)
    try:
        tree=parse_xml(path);text=svc.local_text(root,d);result=extract(tree,text,d['words']);r.update(status='parsed',**result);r.pop('error_type',None)
    except (ValueError,expat.ExpatError,OSError,UnicodeError,RecursionError) as e:
        r.update(status='parse_error',error_type=type(e).__name__)
    save(rp,r);return r

def compact(r):
    return dict(reference_id=r['reference_id'],text_sha256=r['text_sha256'],raw_sha256=r['raw_sha256'],status=r['status'],titles=r.get('titles',[]),authors=r.get('authors',[]),alignment=r.get('alignment',''),headers=r.get('header_count',0),dates=r.get('date_facts',0),authorities=r.get('authority_facts',0),sections=len(r.get('sections',[])),mapped=sum(x.get('mapping')=='range' for x in r.get('sections',[])))

def collect(root,docs,meta,errors=None):
    rows=[];issues=dict(errors or {});counts=collections.Counter();rawbytes=0
    for d in docs:
        rid=d['reference_id']
        try:
            r=read_receipt(root,d)
            if r is None:counts['pending']+=1;continue
            path=rawfile(root,rid)
            if not path.is_file() or path.stat().st_size!=r['raw_bytes']:raise ValueError('Fichier XML absent ou taille modifiée')
            rawbytes+=r['raw_bytes'];counts[r['status']]+=1;rows.append(compact(r))
            if r['status']!='parsed':issues[rid]=r.get('error_type',r['status'])
            else:issues.pop(rid,None)
        except (ValueError,OSError,KeyError,TypeError) as e:counts['receipt_error']+=1;issues[rid]=type(e).__name__
    report=dict(version=VERSION,index_version=meta['index_version'],raw_revision=REV,documents=len(docs),words=meta['words'],states=dict(counts),raw_bytes=rawbytes,headers=sum(bool(r['headers']) for r in rows),titles=sum(bool(r['titles']) for r in rows),authors=sum(bool(r['authors']) for r in rows),with_source_dates=sum(bool(r['dates']) for r in rows),with_authority_facts=sum(bool(r['authorities']) for r in rows),alignment=dict(collections.Counter(r['alignment'] for r in rows if r['status']=='parsed')),sections=sum(r['sections'] for r in rows),mapped_ranges=sum(r['mapped'] for r in rows),errors=len(issues),complete=counts['parsed']==len(docs) and not issues,scope='local non-commercial; source assertions; no redistribution; status checks receipt and size, Build verifies SHA256')
    save(store(root)/'catalog.json',dict(version=VERSION,index_version=meta['index_version'],report=report,rows=rows));return report,issues
