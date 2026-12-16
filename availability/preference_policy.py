"""Bind customer criteria to explicit user evidence or owned saved preferences."""
import re
from .followup import party_counts,room_counts,cabins,cabin_value,star_ratings

DATE_EVIDENCE=re.compile(r'\b\d{4}-\d{2}-\d{2}\b|\b(?:today|tonight|tomorrow|tmrw|tmr|tomm?rw|2moro|yesterday|next week|this weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d',re.I)


def bind(query,user_texts,preferences,*,validated=False,dates_known=False,proven_dates=()):
    """Discard model-supplied guesses. A value's presence is not its provenance."""
    fields={'dining':{'party_size':party_counts},'hotels':{'guests':party_counts,'rooms':room_counts,'stars':star_ratings},
            'flights':{'passengers':party_counts,'cabin':cabins}}[query.domain]
    for field,parser in fields.items():
        # Gateway already validates these fields against current, merged or
        # matching pending-task evidence. Do not discard a proven earlier turn.
        if validated and field in query.criteria:continue
        found=set()
        for text in user_texts:
            found=parser(text)
            if found:break
        if not found:
            specific={'party_size':('party_size','reservations','group_size'),'guests':('party_size','travelers','guests','occupancy'),
                      'passengers':('party_size','travelers','passengers'),'rooms':('rooms','room_count'),
                      'stars':('hotels','hotel_quality','stars'),'cabin':('cabin','style')}.get(field,())
            preferred=[];other=[]
            for preference in preferences:
                key=preference['memory_key']
                relevant=('dining' in key or 'restaurant' in key) if query.domain=='dining' else any(t in key for t in ('travel','hotel','flight','cabin','room'))
                if relevant:(preferred if key.rsplit('.',1)[-1] in specific else other).append(preference)
            for group in (preferred,other):
                for preference in group:found.update(parser(preference['text']))
                if found:break
        if len(found)==1:
            value=next(iter(found));query.criteria[field]=cabin_value(value) if field=='cabin' else value
        else:query.criteria.pop(field,None)
    if not dates_known and not any(DATE_EVIDENCE.search(text) for text in user_texts):
        for field in ('date','check_in','check_out','departure_date','return_date'):
            if field not in proven_dates:query.criteria.pop(field,None)
    return query
