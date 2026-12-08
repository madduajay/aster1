"""Transactional SQLite adaptation of the document's A–C logical storage model."""
import hashlib
import json
import time
import uuid
from contextvars import ContextVar

worker_lease = ContextVar("memory_worker_lease", default=None)
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA_VERSION = 2
DOMAIN_TERMS = {
    'travel':('travel','hotel','flight','trip','marriott','beachfront','vacation','airline','cabin'),
    'dining':('dining','restaurant','cuisine','italian','food'),
    'shopping':('shopping','shirt','shoe','clothing'),
    'benefits':('benefit','offer'),
    'lifestyle':('lifestyle','hobby','music','sport'),
}


def domain_for(text='', key=''):
    # A deterministic routing hint, not a semantic or factual inference.
    value=(key+' '+text).casefold()
    return next((d for d,terms in DOMAIN_TERMS.items() if any(term in value for term in terms)), 'global')


def customer_prefix(user, tenant='aster'):
    # Stable, delimiter-safe key segments for optional export; not Python hash().
    from urllib.parse import quote
    bucket=int.from_bytes(hashlib.sha256((tenant+'\0'+user).encode()).digest()[:8],'big')%256
    return f'{bucket:03}#{quote(tenant,safe="")}#{quote(user,safe="")}'


def normalize_ontology(c, row):
    schema=json.loads(row['schema_json']);version=row['id']
    for name,definition in schema['entities'].items():
        namespace=domain_for(name+' '+definition.get('description',''))
        c.execute('INSERT OR IGNORE INTO memory_ontology_entities(namespace,ontology_version,entity_type,description,parent_type,optional_attributes,attribute_types) VALUES(?,?,?,?,?,?,?)',
                  (namespace,version,name,definition.get('description',''),definition.get('parent'),json.dumps(definition.get('properties',{})),json.dumps(definition.get('properties',{}))))
    for name,definition in schema['relationships'].items():
        namespace=domain_for(' '.join(definition['subjects']+definition['objects']))
        c.execute('INSERT OR IGNORE INTO memory_ontology_relationships(namespace,ontology_version,relationship_type,allowed_source_types,allowed_target_types,cardinality) VALUES(?,?,?,?,?,?)',
                  (namespace,version,name,json.dumps(definition['subjects']),json.dumps(definition['objects']),definition.get('cardinality')))
    namespaces={r[0] for r in c.execute('SELECT namespace FROM memory_ontology_entities WHERE ontology_version=?',(version,))}
    namespaces.update(r[0] for r in c.execute('SELECT namespace FROM memory_ontology_relationships WHERE ontology_version=?',(version,)))
    namespaces.add('global')
    for namespace in namespaces:
        c.execute('INSERT OR IGNORE INTO memory_ontology_registry(namespace,version,schema_hash,parent_version,published_at) VALUES(?,?,?,?,?)',
                  (namespace,version,hashlib.sha256(row['schema_json'].encode()).hexdigest(),row['parent_id'],row['created']))
        c.execute('INSERT INTO memory_ontology_current VALUES(?,?) ON CONFLICT(namespace) DO UPDATE SET version=MAX(version,excluded.version)',(namespace,version))
    # Declarative validation rules, not executable LLM-generated code or inferred preferences.
    for name,definition in schema['relationships'].items():
        c.execute('INSERT OR IGNORE INTO memory_ontology_rules(namespace,ontology_version,rule_id,rule_type,description,condition_json,conclusion_json,confidence_policy,status) VALUES(?,?,?,?,?,?,?,?,?)',
                  ('global',version,'relationship:'+name,'validation','Validate relationship endpoint types',json.dumps({'relationship':name}),json.dumps(definition),'preserve_source_confidence','published'))


def _domain_sql(text):
    return 'CASE '+''.join(f"WHEN instr(lower({text}),'{word}')>0 THEN '{domain}' " for domain,terms in DOMAIN_TERMS.items() for word in terms)+"ELSE 'global' END"


def migrate(db):
    """Additive, all-or-nothing, repeatable upgrade. Never re-extract historical data."""
    with db.connect() as c:
        if c.execute('SELECT 1 FROM memory_migrations WHERE version=?',(SCHEMA_VERSION,)).fetchone():return
        c.executescript('BEGIN IMMEDIATE;\n'+Path(__file__).with_name('storage_schema.sql').read_text())
        c.execute('INSERT OR IGNORE INTO memory_active_registry(user_id,memory_version) SELECT id,memory_version FROM users')
        c.execute('''INSERT OR IGNORE INTO memory_l0_records(episode_id,user_id,ingest_sequence,event_time,ingested_at)
            SELECT id,user_id,ROW_NUMBER() OVER(PARTITION BY user_id ORDER BY id),created,created FROM memory_l0''')
        c.execute('''UPDATE memory_active_registry SET
            latest_allocated_sequence=COALESCE((SELECT MAX(ingest_sequence) FROM memory_l0_records WHERE user_id=memory_active_registry.user_id),0),
            latest_committed_sequence=COALESCE((SELECT MAX(ingest_sequence) FROM memory_l0_records WHERE user_id=memory_active_registry.user_id),0),
            last_activity_at=COALESCE((SELECT MAX(m.created) FROM messages m JOIN sessions s ON s.id=m.session_id WHERE s.user_id=memory_active_registry.user_id),0)''')
        c.execute('UPDATE memory_active_registry SET active_until=last_activity_at+1800')
        c.execute('''UPDATE memory_active_registry SET light_processed_sequence=COALESCE((
            SELECT MIN(r.ingest_sequence)-1 FROM memory_l0_records r JOIN memory_l0 e ON e.id=r.episode_id
            WHERE r.user_id=memory_active_registry.user_id AND e.eligible=1 AND NOT EXISTS(
                SELECT 1 FROM memory_episode_reviews v JOIN memory_dream_runs d ON d.id=v.run_id
                WHERE v.episode_id=e.id AND d.state='completed')),latest_committed_sequence)''')
        for n in c.execute('SELECT * FROM memory_l1').fetchall():
            c.execute('INSERT OR IGNORE INTO memory_l1_metadata(note_id,domain,memory_type,category,valid_from) VALUES(?,?,?,?,?)',
                      (n['id'],domain_for(n['text'],n['memory_key']),{'plan':'prospective','event':'episodic'}.get(n['kind'],'semantic'),n['kind'],n['created']))
        c.execute('INSERT OR IGNORE INTO memory_l2_node_metadata(entity_id,created_at,updated_at) SELECT id,0,0 FROM memory_l2_entities')
        c.execute('INSERT OR IGNORE INTO memory_l2_reverse_edges SELECT id,user_id,object_id,relationship,subject_id,valid_from FROM memory_l2_edges')
        c.execute('INSERT OR IGNORE INTO memory_l2_entity_index(user_id,entity_type,normalized_alias,entity_id) SELECT user_id,entity_type,lower(trim(label)),id FROM memory_l2_entities')
        for row in c.execute('SELECT * FROM ontology_versions ORDER BY id').fetchall():normalize_ontology(c,row)
        c.execute('INSERT OR IGNORE INTO memory_schedule_dirty SELECT id FROM users')
        c.execute('''INSERT OR IGNORE INTO memory_dreaming_execution(run_id,user_id,input_memory_version,ontology_version)
            SELECT id,user_id,memory_version,(SELECT MAX(id) FROM ontology_versions) FROM memory_dream_runs''')
        for kind,label in [('HotelBrand','Marriott')]:
            public_id=hashlib.sha256((kind+'\0'+label.lower()).encode()).hexdigest()
            c.execute('INSERT OR IGNORE INTO memory_shared_entities(tenant_id,entity_id,entity_type,canonical_name,ontology_version) VALUES(?,?,?,?,1)',('aster',public_id,kind,label))
        c.execute('''INSERT OR IGNORE INTO memory_entity_references SELECT n.id,s.tenant_id,s.entity_id FROM memory_l2_entities n
            JOIN memory_shared_entities s ON s.entity_type=n.entity_type AND lower(s.canonical_name)=lower(n.label)''')
        for row in c.execute('SELECT user_id FROM memory_l3').fetchall():publish_summaries(c,row['user_id'])
        _install_triggers(c)
        _install_views(c)
        c.execute('INSERT OR IGNORE INTO memory_migrations VALUES(?,?)',(SCHEMA_VERSION,time.time()))


def _install_triggers(c):
    triggers={
      'storage_user_insert':("AFTER INSERT ON users", "INSERT OR IGNORE INTO memory_active_registry(user_id,memory_version) VALUES(new.id,new.memory_version); INSERT INTO memory_schedule_dirty SELECT new.id WHERE NOT EXISTS(SELECT 1 FROM memory_schedule_dirty WHERE user_id=new.id);"),
      'storage_user_version':("AFTER UPDATE OF memory_version ON users", "UPDATE memory_active_registry SET memory_version=new.memory_version,deep_dirty=1 WHERE user_id=new.id; INSERT INTO memory_schedule_dirty SELECT new.id WHERE NOT EXISTS(SELECT 1 FROM memory_schedule_dirty WHERE user_id=new.id); DELETE FROM memory_l3_summaries WHERE user_id=new.id AND summary_type='profile';"),
      'storage_l0_insert':("AFTER INSERT ON memory_l0", """INSERT OR IGNORE INTO memory_active_registry(user_id) VALUES(new.user_id);
        UPDATE memory_active_registry SET latest_allocated_sequence=latest_allocated_sequence+1,latest_committed_sequence=latest_committed_sequence+1,
          last_activity_at=MAX(last_activity_at,new.created),active_until=MAX(active_until,new.created+1800) WHERE user_id=new.user_id;
        INSERT INTO memory_l0_records(episode_id,user_id,ingest_sequence,event_time,ingested_at) SELECT new.id,new.user_id,latest_allocated_sequence,new.created,unixepoch('now') FROM memory_active_registry WHERE user_id=new.user_id;
        INSERT INTO memory_schedule_dirty SELECT new.user_id WHERE NOT EXISTS(SELECT 1 FROM memory_schedule_dirty WHERE user_id=new.user_id);"""),
      'storage_note_insert':("AFTER INSERT ON memory_l1", f"""INSERT INTO memory_l1_metadata(note_id,domain,memory_type,category,valid_from) VALUES(new.id,{_domain_sql("new.memory_key||' '||new.text")},CASE new.kind WHEN 'plan' THEN 'prospective' WHEN 'event' THEN 'episodic' ELSE 'semantic' END,new.kind,new.created);
        UPDATE memory_active_registry SET deep_dirty=1 WHERE user_id=new.user_id; INSERT INTO memory_schedule_dirty SELECT new.user_id WHERE NOT EXISTS(SELECT 1 FROM memory_schedule_dirty WHERE user_id=new.user_id);"""),
      'storage_note_update':("AFTER UPDATE OF text,status ON memory_l1", "UPDATE memory_l1_metadata SET version=version+1 WHERE note_id=new.id; DELETE FROM memory_l3_summaries WHERE user_id=new.user_id AND summary_type='profile'; INSERT INTO memory_schedule_dirty SELECT new.user_id WHERE NOT EXISTS(SELECT 1 FROM memory_schedule_dirty WHERE user_id=new.user_id);"),
      'storage_note_delete':("AFTER DELETE ON memory_l1", "DELETE FROM memory_l3_summaries WHERE user_id=old.user_id AND summary_type='profile'; INSERT INTO memory_schedule_dirty SELECT old.user_id WHERE NOT EXISTS(SELECT 1 FROM memory_schedule_dirty WHERE user_id=old.user_id);"),
      'storage_node_insert':("AFTER INSERT ON memory_l2_entities", f"INSERT INTO memory_l2_node_metadata(entity_id,domain,created_at,updated_at) VALUES(new.id,{_domain_sql('new.entity_type')},unixepoch('now'),unixepoch('now')); INSERT INTO memory_l2_entity_index(user_id,entity_type,normalized_alias,entity_id) VALUES(new.user_id,new.entity_type,lower(trim(new.label)),new.id); INSERT OR IGNORE INTO memory_entity_references SELECT new.id,tenant_id,entity_id FROM memory_shared_entities WHERE entity_type=new.entity_type AND lower(canonical_name)=lower(new.label);"),
      'storage_node_update':("AFTER UPDATE OF label,entity_type,properties ON memory_l2_entities", "UPDATE memory_l2_node_metadata SET version=version+1,updated_at=unixepoch('now') WHERE entity_id=new.id; DELETE FROM memory_l2_entity_index WHERE entity_id=new.id; INSERT INTO memory_l2_entity_index(user_id,entity_type,normalized_alias,entity_id) VALUES(new.user_id,new.entity_type,lower(trim(new.label)),new.id);"),
      'storage_edge_insert':("AFTER INSERT ON memory_l2_edges", "INSERT INTO memory_l2_reverse_edges VALUES(new.id,new.user_id,new.object_id,new.relationship,new.subject_id,new.valid_from);"),
      'storage_edge_update':("AFTER UPDATE ON memory_l2_edges", "UPDATE memory_l2_reverse_edges SET target_entity_id=new.object_id,source_entity_id=new.subject_id,relationship=new.relationship,updated_at=unixepoch('now') WHERE edge_id=new.id; DELETE FROM memory_l3_summaries WHERE user_id=new.user_id AND summary_type='profile';"),
      'storage_edge_delete':("AFTER DELETE ON memory_l2_edges", "DELETE FROM memory_l3_summaries WHERE user_id=old.user_id AND summary_type='profile';"),
      'storage_metadata_update':("AFTER UPDATE ON memory_l1_metadata", "DELETE FROM memory_l3_summaries WHERE user_id=(SELECT user_id FROM memory_l1 WHERE id=new.note_id) AND summary_type='profile';"),
      'storage_profile_delete':("AFTER DELETE ON memory_l3", "DELETE FROM memory_l3_summaries WHERE user_id=old.user_id AND summary_type='profile';"),
      'storage_profile_update':("AFTER UPDATE ON memory_l3", "DELETE FROM memory_l3_summaries WHERE user_id=new.user_id AND summary_type='profile';"),
      'storage_settings_insert':("AFTER INSERT ON memory_user_settings", "INSERT INTO memory_schedule_dirty SELECT new.user_id WHERE NOT EXISTS(SELECT 1 FROM memory_schedule_dirty WHERE user_id=new.user_id);"),
      'storage_settings_update':("AFTER UPDATE ON memory_user_settings", "INSERT INTO memory_schedule_dirty SELECT new.user_id WHERE NOT EXISTS(SELECT 1 FROM memory_schedule_dirty WHERE user_id=new.user_id);"),
      'storage_dream_insert':("AFTER INSERT ON memory_dream_runs", "INSERT OR IGNORE INTO memory_dreaming_execution(run_id,user_id,input_memory_version,ontology_version) VALUES(new.id,new.user_id,new.memory_version,(SELECT MAX(id) FROM ontology_versions));"),
    }
    # Domain summaries survive unrelated profile refreshes, but never retain
    # references to modified or removed supporting evidence.
    for table,column,owner,key in [('memory_l1','note_ids','user_id','id'),('memory_l2_edges','edge_ids','user_id','id'),('memory_l2_entities','node_ids','user_id','id')]:
        for event,row in [('UPDATE','new'),('DELETE','old')]:
            name='storage_domain_'+table+'_'+event.lower()
            when=f'AFTER {event} ON {table}'
            if table=='memory_l1' and event=='UPDATE':when+=' WHEN old.text IS NOT new.text OR old.status IS NOT new.status'
            body=f"DELETE FROM memory_l3_summaries WHERE user_id={row}.{owner} AND summary_type!='profile' AND EXISTS(SELECT 1 FROM json_each(memory_l3_summaries.{column}) WHERE value={row}.{key});"
            triggers[name]=(when,body)
    # executescript would implicitly commit; create each trigger within our migration transaction.
    for name,(when,body) in triggers.items():c.execute(f'CREATE TRIGGER IF NOT EXISTS {name} {when} BEGIN {body} END')


def _install_views(c):
    views={
      'aster_l0_raw_memory':'SELECT e.*,r.ingest_sequence,r.event_time,r.ingested_at,r.domain FROM memory_l0 e JOIN memory_l0_records r ON r.episode_id=e.id',
      'aster_l1_memory_notes':'SELECT n.*,m.domain,m.memory_type,m.valid_from,m.valid_until,m.version,e.model model_id,e.dimensions,e.vector embedding,e.content_hash FROM memory_l1 n JOIN memory_l1_metadata m ON m.note_id=n.id LEFT JOIN memory_l1_embeddings e ON e.note_id=n.id',
      'aster_l2_graph_nodes':'SELECT n.*,m.domain,m.status,m.version,m.created_at,m.updated_at FROM memory_l2_entities n JOIN memory_l2_node_metadata m ON m.entity_id=n.id',
      'aster_l2_graph_edges':'SELECT * FROM memory_l2_edges',
      'aster_l2_reverse_edges':'SELECT * FROM memory_l2_reverse_edges',
      'aster_l2_entity_index':'SELECT * FROM memory_l2_entity_index',
      'aster_l3_curated_summary':'SELECT * FROM memory_l3_summaries',
      'aster_ontology_entities':'SELECT * FROM memory_ontology_entities',
      'aster_ontology_relationships':'SELECT * FROM memory_ontology_relationships',
      'aster_ontology_rules':'SELECT * FROM memory_ontology_rules',
      'aster_ontology_versions':'SELECT * FROM memory_ontology_registry',
      'aster_active_user_registry':"SELECT *,active_until>unixepoch('now') is_active FROM memory_active_registry",
      'aster_dreaming_due_index':'SELECT * FROM memory_dreaming_due_index',
      'aster_dreaming_execution':'SELECT r.*,e.from_sequence,e.to_sequence,e.fencing_token,e.input_memory_version,e.ontology_version,e.notes_created,e.nodes_created,e.edges_created,e.summaries_updated,e.duration_ms FROM memory_dream_runs r JOIN memory_dreaming_execution e ON e.run_id=r.id',
    }
    for name,select in views.items():c.execute(f'CREATE VIEW IF NOT EXISTS {name} AS {select}')


def publish_summaries(c,user,run=None):
    """Partition already validated LLM sentences; no new claims or model call."""
    profile=c.execute('SELECT * FROM memory_l3 WHERE user_id=?',(user,)).fetchone()
    if not profile:return
    c.execute("DELETE FROM memory_l3_summaries WHERE user_id=? AND summary_type='profile'",(user,))
    insights=c.execute('SELECT * FROM memory_l3_insights WHERE user_id=?',(user,)).fetchall()
    groups={('global','profile'):[]}
    for insight in insights:
        domains={r[0] for nid in json.loads(insight['note_ids']) for r in c.execute('SELECT domain FROM memory_l1_metadata WHERE note_id=?',(nid,))}
        for domain in domains-{'global'}:groups.setdefault((domain,'profile'),[]).append(insight)
    for (domain,kind),items in groups.items():
        ids=sorted({nid for i in items for nid in json.loads(i['note_ids'])}) if items else json.loads(profile['note_ids'])
        edges=sorted({eid for i in items for eid in json.loads(i['edge_ids'])})
        nodes=sorted({v for eid in edges for row in c.execute('SELECT subject_id,object_id FROM memory_l2_edges WHERE id=? AND user_id=?',(eid,user)) for v in row})
        sentences=[i['text'] for i in items] if items else profile['summary'].splitlines()
        expiry=min((i['expires'] for i in items if i['expires'] is not None),default=None)
        frontier=[0]
        if ids:
            frontier=c.execute('''SELECT COALESCE(MAX(r.ingest_sequence),0) FROM memory_l0_records r JOIN memory_l0 e ON e.id=r.episode_id
                JOIN memory_l1 n ON n.user_id=e.user_id AND n.source_message=e.source_id AND e.kind='message'
                WHERE n.user_id=? AND n.id IN ('''+','.join('?' for _ in ids)+')',(user,*ids)).fetchone()
        c.execute('''INSERT INTO memory_l3_summaries(user_id,domain,summary_type,text,sentences,note_ids,node_ids,edge_ids,dreaming_run_id,confidence,generated_at,valid_until,memory_version,source_watermark,ontology_version)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(user,domain,kind,'\n'.join(sentences),json.dumps(sentences),json.dumps(ids),json.dumps(nodes),json.dumps(edges),run,min((i['confidence'] for i in items),default=0),profile['updated'],expiry,profile['memory_version'],frontier[0] if frontier else 0,profile['ontology_version']))


class StorageDesign:
    def __init__(self, db):self.db=db

    def status(self,user):
        row=self.db.one('SELECT * FROM memory_active_registry WHERE user_id=?',(user,))
        if not row:raise LookupError('Unknown memory owner')
        return {'schema_version':self.db.one('SELECT MAX(version) v FROM memory_migrations')['v'],'backend':'sqlite','scope':['A','B','C','G'],
                'customer_prefix':customer_prefix(user,row['tenant_id']), 'registry':row,
                'summaries':self.db.rows('SELECT domain,summary_type,memory_version,generated_at,valid_until FROM memory_l3_summaries WHERE user_id=?',(user,)),
                'due':self.db.rows('SELECT * FROM memory_dreaming_due_index WHERE user_id=?',(user,))}

    def acquire(self,user,run,now=None):
        now=time.time() if now is None else now
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            job=c.execute('SELECT * FROM memory_dream_runs WHERE id=? AND user_id=?',(run,user)).fetchone()
            if not job:raise ValueError('Unknown owned dreaming run')
            # Even the same run ID cannot acquire an overlapping lease.
            result=c.execute('UPDATE memory_active_registry SET lease_owner=?,lease_expires_at=?,fencing_token=fencing_token+1 WHERE user_id=? AND lease_expires_at<=?',(run,now+300,user,now))
            if result.rowcount!=1:raise ValueError('Another dreaming worker holds this customer lease')
            token=c.execute('SELECT fencing_token FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()[0]
            c.execute('UPDATE memory_dreaming_execution SET fencing_token=?,input_memory_version=?,ontology_version=(SELECT MAX(id) FROM ontology_versions) WHERE run_id=?',(token,job['memory_version'],run))
            return token

    @staticmethod
    def guard(c,user,run,now=None):
        row=c.execute('SELECT fencing_token FROM memory_dreaming_execution WHERE run_id=?',(run,)).fetchone()
        # Existing low-level import/tests may stage a snapshot without a worker lease.
        # Every actual DreamingAgent execution obtains one before any LLM/tool work.
        if row and row[0] is not None:
            expected=worker_lease.get()
            if expected and expected!=(run,row[0]):raise ValueError('Stale dreaming fencing token; writes rejected')
            lease=c.execute('SELECT * FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()
            now=time.time() if now is None else now
            if lease['lease_owner']!=run or lease['fencing_token']!=row[0] or lease['lease_expires_at']<=now:
                raise ValueError('Stale dreaming lease; writes rejected')
            c.execute('UPDATE memory_active_registry SET lease_expires_at=? WHERE user_id=?',(now+300,user))

    @staticmethod
    def complete(c,user,run,now=None):
        now=time.time() if now is None else now
        StorageDesign.guard(c,user,run,now)
        job=c.execute('SELECT * FROM memory_dream_runs WHERE id=?',(run,)).fetchone()
        if job['stage']=='D1':
            # Per-source reviews determine the contiguous committed prefix. A later
            # successful batch cannot skip an earlier unreviewed eligible source.
            gap=c.execute('''SELECT MIN(r.ingest_sequence) FROM memory_l0_records r JOIN memory_l0 e ON e.id=r.episode_id
                WHERE r.user_id=? AND e.eligible=1 AND NOT EXISTS(SELECT 1 FROM memory_episode_reviews v
                    JOIN memory_dream_runs d ON d.id=v.run_id WHERE v.episode_id=e.id AND d.state='completed')''',(user,)).fetchone()[0]
            committed=c.execute('SELECT latest_committed_sequence FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()[0]
            frontier=gap-1 if gap is not None else committed
            c.execute('UPDATE memory_active_registry SET light_processed_sequence=MAX(light_processed_sequence,?),light_last_run_at=? WHERE user_id=?',(frontier,now,user))
        else:c.execute('UPDATE memory_active_registry SET deep_last_run_at=?,deep_processed_memory_version=memory_version,deep_dirty=0 WHERE user_id=?',(now,user))
        c.execute('UPDATE memory_dreaming_execution SET duration_ms=?,notes_created=(SELECT COUNT(*) FROM memory_l1_metadata WHERE dreaming_run_id=?),summaries_updated=(SELECT COUNT(*) FROM memory_l3_summaries WHERE dreaming_run_id=?) WHERE run_id=?',
                  (int((now-job['created'])*1000),run,run,run))
        c.execute('UPDATE memory_active_registry SET lease_owner=NULL,lease_expires_at=0 WHERE user_id=? AND lease_owner=?',(user,run))
        c.execute('INSERT OR IGNORE INTO memory_schedule_dirty VALUES(?)',(user,))

    def release_failed(self,user,run,token,error=None):
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            lease=c.execute('SELECT lease_owner,fencing_token FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()
            if not lease or lease['lease_owner']!=run or lease['fencing_token']!=token:return
            c.execute('DELETE FROM memory_episode_reviews WHERE user_id=? AND run_id=?',(user,run))
            c.execute("UPDATE memory_dream_runs SET state='failed',error=?,completed=? WHERE id=? AND state!='completed'",(error,time.time(),run))
            c.execute('UPDATE memory_active_registry SET lease_owner=NULL,lease_expires_at=0 WHERE user_id=? AND lease_owner=? AND fencing_token=?',(user,run,token))
            c.execute('INSERT OR IGNORE INTO memory_schedule_dirty VALUES(?)',(user,))

    def refresh_schedules(self,now):
        """Repair only dirty customers; no full account scan on each scheduler tick."""
        from .. import config
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            dirty=c.execute('SELECT user_id FROM memory_schedule_dirty LIMIT 1000').fetchall()
            for item in dirty:
                user=item[0]
                r=c.execute('SELECT * FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()
                settings=c.execute('SELECT * FROM memory_user_settings WHERE user_id=?',(user,)).fetchone()
                enabled=settings['enabled'] if settings else 1
                idle=settings['d1_idle_seconds'] if settings else 1800
                zone=settings['timezone'] if settings else config.TIMEZONE
                hour=settings['d2_hour'] if settings else 2
                c.execute('DELETE FROM memory_dreaming_due_index WHERE user_id=?',(user,))
                c.execute('UPDATE memory_active_registry SET light_next_due_at=NULL,deep_next_due_at=NULL,light_schedule_token=NULL,deep_schedule_token=NULL WHERE user_id=?',(user,))
                has_work=r['latest_committed_sequence']>0 or c.execute('SELECT 1 FROM memory_l1 WHERE user_id=? LIMIT 1',(user,)).fetchone()
                if enabled and has_work:
                    light=max(r['last_activity_at']+idle,r['light_last_run_at'] or 0)
                    local=datetime.fromtimestamp(now,ZoneInfo(zone))
                    deep=local.replace(hour=max(0,hour),minute=0,second=0,microsecond=0)
                    if r['deep_last_run_at'] and r['deep_last_run_at']>=deep.timestamp():deep+=timedelta(days=1)
                    for stage,due in [('D1',light),('D2',max(light,deep.timestamp()))]:
                        token=uuid.uuid4().hex
                        c.execute('INSERT INTO memory_dreaming_due_index(job_type,shard,due_at,user_id,schedule_token,created_at) VALUES(?,?,?,?,?,?)',
                                  (stage,int(customer_prefix(user).split('#')[0]),due,user,token,now))
                        prefix='light' if stage=='D1' else 'deep'
                        c.execute(f'UPDATE memory_active_registry SET {prefix}_next_due_at=?,{prefix}_schedule_token=? WHERE user_id=?',(due,token,user))
                c.execute('DELETE FROM memory_schedule_dirty WHERE user_id=?',(user,))

    def candidates(self,now):
        self.refresh_schedules(now)
        # Registry tokens reject stale index entries. Existing idle/consent/backlog
        # checks remain authoritative in MemoryService.due.
        return self.db.rows('''SELECT DISTINCT d.user_id id FROM memory_dreaming_due_index d JOIN memory_active_registry r ON r.user_id=d.user_id
            WHERE d.due_at<=? AND d.schedule_token=CASE d.job_type WHEN 'D1' THEN r.light_schedule_token ELSE r.deep_schedule_token END
            UNION SELECT user_id id FROM background_jobs WHERE kind='memory_manual_d2' AND state='queued' ''',(now,))

    def defer_unscheduled(self,user,now):
        # Bound scheduler churn for inactive users without pending work; changes
        # enqueue a dirty marker and replace this delay immediately.
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('UPDATE memory_dreaming_due_index SET due_at=MAX(due_at,?) WHERE user_id=?',(now+900,user))
            c.execute("UPDATE memory_active_registry SET light_next_due_at=(SELECT due_at FROM memory_dreaming_due_index WHERE user_id=? AND job_type='D1'),deep_next_due_at=(SELECT due_at FROM memory_dreaming_due_index WHERE user_id=? AND job_type='D2') WHERE user_id=?",(user,user,user))

    def resolve(self,user,entity_type,alias):
        return self.db.rows('''SELECT n.* FROM memory_l2_entity_index i JOIN memory_l2_entities n ON n.id=i.entity_id
            WHERE i.user_id=? AND n.user_id=? AND i.entity_type=? AND i.normalized_alias=lower(trim(?)) AND i.status='active' ''',(user,user,entity_type,alias))

    def incoming(self,user,target,note_ids,as_of=None):
        now=time.time() if as_of is None else as_of
        allowed=set(note_ids);result=[]
        for edge in self.db.rows('''SELECT e.* FROM memory_l2_reverse_edges r JOIN memory_l2_edges e ON e.id=r.edge_id
            WHERE r.user_id=? AND e.user_id=? AND r.target_entity_id=? AND e.valid_from<=? AND (e.valid_until IS NULL OR e.valid_until>?)''',(user,user,target,now,now)):
            evidence={r['note_id'] for r in self.db.rows('SELECT note_id FROM memory_l2_evidence WHERE edge_id=?',(edge['id'],))}
            if evidence and evidence.issubset(allowed):result.append({**edge,'note_ids':sorted(evidence)})
        return result
