"""Transaction ledger and exact, source-linked D2 spending projections."""
import hashlib
import json
import random
import re
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from ..layered_memory import digest

CATEGORIES = {
    'dining': ('Bistro', 1200, 18000),
    'entertainment': ('Cinema', 1500, 15000),
    'airline': ('Airways', 18000, 140000),
    'hotel': ('Hotel', 10000, 90000),
    'groceries': ('Market', 2500, 22000),
    'clothing': ('Apparel', 3000, 35000),
    'real_estate': ('Property Services', 80000, 350000),
    'car': ('Auto Services', 3500, 75000),
    'electronics': ('Electronics', 5000, 180000),
    'furniture': ('Furniture', 12000, 200000),
    'kitchenware': ('Kitchen Store', 2000, 40000),
    'party_expenses': ('Party Supplies', 4000, 65000),
    'sports': ('Sports', 2000, 45000),
}


def migrate(db):
    """Make chat provenance optional, requiring explicit external provenance instead.

    SQLite's documented table rebuild preserves every row, index and trigger.
    Called at startup before accepting traffic; fails atomically on FK violations.
    """
    with db.connect() as c:
        if c.execute('SELECT 1 FROM memory_migrations WHERE version=4').fetchone(): return
        c.execute('PRAGMA foreign_keys=OFF')
        c.execute('BEGIN IMMEDIATE')
        try:
            if c.execute('SELECT 1 FROM memory_migrations WHERE version=4').fetchone():
                c.rollback();return
            schema=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='memory_l1'").fetchone()[0]
            triggers=[r[0] for r in c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND sql IS NOT NULL")]
            views=[(r[0],r[1]) for r in c.execute("SELECT name,sql FROM sqlite_master WHERE type='view' AND sql IS NOT NULL")]
            indexes=[r[0] for r in c.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='memory_l1' AND sql IS NOT NULL")]
            for r in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
                c.execute('DROP TRIGGER "'+r[0].replace('"','""')+'"')
            for name,_ in views:c.execute('DROP VIEW "'+name.replace('"','""')+'"')
            new=re.sub(r'CREATE TABLE (?:"memory_l1"|memory_l1)\s*\(', 'CREATE TABLE memory_l1_new(',schema,count=1).replace('source_message INTEGER NOT NULL', 'source_message INTEGER')
            c.execute(new)
            c.execute('INSERT INTO memory_l1_new SELECT * FROM memory_l1')
            c.execute('DROP TABLE memory_l1')
            c.execute('ALTER TABLE memory_l1_new RENAME TO memory_l1')
            for _,sql in views:c.execute(sql)
            for sql in indexes+triggers:c.execute(sql)
            statements=[
                '''CREATE TABLE synthetic_transaction_users(user_id TEXT PRIMARY KEY REFERENCES users(id), enabled INTEGER NOT NULL DEFAULT 1, seed_start TEXT NOT NULL, created REAL NOT NULL)''',
                '''CREATE TABLE synthetic_transaction_days(user_id TEXT NOT NULL REFERENCES users(id), day TEXT NOT NULL, created REAL NOT NULL, projected_at REAL, PRIMARY KEY(user_id,day))''',
                '''CREATE TABLE synthetic_transactions(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id), occurred_on TEXT NOT NULL, merchant TEXT NOT NULL, amount_minor INTEGER NOT NULL CHECK(amount_minor>0), currency TEXT NOT NULL CHECK(currency='USD'), category TEXT NOT NULL, synthetic INTEGER NOT NULL DEFAULT 1 CHECK(synthetic=1), generator_version INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL)''',
                'CREATE INDEX synthetic_transactions_user_date ON synthetic_transactions(user_id,occurred_on,category)',
                '''CREATE TABLE memory_transaction_sources(note_id TEXT PRIMARY KEY REFERENCES memory_l1(id) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id),period_start TEXT NOT NULL,period_end TEXT NOT NULL,category TEXT NOT NULL,transaction_ids TEXT NOT NULL,synthetic INTEGER NOT NULL CHECK(synthetic=1))''',
                '''CREATE TABLE synthetic_spending_summaries(user_id TEXT PRIMARY KEY REFERENCES users(id),text TEXT NOT NULL,note_ids TEXT NOT NULL,category_totals TEXT NOT NULL,updated REAL NOT NULL,synthetic INTEGER NOT NULL CHECK(synthetic=1))''',
            ]
            for sql in statements:c.execute(sql.replace('CREATE TABLE ', 'CREATE TABLE IF NOT EXISTS ',1).replace('CREATE INDEX ', 'CREATE INDEX IF NOT EXISTS ',1))
            if c.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Transaction migration foreign-key check failed')
            c.execute('INSERT INTO memory_migrations VALUES(4,?)',(time.time(),))
            c.commit()
        except BaseException:
            c.rollback();raise
        finally:c.execute('PRAGMA foreign_keys=ON')


class Transactions:
    def __init__(self,db):self.db=db

    def enable_all(self,days=30,now=None):
        if not 1<=days<=366:raise ValueError('Seed between 1 and 366 days')
        now=time.time() if now is None else now
        users=self.db.rows('SELECT id,username FROM users ORDER BY username')
        expected={f'user{i:02}' for i in range(1,26)}
        users=[u for u in users if u['username'] in expected]
        if {u['username'] for u in users}!=expected:raise ValueError('Expected all user01 through user25 accounts')
        results=[]
        for user in users:
            settings=self.db.one('SELECT timezone FROM memory_user_settings WHERE user_id=?',(user['id'],))
            from .. import config
            today=datetime.fromtimestamp(now,ZoneInfo(settings['timezone'] if settings else config.TIMEZONE)).date()
            start=today-timedelta(days=days-1)
            self.db.execute('INSERT OR IGNORE INTO transaction_users VALUES(?,1,?,?)',(user['id'],start.isoformat(),now))
            for offset in range(days):self.generate_day(user['id'],start+timedelta(days=offset),now)
            count=self.db.one('SELECT COUNT(*) n FROM transactions WHERE user_id=?',(user['id'],))['n']
            results.append({'user_id':user['id'],'transactions':count,'status':'awaiting_D2'})
        return {'users':len(results),'transactions':sum(r['transactions'] for r in results),'categories':list(CATEGORIES),'results':results}

    def ensure_ontology(self):
        from .ontology import OntologySchema
        from .storage import normalize_ontology
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM ontology_versions ORDER BY id DESC LIMIT 1').fetchone()
            schema=json.loads(row['schema_json'])
            additions={
                'SpendingCategory':{'description':'A transaction spending category; not an inferred preference.','properties':{}},
                'SpendingPeriod':{'description':'USD spending aggregate for an explicit date range.','properties':{'amount':'number','count':'number'}},
            }
            changed=False
            for name,definition in additions.items():
                if name not in schema['entities']:schema['entities'][name]=definition;changed=True
            for name,s,o in [('has_spending','Person','SpendingPeriod'),('spending_category','SpendingPeriod','SpendingCategory')]:
                if name not in schema['relationships']:
                    schema['relationships'][name]={'subjects':[s],'objects':[o]};changed=True
            if not changed:return row['id']
            OntologySchema.model_validate(schema)
            version=row['id']+1
            c.execute('INSERT INTO ontology_versions VALUES(?,?,?,?,?)',(version,row['id'],json.dumps(schema),time.time(),'spending-v1'))
            normalize_ontology(c,c.execute('SELECT * FROM ontology_versions WHERE id=?',(version,)).fetchone())
            return version

    def generate_day(self,user,day,now=None):
        now=time.time() if now is None else now
        day=day.isoformat() if isinstance(day,date) else date.fromisoformat(day).isoformat()
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if not c.execute('SELECT 1 FROM transaction_users WHERE user_id=? AND enabled=1',(user,)).fetchone():raise ValueError('Transaction generation not enabled for user')
            if not c.execute('INSERT OR IGNORE INTO transaction_days(user_id,day,created) VALUES(?,?,?)',(user,day,now)).rowcount:return 0
            rng=random.Random(hashlib.sha256((user+':'+day+':v1').encode()).digest())
            # Rotating first category guarantees coverage over a 30-day seed.
            categories=list(CATEGORIES);first=(date.fromisoformat(day).toordinal()+int(hashlib.sha256(user.encode()).hexdigest()[:8],16))%len(categories)
            chosen=[categories[first]]+rng.sample([x for x in categories if x!=categories[first]],rng.randint(1,3))
            for index,category in enumerate(chosen):
                merchant,low,high=CATEGORIES[category]
                # Keep the original generator identity stable across label migrations.
                c.execute('INSERT INTO transactions VALUES(?,?,?,?,?,?,?,1,?)',
                    (digest([user,day,index,'synthetic-v1']),user,day,merchant,rng.randint(low,high),'USD',category,now))
            return len(chosen)

    def _publish_memories(self,user,through,now=None):
        now=time.time() if now is None else now
        end=through if isinstance(through,date) else date.fromisoformat(through)
        start=end-timedelta(days=29)
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if not c.execute('SELECT 1 FROM transaction_users WHERE user_id=? AND enabled=1',(user,)).fetchone():raise ValueError('Transaction generation not enabled for user')
            rows=[dict(r) for r in c.execute('SELECT * FROM transactions WHERE user_id=? AND occurred_on BETWEEN ? AND ? ORDER BY occurred_on,id',(user,start.isoformat(),end.isoformat()))]
            if not rows:return {'user_id':user,'transactions':0}
            version=c.execute('SELECT MAX(id) FROM ontology_versions').fetchone()[0]
            totals={};note_ids=[]
            for category in CATEGORIES:
                group=[r for r in rows if r['category']==category]
                if not group:continue
                amount=sum(r['amount_minor'] for r in group);label=category.replace('_',' ')
                text=f'{start} to {end}: {label}: USD {amount/100:.2f} across {len(group)} transactions.'
                existing=c.execute('SELECT note_id FROM memory_transaction_sources WHERE user_id=? AND category=?',(user,category)).fetchone()
                nid=existing['note_id'] if existing else 'spending:'+digest([user,category])
                prior=c.execute('SELECT text,status FROM memory_l1 WHERE id=? AND user_id=?',(nid,user)).fetchone()
                if prior and prior['status']!='active':continue
                note_ids.append(nid);totals[category]={'amount_minor':amount,'count':len(group),'currency':'USD'}
                c.execute('''INSERT INTO memory_l1(id,user_id,kind,text,memory_key,source_message,evidence,confidence,created,updated)
                    VALUES(?,?,'event',?,?,NULL,?,1,?,?) ON CONFLICT(id) DO UPDATE SET text=excluded.text,evidence=excluded.evidence,updated=CASE WHEN memory_l1.text!=excluded.text THEN excluded.updated ELSE memory_l1.updated END''',
                    (nid,user,text,'spending.'+category,text,now,now))
                # Existing FTS schema has insert/delete hooks, so refresh updated text explicitly.
                if prior and prior['text']!=text:
                    c.execute('DELETE FROM memory_l1_fts WHERE note_id=?',(nid,));c.execute('INSERT INTO memory_l1_fts VALUES(?,?)',(nid,text))
                    c.execute('DELETE FROM memory_l1_embeddings WHERE note_id=?',(nid,))
                c.execute('INSERT OR REPLACE INTO memory_transaction_sources VALUES(?,?,?,?,?,?)',(nid,user,start.isoformat(),end.isoformat(),category,json.dumps([r['id'] for r in group])))
                c.execute("UPDATE memory_l1_metadata SET domain='spending',source_type='transactions',category=?,normalized_value=? WHERE note_id=?",(category,json.dumps(totals[category]),nid))
                def entity(kind,name,props):
                    prior=c.execute('SELECT id FROM memory_l2_entities WHERE user_id=? AND entity_type=? AND label=?',(user,kind,name)).fetchone()
                    eid=prior['id'] if prior else digest([user,kind,name.casefold()])
                    c.execute('INSERT OR IGNORE INTO memory_l2_entities VALUES(?,?,?,?,?,?)',(eid,user,kind,name,json.dumps(props),version))
                    if kind=='SpendingPeriod':c.execute('UPDATE memory_l2_entities SET properties=? WHERE id=? AND user_id=?',(json.dumps(props),eid,user))
                    return eid
                person=entity('Person','User',{})
                period=entity('SpendingPeriod',label+' spending',{'amount':amount/100,'count':len(group)})
                cat=entity('SpendingCategory',label,{})
                for subject,rel,obj in [(person,'has_spending',period),(period,'spending_category',cat)]:
                    prior_edge=c.execute('SELECT id FROM memory_l2_edges WHERE user_id=? AND subject_id=? AND relationship=? AND object_id=?',(user,subject,rel,obj)).fetchone()
                    eid=prior_edge['id'] if prior_edge else digest([user,subject,rel,obj,'spending'])
                    c.execute('INSERT INTO memory_l2_edges VALUES(?,?,?,?,?,?,1,?,NULL,?) ON CONFLICT(id) DO UPDATE SET properties=excluded.properties,valid_from=excluded.valid_from',
                        (eid,user,subject,rel,obj,json.dumps({'period_start':str(start),'period_end':str(end),'amount_minor':amount,'currency':'USD','count':len(group)}),now,version))
                    c.execute('INSERT OR IGNORE INTO memory_l2_evidence VALUES(?,?)',(eid,nid))
            represented=sum(v['count'] for v in totals.values())
            total=sum(v['amount_minor'] for v in totals.values());top=sorted(totals,key=lambda x:-totals[x]['amount_minor'])[:3]
            text=f'{start} to {end}, {represented} USD transactions totaling {total/100:.2f}. '+ 'Category totals: '+ '; '.join(k.replace('_',' ')+f" USD {v['amount_minor']/100:.2f} ({v['count']})" for k,v in totals.items())+'. Largest spending categories: '+', '.join(top)+'.'
            from .summaries import save_spending
            save_spending(c,user,text,note_ids,totals,now,'transactions:'+user+':'+str(end))
            c.execute('UPDATE transaction_days SET projected_at=? WHERE user_id=? AND day=?',(now,user,str(end)))
            c.execute('DELETE FROM memory_context_cache WHERE user_id=?',(user,))
            c.execute('UPDATE memory_active_registry SET context_version=context_version+1 WHERE user_id=?',(user,))
            return {'user_id':user,'transactions':represented,'notes':len(note_ids),'amount_minor':total}

    def due(self,now=None):
        now=time.time() if now is None else now
        from .. import config
        jobs=[]
        for row in self.db.rows('''SELECT t.user_id,s.timezone,s.d2_hour,s.enabled FROM transaction_users t LEFT JOIN memory_user_settings s ON s.user_id=t.user_id WHERE t.enabled=1'''):
            if row['enabled']==0:continue
            local=datetime.fromtimestamp(now,ZoneInfo(row['timezone'] or config.TIMEZONE))
            if local.hour<(row['d2_hour'] if row['d2_hour'] is not None and row['d2_hour']>=0 else 2):continue
            if self.db.one('SELECT 1 FROM memory_active_registry WHERE user_id=? AND lease_expires_at>?',(row['user_id'],now)):continue
            day=local.date().isoformat()
            if not self.db.one('SELECT 1 FROM transaction_days WHERE user_id=? AND day=? AND projected_at IS NOT NULL',(row['user_id'],day)):
                jobs.append({'user_id':row['user_id'],'stage':'D2_TRANSACTIONS','job_id':'transactions:'+row['user_id']+':'+day,'day':day})
        return jobs

    def run_daily(self,user,day):
        """D2 transaction phase; seeding never calls this memory-writing step."""
        from ..eval_capture import dream_snapshot,capture_event
        job='transactions:'+user+':'+day
        now=time.time()
        owner=self.db.one('SELECT memory_version FROM users WHERE id=?',(user,))
        if not owner:raise LookupError('Unknown owner')
        if self.db.one('SELECT 1 FROM memory_active_registry WHERE user_id=? AND lease_expires_at>?',(user,now)):return {'status':'deferred'}
        previous=self.db.one('SELECT state FROM memory_dream_runs WHERE id=? AND user_id=?',(job,user))
        if previous and previous['state']=='completed':return {'status':'already_completed','added':0}
        watermark=self.db.one('SELECT COALESCE(MAX(m.id),0) n FROM messages m JOIN sessions s ON s.id=m.session_id WHERE s.user_id=?',(user,))['n']
        self.db.execute("INSERT INTO memory_dream_runs VALUES(?,?,'D2_TRANSACTIONS','running',?,0,?,?,NULL,NULL,1) ON CONFLICT(id) DO UPDATE SET state='running',error=NULL,attempts=attempts+1",(job,user,owner['memory_version'],watermark,now))
        from .storage import StorageDesign
        storage=StorageDesign(self.db);lease=storage.acquire(user,job)
        dream_snapshot(self.db,user,'D2_TRANSACTIONS',job,'before')
        try:
            self.ensure_ontology()
            # A failed projection stays eligible; retries never duplicate ledger rows.
            added=self.generate_day(user,day)
            result={'status':'completed','added':added,**self._publish_memories(user,day)}
            self.db.execute("UPDATE memory_dream_runs SET state='completed',completed=? WHERE id=?",(time.time(),job))
            prior_d2=self.db.one("SELECT id FROM memory_dream_runs WHERE user_id=? AND stage='D2' AND state='completed' ORDER BY completed DESC LIMIT 1",(user,))
            if prior_d2:
                from .agent_memory import contribute
                contribute(self.db,user,prior_d2['id'])
            capture_event(user,job,'spending_consolidated',{'day':day,**result})
            return result
        except BaseException as exc:
            self.db.execute("UPDATE memory_dream_runs SET state='failed',completed=?,error=? WHERE id=?",(time.time(),type(exc).__name__,job))
            raise
        finally:
            self.db.execute('UPDATE memory_active_registry SET lease_owner=NULL,lease_expires_at=0 WHERE user_id=? AND lease_owner=? AND fencing_token=?',(user,job,lease))
            dream_snapshot(self.db,user,'D2_TRANSACTIONS',job,'after')


def main():
    import argparse
    parser=argparse.ArgumentParser(description='Seed transactions; D2 builds memories asynchronously.')
    parser.add_argument('command',choices=['seed','status'])
    parser.add_argument('--days',type=int,default=30)
    args=parser.parse_args()
    from ..db import Database
    db=Database()
    if args.command=='seed':
        result=Transactions(db).enable_all(args.days)
        print(json.dumps({k:v for k,v in result.items() if k!='results'}|{'memory_status':'awaiting_D2'}))
    else:
        print(json.dumps({'users':db.one('SELECT COUNT(*) n FROM transaction_users WHERE enabled=1')['n'],
            'transactions':db.one('SELECT COUNT(*) n FROM transactions')['n'],
            'l1_notes':db.one('SELECT COUNT(*) n FROM memory_transaction_sources')['n'],
            'l3_spending_summaries':db.one("SELECT COUNT(*) n FROM memory_l3_summaries WHERE domain='spending' AND summary_type='spending'")['n']}))


if __name__=='__main__':main()
