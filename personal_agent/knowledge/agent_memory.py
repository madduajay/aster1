"""Separate agent memory: thresholded, fixed-vocabulary aggregates, never user text."""
import hashlib
import json
import time

DOMAINS={'travel','dining','shopping','benefits','lifestyle','spending'}
MIN_USERS=3


def migrate(db):
    with db.connect() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS memory_agent_contributions(
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            tenant_id TEXT NOT NULL,run_id TEXT NOT NULL,source_revision INTEGER NOT NULL,
            payload_json TEXT NOT NULL,updated_at REAL NOT NULL)''')
        c.execute('''CREATE TABLE IF NOT EXISTS memory_agent_l1(
            tenant_id TEXT NOT NULL,agent TEXT NOT NULL,id TEXT NOT NULL,domain TEXT NOT NULL,
            text TEXT NOT NULL,support_users INTEGER NOT NULL,revision TEXT NOT NULL,updated_at REAL NOT NULL,
            PRIMARY KEY(tenant_id,agent,id))''')
        c.execute('''CREATE TABLE IF NOT EXISTS memory_agent_l2(
            tenant_id TEXT NOT NULL,agent TEXT NOT NULL,id TEXT NOT NULL,domain TEXT NOT NULL,
            subject TEXT NOT NULL,relationship TEXT NOT NULL,object TEXT NOT NULL,
            note_id TEXT NOT NULL,support_users INTEGER NOT NULL,revision TEXT NOT NULL,
            PRIMARY KEY(tenant_id,agent,id))''')
        c.execute('''CREATE TABLE IF NOT EXISTS memory_agent_l3(
            tenant_id TEXT NOT NULL,agent TEXT NOT NULL,summary TEXT NOT NULL,
            revision TEXT NOT NULL,updated_at REAL NOT NULL,PRIMARY KEY(tenant_id,agent))''')
        # Withdrawal invalidates shared results immediately. Rebuilds use only
        # completed D2 contributions; private identifiers never leave this table.
        for table in ['facts','memory_l1']:
            for event in ['UPDATE','DELETE']:
                row='old' if event=='DELETE' else 'new'
                changed=' AND (old.text IS NOT new.text OR old.status IS NOT new.status OR old.evidence IS NOT new.evidence)' if event=='UPDATE' else ''
                c.execute(f'''CREATE TRIGGER IF NOT EXISTS agent_withdraw_{table}_{event.lower()}
                    AFTER {event} ON {table} WHEN EXISTS(SELECT 1 FROM memory_agent_contributions WHERE user_id={row}.user_id){changed}
                    BEGIN DELETE FROM memory_agent_contributions WHERE user_id={row}.user_id;
                    DELETE FROM memory_agent_l1; DELETE FROM memory_agent_l2; DELETE FROM memory_agent_l3;
                    DELETE FROM memory_context_cache;
                    UPDATE memory_active_registry SET context_version=context_version+1; END''')
        c.execute('''CREATE TRIGGER IF NOT EXISTS agent_withdraw_settings AFTER UPDATE OF enabled ON memory_user_settings
            WHEN new.enabled=0 BEGIN DELETE FROM memory_agent_contributions WHERE user_id=new.user_id;
            DELETE FROM memory_agent_l1; DELETE FROM memory_agent_l2; DELETE FROM memory_agent_l3;
            DELETE FROM memory_context_cache; UPDATE memory_active_registry SET context_version=context_version+1; END''')


def contribute(db,user,run):
    """Called inside the user D2 publication transaction via the database facade."""
    with db.connect() as c:
        owner=c.execute('SELECT * FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()
        job=c.execute("SELECT state FROM memory_dream_runs WHERE id=? AND user_id=? AND stage='D2'",(run,user)).fetchone()
        settings=c.execute('SELECT enabled FROM memory_user_settings WHERE user_id=?',(user,)).fetchone()
        if not job or job['state']!='completed' or settings and not settings[0]:return
        # Only category presence from all three private layers is exported. No
        # names, amounts, labels, quotes, user IDs, or arbitrary model text.
        note_domains={r[0] for r in c.execute('''SELECT DISTINCT m.domain FROM memory_l1 n JOIN memory_l1_metadata m ON m.note_id=n.id
            WHERE n.user_id=? AND n.status='active' ''',(user,))}&DOMAINS
        graph_domains={r[0] for r in c.execute('''SELECT DISTINCT m.domain FROM memory_l2_edges e
            JOIN memory_l2_evidence v ON v.edge_id=e.id JOIN memory_l1_metadata m ON m.note_id=v.note_id
            WHERE e.user_id=? AND e.valid_until IS NULL''',(user,))}&DOMAINS
        profile_domains={r[0] for r in c.execute('''SELECT DISTINCT m.domain FROM memory_l3 p
            JOIN json_each(p.note_ids) x JOIN memory_l1_metadata m ON m.note_id=x.value WHERE p.user_id=?
            UNION SELECT DISTINCT s.domain FROM memory_l3_summaries s WHERE s.user_id=? AND s.status='active' ''',(user,user))}&DOMAINS
        payload={d:{'l1':True,'l2':d in graph_domains,'l3':d in profile_domains} for d in sorted(note_domains)}
        c.execute('''INSERT INTO memory_agent_contributions VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
            tenant_id=excluded.tenant_id,run_id=excluded.run_id,source_revision=excluded.source_revision,payload_json=excluded.payload_json,updated_at=excluded.updated_at''',
            (user,owner['tenant_id'],run,owner['memory_version'],json.dumps(payload),time.time()))
        rebuild(c,owner['tenant_id'])


def rebuild(c,tenant):
    rows=c.execute('''SELECT a.payload_json FROM memory_agent_contributions a JOIN users u ON u.id=a.user_id
        LEFT JOIN memory_user_settings s ON s.user_id=u.id
        WHERE a.tenant_id=? AND a.source_revision=u.memory_version AND COALESCE(s.enabled,1)=1''',(tenant,)).fetchall()
    patterns=[]
    for domain in sorted(DOMAINS):
        supporters=sum(bool(json.loads(r[0]).get(domain,{}).get('l1') and json.loads(r[0]).get(domain,{}).get('l2') and json.loads(r[0]).get(domain,{}).get('l3')) for r in rows)
        if supporters>=MIN_USERS:
            patterns.append((domain,supporters,f'Aggregate observation: {domain} is a recurring memory domain across multiple users’ source-backed notes, relationships and summaries. This is not a preference of the current user.'))
    revision=hashlib.sha256(json.dumps(patterns).encode()).hexdigest();now=time.time()
    prior=c.execute("SELECT revision FROM memory_agent_l3 WHERE tenant_id=? AND agent='aster'",(tenant,)).fetchone()
    if prior and prior[0]==revision:return
    for table in ['memory_agent_l1','memory_agent_l2','memory_agent_l3']:c.execute('DELETE FROM '+table+" WHERE tenant_id=? AND agent='aster'",(tenant,))
    for domain,support,text in patterns:
        nid='aggregate:'+domain
        c.execute("INSERT INTO memory_agent_l1 VALUES(?,?,?,?,?,?,?,?)",(tenant,'aster',nid,domain,text,support,revision,now))
        c.execute("INSERT INTO memory_agent_l2 VALUES(?,?,?,?,?,?,?,?,?,?)",(tenant,'aster','edge:'+domain,domain,'Aster','observes_workflow',domain,nid,support,revision))
    c.execute("INSERT INTO memory_agent_l3 VALUES(?,'aster',?,?,?)",(tenant,'\n'.join(p[2] for p in patterns),revision,now))
    c.execute('DELETE FROM memory_context_cache WHERE user_id IN (SELECT user_id FROM memory_active_registry WHERE tenant_id=?)',(tenant,))
    c.execute('UPDATE memory_active_registry SET context_version=context_version+1 WHERE tenant_id=?',(tenant,))


def retrieve(db,user,query):
    from .storage import domain_for
    from .spending import spending_topic
    domain='spending' if spending_topic(query) else domain_for(query)
    owner=db.one('SELECT tenant_id FROM memory_active_registry WHERE user_id=?',(user,))
    if not owner:return None
    notes=db.rows("SELECT id,text,domain,revision FROM memory_agent_l1 WHERE tenant_id=? AND agent='aster' AND domain=?",(owner['tenant_id'],domain))
    if not notes:return None
    edges=db.rows("SELECT subject,relationship,object,note_id FROM memory_agent_l2 WHERE tenant_id=? AND agent='aster' AND domain=?",(owner['tenant_id'],domain))
    return {'scope':'shared_aggregate','agent':'aster','notes':notes,'graph':edges,
        'profile':'\n'.join(n['text'] for n in notes),'interpretation':'Aggregate workflow observations only; never evidence of this user’s preferences or authorization.'}


def inspect(db,tenant='aster'):
    return {'scope':'de_identified_agent_memory','agent':'aster','minimum_support_users':MIN_USERS,
        'notes':db.rows("SELECT id,domain,text,support_users,revision,updated_at FROM memory_agent_l1 WHERE tenant_id=? AND agent='aster' ORDER BY domain",(tenant,)),
        'graph':db.rows("SELECT subject,relationship,object,note_id,support_users FROM memory_agent_l2 WHERE tenant_id=? AND agent='aster' ORDER BY domain",(tenant,)),
        'profile':db.one("SELECT summary,revision,updated_at FROM memory_agent_l3 WHERE tenant_id=? AND agent='aster'",(tenant,)),
        'method':'Deterministic fixed-vocabulary aggregates of completed user D2 snapshots; no private text or user identifiers are published.'}
