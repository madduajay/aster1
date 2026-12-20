"""Bind cited restaurant entries to the requested hotel without sentence matching."""
import re
from personal_agent.sources import canonical_url


def named(name,text):
    pattern=r'(?<!\w)'+r'\s+'.join(re.escape(word) for word in name.split())+r'(?!\w)'
    return bool(name.strip() and re.search(pattern,text,re.I))


def entries(answer,names):
    # A venue's subsequent sentences/paragraphs stay together. A new list item,
    # heading or named venue starts a different entry, even without blank lines.
    lines=answer.splitlines(keepends=True);blocks=[];current=[]
    for line in lines:
        boundary=bool(re.match(r'^\s*(?:\d+[.)]\s+|[-*•]\s+|#{1,6}\s+)',line))
        owners={name for name in names if named(name,line)}
        current_owners={name for name in names if named(name,''.join(current))}
        if current and (boundary or owners and owners!=current_owners):
            blocks.append(''.join(current).strip());current=[]
        current.append(line)
    if current:blocks.append(''.join(current).strip())
    return [block for block in blocks if block]


LINK=re.compile(r'https?://[^\s<>\]\)]+(?<![.,;:!?])')
NEAR=re.compile(r'\b(?:near(?:by)?|around|outside|off[- ]property|surrounding|proximity|close|steps from|relative to|same (?:\w+ ){0,3}(?:area|neighbou?rhood)|(?:location|address)[^.\n]{0,100}(?:consistent with|anchor))\b',re.I)
ONSITE=re.compile(r'\b(?:on[- ]site|in[- ]house|(?:inside|within) (?:the |this |that )?(?:hotel|property)|(?:hotel(?:[\u2019\x27]s)?|property[\u2019\x27]s) (?:own |in-house )?(?:restaurant|dining room|lobby|rooftop))\b',re.I)
NEGATIVE=re.compile(r'\b(?:not (?:near|nearby|close|inside|within|on[- ]site)|far (?:away )?from|(?:cannot|could not|unable to) (?:confirm|verify|establish)|(?:proximity|relationship|location) (?:is |was )?(?:unverified|unknown|unclear))\b',re.I)
HOTEL_REFERENCE=re.compile(r'\b(?:the|this|that|anchor) hotel\b|\bhotel[\u2019\x27]s\b',re.I)
UNVERIFIED_RELATION=re.compile(r'\b(?:proximity|relationship|location)(?:\s+[\w\u2019\x27-]+){0,12}\s+(?:unverified|unknown|unclear|not verified|not established)\b',re.I)


def support(candidate,answer,anchor,candidates,sources,urls):
    """Return exact, venue-owned evidence and reject ambiguous or uncited links.

    The named-hotel introduction may resolve "the hotel" inside an entry; it
    cannot supply a missing venue relationship, placement or restaurant citation.
    No geographic distance or walking time is inferred here.
    """
    names=[item.name for item in candidates]
    blocks=entries(answer,names);header=[]
    for block in blocks:
        if any(named(name,block) for name in names):break
        header.append(block)
    introduction='\n\n'.join(header)
    known={canonical_url(source['url']) for source in sources}
    intro_links={canonical_url(url) for url in LINK.findall(introduction)}
    header_bound=named(anchor['name'],introduction) and (not intro_links or bool(intro_links & known))
    reason='No restaurant-specific evidence tied to the requested hotel'
    for block in blocks:
        if not named(candidate.name,block):continue
        owners={name for name in names if named(name,block)}
        if owners!={candidate.name}:
            reason='Restaurant evidence is ambiguous across multiple venues';continue
        links={canonical_url(url) for url in LINK.findall(block)}
        if links and not links.intersection(canonical_url(url) for url in urls):
            reason='Restaurant entry does not cite its selected source';continue
        hotel_pattern=r'\s+'.join(re.escape(word) for word in anchor['name'].split())
        marked=re.sub(hotel_pattern,'REQUESTED_HOTEL',block,flags=re.I)
        if NEGATIVE.search(block) or UNVERIFIED_RELATION.search(marked):
            reason='Restaurant entry does not establish the claimed proximity';continue
        onsite=bool(ONSITE.search(block) or re.search(r'\b(?:inside|within|(?:located|situated|housed) in)\s+(?:the\s+)?'+hotel_pattern,block,re.I))
        nearby=bool(NEAR.search(block))
        if candidate.placement=='onsite' and not onsite or candidate.placement=='nearby' and (not nearby or onsite):
            reason='Restaurant entry does not support the claimed placement';continue
        # Bind the relationship to this hotel, not a different hotel mentioned
        # in the entry. Protect punctuation within names such as "St. Regis".
        clauses=re.split(r'(?<=[.!?;])\s+|\n',marked)
        relationship=NEAR if candidate.placement=='nearby' else ONSITE
        bound=any(('REQUESTED_HOTEL' in clause or header_bound and HOTEL_REFERENCE.search(clause)) and
            (relationship.search(clause) or candidate.placement=='onsite' and re.search(r'\b(?:inside|within|(?:located|situated|housed) in)\s+(?:the\s+)?REQUESTED_HOTEL',clause,re.I)) for clause in clauses)
        if not bound:continue
        direct=named(anchor['name'],block)
        evidence=[block] if direct else [introduction,block]
        return {'proximity_evidence':'\n\n'.join(evidence),'supporting_evidence':evidence,
            'evidence_policy':'hotel-venue-entry-v1'},None
    return None,reason
