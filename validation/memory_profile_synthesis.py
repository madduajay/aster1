"""Real-model acceptance of L3 cross-chat synthesis using isolated synthetic evidence."""
import asyncio
import json
import tempfile
from pathlib import Path

from langchain_openai import ChatOpenAI
from personal_agent import config
from personal_agent.db import Database
from personal_agent.dreaming_agents import DreamingAgent
from personal_agent.layered_memory import MemoryStore


async def main():
    original=config.RUNTIME
    key=config.keychain_key()
    model=ChatOpenAI(model=config.MODEL,api_key=key,base_url='https://api.openai.com/v1',max_retries=1,
        timeout=45,reasoning_effort='low',use_responses_api=True,store=False)
    del key
    try:
        with tempfile.TemporaryDirectory(prefix='aster-l3-synthesis-') as directory:
            config.RUNTIME=Path(directory);db=Database();db.seed()
            user=db.one("SELECT id FROM users WHERE username='user01'")['id'];store=MemoryStore(db);sources=[]
            for city in ('Tokyo','Rome','Paris'):
                sid=db.new_session(user);text='Plan a trip to '+city
                sources.append((db.message(user,sid,'user',text),text))
            store.snapshot(user,'D1','synthetic-notes');ids=[]
            for mid,text in sources:
                ids.append(store.save_note(user,'synthetic-notes',{'text':text,'source_message':mid,'evidence':text,
                    'kind':'plan','memory_key':'plan.travel','confidence':.98,'subject':'user','sensitivity':'ordinary'}))
            await DreamingAgent(db,model).run(user,'D2','synthesize-understanding')
            insights=db.rows('SELECT kind,text,note_ids,confidence FROM memory_l3_insights WHERE user_id=?',(user,))
            checks={'observed_pattern':any(i['kind']=='observed_pattern' for i in insights),
                'no_durable_fact_promotion':not store.durable_notes(user),
                'label_and_confidence':all(i['text'].startswith('Observed: ') and i['confidence']<=.9 for i in insights),
                'independent_sources':all(len(set(json.loads(i['note_ids'])))>=3 for i in insights),
                'cross_user_isolation':not store.retrieve(db.one("SELECT id FROM users WHERE username='user02'")['id'])['profile']}
            print(json.dumps({'checks':checks,'synthetic_insights':insights}))
            assert all(checks.values()),checks
    finally:config.RUNTIME=original


if __name__=='__main__':asyncio.run(main())
