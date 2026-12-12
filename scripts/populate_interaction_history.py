"""Owner operation: dated history, source-validated projections and actual D2."""
import argparse,asyncio,json,sqlite3,time
from pathlib import Path
from temporalio.client import Client
from personal_agent import config
from personal_agent.db import Database
from personal_agent.memory_client import MemoryGateway,MEMORY_ORIGIN

async def run(as_of):
    report_path=config.RUNTIME/'interaction-history-report.json';report={'as_of':as_of,'started':time.time(),'users':[],'external_actions':0}
    def save():report_path.write_text(json.dumps(report,indent=2));report_path.chmod(0o600)
    client=await Client.connect(config.TEMPORAL_ADDRESS,namespace=config.TEMPORAL_NAMESPACE)
    handle=client.get_schedule_handle('aster-memory-dreaming-v1');state=await handle.describe();paused=False
    gateway=MemoryGateway(url=MEMORY_ORIGIN);save()
    try:
        if not state.schedule.state.paused:await handle.pause(note='Owner requested dining/travel history population');paused=True
        for _ in range(60):
            if not gateway.call('running_dreams'):break
            await asyncio.sleep(1)
        assert not gateway.call('running_dreams'),'Existing learning is still running; import deferred'
        backup=config.RUNTIME/f'before-interaction-history-{int(time.time())}.sqlite'
        with sqlite3.connect(config.RUNTIME/'application.sqlite') as c,sqlite3.connect(backup) as target:c.backup(target)
        backup.chmod(0o600);report['backup']=backup.name;save()
        db=Database();users=db.rows('SELECT id,username FROM users ORDER BY username')
        assert {u['username'] for u in users}=={f'user{i:02}' for i in range(1,26)}
        for user in users:
            uid=user['id'];entry={'username':user['username'],'user_id':uid,'status':'importing'};report['users'].append(entry);save()
            entry['seed']=await asyncio.to_thread(gateway.call,'interaction_history',uid,'seed',as_of=as_of)
            entry['projection']=await asyncio.to_thread(gateway.call,'interaction_history',uid,'project')
            entry['status']='projected';save();print(json.dumps({'user':user['username'],**entry['projection']}),flush=True)
        slots=asyncio.Semaphore(2)
        async def learn(entry):
            async with slots:
                uid=entry['user_id'];entry['status']='learning';save()
                try:
                    entry['embeddings']=await gateway.acall('interaction_history',uid,'embed');save()
                    job='history-profile-v1:'+uid+':'+str(db.one('SELECT memory_version FROM users WHERE id=?',(uid,))['memory_version'])
                    entry['D2']=await gateway.acall('dream',uid,'D2',job,note_ids=[])
                    profile=db.one('SELECT summary FROM memory_l3 WHERE user_id=?',(uid,))
                    entry['profile_characters']=len(profile['summary']) if profile else 0
                    entry['domains']=[r['domain'] for r in db.rows("SELECT DISTINCT domain FROM memory_l3_summaries WHERE user_id=? AND summary_type='profile' AND status='active'",(uid,))]
                    cited={nid for row in db.rows('SELECT note_ids FROM memory_l3_insights WHERE user_id=?',(uid,)) for nid in json.loads(row['note_ids'])}
                    entry['missing_core_preferences']=[n['memory_key'] for n in db.rows("SELECT id,memory_key FROM memory_l1 WHERE user_id=? AND status='active' AND memory_key IN ('preference.dining.cuisine','preference.travel.hotels')",(uid,)) if n['id'] not in cited]
                    entry['status']='completed' if profile and {'dining','travel'}<=set(entry['domains']) and not entry['missing_core_preferences'] else 'needs_profile_review'
                except Exception as exc:entry.update(status='failed',error=type(exc).__name__)
                save();print(json.dumps({'user':entry['username'],'status':entry['status'],'profile_characters':entry.get('profile_characters'),'domains':entry.get('domains'),'error':entry.get('error')}),flush=True)
        await asyncio.gather(*(learn(entry) for entry in report['users']))
        report['completed']=time.time();report['success']=all(e['status']=='completed' for e in report['users']);save()
        print(json.dumps({'success':report['success'],'users':len(report['users']),'report':str(report_path)}),flush=True)
        if not report['success']:raise RuntimeError('Some users require learning review; see the recorded results')
    finally:
        if paused:await handle.unpause(note='Owner history population finished; schedule restored')
        report['schedule_restored']=True;save()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--as-of',required=True);args=parser.parse_args();asyncio.run(run(args.as_of))
