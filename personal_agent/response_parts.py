"""Deterministic presentation checks for application-owned canonical results."""
import re


def blocks(answer):return [b for b in re.split(r'\n\s*\n',answer.strip()) if b.strip()]


def catalog_evidence(groups):
    """Only records returned by these local tool outcomes authorize additions."""
    local=[g for g in groups if g.get('provenance')=='local_catalog' or g.get('data_mode')=='local_demo']
    rows=[]
    from availability.research_output import approved
    for group in local:
        for result in group.get('results',[]):
            if result.get('status') not in {'error','needs_input','cancelled'}:rows.extend(result.get('options',[]))
        for result in [*group.get('research',[]),*group.get('response_sections',[])]:
            if result.get('status')=='completed':rows.extend(approved(result))
    return local,rows


def empty_catalog_results(groups):
    local,rows=catalog_evidence(groups)
    return bool(local) and len(local)==len(groups) and not rows


def catalog_link_safe(block,groups):
    local,rows=catalog_evidence(groups)
    if not local:return True
    from personal_agent.sources import canonical_url
    allowed={canonical_url(url) for row in rows for url in row.get('source_urls',[])}
    links=re.findall(r'https?://[^\s)<>]+/api/catalog/records/[^\s)<>]+',block)
    return all(canonical_url(url) in allowed for url in links)


def additional_prose(answer,groups,*,keep_analysis=False):
    """Validate citations without rewriting native structured answer sections.

    The provider response schema owns narrative selection. Source eligibility
    and legacy duplicates of application-owned sections remain presentation
    guards; additional requested comparisons and explanations are preserved.
    """
    if empty_catalog_results(groups):return ''
    rejected_names={c.get('name','').casefold() for g in groups for r in g.get('research',[])
        for c in r.get('candidate_validation',{}).get('rejected',[]) if c.get('name')}
    approved_names={c.get('name','').casefold() for g in groups for r in g.get('research',[])
        for c in r.get('candidates',[]) if c.get('name')}
    rejected_names-=approved_names
    domains={r.get('domain') for g in groups for r in g.get('results',[])}
    sections=[s for g in groups for s in g.get('response_sections',[])]
    dining=any(s.get('kind')=='hotel_dining' for s in sections)
    names={item['name'].casefold() for s in sections for item in s.get('items',[]) if item.get('name')}
    def canonical_duplicate(block):
        # Presentation compatibility for old free-text checkpoints. Native
        # structured answers still use this final boundary: application-owned
        # inventory tables and nearby-dining sections render exactly once.
        first=block.splitlines()[0].strip('* ').casefold()
        if re.match(r'^\|\s*(hotel|flight|venue)\s*\|',block,re.I) and domains:
            columns={' '.join(c.casefold().split()) for c in block.splitlines()[0].strip('|').split('|')[1:]}
            if columns<={'why it fits','why it stands out','price','source','stay','room',
                'checked price','dates','available times','route','dates / cabin'}:return True
        if dining and re.search(r'\bdining\s+(?:around|near|inside)\b',first):return True
        if 'hotels' in domains and re.search(r'^(?:here(?: (?:are|is)|[’\']s).*?(?:hotel|shortlist)|best first recommendation)',first):return True
        if domains and re.match(r'^(?:if you want|would you like|i can next)\b',first) and re.search(
            r'\b(?:i can (?:next|also)|next rank|would you like me to)\b',first):return True
        if not keep_analysis and block.lstrip().startswith('- ') and any(name in block.casefold() for name in names):return True
        return False
    return '\n\n'.join(block for block in blocks(answer) if not canonical_duplicate(block) and catalog_link_safe(block,groups)
        and not any(name in block.casefold() for name in rejected_names))


async def select_additions(model,answer,request,groups):
    """Compatibility entry point; selection no longer performs inference.

    Main DeepAgent emits structured requested prose directly. Legacy callers
    retain the conservative structural presentation/citation checks.
    """
    body=additional_prose(answer,groups,keep_analysis=True)
    return body,{'method':'structural_fallback','parts':len(blocks(body)),'llm_used':False}
