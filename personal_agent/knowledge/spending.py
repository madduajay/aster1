"""Read-only, exact ledger aggregation, independent of D2 and memory caches."""
import calendar
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator
from .. import config
from .transactions import CATEGORIES


class SpendingRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    period: str = Field(default='', max_length=64)
    start_date: str = Field(default='', max_length=10)
    end_date: str = Field(default='', max_length=10)
    categories: list[str] = Field(default_factory=list, max_length=32)

    @field_validator('categories')
    @classmethod
    def normalize_categories(cls, values):
        result = list(dict.fromkeys(v.strip().lower().replace(' ', '_') for v in values))
        if any(v not in CATEGORIES for v in result):
            raise ValueError('Use these categories: ' + ', '.join(CATEGORIES))
        return result


def spending_request(text):
    """Keep actual ledger questions out of the conversation-history resolver."""
    if re.search(r'\b(?:ask(?:ed|ing)?|discuss(?:ed|ing)?|talk(?:ed|ing)?|said|told|questions?|chats?|sessions?|conversations?)\b', text, re.I):
        return False
    return bool(re.search(r'\b(?:my|our|i|we)\b', text, re.I)
                and re.search(r'\b(?:spend(?:ing)?|spent|expenses?|expenditures?|transactions?|purchases?)\b', text, re.I))


def spending_topic(text):
    return bool(re.search(r'\b(?:spend(?:ing)?|spent|expenses?|expenditures?|transactions?|purchases?)\b', text, re.I))


def spending_task(context):
    """Bind short follow-ups to the active visible spending request, not older topics."""
    from ..conversation_context import request_focus
    focus=request_focus(context)
    if not spending_request(focus):return None
    if re.search(r'https?://|\b(?:website|log\s*in|sign\s*in|bank account|card account|statements?)\b',focus,re.I):return None
    current=(context.get('current_user_message') or {}).get('content','')
    # New dates override the earlier request; an acceptance retains its dates.
    hint={}
    for text in (current,focus):
        relative=re.search(r'\b(this|last)\s+(week|month|year)\b|\b(today|yesterday)\b|\b(past|last)\s+(\d{1,4})\s+(days?|weeks?|months?|years?)\b',text,re.I)
        explicit=re.findall(r'\b\d{4}-\d{2}-\d{2}\b',text)
        if len(explicit)==2:
            hint={'start_date':explicit[0],'end_date':explicit[1]};break
        if relative:
            hint={'period':relative[0].lower().replace(' ','_')};break
    return {'required':True,'request':focus,'suggested_arguments':hint,
            'comparison':bool(re.search(r'\b(?:compare|comparison|versus|vs)\b',focus,re.I)),
            'instruction':'Use a fresh aggregate_spending result for this message before answering. Retain the requested date range; prior D2 summaries and chat totals are not live evidence.'}


def shift_months(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return day.replace(year=year, month=month + 1,
                       day=min(day.day, calendar.monthrange(year, month + 1)[1]))


def resolve_range(request, today):
    period = re.sub(r'[\s_-]+', ' ', request.period.strip().lower())
    if request.start_date or request.end_date:
        if period or not request.start_date or not request.end_date:
            raise ValueError('Use both start_date and end_date, or a period, not both.')
        if any(not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value) for value in (request.start_date, request.end_date)):
            raise ValueError('Use inclusive ISO dates: YYYY-MM-DD.')
        start, end = date.fromisoformat(request.start_date), date.fromisoformat(request.end_date)
        if start > end:
            raise ValueError('start_date must be on or before end_date.')
        return start, end, 'explicit'
    if period == 'all time':
        return None, today, 'all_time'
    if period in {'today', 'yesterday'}:
        day = today - timedelta(days=int(period == 'yesterday'))
        return day, day, period
    week = today - timedelta(days=today.weekday())
    month = today.replace(day=1)
    windows = {
        'this week': (week, today),
        'last week': (week - timedelta(days=7), week - timedelta(days=1)),
        'this month': (month, today),
        'last month': (shift_months(month, -1), month - timedelta(days=1)),
        'this year': (date(today.year, 1, 1), today),
        'last year': (date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
    }
    if period in windows:
        return *windows[period], period.replace(' ', '_')
    rolling = re.fullmatch(r'(?:past|last) (\d{1,4}) (days?|weeks?|months?|years?)', period)
    if rolling:
        count, unit = int(rolling[1]), rolling[2].rstrip('s')
        if not 1 <= count <= 1200:
            raise ValueError('Use a rolling lookback between 1 and 1200 units.')
        # Date-only ledger: rolling ranges include today and exclude the
        # corresponding day N units ago, giving exactly N dates for N days.
        start = (today - timedelta(days=count * (7 if unit == 'week' else 1))
                 if unit in {'day', 'week'} else shift_months(today, -count * (12 if unit == 'year' else 1)))
        return start + timedelta(days=1), today, period.replace(' ', '_')
    raise ValueError('Specify inclusive start_date/end_date, today, yesterday, this/last week/month/year, past N days/weeks/months/years, or all_time.')


def aggregate_transactions(db, user, request: SpendingRequest, *, now=None):
    settings = db.one('SELECT timezone FROM memory_user_settings WHERE user_id=?', (user,))
    zone = settings['timezone'] if settings else config.TIMEZONE
    if now is not None and now.tzinfo is None:
        raise ValueError('Clock instant must include a timezone')
    clock = datetime.now(ZoneInfo(zone)) if now is None else now.astimezone(ZoneInfo(zone))
    try:
        start, end, period = resolve_range(request, clock.date())
    except (OverflowError, ValueError) as exc:
        raise ValueError(str(exc)) from None
    where, args = ['user_id=?', 'occurred_on<=?'], [user, end.isoformat()]
    if start:
        where.append('occurred_on>=?'); args.append(start.isoformat())
    if request.categories:
        where.append('category IN (' + ','.join('?' for _ in request.categories) + ')')
        args.extend(request.categories)
    predicate = ' AND '.join(where)
    # One read snapshot for totals and coverage; no writes or cached projections.
    with db.connect() as c:
        c.execute('BEGIN')
        rows = [dict(row) for row in c.execute(
            'SELECT category,currency,COUNT(*) count,SUM(amount_minor) amount_minor '
            'FROM transactions WHERE ' + predicate + ' GROUP BY category,currency '
            'ORDER BY currency,amount_minor DESC,category', args)]
        available = dict(c.execute('SELECT MIN(occurred_on) start_date,MAX(occurred_on) end_date,COUNT(*) count '
                                   'FROM transactions WHERE user_id=?', (user,)).fetchone())
        matched = dict(c.execute('SELECT MIN(occurred_on) start_date,MAX(occurred_on) end_date '
                                 'FROM transactions WHERE ' + predicate, args).fetchone())
    totals = {}
    for row in rows:
        value = totals.setdefault(row['currency'], {'currency': row['currency'], 'count': 0, 'amount_minor': 0})
        value['count'] += row['count']; value['amount_minor'] += row['amount_minor']
    return {
        'status': 'ok' if rows else 'empty', 'source': 'transactions', 'aggregation': 'live_sql',
        'read_only': True, 'as_of': clock.isoformat(timespec='seconds'),
        'range': {'start_date': start.isoformat() if start else None, 'end_date': end.isoformat(),
                  'inclusive': True, 'period': period, 'timezone': zone, 'reference_date': clock.date().isoformat()},
        'categories': request.categories, 'transaction_count': sum(r['count'] for r in rows),
        'category_totals': rows, 'totals': list(totals.values()),
        'available_range': available, 'matching_range': matched,
    }


INSTRUCTIONS = (
    'For actual personal spending, expense totals, category breakdowns or transaction counts from '
    'Aster\'s recorded ledger, call '
    'aggregate_spending through the memory service before answering. L1/L2/L3 spending summaries '
    'and earlier chat answers are historical context, never authoritative totals for a new request. '
    'Use period="last_week" for the previous Monday–Sunday and period="last_month" for the previous '
    'calendar month; the service resolves these using this user\'s timezone and current clock. '
    'Use period="past N days/weeks/months/years" for rolling ranges, or inclusive ISO start_date and '
    'end_date for any explicit range. Never silently replace the requested dates with available data '
    'dates. For undated overall spending use all_time and label the returned range. For a genuinely '
    'ambiguous date or year ask one concise clarification, retaining known details. Resolve date-only '
    'follow-ups against the current spending question. Categories=[] means every category; copy category '
    'names from tool validation when needed. For comparisons call once for each range. '
    'Report returned category totals, transaction counts, currency and exact inclusive dates, preferably '
    'as a table. amount_minor is integer cents for USD: format it without changing the exact amount. '
    'Use the returned totals rather than summing amounts with an LLM. Never combine currencies. '
    'Empty results mean no recorded transactions in that range, not proof of no actual spending; '
    'state available_range when the ledger does not cover the requested period. '
    'After a tool error, correct invalid arguments once or explain the service limitation; never '
    'substitute D2 totals or invented amounts. A question about what the user previously asked or '
    'discussed is conversation recall, not a request to calculate actual spending. '
    'Local ledger spending questions alone need no web search, browser or dining/travel subagent. '
    'An explicit request to read a named external account still follows its browser/account lookup path; '
    'do not present the local ledger as that account\'s current data.'
)
