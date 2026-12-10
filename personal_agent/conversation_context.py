"""Bounded visible dialogue and request focus shared by retrieval and observation."""
import re

ACK = re.compile(r'\s*(?:yes|yeah|yep|sure|ok(?:ay)?|please|pls|do|go ahead|do that|continue|sounds good)(?:\s+(?:please|pls|do|go ahead|continue))*[.!? ]*', re.I)
DATE_WORDS=set('jan january feb february mar march apr april may jun june jul july aug august sep sept september oct october nov november dec december monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thurs fri sat sun today tomorrow yesterday this next last week weeks month months year years day days from to through until between and on in out for the of st nd rd th date dates check checkin checkout make it change those these please pls'.split())


def date_only_followup(text):
    words=re.findall(r'[a-z]+|\d+',text.casefold())
    anchors=re.search(r'\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|today|tomorrow|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}|\d{1,2}(?:st|nd|rd|th)\b|\b(?:this|next|last)\s+(?:week|month|year)\b',text,re.I)
    return bool(words and anchors and all(word.isdigit() or word in DATE_WORDS for word in words))


def short_followup(text):
    if re.fullmatch(r'\s*(?:hi|hello|hey|thanks|thank you|bye)[.! ]*',text,re.I):return False
    return bool(ACK.fullmatch(text) or date_only_followup(text) or re.match(r'^\s*(?:and|what about|how about)\b', text, re.I)
                or len(text.split()) <= 3 and not re.search(r'\b(?:show|find|recommend|spend|spending|spent|transactions?|expenses?|open|book|cancel|stop)\b', text, re.I))


def visible_dialogue(context, limit=16, budget=16000):
    current = context.get('current_user_message') or {}
    by_id = {m['id']: m for key in ('recent_messages', 'unsummarized_messages', 'active_request_messages')
             for m in context.get(key, []) if m.get('id') is not None and m.get('role') in {'user', 'assistant'}
             and (not current.get('id') or m['id'] < current['id'])}
    rows = sorted(by_id.values(), key=lambda m: m['id'])
    kept = []; size = 0
    for row in reversed(rows[-limit:]):
        text = row['content']
        if size + len(text) > budget:
            break
        kept.append({k: row[k] for k in ('id', 'role', 'content')}); size += len(text)
    return list(reversed(kept)), len(kept) < len(rows)


def request_focus(context):
    current = (context.get('current_user_message') or {}).get('content', '')
    from .knowledge.spending import spending_request
    if spending_request(current) or not short_followup(current):
        return current
    dialogue, _ = visible_dialogue(context)
    users = [m['content'] for m in dialogue if m['role'] == 'user']
    focused = [current]
    for text in reversed(users[-8:]):
        focused.insert(0, text)
        if not short_followup(text):
            break
    return '\n'.join(focused)
