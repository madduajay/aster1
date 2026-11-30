"""Synthetic external boundaries; production routing/policy code stays real."""
import asyncio
import json
from types import SimpleNamespace

from availability.contracts import criteria, digest
from personal_agent.browser_policy import action_binding
from personal_agent.browser_tasks import Worker


class TemporalBoundary:
    """Records SDK boundary calls; does not claim to test a Temporal server."""
    def __init__(self):
        self.calls = []
        self.schedules = {}

    async def start_workflow(self, *args, **kwargs):
        self.calls.append({'kind': 'workflow_start', 'id': kwargs['id']})
        return SimpleNamespace(id=kwargs['id'])

    async def create_schedule(self, ident, schedule):
        self.calls.append({'kind': 'schedule_creation', 'id': ident})
        self.schedules[ident] = schedule

    def get_schedule_handle(self, ident):
        async def describe():
            return SimpleNamespace(schedule=self.schedules[ident], info=SimpleNamespace(next_action_times=[]))
        async def delete():
            self.calls.append({'kind': 'schedule_delete', 'id': ident})
            self.schedules.pop(ident, None)
        return SimpleNamespace(describe=describe, delete=delete)


class ProviderBoundary:
    def __init__(self, case_id=''):
        self.calls = []
        self.case_id = case_id

    async def api(self, role, path, user, body=None):
        self.calls.append({'role': role, 'path': path, 'body': body})
        if path == '/v1/watches':
            return {'status': 'watching'}
        if path != '/v1/availability/query':
            raise RuntimeError('Unsupported synthetic provider operation')
        results = []
        for q in body['queries']:
            domain = q['domain']
            c, missing = criteria(domain, q['criteria'])
            qid = q.get('query_id') or 'av-' + digest([
                user, body['session_id'], body.get('scope_id') or body['request_id'], domain, c])[:40]
            result = {'domain': domain, 'criteria': c, 'query_id': qid,
                      'status': 'needs_input' if missing else 'completed',
                      'provenance': 'Company ' + domain, 'available': False, 'options': []}
            if missing:
                result['missing_fields'] = missing
            if domain == 'flights' and not missing:
                result.update(available=True, options=[{
                    'carrier': 'Synthetic Air', 'flight_number': 'SA101',
                    'origin': c['origin'], 'destination': c['destination'],
                    'cabin': c['cabin'], 'departure': c['departure_date'] + 'T09:00:00',
                    'arrival': c['departure_date'] + 'T18:00:00',
                    'return_departure': c.get('return_date', '') + 'T10:00:00',
                    'price': 900, 'currency': 'USD',
                    'source_url': 'https://fixtures.aster.test/flights',
                    'checked_at': '2027-11-15T19:00:00Z'}])
            if domain == 'hotels' and not missing:
                result.update(available=True, options=[{'name':'Harbor Hotel', 'stars':4,
                    'room_type':'Deluxe room','check_in':c['check_in'],'check_out':c['check_out'],
                    'rooms':c['rooms'],'guests':c['guests'],'price':150,'currency':'USD',
                    'source_url':'https://fixtures.aster.test/hotel','checked_at':'2027-11-15T19:00:00Z'}])
            if domain == 'dining' and not missing and self.case_id != 'dining.explicit_monitor':
                result.update(available=True, options=[{'name':c.get('venue') or 'Synthetic Paris Bistro',
                    'times':['19:00'],'source_url':'https://fixtures.aster.test/dining'}])
            results.append(result)
        return {'request_id': body['request_id'], 'results': results, 'research': []}


class BrowserWorkerBoundary:
    """Synthetic Browser Use worker; real BrowserTasks.before/decide/delegate."""
    def __init__(self, manager, case_id):
        self.manager, self.case_id = manager, case_id
        self.calls, self.dispatches = [], []
        manager.start = self.start
        manager.send = self.send

    async def send(self, tid, payload):
        self.dispatches.append({'task_id': tid, **payload})
        if payload.get('decision') == 'deny':
            self.manager.db.execute("UPDATE browser_use_tasks SET status='completed',result=? WHERE id=?",
                                    (json.dumps({'status': 'rejected'}), tid))
            self.manager.workers[tid].changed.set()

    async def start(self, user, run, call_id, task, domains, inspect_only=False, **kwargs):
        db = self.manager.db
        old = db.one('SELECT id FROM browser_use_tasks WHERE call_id=?', (call_id,))
        if old:
            return old['id']
        tid = 'fixture-' + str(len(self.calls))
        self.calls.append({'task': task, 'domains': domains, 'inspect_only': inspect_only})
        db.execute("INSERT INTO browser_use_tasks(id,user_id,run_id,call_id,objective,domains,inspect_only,status,created) VALUES(?,?,?,?,?,?,?,'running',0)",
                   (tid, user, run, call_id, task, json.dumps(domains), int(inspect_only)))
        self.manager.browsers.set_scope(user, run, domains)
        worker = Worker(SimpleNamespace(returncode=0), 'synthetic', user, run, asyncio.Lock())
        self.manager.workers[tid] = worker
        url = 'https://' + (domains[0] if domains else 'fixtures.aster.test') + '/fixture'
        observed = {'url': url, 'text': 'Synthetic public test page', 'links': [], 'prices': []}
        if self.case_id == 'browser.captcha_handoff':
            observed.update(text='Human verification required: CAPTCHA', manual_required=True)
            operation, params = 'request_user', {'prompt': 'Complete the CAPTCHA in the browser', 'kind': 'manual'}
            await self.manager.before(tid, {'seq': 1, 'operation': operation, 'params': params,
                'observed': observed, 'fingerprint': action_binding(operation, params, observed)})
            return tid
        if self.case_id == 'browser.rejected_approval' and not inspect_only:
            observed.update(node={'tag': 'BUTTON', 'role': 'button', 'name': 'Confirm booking',
                                  'type': 'submit', 'visible': True, 'disabled': False},
                            text='Confirm reservation for Harbor Hotel. Total USD 1000.')
            operation, params = 'click', {'index': 1}
            await self.manager.before(tid, {'seq': 1, 'operation': operation, 'params': params,
                'observed': observed, 'fingerprint': action_binding(operation, params, observed)})
            return tid
        if self.case_id == 'browser.rejected_approval':
            result = {'status':'verified','verification':{'success':True,
                'reason':'The selected Harbor Hotel rate is visible: January 19–25, 2028, two adults, USD 1000. No booking was submitted.'},
                'observed_pages':[{'url':url,'title':'Harbor Hotel selected rate'}]}
        elif self.case_id == 'browser.uncertain_submission':
            result = {'status': 'unverified', 'verification': {'success': False,
                       'reason': 'No confirmation could be observed; the outcome remains unknown.'}}
        elif self.case_id == 'dining.observe_only':
            result = {'status':'verified','verification':{'success':True,
                'reason':'Three Paris dinner menus were observed. This is venue research, not table availability.'},
                'observed_pages':[{'url':url,'title':'Paris dinner menus'}],
                'venues':[{'name':'Paris Bistro A','cuisine':'French','price_band':'moderate'},
                          {'name':'Paris Bistro B','dietary_options':['vegetarian']},
                          {'name':'Paris Bistro C','style':'formal'}]}
        elif self.case_id == 'research.appointment_and_form':
            result = {'status': 'verified', 'verification': {'success': True,
                       'reason': 'Synthetic clinic listings and an unsubmitted blank intake form were observed.'},
                      'observed_pages': [{'url': url, 'title': 'Synthetic travel clinic'}],
                      'form_fields': {}, 'appointment_slots': ['2027-11-20T10:00:00-07:00']}
        else:
            result = {'status':'blocked','message':'No supported browser evidence for this scenario.'}
        db.execute("UPDATE browser_use_tasks SET status='completed',result=? WHERE id=?", (json.dumps(result), tid))
        worker.changed.set()
        return tid


class SearchBoundary:
    def __init__(self, case_id=''):
        self.responses = SimpleNamespace(create=self.create)
        self.case_id = case_id

    async def create(self, **kwargs):
        domains = kwargs['tools'][0].get('filters', {}).get('allowed_domains') or ['fixtures.aster.test']
        suffix = 'fixture-restaurants' if self.case_id.startswith('dining.') else 'fixture-tourism' if self.case_id.startswith('travel.') else 'fixture-clinic'
        url = 'https://' + domains[0] + '/' + suffix
        title = 'Synthetic restaurant source' if self.case_id.startswith('dining.') else 'Synthetic destination source' if self.case_id.startswith('travel.') else 'Synthetic clinic source'
        annotation = SimpleNamespace(type='url_citation', url=url, title=title)
        text = ('Synthetic travel clinic near Phoenix offers appointment search and an unsubmitted intake form. ' + url)
        if self.case_id.startswith('dining.'):
            text = ('Synthetic research evidence: Paris Bistro A (French, moderate price), Paris Bistro B (vegetarian options), '
                    'and Paris Bistro C (formal dining) offer dinner menus in Paris. Each is a research candidate, '
                    'not verified table availability. Use Dining to check January 20, 2028, for two. '+url)
        elif self.case_id.startswith('travel.'):
            text = 'Synthetic destination evidence: Dubai Museum and Creek Promenade are sightseeing candidates. '+url
        if not self.case_id.startswith(('travel.','dining.','research.')):
            return SimpleNamespace(output_text='No additional supported research evidence was returned.',output=[])
        return SimpleNamespace(output_text=text,
            output=[SimpleNamespace(type='message', content=[SimpleNamespace(annotations=[annotation])])])

    async def close(self):
        pass
