import os, sqlite3, secrets, hashlib, hmac, json, time, re
from pathlib import Path
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from contextlib import contextmanager
from html import escape
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
import security
from cryptography.exceptions import InvalidTag

ROOT=Path(__file__).resolve().parent
DB=Path(os.getenv('INTEGRA_DB',str(ROOT/'data'/'integra.sqlite3')))
SECURE=os.getenv('INTEGRA_HTTPS','0')=='1'
TZ=ZoneInfo('America/Recife')
app=FastAPI(title='INTEGRA',docs_url=None,redoc_url=None,openapi_url=None)
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def today(): return datetime.now(TZ).date()
def e(v): return escape(str(v if v is not None else ''),quote=True)
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def password_hash(p):
    salt=secrets.token_hex(16); return salt+'$'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def password_ok(p,h):
    try:
        s,v=h.split('$'); return hmac.compare_digest(hashlib.scrypt(p.encode(),salt=bytes.fromhex(s),n=16384,r=8,p=1).hex(),v)
    except (ValueError,TypeError): return False
DUMMY=password_hash('invalid-account')
@contextmanager
def db():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=10);
    try: os.chmod(DB,0o600)
    except OSError: pass
    c.execute('PRAGMA secure_delete=ON'); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=10000')
    try:
        yield c; c.commit()
    except BaseException: c.rollback(); raise
    finally: c.close()
def rows(c,q,args=()): return c.execute(q,args).fetchall()
def one(c,q,args=()): return c.execute(q,args).fetchone()
def execute(c,q,args=()): return c.execute(q,args).lastrowid
def init():
    with db() as c:
        c.executescript((ROOT/'schema.sql').read_text(encoding='utf-8')); c.execute('PRAGMA journal_mode=WAL')
        c.execute('BEGIN IMMEDIATE')
        if not one(c,'SELECT version FROM security_migrations WHERE version=1'):
            security.key(DB,create=True)
            columns={r['name'] for r in rows(c,'PRAGMA table_info(audit)')}
            for col in ('before_state','after_state'):
                if col not in columns:c.execute(f"ALTER TABLE audit ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
            for table in ('requests','documents'):
                for r in rows(c,f'SELECT id,tenant,file_data FROM {table} WHERE file_data IS NOT NULL'):
                    if not r['file_data'].startswith(security.MAGIC):
                        c.execute(f'UPDATE {table} SET file_data=? WHERE id=?',(security.seal(DB,r['file_data'],security.attachment_context(table,r['tenant'],r['id'])),r['id']))
            c.execute('INSERT INTO security_migrations VALUES(1)')
        else: security.key(DB) # never silently replace a lost key
        if not one(c,'SELECT version FROM security_migrations WHERE version=2'):
            columns={r['name'] for r in rows(c,'PRAGMA table_info(checks)')}
            for col in ('company_at_check','unit_at_check'):
                if col not in columns:c.execute(f'ALTER TABLE checks ADD COLUMN {col} INTEGER')
            c.execute('INSERT INTO security_migrations VALUES(2)')
    with db() as c:c.execute('PRAGMA wal_checkpoint(TRUNCATE)')
def audit(c,u,action,target,before=None,after=None):
    # Only explicitly selected operational fields; never passwords, clinical notes or file contents.
    dump=lambda value: json.dumps(value,ensure_ascii=False,sort_keys=True) if value is not None else ''
    execute(c,'INSERT INTO audit(tenant,actor,action,target,created,before_state,after_state) VALUES(?,?,?,?,?,?,?)',(u['tenant'],u['id'],action,str(target),now(),dump(before),dump(after)))
def security_event(c,u,event):
    execute(c,'INSERT INTO security_events(tenant,actor,event,created) VALUES(?,?,?,?)',(u['tenant'] if u else None,u['id'] if u else None,event,now()))
def store_attachment(c,table,t,id,blob):
    if blob is not None:c.execute(f'UPDATE {table} SET file_data=? WHERE id=? AND tenant=?',(security.seal(DB,blob,security.attachment_context(table,t,id)),id,t))
def notice(c,u_id,t,msg,key=None): c.execute('INSERT OR IGNORE INTO notifications(tenant,user_id,message,created,event_key) VALUES(?,?,?,?,?)',(t,u_id,msg,now(),key))
def tell_worker(c,t,w,msg):
    for a in rows(c,'SELECT id FROM users WHERE tenant=? AND worker=? AND active=1',(t,w)): notice(c,a['id'],t,msg)
def tell_sst(c,t,msg):
    for a in rows(c,"SELECT id FROM users WHERE tenant=? AND role='sst' AND active=1",(t,)): notice(c,a['id'],t,msg)
def user(c,request,roles=None):
    token=request.cookies.get('integra_session','')
    u=one(c,'SELECT u.*,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1',(digest(token),int(time.time()))) if token else None
    if not u: raise HTTPException(401,'Entre na sua conta.')
    if roles and u['role'] not in roles: raise HTTPException(403,'Acesso não autorizado para este perfil.')
    if u['role']=='worker' and not one(c,'SELECT id FROM workers WHERE id=? AND tenant=? AND active=1',(u['worker'],u['tenant'])): raise HTTPException(403,'Cadastro inativo.')
    return u
def scoped(c,table,id,t):
    if table not in ('workers','activities','types','companies','units','requests','schedules','documents','users'): raise RuntimeError('table')
    r=one(c,f'SELECT * FROM {table} WHERE id=? AND tenant=?',(id,t))
    if not r: raise HTTPException(404,'Registro não encontrado.')
    return r
def check_csrf(u,f):
    if not hmac.compare_digest(u['csrf'],str(f.get('csrf',''))): raise HTTPException(403,'Sessão ou formulário inválido. Atualize a página.')
def txt(f,k,limit=200,required=True):
    v=str(f.get(k,'')).strip()
    if len(v)>limit or (required and not v): raise HTTPException(400,f'Campo inválido: {k}.')
    return v
def num(f,k):
    try: v=int(f.get(k,'')); assert v>0; return v
    except (ValueError,TypeError,AssertionError): raise HTTPException(400,f'Identificador inválido: {k}.')
def day(s):
    try: return date.fromisoformat(s)
    except (ValueError,TypeError): raise HTTPException(400,'Data inválida.')
async def file_from(f):
    a=f.get('attachment')
    if not a or not getattr(a,'filename',None): return None,None
    try: b=await a.read(5*1024*1024+1)
    finally: await a.close()
    if len(b)>5*1024*1024 or not b.startswith(b'%PDF-') or not a.filename.lower().endswith('.pdf'): raise HTTPException(400,'Anexe apenas PDF de até 5 MB.')
    try: security.scan_pdf(b)
    except ValueError as ex: raise HTTPException(400,str(ex))
    except RuntimeError as ex: raise HTTPException(503,str(ex))
    return 'documento.pdf',b

def status(d):
    if not d: return 'Ausente'
    if not d['validated']: return 'Pendente de validação'
    if not d['valid_aso']: return 'Não atende'
    if d['expires']:
        n=(date.fromisoformat(d['expires'])-today()).days
        if n<0:return 'Vencido'
        if n<=30:return 'Vence hoje' if n==0 else f'Vence em {n} dias'
    return 'Atendido'
def valid(s): return s=='Atendido' or s.startswith('Vence ' )
def current_doc(c,t,typ,worker=None,activity=None):
    col,val=('worker',worker) if worker is not None else ('activity',activity)
    return one(c,f'SELECT * FROM documents WHERE tenant=? AND {col}=? AND type=? ORDER BY validated DESC,id DESC LIMIT 1',(t,val,typ))
def evaluate(c,t,w,a):
    if not w['active'] or not a['active']: raise HTTPException(400,'Trabalhador ou atividade inativa.')
    req=rows(c,'SELECT ty.* FROM requirements r JOIN types ty ON ty.id=r.type WHERE r.activity=? AND ty.tenant=? ORDER BY ty.scope DESC,ty.name',(a['id'],t))
    items=[]
    for ty in req:
        d=current_doc(c,t,ty['id'],worker=w['id']) if ty['scope']=='worker' else current_doc(c,t,ty['id'],activity=a['id'])
        s=status(d)
        if d and ty['requires_expiry'] and not d['expires']: s='Validade ausente'
        items.append({'name':ty['name'],'scope':ty['scope'],'status':s,'ok':valid(s)})
    return {'apto':bool(items) and all(x['ok'] for x in items),'items':items,'reason': 'Nenhum requisito configurado' if not items else ''}
def portaria_allowed(c,u,company=None,unit=None):
    if u['role']!='portaria' or not one(c,'SELECT user_id FROM portaria_scope WHERE user_id=? AND tenant=?',(u['id'],u['tenant'])):return True
    if company is not None and not one(c,'SELECT company FROM portaria_companies WHERE user_id=? AND company=?',(u['id'],company)):return False
    if unit is not None and not one(c,'SELECT unit FROM portaria_units WHERE user_id=? AND unit=?',(u['id'],unit)):return False
    return True

def historical_allowed(c,u,r):
    if not portaria_allowed(c,u,r['company_id'],r['unit_id']):return False
    if u['role']=='portaria' and one(c,'SELECT user_id FROM portaria_scope WHERE user_id=?',(u['id'],)):
        # Older checks with no recorded company/unit are not visible to restricted accounts.
        if r['company_at_check'] is None or r['unit_at_check'] is None:return False
        return portaria_allowed(c,u,r['company_at_check'],r['unit_at_check'])
    return True

def record_check(c,u,wid,aid):
    t=u['tenant']; w=scoped(c,'workers',wid,t); a=scoped(c,'activities',aid,t)
    if not portaria_allowed(c,u,w['company'],a['unit']):raise HTTPException(404,'Trabalhador ou atividade não autorizado.')
    r=evaluate(c,t,w,a)
    i=execute(c,'INSERT INTO checks(tenant,worker,activity,operator,created,apto,details,company_at_check,unit_at_check) VALUES(?,?,?,?,?,?,?,?,?)',(t,wid,aid,u['id'],now(),int(r['apto']),json.dumps(r,ensure_ascii=False),w['company'],a['unit'])); audit(c,u,'Verificação',i); return i,r

def refresh_alerts(c,u):
    t=u['tenant']; role=u['role']
    if role=='portaria': return
    q='SELECT d.id,d.worker,d.expires,d.type,ty.name,w.name AS worker_name FROM documents d JOIN types ty ON ty.id=d.type LEFT JOIN workers w ON w.id=d.worker WHERE d.tenant=? AND d.validated=1 AND d.expires IS NOT NULL AND d.expires<=?'
    args=[t,(today()+timedelta(days=30)).isoformat()]
    if role=='worker': q+=' AND d.worker=?'; args.append(u['worker'])
    for d in rows(c,q,args):
        phase='vencido' if d['expires']<today().isoformat() else 'próximo do vencimento'
        msg=f"{d['name']} {phase} ({d['expires']})"+(f" — {d['worker_name']}" if role=='sst' and d['worker_name'] else '')
        notice(c,u['id'],t,msg,f"doc:{d['id']}:{phase}")
    if role=='sst':
        for s in rows(c,"SELECT id FROM schedules WHERE tenant=? AND status='Agendado' AND date<?",(t,datetime.now(TZ).isoformat(timespec='minutes')[:16])): notice(c,u['id'],t,f'Agendamento #{s["id"]} atrasado.',f'late:{s["id"]}')

LOGO='<svg width="38" height="38" viewBox="0 0 32 32" aria-hidden="true"><path d="M8 9H24L16 24Z" fill="none" stroke="#0b6f8f" stroke-width="2" stroke-linejoin="round"/><circle cx="8" cy="9" r="4" fill="#0b6f8f"/><circle cx="24" cy="9" r="4" fill="#102a33"/><circle cx="16" cy="24" r="4" fill="#2aa38f"/></svg>'
BRAND=f'<div class="brand">{LOGO}<div><b>INTEGRA</b><small>Segurança Operacional Conectada</small></div></div>'
ROLES={'sst':'Supervisor de SST','worker':'Trabalhador','portaria':'Portaria'}
NAV={'sst':[('dashboard','Painel'),('verify','Verificação de segurança'),('requests','Pendências e solicitações'),('schedule','Agenda'),('workers','Trabalhadores'),('documents','Documentos'),('settings','Empresas, unidades e atividades'),('history','Histórico'),('audit','Auditoria'),('notifications','Notificações')], 'worker':[('dashboard','Meu painel'),('documents','Meus documentos'),('requests','Minhas solicitações'),('schedule','Meus agendamentos'),('notifications','Notificações')], 'portaria':[('verify','Controle de acesso'),('history','Histórico de verificações')]}
for role in ('sst','worker'): NAV[role].append(('privacy','Privacidade'))
def base(body,title='INTEGRA'):
    return f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} | INTEGRA</title><link rel="stylesheet" href="/static/css/style.css"><link rel="stylesheet" href="/static/css/fullstack.css"><link rel="icon" href="/static/imagens/svg-viewer-png-output.png.jpeg"></head><body>{body}</body></html>'
def csrf(u): return f'<input type="hidden" name="csrf" value="{e(u["csrf"])}">'
def form(u,action,body,button='Salvar',multipart=False): return f'<form method="post" action="/action/{action}" {"enctype=\"multipart/form-data\"" if multipart else ""}>{csrf(u)}{body}<button class="btn" type="submit">{e(button)}</button></form>'
def field(label,name,kind='text',value='',required=True): return f'<label class="field"><span>{e(label)}</span><input name="{e(name)}" type="{e(kind)}" value="{e(value)}" {"required" if required else ""}></label>'
def select(label,name,opts,selected=None): return f'<label class="field"><span>{e(label)}</span><select name="{e(name)}" required><option value="">Selecione</option>'+''.join(f'<option value="{e(v)}" {"selected" if str(v)==str(selected) else ""}>{e(l)}</option>' for v,l in opts)+'</select></label>'
def textarea(label,name):return f'<label class="field"><span>{e(label)}</span><textarea name="{e(name)}" maxlength="1000" rows="3"></textarea></label>'
def hidden(name,val): return f'<input type="hidden" name="{e(name)}" value="{e(val)}">'
def panel(title,body):return f'<section class="panel section"><div class="panel-h"><h2>{e(title)}</h2></div><div class="panel-b">{body}</div></section>'
def table(headers,data):
    return '<div class="tbl-wrap"><table><thead><tr>'+''.join(f'<th>{e(h)}</th>' for h in headers)+'</tr></thead><tbody>'+(''.join('<tr>'+''.join(f'<td>{x}</td>' for x in r)+'</tr>' for r in data) or f'<tr><td colspan="{len(headers)}" class="empty">Nenhum registro encontrado.</td></tr>')+'</tbody></table></div>'
def badge(s): return f'<span class="badge {"b-ok" if valid(s) or s in ("Concluída","Concluído","APTO") else "b-bad" if s in ("Vencido","Ausente","Não atende","NÃO APTO","Rejeitada") else "b-warn"}">{e(s)}</span>'
def shell(u,page,title,body,msg=''):
    nav=''.join(f'<a href="/app/{k}" {"aria-current=\"page\"" if k==page else ""}>{e(l)}</a>' for k,l in NAV[u['role']])
    content=f'<div id="app"><aside class="side">{BRAND}<nav class="nav">{nav}</nav><div class="side-bottom">{form(u,"logout","","Sair")}<div class="who"><div class="av">{e(u["name"][:2].upper())}</div><div><b>{e(u["name"])}</b>{e(ROLES[u["role"]])}</div></div></div></aside><main><header class="page-head"><div><h1>{e(title)}</h1><p>Gestão de segurança operacional</p></div></header>{f"<div class=\"feedback\" role=\"status\">{e(msg)}</div>" if msg else ""}{body}</main></div>'
    return HTMLResponse(base(content,title))
def login_page(message='',status_code=200,mfa=False):
    token=secrets.token_urlsafe(24)
    body=f'<div id="login"><div class="login-box">{BRAND}<h1>Entrar</h1><p>Acesse sua conta para continuar.</p>{f"<p class=\"error\" role=\"alert\">{e(message)}</p>" if message else ""}<form method="post" action="/login">{hidden("csrf",token)}{field("E-mail","email","email")}{field("Senha","password","password")}{field("Código do autenticador (6 dígitos)","otp") if mfa else ''}<button class="btn block" type="submit">Entrar</button></form><p class="login-note">Acesso restrito a usuários autorizados.</p></div></div>'
    r=HTMLResponse(base(body,'Entrar'),status_code=status_code);r.set_cookie('integra_login',token,httponly=True,samesite='strict',secure=SECURE,max_age=600);return r
class BodyLimit:
    def __init__(self,app,limit=6*1024*1024):self.app,self.limit=app,limit
    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or scope.get('method') not in ('POST','PUT','PATCH'):return await self.app(scope,receive,send)
        chunks=[];size=0
        while True:
            event=await receive()
            if event['type']=='http.disconnect':return
            body=event.get('body',b'');size+=len(body)
            if size>self.limit:return await Response('Arquivo muito grande.',status_code=413)(scope,receive,send)
            chunks.append(body)
            if not event.get('more_body',False):break
        sent=False
        async def replay():
            nonlocal sent
            if sent:return await receive()
            sent=True;return {'type':'http.request','body':b''.join(chunks),'more_body':False}
        return await self.app(scope,replay,send)
app.add_middleware(BodyLimit)
@app.middleware('http')
async def headers(request,call_next):
    if SECURE and request.url.scheme!='https':return Response('HTTPS obrigatório.',status_code=403)
    # bound body size before multipart parsing (including chunked requests through normal reverse proxy)
    try: length=int(request.headers.get('content-length','0'))
    except ValueError: return Response(status_code=400)
    if length>6*1024*1024:return Response('Arquivo muito grande.',status_code=413)
    r=await call_next(request);r.headers['X-Content-Type-Options']='nosniff';r.headers['X-Frame-Options']='DENY';r.headers['Referrer-Policy']='no-referrer';r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    if not request.url.path.startswith('/static/'):r.headers['Cache-Control']='no-store'
    if SECURE:r.headers['Strict-Transport-Security']='max-age=31536000'
    r.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
    return r
@app.exception_handler(HTTPException)
async def error_handler(request,ex):
    if ex.status_code in (403,404):
        with db() as c:
            try: u=user(c,request)
            except HTTPException: u=None
            if u:security_event(c,u,'Acesso recusado ou registro indisponível')
    if request.url.path.startswith('/api/'):return JSONResponse({'detail':ex.detail},status_code=ex.status_code)
    if ex.status_code==401:return RedirectResponse('/',303)
    return HTMLResponse(base(f'<main><section class="panel panel-b"><h1>{ex.status_code} — {e(ex.detail)}</h1><p><a href="/app">Voltar ao painel</a></p></section></main>'),status_code=ex.status_code)
@app.get('/')
def home(request:Request):
    with db() as c:
        try: user(c,request);return RedirectResponse('/app',303)
        except HTTPException: return login_page()
# In-process rate limiting for local installation; reverse proxy should enforce distributed rate limits.
_attempts={}
@app.post('/login')
async def login(request:Request):
    f=await request.form(); key=request.client.host if request.client else 'local'; ts=time.monotonic()
    if len(_attempts)>10000: _attempts.clear()
    attempts=[x for x in _attempts.get(key,[]) if ts-x<60]
    if len(attempts)>=12: return login_page('Muitas tentativas. Tente novamente em um minuto.',429)
    _attempts[key]=attempts+[ts]
    if not request.cookies.get('integra_login') or not hmac.compare_digest(request.cookies['integra_login'],str(f.get('csrf',''))): return login_page('Formulário expirado. Tente novamente.',403)
    email=str(f.get('email','')).strip().lower()[:254]; p=str(f.get('password',''))[:512]
    with db() as c:
        u=one(c,'SELECT * FROM users WHERE email=? AND active=1',(email,))
        ok=password_ok(p,u['password'] if u else DUMMY)
        if not u or not ok:
            security_event(c,u,'Credenciais recusadas');return login_page('E-mail ou senha inválidos.',401)
        c.execute('BEGIN IMMEDIATE')
        m=one(c,'SELECT * FROM mfa WHERE user_id=?',(u['id'],))
        if m:
            secret=security.open_sealed(DB,m['secret'],f'mfa:{u["id"]}').decode()
            step=security.check_totp(secret,str(f.get('otp','')),m['last_step'])
            if step is None:
                security_event(c,u,'MFA solicitado ou recusado');return login_page('Informe novamente suas credenciais e o código do autenticador.',401,mfa=True)
            c.execute('UPDATE mfa SET last_step=? WHERE user_id=?',(step,u['id']))
        elif os.environ.get('INTEGRA_REQUIRE_MFA')=='1' and u['role'] in ('sst','portaria'):
            security_event(c,u,'MFA obrigatório não cadastrado');return login_page('Conta requer configuração do autenticador pelo responsável.',403)
        security_event(c,u,'Login autorizado')
        token=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires<=?',(int(time.time()),));old=request.cookies.get('integra_session');
        if old:c.execute('DELETE FROM sessions WHERE token=?',(digest(old),))
        execute(c,'INSERT INTO sessions VALUES(?,?,?,?)',(digest(token),u['id'],int(time.time())+8*3600,secrets.token_urlsafe(32))); audit(c,u,'Login','sessão')
    _attempts.pop(key,None); r=RedirectResponse('/app',303);r.set_cookie('integra_session',token,httponly=True,samesite='strict',secure=SECURE,max_age=8*3600);r.delete_cookie('integra_login');return r
@app.get('/app')
def app_home(request:Request):
    with db() as c:u=user(c,request);return RedirectResponse('/app/'+NAV[u['role']][0][0],303)

def opts(c,table,t,extra=''):
    return [(r['id'],r['name']) for r in rows(c,f'SELECT id,name FROM {table} WHERE tenant=? '+extra+' ORDER BY name',(t,))]
def req_rows(c,u):
    q='SELECT r.id,r.worker,r.type,r.kind,r.status,r.created,r.notes,r.response,r.file_name,w.name AS worker_name,ty.name AS type_name,s.date AS scheduled,s.location FROM requests r JOIN workers w ON w.id=r.worker JOIN types ty ON ty.id=r.type LEFT JOIN schedules s ON s.request=r.id WHERE r.tenant=?'
    args=[u['tenant']]
    if u['role']=='worker':q+=' AND r.worker=?';args.append(u['worker'])
    return rows(c,q+' ORDER BY r.id DESC',args)
TRANS={'Solicitada':['Em análise','Rejeitada','Cancelada'],'Em análise':['Correção solicitada','Aprovada','Rejeitada','Cancelada'],'Correção solicitada':['Em análise','Rejeitada','Cancelada'],'Aprovada':['Agendada','Concluída','Cancelada'],'Agendada':['Concluída','Cancelada'],'Concluída':[],'Rejeitada':[],'Cancelada':[]}
def request_table(c,u):
    t=u['tenant']; data=[]
    for r in req_rows(c,u):
        info=e(r['response'])+(f'<br>Agendamento: {e(r["scheduled"])} — {e(r["location"])}' if r['scheduled'] else '')
        if r['file_name']:info+=f'<br><a href="/download/request/{r["id"]}">Baixar anexo</a>'
        if u['role']=='sst':
            transitions=[(x,x) for x in TRANS[r['status']] if x!='Agendada']
            action=form(u,'request_status',hidden('id',r['id'])+select('Novo status','status',transitions)+textarea('Resposta','response'),'Atualizar') if transitions else '—'
            if r['status'] in ('Aprovada','Agendada'):
                action+=f'<details><summary>Agendar / reagendar</summary>'+form(u,'schedule',hidden('id',r['id'])+field('Data e horário','date','datetime-local',r['scheduled'] or '')+field('Local','location',value=r['location'] or '')+field('Responsável','responsible'),'Salvar agendamento')+'</details>'
        else:
            action=form(u,'resubmit',hidden('id',r['id'])+textarea('Complemento','notes')+field('Anexo PDF','attachment','file',required=False),'Reenviar',True) if r['status']=='Correção solicitada' else form(u,'cancel_request',hidden('id',r['id']),'Cancelar') if r['status'] in ('Solicitada','Em análise','Correção solicitada') else '—'
        data.append([e(r['id']),e(r['worker_name']),e(r['kind'])+'<br><small>'+e(r['type_name'])+'</small>',badge(r['status']),e(r['notes']),info,action])
    return table(['ID','Trabalhador','Solicitação','Status','Observação','Resposta / agenda','Ações'],data)
def new_request(c,u):
    t=u['tenant']; types=opts(c,'types',t,"AND scope='worker'")
    worker=select('Trabalhador','worker',opts(c,'workers',t,'AND active=1')) if u['role']=='sst' else ''
    return form(u,'request',worker+select('Tipo de solicitação','kind',[(x,x) for x in ('Exame ocupacional','Treinamento','Renovação','Regularização')])+select('Documento ou requisito','type',types)+textarea('Observações (não inclua informações clínicas)','notes')+field('Anexo PDF opcional','attachment','file',required=False),'Enviar solicitação',True)
def docs_table(c,u):
    t=u['tenant']; q='SELECT d.id,d.worker,d.activity,d.reference,d.issued,d.expires,d.validated,d.valid_aso,d.file_name,ty.name,ty.requires_expiry,w.name AS worker_name,a.name AS activity_name FROM documents d JOIN types ty ON ty.id=d.type LEFT JOIN workers w ON w.id=d.worker LEFT JOIN activities a ON a.id=d.activity WHERE d.tenant=?';args=[t]
    if u['role']=='worker':q+=' AND d.worker=?';args.append(u['worker'])
    data=[]
    for r in rows(c,q+' ORDER BY d.validated DESC,d.id DESC',args):
        s=status(r); s='Validade ausente' if r['validated'] and r['requires_expiry'] and not r['expires'] else s
        action=f'<a href="/download/document/{r["id"]}">Baixar PDF</a>' if r['file_name'] else '—'
        data.append([e(r['worker_name'] or r['activity_name']),e(r['name']),e(r['reference']),e(r['issued']),e(r['expires'] or 'Sem vencimento'),badge(s if r['validated'] else 'Substituído'),action])
    return table(['Vinculado a','Tipo','Referência','Emissão','Validade','Status','Arquivo'],data)
def doc_form(c,u,scope):
    t=u['tenant']; own='worker' if scope=='worker' else 'activity'; options=opts(c,'workers' if scope=='worker' else 'activities',t,'AND active=1'); types=opts(c,'types',t,f"AND scope='{scope}'")
    body=hidden('scope',scope)+select('Trabalhador' if scope=='worker' else 'Atividade',own,options)+select('Tipo de documento','type',types)+field('Referência do documento verificado','reference')+field('Data de emissão','issued','date')+field('Data de validade','expires','date',required=False)+select('Resultado de validação','valid_aso',[('1','Atende aos requisitos'),('0','Não atende aos requisitos')])+field('Comprovante PDF (opcional)','attachment','file',required=False)
    return form(u,'document',body+'<p class="muted">Registre somente documentos efetivamente conferidos. Não inclua diagnósticos ou resultados clínicos.</p>','Registrar documento validado',True)
def verify_form(c,u):
    t=u['tenant']; ws=rows(c,'SELECT w.id,w.name,w.registration,w.company AS company_id,co.name AS company FROM workers w JOIN companies co ON co.id=w.company WHERE w.tenant=? AND w.active=1 ORDER BY w.name',(t,)); acts=rows(c,'SELECT a.id,a.name,a.area,a.unit AS unit_id,un.name AS unit FROM activities a JOIN units un ON un.id=a.unit WHERE a.tenant=? AND a.active=1 ORDER BY a.name',(t,))
    return form(u,'verify',select('Trabalhador / matrícula','worker',[(w['id'],w['name']+' · '+w['registration']+' · '+w['company']) for w in ws if portaria_allowed(c,u,company=w['company_id'])])+select('Atividade / área / unidade','activity',[(a['id'],a['name']+' · '+a['area']+' · '+a['unit']) for a in acts if portaria_allowed(c,u,unit=a['unit_id'])]),'Verificar requisitos')
def history_table(c,u):
    data=[]
    for r in rows(c,'SELECT ch.id,ch.created,ch.apto,ch.company_at_check,ch.unit_at_check,w.name,w.company AS company_id,a.unit AS unit_id,a.name AS activity,a.area,u.name AS operator FROM checks ch JOIN workers w ON w.id=ch.worker JOIN activities a ON a.id=ch.activity JOIN users u ON u.id=ch.operator WHERE ch.tenant=? ORDER BY ch.id DESC LIMIT 200',(u['tenant'],)):
        if not historical_allowed(c,u,r):continue
        data.append([e(r['created']),e(r['name']),e(r['activity'])+'<br>'+e(r['area']),badge('APTO' if r['apto'] else 'NÃO APTO'),e(r['operator']),f'<a href="/check/{r["id"]}">Detalhes</a>'])
    return table(['Data / UTC','Trabalhador','Atividade','Resultado','Operador','Detalhes'],data)
def settings_page(c,u):
    t=u['tenant']; co=rows(c,'SELECT * FROM companies WHERE tenant=? ORDER BY name',(t,)); units=rows(c,'SELECT * FROM units WHERE tenant=? ORDER BY name',(t,)); ty=rows(c,'SELECT * FROM types WHERE tenant=? ORDER BY scope,name',(t,)); acts=rows(c,'SELECT a.*,un.name AS unit_name FROM activities a JOIN units un ON un.id=a.unit WHERE a.tenant=?',(t,))
    companies=panel('Empresas',table(['Nome','CNPJ'],[[e(r['name']),e(r['cnpj'])] for r in co])+form(u,'company',field('Nome','name')+field('CNPJ (opcional)','cnpj',required=False),'Cadastrar empresa'))
    unitpanel=panel('Unidades',table(['Nome'],[[e(r['name'])] for r in units])+form(u,'unit',field('Nome','name'),'Cadastrar unidade'))
    types=panel('Tipos de requisito',table(['Nome','Escopo','Categoria','Validade obrigatória'],[[e(r['name']),e(r['scope']),e(r['category']),'Sim' if r['requires_expiry'] else 'Não'] for r in ty])+form(u,'type',field('Nome','name')+select('Escopo','scope',[('worker','Trabalhador'),('activity','Atividade')])+select('Categoria','category',[(x,x) for x in ('Saúde ocupacional','Treinamento','Certificação','Documento','Autorização')])+select('Validade obrigatória','requires_expiry',[('1','Sim'),('0','Não')]),'Cadastrar tipo'))
    actrows=[]
    for a in acts:
        req=rows(c,'SELECT ty.id,ty.name FROM requirements r JOIN types ty ON ty.id=r.type WHERE r.activity=? AND ty.tenant=?',(a['id'],t)); existing={r['id'] for r in req}
        body=hidden('activity',a['id'])+select('Requisito','type',[(r['id'],r['name']+' ('+r['scope']+')') for r in ty if r['id'] not in existing])
        # Removing requirements has a visible audit record; no silent bypass.
        removes=''.join(form(u,'remove_requirement',hidden('activity',a['id'])+hidden('type',r['id']), 'Remover '+r['name']) for r in req)
        actrows.append([e(a['name']),e(a['unit_name'])+' · '+e(a['area']),e(', '.join(r['name'] for r in req)),f'<details><summary>Configurar requisitos</summary>{form(u,"requirement",body,"Adicionar")}{removes}</details>'])
    actpanel=panel('Atividades e requisitos',table(['Atividade','Unidade / área','Requisitos','Configuração'],actrows)+form(u,'activity',select('Unidade','unit',[(r['id'],r['name']) for r in units])+field('Atividade','name')+field('Área','area'),'Cadastrar atividade'))
    return '<div class="cols">'+companies+unitpanel+'</div>'+types+actpanel

def worker_page(c,u):
    t=u['tenant']; data=[]
    for w in rows(c,'SELECT w.*,co.name AS company_name FROM workers w JOIN companies co ON co.id=w.company WHERE w.tenant=? ORDER BY w.name',(t,)):
        account=one(c,'SELECT email FROM users WHERE worker=? AND tenant=?',(w['id'],t)); acc=e(account['email']) if account else 'Sem conta'
        edit=form(u,'worker_update',hidden('id',w['id'])+field('Nome','name',value=w['name'])+field('Matrícula','registration',value=w['registration'])+field('Função','job',value=w['job'])+select('Empresa','company',opts(c,'companies',t),w['company'])+select('Status','active',[('1','Ativo'),('0','Inativo')],w['active']),'Salvar')
        data.append([e(w['name']),e(w['registration']),e(w['company_name']),e(w['job']),badge('Atendido' if w['active'] else 'Inativo'),acc,f'<details><summary>Editar cadastro</summary>{edit}</details>'])
    create=form(u,'worker',field('Nome','name')+field('Matrícula','registration')+field('Função','job')+select('Empresa','company',opts(c,'companies',t))+field('E-mail da conta','email','email')+field('Senha inicial (mín. 12 caracteres)','password','password'),'Cadastrar trabalhador e conta')
    return panel('Trabalhadores',table(['Nome','Matrícula','Empresa','Função','Status','Conta','Ação'],data))+panel('Novo trabalhador',create)
PRIVACY_KINDS=('Acesso aos dados','Correção dos dados','Informações sobre tratamento','Revisão de retenção')
def privacy_page(c,u):
    t=u['tenant']; worker=u['role']=='worker'; q='SELECT p.*,w.name FROM privacy_requests p JOIN workers w ON w.id=p.worker WHERE p.tenant=?'; args=[t]
    if worker:q+=' AND p.worker=?';args.append(u['worker'])
    data=[]
    for r in rows(c,q+' ORDER BY p.id DESC',args):
        choices={'Aberta':['Em análise','Respondida'],'Em análise':['Respondida'],'Respondida':[]}[r['status']]
        action=form(u,'privacy_status',hidden('id',r['id'])+select('Status','status',[(x,x) for x in choices])+textarea('Resposta','response'),'Atualizar') if not worker and choices else '—'
        data.append([e(r['id']),e(r['name']),e(r['kind']),e(r['created']),badge(r['status']),e(r['message']),e(r['response']),action])
    body=panel('Solicitações de privacidade',table(['ID','Trabalhador','Tipo','Abertura UTC','Status','Mensagem','Resposta','Ações'],data))
    if worker:body=panel('Solicitar atendimento de privacidade','<p>Não inclua diagnósticos, senhas ou informações clínicas. A solicitação será analisada pelo responsável autorizado.</p>'+form(u,'privacy_request',select('Tipo','kind',[(x,x) for x in PRIVACY_KINDS])+textarea('Observação','message'),'Enviar solicitação'))+body
    else:
        body+=panel('Eventos de segurança da organização',table(['Data UTC','Evento','Conta (ID)'],[[e(r['created']),e(r['event']),e(r['actor'])] for r in rows(c,'SELECT * FROM security_events WHERE tenant=? ORDER BY id DESC LIMIT 200',(t,))]))
    return body

@app.get('/app/{page}')
def page_view(page:str,request:Request,msg:str=''):
    with db() as c:
        u=user(c,request); t=u['tenant']; role=u['role']; titles=dict(NAV[role])
        if page not in titles:raise HTTPException(403,'Acesso não autorizado para este perfil.')
        refresh_alerts(c,u)
        if page=='dashboard':
            if role=='worker':
                w=scoped(c,'workers',u['worker'],t); co=scoped(c,'companies',w['company'],t); docs=rows(c,'SELECT id,expires,validated,valid_aso FROM documents WHERE tenant=? AND worker=? AND validated=1',(t,w['id'])); rr=req_rows(c,u); vals=[('Documentos atendidos',sum(valid(status(d)) for d in docs)),('Documentos vencidos',sum(status(d)=='Vencido' for d in docs)),('Próximos do vencimento',sum(status(d).startswith('Vence ') for d in docs)),('Solicitações abertas',sum(r['status'] not in ('Concluída','Rejeitada','Cancelada') for r in rr))]; body=panel('Meu cadastro',f'<b>{e(w["name"])}</b><p>{e(w["registration"])} · {e(w["job"])} · {e(co["name"])}</p>')
                body+=panel('Ações rápidas','<div class="quick"><a class="btn" href="/app/requests">Solicitar exame ou regularização</a><a class="btn ghost" href="/app/documents">Meus documentos</a><a class="btn ghost" href="/app/schedule">Meus agendamentos</a></div>')
            else:
                check=rows(c,'SELECT apto FROM checks WHERE tenant=? AND created>=?',(t,datetime.combine(today(),datetime.min.time(),tzinfo=TZ).astimezone(timezone.utc).isoformat())); rr=req_rows(c,u); docs=rows(c,'SELECT id,expires,validated,valid_aso FROM documents WHERE tenant=? AND validated=1',(t,)); vals=[('Trabalhadores ativos',one(c,'SELECT count(*) n FROM workers WHERE tenant=? AND active=1',(t,))['n']),('Verificações hoje',len(check)),('Aptos nas verificações',sum(r['apto'] for r in check)),('Não aptos nas verificações',sum(not r['apto'] for r in check)),('Solicitações abertas',sum(r['status'] not in ('Concluída','Rejeitada','Cancelada') for r in rr))]; body=panel('Documentos que exigem atenção',f'<p>{sum(status(d)=="Vencido" for d in docs)} vencidos · {sum(status(d).startswith("Vence ") for d in docs)} próximos do vencimento.</p><a class="btn ghost" href="/app/documents">Ver documentos</a>')+panel('Orientações de segurança','<div class="guidecards"><div><img src="/static/imagens/documentos.svg" alt=""><b>Documentos</b><p>Confira a validade e a documentação exigida.</p></div><div><img src="/static/imagens/acesso.svg" alt=""><b>Controle de acesso</b><p>Verifique a atividade e a área antes da execução.</p></div><div><img src="/static/imagens/pendencias.svg" alt=""><b>Pendências</b><p>Acompanhe os encaminhamentos até a validação.</p></div></div>')
            body='<div class="panel stats flexible">'+''.join(f'<div class="stat"><b>{v}</b><span>{e(k)}</span></div>' for k,v in vals)+'</div>'+body
        elif page=='verify':body=panel('Trabalhador e atividade',verify_form(c,u))+'<p class="muted">O resultado representa os requisitos cadastrados e não substitui avaliação profissional nem autorização operacional presencial.</p>'
        elif page=='requests':body=panel('Nova solicitação',new_request(c,u))+panel('Acompanhamento',request_table(c,u))
        elif page=='documents':body=panel('Documentos registrados',docs_table(c,u)); body+=('<div class="cols">'+panel('Documento do trabalhador',doc_form(c,u,'worker'))+panel('Documento da atividade',doc_form(c,u,'activity'))+'</div>') if role=='sst' else '<p><a class="btn" href="/app/requests">Solicitar renovação ou regularização</a></p>'
        elif page=='workers':body=worker_page(c,u)
        elif page=='settings':body=settings_page(c,u)
        elif page=='history':body=panel('Verificações recentes',history_table(c,u))
        elif page=='audit':body=panel('Últimas 200 ações',table(['Data / UTC','Usuário','Ação','Registro','Antes','Depois'],[[e(r['created']),e(r['name']),e(r['action']),e(r['target']),e(r['before_state']),e(r['after_state'])] for r in rows(c,'SELECT a.*,u.name FROM audit a JOIN users u ON u.id=a.actor WHERE a.tenant=? ORDER BY a.id DESC LIMIT 200',(t,))]))
        elif page=='privacy':body=privacy_page(c,u)
        elif page=='schedule':
            q='SELECT s.*,r.kind,w.name,ty.name AS type_name FROM schedules s JOIN requests r ON r.id=s.request JOIN workers w ON w.id=r.worker JOIN types ty ON ty.id=r.type WHERE s.tenant=?';args=[t]
            if role=='worker':q+=' AND r.worker=?';args.append(u['worker'])
            data=[]
            for s in rows(c,q+' ORDER BY s.date',args):
                st='Atrasado' if s['status']=='Agendado' and s['date']<datetime.now(TZ).isoformat(timespec='minutes')[:16] else s['status']; data.append([e(s['date'].replace('T',' ')),e(s['name']),e(s['kind'])+' · '+e(s['type_name']),e(s['location']),e(s['responsible']),badge(st),f'<a href="/app/requests">Solicitação #{s["request"]}</a>'])
            body=panel('Agenda de regularizações (horário de Recife)',table(['Data e hora','Trabalhador','Tipo','Local','Responsável','Status','Solicitação'],data))
        elif page=='notifications':body=panel('Notificações',form(u,'read_notices','','Marcar todas como lidas')+table(['Data / UTC','Mensagem','Status'],[[e(r['created']),e(r['message']),'Lida' if r['seen'] else badge('Nova')] for r in rows(c,'SELECT * FROM notifications WHERE user_id=? AND tenant=? ORDER BY id DESC LIMIT 200',(u['id'],t))]))
        return shell(u,page,titles[page],body,msg[:200])
@app.get('/check/{id}')
def result(id:int,request:Request):
    with db() as c:
        u=user(c,request,('sst','portaria')); ch=one(c,'SELECT ch.*,w.name AS worker,w.company AS company_id,a.unit AS unit_id,a.name AS activity,a.area FROM checks ch JOIN workers w ON w.id=ch.worker JOIN activities a ON a.id=ch.activity WHERE ch.id=? AND ch.tenant=?',(id,u['tenant']))
        if not ch or not historical_allowed(c,u,ch):raise HTTPException(404,'Verificação não encontrada.')
        r=json.loads(ch['details']); word='APTO' if r['apto'] else 'NÃO APTO'; body=f'<div class="verdict {"apto" if r["apto"] else "nao"}"><div><div class="v-word">{word}</div><div>{e(ch["worker"])} · {e(ch["activity"])} · {e(ch["area"])}</div></div></div>'
        body+=panel('Requisitos verificados',table(['Requisito','Escopo','Status'],[[e(x['name']),'Trabalhador' if x['scope']=='worker' else 'Atividade',badge(x['status'])] for x in r['items']])+f'<p>{e(r["reason"])}</p><p>Verificação registrada em {e(ch["created"])} (UTC).</p><a class="btn" href="/app/verify">Nova verificação</a>')
        return shell(u,'verify','Resultado da verificação',body)
@app.get('/download/{kind}/{id}')
def download(kind:str,id:int,request:Request):
    if kind not in ('document','request'):raise HTTPException(404,'Arquivo não encontrado.')
    with db() as c:
        u=user(c,request,('sst','worker')); r=scoped(c,'documents' if kind=='document' else 'requests',id,u['tenant'])
        if u['role']=='worker' and r['worker']!=u['worker']:raise HTTPException(404,'Arquivo não encontrado.')
        if not r['file_data']:raise HTTPException(404,'Arquivo não encontrado.')
        try: content=security.open_sealed(DB,r['file_data'],security.attachment_context('documents' if kind=='document' else 'requests',u['tenant'],id))
        except (ValueError,InvalidTag):
            security_event(c,u,'Falha de integridade de anexo');return Response('Arquivo indisponível: falha de integridade.',status_code=409)
        audit(c,u,'Download',f'{kind}:{id}');return Response(content,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="documento.pdf"'})

@app.post('/action/{action}')
async def actions(action:str,request:Request):
    f=await request.form(); dest='dashboard'; msg='Alteração registrada.'
    with db() as c:
        u=user(c,request); check_csrf(u,f); t=u['tenant']; role=u['role']; c.execute('BEGIN IMMEDIATE')
        if action=='logout':
            c.execute('DELETE FROM sessions WHERE token=?',(digest(request.cookies['integra_session']),));audit(c,u,'Logout','sessão'); r=RedirectResponse('/',303);r.delete_cookie('integra_session');return r
        if action=='privacy_request':
            if role!='worker':raise HTTPException(403,'Acesso não autorizado.')
            kind=txt(f,'kind');message=txt(f,'message',1000,False)
            if kind not in PRIVACY_KINDS:raise HTTPException(400,'Tipo inválido.')
            i=execute(c,'INSERT INTO privacy_requests(tenant,worker,kind,message,created,updated) VALUES(?,?,?,?,?,?)',(t,u['worker'],kind,message,now(),now()))
            audit(c,u,'Solicitação de privacidade',i,after={'status':'Aberta'});tell_sst(c,t,f'Nova solicitação de privacidade #{i}.');dest='privacy'
        elif action=='privacy_status':
            if role!='sst':raise HTTPException(403,'Acesso não autorizado.')
            r=one(c,'SELECT * FROM privacy_requests WHERE tenant=? AND id=?',(t,num(f,'id')))
            if not r:raise HTTPException(404,'Solicitação não encontrada.')
            st=txt(f,'status');response=txt(f,'response',1000,False)
            if st not in {'Aberta':('Em análise','Respondida'),'Em análise':('Respondida',),'Respondida':()}[r['status']] or (st=='Respondida' and not response):raise HTTPException(400,'Status ou resposta inválida.')
            c.execute('UPDATE privacy_requests SET status=?,response=?,updated=? WHERE id=?',(st,response,now(),r['id']));audit(c,u,'Privacidade: '+st,r['id'],{'status':r['status']},{'status':st});tell_worker(c,t,r['worker'],f'Solicitação de privacidade #{r["id"]}: {st}.');dest='privacy'
        elif action=='read_notices':
            if role=='portaria':raise HTTPException(403,'Acesso não autorizado.')
            c.execute('UPDATE notifications SET seen=1 WHERE tenant=? AND user_id=?',(t,u['id']));dest='notifications'
        elif action=='verify':
            if role not in ('sst','portaria'):raise HTTPException(403,'Acesso não autorizado.')
            i,_=record_check(c,u,num(f,'worker'),num(f,'activity'));return RedirectResponse(f'/check/{i}',303)
        elif action in ('request','cancel_request','resubmit'):
            if role not in ('sst','worker'):raise HTTPException(403,'Acesso não autorizado.')
            dest='requests'
            if action=='request':
                w=scoped(c,'workers',u['worker'] if role=='worker' else num(f,'worker'),t);ty=scoped(c,'types',num(f,'type'),t);kind=txt(f,'kind');notes=txt(f,'notes',1000,False)
                if not w['active'] or ty['scope']!='worker' or kind not in ('Exame ocupacional','Treinamento','Renovação','Regularização'):raise HTTPException(400,'Solicitação inválida.')
                if kind=='Exame ocupacional' and ty['category']!='Saúde ocupacional':raise HTTPException(400,'Selecione um requisito de saúde ocupacional.')
                if kind=='Treinamento' and ty['category']!='Treinamento':raise HTTPException(400,'Selecione um treinamento.')
                if one(c,"SELECT id FROM requests WHERE tenant=? AND worker=? AND type=? AND kind=? AND status NOT IN ('Concluída','Rejeitada','Cancelada')",(t,w['id'],ty['id'],kind)):raise HTTPException(409,'Já existe uma solicitação aberta desse tipo.')
                fn,blob=await file_from(f);i=execute(c,'INSERT INTO requests(tenant,worker,type,kind,status,created,notes,file_name,file_data) VALUES(?,?,?,?,?,?,?,?,?)',(t,w['id'],ty['id'],kind,'Solicitada',now(),notes,fn,None));store_attachment(c,'requests',t,i,blob);audit(c,u,'Solicitação criada',i,after={'status':'Solicitada'});tell_sst(c,t,f'Nova solicitação #{i} — {kind}.');tell_worker(c,t,w['id'],f'Solicitação #{i} registrada.');msg='Solicitação registrada com sucesso.'
            else:
                if role!='worker':raise HTTPException(403,'Acesso não autorizado.')
                r=scoped(c,'requests',num(f,'id'),t)
                if r['worker']!=u['worker']:raise HTTPException(404,'Solicitação não encontrada.')
                if action=='cancel_request':
                    if r['status'] not in ('Solicitada','Em análise','Correção solicitada'):raise HTTPException(409,'Não é possível cancelar neste status.')
                    c.execute("UPDATE requests SET status='Cancelada' WHERE id=?",(r['id'],));s='Cancelada'
                else:
                    if r['status']!='Correção solicitada':raise HTTPException(409,'A solicitação não aguarda correção.')
                    fn,blob=await file_from(f);notes=txt(f,'notes',1000,False)
                    c.execute("UPDATE requests SET status='Em análise',notes=?,file_name=COALESCE(?,file_name),file_data=COALESCE(?,file_data) WHERE id=?",(notes,fn,None,r['id']));store_attachment(c,'requests',t,r['id'],blob);s='Em análise'
                audit(c,u,'Solicitação: '+s,r['id'],{'status':r['status']},{'status':s});tell_sst(c,t,f'Solicitação #{r["id"]}: {s}.')
        else:
            if role!='sst':raise HTTPException(403,'Acesso não autorizado.')
            if action=='request_status':
                r=scoped(c,'requests',num(f,'id'),t);s=txt(f,'status');response=txt(f,'response',1000,False)
                if s not in TRANS[r['status']] or s=='Agendada':raise HTTPException(409,'Transição de status não permitida.')
                if s in ('Rejeitada','Correção solicitada') and not response:raise HTTPException(400,'Informe o motivo.')
                c.execute('UPDATE requests SET status=?,response=? WHERE id=?',(s,response,r['id']))
                if s in ('Cancelada','Concluída'):c.execute('UPDATE schedules SET status=? WHERE request=? AND tenant=?',('Cancelado' if s=='Cancelada' else 'Concluído',r['id'],t))
                audit(c,u,'Solicitação: '+s,r['id'],{'status':r['status']},{'status':s});tell_worker(c,t,r['worker'],f'Solicitação #{r["id"]}: {s}.');dest='requests'
            elif action=='schedule':
                r=scoped(c,'requests',num(f,'id'),t)
                if r['status'] not in ('Aprovada','Agendada'):raise HTTPException(409,'A solicitação deve ser aprovada antes de agendar.')
                dt=txt(f,'date');location=txt(f,'location');responsible=txt(f,'responsible')
                try: dt=datetime.fromisoformat(dt);assert dt.tzinfo is None and dt>=datetime.now(TZ).replace(tzinfo=None)
                except (ValueError,AssertionError):raise HTTPException(400,'Informe uma data e horário futuros.')
                c.execute("INSERT INTO schedules(tenant,request,date,location,responsible,status) VALUES(?,?,?,?,?,'Agendado') ON CONFLICT(request) DO UPDATE SET date=excluded.date,location=excluded.location,responsible=excluded.responsible,status='Agendado'",(t,r['id'],dt.isoformat(timespec='minutes'),location,responsible));c.execute("UPDATE requests SET status='Agendada' WHERE id=?",(r['id'],));audit(c,u,'Agendamento',r['id'],{'status':r['status']},{'status':'Agendada'});tell_worker(c,t,r['worker'],f'Solicitação #{r["id"]} agendada ou atualizada. Consulte a agenda.');dest='requests'
            elif action=='document':
                scope=txt(f,'scope');ty=scoped(c,'types',num(f,'type'),t)
                if scope!=ty['scope']:raise HTTPException(400,'Tipo incompatível.')
                subject=scoped(c,'workers' if scope=='worker' else 'activities',num(f,scope),t);wid=subject['id'] if scope=='worker' else None;aid=subject['id'] if scope=='activity' else None
                issued=day(txt(f,'issued')); expires=txt(f,'expires',30,False);ref=txt(f,'reference');v=txt(f,'valid_aso')
                if issued>today() or (ty['requires_expiry'] and not expires) or (expires and day(expires)<issued) or v not in ('0','1'):raise HTTPException(400,'Datas ou resultado inválidos.')
                fn,blob=await file_from(f);col='worker' if wid else 'activity';c.execute(f'UPDATE documents SET validated=0 WHERE tenant=? AND {col}=? AND type=? AND validated=1',(t,subject['id'],ty['id']))
                i=execute(c,'INSERT INTO documents(tenant,worker,activity,type,reference,issued,expires,validated,valid_aso,file_name,file_data,created,reviewer) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(t,wid,aid,ty['id'],ref,issued.isoformat(),expires or None,1,int(v),fn,None,now(),u['id']));store_attachment(c,'documents',t,i,blob);audit(c,u,'Documento registrado/validado',i,after={'validado':True,'atende':v=='1','emissao':issued.isoformat(),'validade':expires or None})
                if wid:tell_worker(c,t,wid,f'Documento {ty["name"]} atualizado pelo SST.')
                dest='documents'
            elif action in ('company','unit','type','activity','requirement','remove_requirement'):
                dest='settings'
                if action=='company':i=execute(c,'INSERT INTO companies(tenant,name,cnpj) VALUES(?,?,?)',(t,txt(f,'name'),txt(f,'cnpj',30,False)))
                elif action=='unit':i=execute(c,'INSERT INTO units(tenant,name) VALUES(?,?)',(t,txt(f,'name')))
                elif action=='type':
                    scope=txt(f,'scope');cat=txt(f,'category');req=txt(f,'requires_expiry')
                    if scope not in ('worker','activity') or cat not in ('Saúde ocupacional','Treinamento','Certificação','Documento','Autorização') or req not in ('0','1'):raise HTTPException(400,'Tipo inválido.')
                    if cat=='Saúde ocupacional' and (scope!='worker' or req!='1'):raise HTTPException(400,'Saúde ocupacional exige validade e vínculo ao trabalhador.')
                    i=execute(c,'INSERT INTO types(tenant,name,scope,category,requires_expiry) VALUES(?,?,?,?,?)',(t,txt(f,'name'),scope,cat,int(req)))
                elif action=='activity':
                    un=scoped(c,'units',num(f,'unit'),t);i=execute(c,'INSERT INTO activities(tenant,unit,name,area) VALUES(?,?,?,?)',(t,un['id'],txt(f,'name'),txt(f,'area')))
                else:
                    a=scoped(c,'activities',num(f,'activity'),t);ty=scoped(c,'types',num(f,'type'),t);i=f'{a["id"]}:{ty["id"]}'
                    if action=='requirement':c.execute('INSERT INTO requirements VALUES(?,?)',(a['id'],ty['id']))
                    else:c.execute('DELETE FROM requirements WHERE activity=? AND type=?',(a['id'],ty['id']))
                audit(c,u,action,i)
            elif action in ('worker','worker_update'):
                co=scoped(c,'companies',num(f,'company'),t);name=txt(f,'name');reg=txt(f,'registration');job=txt(f,'job');dest='workers'
                if action=='worker':
                    email=txt(f,'email',254).lower();p=txt(f,'password',512)
                    if len(p)<12 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):raise HTTPException(400,'E-mail inválido ou senha com menos de 12 caracteres.')
                    i=execute(c,'INSERT INTO workers(tenant,company,name,registration,job) VALUES(?,?,?,?,?)',(t,co['id'],name,reg,job));execute(c,'INSERT INTO users(tenant,worker,email,name,role,password) VALUES(?,?,?,?,?,?)',(t,i,email,name,'worker',password_hash(p)))
                else:
                    w=scoped(c,'workers',num(f,'id'),t);i=w['id'];active=txt(f,'active')
                    if active not in ('0','1'):raise HTTPException(400,'Status inválido.')
                    c.execute('UPDATE workers SET company=?,name=?,registration=?,job=?,active=? WHERE id=?',(co['id'],name,reg,job,int(active),i));c.execute('UPDATE users SET name=?,active=? WHERE tenant=? AND worker=?',(name,int(active),t,i))
                    if active=='0':c.execute('DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE tenant=? AND worker=?)',(t,i))
                audit(c,u,action,i,{'ativo':w['active'],'empresa':w['company']} if action=='worker_update' else None,{'ativo':int(active),'empresa':co['id']} if action=='worker_update' else {'ativo':1,'empresa':co['id']})
            else:raise HTTPException(404,'Ação não encontrada.')
    from urllib.parse import urlencode
    return RedirectResponse('/app/'+dest+'?'+urlencode({'msg':msg}),303)
@app.exception_handler(sqlite3.IntegrityError)
async def conflict(request,ex): return HTMLResponse(base('<main><h1>Registro duplicado ou incompatível</h1><p>Revise os campos e tente novamente.</p><a href="/app">Voltar ao painel</a></main>'),status_code=409)

# Programmatic endpoint with the same central rules and authorization; cookie + CSRF.
@app.post('/api/checks')
async def api_check(request:Request):
    payload=await request.json()
    if not isinstance(payload,dict):raise HTTPException(400,'Dados inválidos.')
    with db() as c:
        u=user(c,request,('sst','portaria'));check_csrf(u,{'csrf':request.headers.get('X-CSRF-Token','')});c.execute('BEGIN IMMEDIATE');i,r=record_check(c,u,num(payload,'worker'),num(payload,'activity'));return {'id':i,**r}

init()
