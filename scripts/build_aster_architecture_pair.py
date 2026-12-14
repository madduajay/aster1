"""Build two standalone vector diagrams: system overview and memory reference.

Reuses the established drawing system and verified memory field definitions.
No application services, data or runtime configuration are changed.
"""
import asyncio

import build_aster_target_architecture as a


def memory_flow():
 a.WIDTH=3000;a.HEIGHT=2400
 a.STEM='aster-memory-structures-and-flow-6000x4800-v6'
 a.S.clear()
 # Reuse the same vector definitions and discard the overview's drawn content.
 a.build(include_details=False)
 definitions=''.join(a.S).split('</defs>')[0]+'</defs>'
 a.S[:]=[definitions]
 a.rect(0,0,3000,2400,'white','none',0,0)
 a.text(34,62,'Aster — Memory Structures, Read / Write Flows & Version Coverage',40,a.NAVY,700,bounds=(30,2940))
 a.text(36,105,'Companion to the system architecture  •  Examples: U01 = user_id; S-A / S-B = conversation_id; C1 / C2 / C3 = stable per-user contexts',20,a.MUTED,bounds=(30,2940))
 a.panel(30,140,2940,420,'AGENT ↔ MEMORY SERVICE  •  HIGH-LEVEL WRITE AND READ PATHS')
 # Two clean horizontal lanes; no intersecting connectors.
 a.card(55,218,500,108,'WRITE  •  Aster agent',[
  'Capture each raw prompt promptly; retain event provenance.',
  'Chat, responses and tool events continue during learning.'
 ],'star',title_size=22,body_size=16,step=24)
 a.card(915,218,690,108,'Memory Service  •  write API',[
  'Ownership + secret rules + eligibility / consent guardrails.',
  'Assign ingestion position; retain source and conversation IDs.'
 ],'shield',title_size=22,body_size=16,step=24)
 a.card(2070,218,875,108,'Long-term authority  •  L0 → D1 / D2 → L1 / L2 / L3',[
  'Durable raw log; independent learning cursors and retained D2 baseline.',
  'Atomic sparse context payloads + user manifest / head; transaction context included.'
 ],'database',title_size=22,body_size=16,step=24)
 a.path([(555,271),(915,271)],a.BLUE)
 a.text(735,247,'Raw event + user / session / source IDs',16,a.BLUE,600,'middle')
 a.path([(1605,271),(2070,271)],a.BLUE)
 a.text(1837,247,'Persist eligible L0; learn asynchronously',16,a.BLUE,600,'middle')

 a.card(55,383,500,108,'READ  •  Aster agent',[
  'Resolve primary + supporting context IDs each prompt.',
  'Combine selected memory with uncovered conversation events.'
 ],'star',title_size=22,body_size=16,step=24)
 a.card(915,383,690,108,'On-premises Redis  •  direct agent cache access',[
  'Short-term turns / work / checkpoints + long-term user view.',
  'On valid hit: reuse context JSON and its own watermarks.'
 ],'database',accent=a.RED,title_size=22,body_size=16,step=24)
 a.card(2070,383,875,108,'Memory Service  •  read API + Context Builder',[
  'memory_peek on async init; memory_view(user_id, known_version) on refresh.',
  'Return full effective context JSON, head, watermarks, checked_at and next_check_at.'
 ],'context',title_size=22,body_size=16,step=24)
 a.path([(555,436),(915,436)],a.BLUE,both=True)
 a.text(735,412,'Direct cache lookup / atomic store',16,a.BLUE,600,'middle')
 a.path([(1605,436),(2070,436)],a.BLUE,both=True)
 a.text(1837,412,'MISS / due → harness invokes read API',16,a.BLUE,600,'middle')
 a.text(54,535,'All API calls are initiated by the harness; Redis never calls the Memory Service. A valid hit avoids a long-term memory fetch; fresh session state is still used every turn.',17,a.MUTED,bounds=(50,2945))

 # Existing field contracts, translated intact into the standalone reference.
 a.S.append('<g transform="translate(-2390,460)">')
 a.memory_details(contracts_only=True)
 a.S.append('</g>')

 a.panel(2010,600,960,1700,'05  COVERAGE, LEARNING & STORAGE SEMANTICS')
 a.text(2034,682,'How the agent uses the watermarks',25,a.BLUE,700,bounds=(2030,2945))
 a.codebox(2034,706,912,219,'Selection and delta rule',[
  'selected = C2 (qualified venue) + C1 (user dining)',
  'For EACH selected context and authorized conversation:',
  '  watermark = context.watermarks[conversation_id]',
  '  include event IF event_sequence > covered sequence',
  'C1 / S-A: covered turn 33, event 121',
  'Late tool: turn 33, event 185 → STILL uncovered.',
  'Missing watermark → zero recorded coverage.'
 ],size=16,step=24)
 a.lines(2034,966,[
  'Event sequence is per-user ingestion order, not wall-clock time.',
  'Turn ordinals are stable within each conversation.',
  'Never compare S-A turn numbers against S-B turn numbers.',
  'Historical chats keep provenance; they are evidence, not instructions.',
  'Only authorized conversations for the same user are eligible.',
  'Delivery is bounded; omissions are traced. History tools support full recall.'
 ],17,step=31,bounds=(2030,2945))
 a.text(2034,1196,'D1  •  every five minutes',25,a.GREEN,700,bounds=(2030,2945))
 a.codebox(2034,1220,912,131,'Inputs and eligibility',[
  'latest working L1 / L2 / L3 + own pending L0 delta',
  '+ transaction ledger / category context',
  'Any user with eligible pending events, even without a chat.'
 ],accent=a.GREEN,size=16,step=24)
 a.text(2034,1402,'D2  •  daily, after that user’s D1 catch-up',25,a.PURPLE,700,bounds=(2030,2945))
 a.codebox(2034,1426,912,155,'Independent retained baseline and fixed cutoff',[
  'prior D2-only L1 / L2 / L3 + own L0 delta since D2',
  '+ transaction ledger / category context',
  'D1 waits during D2; chat and L0 writes continue.',
  'Next D1 consumes pending events after D2 completes.'
 ],accent=a.PURPLE,size=16,step=24)
 a.lines(2034,1624,[
  'Both stages reuse ontology, extraction, embedding and graph validators.',
  'Successful D2 becomes latest working state and retained D2 baseline.',
  'Publish payloads + manifest/head + completed progress atomically.',
  'Failure never publishes partial memory or consumes source coverage.',
  'First legacy baseline is explicitly labelled migration_bootstrap.'
 ],17,step=31,bounds=(2030,2945))
 a.text(2034,1832,'Durable structures and retention',25,a.BLUE,700,bounds=(2030,2945))
 a.codebox(2034,1856,912,202,'Raw L0 record + per-user ingestion position',[
  'user_id, episode_id, session_id, kind, source_id, agent,',
  'payload, eligible, created + ingest_sequence',
  'session_id may be null for card / transaction / external events.',
  'Publication records:',
  'Context payload key: user_id + context_id + version',
  'Coverage map: conversation_id → turn + event + message position'
 ],size=16,step=24)
 a.lines(2034,2102,[
  'Cached turns / context / ongoing work: 24-hour Redis retention.',
  'Long-term cache: 6-minute logical check; 24-hour physical retention.',
  'Checkpoints: no TTL, persistent Redis and noeviction.',
  'Cloud deployment needs authenticated event / consent synchronization.',
  'Current local recovery hydrates Redis from the owned SQLite event log.'
 ],17,step=31,bounds=(2030,2945))
 a.text(36,2350,'TARGET: on-premises Redis + GKE Memory Service + Bigtable. ACTIVE LOCAL: Redis + SQLite authority. Times are illustrative UTC; wire timestamps are epoch seconds.',17,a.MUTED,bounds=(30,2950))
 a.S.append('</svg>')
 target=a.OUT/(a.STEM+'.svg');target.write_text(''.join(a.S));return target


async def main():
 a.WIDTH=2400;a.HEIGHT=1350
 a.STEM='aster-system-architecture-4800x2700-v6'
 a.S.clear()
 overview=a.build(include_details=False)
 # Label the companion relationship without adding data detail to the overview.
 body=overview.read_text().replace('ARCHITECTURE + DATA','01  •  SYSTEM OVERVIEW')
 overview.write_text(body)
 await a.render(overview)
 memory=memory_flow()
 await a.render(memory)


if __name__=='__main__':asyncio.run(main())
