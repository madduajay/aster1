"""Shared catalog-aware location normalization, without guessing qualifiers."""
import re
import unicodedata
from functools import lru_cache

from .catalog_cities import cities,ALIASES

# Qualifiers describe catalog destinations; they do not add new inventory.
US_REGIONS={
 'AL':('Alabama','Gulf Shores'),
 'AK':('Alaska','Anchorage|Juneau|Fairbanks'),
 'AZ':('Arizona','Phoenix|Tucson|Chandler|Scottsdale|Gilbert|Glendale|Sedona|Flagstaff|Grand Canyon'),
 'AR':('Arkansas','Hot Springs'),
 'CA':('California','Los Angeles|San Diego|San Jose|San Francisco|Fresno|Sacramento|Bakersfield|Anaheim|Santa Ana|Riverside|Stockton|Irvine|Chula Vista|Fremont|Palm Springs|Santa Barbara|Monterey|Napa|Sonoma|Lake Tahoe'),
 'CO':('Colorado','Denver|Aurora|Aspen|Vail'),
 'FL':('Florida','Jacksonville|Miami|Tampa|Orlando|St Petersburg|Fort Lauderdale|West Palm Beach|Key West|Naples|Sarasota|Destin|Pensacola'),
 'GA':('Georgia','Atlanta|Savannah'),
 'HI':('Hawaii','Honolulu|Maui|Kauai|Kona|Hilo'),
 'ID':('Idaho','Boise'),
 'IL':('Illinois','Chicago'),
 'IN':('Indiana','Indianapolis|Fort Wayne'),
 'KS':('Kansas','Wichita'),
 'KY':('Kentucky','Louisville|Lexington'),
 'LA':('Louisiana','New Orleans|Baton Rouge'),
 'ME':('Maine','Portland Maine'),
 'MD':('Maryland','Baltimore'),
 'MA':('Massachusetts','Boston|Cape Cod|Nantucket'),
 'MI':('Michigan','Detroit'),
 'MN':('Minnesota','Minneapolis|Saint Paul'),
 'MO':('Missouri','Kansas City|St Louis|Branson'),
 'NE':('Nebraska','Omaha|Lincoln'),
 'NV':('Nevada','Las Vegas|Henderson|North Las Vegas|Reno'),
 'NJ':('New Jersey','Newark'),
 'NM':('New Mexico','Albuquerque|Santa Fe|Taos'),
 'NY':('New York','New York|Buffalo'),
 'NC':('North Carolina','Raleigh|Durham|Greensboro|Winston-Salem|Charlotte|Asheville'),
 'OH':('Ohio','Columbus|Cleveland|Cincinnati|Toledo'),
 'OK':('Oklahoma','Oklahoma City'),
 'OR':('Oregon','Portland'),
 'PA':('Pennsylvania','Philadelphia|Pittsburgh'),
 'RI':('Rhode Island','Newport'),
 'SC':('South Carolina','Charleston|Myrtle Beach|Hilton Head'),
 'TN':('Tennessee','Nashville|Memphis|Knoxville|Gatlinburg'),
 'TX':('Texas','Houston|San Antonio|Dallas|Austin|Fort Worth|El Paso|Corpus Christi|Plano|Laredo|Lubbock|Garland|Irving|South Padre Island'),
 'UT':('Utah','Park City|Salt Lake City'),
 'VT':('Vermont','Burlington'),
 'VA':('Virginia','Chesapeake|Norfolk|Richmond|Williamsburg'),
 'WA':('Washington','Seattle|Spokane|Tacoma'),
 'WI':('Wisconsin','Milwaukee|Madison'),
 'WY':('Wyoming','Jackson Hole'),
 'DC':('District of Columbia','Washington'),
 'PR':('Puerto Rico','San Juan')}
OTHER_REGIONS={
 'Canada':{'ON':('Ontario','Toronto|Ottawa'),'BC':('British Columbia','Vancouver|Whistler|Victoria'),
  'QC':('Quebec','Montreal|Quebec City'),'AB':('Alberta','Calgary|Banff')},
 'Australia':{'NSW':('New South Wales','Sydney'),'VIC':('Victoria','Melbourne'),
  'QLD':('Queensland','Brisbane|Cairns|Gold Coast'),'WA':('Western Australia','Perth'),
  'SA':('South Australia','Adelaide'),'TAS':('Tasmania','Hobart'),'NT':('Northern Territory','Uluru')}}
COUNTRY_ALIASES={'United States':('US','USA','U.S.','U.S.A.','United States of America'),
 'United Kingdom':('UK','GB','Britain','Great Britain'),'United Arab Emirates':('UAE','AE'),
 'France':('FR',),'Italy':('IT',),'Spain':('ES',),'Portugal':('PT',),'Germany':('DE',),
 'Japan':('JP',),'India':('IN',),'Australia':('AU',),'Canada':('CA',),'Mexico':('MX',),
 'Brazil':('BR',),'South Korea':('KR',),'China':('CN',),'New Zealand':('NZ',),
 'Thailand':('TH',),'Singapore':('SG',),'South Africa':('ZA',),'Ireland':('IE',)}


def key(value):
    text=unicodedata.normalize('NFKD',str(value)).casefold()
    return ' '.join(re.sub(r'[^a-z0-9]+',' ',''.join(c for c in text if not unicodedata.combining(c))).split())


def country_key(value):
    normalized=key(value)
    return next((key(name) for name,aliases in COUNTRY_ALIASES.items()
        if normalized in {key(name),*(key(a) for a in aliases)}),normalized)


@lru_cache(maxsize=1)
def region_lookup():
    result={}
    for country,regions in [('United States',US_REGIONS),*OTHER_REGIONS.items()]:
        for code,(region,names) in regions.items():
            for name in names.split('|'):result[(name,country)]=(code,region)
    return result


def variants(name,country):
    names={name,*[a for a,n in ALIASES.items() if n==name]}
    region=region_lookup().get((name,country))
    # A disambiguated catalog name can be written as city + qualifier.
    for suffix in (country,region[1] if region else ''):
        if suffix and name.casefold().endswith(' '+suffix.casefold()):names.add(name[:-len(suffix)-1])
    countries={country,*COUNTRY_ALIASES.get(country,())}
    values=set(names)
    values.update(n+' '+c for n in names for c in countries)
    if region:
        values.update(n+' '+r for n in names for r in region)
        values.update(n+' '+r+' '+c for n in names for r in region for c in countries)
    return {key(v) for v in values}


@lru_cache(maxsize=8)
def _index(identities):
    result={}
    for i,(name,country,iata) in enumerate(identities):
        for value in variants(name,country)|{key(iata)}:
            if value:result.setdefault(value,[]).append(i)
    # Existing explicit city aliases take precedence over a metro airport that
    # happens to serve several catalog destinations (e.g. PHX).
    for alias,target in ALIASES.items():
        ids=[i for i,(name,_,_) in enumerate(identities) if name==target]
        if ids:result[key(alias)]=ids
    return result


def resolve(value,rows,country=None,*,partial=True):
    """Return every match; never silently discard a conflicting qualifier."""
    rows=list(rows);needle=key(value)
    if not needle:return []
    index=_index(tuple((r['name'],r['country'],r.get('iata','')) for r in rows))
    matches=[rows[i] for i in index.get(needle,[])]
    if not matches and partial:
        # Suggestions preserve all words. "Phoenix TX" cannot become Phoenix.
        matches=[r for r in rows if needle in key(r['name'])]
    if country:matches=[r for r in matches if country_key(country)==country_key(r['country'])]
    return matches


def canonical_location(value):
    matches=resolve(value,cities(),partial=False)
    return matches[0]['name'] if len(matches)==1 else None


@lru_cache(maxsize=1)
def span_index():
    rows=cities();return rows,_index(tuple((r['name'],r['country'],r.get('iata','')) for r in rows))


def city_spans(text):
    """Source offsets remain in the original text, including its qualifiers."""
    rows,index=span_index();words=list(re.finditer(r'[\w’]+',text));found=[]
    for i,first in enumerate(words):
        for last in words[i:i+14]:
            raw=text[first.start():last.end()];ids=index.get(key(raw),[])
            if len(ids)==1:found.append((first.start(),last.end(),rows[ids[0]]['name']))
    return found
