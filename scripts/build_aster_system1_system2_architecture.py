"""Current shared DeepAgent execution with the established cloud memory target.

Author vector documentation only; no application or cloud deployment changes.
"""
import asyncio
import copy
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import build_aster_target_architecture as a

SVG='http://www.w3.org/2000/svg'
ET.register_namespace('',SVG)
STEM='aster-system1-system2-shared-memory-6000x3520-v16'
SOURCE=a.OUT/'aster-system-admin-memory-4800x3520-v13.svg'


def left_element(element):
    """Keep the existing execution, admin and evaluation planes as vectors."""
    tag=element.tag.rsplit('}',1)[-1]
    if tag=='g':
        transform=element.get('transform','')
        if transform:
            match=re.search(r'translate\(([-\d.]+),([-\d.]+)\)',transform)
            if not match:return None
            x,y=map(float,match.groups())
            return copy.deepcopy(element) if 0<x<=1030 and 140<=y<=1560 else None
        group=ET.Element(element.tag,element.attrib)
        for child in element:
            retained=left_element(child)
            if retained is not None:group.append(retained)
        return group if len(group) else None
    if tag in {'rect','text'}:
        x=float(element.get('x',0));y=float(element.get('y',0))
        w=float(element.get('width',0))
        if not (0<=x<=1030 and x+w<=1030 and 140<=y<=1560):return None
    elif tag=='path':
        points=re.findall(r'[ML]([-\d.]+),([-\d.]+)',element.get('d',''))
        if not points or not all(0<=float(x)<=1030 and 140<=float(y)<=1560 for x,y in points):return None
    else:return None
    result=copy.deepcopy(element)
    if tag=='text' and result.text:
        result.text=result.text.replace('authenticated Bigtable API','authenticated BigQuery API')
    return result


def compact(x,y,w,h,title,body,accent,tint):
    a.rect(x,y,w,h,tint,'#a6bfdf',10)
    a.text(x+15,y+25,title,18,accent,700,bounds=(x+12,x+w-12))
    a.lines(x+15,y+49,body,13.6,step=19,bounds=(x+12,x+w-12))


def supporting_plane(element):
    """Retain the administration/evaluation planes below the new harness."""
    retained=left_element(element)
    if retained is None:return None
    tag=retained.tag.rsplit('}',1)[-1]
    if tag=='g':
        if retained.get('transform'):
            match=re.search(r'translate\(([-\d.]+),([-\d.]+)\)',retained.get('transform',''))
            return retained if match and float(match[2])>=1020 else None
        group=ET.Element(retained.tag,retained.attrib)
        for child in retained:
            kept=supporting_plane(child)
            if kept is not None:group.append(kept)
        return group if len(group) else None
    if tag in {'rect','text'}:return retained if float(retained.get('y',0))>=1020 else None
    if tag=='path':
        points=re.findall(r'[ML]([-\d.]+),([-\d.]+)',retained.get('d',''))
        return retained if points and all(float(y)>=1020 for _,y in points) else None
    return None


def execution_plane():
    a.panel(30,140,1000,870,'ON-PREMISES  •  ASTER EXECUTION')
    a.card(52,211,655,74,'Clients & API • every prompt enters DeepAgent',[
        'Web / mobile • session + run APIs • streamed answers • Memory / Eval UI'
    ],'users',title_size=20,body_size=14)
    a.path([(200,285),(200,302)],a.BLUE)

    # Both execution paths live inside ONE main DeepAgent boundary.
    a.rect(52,302,655,447,'white',a.BLUE,14,2)
    a.icon('star',70,317,a.BLUE,.75)
    a.text(106,337,'Main DeepAgent Harness',26,a.BLUE,700,bounds=(102,688))
    a.text(70,355,'Same Python process • Auto: System 1 + 2 • LLM-only: System 2',13,a.MUTED,bounds=(67,690))
    a.rect(70,371,294,207,'#eaf4ff','#76a9e8',10,1.2)
    a.text(85,400,'System 1 • fast path',21,a.BLUE,700,bounds=(81,351))
    a.lines(85,427,[
        'GLiNER / Laya action classification',
        'Shared parser → grounded tool inputs',
        'Uncertain fields → LLM fallback',
        'Simple reads: native tool execution',
        'Tool JSON → formatted answer',
        'Confident Auto path: no LLM call'
    ],14,step=24,bounds=(81,352))
    a.rect(390,371,299,207,'#f3ebff','#ae84df',10,1.2)
    a.text(405,400,'System 2 • reasoning',21,a.PURPLE,700,bounds=(401,677))
    a.lines(405,427,[
        'LLM planning + reasoning',
        'Complex / dependent requests',
        'Receives relevant shared memory',
        'Reuses completed tool results',
        'Native task delegation + skills',
        'Native structured final answer'
    ],14,step=24,bounds=(401,677))
    a.path([(217,578),(217,600),(539,600),(539,578)],a.PURPLE)
    a.rect(288,583,180,18,'white','none',3,0)
    a.text(378,596,'Complex / unresolved',13,a.PURPLE,600,'middle')

    a.rect(70,617,619,51,'#f4f8ff','#a6bfdf',8,1.2)
    a.text(85,639,'Shared native tool node • MCP calls',18,a.BLUE,700,bounds=(81,676))
    a.text(85,659,'System 1 formats tool records • System 2 reasons over tool results',13.4,a.MUTED,bounds=(81,676))
    a.path([(100,578),(100,617)],a.BLUE,both=True)
    a.path([(669,578),(669,617)],a.PURPLE,both=True)

    a.rect(70,692,619,42,'#eef8f2','#93c4a5',8,1.2)
    a.text(85,711,'Shared memory + conversation state',17,a.GREEN,700,bounds=(81,676))
    a.text(85,728,'Both paths use the same stores below and the same checkpoint thread',13.2,a.MUTED,bounds=(81,676))
    a.path([(380,668),(380,692)],a.BLUE,both=True)
    a.path([(380,734),(380,773)],a.BLUE,both=True)
    a.path([(155,773),(605,773)],a.BLUE,arrow=False)
    for x in (155,380,605):a.path([(x,773),(x,800)],a.BLUE,both=True)

    # Three logical shared stores; no separate System 1 database or journal.
    for x in (52,277,502):a.rect(x,800,205,180,'#fff6f7','#d85261',10,1.4)
    a.text(66,828,'Short-term memory',17,a.RED,700,bounds=(63,245))
    a.text(66,851,'Redis • shared turn history',12.7,a.MUTED,bounds=(63,245))
    a.lines(66,877,[
        'User + conversation ID',
        'Turns + stable context IDs',
        'Resolved parameters',
        'Tool calls + tool results',
        'Same history on handoff'
    ],13,step=21,bounds=(63,245))
    a.text(291,828,'Long-term memory',17,a.RED,700,bounds=(288,470))
    a.text(291,851,'Redis • user/context cache',12.7,a.MUTED,bounds=(288,470))
    a.lines(291,877,[
        'L1 + L2 + L3 JSON',
        'Versions + watermarks',
        'next_check_at + refresh',
        'Same cache for both paths',
        'Amex memory_read fills it'
    ],13,step=21,bounds=(288,470))
    a.text(516,828,'Conversation',17,a.RED,700,bounds=(513,695))
    a.text(516,850,'checkpointer',17,a.RED,700,bounds=(513,695))
    a.text(516,877,'One shared thread:',13,a.MUTED,bounds=(513,695))
    a.text(516,899,'user_id:session_id',14,a.NAVY,700,bounds=(513,695))
    a.lines(516,921,[
        'Native messages + state',
        'Tool results + resume',
        'Native LangGraph Redis saver'
    ],13,step=21,bounds=(513,695))

    # Specialist isolation is distinct from the shared main conversation thread.
    a.card(762,211,245,172,'Specialist subagents',[
        'Dining • Travel',
        'System 2 delegates when needed',
        'Scoped task + relevant memory',
        'Isolated native task • child thread',
        'Temporal for long-running tasks',
        'Structured results return to main'
    ],'users',title_size=17.2,body_size=12.5,step=19)
    a.path([(689,450),(720,450),(720,296),(762,296)],a.PURPLE,both=True)
    a.text(731,401,'REST',10.5,a.PURPLE,700)
    a.text(731,416,'HTTPS',10.5,a.PURPLE,700)
    a.card(762,432,245,105,'Other native capabilities',[
        'Web / browser / files / skills',
        'Model access: LLM + embeddings',
        'Approval + provenance checks'
    ],title_size=16.2,body_size=12.6,step=18)
    a.path([(689,626),(736,626),(736,486),(762,486)],a.BLUE,both=True)
    a.card(762,573,245,95,'MCP Gateway',[
        'Tool discovery • routing • access',
        'Used by both execution paths'
    ],'layers',title_size=19,body_size=12.8,step=22)
    a.path([(689,647),(762,647)],a.BLUE,both=True)
    a.card(762,685,245,74,'Dining / Travel MCP',[
        'Local tools • Resy target adapter'
    ],title_size=18,body_size=12.6)
    a.path([(884,668),(884,685)],a.BLUE,both=True)
    a.rect(762,781,245,199,'white','#78a2da',12,1.5)
    a.icon('layers',779,795,a.BLUE,.72)
    a.text(813,814,'Amex MCP Server',18.5,a.BLUE,700,bounds=(810,993))
    a.rect(777,831,215,43,'#f3eaff','#b78bdc',7,1)
    a.text(789,850,'memory_write',16,a.PURPLE,700,bounds=(786,983))
    a.text(789,866,'Validate → Pub/Sub event',12,a.NAVY,bounds=(786,983))
    a.rect(777,893,215,72,'#eaf4ff','#79a8dc',7,1)
    a.text(789,915,'memory_read',16,a.BLUE,700,bounds=(786,983))
    a.lines(789,937,['Cache hit OR HTTPS fetch','Cache JSON → return memory'],12.1,step=19,bounds=(786,983))
    a.path([(762,662),(750,662),(750,792),(762,792)],a.BLUE,both=True)
    # Cache-fill lane goes around the three store cards, never through them.
    a.path([(777,942),(730,942),(730,990),(380,990),(380,980)],a.BLUE)
    a.text(52,1001,'One main conversation • shared history, memory cache and checkpoints • relevant state follows each handoff.',12.7,a.MUTED,bounds=(48,1008))
    a.path([(530,1010),(530,1028),(18,1028),(18,1240),(530,1240),(530,1260)],'#b56a11',dash=True)


def build():
    a.WIDTH=3000;a.HEIGHT=1760;a.STEM=STEM;a.S.clear()
    original=ET.parse(SOURCE).getroot()
    a.S.append(f'<svg xmlns="{SVG}" width="6000" height="3520" viewBox="0 0 3000 1760" font-family="Arial, Helvetica, sans-serif" text-rendering="geometricPrecision">')
    a.S.append('<title>Aster — System 1 and System 2 inside one DeepAgent harness</title>')
    a.S.append('<desc>Every prompt enters the main DeepAgent graph. Its System 1 middleware uses local GLiNER or Laya action classification, grounded parsing and native tool execution. Confident simple Auto requests need no LLM. Uncertain fields retain LLM fallback; LLM-only mode bypasses System 1 execution and uses System 2. System 2 performs model reasoning and planning within the same harness. Both paths share short-term history, user/context Redis long-term cache and a single user_id:session_id conversation checkpoint. Handoffs retain completed tool results. Child specialists keep separate linked checkpoint threads. The existing BigQuery, Dataproc, Bigtable and MCP memory cloud plane remains a proposed deployment target, not a claim that migration has been deployed.</desc>')
    a.S.append(ET.tostring(original.find(f'{{{SVG}}}defs'),encoding='unicode'))
    a.rect(0,0,3000,1760,'white','none',0,0)
    a.text(34,58,'Aster — End-to-End Agent, Memory & Learning Architecture',39,a.NAVY,700,bounds=(30,2600))
    a.text(36,96,'System 1 + System 2 inside DeepAgent • shared memory + one conversation checkpoint • existing BigQuery / Dataproc cloud target',19,a.MUTED,bounds=(30,2940))
    a.rect(2640,26,330,43,'#edf4ff','#bfd1e8',22)
    a.text(2805,53,'SHARED DEEPAGENT • SYSTEM 1 + 2',15,a.BLUE,700,'middle')
    for element in original:
        retained=supporting_plane(element)
        if retained is not None:a.S.append(ET.tostring(retained,encoding='unicode'))
    execution_plane()

    # Shared column bottoms remain exactly aligned at y=1560.
    a.panel(1190,140,1780,1420,'GOOGLE CLOUD  •  MEMORY, KNOWLEDGE & LEARNING')

    # MCP transport lanes are separate, right-angled and do not cross.
    a.path([(992,852),(1105,852),(1105,252),(1212,252)],a.PURPLE)
    a.text(1090,371,'WRITE',13,a.PURPLE,700,'end')
    a.text(1090,393,'Pub/Sub',13,a.PURPLE,400,'end')
    a.path([(992,929),(1155,929),(1155,452),(1212,452)],a.BLUE,both=True)
    a.text(1166,650,'READ',13,a.BLUE,700)
    a.text(1166,672,'HTTPS',13,a.BLUE)

    a.card(1212,215,650,100,'GCP Pub/Sub • memory events',[
        'Prompts, card activity and other-agent events',
        'event_id • retries • duplicate-safe delivery'
    ],'cloud',tint='#f5efff',accent=a.PURPLE,title_size=23,body_size=15,step=23)
    a.card(1885,215,1063,100,'Read / write transport contract',[
        'Write acknowledgement = queued event; GKE persists eligible L0 asynchronously.',
        'Read = Amex tool checks Redis → HTTPS fetch when due → caches JSON → returns memory.'
    ],'context',title_size=23,body_size=15,step=23)
    a.path([(1537,315),(1537,348)],a.PURPLE)
    a.text(1554,338,'GKE subscriber',13,a.PURPLE,600)

    # Serving layer reads completed publications; batch construction lives below.
    a.rect(1212,348,1736,237,'#edf5ff',a.BLUE,16,2)
    a.icon('cloud',1234,368,a.BLUE,.9)
    a.text(1280,393,'Memory & Knowledge Service — GKE',29,a.NAVY,700,bounds=(1274,2925))
    a.text(1232,420,'HTTPS reads + Pub/Sub ingestion  •  resolve broad / qualified-entity contexts  •  enforce published ontology and governance versions',16,a.MUTED,bounds=(1228,2925))
    a.card(1232,439,404,126,'Snapshot read API',[
        'User manifest + requested contexts',
        'JSON + conversation watermarks',
        'Same head if next version is not ready'
    ],'context',title_size=20,body_size=14,step=22)
    a.card(1654,439,404,126,'L0 ingestion & policy',[
        'Validate ownership, consent and source',
        'Persist raw L0 + update active registry',
        'Transaction events update BQ ledger'
    ],'writer',title_size=20,body_size=14,step=22)
    a.card(2076,439,404,126,'Context & entity resolver',[
        'Stable per-user context identifiers',
        'General topics + qualified entities',
        'Return only authorized published rows'
    ],'shield',title_size=20,body_size=14,step=22)
    a.card(2498,439,430,126,'Live transaction API',[
        'Exact BigQuery ledger aggregation',
        'User + date range + category / merchant',
        'Current totals alongside cached memory'
    ],'database',tint='#effbf4',accent=a.GREEN,title_size=20,body_size=14,step=22)
    a.path([(2595,585),(2595,630)],a.BLUE,both=True)
    a.text(2614,614,'Persist L0 • read snapshots',13,a.BLUE,600)

    # Analytics authority is on the left so the admin API remains a straight line.
    a.rect(1212,630,1005,590,'#f4f8ff','#5a8bd3',15,1.7)
    a.icon('database',1233,650,a.BLUE,.85)
    a.text(1274,679,'BigQuery • learned memory & analytics',25,a.NAVY,700,bounds=(1270,2195))
    a.text(1232,704,'Authoritative versioned tables  •  user + context scope  •  source lineage and citations',15,a.MUTED,bounds=(1228,2197))
    a.card(1232,722,300,108,'L1 • Memory notes',[
        'Facts / preferences + evidence',
        'Embeddings + vector search',
        'User / context / version'
    ],tint='#e8f2ff',title_size=20,body_size=14,step=20)
    a.card(1550,722,300,108,'L2 • BigQuery Graph',[
        'Node / edge tables + provenance',
        'Native property graph + GQL',
        'Ontology-defined types / links'
    ],tint='#f1eaff',accent=a.PURPLE,title_size=19,body_size=13.9,step=20)
    a.card(1868,722,329,108,'L3 • Curated summaries',[
        'Grounded user / context summaries',
        'Supported by L1 and L2 citations',
        'Versioned working memory'
    ],tint='#e8f7ed',accent=a.GREEN,title_size=19,body_size=13.8,step=20)
    a.card(1232,850,474,102,'Transactions & aggregates',[
        'Authoritative ledger • category / date / merchant',
        'Transaction context is input to BOTH D1 and D2'
    ],'database',tint='#effbf4',accent=a.GREEN,title_size=20,body_size=14,step=22)
    a.card(1724,850,473,102,'User context tables',[
        'User topics + separate qualified-entity contexts',
        'Stable IDs, scope, provenance and version links'
    ],'users',title_size=20,body_size=14,step=22)
    a.card(1232,972,965,88,'Retained D2 baseline + memory snapshot history',[
        'Last successful D2 L1 / L2 / L3 + its L0 cutoff • immutable user / context / version snapshot history'
    ],'repo',tint='#f5efff',accent=a.PURPLE,title_size=21,body_size=14.4)
    a.card(1232,1080,474,118,'Ontology registry • Aster-managed',[
        'Versioned entity types, relationships and constraints',
        'Maps validated L1 evidence into the L2 graph',
        'Graph schema + registry are explicitly versioned'
    ],'layers',tint='#f1eaff',accent=a.PURPLE,title_size=18.6,body_size=14,step=22)
    a.card(1724,1080,473,118,'Governance policy',[
        'Ownership / consent • source eligibility • retention',
        'Applied to ingestion, learning and snapshot reads',
        'Published versions + administrative audit history'
    ],'shield',tint='#e8f7ed',accent=a.GREEN,title_size=21,body_size=13.7,step=22)
    a.path([(1007,1151),(1232,1151)],a.BLUE,both=True)
    a.text(1115,1138,'BigQuery API',13,a.BLUE,600,'middle',bounds=(1038,1205))

    # Operational storage is deliberately not another authoritative L1/L2/L3 copy.
    a.rect(2240,630,708,590,'#f3faf5','#46a676',15,1.7)
    a.icon('database',2261,650,a.GREEN,.85)
    a.text(2302,679,'Bigtable • operational memory',25,a.NAVY,700,bounds=(2298,2926))
    a.text(2260,704,'Raw events + activity registry + published serving snapshots',15,a.MUTED,bounds=(2256,2927))
    a.card(2260,722,668,100,'L0 • Raw memory',[
        'User prompts • tool outcomes • card / transaction / other-agent events',
        'Immutable event_id + user_id + conversation_id + ingest sequence'
    ],'context',tint='#f0f2f5',accent='#667586',title_size=22,body_size=14.2,step=22)
    a.card(2260,842,668,112,'Active-user registry & dreaming control',[
        'last_chat_activity_at • last_transaction_activity_at • pending L0',
        'Independent D1 cursor + D2 cursor • frozen job input cutoffs',
        'Per-user lease / fencing token • completion and retry state'
    ],'users',title_size=21,body_size=14.1,step=22)
    a.card(2260,974,668,224,'Memory snapshots • memory_snapshots',[
        'user_id + context_id + snapshot_version → Context Builder JSON',
        'Latest L1 + supported L2 + L3 • sparse changed-context rows',
        'Coverage: conversation_id → watermark_turn + event_sequence',
        'Manifest: C1@V1 • C2@V3 • C3@V2 • head_version: V3',
        'created_at • next_check_at • ontology / governance versions',
        'Publish the head only after its referenced payload rows are ready',
        'No new version: return same head + updated next_check_at'
    ],'context',tint='#e9f6ff',title_size=22,body_size=14.2,step=22)

    # One explicit data-access bus avoids criss-crossing separate store/job lines.
    a.path([(1700,1220),(1700,1252)],a.PURPLE,both=True)
    a.path([(2400,1220),(2400,1252)],a.PURPLE)
    a.path([(1700,1252),(2400,1252)],a.PURPLE,arrow=False)
    a.path([(2050,1252),(2050,1275)],a.PURPLE)
    for x in (1700,2050,2400):a.S.append(f'<circle cx="{x}" cy="1252" r="3" fill="{a.PURPLE}"/>')
    a.text(1232,1252,'Spark data access',14,a.PURPLE,600,bounds=(1228,1655))

    a.rect(1212,1275,1736,285,'#f7f1ff','#a979df',15,1.7)
    a.icon('clock',1233,1291,a.PURPLE,.83)
    a.text(1277,1314,'Dataproc • D1 / D2 dreaming & snapshot construction',27,a.NAVY,700,bounds=(1272,2924))
    a.text(1232,1337,'Spark connectors read Bigtable registry + delta L0 and BigQuery memory / transaction / policy tables; job outputs are staged and validated.',15,a.MUTED,bounds=(1228,2927))
    a.card(1232,1350,270,182,'Airflow DAGs • GCP',[
        'D1 cadence: every 5 minutes',
        'D2: daily, selected users',
        'Per user: D1 catch-up → D2',
        'D1 waits while D2 runs',
        'Chat + L0 writes continue',
        'Retries + fenced ownership'
    ],title_size=19,body_size=13.5,step=21)
    compact(1525,1350,540,85,'D1 • active chat ≤30 min + pending L0',[
        'Latest working L1 / L2 / L3 + D1 delta L0 + transaction context',
        'Incremental extraction, graph / summary updates → new versions'
    ],a.GREEN,'#effbdd')
    compact(1525,1447,540,85,'D2 • daily • chat activity OR new transactions',[
        'Eligible since prior D2; its retained baseline + own L0 delta + TX',
        'Publish working L1 / L2 / L3 and retain the next D2 baseline'
    ],a.PURPLE,'#f0e5ff')
    a.path([(1502,1392),(1525,1392)],a.PURPLE)
    a.path([(1502,1489),(1525,1489)],a.PURPLE)
    a.path([(2065,1392),(2088,1392)],a.PURPLE)
    a.path([(2065,1489),(2088,1489)],a.PURPLE)
    a.rect(2088,1350,420,182,'white','#a6bfdf')
    a.text(2103,1380,'Model & graph enrichment',21,a.BLUE,700,bounds=(2099,2495))
    for y,title,fill,color in [
        (1394,'LLM → extraction, grounding and L3 synthesis','#edf5ff',a.BLUE),
        (1435,'Embedding model → L1 vectors / vector search','#f2eaff',a.PURPLE),
        (1476,'BigQuery Graph + ontology → L2 nodes / edges','#eaf8ef',a.GREEN)]:
        a.rect(2101,y,394,31,fill,'none',6,0)
        a.text(2111,y+21,title,14.3,color,600,bounds=(2107,2487))
    a.text(2103,1522,'Apply published ontology + governance versions',13,a.MUTED,bounds=(2099,2495))
    a.path([(2508,1441),(2531,1441)],a.PURPLE)
    a.card(2531,1350,387,182,'Context Builder → publish',[
        'Latest L1 + supported L2 + L3 → JSON',
        'Version by user + qualified context',
        'Write snapshot history to BigQuery',
        'Write serving payloads to Bigtable',
        'Publish user manifest after rows succeed',
        'Advance committed L0 watermarks only'
    ],title_size=19,body_size=13.2,step=21)
    a.text(1232,1550,'D2 preflight catches up selected users even if offline; after user consolidation, publish de-identified agent-level L1 / L2 / L3.',14,a.PURPLE,600,bounds=(1228,2917))
    # Dedicated serving publication lane; it never crosses the store-input bus.
    a.path([(2918,1441),(2959,1441),(2959,1086),(2928,1086)],a.BLUE)
    a.text(2760,1249,'Publish serving snapshot',12.8,a.BLUE,600,bounds=(2500,2940))

    a.path([(2300,1560),(2300,1596),(530,1596),(530,1560)],'#b56a11',dash=True)
    a.text(1790,1618,'Dataproc / D1 / D2 evidence → asynchronous evaluation',15,'#9b5911',600,'middle')

    # Foreground flow remains distinct from the scheduled learning path.
    a.rect(30,1650,2940,80,'#f4f7fe','#b1c8e8',12)
    a.rect(30,1650,190,80,'url(#navyFill)','none',12,0)
    a.text(125,1679,'EVERY PROMPT',17,'white',700,'middle')
    a.text(125,1705,'Foreground flow',14,'#c8d9ed',400,'middle')
    steps=[
        ('Enter main DeepAgent','One conversation checkpoint thread'),
        ('System 1 • capture + classify','L0 write • local action / LLM fallback'),
        ('Shared memory read','Amex → cached / published memory'),
        ('Overlay uncovered events','Conversation-specific turn / event watermarks'),
        ('Tools or System 2 reasoning','Same main thread • reuse tool results'),
        ('Async evaluation','Technical + DeepEval + AgentEvals')]
    for i,(title,body) in enumerate(steps):
        x=251+i*451
        color=a.PURPLE if i==5 else a.BLUE
        a.S.append(f'<circle cx="{x}" cy="1686" r="15" fill="{color}"/>')
        a.text(x,1692,str(i+1),16,'white',700,'middle')
        a.text(x+25,1680,title,17,a.NAVY,700,bounds=(x+22,x+415))
        a.text(x+25,1705,body,13.5,a.MUTED,bounds=(x+22,x+415))
        if i<5:a.path([(x+418,1686),(x+438,1686)],a.BLUE)
    a.text(36,1751,'CURRENT HARNESS: System 1 + System 2 share one main conversation thread • CLOUD TARGET: BigQuery learned memory, Dataproc D1 / D2, Bigtable serving • Source watermarks advance after publication.',13.3,a.MUTED,bounds=(30,2960))
    a.S.append('</svg>')
    target=a.OUT/(STEM+'.svg');target.write_text(''.join(a.S))
    return target


async def render(svg):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        options={'headless':True}
        if not Path(p.chromium.executable_path).exists():
            options['executable_path']='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
        browser=await p.chromium.launch(**options)
        try:
            page=await browser.new_page(viewport={'width':a.WIDTH,'height':a.HEIGHT},device_scale_factor=2)
            await page.goto(svg.as_uri())
            await page.evaluate('''() => {const svg=document.documentElement;svg.style.width='3000px';svg.style.height='1760px';svg.style.display='block';}''')
            await page.evaluate('document.fonts.ready')
            overflow=await page.evaluate('''() => [...document.querySelectorAll('text[data-xmin]')].flatMap(e=>{const b=e.getBBox();return b.x<Number(e.dataset.xmin)-1||b.x+b.width>Number(e.dataset.xmax)+1?[{text:e.textContent,x:b.x,right:b.x+b.width,min:e.dataset.xmin,max:e.dataset.xmax}]:[]})''')
            if overflow:
                print(json.dumps({'text_overflow':overflow},indent=2))
                raise RuntimeError('Text overflow requires layout correction')
            png=a.OUT/(STEM+'.png');await page.screenshot(path=str(png),full_page=False)
            dimensions=struct.unpack('>II',png.read_bytes()[16:24]);assert dimensions==(6000,3520),dimensions
            detail=a.OUT/'aster-main-harness-system1-system2-2000x1740-v16.png'
            await page.screenshot(path=str(detail),clip={'x':30,'y':140,'width':1000,'height':870})
            assert struct.unpack('>II',detail.read_bytes()[16:24])==(2000,1740)
            report={'png':str(png),'svg':str(svg),'dimensions':list(dimensions),'text_overflows':0,'external_raster_assets':0,
                'scope':'architecture documentation only','source_reference':str(SOURCE),
                'cloud_layout_reference':str(a.OUT/'aster-system-bigquery-dataproc-6000x3520-v14.svg'),
                'detail_png':str(detail),'shared_main_thread':'user_id:session_id',
                'shared_stores':['short-term memory','long-term context cache','conversation checkpointer'],
                'cloud_memory_plane':'proposed target'}
            (a.OUT/(STEM+'-render.json')).write_text(json.dumps(report,indent=2))
            print(json.dumps(report))
        finally:await browser.close()


if __name__=='__main__':asyncio.run(render(build()))
