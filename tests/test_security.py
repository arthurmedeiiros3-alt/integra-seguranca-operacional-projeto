import os, time, sqlite3, unittest, tempfile, re
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from fastapi.testclient import TestClient
import test_system as original
import app as a, security, backup, privacy_admin

class SecurityTests(unittest.TestCase):
    setUp=original.SystemTest.setUp
    tearDown=original.SystemTest.tearDown
    sign=original.SystemTest.sign
    csrf=original.SystemTest.csrf
    post=original.SystemTest.post
    new=original.SystemTest.new
    check=original.SystemTest.check
    def attachment(self):
        w=self.sign('marina'); pdf=b'%PDF-1.4\nPRIVATE-ATTACHMENT\n%%EOF'
        r=self.post(w,'request',{'kind':'Exame ocupacional','type':self.aso},'/app/requests',files={'attachment':('doc.pdf',pdf,'application/pdf')});self.assertEqual(r.status_code,200)
        with a.db() as c:i=a.one(c,'SELECT id FROM requests')['id']
        return w,i,pdf
    def test_encrypted_attachment_and_tamper(self):
        w,i,pdf=self.attachment()
        with a.db() as c:
            r=a.one(c,'SELECT * FROM requests WHERE id=?',(i,));blob=r['file_data'];self.assertTrue(blob.startswith(security.MAGIC));self.assertNotIn(b'PRIVATE-ATTACHMENT',blob)
        self.assertEqual(w.get(f'/download/request/{i}').content,pdf)
        with a.db() as c:c.execute('UPDATE requests SET file_data=? WHERE id=?',(blob[:-1]+bytes([blob[-1]^1]),i))
        self.assertEqual(w.get(f'/download/request/{i}').status_code,409)
    def test_aad_prevents_attachment_swap(self):
        w,i,pdf=self.attachment()
        with a.db() as c:
            r=a.one(c,'SELECT * FROM requests WHERE id=?',(i,));blob=r['file_data']
            j=a.execute(c,'INSERT INTO requests(tenant,worker,type,kind,status,created,file_name,file_data) VALUES(?,?,?,?,?,?,?,?)',(r['tenant'],self.marina,self.aso,'Renovação','Solicitada',a.now(),'x.pdf',blob))
        self.assertEqual(w.get(f'/download/request/{j}').status_code,409)
    def test_migration_existing_plaintext(self):
        w,i,pdf=self.attachment()
        with a.db() as c:
            c.execute('DELETE FROM security_migrations');c.execute('UPDATE requests SET file_data=? WHERE id=?',(pdf,i))
        a.init();a.init()
        with a.db() as c:self.assertTrue(a.one(c,'SELECT file_data FROM requests')['file_data'].startswith(security.MAGIC))
        self.assertEqual(w.get(f'/download/request/{i}').content,pdf)
    def test_missing_key_fails_closed(self):
        p=security.key_path(a.DB);key=p.read_bytes();p.unlink()
        with self.assertRaises(FileNotFoundError):a.init()
        self.assertFalse(p.exists());p.write_bytes(key)
    def test_backup_restore(self):
        w,i,pdf=self.attachment();dest=Path(self.tmp.name)/'backup.enc';backup.backup(a.DB,dest)
        self.assertTrue(dest.read_bytes().startswith(security.MAGIC));self.assertNotIn(b'SQLite format',dest.read_bytes());self.assertNotIn(b'Marina Souza',dest.read_bytes())
        restore=Path(self.tmp.name)/'restored.db';backup.restore(a.DB,dest,restore)
        with closing(sqlite3.connect(restore)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM sessions').fetchone()[0],0);b=c.execute('SELECT file_data FROM requests WHERE id=?',(i,)).fetchone()[0];t=c.execute('SELECT tenant FROM requests WHERE id=?',(i,)).fetchone()[0]
            self.assertEqual(security.open_sealed(restore,b,security.attachment_context('requests',t,i)),pdf)
        with self.assertRaises(FileExistsError):backup.restore(a.DB,dest,restore)
    def test_scan_policy_and_active_pdf(self):
        w=self.sign('marina');d={'kind':'Exame ocupacional','type':self.aso}
        self.assertEqual(self.post(w,'request',d,'/app/requests',files={'attachment':('bad.pdf',b'%PDF-1.4 /Java#53cript %%EOF','application/pdf')}).status_code,400)
        with patch.dict(os.environ,{'INTEGRA_REQUIRE_SCAN':'1','INTEGRA_CLAMSCAN':''}):
            self.assertEqual(self.post(w,'request',d,'/app/requests',files={'attachment':('x.pdf',b'%PDF-1.4\n%%EOF','application/pdf')}).status_code,503)
        with patch.dict(os.environ,{'INTEGRA_CLAMSCAN':'fake'}),patch('security.shutil.which',return_value='/fake'),patch('security.subprocess.run') as run:
            run.return_value.returncode=1
            self.assertEqual(self.post(w,'request',d,'/app/requests',files={'attachment':('x.pdf',b'%PDF-1.4\n%%EOF','application/pdf')}).status_code,400)
    def test_privacy_and_audit(self):
        w=self.sign('marina');other=self.sign('carlos');sst=self.sign('sst');p=self.sign('portaria')
        self.assertEqual(self.post(w,'privacy_request',{'kind':'Correção dos dados','message':'Mensagem de teste exclusiva','worker':self.carlos},'/app/privacy').status_code,200)
        self.assertNotIn('Mensagem de teste exclusiva',other.get('/app/privacy').text);self.assertEqual(p.get('/app/privacy').status_code,403)
        with a.db() as c:r=a.one(c,'SELECT * FROM privacy_requests');i=r['id'];self.assertEqual(r['worker'],self.marina)
        self.assertEqual(self.post(w,'privacy_status',{'id':i,'status':'Respondida','response':'Indevida'},'/app/privacy').status_code,403)
        self.assertEqual(self.post(sst,'privacy_status',{'id':i,'status':'Respondida','response':'Resposta autorizada'},'/app/privacy').status_code,200);self.assertIn('Resposta autorizada',w.get('/app/privacy').text)
        with a.db() as c:r=a.one(c,"SELECT * FROM audit WHERE action='Privacidade: Respondida'");self.assertIn('Aberta',r['before_state']);self.assertIn('Respondida',r['after_state']);self.assertNotIn('Resposta autorizada',r['after_state'])
    def test_mfa_and_replay(self):
        secret='JBSWY3DPEHPK3PXP';step=int(time.time())//30
        with a.db() as c:
            u=a.one(c,"SELECT id FROM users WHERE email='sst@integra.test'")['id'];c.execute('INSERT INTO mfa(user_id,secret) VALUES(?,?)',(u,security.seal(a.DB,secret.encode(),f'mfa:{u}')))
        def login(code=None):
            c=TestClient(a.app);r=c.get('/');f={'csrf':self.csrf(r.text),'email':'sst@integra.test','password':original.DEMO_PASSWORD}
            if code:f['otp']=code
            return c.post('/login',data=f,follow_redirects=False)
        self.assertEqual(login().status_code,401);self.assertEqual(login(security.totp(secret,step)).status_code,303);self.assertEqual(login(security.totp(secret,step)).status_code,401)
    def test_retention_preview_and_hold(self):
        w,i,pdf=self.attachment()
        self.assertEqual(self.post(w,'cancel_request',{'id':i},'/app/requests').status_code,200)
        with a.db() as c:
            t=a.one(c,'SELECT tenant FROM requests')['tenant'];c.execute("UPDATE audit SET created='2000-01-01T00:00:00+00:00' WHERE action='Solicitação: Cancelada'");self.assertEqual(privacy_admin.purge(c,t,True),[])
            privacy_admin.set_retention(c,t,30,True);self.assertEqual(len(privacy_admin.purge(c,t)),1);c.execute("INSERT INTO attachment_holds VALUES(?,'requests',?)",(t,i));self.assertEqual(privacy_admin.purge(c,t,True),[]);c.execute('DELETE FROM attachment_holds');self.assertEqual(len(privacy_admin.purge(c,t,True)),1);self.assertIsNone(a.one(c,'SELECT file_data FROM requests')['file_data'])
    def test_restricted_portaria(self):
        p=self.sign('portaria');result=self.check(p,self.paulo);url=result.url.path
        with a.db() as c:
            u=a.one(c,"SELECT * FROM users WHERE role='portaria'");w=a.one(c,'SELECT company FROM workers WHERE id=?',(self.marina,));unit=a.one(c,'SELECT unit FROM activities WHERE id=?',(self.a1,));c.execute('INSERT INTO portaria_scope VALUES(?,?)',(u['id'],u['tenant']));c.execute('INSERT INTO portaria_companies VALUES(?,?)',(u['id'],w['company']));c.execute('INSERT INTO portaria_units VALUES(?,?)',(u['id'],unit['unit']))
        self.assertNotIn('Paulo Lima',p.get('/app/verify').text);self.assertEqual(self.check(p,self.paulo).status_code,404);self.assertEqual(p.get(url).status_code,404);self.assertNotIn('Paulo Lima',p.get('/app/history').text);self.assertIn('>APTO<',self.check(p,self.carlos).text)
    def test_https_enforcement(self):
        with patch.object(a,'SECURE',True):
            self.assertEqual(TestClient(a.app).get('/').status_code,403)
            r=TestClient(a.app,base_url='https://testserver').get('/');self.assertEqual(r.status_code,200);self.assertIn('Secure',r.headers['set-cookie']);self.assertIn('max-age',r.headers['strict-transport-security'])
    def test_streamed_body_limit(self):
        c=TestClient(a.app);r=c.post('/login',content=(b'x'*1024*1024 for _ in range(7)),headers={'Content-Type':'application/octet-stream'});self.assertEqual(r.status_code,413)
if __name__=='__main__':unittest.main()
