"""Owner-requested dining/travel histories with cited, idempotent memory projection.

Authored history is ordinary conversation data in the UI. Its origin and lack of
external execution remain explicit in the import ledger, separate from real runs.
"""
import json
import time
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from .. import config
from ..layered_memory import MemoryStore,digest
from .publication import PublishingDatabase
from .storage import StorageDesign,worker_lease

DATASET='dining-travel-history-v1'
PAIRS=[('Indian','Thai'),('Italian','French'),('Japanese','Korean'),('Greek','Lebanese'),('Mexican','Peruvian'),
 ('Spanish','Portuguese'),('Vietnamese','Thai'),('Turkish','Greek'),('Chinese','Malaysian'),('French','Japanese'),
 ('Indian','Mediterranean'),('Korean','Vietnamese'),('Italian','Spanish'),('Lebanese','Persian'),('Peruvian','Japanese'),
 ('Thai','Indonesian'),('Portuguese','Italian'),('Mexican','Spanish'),('Greek','Italian'),('French','Mediterranean'),
 ('Japanese','Thai'),('Indian','Vietnamese'),('Turkish','Lebanese'),('Korean','Chinese'),('Spanish','French')]
CITIES=['New York','San Francisco','Chicago','Miami','Boston','Seattle','Austin','San Diego','Washington DC','Los Angeles']
AREAS=[('West Village','SoHo'),('Marina District','Hayes Valley'),('West Loop','River North'),('Coconut Grove','South Beach'),
 ('Back Bay','North End'),('Capitol Hill','Ballard'),('South Congress','East Austin'),('Little Italy','La Jolla'),
 ('Georgetown','Dupont Circle'),('Silver Lake','Santa Monica')]
VIBES=['quiet romantic dining rooms','lively rooftop terraces','relaxed garden patios','intimate chef counters','airy waterfront dining rooms']
BRANDS=['Marriott','Hyatt','Hilton','Accor','IHG']
STYLES=['romantic sea-view rooms and easy beach access','walkable boutique hotels near art museums',
 'quiet resorts near hiking trails','urban hotels with a spa','waterfront hotels near local restaurants']
DESTINATIONS=[('Kyoto','Lisbon','Honolulu'),('Paris','Florence','Nice'),('Tokyo','Seoul','Singapore'),
 ('Athens','Istanbul','Beirut'),('Mexico City','Lima','Barcelona'),('Porto','Madrid','Seville'),
 ('Hanoi','Bangkok','Bali'),('Copenhagen','Stockholm','Reykjavik'),('Vancouver','Zurich','Vienna'),('Cape Town','Marrakesh','Rome')]
VENUES=['Juniper Table','Saffron Courtyard','Lotus Lantern','Cedar Kitchen','Olive Terrace','Copper Fig']
HOTELS=['Azure Cove Retreat','Harbor House','Garden Lane Hotel','The Linden Residence','Coastal Pavilion','Hilltop Atelier']
DINING_CATEGORIES={
 'service':['seasonal a la carte menus','chef-counter tasting menus','small plates for sharing','casual neighborhood bistros','interactive open-kitchen counters'],
 'seating':['a quiet corner table','a sheltered outdoor patio','a window table','comfortable booth seating','a garden terrace'],
 'occasion':['romantic occasions','social meals with friends','celebrations with a small group','relaxed solo lunches','leisurely weekend brunches'],
 'price_style':['good-value independent restaurants','occasional upscale tasting menus','midrange neighborhood favorites','casual places with exceptional food','a mix of casual lunches and special dinners'],
 'beverages':['creative alcohol-free drinks','specialty tea pairings','well-made coffee','fresh citrus drinks','seasonal sparkling fruit drinks'],
 'dessert':['fruit-based desserts','dark chocolate desserts','not-too-sweet pastries','gelato and sorbet','a small shared dessert'],
 'ingredients':['seasonal local produce','regional cooking traditions','vegetable-forward dishes','fresh seafood options','house-made breads and noodles'],
 'getting_there':['a short walk from the neighborhood','easy public transport access','a straightforward rideshare pickup','a meal near a park or waterfront walk','several dining options within walking distance'],
 'booking_style':['flexible cancellation','reliable online availability','a clear menu before booking','a reservation with minimal waiting','advance bookings for popular venues'],
}
TRAVEL_CATEGORIES={
 'room':['a private balcony','a quiet high-floor room','a spacious room with a sitting area','an ocean-facing room where available','a bright room overlooking a garden'],
 'amenities':['a pool and breakfast','a spa and a good gym','fast Wi-Fi and a quiet lounge','a garden and an on-site cafe','a rooftop terrace and breakfast'],
 'seat':['an aisle seat','a window seat','extra legroom','a seat toward the front of the cabin','an aisle seat away from the busiest galley'],
 'ground_transport':['rail links from the airport','a prearranged airport transfer','walkable hotel locations','simple taxi access','public transport with clear directions'],
 'season':['spring shoulder-season trips','autumn city breaks','warm winter coastal escapes','summer mountain trips','less crowded periods outside major holidays'],
 'duration':['four-night city breaks','week-long stays with one hotel base','slow ten-day trips','three-night weekend escapes','two-city trips with several nights in each'],
 'activities':['food markets and cooking classes','art museums and architecture walks','coastal walks and scenic day trips','gardens and cultural neighborhoods','local design shops and small-group tours'],
 'planning':['one main activity per day','a flexible itinerary with free afternoons','an early start followed by relaxed evenings','a balance of guided visits and independent exploring','short travel days between destinations'],
 'party_size':['two travelers','one traveler','three travelers','four travelers','two travelers'],
 'rooms':['one hotel room','one hotel room','one hotel room','two hotel rooms','one hotel room'],
 'booking_terms':['flexible hotel cancellation','breakfast included in the room rate','clear baggage rules','transparent resort fees','a refundable option when practical'],
}


def persona(username):
    index=int(username.removeprefix('user'))-1
    if username!=f'user{index+1:02}' or not 0<=index<25:raise ValueError('History is limited to user01 through user25')
    city=index%len(CITIES);result={'cuisines':PAIRS[index],'city':CITIES[city],'areas':AREAS[city],
        'vibe':VIBES[index%5],'brand':BRANDS[index%5],'style':STYLES[index%5],
        'destinations':DESTINATIONS[index%10],'stars':'five-star' if index%3!=1 else 'four-star',
        'spice':['medium','mild','bold'][index%3],'pace':['relaxed','culture-focused','food-focused','outdoors-focused','walkable'][index%5],
        'time':['7 pm','6:30 pm','8 pm','7:30 pm','11:30 am'][index%5],
        'party':['two','four','three','six','two'][index%5],
        'cabin':['premium economy','economy','business class','premium economy','extra-legroom economy'][index%5],
        'dining_categories':{k:values[(index+j)%len(values)] for j,(k,values) in enumerate(DINING_CATEGORIES.items())},
        'travel_categories':{k:values[(index+2*j)%len(values)] for j,(k,values) in enumerate(TRAVEL_CATEGORIES.items())}}
    result['travel_categories']['rooms']='two hotel rooms' if result['travel_categories']['party_size']=='four travelers' else 'one hotel room'
    return result


def preference(text,key,labels):return {'text':text,'key':key,'kind':'preference','durable':True,'labels':labels}


def build_history(username,as_of):
    """32 chats with varied dated messages per account, spanning roughly one year."""
    as_of=date.fromisoformat(as_of) if isinstance(as_of,str) else as_of
    p=persona(username);a,b=p['cuisines'];area,other=p['areas'];d1,d2,d3=p['destinations']
    prefs=[
      ('dining',f'I prefer {a} and {b} cuisines, vegetarian-friendly menus and {p["spice"]} spice.',
       preference(f'User prefers {a} and {b} cuisines, vegetarian-friendly menus and {p["spice"]} spice.','preference.dining.cuisine',[a,b,'vegetarian-friendly menus',p['spice']+' spice'])),
      ('dining',f'For dining, I prefer {area} and {other} in {p["city"]}, with {p["vibe"]}.',
       preference(f'User prefers dining in {area} and {other}, {p["city"]}, with {p["vibe"]}.','preference.dining.atmosphere',[area,other,p['vibe']])),
      ('dining',f'For restaurant reservations, I prefer dining around {p["time"]}, a table for {p["party"]} and clear cancellation terms.',
       preference(f'User prefers dining around {p["time"]}, a table for {p["party"]} and clear restaurant cancellation terms.','preference.dining.reservations',[f'dining around {p["time"]}',f'a table for {p["party"]}','clear cancellation terms'])),
      ('travel',f'For hotels, I prefer {p["stars"]} {p["brand"]} properties, {p["style"]}.',
       preference(f'User prefers {p["stars"]} {p["brand"]} hotels, {p["style"]}.','preference.travel.hotels',[p['brand'],p['stars'],p['style']])),
      ('travel',f'I prefer nonstop flights, {p["cabin"]}, {p["pace"]} itineraries and local food or art experiences.',
       preference(f'User prefers nonstop flights, {p["cabin"]}, {p["pace"]} travel itineraries and local food or art experiences.','preference.travel.style',['nonstop flights',p['cabin'],p['pace']+' itineraries','local food or art experiences'])),
      ('travel',f'My travel wish list includes {d1}, {d2} and {d3}; I enjoy warm coastal breaks and cultural city trips.',
       preference(f'User lists {d1}, {d2} and {d3} as travel wishes and enjoys warm coastal breaks and cultural city trips.','preference.travel.destinations',['warm coastal breaks','cultural city trips']))]
    for domain in ('dining','travel'):
        for category,value in p[domain+'_categories'].items():
            content=f'For {domain}, I prefer {value}.'
            prefs.append((domain,content,preference(f'User prefers {value} for {domain}.',f'preference.{domain}.{category}',[value])))
    chats=[]
    for domain in ('dining','travel'):
        messages=[]
        for category,content,n in prefs:
            if category==domain:
                if n['key']=='preference.travel.destinations':n['goals']=list(p['destinations'])
                messages.extend([{'role':'user','text':content,'notes':[n]},
                {'role':'assistant','text':'I will use these stated preferences when helping with '+domain+'.','notes':[]}])
        chats.append({'domain':domain,'title':domain.title()+' preferences','day':(as_of-timedelta(days=2)).isoformat(),'messages':messages})
    for index in range(30):
        day=as_of-timedelta(days=10+index*12);occasion=['a relaxed meal','a birthday meal','a weekend outing','a catch-up with friends','an anniversary meal'][index%5]
        if index%2==0:
            venue=VENUES[(index//2+int(username[-2:]))%len(VENUES)];cuisine=p['cuisines'][(index//2)%2];neighborhood=p['areas'][(index//2)%2]
            contents=[
                (f'Find {cuisine} restaurants in {neighborhood}, {p["city"]}, for {occasion}. I want {p["vibe"]} and vegetarian-friendly choices.',
                 'plan','history.dining.request',f'User requested {cuisine} dining in {neighborhood}, {p["city"]}, with {p["vibe"]} and vegetarian-friendly choices.'),
                (f'Compare {venue} with the other options in {neighborhood}. I care about the atmosphere, menu variety, comfortable seating and getting there easily.',
                 'plan','history.dining.compare',f'User compared {venue} in {neighborhood}, considering atmosphere, menu variety, comfortable seating and access.'),
                (f'I booked {venue} in {p["city"]} for {(day+timedelta(days=1)).isoformat()} at {p["time"]} for {p["party"]}. My later feedback: I liked the {cuisine} menu and {p["vibe"]}; I would consider this restaurant again.',
                 'preference','history.dining.feedback',f'User reported a dining booking at {venue} and liked its {cuisine} menu and {p["vibe"]}; this is historical feedback, not a current reservation.')]
            title=f'{cuisine} dining in {neighborhood}';domain='dining'
        else:
            city=p['destinations'][(index//2)%3];hotel=HOTELS[(index//2+int(username[-2:]))%len(HOTELS)]
            coastal={'Honolulu','Nice','Singapore','Athens','Barcelona','Lima','Porto','Cape Town','Copenhagen','Stockholm','Vancouver','Bali','Beirut'}
            setting=p['style'] if city in coastal or not any(w in p['style'] for w in ('sea-view','beach','waterfront')) else 'quiet rooms in a walkable cultural neighborhood'
            contents=[
                (f'Help me plan a trip to {city}. Compare {p["stars"]} hotels with {setting}, suitable for a {p["pace"]} stay.',
                 'plan','history.travel.request',f'User requested a {city} trip with {p["stars"]} hotels, {setting} and a {p["pace"]} itinerary.'),
                (f'Compare {hotel} in {city} with other hotels. I want a comfortable room, breakfast, straightforward airport transfers and flexible cancellation. Include local food and cultural activities.',
                 'plan','history.travel.compare',f'User compared {hotel} in {city}, prioritizing comfort, breakfast, airport transfers, flexible cancellation and local food/culture.'),
                (f'I booked {hotel} in {city} for {(day+timedelta(days=3)).isoformat()} through {(day+timedelta(days=6)).isoformat()}. My later feedback: I liked the {p["pace"]} pace and {setting}; I would consider a similar hotel again.',
                 'preference','history.travel.feedback',f'User reported a historical hotel booking at {hotel} in {city} and liked the {p["pace"]} pace and {setting}; this is feedback, not a current booking.')]
            title=f'{city} hotels and itinerary';domain='travel'
        messages=[]
        for j,(content,kind,key,text) in enumerate(contents):
            note={'text':text,'kind':kind,'key':key,'durable':False,'labels':[]}
            annotations=[note]
            if j==2:
                note['labels']=[venue] if domain=='dining' else [hotel]
                note['city']=p['city'] if domain=='dining' else city
                note['text']=f'User liked {venue}, its {cuisine} menu and {p["vibe"]} after a past dining experience.' if domain=='dining' else f'User liked {hotel} in {city}, the {p["pace"]} pace and {setting} after a past hotel stay.'
                annotations.append({'text':f'User reported a past {domain} booking: '+content.split('My later feedback:')[0].strip(),
                    'key':f'history.{domain}.booking','kind':'event','durable':False,'labels':[],
                    'reservation_at':venue if domain=='dining' else hotel,'reservation_label':content.split('I booked ',1)[1].split('. My later feedback:',1)[0][:160],'reservation_type':'Restaurant' if domain=='dining' else 'Hotel'})
            messages.extend([{'role':'user','text':content,'notes':annotations},
                {'role':'assistant','text':['Here are options matching the stated requirements.','The comparison considers the requested features and location.','Your reported booking and feedback are noted as past conversation history.'][j],'notes':[]}])
        chats.append({'domain':domain,'title':title,'day':day.isoformat(),'messages':messages})
    return chats


def migrate(db):
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS interaction_history_imports(
          user_id TEXT NOT NULL REFERENCES users(id),batch_id TEXT NOT NULL,version INTEGER NOT NULL,
          origin TEXT NOT NULL,as_of TEXT NOT NULL,state TEXT NOT NULL,stats_json TEXT NOT NULL,created REAL NOT NULL,
          PRIMARY KEY(user_id,batch_id));
        CREATE TABLE IF NOT EXISTS interaction_history_sessions(
          session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,user_id TEXT NOT NULL,
          batch_id TEXT NOT NULL,domain TEXT NOT NULL,ordinal INTEGER NOT NULL,
          FOREIGN KEY(user_id,batch_id) REFERENCES interaction_history_imports(user_id,batch_id));
        CREATE TABLE IF NOT EXISTS interaction_history_sources(
          message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,user_id TEXT NOT NULL,
          batch_id TEXT NOT NULL,annotations TEXT NOT NULL,note_ids TEXT NOT NULL DEFAULT '[]',projected_at REAL,
          FOREIGN KEY(user_id,batch_id) REFERENCES interaction_history_imports(user_id,batch_id));
        CREATE INDEX IF NOT EXISTS interaction_history_pending ON interaction_history_sources(user_id,batch_id,projected_at,message_id);
        ''')


class InteractionHistory:
    def __init__(self,kernel):self.kernel=kernel;self.db=kernel.db

    def seed(self,user,as_of,batch_id=DATASET):
        if batch_id!=DATASET:raise ValueError('Unknown history dataset')
        self.kernel.repository.owner(user);name=self.db.one('SELECT username FROM users WHERE id=?',(user,))['username']
        chats=build_history(name,as_of);migrate(self.db)
        prior=self.db.one('SELECT as_of FROM interaction_history_imports WHERE user_id=? AND batch_id=?',(user,batch_id))
        if prior:
            if prior['as_of']!=str(as_of):raise ValueError('This history batch already has a different date')
            return self.status(user,batch_id)
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('INSERT INTO interaction_history_imports VALUES(?,?,1,?,?,?,\'{}\',?)',(user,batch_id,'authored_history',str(as_of),'imported',time.time()))
            facade=PublishingDatabase(self.db,c);store=MemoryStore(facade)
            for ordinal,chat in enumerate(chats):
                sid='history:'+digest([user,batch_id,ordinal])[:40]
                at=datetime.combine(date.fromisoformat(chat['day']),datetime.min.time(),ZoneInfo(config.TIMEZONE)).replace(hour=12).timestamp()
                c.execute('INSERT INTO sessions(id,user_id,title,created) VALUES(?,?,?,?)',(sid,user,chat['title'],at))
                c.execute('INSERT INTO interaction_history_sessions VALUES(?,?,?,?,?)',(sid,user,batch_id,chat['domain'],ordinal))
                for index,message in enumerate(chat['messages']):
                    feedback_offset=7*86400 if ordinal>=2 and index>=4 else 0
                    mid=c.execute('INSERT INTO messages(session_id,role,content,created) VALUES(?,?,?,?)',(sid,message['role'],message['text'],at+feedback_offset+index*90)).lastrowid
                    c.execute('INSERT INTO interaction_history_sources(message_id,user_id,batch_id,annotations) VALUES(?,?,?,?)',(mid,user,batch_id,json.dumps(message['notes'])))
                    store.ingest_message(user,sid,mid)
        return self.status(user,batch_id)

    def project(self,user,batch_id=DATASET):
        self.kernel.repository.owner(user);migrate(self.db)
        pending=self.db.rows('SELECT h.*,e.id episode FROM interaction_history_sources h JOIN memory_l0 e ON e.kind=\'message\' AND e.source_id=h.message_id WHERE h.user_id=? AND h.batch_id=? AND h.projected_at IS NULL ORDER BY h.message_id',(user,batch_id))
        storage=StorageDesign(self.db)
        for offset in range(0,len(pending),12):
            group=pending[offset:offset+12];job='history-projection:'+digest([user,batch_id,[r['message_id'] for r in group]])
            self.kernel.repository.store.snapshot(user,'D1',job,episode_ids=[r['episode'] for r in group])
            lease=storage.acquire(user,job);token=worker_lease.set((job,lease))
            try:
                with self.db.connect() as c:
                    c.execute('BEGIN IMMEDIATE');facade=PublishingDatabase(self.db,c);store=MemoryStore(facade)
                    for source in group:
                        message=c.execute('SELECT content FROM messages WHERE id=?',(source['message_id'],)).fetchone()[0];ids=[]
                        for n in json.loads(source['annotations']):
                            nid=store.save_note(user,job,dict(text=n['text'],source_message=source['message_id'],evidence=message,kind=n['kind'],
                                memory_key=n['key'],durable=n['durable'],confidence=.99,subject='user',sensitivity='ordinary',
                                durability_reason='Explicit enduring self-declaration in the owned history source.' if n['durable'] else ''))
                            ids.append(nid)
                            for label in n['labels']:
                                etype='Restaurant' if n['key']=='history.dining.feedback' else 'Hotel' if n['key']=='history.travel.feedback' else 'HotelBrand' if n['key']=='preference.travel.hotels' and label in BRANDS else 'Preference'
                                store.save_edge(user,job,{'subject':{'entity_type':'Person','label':'User'},'relationship':'prefers',
                                    'object':{'entity_type':etype,'label':label},'note_ids':[nid],'confidence':.99})
                                if n.get('city'):
                                    store.save_edge(user,job,{'subject':{'entity_type':etype,'label':label},'relationship':'located_in',
                                        'object':{'entity_type':'City','label':n['city']},'note_ids':[nid],'confidence':.99})
                            for city in n.get('goals',[]):
                                store.save_edge(user,job,{'subject':{'entity_type':'Person','label':'User'},'relationship':'has_goal',
                                    'object':{'entity_type':'Goal','label':city},'note_ids':[nid],'confidence':.99})
                            if n.get('reservation_at'):
                                store.save_edge(user,job,{'subject':{'entity_type':'Reservation','label':n['reservation_label']},'relationship':'reservation_at',
                                    'object':{'entity_type':n['reservation_type'],'label':n['reservation_at']},'note_ids':[nid],'confidence':.99})
                            store.review_graph_note(user,job,nid,'linked' if n['labels'] or n.get('goals') or n.get('reservation_at') else 'skipped','Structured source annotation projected; event/plan context is retained without inferring an additional permanent preference.')
                        store.review_episode(user,job,source['episode'],ids,category='interaction_history',reason='Validated source-annotated history projection; no model extraction or external action was executed.')
                        c.execute('UPDATE interaction_history_sources SET note_ids=?,projected_at=? WHERE message_id=? AND user_id=?',(json.dumps(ids),time.time(),source['message_id'],user))
                    c.execute("UPDATE memory_dream_runs SET state='completed',completed=?,memory_version=(SELECT memory_version FROM users WHERE id=?) WHERE id=?",(time.time(),user,job))
                    StorageDesign.complete(c,user,job)
            except BaseException as exc:
                storage.release_failed(user,job,lease,type(exc).__name__);raise
            finally:worker_lease.reset(token)
        self.db.execute("UPDATE interaction_history_imports SET state='projected' WHERE user_id=? AND batch_id=?",(user,batch_id))
        return self.status(user,batch_id)

    def status(self,user,batch_id=DATASET):
        self.kernel.repository.owner(user);migrate(self.db)
        return {'batch_id':batch_id,'user_id':user,'origin':'authored_history','external_actions':0,
            'sessions':self.db.one('SELECT COUNT(*) n FROM interaction_history_sessions WHERE user_id=? AND batch_id=?',(user,batch_id))['n'],
            'messages':self.db.one('SELECT COUNT(*) n FROM interaction_history_sources WHERE user_id=? AND batch_id=?',(user,batch_id))['n'],
            'pending':self.db.one('SELECT COUNT(*) n FROM interaction_history_sources WHERE user_id=? AND batch_id=? AND projected_at IS NULL',(user,batch_id))['n'],
            'notes':self.db.one('SELECT COUNT(DISTINCT x.value) n FROM interaction_history_sources h,json_each(h.note_ids) x WHERE h.user_id=? AND h.batch_id=?',(user,batch_id))['n']}

    async def embed(self,user,batch_id=DATASET):
        self.kernel.repository.owner(user);migrate(self.db)
        ids=[r['note_id'] for r in self.db.rows('SELECT DISTINCT x.value note_id FROM interaction_history_sources h,json_each(h.note_ids) x WHERE h.user_id=? AND h.batch_id=?',(user,batch_id))]
        job='history-embeddings:'+digest([user,batch_id,self.kernel.repository.store.user(user)['memory_version']])
        prior=self.db.one('SELECT state FROM memory_dream_runs WHERE id=?',(job,))
        if prior and prior['state']=='completed':return {'embedded':0,'note_ids':len(ids),'already_completed':True}
        self.kernel.repository.store.snapshot(user,'D1',job,episode_ids=[])
        storage=StorageDesign(self.db);lease=storage.acquire(user,job);token=worker_lease.set((job,lease));count=0
        try:
            for _ in range(32):
                added=await self.kernel.agents.embed(user,job,note_ids=ids)
                count+=added
                if not added:break
            with self.db.connect() as c:
                c.execute('BEGIN IMMEDIATE')
                c.execute("UPDATE memory_dream_runs SET state='completed',completed=? WHERE id=?",(time.time(),job))
                StorageDesign.complete(c,user,job)
            return {'embedded':count,'note_ids':len(ids)}
        except BaseException as exc:
            storage.release_failed(user,job,lease,type(exc).__name__);raise
        finally:worker_lease.reset(token)
