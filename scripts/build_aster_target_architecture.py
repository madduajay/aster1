"""Author an editable vector architecture and render an exact 4800 x 2700 PNG."""
from pathlib import Path
from html import escape
import asyncio,json,struct

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs'/'diagrams'
STEM='aster-enterprise-gcp-architecture-4800x2700'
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


def build():
 S.append('<svg xmlns="http://www.w3.org/2000/svg" width="4800" height="2700" viewBox="0 0 2400 1350" font-family="Arial, Helvetica, sans-serif" text-rendering="geometricPrecision">')
 S.append('<title>Aster enterprise target architecture</title><desc>On-premises DeepAgent harness, specialists, MCP tools and Redis. Temporal is restricted to long-running main-harness and subagent tasks. Apache Airflow DAGs on GKE trigger transaction-aware D1 and D2 worker pods. Bigtable stores L0 to L3. Independent asynchronous evaluation.</desc>')
 S.append('<defs><linearGradient id="navyFill" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#194c82"/><stop offset="1" stop-color="#0b2147"/></linearGradient>')
 for name,color in [('navy',NAVY),('blue',BLUE),('purple',PURPLE),('amber','#b56a11')]:
  S.append(f'<marker id="{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill="{color}"/></marker>')
  S.append(f'<marker id="{name}Start" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M10 0 0 5 10 10Z" fill="{color}"/></marker>')
 S.append('</defs>')
 rect(0,0,2400,1350,'white','none',0,0)
 text(34,58,'Aster — End-to-End Agent, Memory & Learning Architecture',39,NAVY,700,bounds=(30,2090))
 text(36,96,'On-premises execution + Redis  •  GKE memory service  •  Bigtable L0–L3  •  Transaction-aware dreaming  •  Async evaluation',18,MUTED,bounds=(30,2330))
 rect(2110,26,258,43,'#edf4ff','#bfd1e8',22)
 text(2239,53,'TARGET  •  4800 × 2700',15,BLUE,700,'middle')
 panel(30,140,1000,790,'ON-PREMISES  •  ASTER EXECUTION')
 panel(1190,140,1180,1060,'GOOGLE CLOUD  •  MEMORY, KNOWLEDGE & LEARNING')
 panel(30,965,1000,225,'ASTER EVAL  •  INDEPENDENT ASYNCHRONOUS OBSERVER')
 # Connectors are routed in the gutters before the component faces are drawn.
 path([(282,310),(322,310)],both=True)
 text(302,297,'HTTPS',10.5,NAVY,700,'middle')
 path([(707,337),(762,337)],both=True)
 text(735,312,'REST',11,NAVY,700,'middle');text(735,326,'HTTPS',11,NAVY,700,'middle')
 path([(707,487),(762,487)],both=True)
 text(735,461,'MCP',11,NAVY,700,'middle');text(735,476,'HTTPS',11,NAVY,700,'middle')
 path([(884,430),(884,460)],both=True);text(911,450,'MCP',11,NAVY,700)
 path([(515,505),(515,565)],BLUE,True)
 text(532,540,'Fresh short-term context each turn',12,BLUE,bounds=(530,745))
 path([(322,445),(282,445)])
 text(302,432,'tools',10.5,NAVY,700,'middle')
 path([(322,480),(299,480),(299,746),(282,746)])
 path([(322,500),(310,500),(310,815),(322,815)],PURPLE,True)
 path([(884,600),(884,663)],both=True);text(902,637,'MCP',12,NAVY,700)
 path([(1007,570),(1019,570),(1019,845),(1007,845)],both=True)
 # One common memory HTTPS connection; no direct enterprise-to-Bigtable path.
 path([(650,235),(650,210),(1150,210),(1150,380),(1212,380)],BLUE,True)
 path([(884,235),(884,210)],BLUE,False,arrow=False)
 S.append(f'<circle cx="884" cy="210" r="3.5" fill="{BLUE}"/>')
 text(879,201,'Agents ⇄ Memory service  •  private HTTPS',13,BLUE,700,'middle')
 text(1182,366,'HTTPS',11,BLUE,700,'middle')
 # Enterprise cards.
 text(52,216,'Interactive response path',15,MUTED,700)
 card(52,235,230,150,'Clients & API',['Web • mobile • enterprise UI','Create session + async init','Submit prompt → run_id','Stream answer / inspect status','Memory Explorer • Eval Studio'],'users',title_size=18,body_size=13.5,step=18.5)
 card(322,235,385,270,'Main DeepAgent Harness',[], 'star',title_size=22)
 for i,t in enumerate(['Intent & active-context management','Plan • reason • act • invoke skills','Tool / MCP client • memory client','Subagent orchestration • checkpoints']):
  yy=294+i*43;rect(339,yy,351,34,'#eaf4ff','#c1d7ef',7,.8);text(351,yy+22,t,14,NAVY,600,bounds=(348,680))
 text(340,490,'Streamed response • source-grounded decisions',12.4,MUTED,bounds=(335,696))
 card(762,235,245,195,'Specialist subagents',['Dining • Travel • extensions','Own instructions, tools & state','Scoped task envelopes','Shared memory-service access','Structured results to main'],'users',title_size=16.5,body_size=13,step=23)
 card(762,460,245,140,'MCP Gateway',['Discovery • routing • access','MCP over HTTPS','Main + specialist tool traffic','Tools retain source provenance'],'layers',title_size=19,body_size=13,step=20)
 card(52,415,230,240,'Native tools',['Sourced web research','Browser actuation & takeover','Files • images • attachments','Citation / source handling','Approval & outcome checks','Bounded repair; no blind loops'],'shield',title_size=16.8,body_size=13.2,step=27)
 card(52,695,230,197,'Model access client',['LLM inference & embeddings','Research model connections','Evaluation judge providers','Scoped provider credentials','Models external to Redis'],'cloud',title_size=16.8,body_size=12.9,step=26)
 # Redis is a four-group scoped working store, not a durable memory layer.
 rect(322,565,385,170,'#fff6f7','#d85261',12,1.4)
 icon('database',339,580,RED,.73)
 text(373,594,'Redis • short-term memory',19,RED,700,bounds=(370,693))
 text(340,615,'Isolated by user, session and agent',12.5,MUTED,bounds=(335,695))
 for xx,yy,title,body in [(338,627,'Chat context','Recent prompt turns'),(523,627,'Ongoing work','Plans + tool outcomes'),(338,681,'Agent state','Checkpoints / resumption'),(523,681,'Memory context cache','User + context • TTL 6 min')]:
  rect(xx,yy,168,43,'white','#edc0c5',6,.8);text(xx+9,yy+17,title,12.6,NAVY,700,bounds=(xx+7,xx+162));text(xx+9,yy+34,body,11.4,MUTED,bounds=(xx+7,xx+162))
 card(322,790,385,102,'Temporal • long-running tasks',['Only long-running main ↔ subagent tasks','Durable waits • retries • restart recovery','Standard calls: direct REST over HTTPS'],'clock',title_size=18.5,body_size=13.5,step=18)
 card(762,663,245,92,'Amex MCP Server',['Offers  •  Travel  •  Benefits'],'layers',title_size=18.5,body_size=14)
 card(762,799,245,93,'Resy MCP Server',['Dining tools'],'layers',title_size=18.5,body_size=14)
 text(52,914,'Long-term access: Memory & Knowledge Service only.',13,MUTED,bounds=(48,730))
 # GKE service and its seven core components, plus the transaction tool.
 rect(1212,215,1136,465,'#edf5ff',BLUE,15,1.8)
 icon('cloud',1231,232,BLUE,.9)
 text(1273,253,'Memory & Knowledge Service — GKE',26,NAVY,700,bounds=(1270,2325))
 text(1232,276,'FastAPI / HTTPS  •  shared persistent memory  •  scoped context  •  exact transaction totals',15,MUTED,bounds=(1228,2330))
 rect(1232,294,1096,64,'#f1e9ff','#ae83e5',9,1)
 icon('shield',1246,307,PURPLE,.75)
 text(1282,320,'Active context resolver → qualified entity gate → context-cache policy',18,PURPLE,700,bounds=(1278,2315))
 text(1282,343,'Topic memory stays separate from entity memory; ambiguous identity matches return empty.',13.5,NAVY,bounds=(1278,2315))
 component(1232,380,'Memory retrieval',['L3-first • relevant L1 / L2 / L0','Hybrid RRF ranking + selection','Owned sources and evidence'], '01','search')
 component(1508,380,'Semantic search',['FAISS + NumPy • L1 vectors','Lexical + semantic retrieval','Cosine similarity / KNN'], '02','layers',PURPLE,'#f7f0ff')
 component(1784,380,'Graph engine',['NetworkX • L2 traversal','Direct identity-bound evidence','Citations retained on all links'], '03','graph')
 component(2060,380,'Ontology manager',['Pydantic • typed schema','Entities, relations & constraints','Versioned ontology rules'], '04','layers')
 component(1232,522,'Memory writer',['Immediate raw L0 capture','Validate D1 / D2 proposals','Publish memory with lineage'], '05','writer')
 component(1508,522,'Memory repository',['Bigtable access boundary','L0–L3 • graph • ontology','Ledger • registry • provenance'], '06','repo')
 component(1784,522,'Context builder',['L3 + ranked L1 + supported L2','Budget • dedupe • citations','Structured JSON to the agent'], '07','context')
 component(2060,522,'Transaction tools',['Ingest transaction ledger','Exact totals by user + dates','Raw + category context'], '+','database',GREEN,'#effbf4')
 text(1232,665,'Seven core components  •  all persistent access through the repository  •  entity and source boundaries enforced',13,MUTED,bounds=(1228,2330))
 # All persistent service traffic crosses the repository boundary.
 path([(1637,680),(1637,730)],BLUE,True)
 text(1651,709,'Repository only',12,BLUE,700)
 rect(1212,730,1136,160,'#f2faf5','#4aa775',14,1.6)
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
 text(1232,879,'Ontology • entity identities • active registry • enterprise/world knowledge • transaction ledger + category aggregates',12.6,MUTED,bounds=(1229,2330))
 # GCP learning plane: both workers explicitly receive the same transaction context.
 rect(1212,940,1136,246,'#f8f3ff','#9e75d5',14,1.5)
 icon('clock',1231,951,PURPLE,.78)
 text(1274,973,'Dreaming & continuous learning — GKE',24,NAVY,700,bounds=(1270,2110))
 card(1232,999,250,160,'Airflow DAGs • GKE',['Scheduled DAG orchestration','D1: every 5 min • active users','D2: daily • all users','D1 catch-up → D2 → publish','Retries • idempotent tasks'],'graph',accent=PURPLE,title_size=17,body_size=12.9,step=21)
 path([(1482,1034),(1536,1034)],PURPLE);text(1509,1023,'run',11,PURPLE,600,'middle')
 path([(1482,1124),(1536,1124)],PURPLE);text(1509,1113,'run',11,PURPLE,600,'middle')
 rect(1536,999,475,70,'#eefbe5','#79bd4d',9,1.2)
 text(1551,1024,'D1 worker • GKE pod • active chat users',17,GREEN,700,bounds=(1548,1998))
 text(1551,1050,'Pending L0 + transaction context → L1 / L2 / L3',13,NAVY,bounds=(1548,1998))
 rect(1536,1089,475,70,'#f0e6ff','#ae77df',9,1.2)
 text(1551,1114,'D2 worker • GKE pod • daily • all users',17,PURPLE,700,bounds=(1548,1998))
 text(1551,1140,'Consolidate transactions & memory → L1 / L2 / L3',13,NAVY,bounds=(1548,1998))
 text(1538,1178,'Then publish de-identified agent-level L1 / L2 / L3',12.5,PURPLE,600,bounds=(1535,2022))
 card(2055,999,273,160,'Transaction context',['Ledger + category aggregates','User • date range • merchant','Dining • travel • other spend','Input to BOTH D1 and D2'],'database',accent=GREEN,tint='#effbf4',title_size=17,body_size=13,step=25)
 path([(2190,890),(2190,999)],BLUE)
 text(2204,917,'Read via service',12,BLUE,600,bounds=(2200,2350))
 path([(2055,1034),(2011,1034)],PURPLE);text(2034,1023,'TX',10.5,PURPLE,700,'middle')
 path([(2055,1124),(2011,1124)],PURPLE);text(2034,1113,'TX',10.5,PURPLE,700,'middle')
 path([(1212,1090),(1200,1090),(1200,700),(1361,700),(1361,680)],PURPLE)
 text(1260,720,'Publish via Memory Writer',12.5,PURPLE,700,bounds=(1245,1600))
 # Async observation plane and dashboards.
 path([(530,930),(530,965)],'#b56a11',dash=True)
 text(547,953,'Async execution evidence',12,'#9b5911',600)
 text(52,1030,'Response delivery never waits for judging; observations do not replay agent actions.',13.7,MUTED,bounds=(48,1010))
 card(52,1043,228,108,'DeepEval',['Relevance • context relevance','Memory coverage • session context','GEval • custom metric rubrics'],accent=PURPLE,title_size=18,body_size=11.9,step=18)
 card(294,1043,228,108,'AgentEvals',['Trajectory accuracy / efficiency','Clarification / recovery','Custom prompt for each metric'],accent=PURPLE,title_size=18,body_size=12.2,step=18)
 card(536,1043,228,108,'Pytest + technical',['Deterministic engineering checks','Dataset-driven offline regression','Original technical checks retained'],accent=BLUE,title_size=17.5,body_size=11.9,step=18)
 card(778,1043,228,108,'Evidence & reports',['OpenTelemetry • run traces','Couchbase • evidence / reports','Dashboard • scores + judge prompts'],accent=GREEN,title_size=17.5,body_size=11.8,step=18)
 text(52,1177,'Live prompts + D1 / D2 observations + offline runs  •  saved-exchange reevaluation retains technical checks',12.9,MUTED,bounds=(48,1010))
 path([(1800,1186),(1800,1217),(530,1217),(530,1190)],'#b56a11',dash=True)
 text(1565,1237,'DAG / D1 / D2 evidence → async eval',12,'#9b5911',600,'middle')
 # Foreground flow ribbon. Cache hits reuse the original bounded builder result.
 rect(30,1253,2340,72,'#f3f7fd','#a8bfdf',12,1.2)
 rect(30,1253,167,72,'url(#navyFill)',NAVY,12,0)
 text(113,1281,'EVERY PROMPT',16,'white',700,'middle')
 text(113,1305,'Foreground flow',12.5,'#d4e7ff',400,'middle')
 steps=[('Capture raw L0','Persist promptly via service'),('Fresh chat + context','Resolve topic / actual entity'),('Redis hit or service fetch','Cache by user + context • 6 min'),('Use bounded memory','Cached / built L3 + L1 + L2'),('Plan, tools, response','Stream results to the user'),('Async evaluation','Technical + DeepEval + AgentEvals')]
 for i,(title,body) in enumerate(steps):
  x=215+i*357
  S.append(f'<circle cx="{x+12}" cy="1288" r="13" fill="{BLUE if i<5 else PURPLE}"/>');text(x+12,1293,str(i+1),13,'white',700,'middle')
  text(x+33,1282,title,14.3,NAVY,700,bounds=(x+30,x+324));text(x+33,1305,body,12.1,MUTED,bounds=(x+30,x+328))
  if i<5:path([(x+332,1288),(x+347,1288)],BLUE,width=1.6)
 text(36,1343,'TARGET DEPLOYMENT  •  No direct agent → Bigtable access  •  User / session / agent isolation  •  Cited identity before entity memory',12,MUTED,bounds=(30,2370))
 S.append('</svg>');OUT.mkdir(parents=True,exist_ok=True);target=OUT/(STEM+'.svg');target.write_text(''.join(S));return target

async def render(svg):
 from playwright.async_api import async_playwright
 async with async_playwright() as p:
  browser=await p.chromium.launch(headless=True)
  page=await browser.new_page(viewport={'width':2400,'height':1350},device_scale_factor=2)
  await page.goto(svg.as_uri())
  await page.evaluate('''() => {const svg=document.documentElement;svg.style.width='2400px';svg.style.height='1350px';svg.style.display='block';}''')
  await page.evaluate('document.fonts.ready')
  overflow=await page.evaluate('''() => [...document.querySelectorAll('text[data-xmin]')].flatMap(e=>{const b=e.getBBox();return b.x<Number(e.dataset.xmin)-1||b.x+b.width>Number(e.dataset.xmax)+1?[{text:e.textContent,x:b.x,right:b.x+b.width,min:e.dataset.xmin,max:e.dataset.xmax}]:[]})''')
  if overflow:print(json.dumps({'text_overflow':overflow},indent=2));raise RuntimeError('Text overflow requires layout correction')
  png=OUT/(STEM+'.png');await page.screenshot(path=str(png),full_page=False)
  dims=struct.unpack('>II',png.read_bytes()[16:24]);assert dims==(4800,2700),dims
  report={'png':str(png),'svg':str(svg),'dimensions':list(dims),'text_overflows':len(overflow),'external_raster_assets':0}
  (OUT/(STEM+'-render.json')).write_text(json.dumps(report,indent=2));print(json.dumps(report))
  await browser.close()

if __name__=='__main__':asyncio.run(render(build()))
