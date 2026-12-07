"""Explicit local setup; no sample data is inserted on normal startup."""
import argparse, getpass, re
from datetime import timedelta
from app import db, init, execute, password_hash, now, today, one

DEMO_PASSWORD='Integra-local-2026!'
def create_tenant(c,name,email,password):
    if len(password)<12 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):raise ValueError('E-mail inválido ou senha curta (mínimo 12 caracteres).')
    t=execute(c,'INSERT INTO tenants(name) VALUES(?)',(name,));u=execute(c,'INSERT INTO users(tenant,email,name,role,password) VALUES(?,?,?,?,?)',(t,email.lower(),'Supervisor de SST','sst',password_hash(password))); return t,u

def seed():
    with db() as c:
        if one(c,"SELECT id FROM users WHERE email='sst@integra.test'"):return
        t,admin=create_tenant(c,'Operação fictícia — Terminal A','sst@integra.test',DEMO_PASSWORD)
        co=execute(c,'INSERT INTO companies(tenant,name) VALUES(?,?)',(t,'Vidraça Norte (fictícia)')); co2=execute(c,'INSERT INTO companies(tenant,name) VALUES(?,?)',(t,'Estrutura Sul (fictícia)'));un=execute(c,'INSERT INTO units(tenant,name) VALUES(?,?)',(t,'Terminal A (fictício)'))
        execute(c,'INSERT INTO users(tenant,email,name,role,password) VALUES(?,?,?,?,?)',(t,'portaria@integra.test','Operador de Portaria','portaria',password_hash(DEMO_PASSWORD)))
        types={}
        for key,name,scope,cat,exp in [('aso','ASO — Atestado de Saúde Ocupacional','worker','Saúde ocupacional',1),('nr35','NR-35','worker','Treinamento',1),('hab','Certificação/Habilitação','worker','Certificação',1),('art','ART','activity','Documento',1),('apr','APR','activity','Documento',1),('pt','PT','activity','Autorização',1),('resgate','Plano de Resgate','activity','Documento',0),('anc','Sistema de Ancoragem','activity','Documento',1)]:
            types[key]=execute(c,'INSERT INTO types(tenant,name,scope,category,requires_expiry) VALUES(?,?,?,?,?)',(t,name,scope,cat,exp))
        def doc(key,w,a,d):
            execute(c,'INSERT INTO documents(tenant,worker,activity,type,reference,issued,expires,validated,valid_aso,created,reviewer) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(t,w,a,types[key],'FICTÍCIO-'+key,(today()-timedelta(days=60)).isoformat(),(today()+timedelta(days=d)).isoformat() if d is not None else None,1,1,now(),admin))
        for email,name,reg,company,days in [('carlos','Carlos Mendes','MAT-20418',co,160),('marina','Marina Souza','MAT-20431',co,-20),('paulo','Paulo Lima','MAT-30207',co2,90),('ana','Ana Beatriz Costa','MAT-20399',co,12)]:
            w=execute(c,'INSERT INTO workers(tenant,company,name,registration,job) VALUES(?,?,?,?,?)',(t,company,name,reg,'Montagem de fachada'));execute(c,'INSERT INTO users(tenant,worker,email,name,role,password) VALUES(?,?,?,?,?,?)',(t,w,email+'@integra.test',name,'worker',password_hash(DEMO_PASSWORD))); doc('aso',w,None,days);doc('hab',w,None,300)
            if email!='paulo':doc('nr35',w,None,240)
        for area,name,req in [('Torre B — Fachada norte','Substituição de peles de vidro',['nr35','hab','aso','art','apr','pt','resgate','anc']),('Torre C — Fachada sul','Substituição de peles de vidro',['nr35','hab','aso','art','apr','pt','resgate','anc']),('Torre B — Fachada norte','Inspeção visual de fachada em solo',['aso','apr'])]:
            a=execute(c,'INSERT INTO activities(tenant,unit,name,area) VALUES(?,?,?,?)',(t,un,name,area))
            for k in req:c.execute('INSERT INTO requirements VALUES(?,?)',(a,types[k]))
            for k in req:
                if k in ('aso','nr35','hab') or ('Torre C' in area and k in ('pt','resgate')):continue
                doc(k,None,a,0 if k in ('pt','apr') else None if k=='resgate' else 90)

def main():
    p=argparse.ArgumentParser();p.add_argument('--demo',action='store_true');p.add_argument('--tenant');p.add_argument('--email');p.add_argument('--portaria',action='store_true');args=p.parse_args();init()
    if args.demo:
        seed();print('Dados fictícios criados. Veja README para credenciais de teste.');return
    if not args.tenant or not args.email:p.error('Informe --tenant e --email ou --demo.')
    password=getpass.getpass('Senha (mín. 12 caracteres): ')
    with db() as c:
        if args.portaria:
            t=one(c,'SELECT id FROM tenants WHERE name=?',(args.tenant,));
            if not t:raise ValueError('Organização não encontrada.')
            if len(password)<12 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',args.email):raise ValueError('Credenciais inválidas.')
            execute(c,'INSERT INTO users(tenant,email,name,role,password) VALUES(?,?,?,?,?)',(t['id'],args.email.lower(),'Operador de Portaria','portaria',password_hash(password)))
        else:create_tenant(c,args.tenant,args.email,password)
    print('Conta criada.')
if __name__=='__main__':main()
