"""Exercise workflow selection in isolation; runtime executes in the graph."""
from personal_agent.system1 import Gatekeeper as Planner,render_result


class PlanningFixture:
    def __init__(self,service,caller):self.planner=Planner(service);self.db=service.db;self.caller=caller
    async def run(self,user,session,run,context):
        body=await self.planner.plan(user,session,run,context)
        decision=context['system1_gate']
        if decision['route']!='direct_tool':return body
        result=await self.caller(decision['tool'],decision['parameters'])
        self.db.event(run,'system1_execution',{'tool':decision['tool'],'domain':decision.get('domain'),
            'parameters':decision['parameters'],'result':result,'source_message_id':context['current_user_message']['id'],
            'context_id':context['active_context']['context_id'],'source_message_ids':decision.get('source_message_ids',[]),
            'selected_entity':decision['parameters'].get('venue') or decision['parameters'].get('hotel')})
        return render_result(result)
