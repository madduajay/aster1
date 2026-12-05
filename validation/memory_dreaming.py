"""Real D1/D2 models and embeddings in an isolated SQLite workspace; no external actions."""
import asyncio
import json
import tempfile
from pathlib import Path

from langchain_openai import ChatOpenAI
from openai import AsyncOpenAI

from personal_agent import config
from personal_agent.db import Database
from personal_agent.dreaming_agents import DreamingAgent
from personal_agent.layered_memory import MemoryStore


async def main():
    key=config.keychain_key();original=config.RUNTIME
    client=AsyncOpenAI(api_key=key,max_retries=1,timeout=30)
    model=ChatOpenAI(model=config.MODEL,api_key=key,max_retries=1,timeout=40,reasoning_effort='low',use_responses_api=True,store=False)
    factory=None
    try:
        with tempfile.TemporaryDirectory(prefix='aster-memory-agents-') as directory:
            config.RUNTIME=Path(directory);db=Database();db.seed()
            user=db.one("SELECT id FROM users WHERE username='user01'")['id']
            for text in ('I prefer Marriott hotels.','I prefer hotels with executive lounges.'):
                session=db.new_session(user);db.message(user,session,'user',text)
            agent=DreamingAgent(db,model,client)
            import personal_agent.dreaming_agents as dreaming
            factory=dreaming.create_deep_agent;traces=[]
            def traced_factory(**kwargs):
                graph=factory(**kwargs);invoke=graph.ainvoke
                async def traced_invoke(*args,**options):
                    result=await invoke(*args,**options)
                    traces.extend({'type':getattr(m,'type',''),'content':getattr(m,'text','')[:3000],
                        'calls':getattr(m,'tool_calls',[])} for m in result.get('messages',[]) if getattr(m,'type','') in {'tool','ai'})
                    return result
                graph.ainvoke=traced_invoke
                return graph
            dreaming.create_deep_agent=traced_factory
            d1=await agent.run(user,'D1','live-d1')
            d2=await agent.run(user,'D2','live-d2')
            store=MemoryStore(db);snapshot=store.inspect(user)
            checks={'D1_completed':d1['status']=='completed','D2_completed':d2['status']=='completed',
                'L1_notes':snapshot['counts']['l1']>=2,'L2_graph':snapshot['counts']['l2_edges']>=1,
                'L3_profile':bool(store.retrieve(user)['profile']),
                'L1_embeddings':db.one('SELECT COUNT(*) n FROM memory_l1_embeddings')['n']>=2,
                'user_isolation':not store.retrieve(db.one("SELECT id FROM users WHERE username='user02'")['id'])['notes']}
            print(json.dumps({'checks':checks,'memory':snapshot,'retrieved':store.retrieve(user,'hotel preferences'),'episodes':store.episodes(user),'diagnostics':traces,'proposals':db.rows('SELECT kind,status,reason FROM memory_dream_proposals')},ensure_ascii=False))
            if not all(checks.values()):raise AssertionError('Memory agent acceptance failed')
    finally:
        if factory is not None:dreaming.create_deep_agent=factory
        config.RUNTIME=original;await client.close()


if __name__=='__main__':asyncio.run(main())
