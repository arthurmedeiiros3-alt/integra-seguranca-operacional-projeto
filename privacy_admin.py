"""Local operator CLI; requires authorized OS/server access, not exposed over HTTP."""
import argparse, base64, getpass, secrets, time
from datetime import timedelta
import app as a
import security

def admin(c,tenant):
    u=a.one(c,"SELECT * FROM users WHERE tenant=? AND role='sst' AND active=1 ORDER BY id LIMIT 1",(tenant,))
    if not u:raise ValueError('Organização sem conta SST ativa.')
    return u

def operator_event(c,tenant,event):
    # Do not falsely attribute CLI actions to an unrelated SST account.
    a.execute(c,'INSERT INTO security_events(tenant,event,created) VALUES(?,?,?)',(tenant,event,a.now()))

def set_retention(c,t,days,enabled):
    if days<1:raise ValueError('Prazo inválido.')
    admin(c,t)
    c.execute('INSERT INTO retention_policies VALUES(?,?,?) ON CONFLICT(tenant) DO UPDATE SET days=excluded.days,enabled=excluded.enabled',(t,days,int(enabled)))
    operator_event(c,t,'Política de anexos alterada por operador local')

def candidates(c,t):
    policy=a.one(c,'SELECT * FROM retention_policies WHERE tenant=?',(t,))
    if not policy or not policy['enabled']:return []
    # Only terminal request attachments with a known terminal transition date.
    # Never delete current ASOs, operational records, audit, or other legal documents automatically.
    cutoff=(a.today()-timedelta(days=policy['days'])).isoformat()
    return a.rows(c,"""SELECT r.id,r.status,MAX(au.created) AS closed FROM requests r
      JOIN audit au ON au.tenant=r.tenant AND au.target=CAST(r.id AS TEXT) AND au.action='Solicitação: '||r.status
      WHERE r.tenant=? AND r.status IN ('Concluída','Rejeitada','Cancelada') AND r.file_data IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM attachment_holds h WHERE h.tenant=r.tenant AND h.kind='requests' AND h.record_id=r.id)
      GROUP BY r.id,r.status HAVING MAX(au.created)<? ORDER BY r.id""",(t,cutoff))

def purge(c,t,apply=False):
    result=candidates(c,t)
    if apply:
        for r in result:
            c.execute('UPDATE requests SET file_data=NULL,file_name=NULL WHERE tenant=? AND id=?',(t,r['id']))
            operator_event(c,t,f'Anexo de solicitação #{r["id"]} removido por operador local conforme política')
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    m=sub.add_parser('mfa-enroll');m.add_argument('--email',required=True)
    m=sub.add_parser('mfa-reset');m.add_argument('--email',required=True)
    m=sub.add_parser('retention');m.add_argument('--tenant',type=int,required=True);m.add_argument('--days',type=int,required=True);m.add_argument('--enable',action='store_true')
    m=sub.add_parser('hold');m.add_argument('--tenant',type=int,required=True);m.add_argument('--request',type=int,required=True);m.add_argument('--release',action='store_true')
    m=sub.add_parser('purge');m.add_argument('--tenant',type=int,required=True);m.add_argument('--apply',action='store_true');m.add_argument('--confirm',default='')
    m=sub.add_parser('portaria-scope');m.add_argument('--email',required=True);m.add_argument('--company',type=int,action='append',default=[]);m.add_argument('--unit',type=int,action='append',default=[])
    m=sub.add_parser('events');m.add_argument('--tenant',type=int,required=True)
    a1=p.parse_args()
    with a.db() as c:
        c.execute('BEGIN IMMEDIATE')
        if a1.command.startswith('mfa-'):
            u=a.one(c,'SELECT * FROM users WHERE email=? AND active=1',(a1.email.lower(),))
            if not u:raise ValueError('Conta não encontrada.')
            if a1.command=='mfa-enroll':
                if a.one(c,'SELECT user_id FROM mfa WHERE user_id=?',(u['id'],)):raise ValueError('MFA existente; use procedimento de recuperação autorizado.')
                secret=base64.b32encode(secrets.token_bytes(20)).decode().rstrip('='); print('Adicione manualmente esta chave ao autenticador (TOTP, SHA-1, 6 dígitos, 30 segundos):');print(secret)
                code=getpass.getpass('Código atual para confirmar: ');step=security.check_totp(secret,code)
                if step is None:raise ValueError('Código incorreto; nada cadastrado.')
                c.execute('INSERT INTO mfa VALUES(?,?,?)',(u['id'],security.seal(a.DB,secret.encode(),f'mfa:{u["id"]}'),step))
            else:
                if input('Recuperação autorizada pelo responsável? Digite RESET: ')!='RESET':raise ValueError('Cancelado.')
                c.execute('DELETE FROM mfa WHERE user_id=?',(u['id'],))
            c.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],));operator_event(c,u['tenant'],f'{a1.command} conta #{u["id"]} por operador local');print('Operação registrada. Sessões revogadas.')
        elif a1.command=='retention':set_retention(c,a1.tenant,a1.days,a1.enable);print('Política registrada; exclusão somente por comando manual.')
        elif a1.command=='hold':
            a.scoped(c,'requests',a1.request,a1.tenant)
            if a1.release:c.execute("DELETE FROM attachment_holds WHERE tenant=? AND kind='requests' AND record_id=?",(a1.tenant,a1.request))
            else:c.execute("INSERT OR IGNORE INTO attachment_holds VALUES(?,'requests',?)",(a1.tenant,a1.request))
            operator_event(c,a1.tenant,f'Retenção protegida alterada para solicitação #{a1.request} por operador local')
        elif a1.command=='purge':
            if a1.apply and a1.confirm!='EXCLUIR-ANEXOS':raise ValueError('Use --confirm EXCLUIR-ANEXOS após revisão e backup.')
            print('Removidos:' if a1.apply else 'Prévia:',[dict(r) for r in purge(c,a1.tenant,a1.apply)])
        elif a1.command=='portaria-scope':
            u=a.one(c,"SELECT * FROM users WHERE email=? AND role='portaria' AND active=1",(a1.email.lower(),))
            if not u:raise ValueError('Conta Portaria não encontrada.')
            for i in a1.company:a.scoped(c,'companies',i,u['tenant'])
            for i in a1.unit:a.scoped(c,'units',i,u['tenant'])
            c.execute('INSERT OR IGNORE INTO portaria_scope VALUES(?,?)',(u['id'],u['tenant']))
            for table,col,values in [('portaria_companies','company',a1.company),('portaria_units','unit',a1.unit)]:
                c.execute(f'DELETE FROM {table} WHERE user_id=?',(u['id'],))
                c.executemany(f'INSERT INTO {table}(user_id,{col}) VALUES(?,?)',[(u['id'],i) for i in set(values)])
            c.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],));operator_event(c,u['tenant'],f'Escopo Portaria conta #{u["id"]} alterado por operador local')
            print('Escopo restrito configurado; lista vazia bloqueia todas as opções daquela dimensão.')
        elif a1.command=='events':
            for r in a.rows(c,'SELECT created,event,actor FROM security_events WHERE tenant=? ORDER BY id DESC LIMIT 200',(a1.tenant,)):print(dict(r))
if __name__=='__main__':main()
