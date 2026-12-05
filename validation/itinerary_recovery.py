"""Real planner/search retry acceptance with isolated fixture inventory; no bookings."""
import asyncio
import json
import secrets
import tempfile
import time
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from availability.company import Stock
from availability.contracts import leaves
from availability.security import Security
from personal_agent import config
from personal_agent.agent import Engine
from personal_agent.db import Database
from personal_agent.service import Service


class NoBrowser:
    async def close_user(self,user):pass


async def main():
    original=config.RUNTIME;key=config.keychain_key()
    report_path=original/'itinerary-recovery-acceptance.json'
    with tempfile.TemporaryDirectory(prefix='aster-itinerary-retry-') as directory:
        config.RUNTIME=Path(directory);db=Database();user=secrets.token_hex(16)
        db.execute('INSERT INTO users(id,username,password,must_change) VALUES(?,?,?,0)',(user,'synthetic-retry','unused'))
        sid=db.new_session(user)
        day=datetime.now(ZoneInfo(config.TIMEZONE)).date()+timedelta(days=14)
        start=day.isoformat();end=(day+timedelta(days=6)).isoformat()
        source=db.message(user,sid,'user',f'Plan a full day-by-day Dubai itinerary from Los Angeles, {start} to {end}, for 2 people, business class, four-star hotels and dining.')
        db.message(user,sid,'assistant','I can build your Dubai trip with flights, hotels and day-by-day activities.')
        db.message(user,sid,'user','yes pls')
        db.message(user,sid,'assistant','I couldn’t complete this request. Your conversation is saved. Please try again.')
        previous='failed-synthetic-trip'
        db.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'failed',?)",(previous,user,sid,time.time()))
        db.event(previous,'trip_requested',{'source_message':source,'criteria':{'start':start,'end':end,'location':'Dubai','party_size':2}})
        engine=None;service=None
        try:
            async with AsyncSqliteSaver.from_conn_string(str(config.RUNTIME/'planner.sqlite')) as saver:
                engine=Engine(db,NoBrowser(),saver,key);service=Service(db,engine)
                async def no_browser(*args,**kwargs):raise AssertionError('No browser actions in retry acceptance')
                engine.browser_tasks.delegate=no_browser
                calls=[]
                async def fixture_delegate(owner,run,queries,role,*args,**kwargs):
                    task=service.availability.envelope(owner,run,queries,role)
                    results=[]
                    for i,q in enumerate(task.queries):
                        criteria=dict(q.criteria)
                        if q.domain=='hotels':criteria.setdefault('hotel','Fixture Dubai Hotel')
                        if q.domain=='flights':criteria.setdefault('carrier','Emirates')
                        if q.domain=='dining':criteria['venue']='Fixture '+criteria['date']+' '+criteria.get('meal','dinner')
                        result=Stock(config.RUNTIME/(q.domain+'.sqlite'),q.domain,Security(config.RUNTIME)).search(q.query_id or 'fixture-'+str(i),criteria)
                        result['sources']=[{'url':'https://example.com/'+q.domain,'title':'Isolated inventory fixture'}]
                        results.append(result)
                    calls.append({'role':role,'domains':[q.domain for q in task.queries]})
                    response={'results':results};db.event(run,'availability_result',response)
                    return response
                engine.availability.delegate=fixture_delegate
                rid=(await service.submit(user,sid,'ok try again'))['run_id']
                await asyncio.wait_for(service.tasks[rid],240)
                row=db.one("SELECT payload FROM events WHERE run_id=? AND kind='trip_plan' ORDER BY id DESC LIMIT 1",(rid,))
                plan=json.loads(row['payload']) if row else {}
                checks={'completed':db.one('SELECT status FROM runs WHERE id=?',(rid,))['status']=='completed',
                    'all_seven_days':len(plan.get('days',[]))==7,
                    'skill_activated':bool(db.one("SELECT id FROM events WHERE run_id=? AND kind='itinerary_recovery_skill'",(rid,))),
                    'no_planner_limit':not db.one("SELECT id FROM events WHERE run_id=? AND kind='planner_limit'",(rid,))}
                report={'checks':checks,'fixture_inventory':True,'delegations':calls,
                    'usage':db.one('SELECT * FROM run_usage WHERE run_id=?',(rid,)),
                    'events':[{'kind':e['kind'],'payload':json.loads(e['payload'])} for e in db.rows("SELECT kind,payload FROM events WHERE run_id=? AND kind IN ('trip_gap','planner_limit','trip_progress_repair','research_failure','travel_draft_error') ORDER BY id",(rid,))],
                    'reply':db.one("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(sid,))['content']}
                report_path.write_text(json.dumps(report,indent=2));print(json.dumps({'checks':checks,'usage':report['usage'],'report':str(report_path)}))
                if not all(checks.values()):raise AssertionError('Itinerary recovery acceptance failed')
        finally:
            if service:await service.close()
            if engine:await engine.client.close()
            config.RUNTIME=original


if __name__=='__main__':asyncio.run(main())
