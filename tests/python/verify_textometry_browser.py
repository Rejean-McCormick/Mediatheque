"""Optional real-browser acceptance. Playwright + installed Edge/Chrome; localhost only."""
import argparse,json,os,socket,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument('--instance',type=Path,required=True);p.add_argument('--audit',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--channel',choices=['msedge','chrome','chromium'],default='msedge');p.add_argument('--non-commercial-research',action='store_true');a=p.parse_args()
    if not a.non_commercial_research:p.error('Recherche locale non commerciale requise')
    a.out.parent.mkdir(parents=True,exist_ok=True);r=dict(version='1.0',checks=[],errors=[],status='pending',browser_clicks_tested=False,download_clicks_tested=False,upload_widget_tested=False)
    def check(name,ok=True):
        r['checks'].append(dict(name=name,ok=bool(ok)));print(name,'OK' if ok else 'ERROR',flush=True)
        if not ok:raise AssertionError(name)
    proc=None;log=None
    try:
        try:from playwright.sync_api import sync_playwright,expect
        except ImportError:
            r['reason']='Playwright absent';return 2
        audit=json.loads(a.audit.read_text(encoding='utf-8-sig'));refs=audit['references'];assert audit['complete'] and len(refs)==2
        engine=Path(__file__).resolve().parents[2];gui=engine/'06_GUI/koa_mediatheque_gui';env=os.environ.copy();env.update(KOA_ROOT=str(engine),KOA_APP_ROOT=str(engine),KOA_CONTENT_ROOT=str(a.instance.resolve()),STREAMLIT_SERVER_ADDRESS='127.0.0.1',PYTHONPATH=str(gui))
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        url=f'http://127.0.0.1:{port}';log=(a.out.parent/'browser-server.local.log').open('wb')
        proc=subprocess.Popen([sys.executable,'-m','streamlit','run',str(gui/'pages/09_Textometrie.py'),'--server.address','127.0.0.1','--server.port',str(port),'--server.headless','true','--browser.gatherUsageStats','false'],cwd=gui,env=env,stdout=log,stderr=subprocess.STDOUT)
        for _ in range(120):
            if proc.poll() is not None:raise RuntimeError('Serveur arrêté')
            try:
                if urllib.request.urlopen(url+'/_stcore/health',timeout=1).status==200:break
            except OSError:time.sleep(.5)
        else:raise TimeoutError('Serveur indisponible')
        expect.set_options(timeout=120000)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(**({} if a.channel=='chromium' else {'channel':a.channel}),headless=True)
            try:
                with tempfile.TemporaryDirectory() as temp:
                    tmp=Path(temp);selection=tmp/'selection.json';selection.write_text(json.dumps(dict(schema='koa.editorial-selection/1',references=refs)),encoding='utf8')
                    def open_compare(ctx):
                        page=ctx.new_page();page.set_default_timeout(120000);page.goto(url)
                        page.get_by_text('Recherche locale non commerciale uniquement. Aucun texte redistribué.',exact=True).click()
                        page.get_by_text('Structure',exact=True).click()
                        page.get_by_text('Comparaisons et références éditoriales',exact=True).click()
                        expect(page.get_by_role('heading',name='Comparaisons et références éditoriales')).to_be_visible()
                        return page
                    def upload(page,path):
                        page.get_by_test_id('stFileUploader').locator('input[type=file]').set_input_files(str(path));page.get_by_role('button',name='Vérifier et charger la sélection').click()
                        expect(page.get_by_text('2 / 4 divisions sélectionnées. Ajouter depuis Explorer une œuvre.',exact=True)).to_be_visible()
                        expect(page.get_by_test_id('stException')).to_have_count(0)
                    ctx=browser.new_context(accept_downloads=True);page=open_compare(ctx);check('Navigation navigateur');upload(page,selection);r['upload_widget_tested']=True;check('Import JSON réel')
                    page.get_by_role('button',name='Comparer les divisions',exact=True).click();expect(page.get_by_text('Écart de densité = maximum moins minimum entre les divisions. Les profils absents sont inclus.',exact=True)).to_be_visible();check('Comparaison navigateur')
                    with page.expect_download() as event:page.get_by_role('button',name='Exporter la comparaison JSON',exact=True).click()
                    comparison=tmp/'comparison.json';event.value.save_as(str(comparison));data=json.loads(comparison.read_text(encoding='utf8'));check('Export comparaison réel',len(data['profiles'])==128 and data['references']==refs and abs(data['pairs'][0]['cosine']-audit['cosine'])<1e-10)
                    with page.expect_download() as event:page.get_by_role('button',name='Exporter les références JSON',exact=True).click()
                    downloaded=tmp/'downloaded.json';event.value.save_as(str(downloaded));check('Export sélection réel',json.loads(downloaded.read_text(encoding='utf8'))==json.loads(selection.read_text(encoding='utf8')));r['download_clicks_tested']=True
                    ctx.close();ctx=browser.new_context(accept_downloads=True);page=open_compare(ctx);upload(page,downloaded);check('Réimport dans session neuve')
                    page.get_by_role('button',name='Vérifier et rouvrir',exact=True).first.click();expect(page.get_by_text(refs[0]['path'],exact=True).first).to_be_visible();expect(page.get_by_role('button',name='Ajouter aux comparaisons',exact=True)).to_be_visible()
                    expect(page.get_by_test_id('stNumberInput').filter(has_text='Identifiant du document').locator('input')).to_have_value(str(refs[0]['doc']));expect(page.get_by_test_id('stException')).to_have_count(0);check('Réouverture exacte navigateur');r['browser_clicks_tested']=True;ctx.close()
            finally:browser.close()
        r['status']='passed';return 0
    except Exception as e:r['status']='failed';r['errors'].append(dict(type=type(e).__name__,last_check=r['checks'][-1]['name'] if r['checks'] else None));return 1
    finally:
        if proc is not None:
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        if log is not None:log.close()
        r['complete']=r['status']=='passed' and len(r['checks'])==7 and all(x['ok'] for x in r['checks']);a.out.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=='__main__':raise SystemExit(main())
