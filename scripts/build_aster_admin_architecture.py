"""Add an on-premises administration plane while preserving column alignment."""
import asyncio
import xml.etree.ElementTree as ET

import build_aster_target_architecture as a
from build_aster_balanced_architecture import SVG,reflow

ANCHORS=((140,140),(188,188),(930,1010),(965,1260),(1013,1308),(1190,1560))


def build():
    a.WIDTH=2400;a.HEIGHT=1760
    a.STEM='aster-system-admin-memory-4800x3520-v13'
    a.S.clear()
    svg=a.build(include_details=False,mcp_memory=True,memory_snapshots=True)
    tree=ET.parse(svg);root=tree.getroot();removed=0
    for parent in root.iter():
        for e in list(parent):
            # The shared snapshot publisher already shows Writer / Repository.
            # Remove the redundant outer return line to leave a clean admin lane.
            old_path=e.tag==f'{{{SVG}}}path' and e.get('d') in {
                'M530,930 L530,965',
                'M1212,1320 L1200,1320 L1200,700 L1361,700 L1361,680'}
            old_label=e.tag==f'{{{SVG}}}text' and e.text in {'Async execution evidence','Publish via Memory Writer'}
            if old_path or old_label:
                parent.remove(e)
                if old_path:removed+=1
    assert removed==2,'Expected execution and redundant publication connectors'
    tree.write(svg,encoding='unicode');reflow(svg,ANCHORS)
    tree=ET.parse(svg);root=tree.getroot()
    a.S.clear()
    # Route asynchronous eval evidence outside the new admin section.
    a.path([(530,1010),(530,1024),(18,1024),(18,1242),(530,1242),(530,1260)],'#b56a11',dash=True)
    a.text(52,1238,'Execution evidence → async eval',12,'#9b5911',600,bounds=(48,500))
    # This is a separate administration connection, not an agent MCP tool.
    a.path([(1007,1151),(1212,1151)],a.BLUE,both=True)
    a.text(1109.5,1138,'Bigtable API',13,a.BLUE,600,'middle',bounds=(1015,1203))
    a.panel(30,1040,1000,184,'ADMINISTRATION  •  ONTOLOGY & GOVERNANCE')
    a.card(52,1107,400,88,'Admin Portal UI',[
        'Manage ontology and governance rules',
        'Review and publish versioned changes'
    ],'users',title_size=21,body_size=14,step=22)
    a.card(610,1107,397,88,'Ontology & Policy Admin Service',[
        'Authorize / validate changes; retain audit metadata',
        'Read / write versioned ontology and policy records'
    ],'shield',title_size=20,body_size=13.6,step=22)
    a.path([(452,1151),(610,1151)],a.BLUE,both=True)
    a.text(531,1133,'HTTPS',13,a.BLUE,600,'middle')
    a.text(52,1213,'Admin Service stores ontology + governance rules through the authenticated Bigtable API.',15,a.MUTED,bounds=(48,1008))
    root.append(ET.fromstring(f'<g xmlns="{SVG}">'+''.join(a.S)+'</g>'))
    tree.write(svg,encoding='unicode')
    return svg


if __name__=='__main__':asyncio.run(a.render(build()))
