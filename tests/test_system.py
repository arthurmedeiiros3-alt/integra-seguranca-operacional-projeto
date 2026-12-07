import os, sys, tempfile, unittest, re
from pathlib import Path
from datetime import datetime, timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
import app as a
from setup_db import seed, create_tenant, DEMO_PASSWORD

class SystemTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();a.DB=Path(self.tmp.name)/'test.db';a.init();seed();a._attempts.clear()
        with a.db() as c:
            self.marina=a.one(c,"SELECT id FROM workers WHERE name='Marina Souza'")['id'];self.carlos=a.one(c,"SELECT id FROM workers WHERE name='Carlos Mendes'")['id'];self.paulo=a.one(c,"SELECT id FROM workers WHERE name='Paulo Lima'")['id'];self.ana=a.one(c,"SELECT id FROM workers WHERE name='Ana Beatriz Costa'")['id'];self.a1=a.one(c,'SELECT id FROM activities ORDER BY id')['id'];self.a2=self.a1+1;self.aso=a.one(c,"SELECT id FROM types WHERE name LIKE 'ASO%'")['id'];self.nr=a.one(c,"SELECT id FROM types WHERE name='NR-35'")['id']
    def tearDown(self):self.tmp.cleanup()
    def sign(self,email):
        c=TestClient(a.app);r=c.get('/');csrf=self.csrf(r.text);r=c.post('/login',data={'csrf':csrf,'email':email+'@integra.test','password':DEMO_PASSWORD});self.assertEqual(r.status_code,200);return c
    def csrf(self,html):return re.search(r'name="csrf" value="([^"]+)"',html).group(1)
    def post(self,c,action,data={},page='/app',files=None,follow=True):
        tok=self.csrf(c.get(page).text);return c.post('/action/'+action,data={'csrf':tok,**data},files=files,follow_redirects=follow)
    def check(self,c,w,act=None):return self.post(c,'verify',{'worker':w,'activity':act or self.a1},'/app/verify')
    def new(self,c,kind='Exame ocupacional',ty=None):
        r=self.post(c,'request',{'kind':kind,'type':ty or self.aso,'notes':'Solicito atendimento'},'/app/requests');self.assertEqual(r.status_code,200);self.assertIn('Solicitação registrada com sucesso',r.text)
        with a.db() as db:return a.one(db,'SELECT id FROM requests ORDER BY id DESC')['id']
    def test_01_login_roles_and_csrf(self):
        w=self.sign('marina');self.assertIn('Meu painel',w.get('/app').text);self.assertEqual(w.get('/app/workers').status_code,403);self.assertEqual(w.get('/app/verify').status_code,403);self.assertEqual(self.post(w,'worker',{}).status_code,403);self.assertEqual(w.post('/action/request',data={}).status_code,403);self.assertEqual(w.post('/api/checks',json={'worker':self.carlos,'activity':self.a1}).status_code,403)
        p=self.sign('portaria');self.assertEqual(p.get('/app/documents').status_code,403);self.assertEqual(p.get('/app/requests').status_code,403);self.assertEqual(self.post(p,'request',{}).status_code,403)
    def test_02_complete_flow(self):
        w=self.sign('marina');sst=self.sign('sst');p=self.sign('portaria');self.assertIn('NÃO APTO',self.check(p,self.marina).text);i=self.new(w);self.assertIn('Solicito atendimento',sst.get('/app/requests').text);self.assertIn('Nova solicitação',sst.get('/app/notifications').text)
        for s in ('Em análise','Aprovada'):
            self.assertEqual(self.post(sst,'request_status',{'id':i,'status':s},'/app/requests').status_code,200)
        self.assertIn('NÃO APTO',self.check(p,self.marina).text)
        dt=(datetime.now(a.TZ)+timedelta(days=2)).strftime('%Y-%m-%dT10:00');self.assertEqual(self.post(sst,'schedule',{'id':i,'date':dt,'location':'Clínica fictícia','responsible':'SST'},'/app/requests').status_code,200);self.assertIn('Clínica fictícia',w.get('/app/schedule').text);self.assertIn('NÃO APTO',self.check(p,self.marina).text)
        self.assertEqual(self.post(sst,'request_status',{'id':i,'status':'Concluída'},'/app/requests').status_code,200);self.assertIn('NÃO APTO',self.check(p,self.marina).text)
        self.assertEqual(self.post(sst,'document',{'scope':'worker','worker':self.marina,'type':self.aso,'reference':'ASO conferido','issued':a.today().isoformat(),'expires':(a.today()+timedelta(days=120)).isoformat(),'valid_aso':'1'},'/app/documents').status_code,200);self.assertIn('>APTO<',self.check(p,self.marina).text);self.assertIn('ASO conferido',w.get('/app/documents').text);self.assertIn('Documento registrado/validado',sst.get('/app/audit').text)
    def test_03_original_scenarios(self):
        p=self.sign('portaria');self.assertIn('>APTO<',self.check(p,self.carlos).text);self.assertIn('NÃO APTO',self.check(p,self.paulo).text);self.assertIn('Vence em 12 dias',self.check(p,self.ana).text);self.assertIn('NÃO APTO',self.check(p,self.carlos,self.a2).text)
    def test_04_ownership_and_download(self):
        w=self.sign('marina');other=self.sign('carlos');sst=self.sign('sst');pdf=b'%PDF-1.4\n%%EOF';r=self.post(w,'request',{'kind':'Exame ocupacional','type':self.aso,'notes':'Privado','worker':self.carlos},'/app/requests',files={'attachment':('x.pdf',pdf,'application/pdf')});self.assertEqual(r.status_code,200)
        with a.db() as db:r=a.one(db,'SELECT * FROM requests');self.assertEqual(r['worker'],self.marina);i=r['id']
        self.assertEqual(other.get(f'/download/request/{i}').status_code,404);self.assertEqual(self.post(other,'cancel_request',{'id':i},'/app/requests').status_code,404);self.assertNotIn('Privado',other.get('/app/requests').text);self.assertEqual(w.get(f'/download/request/{i}').content,pdf);self.assertEqual(sst.get(f'/download/request/{i}').content,pdf)
    def test_05_tenant_isolation(self):
        with a.db() as db:t,_=create_tenant(db,'Outro cliente','other@integra.test',DEMO_PASSWORD)
        other=self.sign('other');self.assertNotIn('Marina Souza',other.get('/app/workers').text);self.assertEqual(self.post(other,'verify',{'worker':self.marina,'activity':self.a1},'/app/verify').status_code,404)
        w=self.sign('marina');i=self.new(w);self.assertEqual(self.post(other,'request_status',{'id':i,'status':'Em análise'},'/app/requests').status_code,404)
    def test_06_notifications_and_corrections(self):
        w=self.sign('marina');sst=self.sign('sst');self.assertIn('vencido',w.get('/app/notifications').text);i=self.new(w);self.assertEqual(self.post(w,'request',{'kind':'Exame ocupacional','type':self.aso},'/app/requests').status_code,409);self.assertEqual(self.post(sst,'request_status',{'id':i,'status':'Concluída'},'/app/requests').status_code,409)
        for s in ('Em análise','Correção solicitada'):
            self.assertEqual(self.post(sst,'request_status',{'id':i,'status':s,'response':'Revise o documento'},'/app/requests').status_code,200)
        self.assertIn('Revise o documento',w.get('/app/requests').text);self.assertEqual(self.post(w,'resubmit',{'id':i,'notes':'Corrigido'},'/app/requests').status_code,200);self.assertIn('Corrigido',sst.get('/app/requests').text)
    def test_07_persistence_and_logout(self):
        w=self.sign('marina');i=self.new(w);w2=self.sign('marina');self.assertIn('Solicito atendimento',w2.get('/app/requests').text);self.post(w,'logout');self.assertIn('Acesse sua conta',w.get('/app/requests').text)
    def test_08_invalid_upload_and_kind(self):
        w=self.sign('marina');self.assertEqual(self.post(w,'request',{'kind':'Exame ocupacional','type':self.nr},'/app/requests').status_code,400);self.assertEqual(self.post(w,'request',{'kind':'Exame ocupacional','type':self.aso},'/app/requests',files={'attachment':('bad.pdf',b'<html>','application/pdf')}).status_code,400)
    def test_09_no_requirements_fail_closed(self):
        with a.db() as c:c.execute('DELETE FROM requirements WHERE activity=?',(self.a1,))
        p=self.sign('portaria');self.assertIn('NÃO APTO',self.check(p,self.carlos).text);self.assertIn('Nenhum requisito configurado',self.check(p,self.carlos).text)
    def test_10_user_create(self):
        s=self.sign('sst');with_company=None
        with a.db() as c:with_company=a.one(c,'SELECT id FROM companies')['id']
        self.assertEqual(self.post(s,'worker',{'name':'Pessoa Teste','registration':'MAT-NEW','job':'Teste','company':with_company,'email':'novo@integra.test','password':DEMO_PASSWORD},'/app/workers').status_code,200);w=self.sign('novo');self.assertIn('Pessoa Teste',w.get('/app').text)
if __name__=='__main__':unittest.main()
