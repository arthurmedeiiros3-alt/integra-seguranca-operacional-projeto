"""Cryptographic protection and optional malware scanning for local INTEGRA."""
import base64, hashlib, hmac, os, secrets, shutil, struct, subprocess, tempfile, time
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b'INTEGRA-AE1\x00'
def key_path(db):
    return Path(os.environ.get('INTEGRA_KEY_FILE', str(Path(db).with_suffix('.key'))))

def key(db, create=False):
    path=key_path(db)
    if not path.exists() and create:
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'wb') as f:
                f.write(secrets.token_bytes(32)); f.flush(); os.fsync(f.fileno())
        except FileExistsError: pass
    result=path.read_bytes()
    if len(result)!=32: raise RuntimeError('Chave INTEGRA inválida. Não substitua a chave existente.')
    return result

def seal(db,data,context):
    nonce=secrets.token_bytes(12)
    return MAGIC+nonce+AESGCM(key(db)).encrypt(nonce,bytes(data),context.encode())

def open_sealed(db,data,context):
    if not data.startswith(MAGIC): raise ValueError('Formato criptográfico inválido')
    i=len(MAGIC); return AESGCM(key(db)).decrypt(data[i:i+12],data[i+12:],context.encode())

def attachment_context(table,tenant,id): return f'attachment:{table}:{tenant}:{id}'

def scan_pdf(data):
    """Basic conservative checks plus optional real ClamAV scan (fail closed)."""
    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]: raise ValueError('PDF inválido.')
    # This heuristic is not a parser, sanitizer, or malware detector.
    import re
    decoded=re.sub(rb'#([0-9a-fA-F]{2})',lambda m:bytes([int(m[1],16)]),data)
    if re.search(rb'/(?:JavaScript|JS|Launch|EmbeddedFile|RichMedia|OpenAction|AA|XFA|Encrypt)\b',decoded):
        raise ValueError('PDF com recursos ativos ou criptografados não é aceito.')
    configured=os.environ.get('INTEGRA_CLAMSCAN','')
    if not configured:
        if os.environ.get('INTEGRA_REQUIRE_SCAN')=='1': raise RuntimeError('Antivírus obrigatório não configurado.')
        return
    executable=shutil.which(configured)
    if not executable: raise RuntimeError('Antivírus indisponível.')
    try:
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'upload.pdf'; p.write_bytes(data)
            result=subprocess.run([executable,'--no-summary',str(p)],capture_output=True,timeout=30,check=False)
        if result.returncode==1: raise ValueError('Arquivo rejeitado pelo antivírus.')
        if result.returncode!=0: raise RuntimeError('Falha na verificação do antivírus.')
    except (OSError,subprocess.TimeoutExpired) as ex: raise RuntimeError('Antivírus indisponível.') from ex

def totp(secret,step):
    raw=base64.b32decode(secret+'='*((-len(secret))%8)); d=hmac.new(raw,struct.pack('>Q',step),hashlib.sha1).digest(); offset=d[-1]&15
    return f'{(struct.unpack(">I",d[offset:offset+4])[0]&0x7fffffff)%1000000:06d}'

def check_totp(secret,code,last=-1,at=None):
    if len(code)!=6 or not code.isascii() or not code.isdigit(): return None
    step=int(time.time() if at is None else at)//30
    for i in (step,step-1,step+1):
        if i>last and hmac.compare_digest(totp(secret,i),code): return i
    return None
