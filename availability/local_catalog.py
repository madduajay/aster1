"""Large, reproducible local demonstration inventory. No external lookups."""
import hashlib
import json
import re
import sqlite3
from datetime import date,timedelta
from pathlib import Path

from .catalog_cities import cities

VERSION='local-catalog-v1'
CUISINES=['Indian','South Indian','North Indian','Hyderabadi','Punjabi','Keralan','Bengali',
    'Italian','French','Japanese','Sushi','Korean','Thai','Vietnamese','Chinese','Sichuan',
    'Cantonese','Mexican','Peruvian','Brazilian','Spanish','Portuguese','Greek','Turkish',
    'Lebanese','Persian','Ethiopian','Moroccan','Caribbean','American','Seafood','Mediterranean']
VIBES=['romantic','quiet','lively','family friendly','rooftop','waterfront','cozy','modern',
    'casual','fine dining','live music','garden','date night','business dining','tasting menu','outdoor']
NEIGHBORHOODS=['Downtown','Old Town','Arts District','Garden Quarter','Waterfront','Uptown','Market District','Historic Center']
BRANDS=['Marriott','Hyatt','Hilton','Four Seasons','Ritz-Carlton','St. Regis','Mandarin Oriental',
    'InterContinental','Fairmont','Westin','Waldorf Astoria','Kimpton','Sofitel','Independent']
AMENITIES=['swimming_pool','spa','gym','restaurant','rooftop','beach_access','sea_view',
    'family_rooms','accessible_rooms','airport_transfer','club_lounge','romantic','parking','kitchen']
ACTIVITIES=['Museum','Art Gallery','Botanical Garden','Theater','Live Music Club','Comedy Club',
    'Food Market','City Walking Tour','Historic Landmark','Aquarium','Observation Deck','Adventure Park',
    'Cooking Class','Craft Workshop','River Cruise','Wellness Studio','Hiking Trail','Beach Club','Cinema','Sports Arena']
AIRLINES=['American Airlines','Delta Air Lines','United Airlines','JetBlue','Alaska Airlines','Southwest',
    'British Airways','Air France','Lufthansa','KLM','Emirates','Qatar Airways','Singapore Airlines',
    'Cathay Pacific','ANA','Japan Airlines','Air India','Qantas','Turkish Airlines','Etihad Airways']
ANCHORS={
    'New York':{'hotels':['The St. Regis New York','Aman New York','Park Hyatt New York','The Peninsula New York',
        'Four Seasons Hotel New York Downtown','The Ritz-Carlton New York, NoMad','The Times Square EDITION'],
        'dining':['Semma','Indian Accent','Junoon','Nadu','Le Bernardin','Via Carota','L’Artusi','Carbone','Adda']},
    'Phoenix':{'dining':['INDIBAR','Glai Baan','Bacanora','Pizzeria Bianco','Binkley’s','The Gladly']},
    'Scottsdale':{'dining':['Hush Public House','FnB','Virtu Honest Craft']},
    'Paris':{'hotels':['Four Seasons Hotel George V','Le Bristol Paris','Ritz Paris'],
        'dining':['Le Jules Verne','Septime','Arpège']},
    'London':{'dining':['Dishoom','Gymkhana','The Ledbury'],'hotels':['The Savoy','Claridge’s','The Ritz London']},
    'Tokyo':{'hotels':['Aman Tokyo','Mandarin Oriental Tokyo'],'dining':['Narisawa','Den']},
    'Dubai':{'hotels':['Atlantis The Palm','Burj Al Arab','Armani Hotel Dubai']},
    'Singapore':{'hotels':['Marina Bay Sands','Raffles Singapore'],'dining':['Odette','Burnt Ends']},
}


def norm(value):return ' '.join(re.sub(r'[^a-z0-9]+',' ',str(value).casefold()).split())
def identifier(*values):return hashlib.sha256('|'.join(map(str,values)).encode()).hexdigest()[:24]


class LocalCatalog:
    def __init__(self,path,*,city_rows=None):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.seed(city_rows if city_rows is not None else cities())

    def connect(self):
        c=sqlite3.connect(self.path,timeout=20);c.row_factory=sqlite3.Row;return c

    def seed(self,city_rows):
        with self.connect() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.execute('CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS cities(id TEXT PRIMARY KEY,name TEXT,country TEXT,iata TEXT,timezone TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,city_id TEXT,kind TEXT,name TEXT,data TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS quotes(id TEXT,user_id TEXT,data TEXT,PRIMARY KEY(id,user_id))')
            c.execute('CREATE TABLE IF NOT EXISTS bookings(id TEXT PRIMARY KEY,user_id TEXT,kind TEXT,status TEXT,data TEXT,updated REAL)')
            c.execute('CREATE TABLE IF NOT EXISTS actions(id TEXT PRIMARY KEY,user_id TEXT,tool TEXT,parameters_hash TEXT,result TEXT)')
            c.execute('CREATE INDEX IF NOT EXISTS catalog_city_kind ON records(city_id,kind)')
            c.execute('CREATE INDEX IF NOT EXISTS catalog_kind_name ON records(kind,name COLLATE NOCASE)')
            signature=identifier(VERSION,*[x['name'] for x in city_rows])
            if c.execute("SELECT 1 FROM metadata WHERE key='signature' AND value=?",(signature,)).fetchone():return
            for city in city_rows:
                city_id=identifier(city['name'],city['country'])
                c.execute('INSERT OR REPLACE INTO cities VALUES(?,?,?,?,?)',(city_id,city['name'],city['country'],city['iata'],city['timezone']))
                for kind,count in [('dining',120),('hotels',80),('activities',60)]:
                    for i in range(count):
                        row=self.make_record(city,kind,i);rid=identifier(city_id,kind,i)
                        row.update(id=rid,city=city['name'],country=city['country'],neighborhood=NEIGHBORHOODS[i%len(NEIGHBORHOODS)],
                            data_mode='local_demo',generated=True,provider='Aster Local Catalog',catalog_version=VERSION,
                            source_urls=[self.source_url(rid)])
                        c.execute('INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)',(rid,city_id,kind,row['name'],json.dumps(row,ensure_ascii=False)))
            c.execute("INSERT OR REPLACE INTO metadata VALUES('signature',?)",(signature,))

    @staticmethod
    def source_url(rid):
        from personal_agent import config
        return config.ORIGIN+'/api/catalog/records/'+rid

    @staticmethod
    def make_record(city,kind,i):
        anchor=ANCHORS.get(city['name'],{}).get(kind,[])
        vibe=VIBES[i%len(VIBES)];district=NEIGHBORHOODS[i%len(NEIGHBORHOODS)]
        if kind=='dining':
            cuisine=CUISINES[i%len(CUISINES)]
            if city['name']=='New York' and i==0:cuisine='South Indian'
            if city['name']=='Phoenix' and i==0:cuisine='Indian'
            name=anchor[i] if i<len(anchor) else f"{['Saffron','Juniper','Ember','Olive','Lotus','Cedar','Marigold','Copper'][i%8]} {cuisine} {['Table','Kitchen','House','Garden','Bistro'][i%5]} {i+1}"
            diet=['vegetarian','vegan','gluten free','halal','kosher'][i%5]
            onsite=LocalCatalog.make_record(city,'hotels',i%80)['name'] if i%4==0 else None
            return {'name':name,'cuisine':cuisine,'onsite_hotel':onsite,'vibes':[vibe,VIBES[(i+3)%len(VIBES)]],
                'dietary_requirements':[diet,'vegetarian'] if diet=='vegan' else [diet],
                'price_level':i%4+1,'average_price':25+(i%12)*12,'currency':'USD','rating':round(3.8+(i%12)/10,1),
                'meals':['breakfast','lunch','dinner'] if i%3==0 else ['lunch','dinner'],
                'seating':['indoor','outdoor'] if i%2==0 else ['indoor'],
                'description':f"Local demonstration record: {cuisine} dining with a {vibe} setting in {district}. Menu, ratings and availability are generated examples."}
        if kind=='hotels':
            brand=BRANDS[i%len(BRANDS)];stars=3+i%3
            name=anchor[i] if i<len(anchor) else f"{brand} {city['name']} {district} {i+1}"
            if i<len(anchor):
                stars=5
                brand=next((b for b in BRANDS if norm(b) in norm(name)), 'Independent')
            amenities=[a for n,a in enumerate(AMENITIES) if (i+n)%3!=0]
            if i<len(anchor) and i%2==0:amenities=list(dict.fromkeys([*amenities,'swimming_pool']))
            return {'name':name,'brand':brand,'stars':stars,'amenities':amenities,
                'vibes':[vibe],'nightly_rate':90+stars*45+(i%9)*22,'currency':'USD',
                'rating':round(3.8+(i%12)/10,1),'room_types':['King room','Twin room','Suite','Family room'],
                'accessibility':['accessible rooms','step-free entry'] if 'accessible_rooms' in amenities else [],
                'description':f"Local demonstration record: {stars}-star {brand} hotel in {district}, with {', '.join(a.replace('_',' ') for a in amenities[:5])}. Facilities and rates are generated examples."}
        activity=ACTIVITIES[i%len(ACTIVITIES)]
        return {'name':f"{city['name']} {['Heritage','Riverside','Grand','Modern','Garden','Skyline'][i%6]} {activity} {i+1}",
            'category':activity,'vibes':[vibe],'price':10+(i%10)*9,'currency':'USD',
            'duration_minutes':45+(i%5)*45,'family_friendly':i%3!=0,
            'description':f"Local demonstration {activity.lower()} in {district}. Tickets, schedules and descriptions are generated examples."}

    def coverage(self):
        with self.connect() as c:
            return {'cities':c.execute('SELECT COUNT(*) FROM cities').fetchone()[0],
                'records':dict(c.execute('SELECT kind,COUNT(*) FROM records GROUP BY kind').fetchall()),
                'data_mode':'local_demo','version':VERSION,'web_search':False}

    def resolve_city(self,value,country=None):
        from .locations import resolve
        with self.connect() as c:
            rows=[dict(r) for r in c.execute('SELECT * FROM cities')]
        return resolve(value,rows,country)

    def get(self,record_id):
        with self.connect() as c:
            row=c.execute('SELECT data FROM records WHERE id=?',(record_id,)).fetchone()
        return json.loads(row['data']) if row else None

    def find(self,kind,p):
        place=p.get('location') or p.get('destination');matches=self.resolve_city(place,p.get('country')) if place else []
        if place and len(matches)!=1:return None,matches
        where='kind=?';args=[kind]
        if matches:where+=' AND city_id=?';args.append(matches[0]['id'])
        name=p.get('hotel') or p.get('venue')
        with self.connect() as c:
            exact=list(c.execute('SELECT data FROM records WHERE '+where+' AND name=? COLLATE NOCASE',[*args,name])) if name else []
            rows=[json.loads(r[0]) for r in exact or c.execute('SELECT data FROM records WHERE '+where,args)]
        if name:
            exact=[r for r in rows if norm(r['name'])==norm(name)]
            rows=exact or [r for r in rows if norm(name) in norm(r['name'])]
        if kind=='dining' and p.get('near'):
            near=p['near'];near={'name':near} if isinstance(near,str) else near
            anchors,_=self.find('hotels',{'hotel':near.get('name',''),'destination':near.get('destination') or p.get('location')})
            if not anchors or len(anchors)!=1:return [],matches
            anchor=anchors[0];placed=[]
            for row in rows:
                onsite=row.get('onsite_hotel')==anchor['name']
                if not onsite and row['neighborhood']!=anchor['neighborhood']:continue
                placement='onsite' if onsite else 'nearby'
                if p.get('placement') not in {None,'both',placement}:continue
                placed.append({**row,'placement':placement,
                    'proximity_evidence':f"Local demonstration catalog: {row['name']} is {'inside' if onsite else 'in the same neighborhood as'} {anchor['name']}.",
                    'source_urls':list(dict.fromkeys([*row['source_urls'],*anchor['source_urls']]))})
            rows=placed
        def requested(values):return [values] if isinstance(values,str) else values or []
        def contains(wanted,actual):
            actual=' '.join(map(str,actual)) if isinstance(actual,list) else str(actual)
            return all(norm(v) in norm(actual) for v in requested(wanted))
        for key in ('cuisine','neighborhood','brand','dietary_requirements','vibes','seating','amenities'):
            if p.get(key):rows=[r for r in rows if contains(p[key],r.get(key,[]))]
        if p.get('meal'):rows=[r for r in rows if p['meal'] in r.get('meals',[])]
        if p.get('stars'):rows=[r for r in rows if r.get('stars')==p['stars']]
        if p.get('room_type'):rows=[r for r in rows if any(norm(p['room_type']) in norm(v) for v in r.get('room_types',[]))]
        if p.get('accessibility'):rows=[r for r in rows if contains(p['accessibility'],r.get('accessibility',[]))]
        if p.get('budget'):
            try:maximum=float(str(p['budget']).replace('$',''))
            except ValueError:maximum=None
            if maximum is not None:rows=[r for r in rows if r.get('nightly_rate',r.get('average_price',r.get('price',0)))<=maximum]
        preferences=p.get('preferences',[])
        if preferences:
            text=' '.join(n.get('text','') for n in preferences).casefold()
            def score(row):
                cuisine=row.get('cuisine','')
                family='Indian' if cuisine in {'South Indian','North Indian','Hyderabadi','Punjabi','Keralan','Bengali'} else ''
                brand_family='Marriott' if row.get('brand') in {'Marriott','St. Regis','Ritz-Carlton','Westin'} else row.get('brand','')
                facets=[cuisine,family,row.get('brand',''),brand_family,*row.get('amenities',[]),*row.get('vibes',[]),*row.get('dietary_requirements',[])]
                return sum(len(norm(v).split()) for v in facets if norm(v) and norm(v) in norm(text))
            rows.sort(key=lambda r:(-score(r),r['id']))
        return rows,matches

    def result(self,tool,records=(),status='completed',**extra):
        records=list(records)
        return {'status':status,'tool':tool,'records':records,'data_mode':'local_demo','generated':True,
            'provider':'Aster Local Catalog','provenance':'local_catalog','catalog_version':VERSION,
            'sources':[{'url':url,'title':r.get('name','Local catalog record')} for r in records for url in r.get('source_urls',[])],
            'message':'Local demonstration data; availability and prices are simulated.',**extra}

    def save_quote(self,user,row):
        with self.connect() as c:c.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?)',(row['id'],user,json.dumps(row)))

    def quote(self,user,quote_id):
        with self.connect() as c:row=c.execute('SELECT data FROM quotes WHERE id=? AND user_id=?',(quote_id,user)).fetchone()
        return json.loads(row[0]) if row else None

    def call(self,tool,p,user):
        limit=min(100,p.get('limit',5))
        if tool in {'catalog_search_cities','travel_search_destinations'}:
            from .locations import resolve,country_key
            with self.connect() as c:rows=[dict(r) for r in c.execute('SELECT * FROM cities ORDER BY name')]
            if p.get('location') or p.get('destination'):
                rows=resolve(p.get('location') or p['destination'],rows,p.get('country'))
            elif p.get('country'):rows=[r for r in rows if country_key(p['country'])==country_key(r['country'])]
            return self.result(tool,rows[:limit],total_matches=len(rows))
        if tool in {'dining_list_cuisines','travel_list_hotel_brands'}:
            values=CUISINES if tool=='dining_list_cuisines' else BRANDS
            return self.result(tool,[{'id':identifier(v),'name':v} for v in values])
        if tool=='dining_list_neighborhoods':
            matches=self.resolve_city(p['location'],p.get('country'))
            if len(matches)!=1:return self.result(tool,status='needs_input',missing_fields=['location'],
                choices=[r['name'] for r in matches],message='Choose a supported city or clarify the destination.')
            city=matches[0]['name']
            return self.result(tool,[{'id':identifier(city,v),'name':v,'city':city} for v in NEIGHBORHOODS])
        if tool in {'dining_list_reservations','travel_list_bookings'}:
            kind='dining' if tool.startswith('dining_') else 'travel'
            with self.connect() as c:records=[json.loads(r[0]) for r in c.execute('SELECT data FROM bookings WHERE user_id=? AND kind=? ORDER BY updated DESC',(user,kind))]
            return self.result(tool,records[:limit])
        if tool in {'dining_get_reservation','travel_get_booking','dining_get_watch','travel_get_watch'}:
            bid=p.get('reservation_id') or p.get('booking_id') or p.get('watch_id')
            with self.connect() as c:row=c.execute('SELECT data FROM bookings WHERE id=? AND user_id=?',(bid,user)).fetchone()
            return self.result(tool,[json.loads(row[0])] if row else [],status='completed' if row else 'not_found')
        if tool=='travel_list_airports':
            matches=self.resolve_city(p['location']);records=[{'id':r['iata'],'name':r['name']+' airport','city':r['name'],'iata':r['iata']} for r in matches]
            return self.result(tool,records)
        if tool=='travel_get_destination':
            matches=self.resolve_city(p['destination'])
            return self.result(tool,[{'id':r['id'],'name':r['name'],'country':r['country'],'airport':r['iata']} for r in matches[:limit]])
        if tool=='travel_search_flights':return self.flights(tool,p,user)
        if tool in {'travel_get_flight','travel_get_fare_rules','travel_get_baggage_policy','travel_get_rate_rules'}:
            row=self.quote(user,p.get('offer_id') or p.get('rate_id'))
            if not row:return self.result(tool,status='not_found',message='No matching local offer was found for this user. Search again for a current local quote.')
            return self.result(tool,[row])
        if tool in {'travel_search_cars','travel_search_transfers'}:
            records=[{'id':identifier(tool,user,json.dumps(p,sort_keys=True),i),'name':name,
                'price':45+i*35,'currency':'USD','parameters':p,'description':'Generated local transport option.'}
                for i,name in enumerate(['Standard','Comfort','Premium','Family van','Accessible vehicle'])]
            return self.result(tool,records[:limit])
        if tool=='travel_get_activity':
            record=self.get(p['activity_id']);return self.result(tool,[record] if record else [],status='completed' if record else 'not_found')
        kind='dining' if tool.startswith('dining_') else 'activities' if tool=='travel_search_activities' else 'hotels'
        rows,matches=self.find(kind,p)
        if rows is None:
            return self.result(tool,status='needs_input',missing_fields=['location' if kind=='dining' else 'destination'],
                choices=[r['name'] for r in matches],message='Choose a supported city or clarify the destination.')
        if tool in {'dining_get_venue','dining_get_menu','travel_get_hotel','travel_get_hotel_amenities','travel_get_hotel_reviews'} and len(rows)>1:
            return self.result(tool,status='needs_input',missing_fields=['location' if kind=='dining' else 'destination'],
                choices=[{'name':r['name'],'city':r['city']} for r in rows[:20]],message='More than one catalog entity matches. Please specify the city or full name.')
        records=[]
        for original in rows[:limit]:
            row=dict(original)
            if tool=='dining_get_menu':
                row['menu']=[{'name':row['cuisine']+' '+dish,'price':14+i*6,'currency':'USD',
                    'dietary_labels':row['dietary_requirements'],'allergens':'Generated menu: ask the venue about actual allergens.'}
                    for i,dish in enumerate(['seasonal starter','chef’s main','vegetable special','dessert'])]
            if tool=='travel_get_hotel_reviews':row['reviews']=[{'rating':row['rating'],'text':'Generated review: welcoming service, comfortable room and a convenient neighborhood.','generated':True}]
            if tool=='dining_check_availability':
                meal_times={'breakfast':['07:30','08:00','08:30','09:00','09:30'],
                    'lunch':['11:30','12:00','12:30','13:00','13:30'],
                    'dinner':['17:30','18:00','18:30','19:00','19:30','20:00','20:30']}
                times=meal_times[p['meal']] if p.get('meal') in meal_times else [t for meal in row['meals'] for t in meal_times[meal]]
                if p.get('preferred_time'):times=[p['preferred_time']] if p['preferred_time'] in times else []
                row.update(date=p['date'],party_size=p['party_size'],times=times,available=bool(times))
            if tool=='travel_search_rooms':
                nights=(date.fromisoformat(p['check_out'])-date.fromisoformat(p['check_in'])).days
                row.update(check_in=p['check_in'],check_out=p['check_out'],guests=p['guests'],rooms=p['rooms'],
                    room_type=next((v for v in row['room_types'] if norm(p.get('room_type','King room')) in norm(v)),row['room_types'][0]),total_price=row['nightly_rate']*nights*p['rooms'],available=True,
                    cancellation_policy='Local demo: cancellation terms are generated and do not create a real booking.')
                quote={**row,'id':identifier(row['id'],json.dumps(p,sort_keys=True)),
                    'rate_rules':{'refundable':True,'cancellation_deadline':p['check_in'],'generated':True}}
                self.save_quote(user,quote);row['rate_id']=quote['id']
            records.append(row)
        return self.result(tool,records,available=any(r.get('available') for r in records) if tool in {'dining_check_availability','travel_search_rooms'} else None)

    def mutate(self,tool,p,user,action_id):
        """User-owned demo CRUD, bound to approval and replay-safe action IDs."""
        import time
        fingerprint=identifier(json.dumps(p,sort_keys=True));bid=p.get('reservation_id') or p.get('booking_id') or p.get('watch_id')
        with self.connect() as c:
            previous=c.execute('SELECT * FROM actions WHERE id=?',(action_id,)).fetchone()
            if previous:
                if previous['user_id']!=user or previous['tool']!=tool or previous['parameters_hash']!=fingerprint:return self.result(tool,status='denied')
                return json.loads(previous['result'])
            old=c.execute('SELECT * FROM bookings WHERE id=? AND user_id=?',(bid,user)).fetchone() if bid else None
        if bid and not old:return self.result(tool,status='not_found',message='No matching local record belongs to this user.')
        if 'cancel' in tool:
            record={**json.loads(old['data']),'status':'cancelled'};kind=old['kind']
        elif 'watch' in tool:
            bid='watch-'+identifier(user,action_id);kind='watch'
            record={'id':bid,'name':'Local availability watch','status':'registered','parameters':p,
                'data_mode':'local_demo','generated':True,'message':'Local watch registered; no real supplier is being monitored.'}
        else:
            if old:
                original=json.loads(old['data']);parameters={**original.get('parameters',{}),**{k:v for k,v in p.items() if k not in {'reservation_id','booking_id'}}}
                kind=old['kind']
            else:parameters=dict(p);kind='dining' if tool.startswith('dining_') else 'travel'
            if kind=='dining':
                search=self.call('dining_check_availability',parameters,user)
                options=[r for r in search['records'] if r.get('available')]
                if len(options)!=1:return self.result(tool,status='needs_input' if len(options)>1 else 'unavailable',
                    missing_fields=['location'] if len(options)>1 else [],message='A single available local venue and time must be selected.')
                selected=options[0]
            else:
                selected=self.quote(user,parameters.get('offer_id'))
                if not selected:return self.result(tool,status='not_found',message='Search for and select a user-owned local offer first.')
                if old:
                    # A changed itinerary needs a newly selected quote. Do not
                    # alter dates on the old priced offer behind the user.
                    changed={k:v for k,v in p.items() if k!='booking_id'}
                    if set(changed)-{'offer_id'}:return self.result(tool,status='needs_input',missing_fields=['offer_id'],message='Select a new local quote before modifying the booking.')
            bid=bid or ('reservation-' if kind=='dining' else 'booking-')+identifier(user,action_id)
            record={**selected,'id':bid,'parameters':parameters,'status':'confirmed','data_mode':'local_demo','generated':True,
                'confirmation':'DEMO-'+identifier(bid)[:10].upper()}
        result=self.result(tool,[record])
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            previous=c.execute('SELECT * FROM actions WHERE id=?',(action_id,)).fetchone()
            if previous:
                return json.loads(previous['result']) if previous['user_id']==user and previous['parameters_hash']==fingerprint else self.result(tool,status='denied')
            if old:
                latest=c.execute('SELECT updated FROM bookings WHERE id=? AND user_id=?',(bid,user)).fetchone()
                if not latest or latest['updated']!=old['updated']:return self.result(tool,status='conflict',message='The local record changed; inspect it before retrying.')
            c.execute('INSERT OR REPLACE INTO bookings VALUES(?,?,?,?,?,?)',(bid,user,kind,record['status'],json.dumps(record),time.time()))
            c.execute('INSERT INTO actions VALUES(?,?,?,?,?)',(action_id,user,tool,fingerprint,json.dumps(result)))
        return result

    def flights(self,tool,p,user):
        origins=self.resolve_city(p['origin']);destinations=self.resolve_city(p['destination'])
        if len(origins)!=1 or len(destinations)!=1:
            return self.result(tool,status='needs_input',missing_fields=['origin' if len(origins)!=1 else 'destination'],
                message='Please specify an unambiguous supported origin and destination.')
        first,last=origins[0],destinations[0]
        if first['id']==last['id']:return self.result(tool,status='needs_input',missing_fields=['destination'],message='Origin and destination must differ.')
        start=date.fromisoformat(p['departure_date']);records=[]
        carriers=[c for c in AIRLINES if not p.get('carrier') or norm(p['carrier'])==norm(c)]
        for i,carrier in enumerate(carriers):
            fare=(180 if first['country']==last['country'] else 650)+i*73
            fare*= {'economy':1,'premium economy':1.6,'business':3.7,'first class':6.2}.get(p['cabin'].casefold(),1)
            if p.get('return_date'):fare*=2
            row={'id':identifier('flight',first['id'],last['id'],json.dumps(p,sort_keys=True),carrier),
                'name':carrier+' '+first['iata']+'–'+last['iata'],'carrier':carrier,'flight_number':carrier[:2].upper()+str(100+i),
                'origin':first['name'],'destination':last['name'],'origin_airport':first['iata'],'destination_airport':last['iata'],
                'departure_date':start.isoformat(),'return_date':p.get('return_date'),'cabin':p['cabin'],'passengers':p['passengers'],
                'departure':start.isoformat()+f'T{7+i%13:02d}:00:00+00:00',
                'arrival':(start+timedelta(days=int(first['country']!=last['country']))).isoformat()+f'T{11+i%10:02d}:00:00+00:00',
                'connections':[] if i%3!=2 else [next(a for a in ['LHR','FRA','DXB','DOH'] if a not in {first['iata'],last['iata']})],
                'fare_per_person':round(fare,2),'total_price':round(fare*p['passengers'],2),'currency':'USD',
                'available':True,'data_mode':'local_demo','generated':True,
                'baggage_policy':{'cabin_bags':1,'checked_bags':2 if p['cabin'] in {'business','first class'} else 1,'generated':True},
                'fare_rules':{'changes_allowed':True,'refundable':p['cabin']=='first class','generated':True},
                'description':'Generated local flight offer and UTC timetable, not an airline schedule or live fare.'}
            if 'connections' in p and row['connections']!=p['connections']:continue
            if p.get('budget') is not None and row['fare_per_person']>float(p['budget']):continue
            if p.get('return_date'):
                end=date.fromisoformat(p['return_date'])
                row.update(return_departure=end.isoformat()+'T09:00:00+00:00',
                    return_arrival=(end+timedelta(days=int(first['country']!=last['country']))).isoformat()+'T16:00:00+00:00')
            self.save_quote(user,row)
            records.append(row)
            if len(records)>=min(20,p.get('limit',5)):break
        return self.result(tool,records,available=bool(records))
