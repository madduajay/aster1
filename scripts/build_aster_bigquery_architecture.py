"""Vector architecture: BigQuery learning, Dataproc dreaming, Bigtable serving.

Preserve the established on-premises drawing. This authors documentation only;
it does not provision cloud resources or change the running memory service.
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
STEM='aster-system-bigquery-dataproc-6000x3520-v14'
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


def build():
    a.WIDTH=3000;a.HEIGHT=1760;a.STEM=STEM;a.S.clear()
    original=ET.parse(SOURCE).getroot()
    a.S.append(f'<svg xmlns="{SVG}" width="6000" height="3520" viewBox="0 0 3000 1760" font-family="Arial, Helvetica, sans-serif" text-rendering="geometricPrecision">')
    a.S.append('<title>Aster architecture — BigQuery, Dataproc and Bigtable</title>')
    a.S.append('<desc>Proposed target architecture. The main harness invokes Amex MCP memory tools. Writes use Pub/Sub and GKE to persist raw L0 in Bigtable. Reads use GKE to obtain published Bigtable snapshots and cache them in on-premises Redis. BigQuery is authoritative for L1, L2, L3, transaction and user-context tables, ontology and governance. Dataproc uses Spark connectors to read Bigtable registry and delta L0 and the appropriate BigQuery working or retained D2 memory, then invokes the LLM, embedding model and BigQuery Graph. Context Builder constructs user/context snapshots, archives history in BigQuery, and publishes serving payloads and manifests in Bigtable. D1 runs every five minutes for chat activity within thirty minutes with pending L0. Daily D2 selects users with chat activity or new transactions since their prior D2, first catches up D1 for each user, then consolidates using its retained D2 baseline and its own L0 delta. Per-user leases serialize D1 and D2; chat and ingestion continue. Watermarks remain keyed by user, context payload version, context and conversation. This drawing does not implement or deploy the migration.</desc>')
    a.S.append(ET.tostring(original.find(f'{{{SVG}}}defs'),encoding='unicode'))
    a.rect(0,0,3000,1760,'white','none',0,0)
    a.text(34,58,'Aster — End-to-End Agent, Memory & Learning Architecture',39,a.NAVY,700,bounds=(30,2600))
    a.text(36,96,'Amex MCP + Redis  •  GKE read / write service  •  Bigtable L0 + snapshots  •  BigQuery learned memory  •  Dataproc D1 / D2',19,a.MUTED,bounds=(30,2940))
    a.rect(2640,26,330,43,'#edf4ff','#bfd1e8',22)
    a.text(2805,53,'BIGQUERY + DATAPROC • TARGET',15,a.BLUE,700,'middle')
    for element in original:
        retained=left_element(element)
        if retained is not None:a.S.append(ET.tostring(retained,encoding='unicode'))

    # Shared column bottoms remain exactly aligned at y=1560.
    a.panel(1190,140,1780,1420,'GOOGLE CLOUD  •  MEMORY, KNOWLEDGE & LEARNING')

    # MCP transport lanes are separate, right-angled and do not cross.
    a.path([(1007,827.2102425876011),(1105,827.2102425876011),(1105,252),(1212,252)],a.PURPLE)
    a.text(1090,371,'WRITE',13,a.PURPLE,700,'end')
    a.text(1090,393,'Pub/Sub',13,a.PURPLE,400,'end')
    a.path([(1007,913.6199460916442),(1155,913.6199460916442),(1155,452),(1212,452)],a.BLUE,both=True)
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
        ('Enqueue raw L0','Amex memory_write → Pub/Sub'),
        ('Resolve stable contexts','Broad user topic + qualified entity'),
        ('Amex memory_read','Redis hit OR GKE → Bigtable snapshot'),
        ('Overlay uncovered events','Conversation-specific turn / event watermarks'),
        ('Plan, tools, response','Main / specialist agents → streamed answer'),
        ('Async evaluation','Technical + DeepEval + AgentEvals')]
    for i,(title,body) in enumerate(steps):
        x=251+i*451
        color=a.PURPLE if i==5 else a.BLUE
        a.S.append(f'<circle cx="{x}" cy="1686" r="15" fill="{color}"/>')
        a.text(x,1692,str(i+1),16,'white',700,'middle')
        a.text(x+25,1680,title,17,a.NAVY,700,bounds=(x+22,x+415))
        a.text(x+25,1705,body,13.5,a.MUTED,bounds=(x+22,x+415))
        if i<5:a.path([(x+418,1686),(x+438,1686)],a.BLUE)
    a.text(36,1751,'PROPOSED TARGET • BigQuery: learned memory / ledger / ontology / governance • Bigtable: L0 / registry / serving snapshots • Dataproc: D1 / D2 • Snapshot head and source watermarks advance only after successful publication.',13.3,a.MUTED,bounds=(30,2960))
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
            report={'png':str(png),'svg':str(svg),'dimensions':list(dimensions),'text_overflows':0,'external_raster_assets':0,
                'scope':'architecture documentation only','source_reference':str(SOURCE)}
            (a.OUT/(STEM+'-render.json')).write_text(json.dumps(report,indent=2))
            print(json.dumps(report))
        finally:await browser.close()


if __name__=='__main__':asyncio.run(render(build()))
