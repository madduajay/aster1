"""Assemble proven candidate fields before asking a model to repair anything."""
import re

from personal_agent.sources import canonical_url
from .contracts import canonical
from .dining_evidence import entries,LINK,named,NEAR,ONSITE,NEGATIVE
from personal_agent.nlu_merge import NEGATION


def prose(text):
    text=re.sub(r'\[([^\]]*)\]\((https?://[^)]*)\)',
        lambda m:'' if re.search(r'\.[a-z]{2,}\b',m[1],re.I) else m[1],text)
    text=LINK.sub('',text)
    return re.sub(r'\(\s*\)|\*\*|__','',text).strip()


def entry_head(block,name):
    visible=prose(block)
    prefix=r'^\s*(?:[-*•]\s+|\d+[.)]\s+|#{1,6}\s+)?'
    match=re.match(prefix+re.escape(name)+r'(?=$|\s*(?:[—–:.,(]|-(?:\s|$)|\bis\b|\bserves\b|\boffers\b))',visible,re.I)
    return visible,match


REVIEW=re.compile(r'\b(?:not recommended|do not recommend|closed|closing|unverified|could not verify|cannot verify|not a restaurant|not a hotel|alternatives? (?:include|are)|available (?:rooms?|tables?|seats?)|booked|guaranteed)\b|[$€£¥]',re.I)


def plan(domain,answer,sources,criteria,analysis,candidate_schema):
    """Known names/quotes/links stay out of LLM input and output schemas.

    Fail closed on ambiguous names, missing per-entry citations, eligibility,
    star ratings and hotel placement. Flight route semantics remain model work.
    All assembled and repaired records still pass the normal validators.
    """
    if analysis['mode']!='auto' or not analysis['gliner_used'] or not analysis['locked_entities']:return None
    known={canonical_url(s['url']):s['url'] for s in sources}
    names=[]
    for entity in sorted(analysis['locked_entities'],key=lambda e:e['start']):
        if canonical(entity['text']) not in {canonical(n['text']) for n in names}:names.append(entity)
    blocks=entries(answer,[e['text'] for e in names]);records=[];covered=set()
    names=[entity for entity in names if any(entry_head(block,entity['text'])[1] is not None for block in blocks)]
    fields=candidate_schema['properties']
    for entity in names[:10]:
        matches=[(i,block,*entry_head(block,entity['text'])) for i,block in enumerate(blocks)]
        matches=[v for v in matches if v[3] is not None]
        if len(matches)!=1:continue
        index,block,visible,head=matches[0]
        if index in covered:continue
        other=[n for n in names if canonical(n['text'])!=canonical(entity['text']) and named(n['text'],visible)]
        if other:continue
        urls=list(dict.fromkeys(known[canonical_url(url)] for url in LINK.findall(block) if canonical_url(url) in known))
        if not urls:continue
        description=re.sub(r'^[\s—–:.,-]+','',visible[head.end():]).strip()
        description=re.split(r'\bIf you(?:\s+want|\s+would like|[’\x27]d like)\b',description,flags=re.I)[0].strip()
        if len(description)>360:description=description[:360].rsplit(' ',1)[0]+'…'
        fixed={'name':entity['text'],'evidence_quote':block,'source_urls':urls,'description':description}
        pending={}
        if domain!='flights':fixed.update(connections=[],route_verified=False)
        else:
            # Named carriers alone do not prove operating partners, a complete
            # route or connection sequence. Keep that semantic work with LLM.
            continue
        if domain=='hotels':
            stars={int(v) for v in re.findall(r'\b([1-5])[- ]star\b',visible,re.I)}
            words={'one':1,'two':2,'three':3,'four':4,'five':5}
            stars.update(words[v.lower()] for v in re.findall(r'\b(one|two|three|four|five)[- ]star\b',visible,re.I))
            if len(stars)==1:fixed['stars']=stars.pop()
            elif not stars and not criteria.get('stars'):fixed['stars']=None
            else:pending['stars']=fields['stars']
        else:fixed['stars']=None
        if criteria.get('_hotel_anchor'):
            near=bool(NEAR.search(visible));onsite=bool(ONSITE.search(visible))
            fixed['proximity_evidence']=block
            if near and not onsite:fixed['placement']='nearby'
            elif onsite and not near:fixed['placement']='onsite'
            else:pending['placement']=fields['placement']
        if REVIEW.search(visible) or NEGATIVE.search(visible) or NEGATION.search(visible):pending['eligible']={'type':'boolean'}
        records.append({'id':'record_'+str(len(records)),'entity':entity,'fixed':fixed,'pending':pending,'entry':block})
        covered.add(index)
    unresolved=[]
    for index,block in enumerate(blocks):
        if index in covered:continue
        # Uncovered cited entries go to the LLM. Do not silently truncate an
        # unknown/low-confidence recommendation just because GLiNER missed it.
        if LINK.search(block) or any(named(e['text'],prose(block)) for e in analysis['uncertain_entities']):
            unresolved.append(block)
    if not records:return None
    # The LLM sees only entries requiring semantic decisions or missing names.
    repair={r['id']:{'type':'object','additionalProperties':False,'properties':r['pending'],
        'required':list(r['pending'])} for r in records if r['pending']}
    return {'records':records,'uncovered':unresolved,'repair':repair}


def schema_for(plan,full_schema):
    props={}
    if plan['repair']:props['repairs']={'type':'object','additionalProperties':False,'properties':plan['repair'],'required':list(plan['repair'])}
    if plan['uncovered']:props['candidates']=full_schema['properties']['candidates']
    return {'type':'object','additionalProperties':False,'properties':props,'required':list(props),
        '$defs':full_schema.get('$defs',{})}


def merge(plan,patch,analysis):
    expected=({'repairs'} if plan['repair'] else set())|({'candidates'} if plan['uncovered'] else set())
    if set(patch)!=expected:raise ValueError('Unexpected candidate repair fields')
    repairs=patch.get('repairs',{})
    if set(repairs)!=set(plan['repair']):raise ValueError('Incomplete candidate field repair')
    candidates=[];provenance={}
    for record in plan['records']:
        extra=repairs.get(record['id'],{})
        if set(extra)!=set(record['pending']):raise ValueError('Candidate repair changed locked fields')
        if extra.get('eligible') is False:continue
        value={**record['fixed'],**{k:v for k,v in extra.items() if k!='eligible'}}
        candidates.append(value)
        provenance[value['name']]={k:{'backend':'llm' if k in extra else 'gliner' if k=='name' else 'evidence',
            **({'confidence':record['entity']['confidence'],'score_type':'model_score_uncalibrated'} if k=='name' else {})} for k in value}
    for value in patch.get('candidates',[]):
        if canonical(value['name']) in {canonical(r['fixed']['name']) for r in plan['records']}:continue
        candidates.append(value);provenance[value['name']]={k:{'backend':'llm'} for k in value}
    analysis['field_sources']=provenance
    analysis['entities']=[{**r['entity'],'backend':'gliner'} for r in plan['records']]
    analysis['entities'] += [{'type':{'dining':'restaurant','hotels':'hotel','flights':'airline'}[analysis['domain']],
        'text':v['name'],'backend':'llm','confidence':None} for v in patch.get('candidates',[]) if v['name'] in provenance and provenance[v['name']]['name']['backend']=='llm']
    return candidates
