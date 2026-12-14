"""Separate per-role service credentials; no user-facing login or arbitrary SQL RPC."""
import hmac
import json
import os
import secrets
import tempfile
from pathlib import Path


class MemorySecurity:
    roles=('harness','travel','dining','scheduler')
    def __init__(self,runtime):
        token_file=os.environ.get('ASTER_MEMORY_TOKEN_FILE');scoped_role=os.environ.get('ASTER_MEMORY_ROLE')
        if token_file:
            if scoped_role not in self.roles:raise ValueError('Choose a valid memory client role')
            self.keys={scoped_role:Path(token_file).read_text().strip()}
            if not self.keys[scoped_role]:raise ValueError('Empty memory credential')
            return
        path=Path(runtime)/'memory-service-secrets.json';path.parent.mkdir(exist_ok=True,parents=True,mode=0o700)
        if not path.exists():
            with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
                temp=f.name;json.dump({r:secrets.token_urlsafe(40) for r in self.roles},f);f.flush();os.fsync(f.fileno())
            try:
                try:os.link(temp,path)
                except FileExistsError:pass
            finally:os.unlink(temp)
        self.keys=json.loads(path.read_text())
        if any(role not in self.keys for role in self.roles):
            # Preserve existing client credentials when adding a scoped worker.
            for role in self.roles:self.keys.setdefault(role,secrets.token_urlsafe(40))
            with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
                json.dump(self.keys,f);f.flush();os.fsync(f.fileno());temp=f.name
            os.replace(temp,path)

    def headers(self,user='',role='harness'):
        return {'Authorization':'Bearer '+self.keys[role],'X-Aster-User':user}

    def role(self,headers):
        supplied=headers.get('authorization','')
        return next((r for r,key in self.keys.items() if r in self.roles and hmac.compare_digest(supplied,'Bearer '+key)),None)
