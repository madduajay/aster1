"""Forced failures exercise the actual native DeepAgent model/tool graph."""
import json
from unittest.mock import AsyncMock,Mock

import pytest
from langchain_core.messages import AIMessage,AIMessageChunk
from langchain_core.outputs import ChatResult,ChatGeneration,ChatGenerationChunk
from langchain_openai import ChatOpenAI

from dining_test_helpers import agent_service
from test_agent import wait_service
from test_turn_analysis import prediction,Judge
from personal_agent.nlu_policy import apply,confidence_threshold
from personal_agent.nlu_schema import Prediction,stored
from personal_agent.thread_ids import main_thread_id

HOTEL='Show me 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2099-12-21 and check out 2099-12-30.'


def hotel_prediction(mid):
    pairs=[('city','New York'),('check_in','2099-12-21'),('check_out','2099-12-30'),
        ('adults','2 people'),('rooms','1 room'),('star_rating','five-star'),('quantity','3'),('amenity','swimming pool')]
    entities=[dict(type=kind,text=value,source_message=mid,start=HOTEL.index(value),
        end=HOTEL.index(value)+len(value),confidence=.99,condition='stated') for kind,value in pairs]
    return Prediction.model_validate(apply(prediction(mid,topics=['Travel'],action='travel_search_rooms',entities=entities)))


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('user_index',[0,5,-1])
@pytest.mark.parametrize('failure',['timeout','blank','schema'])
async def test_failed_analysis_recovers_before_lookup_and_preserves_native_thread(database,users,monkeypatch,mode,user_index,failure):
    await exercise(database,users,monkeypatch,mode,user_index,failure,'valid')


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('outcome',['provider_failure','invalid_source','blank_recovery'])
async def test_exhausted_recovery_cannot_answer_from_old_inventory(database,users,monkeypatch,mode,outcome):
    await exercise(database,users,monkeypatch,mode,0,'blank',outcome)


@pytest.mark.parametrize('mode',['auto','laya','llm'])
async def test_native_transient_retry_recovers_without_duplicate_tool_execution(database,users,monkeypatch,mode):
    await exercise(database,users,monkeypatch,mode,0,'blank','transient_recovery')


async def test_recovery_rejects_changed_conversation_and_wrong_owner(database,users):
    from personal_agent.nlu import TurnAnalyzer
    from personal_agent.nlu_schema import prepare
    from personal_agent.analysis_recovery import begin,specification,complete,AnalysisRecoveryError
    user=users[0]['id'];sid=database.new_session(user)
    previous=database.message(user,sid,'user','Earlier request')
    mid=database.message(user,sid,'user',HOTEL);prepare(database,user,sid,mid,'llm')
    analyzer=TurnAnalyzer(database)
    try:
        await analyzer.analyze(user,sid,mid)
        begin(analyzer,user,sid,mid)
        schema,messages=specification(analyzer,user,sid,mid)
        patch=await Judge(hotel_prediction(mid)).with_structured_output(schema).ainvoke(messages[:-1])
        with pytest.raises((LookupError,AnalysisRecoveryError)):
            complete(analyzer,users[1]['id'],sid,mid,patch.model_dump(),1)
        database.execute('UPDATE messages SET content=? WHERE id=?',('Changed request',previous))
        with pytest.raises(AnalysisRecoveryError):complete(analyzer,user,sid,mid,patch.model_dump(),1)
        assert not stored(database,user,sid,mid).get('accepted')
    finally:await analyzer.close()


async def exercise(db,users,monkeypatch,mode,user_index,failure,outcome):
    user=users[user_index]['id'];sid=db.new_session(user)
    # Remembered prose must never count as a new lookup.
    db.message(user,sid,'user','Previously I wanted hotels in New York')
    db.message(user,sid,'assistant','Remembered Hotel Omega costs $999 and has a pool.')
    service=agent_service(db)
    service.engine.model=ChatOpenAI(model='gpt-5.4-mini',api_key='sk-test',use_responses_api=True)
    service.memory.save_declared_name=service.memory_gateway.legacy.save_declared_name
    initial_calls=[];native_calls=[];locked={}
    def local(text,mid,*args):
        p=hotel_prediction(mid)
        p=p.model_copy(update={'confidence':{**p.confidence,'action':.4}})
        locked.update(p.model_dump())
        raw={'_entity_review_required':True} if outcome=='invalid_source' else {}
        return Prediction.model_validate(apply(p,raw)),raw
    service.analyzer.model=object();service.analyzer._extract=Mock(side_effect=local)
    async def laya(text,topics,**kwargs):
        mid=db.one("SELECT MAX(id) n FROM messages WHERE session_id=? AND role='user'",(sid,))['n']
        p,raw=local(text,mid)
        return p.model_copy(update={'entities':[]}),raw,{}
    service.analyzer.laya.extract=AsyncMock(side_effect=laya)
    async def initial(messages,**kwargs):
        initial_calls.append(messages)
        if failure=='timeout':raise TimeoutError('forced private provider failure')
        if failure=='schema':return {'not_a_field':True}
        return None
    service.analyzer.llm=Mock(with_structured_output=Mock(return_value=Mock(ainvoke=initial)))
    catalog=AsyncMock(return_value={'status':'completed','records':[{'id':'fresh','name':'Fresh Hotel',
        'city':'New York','stars':5,'total_price':2835,'currency':'USD','check_in':'2099-12-21',
        'check_out':'2099-12-30','room_type':'Suite','source_urls':['https://example.com/fresh']}],
        'sources':[{'title':'Fresh Hotel','url':'https://example.com/fresh'}]})
    monkeypatch.setattr('availability.discovery.call_unified',catalog)
    async def generate(self,messages,**kwargs):
        native_calls.append((messages,kwargs))
        schema=kwargs['response_format']['json_schema']['schema']
        mid=db.one("SELECT MAX(id) n FROM messages WHERE session_id=? AND role='user'",(sid,))['n']
        if 'parts' not in schema['properties']:
            assert kwargs.get('tool_choice')=='none' and not kwargs.get('tools')
            if outcome=='provider_failure' or outcome=='transient_recovery' and len(native_calls)==1:
                raise TimeoutError('forced private recovery failure')
            from personal_agent.analysis_recovery import specification
            repair,repair_messages=specification(service.analyzer,user,sid,mid)
            judge=Judge(hotel_prediction(mid))
            # The final recovery instruction is not the JSON request.
            patch=await judge.with_structured_output(repair).ainvoke(repair_messages[:-1])
            value=patch.model_dump()
            if outcome=='invalid_source':
                if isinstance(value.get('entities'),dict):
                    for rows in value['entities'].values():
                        for e in rows:e['source_message']-=1
                elif value.get('entities'):
                    for e in value['entities']:e['source_message']-=1
                else:raise ValueError('Forced invalid locked recovery')
            content='' if outcome=='blank_recovery' else json.dumps(value)
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])
        if kwargs.get('tool_choice',{}).get('function',{}).get('name')=='travel_search_rooms':
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content='',tool_calls=[{
                'name':'travel_search_rooms','id':'recovered-hotels','type':'tool_call','args':{
                    'destination':'New York','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,
                    'rooms':1,'stars':5,'limit':3,'amenities':['swimming_pool']}}]))])
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=json.dumps({'parts':[]})))])
    async def stream(self,messages,**kwargs):
        result=await generate(self,messages,**kwargs);m=result.generations[0].message
        yield ChatGenerationChunk(message=AIMessageChunk(content=m.content,tool_calls=m.tool_calls))
    monkeypatch.setattr(ChatOpenAI,'_agenerate',generate);monkeypatch.setattr(ChatOpenAI,'_astream',stream)
    try:
        result=await service.submit(user,sid,HOTEL,analysis_mode=mode)
        await wait_service(service,result['run_id'])
        run=db.one('SELECT status,error FROM runs WHERE id=?',(result['run_id'],))
        mid=db.one("SELECT MAX(id) n FROM messages WHERE session_id=? AND role='user'",(sid,))['n']
        analysis=stored(db,user,sid,mid)
        answer=db.one("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC",(sid,))['content']
        assert len(initial_calls)==1
        assert analysis['confidence_threshold']==confidence_threshold(mode)
        assert not db.one("SELECT id FROM events WHERE run_id=? AND kind='token' AND payload LIKE '%fields_to_resolve%'",(result['run_id'],))
        assert db.one("SELECT COUNT(*) n FROM memory_l0 WHERE user_id=? AND kind='message' AND source_id=?",(user,str(mid)))['n']==1
        if outcome not in {'valid','transient_recovery'}:
            assert run['status']=='failed'
            assert 'Hotel Omega' not in answer and 'Fresh Hotel' not in answer
            catalog.assert_not_awaited()
            assert analysis['recovery']['status']=='failed'
            assert len(native_calls)<=2 # native retry is bounded, no tool side effects
            return
        assert run['status']=='completed',run
        assert analysis['accepted'] and analysis['recovery']['status']=='recovered'
        assert analysis['tool_task']['action']=='travel_search_rooms'
        assert 'Fresh Hotel' in answer and 'Hotel Omega' not in answer
        catalog.assert_awaited_once()
        args=next(v for v in catalog.call_args.args if isinstance(v,dict) and 'destination' in v)
        assert args['limit']==3 and args['guests']==2 and args['rooms']==1 and args['stars']==5
        assert args['amenities']==['swimming_pool']
        assert set(analysis['recovery']['fields'])==set(analysis['llm_requested_fields'])
        if mode!='llm':assert 'topics' not in analysis['recovery']['fields']
        if mode!='llm':
            assert analysis['prediction']['confidence']['topics']==locked['confidence']['topics']
            assert analysis['field_sources']['topics']['backend']==('gliner' if mode=='auto' else 'laya')
        if mode=='llm':service.analyzer._extract.assert_not_called();service.analyzer.laya.extract.assert_not_awaited()
        state=await service.engine.graph().aget_state({'configurable':{'thread_id':main_thread_id(user,sid)}})
        assert sum(m.type=='human' and m.content==HOTEL for m in state.values['messages'])==1
        assert sum(m.type=='tool' for m in state.values['messages'])==1
        assert not any(m.type=='ai' and '"action": {' in m.content for m in state.values['messages'])
        assert state.values['aster_records']=={}
    finally:
        await service.close();await service.engine.client.close()
