"""Flow-first companion diagram; compact summaries replace detailed schemas."""
import asyncio

import build_aster_target_architecture as a


def build():
 a.WIDTH=2400;a.HEIGHT=2100
 a.STEM='aster-memory-flow-learning-4800x4200-v8'
 a.S.clear()
 a.S.append('<svg xmlns="http://www.w3.org/2000/svg" width="4800" height="4200" viewBox="0 0 2400 2100" font-family="Arial, Helvetica, sans-serif" text-rendering="geometricPrecision"><title>Aster memory read, write and learning flows</title><desc>Flow-first memory architecture. D1 and D2 use LLM memory processing, an embedding model for L1 vectors, the Ontology Manager to constrain L2 relationships, and L3 curation before atomic version publication. The agent directly reads Redis caches and invokes Memory Service APIs on refresh.</desc><defs><linearGradient id="navyFill" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#194c82"/><stop offset="1" stop-color="#0b2147"/></linearGradient>')
 for name,color in [('navy',a.NAVY),('blue',a.BLUE),('purple',a.PURPLE),('amber','#b56a11')]:
  a.S.append(f'<marker id="{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill="{color}"/></marker>')
 a.S.append('</defs>')
 a.rect(0,0,2400,2100,'white','none',0,0)
 a.text(34,60,'Aster — Memory Read, Write & Learning Flows',42,a.NAVY,700,bounds=(30,2040))
 a.text(36,105,'Agent-managed Redis caches  •  Memory Service APIs  •  Versioned L1 / L2 / L3 + fresh conversation events',23,a.MUTED,bounds=(30,2350))
 a.rect(2080,29,290,48,'#edf4ff','#bfd1e8',22)
 a.text(2225,61,'02  •  MEMORY FLOW',21,a.BLUE,700,'middle')

 a.panel(30,145,2340,220,'WRITE  •  CAPTURE RAW EVENTS IMMEDIATELY')
 a.card(60,218,430,120,'Aster agent',[
  'Prompts, responses and tool events',
  'User + conversation + source IDs'
 ],'star',title_size=27,body_size=21,step=31)
 a.card(820,218,600,120,'Memory Service  •  write API',[
  'Validate ownership, consent and secret rules',
  'Assign the event ingestion position'
 ],'shield',title_size=27,body_size=21,step=31)
 a.card(1850,218,490,120,'L0  •  durable raw memory',[
  'Persist eligible events with provenance',
  'Available to D1 / D2 asynchronously'
 ],'database',title_size=26,body_size=21,step=31)
 a.path([(490,275),(820,275)],a.BLUE)
 a.text(655,251,'Write each event',22,a.BLUE,600,'middle')
 a.path([(1420,275),(1850,275)],a.BLUE)
 a.text(1635,251,'Store raw L0',22,a.BLUE,600,'middle')

 a.panel(30,400,2340,540,'READ  •  REUSE VALID MEMORY; REFRESH ONLY WHEN REQUIRED')
 a.card(60,482,420,153,'1  Resolve context',[
  'User + current conversation',
  'Primary + supporting contexts',
  'Example: C2 venue + C1 dining'
 ],'star',title_size=27,body_size=21,step=30)
 a.card(710,482,430,153,'2  Check long-term cache',[
  'Agent directly reads local Redis',
  'Head V3 + context JSON',
  'Check user-level next_check_at'
 ],'database',accent=a.RED,title_size=25,body_size=21,step=30)
 a.card(1390,482,430,153,'3  Assemble agent context',[
  'Selected L1 + L2 + L3 JSON',
  '+ relevant uncovered events',
  '+ fresh short-term task state'
 ],'context',title_size=25,body_size=21,step=30)
 a.card(2000,482,340,153,'4  Respond',[
  'Reason and invoke tools',
  'Stream the answer',
  'Current request guides action'
 ],'star',title_size=27,body_size=21,step=30)
 a.path([(480,550),(710,550)],a.BLUE)
 a.text(595,523,'User + contexts',21,a.BLUE,600,'middle')
 a.path([(1140,550),(1390,550)],a.BLUE)
 a.text(1265,523,'HIT / valid',22,a.GREEN,700,'middle')
 a.path([(1820,550),(2000,550)],a.BLUE)
 a.text(1910,523,'Use context',21,a.BLUE,600,'middle')

 # Refresh is a branch initiated by the agent, never by Redis itself.
 a.path([(850,635),(850,755)],a.PURPLE)
 a.text(828,696,'MISS / due',22,a.PURPLE,700,'end')
 a.path([(1600,755),(1600,691),(1080,691),(1080,635)],a.BLUE)
 a.text(1340,680,'Return view → atomically cache',21,a.BLUE,600,'middle')
 a.card(710,755,1110,133,'Agent invokes Memory Service  •  read API + Context Builder',[
  'Fetch effective context JSON + versions + conversation watermarks',
  'Return checked_at and next_check_at, even if the head is unchanged'
 ],'cloud',accent=a.PURPLE,tint='#f5efff',title_size=27,body_size=23,step=34)
 a.text(60,918,'Async init can preload the published view. All service calls are made by the agent; Redis is never an API proxy.',22,a.MUTED,bounds=(55,2340))

 a.panel(30,975,2340,660,'D1 / D2 LEARNING  •  EMBEDDING MODEL + ONTOLOGY-DRIVEN GRAPH + CURATED MEMORY')
 a.card(60,1050,410,185,'Dreaming workers',[
  'D1: every 5 min; pending users',
  'D2: daily, after user’s D1',
  'Delta L0 + transaction context',
  'D1 waits while that user’s D2 runs'
 ],'clock',accent=a.PURPLE,title_size=26,body_size=21,step=30)
 a.card(610,1050,400,185,'Embedding model',[
  'OpenAI text-embedding-3-small',
  '512-dimensional vectors',
  'Invoke for new / changed notes',
  'D1 + D2 extraction replay'
 ],'cloud',accent=a.BLUE,tint='#edf5ff',title_size=26,body_size=21,step=30)
 a.card(1160,1050,460,185,'Ontology Manager',[
  'Entity types + relationship types',
  'Rules, constraints + schema version',
  'Both D1 and D2 use the ontology',
  'D2 may propose validated evolution'
 ],'layers',accent=a.PURPLE,tint='#f5efff',title_size=26,body_size=21,step=30)
 a.card(1780,1050,560,185,'Stage-specific memory baseline',[
  'D1: latest working L1 / L2 / L3',
  'D2: retained prior D2-only output',
  'Each stage has its own L0 delta cursor',
  'Chat and raw L0 ingestion continue'
 ],'database',title_size=26,body_size=21,step=30)

 # Dependencies feed the stage they actually constrain or enrich. The
 # embedding service generates vectors; semantic search only reads the index.
 for x,label,color in [(265,'Run learning',a.PURPLE),(810,'Invoke / vectors',a.BLUE),(1390,'Constrain graph',a.PURPLE)]:
  a.path([(x,1235),(x,1330)],color,both=x==810)
  a.text(x+18,1289,label,21,color,600,bounds=(x+15,x+240))
 a.card(60,1330,410,175,'LLM memory processing',[
  'Extract / consolidate evidence',
  'Normalize facts and preferences',
  'Retain cited source provenance',
  'Validate proposed memory changes'
 ],'star',accent=a.PURPLE,title_size=24,body_size=21,step=30)
 a.card(610,1330,400,175,'L1  •  notes + embeddings',[
  'Store note text + vector + model',
  'Keep source IDs and content hash',
  'Reuse valid unchanged vectors',
  'Enable semantic / KNN retrieval'
 ],'database',title_size=24,body_size=21,step=30)
 a.card(1160,1330,460,175,'L2  •  knowledge graph',[
  'Graph Engine validates and saves',
  'Entities + typed relationships',
  'Links cite supporting L1 notes',
  'NetworkX builds retrieval traversal'
 ],'graph',accent=a.PURPLE,title_size=26,body_size=21,step=30)
 a.card(1780,1330,560,175,'L3  •  curate, build context, publish',[
  'Curate grounded L3 from L1 + L2',
  'Context Builder → cited memory JSON',
  'Memory Writer → versions + watermarks',
  'Commit changed contexts + user manifest'
 ],'context',accent=a.GREEN,tint='#effbf4',title_size=25,body_size=21,step=30)
 for start,end,label in [(470,610,'Notes'),(1010,1160,'Evidence'),(1620,1780,'Curate')]:
  a.path([(start,1412),(end,1412)],a.PURPLE)
  a.text((start+end)/2,1387,label,21,a.PURPLE,600,'middle')
 a.text(60,1552,'Vectors support L1 semantic search; ontology governs L2 meaning and valid relationships. Neither replaces the other.',23,a.MUTED,bounds=(55,2340))
 a.text(60,1595,'Both stages publish through the Memory Service repository. Unchanged contexts retain older versions; the agent fetches the effective view when due.',22,a.MUTED,bounds=(55,2340))

 # Compact summaries preserve essential semantics without schema tables.
 a.text(36,1682,'MEMORY CONTRACT  •  ESSENTIALS',26,a.NAVY,700,bounds=(30,2350))
 a.card(30,1708,750,302,'Two directly accessed Redis caches',[
  'Short-term: user + conversation + context.',
  'Turns, ongoing work and agent checkpoints.',
  'Long-term: user + context + payload version.',
  'L1 / L2 / L3 JSON + effective user manifest.',
  'Different contexts can retain different versions.',
  'Checkpoints persist without a cache TTL.'
 ],'database',accent=a.RED,title_size=26,body_size=23,step=34)
 a.card(825,1708,750,302,'Watermarks  •  one per conversation',[
  'Key: user + context + payload version',
  '+ conversation_id; store turn + event position.',
  'S-A / C1@V1: turn 33, event 121.',
  'S-B / C1@V1: turn 8, event 94.',
  'Overlay relevant events beyond each watermark.',
  'Event positions also catch late tool results.'
 ],'context',accent=a.BLUE,title_size=26,body_size=23,step=34)
 a.card(1620,1708,750,302,'Refresh  •  no new version is OK',[
  'User-level next_check_at: normally +6 minutes.',
  'V4 not ready? Return safe V3 payloads again.',
  'not_modified=true; updated_contexts=[].',
  'Return a new checked_at and next_check_at.',
  'Fresh turns are still used; no minute polling.',
  'Consent / evidence validity can refresh earlier.'
 ],'clock',accent=a.PURPLE,title_size=26,body_size=23,step=34)
 a.text(36,2061,'DEPLOYMENT TARGET: on-premises Redis + GKE Memory Service + Bigtable. Active local authority remains SQLite. C1 / C2 / C3 and version values are illustrative.',20,a.MUTED,bounds=(30,2360))
 a.S.append('</svg>')
 target=a.OUT/(a.STEM+'.svg');target.write_text(''.join(a.S));return target


if __name__=='__main__':asyncio.run(a.render(build()))
