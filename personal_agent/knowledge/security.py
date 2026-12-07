"""Separate per-role service credentials; no user-facing login or arbitrary SQL RPC."""
import hmac
import json
import os
import secrets
import tempfile
from pathlib import Path


class MemorySecurity:
    roles=('harness','travel','dining')
    def __init__(self,runtime):
        path=Path(runtime)/'memory-service-secrets.json';path.parent.mkdir(exist_ok=True,parents=True,mode=0o700)
        if not path.exists():
            with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
                temp=f.name;json.dump({r:secrets.token_urlsafe(40) for r in self.roles},f);f.flush();os.fsync(f.fileno())
            try:
                try:os.link(temp,path)
                except FileExistsError:pass
            finally:os.unlink(temp)
        self.keys=json.loads(path.read_text())

    def headers(self,user='',role='harness'):
        return {'Authorization':'Bearer '+self.keys[role],'X-Aster-User':user}

    def role(self,headers):
        supplied=headers.get('authorization','')
        return next((r for r in self.roles if hmac.compare_digest(supplied,'Bearer '+self.keys[r])),None)
