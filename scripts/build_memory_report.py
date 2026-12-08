from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Flowable, KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from xml.sax.saxutils import escape
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/pdf/Aster-Memory-Service-Open-Source-Implementation-Report.pdf'
OUT.parent.mkdir(parents=True,exist_ok=True)
navy=colors.HexColor('#102B50');blue=colors.HexColor('#1765C1');teal=colors.HexColor('#007F87');ink=colors.HexColor('#24364B');muted=colors.HexColor('#52677E');light=colors.HexColor('#EDF4FB')
styles=getSampleStyleSheet()
styles.add(ParagraphStyle(name='TitleA',fontName='Helvetica-Bold',fontSize=30,leading=35,textColor=navy,spaceAfter=16))
styles.add(ParagraphStyle(name='SubA',fontName='Helvetica',fontSize=13,leading=19,textColor=muted,spaceAfter=17))
styles.add(ParagraphStyle(name='H1A',fontName='Helvetica-Bold',fontSize=23,leading=28,textColor=navy,spaceAfter=14))
styles.add(ParagraphStyle(name='H2A',fontName='Helvetica-Bold',fontSize=14,leading=19,textColor=blue,spaceBefore=12,spaceAfter=7))
styles.add(ParagraphStyle(name='BodyA',fontName='Helvetica',fontSize=10,leading=14.5,textColor=ink,spaceAfter=9))
styles.add(ParagraphStyle(name='SmallA',fontName='Helvetica',fontSize=8.2,leading=11.5,textColor=muted,spaceAfter=6))
styles.add(ParagraphStyle(name='CellA',fontName='Helvetica',fontSize=9,leading=12.5,textColor=ink))
styles.add(ParagraphStyle(name='WhiteA',fontName='Helvetica-Bold',fontSize=9,leading=12,textColor=colors.white))
styles.add(ParagraphStyle(name='Eyebrow',fontName='Helvetica-Bold',fontSize=9,leading=13,textColor=teal,spaceAfter=12))
story=[]
def p(t,style='BodyA'):return Paragraph(t,styles[style])
def add(t,style='BodyA'):story.append(p(t,style))
def h(t):add(t,'H2A')
def table(headers,rows,widths):
 data=[[p(x,'WhiteA') for x in headers]]+[[p(x,'CellA') for x in row] for row in rows]
 t=Table(data,colWidths=widths,hAlign='LEFT',repeatRows=1)
 t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),navy),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),9),('RIGHTPADDING',(0,0),(-1,-1),9),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),9),('ROWBACKGROUNDS',(0,1),(-1,-1),[light,colors.white]),('LINEBELOW',(0,1),(-1,-1),.4,colors.HexColor('#DCE6F0'))]))
 story.append(t);story.append(Spacer(1,10))
def page(num,title):
 if story:story.append(PageBreak())
 add('ASTER / MEMORY & KNOWLEDGE SERVICE / '+num,'Eyebrow');add(title,'H1A')
def code(t):add(escape(t),'SmallA')
def footer(c,d):
 c.setStrokeColor(colors.HexColor('#DCE6F0'));c.line(42,39,A4[0]-42,39)
 c.setFont('Helvetica',8);c.setFillColor(muted);c.drawString(42,26,'Aster | Implementation and open-source provenance | 07 Dec 2026');c.drawRightString(A4[0]-42,26,str(d.page))
page('01','Open-source concepts.<br/>Aster implementation.')
add('A report on the seven components of the Memory & Knowledge Service','SubA')
add('<b>Code baseline:</b> commit 697ef87, branch codex/background-memory-carbone.<br/><b>Scope:</b> the deployed SQLite-backed service, D1/D2 learning, semantic retrieval and the new 10-minute context cache.')
h('The main finding')
add('Aster runs open-source libraries for vector search, graph traversal, schema validation, token counting, agents and orchestration. Mem0, Cognee, Graphiti, Hindsight and Letta supplied selected design ideas. Their complete memory engines are not installed or operated inside Aster, and the source audit records no copied framework implementations or prompts.')
table(['Adoption category','What it means in Aster'],[
('Direct library use','FAISS, NumPy, NetworkX, Pydantic, tiktoken, SQLite, FastAPI, DeepAgents, LangChain and Temporal execute in the current implementation.'),
('Concept adaptation','Aster-owned Python implements hybrid rank fusion, evidence-backed temporal graph behavior, ontology alignment, controlled memory updates and bounded context blocks.'),
('Hosted model dependency','OpenAI generates embeddings and powers selected LLM tasks. An open-source SDK does not make the hosted model open source.'),
('Optional future adapter','The Bigtable SDK supports explicit record/snapshot exchange. SQLite remains the live primary store; native Bigtable KNN is not deployed.')],[125,386])
h('How the seven components cooperate')
add('<b>Read:</b> authenticated request -&gt; TTL cache check -&gt; Memory Retrieval -&gt; Repository + Semantic Search + Graph Engine + Ontology Manager -&gt; Context Builder -&gt; agent. A matching cache hit skips retrieval and context construction.')
add('<b>Learn:</b> captured L0 -&gt; Memory Writer / D1 extracts L1 and embeds notes -&gt; D2 consolidates L1/L2, evolves the ontology when supported and refreshes L3 -&gt; Repository persists changes and invalidates stale cache entries.')
add('The service runs separately at https://aster.localhost:55474. The seven components are modules inside that service, not seven separately deployed services.','SmallA')
page('02','Seven-component adoption map')
table(['Component / layers','Direct technology','Adapted concept and code location'],[
('1. Memory Retrieval<br/>L3, L1, L2; historical L0 recall via a separate path','SQLite FTS5/BM25; Aster ranking; optional LangChain LLM selector','Hindsight-inspired hybrid fusion and evidence selection.<br/><b>retrieval.py; selection.py</b>'),
('2. Semantic Search<br/>L1 vectors','FAISS + NumPy; OpenAI embeddings','Exact cosine KNN over eligible vectors. No Mem0/Cognee vector store is installed.<br/><b>semantic.py; dreaming_agents.py</b>'),
('3. Graph Engine<br/>L2, grounded in L1','NetworkX MultiDiGraph','Graphiti-inspired typed identity, evidence links and temporal validity.<br/><b>graph.py; layered_memory.py</b>'),
('4. Ontology Manager<br/>Global schema governing L2','Pydantic; SQLite versioned schema','Cognee-inspired ontology alignment; Aster-owned validation and additive evolution.<br/><b>ontology.py; layered_memory.py</b>'),
('5. Memory Writer<br/>L0 -&gt; L1 -&gt; L2/L3','DeepAgents; LangChain; Pydantic; Temporal','Mem0-inspired update discipline; Graphiti/Cognee alignment; Hindsight-inspired reflection.<br/><b>writer.py; dreaming_agents.py</b>'),
('6. Memory & Graph Repository<br/>L0-L3 + ontology + metadata','Python sqlite3 / SQLite; optional Bigtable SDK','Aster-owned data-access boundary and migrations; not a port of a framework database.<br/><b>repository.py; storage.py</b>'),
('7. Context Builder<br/>L3 + selected L1/L2','tiktoken; deterministic Python','Letta-inspired bounded memory blocks; Hindsight-style evidence selection occurs upstream.<br/><b>context.py; selection.py</b>')],[130,145,236])
add('Code paths in this report are relative to personal_agent/knowledge/ unless another directory is shown. Concept labels describe design influence, not compatibility with an upstream API or a claim of feature parity.','SmallA')
page('03','Retrieve and search')
h('1 / Memory Retrieval')
add('<b>Concept source:</b> Hindsight hybrid retrieval and fusion [S4]. <b>Implementation:</b> MemoryRetrieval.snapshot(), compose() and aretrieve().')
add('The repository first restricts notes to the user, valid source visibility, consent, session scope and validity window. It reads an eligible L3 profile, ranks L1 candidates and uses L2 graph evidence. Lexical ordering comes from SQLite FTS5/BM25, with a term-overlap fallback.')
add('Aster combines rank positions, rather than mixing incompatible raw scores. The reciprocal-rank formula is <b>weight / (60 + rank + 1)</b>, using zero-based rank: lexical weight 1.0, semantic weight 1.0 and graph weight 0.7. Recency breaks ties; a query-free read also gets a recency ranking.')
add('The deterministic path takes up to eight notes. For complex requests or context pressure, an optional LLM selector sees a bounded candidate set of up to 32 notes and returns existing note/edge references. It cannot invent a new fact or write memory. Context Builder applies the final token budget.')
add('<b>Layer nuance:</b> ordinary context assembly uses L3/L1/L2. Historical session questions use the separate session_history.py recall path over original conversation records; they should not be described as ordinary semantic note retrieval.')
h('2 / Semantic Search')
add('<b>Direct libraries:</b> FAISS 1.16.1 and NumPy 2.5.5. <b>Implementation:</b> SemanticSearch.search() in semantic.py; note embedding generation in personal_agent/dreaming_agents.py.')
add('D1 embeds missing or changed eligible L1 notes in batches of up to 32. Aster calls OpenAI text-embedding-3-small with <b>512 dimensions</b>, checks the returned vectors, and stores them as float32 binary data alongside model and content-hash metadata in memory_l1_embeddings.')
add('On a retrieval miss, the query receives an embedding using the same model/dimensions. User, eligible note IDs, model, dimensions and content hashes constrain the candidate set. Vectors are normalized; FAISS IndexFlatIP computes exact inner-product search, equivalent to cosine similarity after normalization. NumPy is an explicit alternate backend.')
add('<b>What this is not:</b> a persistent global FAISS index, approximate ANN deployment or Bigtable native KNN. The bounded eligible index is rebuilt for the request. Query embedding failures fall back to lexical retrieval, not an equivalent semantic result.')
code('Evidence: retrieval.py; repository.py::lexical/notes/embeddings; semantic.py; config.py; dreaming_agents.py::embed')
page('04','Structure and govern knowledge')
h('3 / Graph Engine')
add('<b>Direct library:</b> NetworkX 3.7. <b>Concept source:</b> Graphiti typed, temporal, evidence-backed graph patterns [S2].')
add('L2 entities and relationships remain authoritative in SQLite. GraphEngine.build() constructs an in-memory NetworkX MultiDiGraph from eligible rows. Directed edges preserve relationship meaning, while a temporary undirected view supports bounded neighborhood discovery.')
add('Query-label matches supply seeds. Traversal considers up to eight seeds and neighborhoods within two hops; ordinary results return up to 12 relationships. The evidence-selector path can work with up to 32. Each returned edge must have supporting L1 notes, all inside the eligible evidence set, and satisfy its valid-from/valid-until bounds.')
add('Aster retains its own tenant/type/normalized-label identities, graph persistence and evidence validation. Graphiti itself is not installed; no Graphiti database or Graphiti runtime is serving Aster.')
h('4 / Ontology Manager')
add('<b>Direct library:</b> Pydantic 2.14.1. <b>Concept source:</b> Cognee ontology resolver and schema-aligned extraction patterns [S3].')
add('OntologySchema, EntityType and RelationshipType validate entity types, attribute data types, inheritance, relationship endpoints and cardinality. Aster rejects unsupported property types, unknown endpoints and invalid or cyclic parent hierarchies.')
add('OntologyManager.schema() loads the published version from SQLite and caches the validated definition in the process by version. L2 extraction and evolution use that shared vocabulary. The schema is global; each user\'s graph remains separately scoped.')
add('D2 may ask an LLM to propose supported additions to entity or relationship types. Aster validates the proposals, evidence and publication/version rules before persistence. This is an Aster-owned evolution path, not Cognee executing inside the service.')
add('<b>Important boundary:</b> schema lookup and validation are deterministic. The LLM proposes and reasons during learning; it is not called merely to read a cached ontology definition.')
code('Evidence: graph.py::build/traverse; repository.py::graph_rows; ontology.py::OntologySchema/schema/evolve; layered_memory.py')
page('05','Learn and persist')
h('5 / Memory Writer')
add('<b>Direct libraries:</b> DeepAgents 0.7.32, LangChain OpenAI 1.7.3, Pydantic 2.14.1 and Temporal SDK 1.36.1. <b>Concept sources:</b> Mem0 update/dedup discipline [S1], Graphiti temporal evidence [S2], Cognee schema alignment [S3] and Hindsight reflection [S4].')
add('The writer reuses Aster\'s existing L0-L3 pipeline. L0 captures original experiences. Immediate declared-fact handling can update selected durable facts; general extraction is handled by background learning. Proposals must retain source evidence, respect visibility/consent and pass Aster\'s grounding checks.')
add('<b>D1 - light dreaming:</b> extracts and normalizes L1 notes from L0, audits compound-source coverage, generates missing/changed embeddings and performs supported incremental graph work. New service-managed settings default to 15 minutes of idle time; existing saved settings are retained.')
add('<b>D2 - deep dreaming:</b> consolidates across sessions, resolves supported conflicts/relationships, considers ontology additions and synthesizes grounded L3 context. Current saved settings schedule daily D2 at 2:00 AM America/Phoenix; eligibility and active-user checks can defer execution.')
add('Mem0\'s entire add/update/delete LLM loop was not imported. Aster keeps exact-source extraction, normalized deduplication, source-recency replacement, transactional deletion and its existing consent boundaries.')
h('6 / Memory & Graph Repository')
add('<b>Direct technology:</b> Python sqlite3 and SQLite, including FTS5. <b>Optional library:</b> google-cloud-bigtable 2.51.1 for explicit exchange/migration tooling.')
add('SQLiteRepository is the service\'s data-access boundary. It checks ownership and exposes notes, lexical search, embeddings, graph rows and L3 profiles. StorageDesign manages the current normalized access paths, domain summaries, ontology records and dreaming registry/indexes while preserving the existing data.')
add('This component is chiefly Aster engineering: transactions, migration compatibility, evidence ownership, consent filtering and source-validity checks. It does not reuse a Mem0, Cognee or Graphiti storage engine.')
add('BigtableRepository supports explicit tenant-safe record/snapshot exchange. It is not the active primary backend, does not create cloud resources automatically and does not provide a completed production Bigtable cutover.')
code('Evidence: writer.py; dreaming_agents.py; memory_temporal.py; repository.py; storage.py; storage_schema.sql; db.py')
page('06','Build context and reuse it safely')
h('7 / Context Builder')
add('<b>Direct library:</b> tiktoken 0.14.0. <b>Concept source:</b> Letta memory blocks and bounded context management [S5].')
add('ContextBuilder.build() deterministically assembles the L3 profile first, then selected L1 notes, then L2 relationships supported by the selected notes. It deduplicates notes and adds whole records only while they fit. The default budget is <b>4,000 tokens</b>; supported request budgets range from 128 to 16,000.')
add('Its output is a structured context object containing profile text, note records, relationship records, dependency note IDs, ontology version, token count and optional selection metadata. It preserves source text; it does not use an LLM to rewrite everything into a new English summary.')
add('Token counting uses a locally cached cl100k_base tokenizer. If the vocabulary is unavailable at an offline cold start, Aster uses a conservative UTF-8 byte bound rather than downloading it during a request. Letta\'s block manager or agent server is not installed.')
h('The 10-minute context cache - Aster-owned extension')
add('engine.py wraps retrieval with ContextCache in cache.py. One memory_context_cache table stores context/facts/profile blocks scoped by user, session, agent, request and retrieval policy. Fixed expiry is at most 600 seconds and can be earlier when source validity changes. Cache hits do not extend expiry.')
add('Relevant facts, graph, profile, ontology, consent or visibility changes invalidate cached data transactionally. Generation checks prevent an older in-flight build from publishing after a memory change. Expired entries are rejected on reads and cleaned at startup and every 30 seconds.')
table(['Where models are used','Purpose'],[
('D1 / D2 learning','Extraction, grounding, coverage review, consolidation, ontology proposals and L3 synthesis.'),
('Embedding calls','Generate L1 vectors during D1 and query vectors on semantic retrieval misses. Hosted OpenAI model; not an open-source embedding model.'),
('Optional evidence selection','Choose existing references for complex requests/context pressure before deterministic assembly. No new memory write.'),
('Ordinary context/cache/graph/schema reads','Deterministic Python, SQLite and libraries; no generative LLM required.')],[155,356])
code('Evidence: context.py; selection.py; cache.py; engine.py; app.py; docs/memory-service/short-term-storage.md')
page('07','Provenance, evidence and limits')
add('These upstream references identify the audited design sources. The local upstream-manifest.json records exact commits, file paths, hashes and repository-level license observations. Attribution is to a concept; it is not a claim that each project\'s full engine was ported.')
manifest=json.loads((ROOT/'docs/memory-service/upstream-manifest.json').read_text())
refs=[('S1','mem0','mem0/memory/main.py','Update, extraction and conflict-handling design'),('S2','graphiti','graphiti_core/prompts/extract_edges.py','Typed and temporal edge extraction'),('S3','cognee','cognee/modules/ontology/base_ontology_resolver.py','Ontology alignment and resolver contract'),('S4','hindsight','hindsight-api-slim/hindsight_api/engine/search/fusion.py','Hybrid rank fusion; reflection reviewed separately'),('S5','letta','letta/schemas/block.py','Bounded memory block schema')]
for tag,proj,path,concept in refs:
 r=next(r for r in manifest if r['project']==proj and r['path']==path)
 url=f"https://github.com/{r['repository']}/blob/{r['commit']}/{r['path']}"
 add(f'<b>[{tag}] {proj.title()}</b> - {concept}.<br/>Audited commit {r["commit"][:12]}; recorded license: {r["license"]}.<br/><link href="{url}" color="#1765C1">Pinned upstream source</link>','SmallA')
h('Direct-library primary references')
add('<link href="https://github.com/facebookresearch/faiss" color="#1765C1">FAISS</link> | <link href="https://numpy.org/doc/" color="#1765C1">NumPy</link> | <link href="https://networkx.org/documentation/stable/" color="#1765C1">NetworkX</link> | <link href="https://docs.pydantic.dev/" color="#1765C1">Pydantic</link> | <link href="https://github.com/openai/tiktoken" color="#1765C1">tiktoken</link> | <link href="https://www.sqlite.org/fts5.html" color="#1765C1">SQLite FTS5</link> | <link href="https://github.com/langchain-ai/deepagents" color="#1765C1">DeepAgents</link> | <link href="https://github.com/temporalio/sdk-python" color="#1765C1">Temporal Python SDK</link>','SmallA')
h('Implementation evidence and verification')
add('Reviewed source: the seven component modules, engine.py, app.py, cache.py, personal_agent/dreaming_agents.py, layered_memory.py, config.py and pyproject.toml. Repository notes: source-audit.md, upstream-manifest.json, README.md and short-term-storage.md under docs/memory-service/.','SmallA')
add('Recorded baseline verification: <b>1,178 passed; 47 skipped</b>. The cache migration was rehearsed on a database copy; checked core records were preserved, integrity/foreign-key checks passed, and authenticated live retrieval demonstrated a fixed 600-second cache hit. These are engineering checks, not a published answer-quality benchmark.','SmallA')
h('Limits of the current adoption')
add('No feature-parity claim for Mem0, Cognee, Graphiti, Hindsight or Letta. No native Bigtable KNN, distributed graph database or 100-million-user capacity validation. FAISS uses bounded exact search rebuilt per request; scale, latency, cloud IAM and production cutover need separate measurement and deployment work.','SmallA')
add('Prepared 07 December 2026 from repository baseline 697ef87. Installed dependency versions above describe the inspected local environment, not guaranteed future versions. No private user conversations or runtime credentials are included.','SmallA')
doc=SimpleDocTemplate(str(OUT),pagesize=A4,rightMargin=42,leftMargin=42,topMargin=46,bottomMargin=53,title='Aster Memory Service - Open-Source Concepts and Implementation',author='Aster Engineering',subject='Seven-component implementation, library adoption and source provenance')
doc.build(story,onFirstPage=footer,onLaterPages=footer)
print(OUT)
