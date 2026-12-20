"""All-local tool broker. No external provider or web-search fallback."""
import asyncio
from pathlib import Path

from .capabilities import CAPABILITIES,check_parameters
from .local_catalog import LocalCatalog


class LocalTools:
    def __init__(self,runtime,*,catalog=None):
        self.catalog=catalog or LocalCatalog(Path(runtime)/'dining-travel-catalog.sqlite')
        from .security import Security
        self.security=Security(runtime)

    def capabilities(self):return [{**vars(c),'configured':True,'data_mode':'local_demo'} for c in CAPABILITIES.values()]

    async def call(self,tool,parameters,user,approval=None):
        if tool not in CAPABILITIES:raise ValueError('Unknown tool')
        if not user:return {'status':'denied','records':[]}
        capability=CAPABILITIES[tool];missing=check_parameters(capability,parameters)
        if missing:return self.catalog.result(tool,status='needs_input',missing_fields=missing)
        if capability.mutation:
            if not self.security.verify_action(approval,user,tool,parameters):
                return self.catalog.result(tool,status='approval_required',message='This operation requires explicit approval through the transaction workflow. No booking or watch was created.')
            return await asyncio.to_thread(self.catalog.mutate,tool,parameters,user,approval['action_id'])
        return await asyncio.to_thread(self.catalog.call,tool,parameters,user)
