"""Semantic hints for native GLiNER schemas; no user-text parsing or routing."""
from .nlu_schema import COMMON_ENTITIES,DOMAIN_ENTITIES,INTENTS

SCHEMA_VERSION='aster_gliner_semantic_v4'

TOPICS={
    'Dining':'Restaurants, cuisines, food menus, dining recommendations or table reservations',
    'Travel':'Trips, hotels, room stays, flights, transportation or travel itineraries',
    'Spending':'Spending totals, category breakdowns, budgets or spending comparisons',
    'Transactions':'Individual purchases, refunds, payments or transaction records',
    'Accounts':'Card or bank account information, balances and statements',
    'Benefits':'Card or membership benefits, entitlements and eligibility',
    'Offers':'Merchant discounts, promotions and offers',
    'Shopping':'Products, retail purchases or shopping recommendations',
    'Lifestyle':'Personal hobbies, routines or lifestyle questions outside the other subjects',
    'Events':'Activities, attractions, performances or scheduled events',
    'Entertainment':'Movies, music, shows, games or recreational entertainment',
    'General':'General knowledge or social conversation outside the specific subjects',
    'Unknown':'An unclear subject that cannot be identified',
}
INTENT_HINTS={**INTENTS,
    'recommend':'Find or list matching options, places, products or services',
    'answer_question':'Answer a factual question, rather than find options or execute an action',
    'research':'Investigate current information or sources beyond a single inventory lookup',
    'check_availability':'Find available inventory, tables, rooms or flights for stated requirements',
    'compare':'Compare or rank alternatives and explain their differences',
}
COMPLEXITY={
    'single_lookup':'One search, lookup or listing, even with many filters, dates, counts or preferences',
    'independent_lookups':'Several independent searches or lookups, without dependent planning or comparison',
    'reasoning_or_planning':'Compare, rank, explain tradeoffs, synthesize an itinerary or solve dependent tasks',
}
COMPLEXITY_VALUES=dict(zip(COMPLEXITY,('low','medium','high')))
DIALOGUE={
    'standalone_request':'A self-contained new request that does not refer to earlier messages',
    'follow_up':'Continue an earlier request or discuss previously returned results',
    'clarification_answer':'Supply information the assistant just asked for',
    'correction':'Replace or correct an earlier instruction or detail',
    'acknowledgement':'Only acknowledge or thank the assistant',
    'topic_switch':'Explicitly change to an unrelated subject from the current conversation',
    'topic_return':'Resume a subject discussed earlier in the conversation',
}
ENTITY_HINTS={
    'person':'A named person, not a number of people or guests',
    'quantity':'Requested number of matching results or items, such as three in show three museums',
    'date':'A general calendar or relative date, not a specifically named check-in or checkout role',
    'time':'A clock time or time window, not a date, count or duration',
    'duration':'Length of time for a stay or activity, not its start or end date',
    'budget':'An explicit price or spending limit, including its stated currency or unit',
    'restaurant':'A proper restaurant name, not a generic reference to restaurants or earlier options',
    'cuisine':'A cuisine or food style requested, without surrounding request words',
    'dietary_requirement':'A stated dietary restriction such as vegan, vegetarian or gluten-free',
    'allergy':'A stated food allergy or ingredient that must be avoided',
    'party_size':'Number of people dining, including the stated people or diners unit',
    'hotel':'A proper hotel or property name, not a generic reference to hotels or earlier options',
    'check_in':'The hotel stay arrival/check-in date phrase, exactly as written',
    'check_out':'The hotel stay departure/checkout date phrase, exactly as written',
    'adults':'Number of people or guests traveling or staying, such as three people',
    'children':'Number of children traveling, not their ages',
    'child_age':'An individual child age, not the number of children',
    'rooms':'Number of hotel rooms',
    'star_rating':'Hotel star quality rating, such as four-star or 5 stars',
    'amenity':'Requested facility or feature, such as a pool, spa or gym; omit leading determiners',
    'passengers':'Number of flight passengers or people flying, not the number of flight results',
    'departure_date':'The outbound flight date phrase, exactly as written',
    'return_date':'The return flight date phrase, exactly as written',
    'merchant':'The merchant named in a purchase or transaction request',
    'amount':'A transaction monetary amount, not a count, date or account reference',
    'group_by':'The requested dimension for aggregating transactions, such as category or merchant',
    'card_product':'A named card or account product, not a private account number',
    'size':'A requested product size or dimensions, not its price or item count',
    'color':'A requested product color, without surrounding request words',
    'participants':'Number of people participating in an activity, not the number of activities',
}
ENTITY_NAMES={'adults':'number of guests','passengers':'number of passengers',
    'children':'number of children','child_age':'child age'}
ENTITY_TYPES={value:key for key,value in ENTITY_NAMES.items()}

# Model-facing names describe the operation; the registered tool IDs remain
# the public contract. These labels are shared by every user and destination.
ACTION_NAMES={'travel_search_rooms':'dated hotel search',
    'travel_search_hotels':'undated hotel discovery'}
ACTION_TYPES={value:key for key,value in ACTION_NAMES.items()}
TRAVEL_PARAMETERS={
    'quantity':'Number of requested results or items',
    'star_rating':'Hotel star rating',
    'adults':'Number of travelers',
    'rooms':'Number of hotel rooms',
}


def canonical_action(name):
    return ACTION_TYPES.get(name,name)


def parameter_fields(topics):
    return TRAVEL_PARAMETERS if 'Travel' in topics else {}


def parameter_schema(model,topics):
    fields=parameter_fields(topics)
    if not fields:return None
    schema=model.create_schema()
    structure=schema.structure('request_parameters')
    for name,description in fields.items():
        # Lists preserve multiple/conflicting values for the existing guard;
        # the adapter must not silently choose one count from a complex request.
        structure.field(name,dtype='list',description=description)
    return schema


def canonical_entity_type(name):
    return ENTITY_TYPES.get(name,name)


def entity_labels(topics):
    labels=dict(COMMON_ENTITIES)
    aliases={'Transactions':'Spending','Entertainment':'Events'}
    for topic in topics:labels.update(DOMAIN_ENTITIES.get(aliases.get(topic,topic),{}))
    return {ENTITY_NAMES.get(key,key):ENTITY_HINTS.get(key,description) for key,description in labels.items()}


def classification_schema(model,topics,*,dialogue=True):
    schema=model.create_schema()
    schema.classification('topics',{t:TOPICS.get(t,t) for t in topics},multi_label=True,top_k=4,
        prompt='Identify subjects actually requested in the current message. General is a fallback, not an additional label for a specific subject.')
    schema.classification('intents',INTENT_HINTS,multi_label=True,top_k=8,
        prompt='Identify the requested work. Finding matching options differs from answering a factual question; preserve multiple requested actions.')
    schema.classification('complexity',COMPLEXITY,
        prompt='Classify the work required, not the number of filters or the length of the request.',
        examples=[('Find vegetarian restaurants in Dublin for four diners on Friday','single_lookup'),
            ('List blue running shoes in size nine under a stated budget','single_lookup'),
            ('Show my membership benefits and total spending for last month','independent_lookups'),
            ('Compare flight routes and build a weekend itinerary around the best one','reasoning_or_planning')])
    if dialogue:dialogue_schema(schema)
    return schema


def dialogue_schema(schema):
    return schema.classification('dialogue_act',DIALOGUE,
        prompt='Describe how the current message relates to the supplied prior conversation, when any exists.',
        examples=[('Find me Italian restaurants in Lisbon','standalone_request'),
            ('Which of those would suit a quiet anniversary dinner?','follow_up')])


def action_schema(model,labels,*,travel=False):
    if not travel:
        return model.create_schema().classification('action',labels,
            prompt='Choose the registered action that satisfies the entire current request. Filters alone do not make a single lookup into planning.',
            examples=[('Find hotel rooms in Madrid for two guests arriving June 4 and leaving June 8','travel_search_rooms'),
                ('Find Thai restaurants in Oslo','dining_search_venues'),
                ('Compare these properties and explain the tradeoffs','planning_or_reasoning')])
    return model.create_schema().classification('action',
        {ACTION_NAMES.get(name,name):description for name,description in labels.items()},
        prompt='Choose the operation for the complete request, including its inputs. A single search may have many filters.')
