"""Use a synthetic lesson only. Never open the course billing or student databases."""
import sqlite3, os, tempfile
from contextlib import closing
from pathlib import Path
def verify(folder,seed):
    stage='folder'
    try:
        if folder.parent!=Path('/mnt/workspace') or folder.is_symlink():return 'no-volume'
        base=folder/'study-v3'
        base.mkdir(mode=0o700,exist_ok=True)
        if base.is_symlink():return 'invalid'
        db=base/'rehearsal-v3.db'
        if db.is_symlink():return 'invalid'
        if not seed and not db.is_file():return 'missing'
        stage='write' if seed else 'read'
        with closing(sqlite3.connect(db,timeout=4)) as con:
            if seed:
                with con:
                    con.execute('create table if not exists example(k text primary key,v text)')
                    con.execute("insert or ignore into example values('course','practice-v3')")
            with tempfile.TemporaryDirectory() as t:
                for name in ['backup','restored']:
                    stage=name
                    target=Path(t)/name
                    with closing(sqlite3.connect(target)) as dst:
                        if name=='backup':con.backup(dst,pages=128)
                        else:
                            with closing(sqlite3.connect(Path(t)/'backup')) as src:src.backup(dst)
                        if dst.execute('pragma integrity_check').fetchone()[0]!='ok' or dst.execute('select * from example').fetchall()!=[('course','practice-v3')]:return 'invalid-copy'
        return 'seeded' if seed else 'restored'
    except Exception as e:return stage+'-'+type(e).__name__+'-'+str(getattr(e,'errno',0))

