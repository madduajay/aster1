"""Source-bound hotel amenity requirements; unknown is never a positive match."""
import asyncio
import re
import unicodedata
from html.parser import HTMLParser

POOL=r'\b(?:(?:swimming|lap|indoor|outdoor|heated|rooftop|saltwater)\s+)*pools?\b'


def pool_required(criteria,brief=None):
    if 'swimming_pool' in criteria.get('_required_amenities',[]):return True
    # The scoped current request contains conversation-derived requirements;
    # excluded historical preferences are deliberately not inspected here.
    text=criteria.get('_research_goal','')+'\n'+(brief or {}).get('current_request','')
    text=re.sub(r'\b(?:without|no|do not need|don[’\']t need|not interested in)\s+(?:a |the )?'+POOL,'',text,flags=re.I)
    text=re.sub(POOL+r'\s+(?:is |isn[’\']t |is not )?(?:not required|not necessary|optional|required at all)','',text,flags=re.I)
    return bool(re.search(POOL,text,re.I))


def pool_support(candidate):
    """Require an affirmative exact excerpt inside this hotel's cited entry."""
    if candidate.pool_status!='confirmed':return 'Requested swimming pool is absent or unconfirmed'
    quote=candidate.pool_evidence.strip()
    if len(quote)<12:return 'No substantive swimming-pool source excerpt'
    # Do not let positive wording elsewhere override a pool-specific caveat.
    text=re.sub(r'\[[^\]]*\]\(https?://[^)]*\)','',candidate.evidence_quote)
    negative=(r'\b(?:no|without)\s+(?:a |an |the )?(?:(?:indoor|outdoor|swimming|heated|lap)\s+)*pool\b|'
        r'\b(?:not|never|cannot|can[’\']t|could not|did not|does not|doesn[’\']t|unable to)\b[^.!?;]{0,65}\bpool\b|'
        r'\bpool\s+(?:status\s+)?(?:(?:is|was|remains|currently|temporarily)\s+)*(?:unknown|unconfirmed|unverified|closed|unavailable|not confirmed|not verified|not available|not established)\b|'
        r'\b(?:nearby|public|neighboring|neighbouring|off[- ]site)\s+(?:swimming )?pool\b')
    if re.search(negative,text,re.I):return 'Hotel evidence contradicts or does not confirm the requested swimming pool'
    positive=(r'\b(?:has|have|offers|features|includes|with|access to|provides|describes|highlights|lists)\b[^.!?;]{0,100}'+POOL+r'|'
        r'\b(?:indoor|outdoor|heated|rooftop|saltwater|swimming|lap)\s+(?:(?:heated|indoor|outdoor|saltwater|lap)\s+)*pool\b|'
        +POOL+r'[^.!?;]{0,40}\b(?:available|open|accessible)\b')
    if not re.search(positive,quote,re.I):return 'No affirmative swimming-pool evidence in the exact hotel excerpt'
    return None


def normalized(text):
    return ' '.join(re.sub(r'[^\w]+',' ',unicodedata.normalize('NFKC',text).casefold()).split())


class SourceText(HTMLParser):
    def __init__(self):
        super().__init__();self.hidden=0;self.in_title=False;self.title=[];self.body=[]
    def handle_starttag(self,tag,attrs):
        if tag in {'script','style','noscript','template'}:self.hidden+=1
        if tag=='title':self.in_title=True
    def handle_endtag(self,tag):
        if tag in {'script','style','noscript','template'}:self.hidden=max(0,self.hidden-1)
        if tag=='title':self.in_title=False
    def handle_data(self,data):
        if not self.hidden:
            self.body.append(data)
            if self.in_title:self.title.append(data)


async def read_source(url):
    from .media import fetch
    data,final=await fetch(url,2_000_000)
    if data.lstrip().startswith(b'%PDF'):raise ValueError('Pool evidence requires a readable HTML source')
    page=SourceText();page.feed(data.decode('utf-8',errors='replace'))
    text=' '.join(page.body)
    # Property pages also advertise public clubs, neighboring spas and other
    # hotels. Their amenities are not this property's guest facilities.
    text=re.split(r'\b(?:nearby things to do|local attractions|nearby attractions|nearby activities|other hotels you may like)\b',text,maxsplit=1,flags=re.I)[0]
    return {'url':final,'title':' '.join(page.title),'text':text}


def source_support(candidate,page):
    """Match a real source excerpt and bind it to this property, not another."""
    quote=normalized(candidate['pool_evidence']);body=normalized(page['text']);start=body.find(quote)
    if start<0:return False
    name=normalized(candidate['name'])
    name=' '.join(w for w in name.split() if w not in {'the','hotel','hotels'})
    title=normalized(page.get('title',''))
    title=' '.join(w for w in title.split() if w not in {'the','hotel','hotels'})
    if name and name in title:return True
    # Lists of hotels need evidence next to the named property, not a pool
    # elsewhere on the page. Do not use shared brand/city tokens as identity.
    return bool(name and name in body[max(0,start-900):start+len(quote)+300])


async def verify_sources(candidates,rejected):
    """Parallel bounded source reads; no extra research or extraction LLM."""
    semaphore=asyncio.Semaphore(4);reads={}
    async def read(url):
        async with semaphore:
            try:
                async with asyncio.timeout(5):return await read_source(url)
            except (OSError,ValueError,TimeoutError):return None
            except Exception:
                # Network/HTTP/parse failures never turn into an amenity fact.
                return None
    for c in candidates:
        for url in c['source_urls'][:2]:
            if url not in reads:reads[url]=asyncio.create_task(read(url))
    try:
        async with asyncio.timeout(8):pages=dict(zip(reads,await asyncio.gather(*reads.values())))
    except TimeoutError:
        pages={url:t.result() if t.done() and not t.cancelled() and t.exception() is None else None for url,t in reads.items()}
    accepted=[]
    for c in candidates:
        verified=next((url for url in c['source_urls'][:2] if pages.get(url) and source_support(c,pages[url])),None)
        if verified:
            c['pool_source_verification']={'verified':True,'url':verified,'excerpt':c['pool_evidence']}
            accepted.append(c)
        else:rejected.append({'name':c['name'],'reason':'Swimming-pool excerpt was not verified on a readable source for this property',
            'source_urls':c['source_urls'][:2]})
    return accepted
