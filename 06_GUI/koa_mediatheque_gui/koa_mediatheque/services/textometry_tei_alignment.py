"""Conservative exact word alignment for TEI bodies with extra context.
No fuzzy matching, no rewriting, no normalization beyond whitespace.
"""
import bisect
import re


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def segments(a,b,word):
    if not a or not b or a==b:
        return None
    # Require a unique occurrence of the complete normalized body.
    pos=b.find(a)
    if pos>=0 and b.find(a,pos+1)<0:
        return 'exact_substring',[(0,len(a),pos)]
    # One extra character in the XML, without deleting a lexical token.
    if len(a)==len(b)+1 and a[1:]==b and not word.search(a[0]) and a.find(b)==1 and a.find(b,2)<0:
        return 'exact_xml_prefix',[(1,len(a),0)]
    # Single unambiguous insertion into the extracted text. No replacement.
    if len(b)>len(a):
        p=0
        while p<len(a) and a[p]==b[p]:p+=1
        q=0
        while q<len(a) and a[-q-1]==b[-q-1]:q+=1
        if 0<p<len(a) and q and p+q>=len(a) and not a[len(a)-q:p].strip():
            # Equivalent split points differing only by whitespace are safe.
            return 'exact_insertion',[(0,p,0),(p,len(a),len(b)-(len(a)-p))]
    return None


def refine_mapping(raw,text,words,sections,word):
    a,b=norm(raw),norm(text)
    found=segments(a,b,word)
    if found is None:return 'mismatch'
    mode,spans=found
    # Match each body token to an identical token at its exact translated
    # normalized character interval. Glued or split tokens fail the gate.
    raw_words=list(word.finditer(raw));aw=list(word.finditer(a))
    tw=list(word.finditer(text));bw=list(word.finditer(b))
    if len(tw)!=words or len(bw)!=words or len(raw_words)!=len(aw):return 'mismatch'
    if any(x.group()!=y.group() for x,y in zip(raw_words,aw)) or any(x.group()!=y.group() for x,y in zip(tw,bw)):return 'mismatch'
    by_start={m.start():i for i,m in enumerate(bw)}
    mapped=[];regions=[]
    for m in aw:
        for region,(left,right,dest) in enumerate(spans):
            if left<=m.start() and m.end()<=right:
                i=by_start.get(dest+m.start()-left)
                if i is None or bw[i].end()!=dest+m.end()-left or bw[i].group()!=m.group():return 'mismatch'
                mapped.append(i);regions.append(region);break
        else:return 'mismatch'
    if not mapped or any(x>=y for x,y in zip(mapped,mapped[1:])):return 'mismatch'
    starts=[m.start() for m in raw_words];ends=[m.end() for m in raw_words]
    def splits(x,i):return i>0 and starts[i-1]<x<ends[i-1]
    for row in sections:
        first,end=row['xml_first'],row['xml_end'];i=bisect.bisect_left(starts,first);j=bisect.bisect_left(starts,end)
        if splits(first,i) or splits(end,j):row['mapping']='split_token';continue
        if i==j:
            # Do not guess positions of empty elements or milestones in a
            # document with extra context; the original XML path is retained.
            row['mapping']='unmapped_anchor';continue
        if regions[i]!=regions[j-1] or mapped[j-1]-mapped[i]!=j-i-1:
            row['mapping']='crosses_insertion';continue
        u,v=mapped[i],mapped[j-1]+1
        row.update(mapping='range',first=u,end=v,start_char=tw[u].start(),end_char=tw[v].start() if v<len(tw) else len(text))
    return mode if any(r.get('mapping')=='range' for r in sections) else 'mismatch'
