"""GKE task entrypoint. Uses the service's authenticated job API, not its DB."""
import argparse
import asyncio
import os
from ..memory_client import MemoryGateway


async def sweep():
    url=os.environ.get('ASTER_MEMORY_SERVICE_URL')
    if not url:raise ValueError('Set ASTER_MEMORY_SERVICE_URL for the GKE worker')
    gateway=MemoryGateway(role='scheduler',url=url)
    jobs=await gateway.acall('learning_due')
    slots=asyncio.Semaphore(4)
    async def run(job):
        async with slots:return await gateway.acall('learning_submit',job['user_id'],job)
    results=await asyncio.gather(*(run(job) for job in jobs),return_exceptions=True)
    if any(isinstance(r,BaseException) for r in results):raise RuntimeError('One or more learning jobs require retry')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--sweep',action='store_true',required=True);parser.parse_args()
    asyncio.run(sweep())
