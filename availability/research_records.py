"""Structured records produced by the web researcher, with no second extractor."""
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit
from pydantic import ConfigDict,Field,create_model

from personal_agent.sources import allowed_url,canonical_url


@lru_cache(maxsize=12)
def model(domain,anchor=False,require_pool=False):
    fields={key:(str,...) for key in ('name','description')}
    fields['source_urls']=(list[str],...)
    if domain=='hotels':fields['stars']=(int|None,...)
    if domain=='hotels' and require_pool:
        fields.update(pool_status=(Literal['confirmed','absent','unknown'],...),pool_evidence=(str,...))
    if domain=='flights':
        fields.update(connections=(list[str],...),route_verified=(bool,...))
    if anchor:
        fields.update(placement=(Literal['nearby','onsite'],...))
    config=ConfigDict(extra='forbid',strict=True)
    record=create_model('ResearchRecord',__config__=config,**fields)
    return create_model('ResearchRecords',__config__=config,candidates=(list[record],Field(max_length=10)))


def schema(domain,anchor=False,require_pool=False):return model(domain,anchor,require_pool).model_json_schema()


def sources(response,selected):
    """Use provider citation/consulted-source metadata, never model JSON URLs alone."""
    found={}
    def add(url,title=''):
        if not isinstance(url,str):return
        parsed=urlsplit(url);host=parsed.hostname or ''
        if parsed.scheme!='https' or '.' not in host or parsed.username or parsed.password:return
        if selected and not allowed_url(url,selected):return
        found.setdefault(canonical_url(url),{'url':url,'title':title or host,'source_kind':'independent'})
    for item in response.output:
        if item.type=='message':
            for block in item.content:
                for annotation in getattr(block,'annotations',[]) or []:
                    if annotation.type=='url_citation':add(annotation.url,getattr(annotation,'title',''))
        elif item.type=='web_search_call':
            action=getattr(item,'action',None)
            for source in getattr(action,'sources',[]) or []:
                add(source.get('url') if isinstance(source,dict) else getattr(source,'url',None),
                    source.get('title','') if isinstance(source,dict) else getattr(source,'title',''))
    return list(found.values())


def parse(response,domain,anchor=False,require_pool=False):
    if getattr(response,'status',None) in {'incomplete','failed','cancelled'}:
        raise ValueError('Incomplete research response')
    return model(domain,anchor,require_pool).model_validate_json(response.output_text).model_dump()['candidates']


def validated(records,domain,criteria,known_sources,rejected):
    from .research import Candidate,HotelDiningCandidate,Candidates,validate_candidates
    from .dining_evidence import LINK
    kind=HotelDiningCandidate if criteria.get('_hotel_anchor') else Candidate
    # Description is the researcher's cited evidence paragraph, not a second
    # paraphrase. Mapping it to the established evidence contract adds no model
    # work and cannot introduce a claim absent from that research paragraph.
    parsed=[kind(**{**{'stars':None,'connections':[],'route_verified':False},**record,
        'evidence_quote':record['description'],
        **({'proximity_evidence':record['description']} if criteria.get('_hotel_anchor') else {})}) for record in records]
    accepted=[];seen=set()
    for record,candidate in zip(records,parsed):
        evidence=record['description']
        cited={canonical_url(url) for url in LINK.findall(evidence)}
        # Keep entry-owned citations and let the existing provider-provenance
        # validator check them. An uncited extra URL does not invalidate a
        # different, genuinely cited source for this same venue.
        candidate.source_urls=[url for url in candidate.source_urls if canonical_url(url) in cited]
        if not candidate.source_urls:
            rejected.append({'name':candidate.name,'reason':'Supporting evidence has no selected cited source','source_urls':record['source_urls']});continue
        result=validate_candidates(domain,Candidates(candidates=[candidate]),evidence,known_sources,criteria,
            diagnostics=rejected,peer_candidates=parsed)
        for item in result:
            key=(canonical_url(item['source_urls'][0]),item['name'].casefold(),tuple(item['connections']))
            if key in seen:continue
            seen.add(key);accepted.append({**item,'research_evidence':evidence})
    return accepted
