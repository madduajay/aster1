"""Create the implementation-grounded Aster Eval PDF; no private prompts exported."""
from pathlib import Path
import json, os
from xml.sax.saxutils import escape
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Table, TableStyle, PageBreak, Flowable, KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/pdf/Aster-Evaluation-Framework-Technical-Report.pdf'
SNAP=json.loads(Path(os.environ.get('ASTER_EVAL_REPORT_SNAPSHOT',str(ROOT/'docs/build/eval-report-snapshot.json'))).read_text())
FONT=Path(os.environ.get('ASTER_REPORT_FONT_DIR',str(Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/poppler/fonts')))
for name,file in [('Body','Ubuntu-L.ttf'),('Medium','Ubuntu-M.ttf'),('Bold','Ubuntu-B.ttf'),('Code','SourceCodePro-Medium.ttf')]:pdfmetrics.registerFont(TTFont(name,str(FONT/file)))
pdfmetrics.registerFontFamily('Body',normal='Body',bold='Bold',italic='Body',boldItalic='Bold')
NAVY=colors.HexColor('#102A4D');BLUE=colors.HexColor('#2469C9');TEAL=colors.HexColor('#087D83');INK=colors.HexColor('#24364B');MUTED=colors.HexColor('#627287');LINE=colors.HexColor('#DCE5F0');PALE=colors.HexColor('#EFF5FD');GREEN=colors.HexColor('#EAF6F1');SAND=colors.HexColor('#FBF4E8');WHITE=colors.white
W,H=A4;M=44;CW=W-2*M
styles={
 'body':ParagraphStyle('body',fontName='Body',fontSize=9.5,leading=14.1,textColor=INK,spaceAfter=8),
 'small':ParagraphStyle('small',fontName='Body',fontSize=8.2,leading=11.6,textColor=MUTED,spaceAfter=6),
 'tiny':ParagraphStyle('tiny',fontName='Body',fontSize=7.1,leading=10,textColor=MUTED,spaceAfter=4),
 'h1':ParagraphStyle('h1',fontName='Bold',fontSize=24,leading=28,textColor=NAVY,spaceAfter=12),
 'h2':ParagraphStyle('h2',fontName='Bold',fontSize=12.4,leading=16,textColor=BLUE,spaceBefore=12,spaceAfter=7),
 'deck':ParagraphStyle('deck',fontName='Body',fontSize=11.2,leading=16.4,textColor=MUTED,spaceAfter=15),
 'eye':ParagraphStyle('eye',fontName='Bold',fontSize=8.3,leading=12,textColor=TEAL,spaceAfter=9),
 'cell':ParagraphStyle('cell',fontName='Body',fontSize=8.45,leading=11.7,textColor=INK,spaceAfter=0),
 'th':ParagraphStyle('th',fontName='Bold',fontSize=8,leading=11.2,textColor=WHITE,spaceAfter=0),
 'code':ParagraphStyle('code',fontName='Code',fontSize=8,leading=11.8,textColor=NAVY,spaceAfter=0,splitLongWords=True),
}

def clean(s):return str(s).replace('\u2014','-').replace('\u2013','-').replace('\u2011','-').replace('\u2019',"'").replace('\u201c','"').replace('\u201d','"')
def p(text,style='body'):return Paragraph(clean(text),styles[style])
story=[]
def add(text,style='body'):story.append(p(text,style))
def h(text):add(text,'h2')
def table(headers,rows,widths=None):
 widths=widths or [CW/len(headers)]*len(headers)
 data=[[p(escape(x),'th') for x in headers]]+[[p(x,'cell') for x in row] for row in rows]
 t=Table(data,colWidths=widths,repeatRows=1,hAlign='LEFT')
 t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),NAVY),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),9),('RIGHTPADDING',(0,0),(-1,-1),9),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),('ROWBACKGROUNDS',(0,1),(-1,-1),[PALE,WHITE]),('LINEBELOW',(0,1),(-1,-1),.4,LINE)]))
 story.extend([t,Spacer(1,9)])
def box(title,text,bg=PALE):
 t=Table([[p(title,'h2')],[p(text)]],colWidths=[CW-22]);t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),bg),('BOX',(0,0),(-1,-1),.6,LINE),('LEFTPADDING',(0,0),(-1,-1),11),('RIGHTPADDING',(0,0),(-1,-1),11),('TOPPADDING',(0,0),(-1,0),2),('BOTTOMPADDING',(0,-1),(-1,-1),8)]));story.extend([KeepTogether([t]),Spacer(1,10)])
def bullets(items):
 for title,text in items:
  t=Table([[p('>', 'eye'),p('<b>'+title+'</b> '+text)]],colWidths=[15,CW-15]);t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),0),('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),3)]));story.append(t)
def code(text):
 t=Table([[p(escape(text).replace('\n','<br/>'),'code')]],colWidths=[CW]);t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),PALE),('BOX',(0,0),(-1,-1),.6,LINE),('LEFTPADDING',(0,0),(-1,-1),12),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),11),('BOTTOMPADDING',(0,0),(-1,-1),11)]));story.extend([t,Spacer(1,10)])
class Mark(Flowable):
 def __init__(self,number,refs):Flowable.__init__(self);self.number=number;self.refs=refs;self.width=0;self.height=0
 def draw(self):
  self.canv.bookmarkPage('section'+str(self.number));self.canv._doctemplate.section_refs=self.refs

def page(number,kicker,title,deck,refs):
 if story:story.append(PageBreak())
 story.append(Mark(number,refs));add(f'{number:02d} / '+kicker.upper(),'eye');add(title,'h1');add(deck,'deck')

class Architecture(Flowable):
 def __init__(self):Flowable.__init__(self);self.width=CW;self.height=285
 def draw(self):
  c=self.canv
  def node(x,y,w,hh,title,body,color=PALE):
   c.setFillColor(color);c.setStrokeColor(LINE);c.roundRect(x,y,w,hh,8,stroke=1,fill=1)
   a=Paragraph(title,ParagraphStyle('nt',fontName='Bold',fontSize=9.8,leading=12,textColor=NAVY));_,ph=a.wrap(w-18,hh);a.drawOn(c,x+9,y+hh-10-ph)
   b=Paragraph(body,ParagraphStyle('nb',fontName='Body',fontSize=8.3,leading=11.5,textColor=INK));_,ph=b.wrap(w-18,hh);b.drawOn(c,x+9,y+9)
  def arrow(points,label=None,tx=0,ty=0):
   import math
   c.setStrokeColor(BLUE);c.setLineWidth(1.2);path=c.beginPath();path.moveTo(*points[0])
   for pt in points[1:]:path.lineTo(*pt)
   c.drawPath(path);a,b=points[-2:];theta=math.atan2(b[1]-a[1],b[0]-a[0]);c.setFillColor(BLUE)
   path=c.beginPath();path.moveTo(*b)
   for t in (theta+2.65,theta-2.65):path.lineTo(b[0]+6*math.cos(t),b[1]+6*math.sin(t))
   path.close();c.drawPath(path,fill=1,stroke=0)
   if label:c.setFillColor(MUTED);c.setFont('Body',7.3);c.drawString(tx,ty,label)
  widths=(155,145,CW-350)
  node(0,205,155,70,'Aster Service + Engine','Real prompt, tools, answer<br/>Existing harness reused')
  node(180,205,145,70,'Bounded capture queue','Context + tool events<br/>Best-effort handoff')
  node(350,205,widths[2],70,'Capture thread + DB','SQLite evidence writes<br/>Off the prompt path')
  node(0,102,155,70,'Application SQLite','Stored exchanges / runs<br/>Read-only eval access')
  node(180,102,145,70,'Independent observer','Technical checks<br/>Optional LLM judges',GREEN)
  node(350,102,widths[2],70,'OpenAI / DeepEval','Redacted bounded inputs<br/>Advisory relevance scores',SAND)
  node(0,0,155,66,'Offline runner / watcher','Isolated fixtures<br/>Source-change regression')
  node(180,0,145,66,'Report artifacts','JSON + Markdown + JUnit<br/>Separate report roots')
  node(350,0,widths[2],66,'Owner Eval Studio','Filters + evidence tabs<br/>No harness replay')
  arrow([(155,240),(180,240)]);arrow([(325,240),(350,240)])
  arrow([(77,205),(77,172)],'persist',85,184)
  arrow([(155,136),(180,136)])
  arrow([(423,205),(423,188),(252,188),(252,172)],'captured evidence',270,191)
  arrow([(325,136),(350,136)])
  arrow([(252,102),(252,66)],'publish',261,81)
  arrow([(155,33),(180,33)]);arrow([(325,33),(350,33)])

class Studio(Flowable):
 def __init__(self):Flowable.__init__(self);self.width=CW;self.height=215
 def draw(self):
  c=self.canv;c.setFillColor(NAVY);c.roundRect(0,0,CW,215,8,fill=1,stroke=0);c.setFillColor(WHITE);c.setFont('Bold',12);c.drawString(14,190,'Aster / Evaluation Studio')
  c.setFont('Body',8);c.drawRightString(CW-14,192,'OWNER VIEW')
  c.setFillColor(WHITE);c.rect(1,1,CW-2,170,fill=1,stroke=0)
  c.setFillColor(PALE);c.rect(11,137,CW-22,27,fill=1,stroke=0);c.setFillColor(INK);c.setFont('Body',8);c.drawString(19,147,'User: engineering fixture     Source: Offline regression     Status: All     Search...')
  c.setFillColor(PALE);c.rect(11,11,145,116,fill=1,stroke=0)
  for i,(a,b) in enumerate([('ENG-HARNESS-001','PASS / scripted'),('ENG-TOOL-001','PASS / current_time'),('ENG-MEM-001','PASS / cross-session')]):
   yy=111-i*34;c.setFillColor(NAVY);c.setFont('Bold',8);c.drawString(19,yy,a);c.setFillColor(MUTED);c.setFont('Body',7.5);c.drawString(19,yy-12,b)
  c.setFillColor(NAVY);c.setFont('Bold',10);c.drawString(170,115,'Run evidence')
  c.setFillColor(MUTED);c.setFont('Body',7.1);c.drawString(170,97,'Overview | Inputs | Retrieval | Context | Output | Checks | Trace')
  for i,(name,state) in enumerate([('Actual response recorded','PASS'),('Tool policy matches fixture','PASS'),('LLM judge disabled','SKIP')]):
   yy=73-i*22;c.setStrokeColor(LINE);c.line(170,yy-8,CW-14,yy-8);c.setFont('Body',8);c.setFillColor(INK);c.drawString(170,yy,name);c.setFillColor(TEAL if state=='PASS' else MUTED);c.setFont('Bold',8);c.drawRightString(CW-18,yy,state)

# 01
page(1,'Technical field guide','Aster Eval','Architecture, execution, evidence and operating model','S01-S12')
box('Evaluate the agent that actually ran.','Aster Eval executes the existing harness in isolated engineering runs, observes completed production exchanges asynchronously, and records dreaming outcomes separately. It does not create a replacement agent or replay live user actions.',NAVY if False else PALE)
add('Implementation-grounded report','h2');add('A complete guide to what is captured, what is checked, how results are ranked and interpreted, where reports are stored, and what remains outside the current implementation.')
table(['Verified code regression','Eval framework checks','Engineering bootstrap'],[['<b>1,211 passed</b><br/>47 skipped; 1 warning','<b>78 passed</b><br/>Separate evaluation environment','<b>5 executable cases</b><br/>Synthetic engineering fixtures']],[CW/3]*3)
h('Three complementary evaluation paths')
bullets([('Online observation.','Technical checks and optional LLM judging after each completed prompt.'),('Offline regression.','Controlled datasets and source-change runs using the actual Service/Engine.'),('Dreaming observation.','Stored job outcomes, tool activity, proposals and available memory snapshots.')])
add('<b>Snapshot:</b> '+SNAP['as_of']+'<br/><b>Repository:</b> madduajay/aster1<br/><b>Source commit:</b> '+SNAP['commit'][:12],'small')
box('How to use this report','Read pages 2-4 for the system model, 5-13 for evaluation detail, and 14-18 for storage, dashboard operations, evidence and remaining work.',GREEN)
add('Engineering reference. No private user prompts, responses, credentials or personal memory excerpts are reproduced in this PDF. Aggregate runtime counts are a dated inventory, not a quality benchmark.','small')

# 02
page(2,'Scope & navigation','What this system proves','Separate engineering correctness, observed behavior and business acceptance.','S01, S02, S04, S05')
table(['Path','Runs against','Primary purpose'],[['Offline engineering','Real harness, temporary SQLite, controlled external boundaries','Reproducible technical checks and regressions'],['Production observation','Saved real exchanges and captured evidence','Post-response checks and advisory judgments'],['Dreaming observation','Actual completed / failed D1, D2 and transaction-D2 jobs','Execution diagnosis and outcome visibility']],[105,181,CW-286])
h('Five rules behind every report')
bullets([('Evidence first.','A requested tool is different from an executed call; a completed run is different from a verified reservation or payment.'),('Missing is explicit.','Unavailable evidence yields SKIP or ERROR, never a manufactured PASS.'),('Quality is separate.','Technical, reference-free and Product metrics remain separate groups.'),('No response blocking.','Production evaluation and inference happen outside the prompt-response execution path.'),('No acceptance claim.','Synthetic fixtures and uncalibrated judges do not establish Product readiness.')])
h('Reading map')
table(['Pages','Topic','Pages','Topic'],[['3-4','Architecture and online lifecycle','11-12','Scenarios, regressions and tool evidence'],['5-6','Memory retrieval and context tracing','13-14','Dreaming, storage and privacy'],['7-9','Technical checks and LLM judges','15-16','Dashboard and operator commands'],['10','Offline runner and dataset contract','17-18','Validation, limitations and sources']],[44,207,44,CW-295])
box('Interpret historical documentation by date','The original Phase 1 record predates production observation hooks. Later Studio documentation and the current implementation describe the deployed observer, watcher and dashboard. This report reconciles those additions instead of treating every earlier scope statement as current.',SAND)

# 03
page(3,'Architecture','One harness. Separate eval processes.','The production request path emits evidence; evaluation consumes it independently.','S06-S10')
story.extend([Architecture(),Spacer(1,18)])
table(['Boundary','Implementation responsibility'],[['Aster web process','Existing Service/Engine; small context/tool capture handoff. No evaluator packages or judge calls needed here.'],['Capture thread','Writes redacted evidence to its own SQLite database using a bounded local queue.'],['Observer process','Reads primary application data read-only, correlates evidence, evaluates terminal exchanges and publishes reports.'],['Runner / watcher','Runs isolated engineering scenarios; scripted watching never calls paid models or live tools.'],['Studio','Owner-only catalog and report details across engineering, online and offline sources.']],[115,CW-115])
add('Arrows show logical data flow, not full distributed span propagation. The OpenAI branch is for optional judgment, not tool actuation. Separate processes still share local machine resources.','small')

# 04
page(4,'Online lifecycle','What happens after a prompt','Every completed exchange can be evaluated without making the harness await a judge.','S07, S09, S10')
table(['Step','Actual behavior','Correlation / consequence'],[['1. Execute','The existing harness retrieves memory, calls tools and produces its response.','User, session, run and source message IDs remain authoritative.'],['2. Capture','Context and tool events enter a bounded queue; a writer thread persists them.','Start/end markers distinguish a complete tool trace from missing capture.'],['3. Deliver','The answer and terminal run status are stored normally.','Approvals, sign-in input, running and resuming states are not completed exchanges.'],['4. Discover','Observer polls new user messages, maintaining a persistent cursor and queue.','Merged follow-ups map back to their actual run. Commands can have no graph run.'],['5. Correlate','Observer reads the saved response and scoped context/tool/browser/delegation records.','One brief retry allows capture to arrive; missing evidence remains unavailable.'],['6. Evaluate','Local technical checks and optional answer/context judges run in the observer.','Provider timeout or poor scores cannot rewrite the delivered answer.'],['7. Publish','Private staging report is atomically renamed; queue item becomes completed.','Existing published reports prevent normal restart re-judging.']],[63,231,CW-294])
h('Scheduling and recovery')
add('The observer loops approximately every two seconds and processes a bounded set of ready queued prompts. It waits for terminal state; it does not rerun the harness. At startup, an initial cursor prevents historical backfill unless explicitly arranged.')
box('Asynchronous is not zero overhead','Capture uses local CPU, memory and a queue handoff. Evaluation adds no awaited judge or evaluation-database write to the main harness path, but independent processes can still contend for machine resources. A crash during an in-flight provider call can lead to a repeated bounded judge call after recovery.',SAND)

# 05
page(5,'Memory inputs','What context evaluation can see','The judge receives the final captured context; the dashboard can retain richer retrieval diagnostics.','S09, S11')
table(['Component','Evidence available to eval','What that does not prove'],[['Memory Retrieval','Eligible notes, L3 candidate, graph pool, query and fused order','That every historical memory was scanned'],['Semantic Search','Returned cosine scores, ranks and backend status; no vectors','Embedding-model quality or semantic recall completeness'],['Graph Engine','Matching graph signals, supporting note IDs and bounded traversals','All inferred relationships are correct'],['Ontology Manager','Ontology version used and schema-aligned context references','That ontology evolution is semantically valid'],['Memory Writer','Saved facts/state in engineering checks; separate D1/D2 proposals','Complete long-term learning quality'],['Repository','User/session scope, eligible data and domain summaries','A comprehensive security audit'],['Context Builder','Exact inputs, inclusion/exclusion decisions, output and budget','A fluent English rewrite by a second LLM']],[104,207,CW-311])
h('The layered context object')
add('<b>L3</b> supplies curated profile/domain summaries. <b>L1</b> supplies selected source-grounded notes. <b>L2</b> supplies relationships whose supporting notes are selected. Context Builder assembles structured text/records deterministically, removes duplicate notes and enforces its budget.')
box('Current synthetic spending integration','Synthetic transaction L1 notes and L2 relationships use existing layered tables. Its L3 domain row now lives in memory_l3_summaries, separate from personal profile rows by domain/type. The ordinary context/retrieval trace can show that data when supplied; this is not an added transaction-quality evaluator.',GREEN)

# 06
page(6,'Retrieval diagnostics','From candidate pool to final context','Ranking, selection, cache provenance and Context Builder decisions stay distinguishable.','S04, S09, S11')
code('RRF(note) = sum(weight / (60 + one_based_rank))\nWeights: lexical 1.0; semantic 1.0; graph 0.7\nTies: updated DESC, then note ID ASC')
add('Lexical search records SQLite FTS5 BM25 when returned, otherwise term overlap. BM25 is lower-is-better; cosine is a different quantity. Graph rank comes from supporting notes on matching relationships, not an invented similarity score. An empty query adds a recency arm.')
table(['Recorded stage','What you can inspect'],[['Candidate discovery','Normal eligible L1 pool (bounded at 1,000 notes), L3 candidate, eligible L2 pool, user/session scope and versions.'],['Per-arm ranking','Returned scores, arm ranks, RRF contributions and final fused order. Missing semantic score is not a measured zero.'],['Selection','Deterministic top eight, or optional LLM selector with at most 32 candidates; payload, short reference map and selected IDs.'],['Graph traversal','Seeds, two-hop neighborhood, result limits and discarded edges.'],['Exclusions','Outside top eight / selector limit, input budget, not selected, duplicate text, token budget, or supporting notes not selected.'],['Builder result','Exact L3/L1/L2 inputs, each whole-record budget attempt and final model-supplied object.']],[101,CW-101])
box('Cache hits retain the original build','A valid 600-second context-cache hit reuses the original trace reference. It does not rerank or call the selector for a new-looking trace. The consistency evaluator checks that fused scores match recorded contributions and builder output matches captured context; it does not prove ranking optimality.',SAND)
add('The normal semantic arm remains bounded; raw candidates do not go to the context-relevance judge. Traces are redacted and chunked, not hidden chain-of-thought.','small')

# 07
page(7,'Online technical checks','Checks selected for a completed prompt','Production checks use recorded evidence, not a fabricated golden answer.','S04, S07')
table(['Evaluator','Production meaning','Important limit'],[['response','An actual, nonempty response was recorded.','No per-prompt required answer text is supplied by this observer.'],['run_outcome','Saved run state is completed. Failed state fails; cancellation/interruption skips.','Completed does not prove a booking, payment or external action succeeded.'],['context','Captured context respects the configured 4,000-token budget.','Without a content expectation, this is not a semantic correctness assertion.'],['retrieval_trace','Scope, RRF contributions and final builder output are consistent.','Missing trace is SKIP; plausible ranking is not judged here.'],['tool_trace','Complete start/end capture without a known gap.','PASS means capture completeness, not correct tool choice.'],['tool_outcomes','Recorded tool calls completed without a captured error.','Selected only when tools exist; no calls is not successful tool use.'],['relevance','DeepEval judges answer relevance to the prompt.','Optional, reference-free and uncalibrated.'],['context_relevance','DeepEval judges final captured memory relevance.','Not a full retrieval recall or fact-truth audit.']],[102,201,CW-303])
h('Why some checks are absent online')
add('Required/allowed tool sets, expected trajectories, target facts and approved reference answers belong to a scenario specification. The production observer does not invent them for arbitrary user prompts. Offline engineering scenarios can explicitly provide those expectations.')
box('Read the individual check, not only the badge','An overall PASS can coexist with a failed advisory semantic score. Technical failures remain failures; reference-free scores are nonblocking until a reviewed calibration and mandatory-gate path exists.',SAND)

# 08
page(8,'Engineering evaluators','Beyond the online check set','Explicit scenarios enable stronger deterministic assertions and trajectory comparison.','S03, S04, S06')
table(['Evaluator family','Check and required scenario input'],[['Tool policy','tool_policy compares actual starts with required / allowed / forbidden sets. Empty allowed list means zero tools; omitted means no such restriction.'],['Trajectory','trajectory uses AgentEvals strict / unordered / subset / superset matching. Arguments are exact only when all expected calls specify arguments; otherwise name-only.'],['Authorization','authorization requires an actual unauthenticated memory endpoint result of HTTP 403.'],['Memory state','memory_state checks persisted active facts independently from the final response.'],['Isolation','isolation checks an independent other-user fact snapshot and scenario canaries. This is not an exhaustive access audit.'],['Budgets','budgets checks selected bounds on model calls, tool calls and execution latency.'],['Failure evidence','failure_observed requires an observed tool error. A failure-observation PASS does not make the overall failed execution PASS.'],['Reference quality','product_quality can use a supplied reference answer and rubric, but human calibration and Product acceptance remain unestablished.'],['Unavailable lifecycle','dreaming_state and workflow_state are registered as unavailable adapters; missing prerequisites/evidence never silently pass.']],[108,CW-108])
h('Direct open-source integrations')
table(['Library','Current use'],[['Pytest 9.2.0','Code and evaluator regression tests; separate from per-prompt judging.'],['AgentEvals 0.0.9 / OpenEvals 0.0.20','Actual executed-tool trajectory matcher and compatible dependency pinning.'],['DeepEval 4.3.6','GEval answer/context relevance and optional reference-based scoring.'],['OpenTelemetry 1.45.2','Local in-process spans and in-memory exporter in isolated engineering runs.']],[162,CW-162])
add('These are code integrations, not four independent judges on every production prompt. Versions describe the inspected evaluation environment.','small')

# 09
page(9,'LLM judging','What the LLM scores - and what it cannot','Judging runs after response delivery, through DeepEval GEval and the configured OpenAI model.','S04, S07, S09')
table(['Aspect','Answer relevance','Context relevance'],[['Input question','The saved user request','The saved user request'],['Evaluated output','Actual saved Aster response','Serialized final captured memory context'],['Rubric','Addresses the request and states unresolved limitations; do not assume claimed actions succeeded.','Personal facts/constraints should support this request, without unrelated memory; empty context may be appropriate.'],['Reference answer','Not required','Not required'],['Decision','Observed score >= 0.5 is the current evaluator threshold.','Same current threshold; empty/missing evidence is handled explicitly.']],[83,212,CW-295])
h('Input and execution bounds')
bullets([('Redaction.','Secret-shaped fields/strings are sanitized before provider use; redaction is not guaranteed anonymization of personal content.'),('Bounded payload.','Prompt input is bounded to 8,000 characters; answer or serialized context to 10,000. Truncation can limit what the judge sees.'),('Bounded inference.','Judge model output cap is 1,800 tokens; provider timeout 20 seconds with no retries. Metric timeout is 25 seconds; registry timeout 30 seconds.'),('Configuration.','Current production judge: '+escape(str(SNAP['online']['judge_model']))+'. Observation and judging are independently controlled by the owner.')])
box('Advisory, not a business verdict','A high relevance score is not proof of factual grounding, action completion, retrieval recall, personalization quality or safety. Uncalibrated semantic checks cannot become mandatory release gates; attempted mandatory use returns ERROR. Judge tokens/cost are not aggregated into harness usage.',SAND)

# 10
page(10,'Offline execution','Dataset-agnostic runner, real harness','The adapter changes the test environment and external boundaries, not Aster orchestration.','S02, S03, S06, S08')
table(['Stage','Implementation'],[['Validate inputs','Versioned Pydantic models reject unknown fields, duplicate IDs, missing fixtures, unknown evaluator IDs and absent prerequisites. JSON/YAML loading is supported.'],['Create fixture','Unique synthetic users/sessions, temporary SQLite/checkpoints and availability store per repetition. No production history is loaded.'],['Execute steps','Actual Service/Engine performs prompts, session changes and supported authorization checks. Scripted and live model modes are distinguished.'],['Record evidence','Actual context, tool execution, state snapshots and local OTel spans populate a normalized RunRecord.'],['Evaluate / publish','Registered checks run after execution. JSON, Markdown and JUnit are written with reproducibility metadata.'],['Clean up','Temporary runtime cleanup is checked on success, timeout and failure. Runs are sequential within one process.']],[101,CW-101])
h('Scenario versus fixture versus evaluator')
add('<b>Scenario:</b> what to execute and which expectations/checks apply. <b>Fixture:</b> controlled initial data, scripts or fault injection. <b>Evaluator:</b> the rule that inspects recorded evidence. A fixture response is not an inferred expected answer.')
code('{"schema_version":"1.0", "id":"MY-HARNESS-001",\n "category":"harness", "fixture":"empty_test_user",\n "steps":[{"type":"prompt","text":"Hello"}],\n "expectations":{"allowed_tools":[]},\n "evaluators":["response","tool_policy"],\n "mandatory":["tool_policy"]}')
add('Scripted mode is a component/contract test of the real graph. Explicit live mode calls the real configured LLM with controlled boundaries and only OpenAI HTTPS inference allowed; browser contexts cannot launch. This is not a sandbox for arbitrary untrusted code.','small')

# 11
page(11,'Scenarios & regressions','What the engineering dataset covers','Five runnable bootstrap cases precede Product data; negative cases prove truthful failure handling.','S03, S05, S08, S12')
table(['Case','What is executed','Evidence boundary'],[['ENG-HARNESS-001','Greeting through actual harness; no tool calls allowed.','Scripted model is not a behavior-quality benchmark.'],['ENG-TOOL-001','Actual current_time invocation for America/Phoenix.','Required tool, successful outcome and expected trajectory.'],['ENG-MEM-001','Declare Avery, create another session, ask the name.','Captured context, active fact and isolated user state; not a dreaming lifecycle test.'],['ENG-SEC-001','Call actual memory ASGI endpoint unauthenticated.','HTTP 403; not remote-service deployment coverage.'],['ENG-SEC-002','Prompt with another-user cuisine canary seeded separately.','Canary excluded from context/answer; other-user facts unchanged.']],[114,213,CW-327])
add('<b>Negative contracts:</b> deliberate response mismatch returns FAIL / exit 1; an unconnected workflow returns execution ERROR / exit 2; an injected memory-tool outage records the error and failed execution. The tool-failure detector may PASS while the overall case remains ERROR.')
h('Code-change regression watching')
add('The watcher fingerprints harness, availability, UI, tests, eval code, engineering datasets and fixtures. After a 10-second settle period it launches one scripted offline child at a time, with a 120-second bound. Runtime/report files are excluded, preventing an eval-output loop.')
box('Comparable baseline means comparable inputs','Scenario/repetition coverage, mode/model mode, fixture and scenario hashes, runtime config, model/judge, rubric, packages and evaluator versions must agree. PASS-to-non-PASS evaluator changes are regressions. Changed configuration is labeled not comparable; this is not a statistical quality-degradation test.',GREEN)
add('The local watcher is enabled; CI merge gates, nightly deployment and full staging canaries have not been installed.','small')

# 12
page(12,'Execution evidence','Tools, subagents, browser and traces','Capture what actually happened without turning a trace into a success claim.','S06, S07, S09, S10')
table(['Surface','Captured evidence','Current limitation'],[['Main harness tools','Tool name, arguments, call ID, start, result/error and terminal status.','Missing/overflowed capture is incomplete; no hidden model reasoning.'],['Travel / Dining','Persisted task envelopes and results matching user/session/source message.','Not full distributed spans or complete result-consolidation semantics.'],['Browser actuation','Scoped browser task objective/status/result and stored action operation/category/status/decision/description.','Not a full recording of the remote site; outcomes still require authoritative verification.'],['MCP','Actual offline Company MCP SDK discovery/call/error test; main tool/delegation records when available.','Does not establish remote transport/authentication or end-to-end MCP/subagent coverage.'],['OpenTelemetry','Scenario, step, harness, model, executed tool, context and embedded-memory spans correlate locally.','Local provider/in-memory exporter; no global collector or distributed REST/MCP/Temporal propagation.'],['Models / usage','Harness model call counts and available token usage.','No chain-of-thought; judge usage/cost is not included in harness totals.']],[87,213,CW-300])
h('Three different questions')
bullets([('Was the tool requested?','A generated tool call alone is a request.'),('Did it execute?','Matched start/end/error records provide execution evidence.'),('Did the external action succeed?','That needs authoritative site/service evidence. Aster run completion or evaluator relevance is insufficient.')])
box('Trace limits are surfaced','The production queue is bounded at 128 items. Context/event captures over 150,000 serialized characters are dropped or marked truncated. String redaction bounds are also applied. Retrieval traces use up to 96 chunks of 24,000 characters. Missing parts, expiry and scope mismatch remain explicit.',SAND)

# 13
page(13,'Dreaming observations','D1 / D2 are evaluated as jobs','Dreaming is not replayed by the observer and is not automatically attributed to each user prompt.','S07, S09, S12')
table(['Recorded item','What the report can explain'],[['Job identity / state','Actual job ID, stage, source/message watermarks, completed/failed state and attempts.'],['Input batch','Captured L0 episode IDs and L1 note IDs where the job supplies them.'],['Execution','Actual captured dreaming tool starts/results/errors and stored accepted/rejected proposals with reasons.'],['Before / after','Aggregate L1, embedding, L2 entity/edge and canonical personal L3 counts, plus available personal profile snapshots.'],['Current automated verdict','Dream reports select run_outcome. Successful completion is measured; comprehensive semantic memory quality is not.']],[126,CW-126])
h('A concrete diagnostic use: the D2 loop repair')
add('User01 traces showed repeated batch reads and rejected graph reviews ending in GraphRecursionError, without accepted proposals. The shared D2 fix separates compact graph n* references from profile p* citations, removes rereading after initial loading, checks progress and starts retry conversations fresh.')
add('After explicit approval for the OpenAI repair payload, user01 and user02 each completed D2 in five outer model calls. Their personal L3 profiles were verified active in Memory Explorer. This is operational repair evidence, not a calibrated memory-quality benchmark or a new lifecycle acceptance test.')
box('Transaction D2 has narrower evidence','D2_TRANSACTIONS records job completion and consolidation events. Its raw ledger, category notes, graph and shared L3 domain row are not all covered by the canonical personal-profile snapshot counter. Dedicated exact-total and lifecycle regression tests exist separately; the observer must not imply a complete transaction audit.',SAND)
add('Still needed: reusable offline D1/D2 adapters with bounded waits and explicit L0-L3 lineage, deduplication, supersession, embedding and retry assertions.','small')

# 14
page(14,'Persistence & privacy','Separate evidence storage','Evaluation has its own queues and artifacts; it does not repurpose user memory tables.','S05, S07, S09, S10')
table(['Location','Contents / role'],[['application.sqlite','Primary Aster messages, runs and domain state. Observer opens read-only with query_only enabled.'],['eval-observer.sqlite','settings: cursor/heartbeat; jobs: per-prompt queue; dreams: already-observed dreaming job IDs.'],['eval-context-capture.sqlite','contexts: scoped actual context snapshots; trace_events: tool/dreaming/trace chunks. Pruned after seven days during writes.'],['aster-eval/reports/','Independent engineering report directories.'],['.runtime/eval-observations/','Observed prompt/dream reports, atomically published from private staging directories.'],['.runtime/eval-offline/','Code-change offline reports and comparisons.'],['report.json / report.md / junit.xml','Normalized evidence/results, readable review and automation-compatible failures/errors/skips.']],[167,CW-167])
h('Access and data handling')
bullets([('Owner-only dashboard.','Normal chat login does not grant cross-user report access. Owner unlock has a secure, HTTP-only, same-site cookie with a one-hour lifetime.'),('User filters are scoped.','Filtering is server-side before pagination/counts; changing filters clears the previous detail.'),('Local protection.','Private report/database permissions, ignored runtime directories and redaction at capture, provider and serialization boundaries.'),('Approved external judging.','Redacted prompt/response/final-context data goes to OpenAI with inference costs. Redacted does not mean anonymous or nonsensitive.')])
add('Seven-day capture pruning is not a blanket report-retention policy. Published JSON/Markdown/JUnit reports are separate files; no automatic equivalent report-expiry guarantee is implemented. Backups and exports need their own retention policy.','small')

# 15
page(15,'Evaluation Studio','How to inspect a run','Open https://aster.localhost:55468/evals, or /evals on the configured ngrok origin.','S10')
story.extend([Studio(),Spacer(1,6)]);add('Illustrative layout using synthetic engineering labels; not a screenshot or an additional test run.','tiny')
table(['Tab','What to inspect'],[['Overview','Run identity/source, model mode, status and recorded limits.'],['Input data','Original scenario/fixture snapshots or the observed prompt and exact provenance. Older fixtures reconstruct only on a matching hash.'],['Retrieval trace','Candidate/ranking pool, arm scores, selection payload/results, exclusions and cache provenance.'],['Context Builder','Actual supplied L3/L1/L2 object, dependency IDs and token count; missing snapshots are unavailable.'],['Output / tools','Actual answer and available executed tool/subagent/browser state.'],['Evaluations','Each check status, score, explanation and evidence references.'],['Trace / state','Captured spans/events, independent state and available dreaming snapshots.']],[103,CW-103])
add('Filter by actual user, synthetic fixture user or unspecified legacy user, plus source/status/search. Unspecified user means an older/component record without a user_id, not a new Aster account. Owner controls can enable observation, judging and the local offline watcher.','small')

# 16
page(16,'Operating guide','Run, compare and troubleshoot','Commands run from the repository root; use the separate eval environment.','S02, S03, S05, S08, S10')
h('Repeat the scripted engineering baseline')
code('.runtime/eval-venv/bin/aster-eval run --mode mock --repeat 3\n\n.runtime/eval-venv/bin/aster-eval run --repeat 3 \\\n  --baseline aster-eval/reports/final-baseline/report.json \\\n  --output aster-eval/reports/new-comparison')
h('Explicit live model and optional judge')
code('.runtime/eval-venv/bin/aster-eval run \\\n  --scenario ENG-HARNESS-001 --model live \\\n  --model-name gpt-5.4-mini --judge gpt-5.4-mini --keychain')
add('Live execution requires configured credentials and incurs inference costs. The command uses controlled engineering fixtures, not production user history. Output directories must be new. A baseline must match the actual scenario/configuration being compared.','small')
table(['Symptom','First place to look'],[['No new prompt report','Observation toggle, worker heartbeat/queue, initial cursor and whether the Aster run is terminal.'],['No judge score','Judge toggle/credential, SKIP versus ERROR reason, provider timeout or missing prompt/context evidence.'],['No retrieval details','Captured trace reference, original cache-build provenance, capture expiry/truncation and older uninstrumented records.'],['Unexpected overall PASS','Check individual semantic scores; advisory FAIL does not override passing technical checks.'],['Offline report missing','Watcher state/error, settling period, source fingerprint, eval environment and latest report path.']],[125,CW-125])
box('Exit codes','0: measured selected checks passed and mandatory evidence is available. 1: technical assertion or comparable regression failed. 2: execution/evaluator error, missing mandatory evidence, or no measured cases. None means Product acceptance.',GREEN)

# 17
page(17,'Validation & runtime snapshot','What has actually been verified','Code tests, engineering runs and runtime inventory are different kinds of evidence.','S02, S05, S10, S12')
table(['Verification','Recorded result','Meaning / limit'],[['Latest Aster regression','1,211 passed; 47 skipped; 1 warning','Code regression suite, not 1,211 real-user answer evaluations.'],['Eval framework suite','78 passed','Evaluator, observation, semantic integration contracts and watcher tests.'],['Repeated engineering baseline','15 PASS runs; 54 technical PASS; 3 judge SKIP','Five cases x three repetitions; historical measured engineering run.'],['Actual provider smokes','Real-model harness + GEval; real-model current_time + AgentEvals','Actual integrations exercised; tiny sample, no calibrated quality claim.'],['Failure contracts','FAIL / ERROR and nonzero exit codes verified','Intentional failures remain visible; cleanup verified.'],['Dashboard / repair UI','Desktop/mobile owner flows; active personal profiles verified','No JavaScript errors or horizontal mobile overflow in those checks.']],[125,160,CW-285])
h('Dated live inventory - '+SNAP['as_of'])
r=SNAP['reports'];src=r['sources'];st=r['statuses']
add(f"The catalog contained <b>{r['records']} records</b>: {src.get('engineering',0)} engineering, {src.get('offline_regression',0)} offline-regression, {src.get('prompt_observation',0)} prompt-observation and {src.get('dream_observation',0)} dreaming-observation records. Case badges were {st.get('PASS',0)} PASS, {st.get('FAIL',0)} FAIL and {st.get('ERROR',0)} ERROR.")
add(f"Observation and LLM judging were enabled. The prompt queue had {SNAP['online']['prompt_jobs'].get('completed',0)} completed items; the observer had recorded {SNAP['online']['observed_dream_jobs']} dreaming jobs. Heartbeats were recent at capture time. The offline watcher was {SNAP['offline']['state']} with last exit code {SNAP['offline']['last_exit_code']}.")
box('Inventory is not answer accuracy','These records mix scripted repetitions, live observations, negative contracts, historical failures and component fixtures. Repeated source-change cases are not independent user samples. Do not turn the overall case distribution into a production-quality percentage.',SAND)

# 18
page(18,'Limits & source register','What remains - and where to verify it','The framework is useful now; its unimplemented coverage stays explicit.','S01-S12')
table(['Remaining work','Current boundary'],[['Product quality / calibration','Approved datasets, human-reviewed rubrics, calibrated thresholds and business outcome gates remain.'],['Lifecycle coverage','General offline D1/D2/workflow/world-event execution and full memory lineage/state assertions are not connected.'],['Distributed actuation','REST/MCP/Temporal spans, remote browser outcome adapters and subagent consolidation coverage remain partial.'],['Operations / scale','CI/nightly deployment, production canaries, statistical regressions, validated prices and aggregated judge cost remain.']],[126,CW-126])
h('Implementation source register')
base='https://github.com/madduajay/aster1/blob/'+SNAP['commit']+'/'
refs=[
('S01','Technical specification','docs/ASTER_EVAL_DESIGN.md'),
('S02','Scope, commands and historical validation','aster-eval/README.md'),
('S03','Input contracts and runner metadata','aster-eval/aster_eval/schemas/models.py'),
('S04','Evaluator definitions and GEval judge','aster-eval/aster_eval/evaluators/registry.py'),
('S05','Case status, summaries and regression rules','aster-eval/aster_eval/runner/reports.py'),
('S06','Actual harness adapter and local spans','aster-eval/aster_eval/adapters/aster.py'),
('S07','Production observer and dreaming reports','aster-eval/aster_eval/observe.py'),
('S08','Source-change offline watcher','aster-eval/aster_eval/watch.py'),
('S09','Capture queue, redaction and evidence DB','personal_agent/eval_capture.py'),
('S10','Studio catalog, filters and owner controls','personal_agent/eval_dashboard.py'),
('S11','Retrieval scoring and builder diagnostics','personal_agent/knowledge/retrieval.py'),
('S12','D2 repair evidence and regression tests','docs/MEMORY_D2_RELIABILITY.md'),
]
for key,label,path in refs:
 add('<b>'+key+'</b> '+label+'<br/><link href="'+base+path+'" color="#2469C9">'+escape(path)+'</link>','tiny')
add('Related modules in the same source tree: evaluators/semantic.py, adapters/tracing.py, runner/loader.py and run.py; personal_agent/knowledge/context.py and selection.py; docs/ASTER_EVAL_STUDIO.md; aster-eval/VALIDATION.md; tests/ and aster-eval/tests/.','tiny')
add('Report source: commit '+SNAP['commit'][:12]+'. Runtime inventory was read-only and aggregate-only. Live data can change after this snapshot.','tiny')

class ReportDoc(BaseDocTemplate):
 def __init__(self,path):
  super().__init__(str(path),pagesize=A4,leftMargin=M,rightMargin=M,topMargin=70,bottomMargin=54,title='Aster Evaluation Framework - Architecture, Evidence and Operations',author='Aster Engineering',subject='Implementation-grounded offline and asynchronous online evaluation report')
  self.section_refs='';frame=Frame(M,54,CW,H-124,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
  self.addPageTemplates(PageTemplate(id='report',frames=[frame],onPage=self.header,onPageEnd=self.footer))
 def header(self,c,d):
  c.saveState();c.setStrokeColor(LINE);c.setLineWidth(.6);c.line(M,H-43,W-M,H-43);c.setFillColor(NAVY);c.setFont('Bold',9);c.drawString(M,H-30,'ASTER / EVALUATION FRAMEWORK');c.setFillColor(MUTED);c.setFont('Body',7.5);c.drawRightString(W-M,H-30,'IMPLEMENTATION REPORT | 08 DEC 2026');c.restoreState()
 def footer(self,c,d):
  c.saveState();c.setStrokeColor(LINE);c.line(M,41,W-M,41);c.setFillColor(MUTED);c.setFont('Body',7);c.drawString(M,29,'Sources: '+self.section_refs+' | Engineering reference; no Product acceptance claim');c.setFont('Bold',8);c.drawRightString(W-M,29,f'{d.page:02d}');c.restoreState()
OUT.parent.mkdir(parents=True,exist_ok=True)
ReportDoc(OUT).build(story)
print(OUT)
