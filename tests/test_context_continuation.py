"""Result-set references reuse broad memory without weakening entity checks."""
import pytest
from personal_agent.knowledge.active_context import ActiveContextResolver
from personal_agent.nlu_schema import context_continuation
from test_active_context import Router,topic_decision


def analysis(topic,mode,mid,*,standalone=False,entities=()):
    return {'accepted':True,'backend':{'auto':'gliner','laya':'laya','llm':'llm'}[mode],
        'requested_mode':mode,'semantic_flags':{'references':True,'negation':True},
        'prediction':{'topics':[topic],'intents':['compare','recommend','explain'],'complexity':'medium',
            'dialogue_act':'standalone_request' if standalone else 'follow_up','memory_required':True,
            'memory_scopes':['user_context'],
            'confidence':{'topics':.98,'intents':.98,'dialogue_act':.97},'entities':list(entities)}}


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('topic',['Dining','Travel','Computing'])
@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_shortlist_continuation_reuses_owned_context_without_extra_model(database,users,mode,topic,user_index):
    user=users[user_index]['id'];sid=database.new_session(user)
    router=Router(lambda request:topic_decision(request,topic=topic))
    resolver=ActiveContextResolver(database,router)
    first=database.message(user,sid,'user','Show options for '+topic)
    original=await resolver.resolve(user,sid,first)
    database.message(user,sid,'assistant','Here are the three requested options.')
    mid=database.message(user,sid,'user','Using only those options, compare them. Do not search again.')
    result=await resolver.resolve(user,sid,mid,analysis(topic,mode,mid,standalone=mode=='laya'),mode)
    assert result['context_id']==original['context_id']
    assert result['scope']=='topic' and result['focus_entities']==[]
    assert result['method']=='validated_context_continuation' and result['failure'] is None
    assert result['resolution_attempts']==0 and not result['validation_errors'] and len(router.calls)==1


@pytest.mark.parametrize('case',['new_entity','new_topic','uncertain','historical','entity_context'])
def test_entity_topic_and_uncertainty_boundaries_still_use_full_resolver(case):
    current={'id':7};active={'number':1,'state':{'topic':'Dining','scope':'topic','attributes':[],
        'memory_needs':['Dining preferences']}}
    value=analysis('Dining','auto',7)
    if case=='new_entity':value['prediction']['entities']=[{'type':'restaurant','text':'Semma','source_message':7}]
    elif case=='new_topic':value['prediction']['topics']=['Travel']
    elif case=='uncertain':value['accepted']=False
    elif case=='historical':value['prediction']['intents']=['recall_history']
    else:active['state']['scope']='specific'
    assert context_continuation(value,current,active) is None


@pytest.mark.parametrize('mode',['auto','laya','llm'])
async def test_followup_recovers_broad_context_after_an_isolated_failure(database,users,mode):
    user=users[0]['id'];sid=database.new_session(user);calls=[]
    def choose(request):
        calls.append(request)
        value=topic_decision(request,topic='Computing')
        if len(calls)>1:return value.model_copy(update={'scope':'specific','scope_kind':'entity','focus_entities':['Uncited subject']})
        return value
    resolver=ActiveContextResolver(database,Router(choose))
    first=database.message(user,sid,'user','Show computing options')
    original=await resolver.resolve(user,sid,first)
    bad=database.message(user,sid,'user','Compare those options')
    failed=await resolver.resolve(user,sid,bad)
    assert failed['method']=='fallback'
    mid=database.message(user,sid,'user','Using only those options, compare them again.')
    result=await resolver.resolve(user,sid,mid,analysis('Computing',mode,mid),mode)
    assert result['context_id']==original['context_id'] and result['failure'] is None
    assert result['method']=='validated_context_continuation' and result['resolution_attempts']==0
    assert len(calls)==3


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('topic',['Dining','Travel','Computing'])
async def test_native_checkpoint_reference_survives_unresolved_classification(database,users,mode,topic):
    user=users[-1]['id'];sid=database.new_session(user)
    router=Router(lambda r:topic_decision(r,topic=topic));resolver=ActiveContextResolver(database,router)
    first=database.message(user,sid,'user','Show options for '+topic)
    original=await resolver.resolve(user,sid,first)
    mid=database.message(user,sid,'user','Compare only the options you just listed.')
    value=analysis(topic,mode,mid);value['accepted']=False
    value['checkpoint_context_reference']={'context_id':original['context_id'],'source_message_id':first,'call_id':'native-read'}
    result=await resolver.resolve(user,sid,mid,value,mode)
    assert result['context_id']==original['context_id'] and result['failure'] is None
    assert result['method']=='native_checkpoint_reference' and result['resolution_attempts']==0
    assert len(router.calls)==1


@pytest.mark.parametrize('bad',['foreign_user','foreign_session','wrong_source'])
async def test_native_reference_cannot_cross_ownership_or_source_boundaries(database,users,bad):
    user=users[0]['id'];sid=database.new_session(user)
    router=Router(lambda r:topic_decision(r,topic='Travel'));resolver=ActiveContextResolver(database,router)
    first=database.message(user,sid,'user','Show Travel options')
    original=await resolver.resolve(user,sid,first)
    owner=users[1]['id'] if bad=='foreign_user' else user
    target=database.new_session(owner) if bad!='wrong_source' else sid
    mid=database.message(owner,target,'user','Compare those options')
    value=analysis('Travel','auto',mid);value['accepted']=False
    value['checkpoint_context_reference']={'context_id':original['context_id'],
        'source_message_id':mid if bad=='wrong_source' else first,'call_id':'native-read'}
    result=await resolver.resolve(owner,target,mid,value)
    assert result['method']!='native_checkpoint_reference' and result['resolution_attempts']==1


async def test_native_interpretation_can_correct_the_same_turn_memory_scope(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    router=Router(lambda r:topic_decision(r,topic='Travel'))
    resolver=ActiveContextResolver(database,router)
    mid=database.message(user,sid,'user','Compare travel and dining options')
    old=await resolver.resolve(user,sid,mid)
    updated=ActiveContextResolver(database,Router(lambda r:topic_decision(r,topic='Dining')))
    value=analysis('Dining','auto',mid);value.update(requires_context_refresh=True,deferred_resolved_by='native_deepagent_structured_response')
    result=await updated.resolve(user,sid,mid,value,'auto')
    assert result['topic']=='Dining' and result['context_id']!=old['context_id']
