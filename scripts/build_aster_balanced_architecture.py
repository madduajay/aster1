"""Reflow the left column to match the cloud column without stretching text."""
import asyncio
import re
import xml.etree.ElementTree as ET

import build_aster_target_architecture as architecture

SVG='http://www.w3.org/2000/svg'
ET.register_namespace('',SVG)
# Keep both section header bands at their native height. Spread the cards,
# rows and connectors through the larger execution and evaluation sections.
ANCHORS=((140,140),(188,188),(930,1208),(965,1254),(1013,1302),(1190,1560))


def position(y,anchors=ANCHORS):
    for (old0,new0),(old1,new1) in zip(anchors,anchors[1:]):
        if old0<=y<=old1:return new0+(y-old0)*(new1-new0)/(old1-old0)
    return y


def left(x,y):return 0<=x<=1030 and 140<=y<=1190


def reflow(svg,anchors=ANCHORS):
    tree=ET.parse(svg);root=tree.getroot()
    for element in root:
        tag=element.tag.rsplit('}',1)[-1]
        if tag=='rect':
            x=float(element.get('x',0));y=float(element.get('y',0))
            w=float(element.get('width',0));h=float(element.get('height',0))
            if left(x,y) and x+w<=1030 and y+h<=1190:
                element.set('y',str(position(y,anchors)));element.set('height',str(position(y+h,anchors)-position(y,anchors)))
        elif tag=='text':
            x=float(element.get('x',0));y=float(element.get('y',0))
            if left(x,y):element.set('y',str(position(y,anchors)))
        elif tag=='g' and 'scale(' in element.get('transform',''):
            # Icons retain their scale; only their anchor moves with the card.
            transform=element.get('transform')
            match=re.search(r'translate\(([-\d.]+),([-\d.]+)\)',transform)
            if match and left(float(match[1]),float(match[2])):
                element.set('transform',transform[:match.start()]+f'translate({match[1]},{position(float(match[2]),anchors)})'+transform[match.end():])
        elif tag=='path':
            commands=re.findall(r'([ML])([-\d.]+),([-\d.]+)',element.get('d',''))
            if not commands:continue
            points=[(float(x),float(y)) for _,x,y in commands]
            mapped=[position(y,anchors) if left(x,y) else y for x,y in points]
            # Preserve horizontal stubs out to the Pub/Sub / HTTPS gutters.
            for i in range(len(points)-1):
                (x0,y0),(x1,y1)=points[i:i+2]
                if y0!=y1:continue
                if left(x0,y0) and 1030<x1<1190:mapped[i+1]=position(y1,anchors)
                if left(x1,y1) and 1030<x0<1190:mapped[i]=position(y0,anchors)
            if any(y!=new for (_,y),new in zip(points,mapped)):
                element.set('d',' '.join(f'{command}{x},{y}' for (command,x,_),y in zip(commands,mapped)))
    panels={};eval_top=position(965,anchors)
    for e in root:
        if e.tag==f'{{{SVG}}}rect' and e.get('x') in {'30','1190'}:
            y=float(e.get('y'));height=float(e.get('height'))
            if (e.get('x'),y) in {('30',140),('30',eval_top),('1190',140)}:
                if height>100:panels[(e.get('x'),y)]=y+height
    assert panels[('30',eval_top)]==panels[('1190',140)]==1560,panels
    tree.write(svg,encoding='unicode')
    return svg


async def main():
    architecture.WIDTH=2400;architecture.HEIGHT=1760
    architecture.STEM='aster-system-memory-balanced-4800x3520-v11'
    architecture.S.clear()
    svg=architecture.build(include_details=False,mcp_memory=True,memory_snapshots=True)
    await architecture.render(reflow(svg))


if __name__=='__main__':asyncio.run(main())
