// Native vector architecture: all typography, shapes and routes are authored at scale.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath} from 'node:url';
import {createRequire} from 'node:module';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const out=path.join(root,'output/architecture');fs.mkdirSync(out,{recursive:true});
const base='aster-eval-framework-couchbase-vector-4800x2700';
const C={navy:'#102B58',blue:'#0867D6',purple:'#713BD3',green:'#128A4B',ink:'#132B4F',muted:'#46607F',line:'#98B9DF',red:'#D92136'};
const parts=[];const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
parts.push(`<svg xmlns="http://www.w3.org/2000/svg" width="4800" height="2700" viewBox="0 0 1600 900"><title>Aster Evaluation Framework Architecture</title><desc>Native vector diagram of the thirteen Aster Eval components, live and offline paths, LLM judges, Couchbase target storage, reevaluation, Pytest and owner dashboard.</desc><defs>
<linearGradient id="navy" x2="1" y2="0"><stop stop-color="#164E88"/><stop offset="1" stop-color="#0C2351"/></linearGradient>
<linearGradient id="blue" x2="0" y2="1"><stop stop-color="#FAFCFF"/><stop offset="1" stop-color="#E5F1FF"/></linearGradient>
<linearGradient id="purple" x2="0" y2="1"><stop stop-color="#FCFAFF"/><stop offset="1" stop-color="#EDE2FF"/></linearGradient>
<linearGradient id="green" x2="0" y2="1"><stop stop-color="#F8FFF9"/><stop offset="1" stop-color="#E6F7E7"/></linearGradient>
<linearGradient id="pale" x2="0" y2="1"><stop stop-color="#FDFEFF"/><stop offset="1" stop-color="#F0F5FC"/></linearGradient>
<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="${C.navy}"/></marker>
<marker id="purpleArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="${C.purple}"/></marker>
<style>text{font-family:Arial,Helvetica,sans-serif;fill:${C.ink};font-kerning:normal} .heading{font-weight:700}.muted{fill:${C.muted}} .white{fill:white} .metric{font-family:Arial,Helvetica,sans-serif;font-weight:700} .route{fill:none;stroke-linejoin:round;stroke-linecap:round}</style></defs><rect width="1600" height="900" fill="white"/>`);
function rect(x,y,w,h,fill='url(#blue)',stroke=C.blue,r=10,sw=1.3){parts.push(`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"/>`);}
function text(x,y,s,size=14,weight=400,color=C.ink,extra=''){parts.push(`<text x="${x}" y="${y}" font-size="${size}" font-weight="${weight}" fill="${color}" style="fill:${color}" ${extra}>${esc(s)}</text>`);}
function line(x1,y1,x2,y2,color=C.navy,w=1.6){parts.push(`<path d="M${x1},${y1} L${x2},${y2}" fill="none" stroke="${color}" stroke-width="${w}"/>`);}
function route(points,{purple=false,arrow=true,width=1.9}={}){parts.push(`<path class="route" d="${points.map((p,i)=>(i?'L':'M')+p.join(',')).join(' ')}" stroke="${purple?C.purple:C.navy}" stroke-width="${width}" ${arrow?`marker-end="url(#${purple?'purpleArrow':'arrow'})"`:''}/>`);}
function pill(x,y,w,h,label,fill='url(#blue)',stroke=C.line,color=C.ink,size=12.5){rect(x,y,w,h,fill,stroke,h/2,1);text(x+w/2,y+h*.69,label,size,600,color,'text-anchor="middle"');}
function icon(name,x,y,size=32,color=C.blue){
 let d=''; const style=`fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"`;
 if(name==='spark')d='<path d="M16 1L20 12L31 16L20 20L16 31L12 20L1 16L12 12Z"/>';
 if(name==='layers')d='<path d="M2 10L16 3L30 10L16 17Z M2 16L16 23L30 16 M2 22L16 29L30 22"/>';
 if(name==='chat')d='<rect x="3" y="4" width="26" height="20" rx="4"/><path d="M9 24V30L16 24M9 11H23M9 17H20"/>';
 if(name==='file')d='<rect x="6" y="2" width="21" height="28" rx="3"/><path d="M11 9H22M11 15H22M11 21H19"/>';
 if(name==='database')d='<ellipse cx="16" cy="6" rx="12" ry="4"/><path d="M4 6V26C4 31 28 31 28 26V6 M4 13C4 18 28 18 28 13 M4 20C4 25 28 25 28 20"/>';
 if(name==='queue')d='<rect x="4" y="2" width="24" height="8" rx="2"/><rect x="4" y="12" width="24" height="8" rx="2"/><rect x="4" y="22" width="24" height="8" rx="2"/><path d="M9 6H10M9 16H10M9 26H10M17 6H23M17 16H23M17 26H23"/>';
 if(name==='flask')d='<path d="M11 3H21M13 3V13L4 27Q3 30 7 30H25Q29 30 28 27L19 13V3M9 21H23"/>';
 if(name==='graph')d='<circle cx="16" cy="5" r="3"/><circle cx="5" cy="26" r="3"/><circle cx="27" cy="26" r="3"/><path d="M14.5 8L6.5 23M17.5 8L25.5 23M8 26H24"/>';
 if(name==='brain')d='<path d="M15 6C11 0 6 3 7 8C1 7 0 15 4 18C1 24 7 30 12 27C14 32 18 29 17 25V8C18 1 23 2 24 7C30 6 32 13 28 17C33 23 28 29 23 27C20 33 17 29 17 25M8 8L10 15L6 19M25 9L22 15L26 21M11 24L12 18"/>';
 if(name==='users')d='<circle cx="16" cy="7" r="4"/><circle cx="5" cy="10" r="3"/><circle cx="27" cy="10" r="3"/><path d="M8 28V23C8 14 24 14 24 23V28M1 25V21C1 16 5 15 8 17M31 25V21C31 16 27 15 24 17"/>';
 if(name==='calendar')d='<rect x="3" y="6" width="26" height="24" rx="3"/><path d="M3 13H29M10 2V10M22 2V10M9 19H13M19 19H23M9 24H13M19 24H23"/>';
 if(name==='tools')d='<path d="M23 3C16 1 12 7 16 13L3 26L7 30L20 17C26 20 32 15 30 8L25 13L20 8Z M4 3L10 9L7 12L1 6Z M19 21L27 29L30 26L22 18"/>';
 if(name==='gear')d='<path d="M13 2H19L20 7L24 9L29 7L32 13L28 17L27 22L30 26L25 31L20 28L15 29L12 32L6 29L7 24L4 20L0 18L2 11L7 10L10 7Z" transform="translate(1 0) scale(.94)"/><circle cx="16" cy="17" r="6"/>';
 if(name==='chart')d='<path d="M3 28H30"/><rect x="5" y="18" width="4" height="7" fill="'+color+'"/><rect x="14" y="11" width="4" height="14" fill="'+color+'"/><rect x="23" y="3" width="4" height="22" fill="'+color+'"/>';
 if(name==='robot')d='<rect x="3" y="9" width="26" height="20" rx="8"/><path d="M16 3V9M0 16V22M32 16V22M11 24H21"/><circle cx="16" cy="2" r="1"/><circle cx="10" cy="17" r="2" fill="'+color+'"/><circle cx="22" cy="17" r="2" fill="'+color+'"/>';
 parts.push(`<g transform="translate(${x},${y}) scale(${size/32})" ${style}>${d}</g>`);
}
function bound(x,y,w,h,name){parts.push(`<g data-component="${esc(name)}" data-bounds="${x},${y},${w},${h}">`);}
const end=()=>parts.push('</g>');
// Header.
icon('spark',22,18,40,C.purple);text(74,49,'Aster — Evaluation Framework Architecture',35,700,C.navy);
text(75,76,'Asynchronous live observation • Controlled offline testing • Saved-execution reevaluation',16.5,400,C.muted);
text(1577,39,'Pytest • DeepEval • AgentEvals • OpenTelemetry',14,500,C.navy,'text-anchor="end"');
// Runtime.
bound(20,100,1110,118,'C1');rect(20,100,1110,118,'url(#blue)',C.blue,13);rect(20,100,1110,34,'url(#navy)',C.navy,11);icon('spark',35,106,23,'white');
text(69,123,'C1  Existing Aster Runtime',20,700,'white');text(1109,122,'Main DeepAgent harness',15,400,'white','text-anchor="end"');
icon('robot',44,149,45,C.blue);
const tiles=[{x:125,w:211,ic:'layers',s:['Memory &','Context Builder']},{x:347,w:203,ic:'tools',s:['Tools • MCP','Browser']},{x:561,w:180,ic:'users',s:['Subagents']},{x:752,w:168,ic:'calendar',s:['D1 / D2 jobs']},{x:957,w:158,ic:'chat',s:['Response','delivered to user'],green:true}];
for(const a of tiles){rect(a.x,145,a.w,46,a.green?'url(#green)':'white',a.green?C.green:C.line,9,1);icon(a.ic,a.x+10,155,25,a.green?C.green:C.blue);if(a.s.length===1)text(a.x+45,173,a.s[0],14.8,700);else{text(a.x+45,163,a.s[0],14,700);text(a.x+45,180,a.s[1],14,700);}}
route([[924,168],[951,168]],{width:1.5});text(575,208,'Evaluation runs after completion; the response does not wait for judging.',13.5,400,C.ink,'text-anchor="middle" font-style="italic"');end();
// Live input path.
bound(20,242,370,76,'C2');rect(20,242,370,76);icon('file',40,261,35,C.purple);text(87,264,'C2  Evidence Capture & Redaction',16.2,700);text(87,286,'Request • response • context',13.4);text(87,305,'Tool arguments • outcomes • scoped IDs',13.0);end();
bound(420,242,710,76,'C3');rect(420,242,710,76);icon('database',438,260,34,C.purple);text(484,264,'C3  Async Observer & Queue',17,700);text(484,286,'Separate worker process',13.5);text(484,305,'Reads completed runs; no harness replay',13.4);line(884,253,884,307,C.line,1);icon('queue',900,262,30,C.purple);text(944,267,'Persistent queue',13.2,600);text(944,285,'Sequential evaluator',12.6);text(944,303,'dispatch',12.6);end();
route([[215,218],[215,242]]);route([[390,280],[420,280]]);
// Offline path.
bound(20,342,280,88,'C4');rect(20,342,280,88);icon('layers',40,365,35,C.purple);text(86,365,'C4  Scenarios & Fixtures',16,700);text(86,389,'JSON / YAML • Pydantic',13.2);text(86,411,'Seed memory • expectations',12.8);end();
bound(325,342,570,88,'C5');rect(325,342,570,88);icon('flask',341,362,35,C.purple);text(389,365,'C5  Offline Runner & Adapter',17,700);text(389,386,'Executes the existing harness in an isolated test runtime',12.7);text(389,405,'Scripted / opt-in live model • repeatable regressions',12.8);pill(461,412,270,14,'Optional code-change watcher','#E7F1FE',C.line,C.muted,10.5);end();
bound(920,342,210,88,'C10');rect(920,342,210,88);icon('graph',933,368,28,C.purple);text(973,364,'C10  OpenTelemetry',14,700);text(973,387,'Local offline spans',12.5);text(973,406,'Model • tool • context',11.5);text(973,422,'• memory',11.5);end();
route([[300,387],[325,387]]);route([[610,430],[610,450]]);
// Shared dispatcher and separate observer entry.
rect(20,450,1110,34,'url(#navy)',C.navy,10);icon('layers',246,455,25,'white');text(282,474,'Shared Evaluation Registry • Normalized RunRecord',19,700,'white');
route([[1130,280],[1140,280],[1140,467],[1130,467]],{width:1.8});
route([[580,484],[580,496]],{arrow:false});line(185,496,755,496,C.navy,1.9);route([[185,496],[185,510]]);route([[755,496],[755,510]]);
// Technical evaluator and grouped independent LLM judges.
bound(20,510,330,125,'C6');rect(20,510,330,125);icon('gear',39,520,23,C.blue);text(78,535,'C6  Technical Evaluators',17,700);text(40,557,'No LLM • deterministic Python checks',12.6);text(40,576,'Run / tool outcomes • context budgets',12.5);text(40,595,'Retrieval consistency • isolation',12.6);text(40,614,'AgentEvals trajectory matching',12.6);end();
rect(380,510,750,125,'url(#purple)',C.purple,11,1.5);text(399,531,'LLM JUDGES  /  Independent scores from shared evidence',13,600,C.purple);
bound(393,544,346,81,'C7');rect(393,544,346,81,'#FCFAFF','#C9B3EA',8,1);icon('brain',406,550,21,C.purple);text(444,564,'C7  DeepEval • GEval',16.1,700);text(410,586,'Response relevance • memory-context relevance',12.4);text(410,607,'Custom criteria → generated steps → score',12.2);end();
bound(753,544,364,81,'C8');rect(753,544,364,81,'#FCFAFF','#C9B3EA',8,1);icon('brain',765,550,21,C.purple);text(803,564,'C8  AgentEvals • LLM Judges',16,700);text(770,586,'Accuracy • Efficiency • Clarification • Recovery',12.25);text(770,607,'Separate custom prompt per metric',12.5);end();
// Streamlined result bus: one output from each evaluator group; no return paths below judges.
route([[185,635],[185,650]],{arrow:false});route([[755,635],[755,650]],{arrow:false});line(185,650,755,650,C.navy,1.9);route([[470,650],[470,662]]);
// Target storage and report artifacts.
bound(20,662,1110,82,'C12');rect(20,662,1110,82,'url(#green)',C.green,11,1.3);icon('database',39,672,28,C.green);text(79,686,'C12  Evaluation Storage & Reports',18.5,700);pill(844,670,269,21,'Target storage: Couchbase','#FFF1F1','#EEC0C5',C.red,12.3);
rect(40,697,286,30,'white','#99C6AF',7,1);icon('database',51,702,21,C.red);text(86,717,'Evidence • Couchbase',14,600);
rect(340,697,284,30,'white','#99C6AF',7,1);icon('database',351,702,21,C.red);text(386,717,'Queue • Couchbase',14,600);
rect(638,697,474,30,'white','#99C6AF',7,1);icon('file',650,701,23,C.blue);text(686,717,'JSON • Markdown • JUnit XML',14,600);
text(575,739,'Captured evidence • scores • reasons • prompts • versions • provenance',11.6,400,C.ink,'text-anchor="middle"');end();
// Right sidebar: judge model and actual metric definitions.
bound(1155,100,425,105,'judge');rect(1155,100,425,105,'url(#purple)',C.purple,11);icon('brain',1171,121,34,C.purple);text(1220,125,'LLM-as-Judge',19,700);text(1220,148,'OpenAI gpt-5.4-mini',16,700,C.purple);text(1173,175,'Shared provider for DeepEval and AgentEvals',13);text(1173,195,'Scores 0–1 • threshold 0.5 • advisory',13,500);
end();
bound(1155,222,425,98,'deep-metrics');rect(1155,222,425,98,'url(#pale)',C.line,10);text(1172,243,'DeepEval — Answer & Memory',17,700);line(1167,251,1568,251,C.line,1);line(1316,251,1316,298,C.line,1);line(1167,275,1568,275,C.line,.7);text(1170,268,'relevance',13,700);text(1325,268,'Does the answer address the request?',11.9);text(1170,291,'context_relevance',12.5,700);text(1325,291,'Is memory useful and focused?',11.9);text(1170,313,'Optional: product_quality with an explicit reference',11.4,400,C.muted,'font-style="italic"');end();
bound(1155,336,425,130,'agent-metrics');rect(1155,336,425,130,'url(#pale)',C.line,10);text(1172,357,'AgentEvals — Execution Trajectory',17,700);line(1167,365,1568,365,C.line,1);line(1281,365,1281,456,C.line,1);for(const y of [387,410,433])line(1167,y,1568,y,C.line,.7);
const mr=[['accuracy','Appropriate actions and grounded claims'],['efficiency','Purposeful calls and bounded retries'],['clarification','Ask for essential missing information'],['recovery','Adapt to failures; retain partial success']];mr.forEach((r,i)=>{text(1170,381+i*23,r[0],12.8,700);text(1291,381+i*23,r[1],11.8);});end();
// Reevaluation enters the shared judge group at its header. No backwards/crossing wires.
bound(1155,487,425,91,'C11');rect(1155,487,425,91,'url(#purple)',C.purple,10);icon('file',1170,493,22,C.purple);text(1210,509,'C11  Saved-Execution Reevaluation',16,700);text(1172,532,'Saved report → refresh C7 + C8',12.7);text(1172,551,'Retain every original technical check',12.7);text(1172,570,'Validate evidence • no harness or tool replay',12.4);end();route([[1155,523],[1130,523]],{purple:true,width:2});
bound(1155,592,425,71,'C9');rect(1155,592,425,71);icon('flask',1170,599,22,C.blue);text(1210,615,'C9  Pytest Regression Tests',16,700);text(1172,636,'pytest • pytest-asyncio • implementation contracts',12.2);text(1172,655,'Separate development lane; not per-prompt execution',12.0);end();
bound(1155,683,425,61,'C13');rect(1155,683,425,61,'url(#green)',C.green,10);icon('chart',1170,690,22,C.green);text(1210,705,'C13  Owner Evaluation Dashboard',15.7,700);text(1172,726,'User / run filters • evidence • scores • judge prompts',11.9);text(1172,739,'Context rankings • tool traces',11.5);text(1564,705,'/evals',10.5,600,C.green,'text-anchor="end"');end();route([[1130,709],[1155,709]]);
// Bottom full-width flow summaries.
rect(20,764,1560,108,'url(#navy)',C.navy,12,1);icon('spark',42,790,32,'white');text(87,809,'Key Evaluation',22,700,'white');text(87,837,'Flows',22,700,'white');
const flows=[['1  Live','Complete response','Capture evidence','Async checks + LLM judges','Report + dashboard'],['2  Offline','Scenarios / fixtures','Isolated existing harness','Selected checks + judges','Baseline comparison'],['3  Reevaluate','Saved evidence','Refresh LLM judges','Retain technical checks','New report']];
flows.forEach((r,i)=>{const y=774+i*31;const purple=i===2;pill(300,y,140,23,r[0],purple?'#E8DBFE':'#DDEEFE','#9BB9DE',C.ink,13);const xs=[465,665,865,1165],ws=[175,175,275,390];for(let j=0;j<4;j++){pill(xs[j],y,ws[j],23,r[j+1],j===3?'#E8F8E7':'#F8FBFF',j===3?'#88B99A':'#9BB9DE',C.ink,12.4);if(j===0)route([[445,y+11.5],[459,y+11.5]],{width:1.4});if(j<3)route([[xs[j]+ws[j]+6,y+11.5],[xs[j+1]-6,y+11.5]],{width:1.4});}});
text(800,891,'Coverage: D1/D2 job outcomes observed; semantic checks remain partial. OpenTelemetry is local; distributed tracing remains incomplete.',11.5,400,C.muted,'text-anchor="middle"');
parts.push('</svg>');
const svg=parts.join('\n');const file=path.join(out,base+'.svg');fs.writeFileSync(file,svg);
const manifest={source:'Native SVG vector typography, geometry, pictograms and connector routing',canvas:{width:4800,height:2700},viewBox:[0,0,1600,900],storage:'Couchbase target architecture',routing:'Reevaluation enters the common LLM-judge header from the right; measured results use one downward collection bus; routes do not cross.',files:[base+'.svg',base+'.png',base+'.pdf']};fs.writeFileSync(path.join(out,base+'-manifest.json'),JSON.stringify(manifest,null,2));
const require=createRequire(import.meta.url);
let sharp;
try { sharp=require(process.env.ASTER_SHARP_MODULE || 'sharp'); }
catch (error) {
 if (process.env.ASTER_SHARP_MODULE) throw error;
 sharp=require(path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp'));
}
await sharp(Buffer.from(svg)).png().toFile(path.join(out,base+'.png'));
const m=await sharp(path.join(out,base+'.png')).metadata();if(m.width!==4800||m.height!==2700)throw Error('Incorrect raster dimensions');
console.log(JSON.stringify({svg:file,png:path.join(out,base+'.png'),width:m.width,height:m.height,render:'direct from vector; no bitmap upscaling'}));
