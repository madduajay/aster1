"""Configure workspace-local Redis JSON/Search without touching old Redis data.

Run while Aster is stopped, then start Aster normally. The existing Redis
instance remains the source for STM/LTM caches and read-only checkpoint import.
"""
import argparse
import json
import shutil
import sqlite3
import time
from pathlib import Path


def configure(runtime,modules):
    settings_path=runtime/'harness-storage.json'
    old=json.loads(settings_path.read_text()) if settings_path.exists() else {}
    for name in ('rejson.so','redisearch.so'):
        if not (modules/name).is_file():raise RuntimeError('Redis JSON and Search modules are required: '+str(modules/name))
    application=runtime/'application.sqlite'
    if application.exists():
        with sqlite3.connect(f'file:{application}?mode=ro',uri=True) as c:
            if c.execute("SELECT 1 FROM runs WHERE status IN ('running','resuming','cancelling','approval','input') LIMIT 1").fetchone():
                raise RuntimeError('Finish active chat tasks and approvals before configuring checkpoint storage')
    root=runtime/'redis-native';root.mkdir(parents=True,exist_ok=True)
    lines=['bind 127.0.0.1','protected-mode yes','port 56380',
        'loadmodule '+str(modules/'rejson.so'),'loadmodule '+str(modules/'redisearch.so'),
        'appendonly yes','appendfsync always','maxmemory 2gb','maxmemory-policy noeviction',
        'dir '+str(root),'dbfilename dump.rdb','pidfile '+str(root/'redis.pid'),
        'logfile '+str(root/'redis.log'),'daemonize yes']
    (root/'redis.conf').write_text('\n'.join(lines)+'\n')
    target='redis://127.0.0.1:56380/0' # Redis Search supports database zero.
    if old.get('checkpoint_redis_url')==target:return root/'redis.conf'
    legacy=old.get('checkpoint_redis_url',old.get('redis_url',''))
    if not legacy:raise RuntimeError('No existing checkpoint Redis configured; choose storage explicitly')
    shutil.copy2(settings_path,settings_path.with_name('harness-storage.before-native-'+str(time.time_ns())+'.json'))
    settings_path.write_text(json.dumps({**old,'checkpoint_redis_url':target,'legacy_checkpoint_redis_url':legacy},indent=2)+'\n')
    settings_path.chmod(0o600)
    return root/'redis.conf'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--modules',type=Path,required=True)
    args=parser.parse_args()
    print(configure(args.runtime.resolve(),args.modules.resolve()))
