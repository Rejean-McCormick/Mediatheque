import hashlib, importlib.util, pathlib, sqlite3, struct, sys, tempfile, unittest, zlib
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_structure as s, textometry_tei as tei

def blob(spans):
    last=0;out=[]
    for a,b in spans:out.append(struct.pack('<II',a-last,b-a));last=a
    return zlib.compress(b''.join(out))

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=pathlib.Path(self.tmp.name)
        self.text='alpha beta gamma delta epsilon zeta';self.starts,self.ends=s.token_offsets(self.text,6)
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE stat_targets(target,kind);CREATE TABLE stat_profiles(target,doc,n);CREATE TABLE rules(id,theme_id,notion_id,match_key);CREATE TABLE postings(rule,doc,n,positions);')
        self.db.executemany('INSERT INTO stat_targets VALUES (?,?)',[('T01.01','theme'),('T01.02','theme'),('T01.03','theme'),('notion:x','notion')])
        self.db.executemany('INSERT INTO stat_profiles VALUES (?,1,?)',[('T01.01',2),('T01.02',1),('notion:x',1)])
        self.db.executemany('INSERT INTO rules VALUES (?,?,?,?)',[(1,'T01.01','','alpha'),(2,'T01.01',None,'alpha beta'),(3,'T01.02','','beta'),(4,'T01.01','x','gamma')])
        self.db.executemany('INSERT INTO postings VALUES (?,1,?,?)',[(1,2,blob([(0,5),(11,16)])),(2,1,blob([(0,10)])),(3,1,blob([(6,10)])),(4,1,blob([(11,16)]))])
        self.ranges=[dict(tag='div',path='/div[1]',mapping='range',first=0,end=6,start_char=0,end_char=len(self.text)),dict(tag='p',path='/div[1]/p[1]',mapping='range',first=0,end=2,start_char=0,end_char=11),dict(tag='p',path='/div[1]/p[2]',mapping='range',first=2,end=6,start_char=11,end_char=len(self.text)),dict(tag='pb',path='/div[1]/pb[1]',mapping='anchor',anchor_word=2)]
        self.receipt=dict(status='parsed',alignment='exact_whitespace',sections=self.ranges)
    def test_dedup_notions_and_zeros(self):
        self.assertEqual(s.theme_positions(self.db,1,self.starts,self.ends),{'T01.01':[0,2],'T01.02':[1],'T01.03':[]})
    def test_boundary_and_rest(self):
        r=s.measure([0,2],0,2,6);self.assertEqual((r['n'],r['rest_n'],r['peak200']),(1,1,1));self.assertEqual(r['lift_rest'],2);self.assertAlmostEqual(r['expected'],2/3)
        self.assertIsNone(s.measure([0],0,6,6)['lift_rest']);r=s.measure([0],0,2,6);self.assertIsNone(r['lift_rest']);self.assertTrue(r['rest_zero']);self.assertEqual(s.measure([],0,2,6)['peak200'],0)
    def test_peak_exact(self):
        self.assertEqual(s.measure([0,199,200,201,399],0,400,400)['peak200'],3)
        self.assertEqual(s.measure([0,199,200,201,399],200,400,400)['peak200'],3)
    def test_nested_union_and_progression(self):
        rs=s.validated_ranges(self.receipt,self.starts,len(self.text));self.assertEqual(len(rs),3);self.assertEqual(s.covered_words(rs),6);self.assertEqual([r['n'] for r in s.progression([0,2],rs,6)],[2,1,1]);self.assertEqual(s.covered_words([{'first':1,'end':3},{'first':4,'end':6}]),4)
    def test_invalid_range(self):
        for changes in ({'start_char':1},{'end_char':12},{'end':7},{'first':True},{'path':'/div[1]'}):
            rs=[self.ranges[0],{**self.ranges[1],**changes}]
            with self.assertRaises(ValueError):s.validated_ranges({**self.receipt,'sections':rs},self.starts,len(self.text))
        with self.assertRaises(ValueError):s.validated_ranges({**self.receipt,'alignment':'mismatch'},self.starts,len(self.text))
    def test_invalid_posting_and_count(self):
        self.db.execute('UPDATE stat_profiles SET n=3 WHERE target="T01.01"')
        with self.assertRaises(ValueError):s.theme_positions(self.db,1,self.starts,self.ends)
        self.db.execute('UPDATE stat_profiles SET n=2 WHERE target="T01.01"');self.db.execute('UPDATE postings SET positions=? WHERE rule=2',(blob([(0,5)]),))
        with self.assertRaises(ValueError):s.theme_positions(self.db,1,self.starts,self.ends)
    def test_integrity_and_profile(self):
        sha=hashlib.sha256(self.text.encode()).hexdigest();rid='a'*32
        d=dict(id=1,reference_id=rid,sha256=sha,words=6,bytes=len(self.text.encode()),rights='research_noncommercial',redistribution='review')
        path=self.root/'02_STORAGE/catholiccorpus-latin/objects'/sha[:2]/(sha+'.txt');path.parent.mkdir(parents=True);path.write_bytes(self.text.encode())
        raw=tei.rawfile(self.root,rid);raw.parent.mkdir(parents=True);raw.write_bytes(b'<TEI/>')
        r={**self.receipt,'reference_id':rid,'text_sha256':sha,'raw_bytes':6,'raw_sha256':tei.sha(raw)}
        rs,pos=s.prepare(self.db,self.root,d,r);p=s.profile(pos,rs[1],6);self.assertEqual([v['n'] for v in p],[1,1,0]);raw.write_bytes(b'<XYZ/>')
        with self.assertRaises(ValueError):s.prepare(self.db,self.root,d,r)
    def test_refined_offsets_and_milestone(self):
        r={**self.receipt,'alignment':'exact_substring','sections':[self.ranges[1],{**self.ranges[2],'tag':'pb'}]}
        self.assertEqual(s.validated_ranges(r,self.starts,len(self.text)),[self.ranges[1]])
        self.assertEqual(s.validated_ranges(dict(status='parse_error',alignment='',sections=[]),self.starts,len(self.text)),[])
    def test_audit_mass(self):
        spec=importlib.util.spec_from_file_location('audit_structure',ROOT/'05_TOOLS/Audit-Structure.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        sha=hashlib.sha256(self.text.encode()).hexdigest();rid='a'*32
        d=dict(id=1,reference_id=rid,sha256=sha,words=6,bytes=len(self.text.encode()),rights='research_noncommercial',redistribution='review',index_version='i',raw_url='source',raw_path='path',source_url='site',attribution='credit')
        path=self.root/'02_STORAGE/catholiccorpus-latin/objects'/sha[:2]/(sha+'.txt');path.parent.mkdir(parents=True);path.write_bytes(self.text.encode())
        raw=tei.rawfile(self.root,rid);raw.parent.mkdir(parents=True);raw.write_bytes(b'<TEI/>')
        r={**self.receipt,**tei.binding(d),'raw_bytes':6,'raw_sha256':tei.sha(raw)}
        tei.save(tei.receipt(self.root,rid),r)
        d2={**d,'id':2,'reference_id':'b'*32};tei.save(tei.receipt(self.root,d2['reference_id']),{**tei.binding(d2),'status':'parse_error','alignment':'','raw_bytes':6,'raw_sha256':tei.sha(raw)})
        out=m.audit(self.db,self.root,{'index_version':'i'},[d,d2],'T01.01')
        self.assertTrue(out['complete']);self.assertEqual(out['aligned'],1);self.assertEqual(out['excluded']['parse_error'],1);self.assertEqual(out['ranges'],3);self.assertEqual(out['union_words'],6);self.assertEqual(out['by_tag']['p']['ranges_with_target'],2)
        raw.write_bytes(b'<XYZ/>');out=m.audit(self.db,self.root,{'index_version':'i'},[d],'T01.01');self.assertFalse(out['complete']);self.assertEqual(len(out['errors']),1)
if __name__=='__main__':unittest.main()
