"""Render recommendations only from records accepted by evidence validation."""
from .contracts import canonical
from personal_agent.sources import canonical_url

POLICY='direct-json-candidates-v7-pool-source'


def approved(evidence):
    if evidence.get('status') in {'error','needs_input','not_found','cancelled'}:return []
    sources={canonical_url(s['url']):s for s in evidence.get('sources',[]) if s.get('url')}
    items=[];seen=set()
    for candidate in evidence.get('candidates',evidence.get('items',[])):
        if not candidate.get('name'):continue
        links=[sources[canonical_url(url)]['url'] for url in candidate.get('source_urls',[]) if canonical_url(url) in sources]
        key=(canonical(candidate['name']),tuple(candidate.get('connections',[])))
        local=evidence.get('provenance')=='local_catalog' and candidate.get('id') and candidate.get('data_mode')=='local_demo'
        if (not links and not local) or key in seen:continue
        seen.add(key);items.append({**candidate,'source_urls':links})
    return items


def render(evidence):
    lines=[]
    for item in approved(evidence):
        name=item['name'].replace('[','\\[').replace(']','\\]').replace('\n',' ')
        url=item['source_urls'][0].replace('(','%28').replace(')','%29') if item['source_urls'] else None
        detail=item.get('description','').strip()
        if item.get('connections'):detail=('Via '+', '.join(item['connections'])+'. '+detail).strip()
        if item.get('stars') is not None:detail=(str(item['stars'])+' stars. '+detail).strip()
        lines.append(('- ['+name+']('+url+')' if url else '- '+name)+(' — '+detail if detail else ''))
    return '\n\n'.join(lines)


def validated_output(evidence):
    items=approved(evidence);urls={url for item in items for url in item['source_urls']}
    result={**evidence,'candidates':items,'sources':[s for s in evidence.get('sources',[]) if s['url'] in urls],
        'validation_policy':POLICY}
    # Raw model prose is evidence only. It must not become a second list or
    # resurrect rejected candidates in a success, partial result, or cache hit.
    result['answer']=render(result)
    return result
