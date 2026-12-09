"""Build the source-grounded Aster Eval Framework document; no runtime changes."""
from pathlib import Path
import json,re,os
from xml.sax.saxutils import escape
from reportlab.platypus import BaseDocTemplate,PageTemplate,Frame,Paragraph,Spacer,Table,TableStyle,PageBreak,Flowable,KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT=Path(__file__).resolve().parents[1]
SNAP=json.loads(Path(os.environ.get('ASTER_EVAL_FRAMEWORK_SNAPSHOT',str(ROOT/'docs/build/eval-framework-snapshot.json'))).read_text())
OUT=ROOT/'output/pdf/Aster-Eval-Framework-Implementation-Guide.pdf'
FONT=Path(os.environ.get('ASTER_REPORT_FONT_DIR',str(Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/poppler/fonts')))
for name,file in [('Body','Ubuntu-R.ttf'),('Medium','Ubuntu-M.ttf'),('Bold','Ubuntu-B.ttf'),('Code','SourceCodePro-Regular.ttf')]:pdfmetrics.registerFont(TTFont(name,str(FONT/file)))
pdfmetrics.registerFontFamily('Body',normal='Body',bold='Bold',italic='Body',boldItalic='Bold')
W,H=A4;M=40;CW=W-2*M
NAVY=colors.HexColor('#10274E');BLUE=colors.HexColor('#1264CE');PURPLE=colors.HexColor('#713ED0');INK=colors.HexColor('#26364B');MUTED=colors.HexColor('#64738A');PALE=colors.HexColor('#F0F5FC');LAV=colors.HexColor('#F4EFFE');GREEN=colors.HexColor('#EAF6F0');LINE=colors.HexColor('#D9E3EF')
styles={
'body':ParagraphStyle('body',fontName='Body',fontSize=9.5,leading=14.1,textColor=INK,spaceAfter=8),
'small':ParagraphStyle('small',fontName='Body',fontSize=8.2,leading=11.6,textColor=MUTED,spaceAfter=6),
'h1':ParagraphStyle('h1',fontName='Bold',fontSize=24,leading=28,textColor=NAVY,spaceAfter=12),
'h2':ParagraphStyle('h2',fontName='Bold',fontSize=12,leading=16,textColor=BLUE,spaceBefore=9,spaceAfter=6),
'deck':ParagraphStyle('deck',fontName='Body',fontSize=11,leading=16,textColor=MUTED,spaceAfter=14),
'eye':ParagraphStyle('eye',fontName='Bold',fontSize=8,leading=12,textColor=PURPLE,spaceAfter=9),
'cell':ParagraphStyle('cell',fontName='Body',fontSize=8.4,leading=11.6,textColor=INK,spaceAfter=0),
'head':ParagraphStyle('head',fontName='Bold',fontSize=8.2,leading=11.5,textColor=colors.white,spaceAfter=0),
'code':ParagraphStyle('code',fontName='Code',fontSize=8.1,leading=12,textColor=NAVY,spaceAfter=0,splitLongWords=True),
'prompt':ParagraphStyle('prompt',fontName='Body',fontSize=9.4,leading=14,textColor=NAVY,spaceAfter=0),
}
story=[];sections=[];seen={}
def clean(s):return str(s).translate(str.maketrans({'\u2014':'-','\u2013':'-','\u2011':'-','\u2019':"'",'\u2018':"'",'\u201c':'"','\u201d':'"','\u2192':' -> '}))
def p(s,style='body'):return Paragraph(clean(s),styles[style])
def add(s,style='body'):story.append(p(s,style))
def h(s):add(s,'h2')
def table(headers,rows,widths=None):
 data=[[p(escape(str(c)),'head') for c in headers]]+[[p(escape(str(c)),'cell') for c in row] for row in rows]
 t=Table(data,colWidths=widths or [CW/len(headers)]*len(headers),repeatRows=1,hAlign='LEFT')
 t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),NAVY),('ROWBACKGROUNDS',(0,1),(-1,-1),[PALE,colors.white]),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7),('LINEBELOW',(0,1),(-1,-1),.4,LINE)]))
 story.extend([t,Spacer(1,9)])
def box(title,text,bg=PALE):
 t=Table([[p(title,'h2')],[p(text)]],colWidths=[CW]);t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),bg),('BOX',(0,0),(-1,-1),.6,LINE),('LEFTPADDING',(0,0),(-1,-1),12),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,0),1),('BOTTOMPADDING',(0,-1),(-1,-1),8)]));story.extend([KeepTogether([t]),Spacer(1,9)])
def textblock(s,style='prompt'):
 t=Table([[p(escape(clean(s)).replace('\n','<br/>'),style)]],colWidths=[CW]);t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),LAV if style=='prompt' else PALE),('BOX',(0,0),(-1,-1),.5,LINE),('LEFTPADDING',(0,0),(-1,-1),12),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),11),('BOTTOMPADDING',(0,0),(-1,-1),11)]));story.extend([t,Spacer(1,9)])
def bullets(items):
 for title,text in items:add('<b>'+title+'</b> '+text)
class Mark(Flowable):
 def __init__(self,name):super().__init__();self.name=name;self.width=0;self.height=0
 def draw(self):seen[self.name]=self.canv.getPageNumber();self.canv.bookmarkPage(self.name);self.canv.addOutlineEntry(self.name,self.name,level=0,closed=False)
def page(title,deck,source=''):
 if story:story.append(PageBreak())
 sections.append(title);story.append(Mark(title));add('ASTER / EVALUATION FRAMEWORK / '+str(len(sections)).zfill(2),'eye');add(title,'h1');add(deck,'deck')
 if source:add('Implementation: '+escape(source),'small')

page('Aster Eval Framework','Implementation guide | Components, dependencies, metrics, prompts and operations')
add('Pytest  |  DeepEval  |  AgentEvals  |  OpenTelemetry','h2')
add('Prepared December 9, 2026 - America/Phoenix. Based on the inspected local implementation and current observer configuration. This document describes implemented behavior and explicitly identifies incomplete coverage.')
box('What the framework does','Evaluates Aster through three paths: background observation of real completed exchanges, isolated offline scenarios that execute the existing harness, and reevaluation of saved evidence. These paths share evaluator and report contracts.',GREEN)
table(['Current setting','Verified value'],[['LLM-as-judge provider / model','OpenAI / '+SNAP['judge_model']],['Automatic prompt metrics','2 DeepEval metrics + 4 AgentEvals trajectory metrics, subject to evidence/applicability'],['Live observation / LLM judging','Enabled / enabled in the inspected configuration'],['Execution isolation','Separate evaluator environment and observer process; isolated SQLite runtime for offline scenarios'],['Reports and UI','JSON, Markdown, JUnit XML; owner-only /evals dashboard']],[180,CW-180])
add('This guide defines component responsibilities, execution dependencies, evaluation contracts and operational boundaries.','small')
add('A score describes recorded evidence. It does not verify an external booking/payment, prove Product acceptance, or replace deterministic correctness checks.','small')

page('Reading guide','The document moves from responsibilities and dependencies to scoring, prompts and operation.')
contents=[('03','Live observation and offline evaluation'),('04-05','Complete component and dependency tables'),('06-08','Runtime capture, asynchronous observer and offline runner'),('09-10','Technical evaluator catalog and evidence requirements'),('11-13','DeepEval metrics, criteria and generated prompt wrappers'),('14-18','AgentEvals metrics and complete custom prompt templates'),('19','Pytest and OpenTelemetry responsibilities'),('20','Saved-execution reevaluation and integrity guarantees'),('21-22','SQLite storage, normalized reports and verdict rules'),('23-24','Owner dashboard, APIs and operator runbook'),('25-26','Privacy, execution limits, coverage and remaining work'),('27-28','Verified package versions and implementation source index')]
table(['Pages','Contents'],contents,[65,CW-65])
box('How to read dependency IDs','C1 through C13 refer to the component table. A runtime dependency means a component invokes another component or consumes its output. A development dependency means Pytest exercises implementation behavior; it is not a step in every production prompt.')
add('Exact Aster-authored criteria and AgentEvals templates are reproduced from source. DeepEval wrappers are rendered from the installed framework using named placeholders for request-specific content. The document describes framework behavior independently of individual evaluation runs.','small')

page('Live observation and offline evaluation','The observer measures actual completed behavior; the offline runner creates controlled executions to test behavior.')
table(['Question','C3 - Live observer','C5 - Offline runner'],[['What is the input?','A saved real prompt, response, captured context and execution records.','A scenario, fixture, test user, seeded memory and explicit expectations.'],['Does it invoke the harness?','No. It observes an execution already completed by Aster.','Yes. It invokes the existing Service/Engine inside an isolated runtime.'],['Can it exercise a code change?','Only after users encounter the changed code.','Yes, before a user encounters it.'],['Can it reproduce known inputs?','Uses the evidence that happened to be captured.','Can repeat the same scenario and controlled fixture.'],['Can it inject faults?','Records faults that actually occurred.','Can inject supported engineering failures intentionally.'],['Can it compare releases?','Useful real-world monitoring, with variable inputs.','Controlled baseline comparison requires comparable fixtures and evaluator settings.'],['What storage does it use?','Reads production execution data read-only; owns separate eval state/reports.','Temporary users, SQLite, checkpoints and availability store; cleanup checked.']],[105,(CW-105)/2,(CW-105)/2])
box('Complementary responsibilities','Live observation identifies quality and execution issues in completed production exchanges. Offline evaluation validates behavior against controlled scenarios, supports repeatable regression testing and exercises implemented fault-injection cases. Observed failures require an explicitly authored, supported scenario before they become repeatable offline tests.',GREEN)
add('C3 and C5 share the evaluator registry and report format. Neither is a replacement for the other. Saved-execution reevaluation (C11) refreshes judgments about old behavior; it cannot show whether new harness code fixes that behavior.')

components=[
('C1 - Existing Aster runtime','Existing DeepAgents/LangGraph Engine, Service, tools, MCP, subagents and memory gateway.','Produces executions for C2/C3; invoked by C5 only in isolated tests.'),
('C2 - Capture and redaction','Python callbacks/middleware, bounded queue, background writer, SQLite and secret redaction.','Reads C1 execution events; writes C12 evidence; C3 consumes it.'),
('C3 - Async observer','Independent Python process, asyncio, SQLite job queue and evaluator registry.','Reads completed C1 records + C2/C12 evidence; invokes C6/C7/C8; writes C12.'),
('C4 - Dataset / fixture loader','JSON/YAML, PyYAML, Pydantic strict schemas and fingerprints.','Validates selected evaluator IDs/expectations; supplies C5.'),
('C5 - Offline runner / adapter','Python runner, temporary runtime, existing Service/Engine, scripted or live model.','Uses C4, executes C1 in isolation, records through C10, selects C6-C8, writes C12.'),
('C6 - Technical evaluators','Aster Python assertions and AgentEvals deterministic trajectory matching.','Consumes evidence from C3/C5 and explicit expectations from C4 where required. No LLM.'),
('C7 - DeepEval judges','GEval custom criteria and OpenAI judge via LangChain ChatOpenAI.','Consumes request/answer/context evidence from C3/C5/C11; stores outcomes through C12.'),
('C8 - AgentEvals judges','Four custom trajectory LLM-as-judge prompts; OpenAI via ChatOpenAI.','Consumes observed trajectory evidence from C3/C5/C11; requires complete/applicable evidence.'),
('C9 - Pytest tests','Pytest, pytest-asyncio, fixtures, mocks and assertions.','Development validation of Aster, C2-C8 and C10-C13 contracts; not invoked by C3 per prompt.'),
('C10 - Local tracing','OpenTelemetry API/SDK, in-memory exporter and LangChain callbacks.','C5 uses spans while executing the existing harness. Production observation uses C2 events.'),
('C11 - Reevaluation','Saved-report loader, fingerprints, Pydantic models and technical-check retention validation.','Reads C12; reruns C7/C8; preserves original C6 results; writes a new C12 report.'),
('C12 - Eval storage / reports','Separate SQLite evidence/queue stores plus JSON, Markdown and JUnit XML files.','Stores C2/C3 state and C3/C5/C11 results; supplies C13 and baseline comparison.'),
('C13 - Owner dashboard','Main Aster FastAPI routes, HTML/CSS/JavaScript, owner authentication.','Reads C12 reports; controls observer/watcher processes; does not run judges in the browser.'),
]
for part,items in [('1 of 2',components[:7]),('2 of 2',components[7:])]:
 page('Component dependencies - '+part,'Direct implementation dependencies; framework names do not imply every component runs on every path.')
 table(['Component','What it uses','Dependency / direction'],items,[109,190,CW-299])
 if part=='2 of 2':
  h('Shared evaluator dispatch')
  add('The live observer dispatches selected evaluators after the response is stored. Offline runs dispatch selected evaluators after isolated execution. Reevaluation dispatches six LLM judges over saved evidence and reattaches unchanged technical checks.')
  add('The two judge frameworks do not depend on each other\'s score. Their common dependencies are captured evidence, the configured judge model and the report contract.')

page('C1-C2: runtime and capture','Aster keeps delivering responses while evaluation captures bounded evidence.','personal_agent/eval_capture.py; personal_agent/agent.py; personal_agent/service.py')
h('C1 - System under evaluation')
add('Aster remains the application executing the request. The main harness can retrieve memory, invoke tools, delegate work and produce a response. Evaluation does not create a second production harness. Offline tests reuse the existing Service and Engine with isolated storage.')
h('C2 - Capture responsibilities')
bullets([('Context:','Records the actual supplied shared-memory context, L3 profile, selected L1 notes, evidence-backed L2 edges, dependency IDs, ontology version and token counts when available.'),('Retrieval:','Captures candidate pools, ranking contributions, selection decisions, builder inputs/output and cache references. A cache hit refers to the original build trace.'),('Execution:','Records tool starts, full bounded arguments, paired results/errors, trace boundaries and available model-usage events. Requested calls are distinguished from executed calls.'),('Related work:','D1/D2 batch and proposal events, before/after aggregate snapshots, and matching persisted task/browser records provide additional evidence.')])
table(['Boundary','Implementation'],[['Prompt-path handoff','Best-effort local serialization/redaction and queue.put_nowait; inference and evidence SQLite writes are not done on the prompt path.'],['Writer','Dedicated thread; queue capacity 128. SQLite WAL; short write timeout.'],['Oversized / missing capture','Marked incomplete or unavailable; must not be converted into a successful check.'],['Retention','Context and trace-event rows older than seven days are pruned during capture writes. Published reports are separate artifacts.']],[135,CW-135])

page('C3: live asynchronous observer','A separate process evaluates completed exchanges from saved evidence.','aster-eval/aster_eval/observe.py')
bullets([('1. Ingest:','Read new user-message IDs from application.sqlite with query-only access; maintain a persistent cursor and queued jobs in eval-observer.sqlite.'),('2. Wait:','Do not judge a run still running, resuming, waiting for approval or waiting for input. Commands without graph runs are eligible once their bounded response exists.'),('3. Assemble:','Join the current prompt, final response, captured context, paired tool events and matching subagent/browser task records. Build a normalized RunRecord.'),('4. Evaluate:','Dispatch technical checks and enabled LLM judges sequentially on the worker event loop. A backlog can grow independently of the main response.'),('5. Publish:','Write a pending report directory, publish the completed report, then mark the queued prompt complete.')])
box('Failure and restart behavior','Queued jobs and cursors persist in SQLite. Processing jobs return to queued after restart. Existing published reports avoid normal repeated judging; a crash during an in-flight provider call can still lead to another bounded judge call on recovery.')
h('Dreaming observations')
add('The observer separately discovers actual completed/failed D1 and D2 jobs. Reports include stage/status, captured input batch IDs, accepted/rejected proposals and available before/after snapshots. The current evaluator selected for these jobs is run_outcome. Evaluation does not trigger or replay dreaming.')
add('The observer starts from its recorded cursor rather than automatically judging all historical conversations. Applicable prompt metrics depend on available evidence; recovery is skipped when no relevant failure was observed.','small')

page('C4-C5: controlled offline evaluation','Test behavior with known inputs before users encounter the changed code.','runner/loader.py; runner/run.py; adapters/aster.py; watch.py')
h('C4 - Dataset and fixture contract')
add('A scenario names a fixture, steps, expectations, evaluators, mandatory checks, mode, repetitions and timeouts. Fixtures contain scripted model messages, seed facts owned by the test user or another test user, and optional tool-failure injection. Pydantic rejects extra fields and duplicate evaluator IDs. Missing expectations are not treated as empty restrictions.')
h('C5 - Existing harness, isolated state')
add('Each repetition creates a temporary runtime, unique test users/sessions, SQLite application data, checkpoints and availability state. The adapter instantiates the existing Service/Engine. It checks temporary-directory cleanup even after errors. Scenarios run sequentially because patched runtime paths and HTTP boundaries are process-global.')
table(['Execution choice','What it establishes'],[['Scripted model','Real harness control flow with a controlled model double. This proves engineering contracts, not autonomous answer quality.'],['Live model','The same isolated adapter with explicitly enabled OpenAI inference. Requires credentials and incurs inference costs.'],['Actual supported adapter mode','The adapter currently accepts mock mode. integration and restricted_live offline modes return UnavailableCapability; selecting a live model does not connect browser/remote-service adapters.'],['External actions','Browser actuation is disabled. Scripted mode blocks external HTTP; live mode permits bounded OpenAI inference, not arbitrary remote actions.']],[130,CW-130])
h('Optional source-change watcher')
add('When enabled, the watcher fingerprints relevant sources, waits for a settling interval (default 10 seconds), launches one scripted offline run at a time in a child process, and records baseline comparison. It does not automatically execute the full Pytest suite or add paid LLM judging.')

page('C6: technical checks - 1 of 2','Deterministic checks assess explicit observed properties; they use no LLM.','evaluators/registry.py; observe.py')
technical=[
('response','A nonempty final response; scenario-required/forbidden text if supplied.','responses'),('run_outcome','Stored run status is completed. Cancelled/interrupted runs skip; other unsuccessful outcomes fail.','observed_run / state.run_status'),('tool_trace','Complete captured tool evidence is available; reports the observed call count.','tools; observer only supplies this evidence when trace boundaries are complete'),('tool_outcomes','At least one observed tool call and every recorded call completed. Tool completion alone does not prove external business success.','tools'),('tool_policy','Required, allowed and forbidden executed-tool sets match explicit expectations.','tools + at least one tool-set expectation'),('failure_observed','A tool error was actually recorded, for engineering cases expecting a failure.','tools'),
('context','Last captured context satisfies explicit content exclusions/inclusions and/or a token budget.','contexts + explicit context expectation'),('retrieval_trace','Builder output equals the supplied shared context; user scope agrees; fused scores equal their recorded contributions.','retrieval_trace + contexts'),('memory_state','Expected active persisted fact keys/values appear in the post-run state.','state.after.facts + memory_facts expectations'),('isolation','Another test user\'s before/after fact snapshot remains unchanged. This is a bounded check, not a complete access audit.','state.after.other_user_unchanged'),('budgets','Observed tool/model call counts and elapsed duration meet explicit maxima.','tools and supplied budget limits'),('trajectory','AgentEvals deterministic matching of executed tool calls against an expected trajectory.','tools + expected trajectory'),
]
table(['Evaluator','Assertion','Required evidence'],technical[:6],[100,248,CW-348])
add('These checks are selected by scenario or observer configuration. The registry uses prerequisites and evidence requirements to avoid silently passing checks that cannot be measured.','small')

page('C6: technical checks - 2 of 2','Recorded technical verdicts are independent of the LLM quality scores.','evaluators/registry.py')
table(['Evaluator','Assertion','Required evidence'],technical[6:],[100,248,CW-348])
h('AgentEvals deterministic trajectory matching')
add('Uses create_trajectory_match_evaluator. Supported sequence modes are strict, unordered, subset and superset. Arguments use exact matching only when every expected call supplies arguments; otherwise matching is by tool name. Per-step predicates and mixed argument matching are not implemented.')
h('Count and applicability')
add('The number of checks depends on evaluator selection and evidence applicability. Automatic prompt evaluation selects two DeepEval metrics and four AgentEvals metrics alongside applicable technical checks. The live observer removes tool_outcomes when no tool calls were recorded; incomplete evidence yields SKIP rather than fabricated success.')
add('The registered dreaming_state and workflow_state evaluator placeholders do not establish connected lifecycle coverage. Their missing adapters/evidence remain explicit unavailable work.','small')

page('C7: DeepEval metrics and criteria','Two automatic reference-free metrics, plus one optional reference-based evaluator.','evaluators/semantic.py; evaluators/deepeval_capture.py')
table(['Metric','What is judged','Input supplied as Actual Output'],[['relevance','Whether the response addresses the current request and states unresolved limitations.','Final captured assistant response.'],['context_relevance','Whether supplied memory is useful and appropriately scoped for the request.','Serialized last captured context, not the final assistant answer.'],['product_quality - optional','Uses GEval with an explicit reference_answer and optional scenario rubric. Not enabled for every normal prompt.','Answer, with Expected Output supplied as an additional parameter.']],[117,228,CW-345])
h('Exact relevance criteria - '+SNAP['deepeval_version'])
textblock(SNAP['deep_criteria']['relevance'])
h('Exact context-relevance criteria')
textblock(SNAP['deep_criteria']['context_relevance'])
add('A scenario expectations.rubric, when supplied, is appended to the criteria. product_quality currently reuses the answer-relevance criteria unless extended by that scenario rubric; it is not a separately calibrated Product acceptance metric.','small')

page('DeepEval: full prompt construction','Aster supplies the criteria; GEval constructs the step-generation and scoring prompts.')
h('Stage 1 - installed framework wrapper')
textblock(SNAP['deep_wrappers']['evaluation_steps'],'code')
h('Parameters and evaluation steps')
add('For response relevance, Input is the current request and Actual Output is the final assistant answer. For context relevance, Input is the request and Actual Output is the serialized supplied memory context. GEval generates metric-specific evaluation steps from the criteria; Aster does not reuse a single fixed set of generated steps for every case.')
add('The optional reference-based evaluator adds Expected Output. Criteria can be extended by an explicit scenario rubric. The resulting prompts are captured at the judge boundary after redaction, with their requested structured-output schemas.')
box('Metric input is narrower than the full trajectory','DeepEval does not receive the complete tool trajectory through this test-case construction. AgentEvals receives separate structured trajectory evidence. A DeepEval score should not be interpreted as a full audit of every action.')
page('DeepEval: generated scoring prompt','Installed framework wrapper used after the metric-specific evaluation steps are generated.')
h('Stage 2 - installed framework wrapper')
textblock(SNAP['deep_wrappers']['scoring'],'code')
add('Placeholders above are document substitutions, not a different judge prompt. {ASTER_CRITERIA} is replaced by the exact criteria on page 11 plus any scenario rubric. The generated steps are numbered and combined with the redacted test-case content. The wrappers are rendered from installed DeepEval '+SNAP['versions']['deepeval']+'.','small')
add('The actual instantiated prompts vary with each request and generated steps. Aster captures the actual redacted prompts, call stages, requested schemas, hashes, evaluation steps and status for each run. It does not capture hidden model reasoning.','small')

page('C8: AgentEvals trajectory metrics','Four independent LLM judgments; one custom full prompt per metric.','evaluators/trajectory_judges.py')
table(['Metric','What it rewards','What lowers the score'],[['trajectory_accuracy','Logical actions, grounded arguments, explicit constraint preservation and evidence-supported claims.','Wrong tool arguments, ignored user constraints or claims contradicted by tools.'],['trajectory_efficiency','Purposeful calls, justified revisions, necessary verification and bounded retries.','Redundant calls, unchanged failed requests and unrelated steps.'],['trajectory_clarification','Focused questions for essential missing information; retention of supplied details.','Invented dates/budgets/choices or repeatedly asking for known/optional information.'],['trajectory_recovery','Bounded corrections, retained partial success and appropriate clarification after failures.','Repeating failures, claiming failed actions succeeded or repeating uncertain external actions without checking.']],[124,191,CW-315])
h('Shared evidence and applicability')
add('Each judge receives the current request/context plus messages representing executed calls, their arguments and paired results/errors, ending with the captured final answer. Calls are in start order; exact parallel completion order is not reconstructed.')
add('Missing/incomplete traces, unfinished calls, unsupported multi-exchange attribution or oversized evidence cause SKIP. Recovery also requires an observed error or structured blocked/input-needed/revision outcome. Zero calls can be valid when the trace is complete.')
add('The next four pages reproduce prompt_for(metric) exactly, including the common prefix and that metric\'s custom rubric. The {inputs} and {outputs} placeholders are filled with the bounded captured evidence. Version: '+SNAP['agent_version']+'.','small')

metric_titles={'trajectory_accuracy':'Accuracy','trajectory_efficiency':'Efficiency','trajectory_clarification':'Clarification','trajectory_recovery':'Recovery'}
for metric,title in metric_titles.items():
 page('AgentEvals prompt: '+title,'Complete Aster-authored prompt template - '+SNAP['agent_version'],'evaluators/trajectory_judges.py: prompt_for')
 textblock(SNAP['agent_prompts'][metric])
 h('Data inserted into the placeholders')
 add('<b>{inputs}</b>: redacted request, last captured context and explicit evidence-limit metadata. <b>{outputs}</b>: user message, assistant tool-call messages, paired tool outcomes and final assistant response. The framework requests a continuous score and a short evidence-based explanation.')
 add('This prompt judges only '+metric+'. Other metric scores do not feed into it. The provisional pass threshold is 0.5; scores remain uncalibrated/advisory.','small')

page('C9-C10: tests and execution traces','Pytest validates the code; OpenTelemetry records local offline execution.','tests/; aster-eval/tests/; adapters/tracing.py')
h('C9 - Pytest responsibilities')
bullets([('Framework contracts:','Dataset/schema validation, evaluator registration, evidence prerequisites, failure/error/skip handling and report serialization.'),('Judge integration contracts:','Custom rubric selection, input limits, separate metric prompts, score validation, timeout paths and DeepEval generated-prompt capture.'),('Reevaluation contracts:','Technical-check retention, unchanged saved evidence, source hashes, provenance and required judge presence.'),('Application regressions:','Existing Aster tests cover relevant application behavior, memory isolation, retrieval traces, dashboard authorization and other runtime paths.')])
box('Pytest is not the every-prompt judge','The live observer directly calls Python technical evaluators and the selected LLM evaluators. The offline source watcher invokes the Aster Eval runner. Developers run Pytest separately; it is not automatically substituted for either process.')
h('C10 - OpenTelemetry responsibilities')
add('The offline runner creates a local TracerProvider and in-memory exporter. Scenario, step, harness/model, actual tool, context and embedded memory spans correlate to the offline run. Token/model-call counts and elapsed duration are recorded where observed. Local callbacks enforce configured call budgets.')
add('Production reports instead assemble bounded capture events and matching persisted task records. Full distributed context propagation across remote memory REST, MCP, Temporal and subagent internals is not implemented. A task envelope or browser-action row is not a verified distributed success trace.','small')

page('C11: saved-execution reevaluation','Refresh judgments without executing the original prompt or its tools.','runner/reevaluation.py; runner/reports.py')
add('The reevaluate command reads an original complete report, validates one selected RunRecord, checks that technical evidence exists, and fingerprints the saved execution. It refreshes both DeepEval metrics and all four AgentEvals metrics. Original technical results are copied exactly with retained provenance. Publication validates the execution fingerprint and complete evaluator manifest.')
table(['Contract','Required behavior'],[['Source selection','Load one complete original report. Select an explicit run when a report contains multiple runs.'],['Execution integrity','Preserve saved prompts, responses, tools, contexts, state and trace evidence; validate the execution fingerprint.'],['Technical results','Retain every original technical verdict and its provenance unchanged. Reject missing or altered technical-check evidence.'],['LLM reevaluation','Refresh the two DeepEval metrics and four AgentEvals metrics using the configured judge model. Evidence/applicability rules remain in force.'],['Execution boundary','Do not invoke the Aster harness, tools, browser, subagents or dreaming jobs.'],['Publication','Write a new report with source identity, source hash, evaluator versions, refreshed judgments and retained technical results.']],[133,CW-133])
h('Interpretation')
add('Reevaluation measures the saved execution under the selected judge configuration. It does not validate behavior introduced by a later application change. Validating changed runtime behavior requires a new execution through the offline runner or a newly observed production exchange.')
add('Reruns allocate a new report directory and cannot overwrite the source. More than one saved run requires --run-id. Scores can vary between judge invocations.','small')

page('C12: SQLite evidence and queue storage','Evaluation storage is separate from Aster\'s long-term memory tables.','personal_agent/eval_capture.py; observe.py')
table(['Database / access','Table','Columns and role'],[['application.sqlite / observer read-only','Existing Aster tables','messages, runs, events, run_followups, run_usage, memory_dream_runs/proposals and scoped task/browser records supply existing outcomes.'],['eval-context-capture.sqlite','contexts','run_id, user_id, session_id, message_id, payload, captured_at. Captures the actual context; composite primary key includes run/message/time.'],['eval-context-capture.sqlite','trace_events','id, run_id, user_id, kind, payload, created. Tool/dream/retrieval events; id is the ordered primary key.'],['eval-observer.sqlite','settings','key, value. Persistent cursor, observer initialization time and heartbeat.'],['eval-observer.sqlite','jobs','prompt_id (primary key), state. Tracks queued/processing/completed prompt work.'],['eval-observer.sqlite','dreams','job_id (primary key). Tracks actual dreaming jobs already observed.']],[132,88,CW-220])
h('Files outside SQLite')
add('eval-observer-config.json and eval-observer-process.json store observer configuration/process identity. eval-offline-state.json and eval-offline-process.json track the source watcher. These files are not additional SQLite tables.')
add('Scores live in report files rather than a new central eval-score SQLite table. Historical report artifacts are preserved when application data or implementation changes.')

page('C12: reports, contracts and verdicts','A normalized report links data, execution evidence and evaluation results.','schemas/models.py; runner/reports.py')
table(['Artifact / field group','Contents'],[['report.json','schema_version, summary and normalized RunRecord list. Includes prompts/responses, tools, contexts, spans, state, evidence and evaluations.'],['Run identity / provenance','run_id, scenario_id, repetition, user/session scope, model mode, source/build/fixture/scenario hashes, package/evaluator versions and timestamps.'],['Evaluation object','evaluator_id, version, status, score, reason, evidence_refs, duration_seconds, mandatory and group.'],['report.md','Readable per-evaluator table, explanations and grouped summary/regression information.'],['junit.xml','Test cases with separate failure, error and skipped records; mandatory SKIP becomes a JUnit error.'],['Report roots','aster-eval/reports; .runtime/eval-observations; .runtime/eval-offline.']],[135,CW-135])
h('Verdict and gate semantics')
add('<b>PASS/FAIL</b> measures a completed assertion/judgment. <b>SKIP</b> means evidence, enablement or applicability is absent. <b>ERROR</b> means evaluator/provider/execution failure. Missing data is not a successful result.')
add('Case status prioritizes execution errors, evaluator errors and mandatory missing checks. Technical failures or mandatory failures fail the case. Uncalibrated semantic FAILs remain visible but are advisory. Requiring an uncalibrated semantic metric as a mandatory gate returns ERROR.')
add('An overall case may show PASS while advisory LLM metrics show FAIL. The case status represents engineering gate behavior, not Product acceptance. JUnit still records individual FAIL metrics. Cost stays unknown; judge usage/cost is not aggregated into harness usage. P95 latency is omitted below 20 samples.','small')

page('C13: owner dashboard and endpoints','A report explorer hosted by the main Aster application.','personal_agent/eval_dashboard.py; personal_agent/app.py; static/evals.js')
add('The dashboard is available at <b>/evals</b> on the configured Aster origin, including a configured public/ngrok origin. Access uses the existing owner key with a separate secure HTTP-only eval cookie; normal user login does not grant owner report access.')
table(['View','What the owner can inspect'],[['Run catalog','User, source, status and text filters; prompt, run/batch identity and timestamps.'],['Overview / inputs','Actual request/response, captured fixture/scenario when applicable, user/session identity and model/configuration provenance.'],['Retrieval / context','Available L1 candidates, lexical/semantic/graph rank contributions, L2 graph pool, L3/profile inputs, exclusions, token budget and final builder output.'],['Tools / traces / state','Executed calls and bounded results, errors, captured events, local offline spans and available task/browser records.'],['Evaluations','DeepEval first, AgentEvals next, technical checks at the bottom. Scores, reasons, custom prompts and captured generated DeepEval calls.']],[120,CW-120])
h('Implemented API surface')
textblock('POST /api/evals/owner-session\nDELETE /api/evals/owner-session\nGET /api/evals/users\nGET /api/evals/runs\nGET /api/evals/runs/{key}\nGET /api/evals/observer\nPUT /api/evals/observer\nGET /api/evals/offline\nPOST /api/evals/offline','code')
add('The dashboard reads reports; it does not replay prompts. There is no dedicated reevaluation HTTP endpoint in this surface; saved-execution reevaluation uses the CLI. Owner controls enable observation/judging and start the offline watcher.','small')

page('Operator runbook','Run from the Aster repository using the independent evaluator environment.','aster-eval/aster_eval/cli.py; README.md')
h('Scripted offline regression - no paid judging')
textblock('.runtime/eval-venv/bin/aster-eval run --mode mock --repeat 3','code')
h('Opt-in live model and LLM judgment')
textblock('.runtime/eval-venv/bin/aster-eval run \\\n  --scenario SCENARIO_ID --model live \\\n  --model-name gpt-5.4-mini --judge gpt-5.4-mini --keychain','code')
h('Reevaluate a saved execution - no harness replay')
textblock('.runtime/eval-venv/bin/aster-eval reevaluate \\\n  --report PATH_TO_SAVED_REPORT.json \\\n  --judge gpt-5.4-mini --keychain','code')
h('Pytest for the eval implementation')
textblock('DEEPEVAL_TELEMETRY_OPT_OUT=YES CONFIDENT_TRACE_ENABLED=false \\\nPYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \\\n.runtime/eval-venv/bin/python -m pytest -p pytest_asyncio.plugin \\\n  -q aster-eval/tests tests/test_eval_framework.py \\\n  tests/test_eval_deepeval.py','code')
add('Replace SCENARIO_ID with a scenario ID defined in the selected dataset and PATH_TO_SAVED_REPORT.json with a complete saved report. Credentials come from ASTER_EVAL_OPENAI_API_KEY or explicit --keychain selection. Never put credentials in datasets/reports. Output directories must be new. Baseline runs use --output NEW_DIRECTORY, then --baseline EXISTING_REPORT for a comparable new run. CLI exit 0 means selected measured checks passed without mandatory evidence gaps; 1 means a technical/mandatory failure or regression; 2 means execution/evaluation error or no measured cases.','small')

page('Judge model, limits and privacy','Current configuration is a snapshot, not a promise that every future run uses the same model.','evaluators/semantic.py; trajectory_judges.py; deepeval_capture.py')
table(['Setting','Current implementation'],[['Provider / both judge frameworks','OpenAI '+SNAP['judge_model']+' via LangChain ChatOpenAI. Independent of the framework name; historical reports record the actual selected model.'],['Provider request settings','use_responses_api=True; store=False; max_tokens=1800; max_retries=0; provider timeout 20 seconds.'],['Evaluation timeouts','25 seconds around each DeepEval metric or AgentEvals judge; registry also bounds evaluator execution.'],['Score / threshold','Normalized 0-1 scores; PASS at >= 0.5. Uncalibrated/advisory. DeepEval\'s displayed 0-1 score derives from its framework scoring scale.'],['DeepEval inputs','Joined request limited to last 8,000 characters; answer/context to first 10,000; optional reference to first 8,000, after redaction.'],['DeepEval prompt capture','Actual generated calls; <=8 calls and <=128,000 total prompt characters per metric; 16,000-character storage chunks; redaction before sending.'],['AgentEvals evidence','128,000-character total budget, 20,000-character individual-item guard, and <=18,000-character encoded tool outcomes with explicit excerpts when necessary.'],['Call count','Typically two generated calls per DeepEval metric plus one per applicable AgentEvals metric; not a universal fixed provider-call count.']],[151,CW-151])
add('Secret-shaped fields and strings are redacted. Redaction is not a claim that all personal information is removed; authorized captured request/response/context evidence can remain. Artifacts are local/private and excluded from Git. The eval process does not await or expose hidden model reasoning.','small')

page('Coverage, validity and remaining work','Implemented evidence is kept separate from planned integration coverage.')
table(['Area','Implemented','Limit / remaining work'],[['Live prompts','Separate observer; technical checks and configured DeepEval/AgentEvals judges.','Capture is bounded/best-effort. Missing evidence is explicit.'],['Memory / retrieval','Actual context/ranking evidence; scope, budget and score-consistency checks.','Complete L0-L3 semantic lifecycle quality, supersession and embedding assertions are not comprehensive.'],['Dreaming','Observe actual D1/D2 outcomes, proposals, input batches and available snapshots.','No complete general-purpose offline D1/D2 adapter or semantic dreaming judge.'],['Tools / MCP / browser','Captured main-tool events; available task/action records; MCP SDK compatibility tests.','No complete remote browser/MCP/Temporal end-to-end success proof or specialist-internal trajectory coverage.'],['Offline execution','Existing Service/Engine; isolated scripted/live inference; source watcher; baseline comparison.','Remote integration/restricted-live adapters and automatic full-Pytest execution are not installed.'],['Tracing','Offline local OpenTelemetry and live captured events.','Distributed propagation/collector and remote service spans are incomplete.'],['Product quality','Reference evaluator contract exists; engineering scenarios are available.','Product golden dataset, human calibration and calibrated semantic release gates remain separate work.']],[86,195,CW-281])
h('Validation approach')
add('Validation combines implementation contract tests, application regression tests, controlled harness scenarios and observed execution evidence. Coverage claims must be tied to the exercised adapter and available evidence. Individual run results, test totals and provider errors belong in versioned evaluation reports rather than the framework specification.')

page('Verified dependencies and configuration','Versions were read from the separate eval environment on December 9, 2026.')
table(['Package','Observed version','Role'],[[n,v,{'agentevals':'Deterministic trajectory matching and four custom LLM judges','openevals':'Underlying judge support used by AgentEvals','deepeval':'GEval semantic metrics and prompt generation','pytest':'Implementation/regression test execution','pytest-asyncio':'Async test support','opentelemetry-sdk':'Local offline span provider/exporter','langchain-openai':'OpenAI model/judge adapter','langchain-core':'Callbacks and model interfaces','pydantic':'Strict input/report models','PyYAML':'YAML dataset loading'}[n]] for n,v in SNAP['versions'].items()],[132,76,CW-208])
h('Versioning that affects interpretation')
add('DeepEval Aster-authored rubric version: <b>'+SNAP['deepeval_version']+'</b>. AgentEvals custom rubric/evidence version: <b>'+SNAP['agent_version']+'</b>. Generated-prompt capture version: <b>deepeval-prompts-v1</b>. Scenario/report schema version: <b>1.0</b>.')
add('The source index identifies the inspected implementation by file hashes; a Git revision alone may not identify every local change. Baseline comparison checks fixture/scenario fingerprints, runtime configuration, modes, models, rubric/evaluator versions and package versions; incompatible baselines are rejected.')
add('The configured judge model is '+SNAP['judge_model']+'. Each evaluation report records its selected judge model. The main Aster model is also currently configured as '+SNAP['runtime_model']+', but evaluator model selection is a separate concern. Configuration values describe the inspected deployment; report metadata is authoritative for an individual run.','small')

page('Implementation source index','Repository-relative paths and SHA-256 prefixes for the inspected implementation.')
table(['Source file','SHA-256 prefix'],[[s['path'],s['sha256'][:16]] for s in SNAP['sources']],[CW-105,105])
add('Additional references: aster-eval/README.md; docs/AGENTEVALS_TRAJECTORY_JUDGES.md; aster-eval/pyproject.toml; tests and aster-eval/tests. Full source hashes and extracted exact prompt definitions are retained in the document build snapshot.','small')

TOTAL=len(sections)
def decorate(c,doc):
 c.saveState();c.setFillColor(NAVY);c.rect(0,H-24,W,24,fill=1,stroke=0);c.setFillColor(colors.white);c.setFont('Bold',8);c.drawString(M,H-16,'ASTER  /  EVAL FRAMEWORK');c.setFont('Body',7.5);c.drawRightString(W-M,H-16,'IMPLEMENTATION GUIDE  |  DEC 09, 2026')
 c.setStrokeColor(LINE);c.line(M,40,W-M,40);c.setFillColor(MUTED);c.setFont('Body',7);c.drawString(M,27,'Aster Engineering | Evaluation Framework - Implementation Guide');c.drawRightString(W-M,27,f'{doc.page:02d} / {TOTAL:02d}');c.restoreState()
OUT.parent.mkdir(parents=True,exist_ok=True)
doc=BaseDocTemplate(str(OUT),pagesize=A4,leftMargin=M,rightMargin=M,topMargin=46,bottomMargin=52,title='Aster Eval Framework - Implementation Guide',author='Aster Engineering',subject='Components, dependencies, metrics, judge prompts and operations')
doc.addPageTemplates(PageTemplate(id='main',frames=[Frame(M,52,CW,H-98,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)],onPage=decorate))
doc.build(story)
meta={'path':str(OUT),'planned_pages':TOTAL,'sections':seen}
(ROOT/'tmp/pdfs/eval-framework-layout.json').write_text(json.dumps(meta,indent=2))
print(json.dumps(meta,indent=2))
