"""Harness-owned caches: Redis in enterprise, explicit SQLite local adapter.

No memory-service cache object is accessed here. Redis keys include the owner;
the long-term view is replaced atomically as a complete manifest, never merged
one context at a time across different publication heads.
"""
import asyncio
import json
import os
import time

from .knowledge.context import ContextBuilder
from .knowledge.versions import event_contexts,privacy_guard,MATERIALIZATION_POLICY


def storage_urls():
    from . import config
    path=config.RUNTIME/'harness-storage.json'
    settings=json.loads(path.read_text()) if path.exists() else {}
    short=os.environ.get('ASTER_REDIS_URL',settings.get('redis_url',''))
    return {'short_term':short,'long_term':os.environ.get('ASTER_REDIS_CONTEXT_URL',settings.get('context_redis_url',short)),
        'checkpoints':os.environ.get('ASTER_REDIS_CHECKPOINT_URL',settings.get('checkpoint_redis_url',short))}


def ensure_local_redis():
    """Start only the configured workspace-local server; never provision remote Redis."""
    import shutil
    import subprocess
    from pathlib import Path
    from urllib.parse import urlsplit
    from . import config
    urls=storage_urls()
    if not urls['short_term']:return
    from redis import Redis
    from redis.exceptions import ConnectionError as RedisConnectionError
    client=Redis.from_url(urls['short_term'],socket_connect_timeout=1,socket_timeout=1)
    try:
        try:
            client.ping();return
        except RedisConnectionError:pass
        parsed=urlsplit(urls['short_term']);settings=config.RUNTIME/'redis/redis.conf'
        if parsed.hostname not in {'127.0.0.1','localhost'} or parsed.port!=56379 or not settings.exists():
            raise RuntimeError('Configured Redis is unavailable; no fallback was selected')
        binary=shutil.which('redis-server') or '/opt/homebrew/opt/redis/bin/redis-server'
        if not Path(binary).exists():raise RuntimeError('Install Redis or configure an available Redis service')
        subprocess.run([binary,str(settings)],check=True,capture_output=True)
        for _ in range(30):
            try:client.ping();return
            except RedisConnectionError:time.sleep(.1)
        raise RuntimeError('Local Redis readiness not confirmed')
    finally:client.close()


class HarnessCache:
    def __init__(self,db,redis_client=None):
        self.db=db;self.redis=redis_client
        urls=storage_urls();url=urls['short_term']
        if self.redis is None and url:
            from redis import Redis
            self.redis=Redis.from_url(url,socket_connect_timeout=2,socket_timeout=2)
        self.context_redis=self.redis
        if redis_client is None and urls['long_term'] and urls['long_term']!=url:
            from redis import Redis
            self.context_redis=Redis.from_url(urls['long_term'],socket_connect_timeout=2,socket_timeout=2)
        self.backend='redis' if self.redis is not None else 'sqlite-local'
        with db.connect() as c:
            c.execute('''CREATE TABLE IF NOT EXISTS harness_memory_cache(
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                cache_group TEXT NOT NULL,payload_json TEXT NOT NULL,updated_at REAL NOT NULL,
                PRIMARY KEY(user_id,cache_group))''')

    def key(self,user,group):return 'aster:harness:'+user+':'+group

    def get(self,user,group):
        client=self.context_redis if group=='long_term_context' else self.redis
        if client is not None:
            value=client.get(self.key(user,group))
            return json.loads(value) if value else None
        row=self.db.one('SELECT payload_json FROM harness_memory_cache WHERE user_id=? AND cache_group=?',(user,group))
        return json.loads(row['payload_json']) if row else None

    def put(self,user,group,value):
        body=json.dumps(value,ensure_ascii=False)
        def newer(old):
            return (group=='long_term_context' and old and (
                (old.get('head_version') or 0)>(value.get('head_version') or 0)
                or old.get('guard',{}).get('source_epoch',0)>value.get('guard',{}).get('source_epoch',0)
                or old.get('guard',{}).get('consent',[0])[0]>value.get('guard',{}).get('consent',[0])[0]))
        client=self.context_redis if group=='long_term_context' else self.redis
        if client is not None:
            # Cache retention is independent of next_check_at. No expiry is set
            # on checkpoints. Configured Redis failures never fall back to SQL.
            from redis.exceptions import WatchError
            key=self.key(user,group)
            while True:
                with client.pipeline() as pipe:
                    try:
                        pipe.watch(key);raw=pipe.get(key)
                        if newer(json.loads(raw) if raw else None):return False
                        pipe.multi();pipe.set(key,body,ex=86400);pipe.execute();return True
                    except WatchError:continue
        else:
            with self.db.connect() as c:
                c.execute('BEGIN IMMEDIATE')
                old=c.execute('SELECT payload_json FROM harness_memory_cache WHERE user_id=? AND cache_group=?',(user,group)).fetchone()
                if newer(json.loads(old[0]) if old else None):return False
                c.execute('''INSERT INTO harness_memory_cache VALUES(?,?,?,?) ON CONFLICT(user_id,cache_group)
                    DO UPDATE SET payload_json=excluded.payload_json,updated_at=excluded.updated_at''',(user,group,body,time.time()))
                return True


class HarnessMemory:
    def __init__(self,db,gateway,cache=None,clock=None):
        self.db=db;self.gateway=gateway;self.cache=cache or HarnessCache(db)
        self.clock=clock or time.time;self._locks={};self.builder=ContextBuilder()

    def record_message(self,user,session,message,resolution=None):
        self.db.owned_session(user,session)
        source=self.db.one('SELECT id,role,content,created FROM messages WHERE id=? AND session_id=?',(message,session))
        if not source:raise LookupError('Message not found')
        from .memory import SECRET
        if SECRET.search(source['content']):source['content']='[private detail omitted]'
        return self.cache.put(user,'chat_turn:'+str(message),{'user_id':user,'conversation_id':session,
            'message':source,'resolved_context':resolution})

    async def refresh(self,user,required=(),force=False,preload=False):
        if preload:return await self._refresh(user,required,force,preload=True)
        async with self._locks.setdefault(user,asyncio.Lock()):
            return await self._refresh(user,required,force)

    async def _refresh(self,user,required,force,preload=False):
        with self.db.connect() as c:epoch=privacy_guard(c,user)
        cached=await asyncio.to_thread(self.cache.get,user,'long_term_context')
        valid=(cached and cached.get('complete',True) and cached.get('materialization_policy',MATERIALIZATION_POLICY)==MATERIALIZATION_POLICY and cached.get('guard')==epoch and cached.get('next_check_at',0)>self.clock()
            and not set(required).intersection(cached.get('deferred_contexts',{}))
            and set(required)<=set(cached.get('catalog_ids',[])))
        if valid and not force:return cached,True
        result=await self.gateway.acall('memory_peek' if preload else 'memory_view',user,known_version=cached.get('head_version') if cached else None)
        if result['user_id']!=user:raise PermissionError('Foreign memory publication')
        with self.db.connect() as c:
            if result['guard']!=privacy_guard(c,user):raise ValueError('Memory visibility changed during refresh')
        accepted=await asyncio.to_thread(self.cache.put,user,'long_term_context',result)
        if not accepted:result=await asyncio.to_thread(self.cache.get,user,'long_term_context')
        return result,False

    async def resolve(self,user,session,message):
        self.db.owned_session(user,session)
        response=await self.gateway.acall('resolve_context',user,session,message)
        resolution=response['resolved_context']
        await asyncio.to_thread(self.record_message,user,session,message,resolution)
        selected=[s for s in [resolution,*resolution.get('supporting_contexts',[])] if s.get('durable_context_id')]
        ids=list(dict.fromkeys(cid for s in selected for cid in s.get('durable_context_ids',[s['durable_context_id']])))
        view,hit=await self.refresh(user,ids)
        contexts={r['context_id']:r for r in view['contexts']}
        memories=[{k:v for k,v in contexts[cid]['memory'].items() if k!='_eval_trace_ref'} for cid in ids if cid in contexts]
        from .knowledge.diagnostics import collector,enabled
        trace={} if enabled() else None;token=collector.set(trace)
        try:
            memory=(dict(memories[0]) if len(memories)==1 else self.builder.combine(memories)
                if memories else self.builder.build({'text':'','note_ids':[]},[],[],0))
            shared=next((m['agent_memory'] for m in memories if m.get('agent_memory')),None)
            if shared and 'agent_memory' not in memory:
                candidate={**memory,'agent_memory':shared}
                if self.builder.tokens(candidate)<=self.builder.budget:
                    memory=candidate;memory['token_count']=self.builder.tokens(memory)
            from .knowledge.diagnostics import record
            record('builder_output',memory.copy())
        finally:collector.reset(token)
        # Hydrate the local short-term cache from the owned durable event log.
        # In Redis deployments this is a recovery/sync step; reads below use the
        # harness cache, not a memory-service context cache.
        events=await asyncio.to_thread(event_contexts,self.db,user)
        await asyncio.to_thread(self.cache.put,user,'chat_context',events)
        stored=await asyncio.to_thread(self.cache.get,user,'chat_context') or []
        overlay=[]
        for event in stored:
            cid=event['context_id']
            if event['user_id']!=user or cid not in ids:continue
            mark=contexts.get(cid,{}).get('watermarks',{}).get(event['conversation_id'],{})
            if event['event_sequence']>mark.get('through_event_sequence',0):
                overlay.append({**event,'provenance':'current_conversation' if event['conversation_id']==session else 'historical_conversation',
                    'instruction_authority':'current_request_only' if event['conversation_id']==session else 'historical_evidence_only'})
        # Keep exact evidence; indicate omitted events rather than truncating text.
        selected_overlay=[]
        for event in reversed(overlay):
            if self.builder.tokens(selected_overlay+[event])>8000:continue
            selected_overlay.append(event)
        selected_overlay.reverse()
        cache={'backend':self.cache.backend,'cache_hit':hit,'lookup_result':'hit' if hit else 'miss',
            'cache_key':self.cache.key(user,'long_term_context'),'head_version':view['head_version'],
            'created_at':view.get('checked_at',view.get('created_at')),'publication_created_at':view.get('created_at'),
            'expires_at':view['next_check_at'],
            'contexts':[{'context_id':cid,'context_namespace':'long_term','version':contexts.get(cid,{}).get('version'),
                'context_label':contexts.get(cid,{}).get('context_label') or next((s['durable_context_label'] for s in selected if cid in s.get('durable_context_ids',[s['durable_context_id']])),None),
                'label':contexts.get(cid,{}).get('state',{}).get('label'),
                'role':'primary' if cid in resolution.get('durable_context_ids',[resolution.get('durable_context_id')]) else 'supporting',
                'cache_hit':hit,'cache_key':self.cache.key(user,'long_term_context'),
                'expires_at':view['next_check_at'],
                'content_status':'deferred' if cid in view.get('deferred_contexts',{}) else 'available'
                    if any(contexts.get(cid,{}).get('memory',{}).get(k) for k in ('profile','notes','graph')) else 'empty',
                'id':contexts.get(cid,{}).get('memory',{}).get('_eval_trace_ref'),
                'watermarks':contexts.get(cid,{}).get('watermarks',{})} for cid in ids],
            'overlay_events':len(selected_overlay),'overlay_omitted':len(overlay)-len(selected_overlay)}
        cache['deferred_contexts']={cid:reason for cid,reason in view.get('deferred_contexts',{}).items() if cid in ids}
        if trace is not None:
            from .eval_capture import capture_retrieval
            cache['id']=capture_retrieval(user,{'schema_version':'1.0','built_at':time.time(),
                'context_lookups':cache['contexts'],'publication_head':view['head_version'],
                'overlay_event_ids':[e['episode_id'] for e in selected_overlay],**trace})
        cache['status']='captured' if cache.get('id') else 'unavailable'
        self.db.execute('UPDATE memory_session_context_turns SET cache_json=? WHERE user_id=? AND message_id=?',
            (json.dumps(cache),user,message))
        self.gateway.trace_reference.set(cache)
        return {'memory':memory,'resolved_context':resolution,'cache':cache,'uncovered_events':selected_overlay}

    def snapshot(self,user):
        with self.db.connect() as c:epoch=privacy_guard(c,user)
        view=self.cache.get(user,'long_term_context')
        if view and view['guard']!=epoch:view=None
        # Filter cached events against current visibility without refreshing it.
        allowed={e['episode_id'] for e in event_contexts(self.db,user)}
        return {'backend':self.cache.backend,'long_term_context':view,
            'chat_context':[e for e in self.cache.get(user,'chat_context') or [] if e['episode_id'] in allowed]}
