"""Author an editable architecture with memory contracts at 8800 x 3800."""
from pathlib import Path
from html import escape
import asyncio,json,struct

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs'/'diagrams'
STEM='aster-enterprise-memory-architecture-8800x3800-v5'
WIDTH=4400
HEIGHT=1900
S=[]
NAVY='#10244e';BLUE='#0867dc';PURPLE='#7839d2';GREEN='#15965d';RED='#c32632';MUTED='#4b617d'

def rect(x,y,w,h,fill='white',stroke='#b6c9e4',r=12,sw=1.2):
 S.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

def text(x,y,value,size=14,color=NAVY,weight=400,anchor='start',bounds=None):
 b='' if bounds is None else f' data-xmin="{bounds[0]}" data-xmax="{bounds[1]}"'
 S.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}"{b}>{escape(value)}</text>')

def lines(x,y,values,size=14,color=NAVY,step=21,bounds=None):
 for i,value in enumerate(values):text(x,y+i*step,value,size,color,bounds=bounds)

def path(points,color=NAVY,both=False,dash=False,arrow=True,width=2):
 d='M'+' L'.join(f'{x},{y}' for x,y in points)
 mark={'#10244e':'navy','#0867dc':'blue','#7839d2':'purple','#b56a11':'amber'}.get(color,'navy')
 S.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"'+
   (f' marker-end="url(#{mark})"' if arrow else '')+(f' marker-start="url(#{mark})"' if both else '')+(' stroke-dasharray="7 5"' if dash else '')+'/>')

def icon(kind,x,y,color=BLUE,scale=1):
 S.append(f'<g transform="translate({x},{y}) scale({scale})" fill="none" stroke="{color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">')
 if kind in ('layers','repo'):
  S.append('<path d="M2 9 16 2 30 9 16 16Z M2 16 16 23 30 16 M2 23 16 30 30 23"/>')
 elif kind=='search':S.append('<circle cx="13" cy="13" r="10"/><path d="m21 21 10 10"/>')
 elif kind=='graph':S.append('<path d="m7 24 9-19 11 20M7 24h20"/><circle cx="16" cy="5" r="4" fill="white"/><circle cx="7" cy="24" r="4" fill="white"/><circle cx="27" cy="25" r="4" fill="white"/>')
 elif kind=='writer':S.append('<path d="m3 29 3-10L23 2l7 7-17 17Z M6 19l7 7M20 5l7 7"/>')
 elif kind=='context':S.append('<rect x="4" y="3" width="25" height="28" rx="3"/><path d="M10 10h13M10 17h13M10 24h8"/>')
 elif kind=='database':S.append('<ellipse cx="16" cy="6" rx="14" ry="5"/><path d="M2 6v20c0 7 28 7 28 0V6M2 15c0 7 28 7 28 0M2 23c0 7 28 7 28 0"/>')
 elif kind=='star':S.append('<path d="m16 1 4 11 12 4-12 4-4 12-4-12L1 16l11-4Z"/>')
 elif kind=='cloud':S.append('<path d="M7 27C-2 27-1 13 8 13 8 0 27 0 27 13 37 13 37 27 27 27Z"/>')
 elif kind=='users':S.append('<circle cx="16" cy="8" r="6"/><path d="M5 31v-6c0-12 22-12 22 0v6M2 7a5 5 0 0 0 0 10M30 7a5 5 0 0 1 0 10"/>')
 elif kind=='clock':S.append('<circle cx="16" cy="16" r="14"/><path d="M16 7v10l7 4"/>')
 elif kind=='shield':S.append('<path d="M16 1 29 6v12c0 7-13 14-13 14S3 25 3 18V6Z M9 16l5 5 10-11"/>')
 else:S.append('<rect x="3" y="4" width="26" height="24" rx="4"/><path d="M8 12h16M8 20h16"/>')
 S.append('</g>')

def panel(x,y,w,h,title,color=NAVY):
 rect(x,y,w,h,'#f7faff','#78a2da',17,1.5)
 rect(x,y,w,48,'url(#navyFill)',color,16,0)
 rect(x,y+26,w,22,'url(#navyFill)',color,0,0)
 text(x+23,y+32,title,23,'white',700,bounds=(x+20,x+w-20))

def card(x,y,w,h,title,body,kind=None,tint='white',accent=BLUE,title_size=18,body_size=14,step=21):
 rect(x,y,w,h,tint,'#a6bfdf')
 tx=x+18
 if kind:icon(kind,x+17,y+17,accent,.72);tx=x+51
 text(tx,y+32,title,title_size,accent,700,bounds=(tx,x+w-15))
 lines(x+18,y+61,body,body_size,step=step,bounds=(x+14,x+w-14))

def component(x,y,title,body,number,kind,accent=BLUE,tint='white'):
 rect(x,y,258,118,tint,'#9ebbe2')
 icon(kind,x+14,y+15,accent,.7)
 text(x+46,y+30,title,17,accent,700,bounds=(x+45,x+245))
 text(x+238,y+17,number,10,MUTED,700,'end')
 lines(x+14,y+58,body,13.2,step=20,bounds=(x+12,x+247))


def detail_table(x,y,width,headers,rows,widths,row_height=36,size=15):
 """Native SVG tables with explicit cell bounds for render-time checks."""
 rect(x,y,width,row_height,'#dfeafb','none',6,0)
 for index,row in enumerate([headers,*rows]):
  yy=y+index*row_height
  if index:rect(x,yy,width,row_height,'white' if index%2 else '#f3f7fd','#d6e1f1',0,.7)
  xx=x
  for j,value in enumerate(row):
   text(xx+12,yy+row_height*.66,str(value),size,NAVY,700 if not index else 400,bounds=(xx+9,xx+widths[j]-9))
   xx+=widths[j]


def codebox(x,y,w,h,title,body,accent=BLUE,size=15,step=22):
 rect(x,y,w,h,'#f4f8fe','#c1d2e8',9,1)
 text(x+17,y+28,title,16,accent,700,bounds=(x+14,x+w-14))
 S.append('<g font-family="Menlo, Consolas, monospace">')
 lines(x+17,y+55,body,size,step=step,bounds=(x+14,x+w-14))
 S.append('</g>')


def memory_details(contracts_only=False):
 # The original end-to-end architecture stays intact at left. This adjacent
 # data-contract plane is part of the SAME SVG and high-resolution PNG.
 if not contracts_only:
  text(2430,58,'Memory structures, versions & refresh contract',36,NAVY,700,bounds=(2420,4370))
  text(2430,96,'Logical examples only  •  U01 = user_id  •  S-A / S-B = conversation_id  •  C1 / C2 / C3 = stable per-user context labels',17,MUTED,bounds=(2420,4370))
 panel(2420,140,940,625,'01  SHORT-TERM MEMORY  •  DIRECT HARNESS REDIS')
 text(2442,217,'Owner-scoped keys; conversations and contexts stay identifiable',18,NAVY,700,bounds=(2438,3340))
 codebox(2442,235,896,153,'Chat turn  •  key: aster:harness:U01:chat_turn:<message_id>',[
  '{ user_id: "U01", conversation_id: "S-A",',
  '  message: { id: 901, role: "user", content: "…", created: <timestamp> },',
  '  resolved_context: { durable_context_id: "<C2-id>",',
  '    durable_context_label: "C2", supporting_contexts: [<C1>] } }'],size=15,step=23)
 codebox(2442,402,896,175,'Context event index  •  key: aster:harness:U01:chat_context',[
  '[ { user_id: "U01", context_id: "<C2-id>", conversation_id: "S-A",',
  '    turn: 38, event_sequence: 150, message_id: 901,',
  '    episode_id: "<L0-event-id>", kind: "message | tool", payload: {…} },',
  '  { user_id: "U01", context_id: "<C1-id>", conversation_id: "S-B",',
  '    turn: 9, event_sequence: 186, message_id: 952, … } ]'],size=15,step=23)
 card(2442,591,440,149,'Ongoing work  •  per conversation',[
  'Key: ongoing_work:S-A (under U01)',
  'Active context + current user message',
  'Travel / spending task; availability state',
  'Fresh task state is used on every turn'],accent=BLUE,title_size=17,body_size=14.5,step=22)
 card(2898,591,440,149,'Agent state  •  persistent checkpoints',[
  'thread_id: user_id:session_id:run_id',
  'checkpoint_id + namespace + parent',
  'Channel values / versions; pending writes',
  'No TTL; persistence + noeviction required'],accent=PURPLE,title_size=17,body_size=14.5,step=22)
 text(2444,757,'Turns / context / work: 24 h Redis retention; owned durable log supports recovery.',14.4,MUTED,bounds=(2440,3338))

 panel(3380,140,990,625,'02  LONG-TERM CONTEXT CACHE  •  DIRECT HARNESS REDIS')
 text(3402,217,'One atomically replaced user view; context versions may differ',18,NAVY,700,bounds=(3398,4350))
 codebox(3402,235,946,309,'Key: aster:harness:U01:long_term_context',[
  '{ user_id: "U01", head_version: 3,                 // display: V3',
  '  created_at: "10:05:00Z", checked_at: "10:06:00Z",',
  '  next_check_at: "10:12:00Z",                     // USER-level',
  '  manifest: { "<C1-id>": 1, "<C2-id>": 3, "<C3-id>": 2 },',
  '  updated_contexts: ["<C2-id>"],                  // since known V2',
  '  contexts: [ { user_id: "U01", context_id: "<C2-id>",',
  '    context_label: "C2", version: 3, state: {…}, memory: {…},',
  '    watermarks: { "S-A": { through_turn: 38,',
  '      through_event_sequence: 150, through_message_id: 901 } },',
  '    valid_until: <evidence-validity timestamp> } ],',
  '  guard: { consent: […], source_epoch: 4, floors: […], excluded: […] },',
  '  catalog_ids: […], complete: true, deferred_contexts: {} }'],size=14.6,step=21)
 text(3404,573,'memory JSON = Context Builder output, with citations',19,BLUE,700,bounds=(3400,4345))
 lines(3404,605,[
  'profile → L3 curated text; notes[] → ranked L1 evidence records',
  'graph[] → L2 edges supported by selected note_ids',
  'dependency_note_ids, ontology_version, token_count; selection metadata',
  'Optional qualified-entity metadata and de-identified agent_memory',
  'Logical refresh: 6 min or earlier validity boundary. Redis retention: 24 h.',
  'Times shown as UTC for readability; wire values are epoch seconds.'
 ],15.6,step=25,bounds=(3400,4348))

 panel(2420,795,1950,420,'03  LONG-TERM AUTHORITY  •  SPARSE CONTEXT VERSIONS + PER-CONVERSATION COVERAGE')
 text(2442,869,'Each changed context writes a complete immutable payload; the user manifest is the atomic commit point.',18,NAVY,700,bounds=(2438,4350))
 detail_table(2442,890,715,['Publication','Changed rows','Effective manifest'],[
  ['U01 / V1','C1, C2','C1@V1 · C2@V1'],
  ['U01 / V2','C3','C1@V1 · C2@V1 · C3@V2'],
  ['U01 / V3','C2','C1@V1 · C2@V3 · C3@V2'],
 ],[153,155,407],row_height=39,size=16)
 text(2444,1082,'Stable context catalog (illustrative labels)',18,BLUE,700,bounds=(2440,3150))
 lines(2444,1111,[
  'C1 = broad user dining  •  C2 = one qualified dining venue',
  'C3 = broad user travel  •  further entities get their own IDs',
  'Scope = user + stable context ID; labels are not global domain codes.'
 ],15.5,step=26,bounds=(2440,3155))
 text(3186,915,'Watermark key = user + CONTEXT PAYLOAD version + context + conversation',17,PURPLE,700,bounds=(3182,4348))
 detail_table(3186,935,1162,['User','Payload','Context','Conversation','Through turn','Event seq.','Message ID'],[
  ['U01','V1','C1','S-A','33','121','820'],
  ['U01','V1','C1','S-B','8','94','760'],
  ['U01','V3','C2','S-A','38','150','901'],
  ['U01','V2','C3','S-A','46','183','940'],
 ],[92,115,123,222,202,194,214],row_height=36,size=15.5)
 lines(3186,1149,[
  'C1@V1 and C3@V2 keep their OWN coverage even when the user head is V3.',
  'Stored rows: user_id, context_id, version, payload_json, coverage_json, hash, valid_until.'
 ],15.2,step=26,bounds=(3182,4348))

 panel(2420,1245,1950,595,'04  FETCH PROTOCOL  •  SAME VERSION IS A VALID RESPONSE; CHAT NEVER WAITS FOR THE NEXT D1')
 text(2442,1319,'New chat → async published-view preload. Each prompt → select contexts; read Redis; call service only when required.',18,NAVY,700,bounds=(2438,4348))
 codebox(2442,1341,600,137,'Refresh request  •  Memory Service operation',[
  'memory_view(user_id="U01", known_version=3)',
  'Init uses memory_peek (no model materialization).',
  'Known version identifies the last user publication.'
 ],size=14.5,step=24)
 path([(3042,1404),(3110,1404)],BLUE)
 codebox(3110,1341,1238,137,'D1 / D2 has NOT published V4 yet  •  normal JSON response',[
  '{ user_id: "U01", head_version: 3, not_modified: true, updated_contexts: [],',
  '  manifest: { C1: 1, C2: 3, C3: 2 }, contexts: [<same full safe payloads>],',
  '  checked_at: "10:12:00Z", next_check_at: "10:18:00Z", … }'
 ],size=15.5,step=24)
 card(2442,1496,600,168,'Before next_check_at',[
  'Reuse the valid user view and selected C1 / C2 / C3.',
  'Fresh session/task state is always added on every prompt.',
  'No background minute polling; no wait for a new version.',
  'A late init result cannot replace a newer cached head.'
 ],accent=BLUE,title_size=19,body_size=15.5,step=27)
 card(3060,1496,634,168,'When a new version IS available',[
  'Return the new head, full effective manifest and payloads.',
  'updated_contexts lists context IDs with a newer payload.',
  'Harness atomically replaces its fetched user view.',
  'Unchanged contexts retain older versions + watermarks.'
 ],accent=GREEN,title_size=19,body_size=15.5,step=27)
 card(3712,1496,636,168,'No initial memory / unavailable context',[
  'No usable publication: head_version=null, contexts=[].',
  'Use current task/session and relevant uncovered events.',
  'Provider failure: deferred_contexts flags unavailability;',
  'keep safe prior coverage; never infer verified absence.'
 ],accent=PURPLE,title_size=19,body_size=15.5,step=27)
 text(2444,1702,'Refresh triggers',20,BLUE,700,bounds=(2440,4348))
 lines(2444,1733,[
  'USER-level next_check_at reached; cache absent/incomplete; newly resolved context missing from catalog; requested context deferred.',
  'Consent, source edits, exclusions or evidence expiry can bypass the cache early. No stale revoked payload is reused.',
  'next_check_at = min(checked_at + 360 seconds, returned view’s earliest evidence-validity boundary); a check time does not promise a new version.',
  'not_modified does not mean “no activity”: L0 and short-term turns can grow while the latest committed long-term version stays V3.'
 ],16.2,step=29,bounds=(2440,4348))
 if contracts_only:return

 # Lower left: event-level overlay and independent learning source frontiers.
 panel(30,1390,2340,450,'05  HOW EVERY ANSWER COMBINES MEMORY  •  EVENT WATERMARKS + INDEPENDENT D1 / D2 INPUTS')
 codebox(52,1458,1120,171,'Per-context / per-conversation delta selection',[
  'selected = primary context C2 + relevant supporting context C1',
  'For each selected context and each authorized conversation:',
  '  include event IF event_sequence > that context/conversation watermark',
  'Example: C1 / S-A covered turn 33, event 121 → late tool event 185',
  'still belongs to turn 33, but IS uncovered and must be included.'
 ],accent=BLUE,size=16,step=24)
 lines(54,1662,[
  'Event sequence is per USER ingestion order; turns are stable conversation ordinals.',
  'Missing watermark = zero coverage. Never compare turns across conversations.',
  'Past conversations retain provenance; their text is evidence, not current instructions.',
  'Delivery is bounded; omitted-event count is traced. Exhaustive recall uses history tools.',
  'Answer input = selected L1/L2/L3 JSON + relevant uncovered events + current request/state.'
 ],16,step=29,bounds=(50,1167))
 detail_table(1202,1458,1146,['Learning stage','Starting state','Raw delta / publication rule'],[
  ['D1 / every 5 min','Latest working L1 / L2 / L3','Own processed frontier → captured target'],
  ['D2 / daily','Retained prior-D2-only baseline','Own D2 frontier → fixed daily cutoff'],
  ['Both stages','Transaction context included','Validate → publish context payloads + head'],
 ],[225,377,544],row_height=47,size=15)
 lines(1204,1692,[
  'D2 starts only after that user’s D1 catch-up; D1 waits while that user’s D2 runs.',
  'Chat and raw L0 writes continue. Later events remain pending for the next D1.',
  'Failure does not publish partial memory or advance completed coverage.',
  'Daily D2 becomes latest working state and the next retained D2 baseline.'
 ],16,step=29,bounds=(1200,2345))
 text(54,1813,'Raw L0: user_id, episode_id, session_id (nullable for external activity), kind, source_id, agent, payload, eligible, created + ingest_sequence.',15.7,MUTED,bounds=(50,2345))
 text(36,1875,'IMPLEMENTATION NOTE  •  Redis + versioned SQLite authority are active locally. GKE / Bigtable / Airflow / Couchbase boxes show target deployment. Example values are not live user data.',16,MUTED,bounds=(30,4370))


def build(include_details=True,mcp_memory=False,memory_snapshots=False):
 if memory_snapshots and not mcp_memory:raise ValueError('Snapshot overview requires the MCP memory layout')
 learning_shift=230 if memory_snapshots else 0
 S.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH*2}" height="{HEIGHT*2}" viewBox="0 0 {WIDTH} {HEIGHT}" font-family="Arial, Helvetica, sans-serif" text-rendering="geometricPrecision">')
 S.append('<title>Aster versioned memory target architecture</title><desc>'+('The harness invokes memory_read and memory_write on the Amex MCP server. memory_write publishes to GCP Pub/Sub; a GKE subscriber persists eligible L0. memory_read uses HTTPS to GKE on cache miss or refresh, writes returned versions and watermarks to on-premises Redis, then returns the view to the harness. ' if mcp_memory else 'The harness directly accesses TWO on-premises Redis caches: short-term turns and checkpoints, and versioned long-term context JSON. ')+'GKE Memory Service publishes sparse immutable L1/L2/L3 context versions and per-conversation event watermarks on Bigtable. Per user D2 waits for D1 catch-up; D1 waits while D2 runs. Chat and L0 ingestion continue. GKE Airflow DAGs schedule learning. Temporal is only for long-running main-agent/subagent work.</desc>')
 S.append('<defs><linearGradient id="navyFill" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#194c82"/><stop offset="1" stop-color="#0b2147"/></linearGradient>')
 for name,color in [('navy',NAVY),('blue',BLUE),('purple',PURPLE),('amber','#b56a11')]:
  S.append(f'<marker id="{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill="{color}"/></marker>')
  S.append(f'<marker id="{name}Start" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M10 0 0 5 10 10Z" fill="{color}"/></marker>')
 S.append('</defs>')
 rect(0,0,WIDTH,HEIGHT,'white','none',0,0)
 text(34,58,'Aster — End-to-End Agent, Memory & Learning Architecture',39,NAVY,700,bounds=(30,2090))
 text(36,96,'Amex MCP memory tools  •  Pub/Sub writes + HTTPS reads to GKE  •  MCP read tool manages long-term Redis  •  Bigtable L0–L3 + D1 / D2' if mcp_memory else 'On-premises harness + TWO direct Redis caches  •  GKE Memory Service  •  Bigtable L0–L3 + versioned publications  •  Transaction-aware D1 / D2',18,MUTED,bounds=(30,2330))
 rect(2110,26,258,43,'#edf4ff','#bfd1e8',22)
 text(2239,53,'MCP MEMORY • TARGET' if mcp_memory else 'ARCHITECTURE + DATA',15,BLUE,700,'middle')
 panel(30,140,1000,790,'ON-PREMISES  •  ASTER EXECUTION')
 panel(1190,140,1180,1190+learning_shift if mcp_memory else 1060,'GOOGLE CLOUD  •  MEMORY, KNOWLEDGE & LEARNING')
 panel(30,965,1000,225,'ASTER EVAL  •  INDEPENDENT ASYNCHRONOUS OBSERVER')
 # Connectors are routed in the gutters before the component faces are drawn.
 path([(282,310),(322,310)],both=True)
 text(302,297,'HTTPS',10.5,NAVY,700,'middle')
 path([(707,337),(762,337)],both=True)
 text(735,312,'REST',11,NAVY,700,'middle');text(735,326,'HTTPS',11,NAVY,700,'middle')
 path([(707,487),(762,487)],both=True)
 text(735,461,'MCP',11,NAVY,700,'middle');text(735,476,'HTTPS',11,NAVY,700,'middle')
 path([(884,400),(884,440)] if mcp_memory else [(884,430),(884,460)],both=True);text(911,425 if mcp_memory else 450,'MCP',11,NAVY,700)
 path([(515,505),(515,565)],BLUE,True)
 text(532,557,'Fresh turns + checkpoints',12,BLUE,bounds=(530,715))
 path([(322,445),(282,445)])
 text(302,432,'tools',10.5,NAVY,700,'middle')
 path([(322,480),(299,480),(299,746),(282,746)])
 path([(322,500),(310,500),(310,875),(322,875)],PURPLE,True)
 if mcp_memory:
  # Gateway reaches Amex along a separate spine; Resy stays on its own branch.
  path([(884,545),(884,565)],both=True)
  path([(762,515),(740,515),(740,700),(762,700)],both=True)
  # Only memory_read accesses the LTM cache; the harness uses the MCP tool.
  path([(762,843),(736,843),(736,795),(707,795)],BLUE,True)
  # Write and read travel in parallel gutters with no crossing connectors.
  path([(1007,765),(1105,765),(1105,252),(1212,252)],PURPLE)
  text(1090,371,'WRITE',12,PURPLE,700,'end')
  text(1090,389,'publish',11.5,PURPLE,400,'end')
  path([(1007,843),(1155,843),(1155,452),(1212,452)],BLUE,True)
  text(1166,650,'READ',12,BLUE,700)
  text(1166,668,'HTTPS',11.5,BLUE,400)
 else:
  path([(650,505),(650,540),(724,540),(724,766),(707,766)],BLUE,True)
  path([(884,600),(884,663)],both=True);text(902,637,'MCP',12,NAVY,700)
  path([(1007,570),(1019,570),(1019,845),(1007,845)],both=True)
  path([(650,235),(650,210),(1150,210),(1150,380),(1212,380)],BLUE,True)
  path([(884,235),(884,210)],BLUE,False,arrow=False)
  S.append(f'<circle cx="884" cy="210" r="3.5" fill="{BLUE}"/>')
  text(879,201,'Agents ⇄ Memory service  •  private HTTPS',13,BLUE,700,'middle')
  text(1182,366,'HTTPS',11,BLUE,700,'middle')
 # Enterprise cards.
 text(52,216,'Interactive response path',15,MUTED,700)
 card(52,235,230,150,'Clients & API',['Web • mobile • enterprise UI','Create session + async init','Submit prompt → run_id','Stream answer / inspect status','Memory Explorer • Eval Studio'],'users',title_size=18,body_size=13.5,step=18.5)
 card(322,235,385,270,'Main DeepAgent Harness',[], 'star',title_size=22)
 for i,t in enumerate(['Intent & active-context management','Plan • reason • act • invoke skills','MCP client • Amex memory tools' if mcp_memory else 'Tool / MCP client • memory client','Subagent orchestration • checkpoints']):
  yy=294+i*43;rect(339,yy,351,34,'#eaf4ff','#c1d7ef',7,.8);text(351,yy+22,t,14,NAVY,600,bounds=(348,680))
 text(340,490,'Streamed response • source-grounded decisions',12.4,MUTED,bounds=(335,696))
 card(762,235,245,165 if mcp_memory else 195,'Specialist subagents',['Dining • Travel • extensions','Own instructions, tools & state','Scoped task envelopes','Memory via Amex MCP tools' if mcp_memory else 'Shared memory-service access','Structured results to main'],'users',title_size=16.5,body_size=13,step=23)
 if mcp_memory:card(762,440,245,105,'MCP Gateway',['Discovery • routing • access','MCP over HTTPS','Amex + Resy tool traffic'],'layers',title_size=19,body_size=13,step=20)
 else:card(762,460,245,140,'MCP Gateway',['Discovery • routing • access','MCP over HTTPS','Main + specialist tool traffic','Tools retain source provenance'],'layers',title_size=19,body_size=13,step=20)
 card(52,415,230,240,'Native tools',['Sourced web research','Browser actuation & takeover','Files • images • attachments','Citation / source handling','Approval & outcome checks','Bounded repair; no blind loops'],'shield',title_size=16.8,body_size=13.2,step=27)
 card(52,695,230,197,'Model access client',['LLM inference & embeddings','Research model connections','Evaluation judge providers','Scoped provider credentials','Models external to Redis'],'cloud',title_size=16.8,body_size=12.9,step=26)
 # Both caches remain on premises; LTM access can be delegated to the MCP tool.
 rect(322,565,385,130,'#fff6f7','#d85261',12,1.4)
 icon('database',339,580,RED,.73)
 text(373,594,'Redis • short-term memory',19,RED,700,bounds=(370,693))
 text(340,615,'Isolated by user, session and agent',12.5,MUTED,bounds=(335,695))
 for yy,title,body in [(623,'Chat context','Turns + durable context IDs'),(646,'Ongoing work','Plans + tool outcomes'),(669,'Agent state','Checkpoints • no cache TTL')]:
  rect(338,yy,353,21,'white','#edc0c5',6,.8)
  text(349,yy+15,title,12.4,NAVY,700,bounds=(345,460))
  text(470,yy+15,body,12.0,MUTED,bounds=(467,682))
 rect(322,706,385,126,'#fff6f7','#d85261',12,1.4)
 icon('database',338,719,RED,.68)
 text(373,735,'Redis • long-term context cache',18,RED,700,bounds=(370,695))
 lines(339,757,['User + context + version → L1 / L2 / L3 JSON','Sparse manifest • turn AND event watermarks','memory_read checks cache / stores HTTPS result','Next-check time • return cached view on valid hit'] if mcp_memory else ['User + stable context + payload version → JSON','L1 + L2 + L3 • sparse versions + user manifest','Per-conversation turn AND event watermarks','User-level next-check time • refresh on demand'],12.3,step=21,bounds=(335,695))
 rect(322,845,385,58,'#f6f0ff','#ad8ed4',10,1)
 text(339,867,'Temporal • long-running main ↔ subagent tasks',15,PURPLE,700,bounds=(335,696))
 text(339,888,'Durable waits / retries • normal calls use REST / HTTPS',12.4,NAVY,bounds=(335,696))
 if mcp_memory:
  card(762,565,245,80,'Resy MCP Server',['Dining tools'],'layers',title_size=18.5,body_size=14)
  rect(762,670,245,225,'white','#78a2da',12,1.5)
  icon('layers',779,687,BLUE,.72)
  text(813,702,'Amex MCP Server',18.5,BLUE,700,bounds=(810,993))
  text(780,725,'Offers • Travel • Benefits',13,MUTED,bounds=(777,992))
  rect(777,739,215,53,'#f3eaff','#b78bdc',7,1)
  text(789,760,'memory_write',16.5,PURPLE,700,bounds=(786,982))
  text(789,780,'Validate → publish Pub/Sub event',11.9,NAVY,bounds=(786,982))
  rect(777,810,215,63,'#eaf4ff','#79a8dc',7,1)
  text(789,832,'memory_read',16.5,BLUE,700,bounds=(786,982))
  text(789,851,'Cache hit OR HTTPS fetch',12.2,NAVY,bounds=(786,982))
  text(789,867,'Cache JSON → return to harness',11.9,NAVY,bounds=(786,982))
 else:
  card(762,663,245,92,'Amex MCP Server',['Offers  •  Travel  •  Benefits'],'layers',title_size=18.5,body_size=14)
  card(762,799,245,93,'Resy MCP Server',['Dining tools'],'layers',title_size=18.5,body_size=14)
 text(52,925,'Every answer = selected cached memory + relevant uncovered turns + current request.',12.4,MUTED,bounds=(48,1010))
 if mcp_memory:
  card(1212,215,500,100,'GCP Pub/Sub • memory events',['Topic + subscription • asynchronous writes','event_id • retry / duplicate-safe ingestion'],'cloud',accent=PURPLE,tint='#f6f0ff',title_size=22,body_size=15,step=22)
  card(1750,215,598,100,'Read / write transport contract',['Write: publish acknowledgement; L0 is persisted by GKE later.','Read: HTTPS result → MCP tool caches JSON → returns memory.'],'context',title_size=21,body_size=14,step=22)
  path([(1462,315),(1462,345)],PURPLE)
  text(1477,336,'GKE subscriber → ingest L0',13,PURPLE,600,bounds=(1473,1728))
  S.append('<g transform="translate(0,130)">')
 # GKE service and its seven core components, plus the transaction tool.
 rect(1212,215,1136,465,'#edf5ff',BLUE,15,1.8)
 icon('cloud',1231,232,BLUE,.9)
 text(1273,253,'Memory & Knowledge Service — GKE',26,NAVY,700,bounds=(1270,2325))
 text(1232,276,'HTTPS read API + Pub/Sub subscriber  •  shared persistent memory  •  scoped context' if mcp_memory else 'FastAPI / HTTPS  •  shared persistent memory  •  scoped context  •  exact transaction totals',15,MUTED,bounds=(1228,2330))
 rect(1232,294,720,64,'#f1e9ff','#ae83e5',9,1)
 icon('shield',1246,307,PURPLE,.75)
 text(1282,320,'Resolve durable context → qualify entity → build JSON',18,PURPLE,700,bounds=(1278,1938))
 text(1282,343,'User topics + qualified entities • strict ownership and cited identity.',13.5,NAVY,bounds=(1278,1938))
 path([(1952,326),(1994,326)],BLUE,True)
 rect(1994,294,334,72,'#eaf4ff','#5592d2',9,1.2)
 text(2008,317,'Snapshot read + event ingestion' if memory_snapshots else 'Versioned read + event ingestion' if mcp_memory else 'Versioned memory read / write APIs',16,BLUE,700,bounds=(2005,2315))
 text(2008,339,'Head V3 → C1@V1 + C2@V3 + C3@V2',12.6,NAVY,bounds=(2005,2315))
 text(2008,357,'Manifest • coverage • next_check_at',12.6,MUTED,bounds=(2005,2315))
 component(1232,380,'Memory retrieval',['L3-first • relevant L1 / L2 / L0','Hybrid RRF ranking + selection','Owned sources and evidence'], '01','search')
 component(1508,380,'Semantic search',['FAISS + NumPy • L1 vectors','Lexical + semantic retrieval','Cosine similarity / KNN'], '02','layers',PURPLE,'#f7f0ff')
 component(1784,380,'Graph engine',['NetworkX • L2 traversal','Direct identity-bound evidence','Citations retained on all links'], '03','graph')
 component(2060,380,'Ontology manager',['Pydantic • typed schema','Entities, relations & constraints','Versioned ontology rules'], '04','layers')
 component(1232,522,'Memory writer',['Persist eligible Pub/Sub L0' if mcp_memory else 'Immediate raw L0 capture','Apply policy • validate D1 / D2' if memory_snapshots else 'Validate D1 / D2 proposals','Publish memory with lineage'], '05','writer')
 component(1508,522,'Memory repository',['Bigtable access boundary','L0–L3 • snapshots • ontology / policy' if memory_snapshots else 'L0–L3 • graph • ontology','Ledger • registry • provenance'], '06','repo')
 component(1784,522,'Context builder',['L3 + ranked L1 + supported L2','Budget • dedupe • citations','Structured JSON to the agent'], '07','context')
 component(2060,522,'Transaction tools',['Ingest transaction ledger','Exact totals by user + dates','Raw + category context'], '+','database',GREEN,'#effbf4')
 text(1232,665,'Seven core components  •  all persistent access through the repository  •  entity and source boundaries enforced',13,MUTED,bounds=(1228,2330))
 # All persistent service traffic crosses the repository boundary.
 path([(1637,680),(1637,730)],BLUE,True)
 text(1651,709,'Repository only',12,BLUE,700)
 rect(1212,730,1136,160+learning_shift,'#f2faf5','#4aa775',14,1.6)
 icon('database',1230,743,GREEN,.8)
 text(1273,767,'Persistent Memory — Google Cloud Bigtable',25,NAVY,700,bounds=(1270,2320))
 for x,tag,title,body,fill,color in [
  (1232,'L0','Raw memory','Prompts • events • tool outcomes','#f0f2f5','#657486'),
  (1508,'L1','Memory notes','Facts • preferences • embeddings','#e8f2ff',BLUE),
  (1784,'L2','Knowledge graph','Entities • relationships • evidence','#f0e9ff',PURPLE),
  (2060,'L3','Curated summaries','User profiles • consolidated context','#e5f6e9',GREEN)]:
  rect(x,785,258,70,fill,color,9,1)
  rect(x+10,796,38,24,color,color,5,0);text(x+29,814,tag,15,'white',700,'middle')
  text(x+59,813,title,17,NAVY,700,bounds=(x+56,x+246));text(x+12,842,body,12.3,NAVY,bounds=(x+10,x+248))
 if memory_snapshots:
  rect(1232,875,1096,110,'#e8f4fb','#509bc0',10,1.3)
  icon('context',1248,889,BLUE,.76)
  text(1289,907,'Memory Snapshots  •  memory_snapshots',22,BLUE,700,bounds=(1285,2310))
  text(1250,936,'All users: user_id + context_id + snapshot_version → Context Builder JSON combining L1 / L2 / L3',16,NAVY,bounds=(1247,2310))
  text(1250,961,'Coverage: conversation_id → watermark_turn + event_sequence  •  created_at  •  next_check_at  •  sparse version manifest',14.8,NAVY,bounds=(1247,2310))
  card(1232,1000,536,95,'Ontology Registry',['Versioned entity types, relationships and constraints','Used by D1 / D2 to build and validate the L2 graph'],'layers',accent=PURPLE,tint='#f2eaff',title_size=20,body_size=14,step=22)
  card(1792,1000,536,95,'Governance Policy',['Ownership / consent • source eligibility • retention rules','Versioned policies applied to ingestion, learning and reads'],'shield',accent=GREEN,tint='#e8f7ed',title_size=20,body_size=14,step=22)
  text(1232,1107,'Registry • ledger • source lineage • retained D2 baseline',12.6,MUTED,bounds=(1229,1720))
  # The shared publisher is a GKE service function outside Bigtable. Its
  # connector runs through the gap between ontology and governance records.
  path([(1780,1170),(1780,985)],BLUE)
  text(1800,1115,'Store snapshot',13,BLUE,600,bounds=(1795,2190))
  rect(1536,1132,488,26,'#eaf4ff','#78a2da',7,1)
  text(1780,1150,'D1 / D2 → Context Builder → Writer / Repository',15,BLUE,700,'middle',bounds=(1546,2014))
 else:
  text(1232,879,'Ontology • registry • ledger • immutable context versions / manifests • independent D1 cursor + retained D2 baseline',12.6,MUTED,bounds=(1229,2330))
 # GCP learning plane: both workers explicitly receive the same transaction context.
 if memory_snapshots:S.append(f'<g transform="translate(0,{learning_shift})">')
 rect(1212,940,1136,246,'#f8f3ff','#9e75d5',14,1.5)
 icon('clock',1231,951,PURPLE,.78)
 text(1274,973,'Dreaming & continuous learning — GKE',24,NAVY,700,bounds=(1270,2110))
 card(1232,999,250,160,'Airflow DAGs • GKE',['D1: every 5 min • pending users','D2: daily • all users','Per user: D1 catch-up → D2','D1 waits during D2 execution','Chat + L0 writes continue'],'graph',accent=PURPLE,title_size=17,body_size=12.4,step=21)
 path([(1482,1034),(1536,1034)],PURPLE);text(1509,1023,'run',11,PURPLE,600,'middle')
 path([(1482,1124),(1536,1124)],PURPLE);text(1509,1113,'run',11,PURPLE,600,'middle')
 rect(1536,999,475,70,'#eefbe5','#79bd4d',9,1.2)
 text(1551,1024,'D1 worker • any user with eligible pending events',16,GREEN,700,bounds=(1548,1998))
 text(1551,1050,'Latest L1–L3 + D1 L0 delta + transactions → snapshots' if memory_snapshots else 'Latest L1–L3 + D1 L0 delta + transactions → publish',12.7,NAVY,bounds=(1548,1998))
 rect(1536,1089,475,70,'#f0e6ff','#ae77df',9,1.2)
 text(1551,1114,'D2 worker • GKE pod • daily • all users',17,PURPLE,700,bounds=(1548,1998))
 text(1551,1140,'Prior D2 baseline + D2 L0 delta + transactions → snapshots' if memory_snapshots else 'Prior D2 baseline + D2 L0 delta + transactions → publish',12.4,NAVY,bounds=(1548,1998))
 text(1538,1178,'Then publish de-identified agent-level L1 / L2 / L3',12.5,PURPLE,600,bounds=(1535,2022))
 card(2055,999,273,160,'Transaction context',['Ledger + category aggregates','User • date range • merchant','Dining • travel • other spend','Input to BOTH D1 and D2'],'database',accent=GREEN,tint='#effbf4',title_size=17,body_size=13,step=25)
 path([(2190,890),(2190,999)],BLUE)
 text(2204,917,'Read via service',12,BLUE,600,bounds=(2200,2350))
 path([(2055,1034),(2011,1034)],PURPLE);text(2034,1023,'TX',10.5,PURPLE,700,'middle')
 path([(2055,1124),(2011,1124)],PURPLE);text(2034,1113,'TX',10.5,PURPLE,700,'middle')
 if memory_snapshots:S.append('</g>')
 path([(1212,1090+learning_shift),(1200,1090+learning_shift),(1200,700),(1361,700),(1361,680)],PURPLE)
 text(1260,720,'Publish via Memory Writer',12.5,PURPLE,700,bounds=(1245,1600))
 if mcp_memory:S.append('</g>')
 # Async observation plane and dashboards.
 path([(530,930),(530,965)],'#b56a11',dash=True)
 text(547,953,'Async execution evidence',12,'#9b5911',600)
 text(52,1030,'Response delivery never waits for judging; observations do not replay agent actions.',13.7,MUTED,bounds=(48,1010))
 card(52,1043,228,108,'DeepEval',['Relevance • context relevance','Memory coverage • session context','GEval • custom metric rubrics'],accent=PURPLE,title_size=18,body_size=11.9,step=18)
 card(294,1043,228,108,'AgentEvals',['Trajectory accuracy / efficiency','Clarification / recovery','Custom prompt for each metric'],accent=PURPLE,title_size=18,body_size=12.2,step=18)
 card(536,1043,228,108,'Pytest + technical',['Deterministic engineering checks','Dataset-driven offline regression','Original technical checks retained'],accent=BLUE,title_size=17.5,body_size=11.9,step=18)
 card(778,1043,228,108,'Evidence & reports',['OpenTelemetry • run traces','Couchbase • evidence / reports','Dashboard • scores + judge prompts'],accent=GREEN,title_size=17.5,body_size=11.8,step=18)
 text(52,1177,'Live prompts + D1 / D2 observations + offline runs  •  saved-exchange reevaluation retains technical checks',12.9,MUTED,bounds=(48,1010))
 path([(1800,1316+learning_shift),(1800,1357+learning_shift),(530,1357+learning_shift),(530,1190)] if mcp_memory else [(1800,1186),(1800,1217),(530,1217),(530,1190)],'#b56a11',dash=True)
 text(1565,1380+learning_shift if mcp_memory else 1237,'DAG / D1 / D2 evidence → async eval',12,'#9b5911',600,'middle')
 # Foreground flow ribbon. Cache hits reuse the original bounded builder result.
 if mcp_memory:S.append(f'<g transform="translate(0,{157+learning_shift})">')
 rect(30,1253,2340,72,'#f3f7fd','#a8bfdf',12,1.2)
 rect(30,1253,167,72,'url(#navyFill)',NAVY,12,0)
 text(113,1281,'EVERY PROMPT',16,'white',700,'middle')
 text(113,1305,'Foreground flow',12.5,'#d4e7ff',400,'middle')
 steps=[('Enqueue raw L0' if mcp_memory else 'Capture raw L0','Amex memory_write → Pub/Sub' if mcp_memory else 'Persist promptly via service'),('Resolve stable contexts','Broad topic + qualified entity'),('Amex memory_read' if mcp_memory else 'Read local Redis view','Cache hit / HTTPS fetch + cache' if mcp_memory else 'Check user head when due'),('Overlay uncovered events','All authorized chats • cited origin'),('Plan, tools, response','Stream results to the user'),('Async evaluation','Technical + DeepEval + AgentEvals')]
 for i,(title,body) in enumerate(steps):
  x=215+i*357
  S.append(f'<circle cx="{x+12}" cy="1288" r="13" fill="{BLUE if i<5 else PURPLE}"/>');text(x+12,1293,str(i+1),13,'white',700,'middle')
  text(x+33,1282,title,14.3,NAVY,700,bounds=(x+30,x+324));text(x+33,1305,body,12.1,MUTED,bounds=(x+30,x+328))
  if i<5:path([(x+332,1288),(x+347,1288)],BLUE,width=1.6)
 if mcp_memory:S.append('</g>')
 text(36,1508+learning_shift if mcp_memory else 1343,'PROPOSED TARGET  •  Harness invokes Amex MCP memory tools  •  memory_read owns LTM Redis lookup / fill  •  Pub/Sub write acknowledgement does not mean L0 persistence  •  Runtime unchanged' if mcp_memory else 'TARGET DEPLOYMENT  •  Both Redis caches on premises, directly accessed by harness  •  Authoritative Bigtable memory through GKE service  •  Temporal is not used for dreaming',12,MUTED,bounds=(30,2370))
 if include_details:memory_details()
 S.append('</svg>');OUT.mkdir(parents=True,exist_ok=True);target=OUT/(STEM+'.svg');target.write_text(''.join(S));return target

async def render(svg):
 from playwright.async_api import async_playwright
 async with async_playwright() as p:
  browser=await p.chromium.launch(headless=True)
  page=await browser.new_page(viewport={'width':WIDTH,'height':HEIGHT},device_scale_factor=2)
  await page.goto(svg.as_uri())
  await page.evaluate('''({width,height}) => {const svg=document.documentElement;svg.style.width=width+'px';svg.style.height=height+'px';svg.style.display='block';}''',{'width':WIDTH,'height':HEIGHT})
  await page.evaluate('document.fonts.ready')
  overflow=await page.evaluate('''() => [...document.querySelectorAll('text[data-xmin]')].flatMap(e=>{const b=e.getBBox();return b.x<Number(e.dataset.xmin)-1||b.x+b.width>Number(e.dataset.xmax)+1?[{text:e.textContent,x:b.x,right:b.x+b.width,min:e.dataset.xmin,max:e.dataset.xmax}]:[]})''')
  if overflow:print(json.dumps({'text_overflow':overflow},indent=2));raise RuntimeError('Text overflow requires layout correction')
  png=OUT/(STEM+'.png');await page.screenshot(path=str(png),full_page=False)
  dims=struct.unpack('>II',png.read_bytes()[16:24]);assert dims==(WIDTH*2,HEIGHT*2),dims
  report={'png':str(png),'svg':str(svg),'dimensions':list(dims),'text_overflows':len(overflow),'external_raster_assets':0}
  (OUT/(STEM+'-render.json')).write_text(json.dumps(report,indent=2));print(json.dumps(report))
  await browser.close()

if __name__=='__main__':asyncio.run(render(build()))
