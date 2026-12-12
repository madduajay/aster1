"""Read-only, owner-gated memory inspection; no model calls or memory promotion."""
import hashlib
import hmac
import json
import os
import secrets
import tempfile
import time
from pathlib import Path


class InspectorAuth:
    cookie='aster_memory_owner'
    lifetime=3600

    def __init__(self,runtime):
        self.path=Path(runtime)/'memory-inspector-owner.key'
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        if not self.path.exists():
            with tempfile.NamedTemporaryFile(mode='w',dir=self.path.parent,delete=False) as f:
                temporary=f.name;f.write(secrets.token_urlsafe(40));f.flush();os.fsync(f.fileno())
            try:
                try:os.link(temporary,self.path)
                except FileExistsError:pass
            finally:os.unlink(temporary)
        self.key=self.path.read_text().strip().encode()

    def unlock(self,token):
        if not hmac.compare_digest(token.encode(),self.key):return None
        payload=str(int(time.time()))+'.'+secrets.token_urlsafe(16)
        return payload+'.'+hmac.new(self.key,payload.encode(),hashlib.sha256).hexdigest()

    def valid(self,cookie):
        try:
            issued,nonce,signature=cookie.split('.')
            if not 0<=time.time()-int(issued)<=self.lifetime:return False
            payload=issued+'.'+nonce
            return hmac.compare_digest(signature,hmac.new(self.key,payload.encode(),hashlib.sha256).hexdigest())
        except (ValueError,TypeError):return False


def memory_state(db,user,layer='all',limit=25,offset=0,query=''):
    """Inspect a consistent stored snapshot, including inactive/excluded evidence."""
    with db.connect() as c:
        c.execute('BEGIN')
        owner=c.execute('SELECT id,username,memory_version,memory_opt_in_after FROM users WHERE id=?',(user,)).fetchone()
        if not owner:raise LookupError('Unknown memory owner')
        def rows(sql,args=()):return [dict(r) for r in c.execute(sql,args)]
        def count(table):return c.execute('SELECT COUNT(*) FROM '+table+' WHERE user_id=?',(user,)).fetchone()[0]
        counts={k:count('memory_'+k) for k in ('l0','l1','l2_entities','l2_edges','l3')}
        counts['transactions']=count('transactions')
        counts['conversations']=c.execute('SELECT COUNT(*) FROM sessions WHERE user_id=?',(user,)).fetchone()[0]
        counts['l3']+=c.execute("SELECT COUNT(*) FROM memory_l3_summaries WHERE user_id=? AND domain='spending' AND summary_type='spending'",(user,)).fetchone()[0]
        def matching(search):
            where='user_id=?';args=[user]
            if query:where+=' AND instr(lower('+search+'),lower(?))>0';args.append(query)
            return where,args
        def page(table,fields,search,order):
            where,args=matching(search)
            total=c.execute('SELECT COUNT(*) FROM '+table+' WHERE '+where,args).fetchone()[0]
            items=rows('SELECT '+fields+' FROM '+table+' WHERE '+where+' ORDER BY '+order+' LIMIT ? OFFSET ?',(*args,limit,offset))
            return {'items':items,'total':total,'limit':limit,'offset':offset,'has_more':offset+len(items)<total}
        layers={}
        if layer=='transactions':
            search="id||' '||merchant||' '||category||' '||replace(category,'_',' ')||' '||occurred_on"
            data=page('transactions','id,occurred_on,merchant,amount_minor,currency,category',search,'occurred_on DESC,id')
            where,args=matching(search)
            data['category_totals']=rows('SELECT category,currency,COUNT(*) count,SUM(amount_minor) amount_minor FROM transactions WHERE '+where+' GROUP BY category,currency ORDER BY amount_minor DESC,category,currency',args)
            data['totals']=rows('SELECT currency,COUNT(*) count,SUM(amount_minor) amount_minor FROM transactions WHERE '+where+' GROUP BY currency ORDER BY currency',args)
            data['period']=dict(c.execute('SELECT MIN(occurred_on) start,MAX(occurred_on) end FROM transactions WHERE '+where,args).fetchone())
            data['filtered']=bool(query)
            layers['transactions']=data
        if layer in {'all','l0'}:
            data=page('memory_l0','*','payload','id DESC')
            for item in data['items']:
                raw_payload=item['payload'];item['payload']=json.loads(raw_payload)
                source=item['source_id'] if item['kind']=='message' else item['payload'].get('source_message')
                state=c.execute('SELECT context_floor FROM sessions WHERE id=? AND user_id=?',(item['session_id'],user)).fetchone()
                excluded=bool(source and c.execute('SELECT 1 FROM context_exclusions WHERE message_id=?',(source,)).fetchone())
                item['extraction_eligible']=bool(item['eligible'] and source and state and source>state['context_floor'] and source>owner['memory_opt_in_after'] and not excluded)
                item['review']=next(iter(rows('SELECT outcome,category,reason,note_ids,created FROM memory_episode_reviews WHERE episode_id=? AND user_id=? AND source_payload=?',(item['id'],user,raw_payload))),None)
                if item['review']:item['review']['note_ids']=json.loads(item['review']['note_ids'])
            layers['l0']=data
        if layer in {'all','l1'}:
            data=page('memory_l1','*',"id||' '||text||' '||evidence||' '||memory_key",'updated DESC,id')
            for item in data['items']:
                item['external_source']=next(iter(rows('SELECT * FROM memory_transaction_sources WHERE note_id=? AND user_id=?',(item['id'],user))),None)
                if item['external_source']:item['external_source']['transaction_ids']=json.loads(item['external_source']['transaction_ids'])
                item['embedding']=next(iter(rows('SELECT model,dimensions,content_hash FROM memory_l1_embeddings WHERE user_id=? AND note_id=?',(user,item['id']))),None)
                item['source_episode_ids']=[r[0] for r in c.execute('SELECT episode_id FROM memory_l1_sources WHERE note_id=?',(item['id'],))]
            layers['l1']=data
        if layer in {'all','l2'}:
            entities=page('memory_l2_entities','*',"label||' '||entity_type||' '||properties",'label,id')
            where='e.user_id=?';args=[user]
            if query:where+=" AND instr(lower(s.label||' '||e.relationship||' '||o.label),lower(?))>0";args.append(query)
            joins=' FROM memory_l2_edges e JOIN memory_l2_entities s ON s.id=e.subject_id AND s.user_id=e.user_id JOIN memory_l2_entities o ON o.id=e.object_id AND o.user_id=e.user_id WHERE '+where
            total=c.execute('SELECT COUNT(*)'+joins,args).fetchone()[0]
            edges=rows('SELECT e.*,s.label subject_label,o.label object_label'+joins+' ORDER BY e.valid_from DESC,e.id LIMIT ? OFFSET ?',(*args,limit,offset))
            nodes={n['id']:n for n in entities['items']}
            for edge in edges:
                edge['properties']=json.loads(edge['properties'])
                edge['evidence_note_ids']=[r[0] for r in c.execute('SELECT note_id FROM memory_l2_evidence WHERE edge_id=?',(edge['id'],))]
                for key in ('subject_id','object_id'):
                    if edge[key] not in nodes:nodes[edge[key]]=dict(c.execute('SELECT * FROM memory_l2_entities WHERE id=? AND user_id=?',(edge[key],user)).fetchone())
            for node in nodes.values():node['properties']=json.loads(node['properties'])
            layers['l2']={'nodes':list(nodes.values()),'edges':edges,'entities':{**entities,'items':[nodes[n['id']] for n in entities['items']]},
                'total':total,'limit':limit,'offset':offset,'has_more':offset+len(edges)<total}
        if layer in {'all','l3'}:
            profile=next(iter(rows('SELECT * FROM memory_l3 WHERE user_id=?',(user,))),None)
            if profile:
                profile['note_ids']=json.loads(profile['note_ids'])
                profile['insights']=rows('SELECT kind,text,confidence,note_ids,edge_ids,first_seen,last_seen,expires FROM memory_l3_insights WHERE user_id=? ORDER BY kind,text',(user,))
                for insight in profile['insights']:
                    insight['note_ids']=json.loads(insight['note_ids']);insight['edge_ids']=json.loads(insight['edge_ids'])
                profile['current']=profile['memory_version']==owner['memory_version'] and all(c.execute('''SELECT 1 FROM memory_l1 n
                    JOIN messages m ON m.id=n.source_message JOIN sessions s ON s.id=m.session_id
                    WHERE n.id=? AND n.user_id=? AND n.status='active' AND s.user_id=n.user_id
                    AND m.role='user' AND m.id>s.context_floor AND m.id>?
                    AND m.id NOT IN (SELECT message_id FROM context_exclusions)''',(nid,user,owner['memory_opt_in_after'])).fetchone() for nid in profile['note_ids'])
                profile['current']=profile['current'] and not any(i['expires'] and i['expires']<=time.time() for i in profile['insights'])
            from .knowledge.summaries import spending_summary
            spending=spending_summary(c,user)
            layers['l3']={'profile':profile,'spending':spending}
        settings=next(iter(rows('SELECT enabled,timezone,d1_idle_seconds,d2_hour FROM memory_user_settings WHERE user_id=?',(user,))),None)
        version=c.execute('SELECT MAX(id) FROM ontology_versions').fetchone()[0]
        pending=c.execute("SELECT COUNT(*) FROM memory_outbox b JOIN messages m ON b.kind='message' AND m.id=b.source_id JOIN sessions s ON s.id=m.session_id WHERE s.user_id=?",(user,)).fetchone()[0]
        processing={r['outcome']:r['n'] for r in rows('SELECT outcome,count(*) n FROM memory_episode_reviews WHERE user_id=? GROUP BY outcome',(user,))}
        processing['reviewed']=sum(processing.values())
        processing['pending']=c.execute('''SELECT COUNT(*) FROM memory_l0 e JOIN sessions s ON s.id=e.session_id
            JOIN users u ON u.id=e.user_id WHERE e.user_id=? AND e.eligible=1
            AND NOT EXISTS(SELECT 1 FROM memory_episode_reviews v WHERE v.episode_id=e.id AND v.source_payload=e.payload)
            AND ((e.kind='message' AND e.source_id>s.context_floor AND e.source_id>u.memory_opt_in_after
                AND e.source_id NOT IN (SELECT message_id FROM context_exclusions)) OR
                (e.kind='event' AND json_extract(e.payload,'$.source_message')>s.context_floor
                AND json_extract(e.payload,'$.source_message')>u.memory_opt_in_after
                AND json_extract(e.payload,'$.source_message') NOT IN (SELECT message_id FROM context_exclusions)))''',(user,)).fetchone()[0]
        runs=rows('SELECT id,stage,state,created,completed,error,attempts FROM memory_dream_runs WHERE user_id=? ORDER BY created DESC LIMIT 10',(user,))
        for run in runs:
            run['reviewed_sources']=c.execute('SELECT count(*) FROM memory_episode_reviews WHERE user_id=? AND run_id=?',(user,run['id'])).fetchone()[0]
            run['reviewed_notes']=c.execute('SELECT count(*) FROM memory_graph_reviews WHERE user_id=? AND run_id=?',(user,run['id'])).fetchone()[0]
            run['accepted_updates']=c.execute("SELECT count(*) FROM memory_dream_proposals WHERE run_id=? AND status='accepted' AND kind IN ('note','edge','profile','ontology')",(run['id'],)).fetchone()[0]
        return {'user':dict(owner),'captured_at':time.time(),'counts':counts,'layers':layers,'settings':settings,'pending_message_captures':pending,
            'runs':runs,'processing':processing,
            'sharing':{'personal_memory':'Shared across agents for this user only','cross_user_personal_memory':False,
                       'global_ontology':True,'ontology_version':version,'agent_checkpoints':'Separate per agent; scoped by user, chat and run'}}
