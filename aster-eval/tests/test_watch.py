import pytest
from aster_eval.watch import Watcher,source_fingerprint


async def test_code_changes_are_debounced_and_not_repeated(tmp_path,monkeypatch):
    runtime=tmp_path/'runtime';runtime.mkdir()
    digest=['one'];calls=[]
    monkeypatch.setattr('aster_eval.watch.source_fingerprint',lambda repo:digest[0])
    class TestWatcher(Watcher):
        async def evaluate(self,value):calls.append(value);self.state['last_completed_hash']=value
    w=TestWatcher(tmp_path,runtime,settle=10)
    await w.tick();assert calls==[]
    w.changed-=11;await w.tick();assert calls==['one']
    await w.tick();assert calls==['one']
    digest[0]='two';await w.tick();assert calls==['one']
    w.changed-=11;await w.tick();assert calls==['one','two']


def test_reports_do_not_trigger_code_watch_but_source_changes_do(tmp_path):
    (tmp_path/'personal_agent').mkdir();source=tmp_path/'personal_agent/example.py';source.write_text('original')
    first=source_fingerprint(tmp_path)
    (tmp_path/'.runtime').mkdir();(tmp_path/'.runtime/report.json').write_text('report changed')
    assert source_fingerprint(tmp_path)==first
    source.write_text('changed');assert source_fingerprint(tmp_path)!=first
