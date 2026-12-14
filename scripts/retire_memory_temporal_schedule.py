"""One-time reversible retirement of the legacy memory schedule only."""
import asyncio
from temporalio.client import Client
from temporalio.service import RPCError,RPCStatusCode
from personal_agent import config


async def main():
    client=await Client.connect(config.TEMPORAL_ADDRESS,namespace=config.TEMPORAL_NAMESPACE)
    try:
        await client.get_schedule_handle('aster-memory-dreaming-v1').pause(
            note='Learning moved to per-user local/GKE DAG scheduling; main/subagent Temporal tasks are unchanged.')
        print('Paused the legacy memory schedule. Main/subagent workflows are unchanged.')
    except RPCError as exc:
        if exc.status!=RPCStatusCode.NOT_FOUND:raise
        print('No legacy memory schedule exists.')


if __name__=='__main__':asyncio.run(main())
