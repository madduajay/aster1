"""Five-minute incremental learning and per-user daily snapshot checkpoints."""
import time
from datetime import datetime
from zoneinfo import ZoneInfo

VERSION=7
INTERVAL=300
ACTIVE_WINDOW=1800


def retry_job(db,key,now):
    """Keep failed attempts auditable without permanently stranding their sources.

    Each generation retains the three-attempt limit. Exhausted generations get
    a new snapshot/checkpoint after an increasing cooldown (at most one hour).
    No episode review or processing frontier is changed by scheduling a retry.
    """
    root=key;generation=0
    while old:=db.one('SELECT state,attempts,completed,error FROM memory_dream_runs WHERE id=?',(key,)):
        # due() has independently found pending sources. D2 replay/corrections
        # can make the same deterministic batch eligible again; a historical
        # completed job ID must not consume that newly pending work.
        if old['state']=='completed':
            generation+=1;key=root+':retry:'+str(generation)
            continue
        # A graceful service shutdown is not a model/evidence failure. Resume
        # its uncommitted sources immediately instead of imposing a cooldown.
        cooldown=0 if old['error']=='CancelledError' else min(3600,300*2**min(generation,4))
        if old['state']=='failed' and (old['completed'] or now)>now-cooldown:return None
        if old['attempts']<3:return key
        generation+=1;key=root+':retry:'+str(generation)
    return key


def migrate(db):
    with db.connect() as c:
        if c.execute('SELECT 1 FROM memory_migrations WHERE version=?',(VERSION,)).fetchone():return
        c.execute('BEGIN IMMEDIATE')
        c.execute('''CREATE TABLE IF NOT EXISTS memory_learning_cycles(
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            next_light_at REAL NOT NULL DEFAULT 0,daily_day TEXT,daily_target INTEGER NOT NULL DEFAULT 0,
            deep_day TEXT,updated_at REAL NOT NULL DEFAULT 0)''')
        c.execute('INSERT OR IGNORE INTO memory_learning_cycles(user_id) SELECT id FROM users')
        c.execute('''CREATE TRIGGER IF NOT EXISTS learning_user_insert AFTER INSERT ON users BEGIN
            INSERT OR IGNORE INTO memory_learning_cycles(user_id) VALUES(new.id); END''')
        c.execute('''CREATE TRIGGER IF NOT EXISTS learning_message_activity AFTER INSERT ON messages BEGIN
            UPDATE memory_active_registry SET last_activity_at=MAX(last_activity_at,new.created),
                active_until=MAX(active_until,new.created+1800)
                WHERE user_id=(SELECT user_id FROM sessions WHERE id=new.session_id);
            UPDATE memory_learning_cycles SET next_light_at=new.created+300 WHERE next_light_at=0
                AND user_id=(SELECT user_id FROM sessions WHERE id=new.session_id); END''')
        c.execute('UPDATE memory_user_settings SET d1_idle_seconds=300')
        c.execute('DELETE FROM memory_context_cache')
        c.execute('INSERT INTO memory_migrations VALUES(?,?)',(VERSION,time.time()))


def pending_through(db,user,target):
    return bool(db.one('''SELECT e.id FROM memory_l0 e JOIN memory_l0_records r ON r.episode_id=e.id
        LEFT JOIN sessions s ON s.id=e.session_id JOIN users u ON u.id=e.user_id
        WHERE e.user_id=? AND r.ingest_sequence<=? AND e.eligible=1
        AND (e.kind='external' OR COALESCE(CASE e.kind WHEN 'message' THEN e.source_id ELSE json_extract(e.payload,'$.source_message') END,0)>MAX(s.context_floor,u.memory_opt_in_after))
        AND NOT EXISTS(SELECT 1 FROM context_exclusions x WHERE x.message_id=CASE e.kind WHEN 'message' THEN e.source_id ELSE json_extract(e.payload,'$.source_message') END)
        AND NOT EXISTS(SELECT 1 FROM memory_episode_reviews v JOIN memory_dream_runs d ON d.id=v.run_id
            WHERE v.episode_id=e.id AND v.source_payload=e.payload AND d.state='completed') LIMIT 1''',(user,target)))


def graph_pending(service,user,target,limit=12):
    notes=service.store.consolidation_notes(user,limit=1000)
    return [n for n in notes if service.db.one("SELECT 1 FROM memory_l0 e JOIN memory_l0_records r ON r.episode_id=e.id WHERE e.user_id=? AND e.kind='message' AND e.source_id=? AND r.ingest_sequence<=?",(user,n['source_message'],target))][:limit]


def due(service,now=None):
    """Scheduler tick, not cache polling. A daily target never moves with new turns."""
    from .. import config
    from ..layered_memory import digest
    now=time.time() if now is None else now
    service.store.drain(limit=5000)
    service.db.execute('''INSERT OR IGNORE INTO memory_user_settings(user_id,timezone,d1_idle_seconds)
        SELECT user_id,?,300 FROM memory_active_registry WHERE latest_committed_sequence>0 OR memory_version>0 OR EXISTS(SELECT 1 FROM memory_l1 n WHERE n.user_id=memory_active_registry.user_id)''',(config.TIMEZONE,))
    jobs=[]
    for row in service.db.rows('''SELECT u.id,u.memory_version,r.*,s.enabled,s.timezone,s.d2_hour,
        l.next_light_at,l.daily_day,l.daily_target,l.deep_day
        FROM users u JOIN memory_active_registry r ON r.user_id=u.id
        JOIN memory_learning_cycles l ON l.user_id=u.id
        LEFT JOIN memory_user_settings s ON s.user_id=u.id
        WHERE (r.latest_committed_sequence>0 OR r.memory_version>0 OR EXISTS(SELECT 1 FROM memory_l1 n WHERE n.user_id=u.id))
        ORDER BY COALESCE(l.next_light_at,0),u.id'''):
        user=row['id']
        if row['lease_expires_at']>now:continue
        zone=ZoneInfo(row['timezone'] or config.TIMEZONE)
        local=datetime.fromtimestamp(now,zone);day=local.date().isoformat()
        hour=row['d2_hour'] if row['d2_hour'] is not None else 2
        manual=service.db.one("SELECT id FROM background_jobs WHERE user_id=? AND kind='memory_manual_d2' AND state='queued' ORDER BY next_at LIMIT 1",(user,))
        if row['enabled']==0 and not manual:continue
        daily=hour>=0 and local.hour>=hour and row['deep_day']!=day
        if daily and row['daily_day']!=day:
            service.db.execute('UPDATE memory_learning_cycles SET daily_day=?,daily_target=?,updated_at=? WHERE user_id=?',
                (day,row['latest_committed_sequence'],now,user))
            row['daily_target']=row['latest_committed_sequence']
        target=row['daily_target'] if daily else row['latest_committed_sequence']
        backlog=pending_through(service.db,user,target)
        embeddings=service.db.one('''SELECT n.id FROM memory_l1 n LEFT JOIN memory_l1_embeddings e ON e.note_id=n.id
            WHERE n.user_id=? AND n.status='active' AND (e.note_id IS NULL OR e.model!=?) LIMIT 1''',(user,config.MEMORY_EMBEDDING_MODEL))
        embeddings=embeddings and service.agents.client is not None and hasattr(service.agents.client,'embeddings')
        graphs=graph_pending(service,user,target)
        # Pending ingestion, not a chat-activity window, makes a user eligible.
        if backlog and (daily or manual or row['next_light_at']<=now) or embeddings and (daily or row['next_light_at']<=now) or graphs and not daily and row['next_light_at']<=now:
            stage='D1'
            sources=[(e['id'],e['payload']) for e in service.store.episodes(user,limit=1000) if service.db.one('SELECT ingest_sequence FROM memory_l0_records WHERE episode_id=?',(e['id'],))['ingest_sequence']<=target][:12]
            embedding_ids=service.db.rows("SELECT n.id,n.text FROM memory_l1 n LEFT JOIN memory_l1_embeddings e ON e.note_id=n.id WHERE n.user_id=? AND n.status='active' AND (e.note_id IS NULL OR e.model!=?) ORDER BY n.id LIMIT 32",(user,config.MEMORY_EMBEDDING_MODEL)) if embeddings else []
            key=digest([user,stage,row['memory_version'],service.store.ontology()['version'],sources,embedding_ids,[n['id'] for n in graphs]])
        elif daily or manual:
            # A completed daily target may coexist with newer incoming messages.
            # Those belong to the next D1 and do not starve this D2.
            stage='D2';key=manual['id'] if manual else digest([user,stage,day,target,row['memory_version'],[n['id'] for n in graphs]])
        else:continue
        if stage=='D1':
            key=retry_job(service.db,key,now)
            if key is None:continue
        else:
            old=service.db.one('SELECT state,attempts,completed FROM memory_dream_runs WHERE id=?',(key,))
            if old and (old['state']=='completed' or old['attempts']>=3 or old['state']=='failed' and old['completed']>now-300):continue
        jobs.append({'user_id':user,'stage':stage,'job_id':key,'through_sequence':target,'daily_day':day if daily else None})
        if len(jobs)>=20:break
    return jobs


def completed(c,user,stage,now=None):
    now=time.time() if now is None else now
    if stage=='D1':c.execute('UPDATE memory_learning_cycles SET next_light_at=?,updated_at=? WHERE user_id=?',(now+INTERVAL,now,user))
    else:
        row=c.execute('SELECT daily_day FROM memory_learning_cycles WHERE user_id=?',(user,)).fetchone()
        if row:c.execute('UPDATE memory_learning_cycles SET deep_day=?,updated_at=? WHERE user_id=?',(row[0],now,user))
