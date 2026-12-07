"""Authenticated encrypted SQLite backup; restore only to a new path."""
import argparse, os, sqlite3, tempfile, hashlib
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import security

CONTEXT='integra:sqlite-backup:v1'
def backup(db_path, destination):
    db_path=Path(db_path); destination=Path(destination)
    if not db_path.is_file():raise FileNotFoundError(db_path)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        snap=Path(tmp)/'snapshot.sqlite3'
        with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(snap)) as target:
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Backup inválido.')
        payload=security.seal(db_path,snap.read_bytes(),CONTEXT)
    fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'wb') as f:f.write(payload)
    return destination

def restore(db_path, source, destination):
    destination=Path(destination); key_destination=destination.with_suffix('.key')
    if any(p.exists() for p in (destination,key_destination,Path(str(destination)+'-wal'),Path(str(destination)+'-shm'))):raise FileExistsError('Destino precisa ser novo e vazio.')
    payload=security.open_sealed(db_path,Path(source).read_bytes(),CONTEXT)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        snap=Path(tmp)/'restore.sqlite3';snap.write_bytes(payload)
        with closing(sqlite3.connect(snap)) as c:
            if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchone() is not None:raise RuntimeError('Banco restaurado inválido.')
            # Invalidate all sessions; never restore previously active sessions.
            c.execute('DELETE FROM sessions');c.commit();c.execute('PRAGMA journal_mode=DELETE')
        fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'wb') as f:f.write(snap.read_bytes())
        try:
            fd=os.open(key_destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'wb') as f:f.write(security.key(db_path))
        except BaseException:
            destination.unlink(missing_ok=True);raise
    return destination

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',default=os.getenv('INTEGRA_DB',str(Path(__file__).parent/'data/integra.sqlite3')));p.add_argument('--directory',default='data/backups');p.add_argument('--restore');p.add_argument('--destination');a=p.parse_args()
    if a.restore:
        if not a.destination:p.error('Informe --destination com um caminho novo.')
        print(restore(a.db,a.restore,a.destination))
    else:
        if a.destination:p.error('--destination exige --restore.')
        print(backup(a.db,Path(a.directory)/('integra-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3.enc')))
if __name__=='__main__':main()
