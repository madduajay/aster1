"""Scoped internal memory tools for independent Dining/Travel agent processes."""
import ssl
from pathlib import Path
import httpx
from . import config
from availability.security import Security


class SharedMemoryClient:
    def __init__(self,runtime,role):
        self.runtime=Path(runtime);self.role=role;self.security=Security(runtime)

    async def call(self,operation,user,body):
        cert=self.runtime/'tls'/'server.pem'
        if not cert.exists():raise ConnectionError('Main memory service TLS is unavailable')
        headers={**self.security.headers(user),'X-Aster-Agent':self.role}
        async with httpx.AsyncClient(verify=ssl.create_default_context(cafile=str(cert)),trust_env=False,timeout=4) as client:
            response=await client.post(config.ORIGIN+'/api/internal/memory/'+operation,headers=headers,json=body)
            response.raise_for_status();return response.json()
