"""Explicit model outputs for native graph tests, without a prompt parser."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock

from personal_agent.nlu import TurnAnalyzer
from personal_agent.nlu_policy import apply
from personal_agent.nlu_schema import Prediction
from test_turn_analysis import Judge,prediction


def model_prediction(mid,text,*,action,topics,entities=(),**updates):
    spans=[dict(type=kind,text=value,source_message=mid,start=text.index(value),
        end=text.index(value)+len(value),confidence=.99,condition='stated') for kind,value in entities]
    return Prediction.model_validate(apply(prediction(mid,action=action,topics=topics,entities=spans,**updates)))


async def install_analysis(service,db,user,session,build):
    """Keep real field selection/repair, using test-supplied model predictions."""
    await service.analyzer.close()
    class ModelJudge:
        model_name='fixture-llm'
        def __init__(self):self.calls=[]
        def with_structured_output(self,schema,**options):
            async def invoke(messages,**kwargs):
                self.calls.append(messages)
                current=json.loads(messages[-1].content)['current_message']
                return await Judge(build(current['id'],current['content'])).with_structured_output(schema,**options).ainvoke(messages,**kwargs)
            return SimpleNamespace(ainvoke=invoke)
    judge=ModelJudge();analyzer=TurnAnalyzer(db,judge);service.analyzer=analyzer;analyzer.model=object()
    def gliner(text,mid,*args):
        raw={};return Prediction.model_validate(apply(build(mid,text),raw)),raw
    async def laya(text,topics,**kwargs):
        current=db.one("SELECT id,content FROM messages WHERE session_id=? AND role='user' ORDER BY id DESC",(session,))
        p,raw=gliner(current['content'],current['id'])
        return p.model_copy(update={'entities':[]}),raw,{}
    analyzer._extract=Mock(side_effect=gliner)
    analyzer.laya.extract=AsyncMock(side_effect=laya)
    return analyzer,judge
