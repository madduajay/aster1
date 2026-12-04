"""One real-model discovery request in an isolated database, with no browser or inventory."""
import asyncio
import json
import tempfile
import time
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from personal_agent import config
from personal_agent.agent import Engine
from personal_agent.db import Database
from personal_agent.memory import Memory
from personal_agent.service import Service
from personal_agent.travel_planning import TravelPlans,DraftUpdate
from validation.navigation_acceptance import NoSummaryCalls


class NoBrowser:
    async def close_user(self,user):pass


async def main(itinerary=False):
    key=config.keychain_key()
    production=config.RUNTIME
    try:
        with tempfile.TemporaryDirectory(prefix='aster-travel-discovery-') as directory:
            config.RUNTIME=Path(directory)
            db=Database();db.seed()
            user=db.one("SELECT id FROM users WHERE username='user01'")['id']
            session=db.new_session(user)
            engine=Engine(db,NoBrowser(),InMemorySaver(),key)
            service=Service(db,engine);service.memory=Memory(db,NoSummaryCalls())
            calls=[]
            if itinerary:
                from datetime import date
                from personal_agent.clock import clock_context
                season=db.message(user,session,'user','in January')
                db.message(user,session,'assistant','Dubai is a candidate for January warmth.')
                chosen=db.message(user,session,'user','ok Dubai then')
                db.message(user,session,'assistant','I can help with flights, a 4-star hotel, or a full Dubai itinerary.')
                plans=TravelPlans(db);plans.activate(user,session,season)
                plans.update(user,session,chosen,DraftUpdate(confirmed=[
                    {'field':'season','value':'January','source_message_id':season,'evidence':'January'},
                    {'field':'destination','value':'Dubai','source_message_id':chosen,'evidence':'Dubai'}]),[],date.fromisoformat(clock_context()['date']))
                async def fixture_check(owner,run,queries,role,*args,**kwargs):
                    task=service.availability.envelope(owner,run,queries,role)
                    calls.extend(q.model_dump() for q in task.queries)
                    # Test the planning handoff, not real provider inventory.
                    result={'results':[{'domain':'hotels','criteria':{'destination':'Dubai','guests':2,'rooms':1,'check_in':task.queries[0].criteria.get('check_in',''),'check_out':task.queries[0].criteria.get('check_out','')},
                        'status':'completed','available':False,'options':[]},
                        {'domain':'flights','criteria':{'destination':'Dubai'},'status':'needs_input','missing_fields':['origin']} ]}
                    db.event(run,'availability_result',result)
                    return result
                service.availability.delegate=fixture_check
            started=time.monotonic()
            try:
                run=(await service.submit(user,session,'full Dubai itinerary.' if itinerary else 'I need to travel to a place that is warm with blue skies'))['run_id']
                await asyncio.wait_for(service.tasks[run],180)
                draft=TravelPlans(db).load(user,session) or {}
                answer=db.one("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(session,))['content']
                checks={
                    'completed':db.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed',
                    'skill_activated':bool(db.one("SELECT id FROM events WHERE run_id=? AND kind='travel_discovery_skill'",(run,))),
                    'sourced_candidates':bool(draft.get('destinations')),
                    'no_inventory':not db.one("SELECT id FROM events WHERE run_id=? AND kind='availability_pending'",(run,)),
                    'no_default_header':'Planning defaults' not in answer,
                    'researched':bool(db.one("SELECT id FROM events WHERE run_id=? AND kind='research_evidence'",(run,))),
                }
                if itinerary:
                    checks={'completed':checks['completed'],
                        'dates_saved':bool(draft.get('assumptions',{}).get('departure_date')),
                        'travel_called':any(q['domain']=='hotels' for q in calls),
                        'left_discovery':not db.one("SELECT id FROM events WHERE run_id=? AND kind='travel_discovery_skill'",(run,)),
                        'no_source_errors':not db.one("SELECT id FROM events WHERE run_id=? AND kind='travel_draft_error'",(run,))}
                print(json.dumps({'checks':checks,'seconds':round(time.monotonic()-started,1),'provider_calls_are_fixtures':itinerary,'queries':calls,'answer':answer},ensure_ascii=False))
                if not all(checks.values()):raise AssertionError('Discovery acceptance failed')
            finally:
                await service.close()
                await engine.client.close()
    finally:config.RUNTIME=production


if __name__=='__main__':
    import sys
    asyncio.run(main(itinerary='--itinerary-handoff' in sys.argv))
