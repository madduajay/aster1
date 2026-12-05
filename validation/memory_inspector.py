"""Browser acceptance for Memory Explorer with isolated synthetic records."""
import asyncio
import hashlib
import json
import os
import secrets
import socket
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import uvicorn
from playwright.async_api import async_playwright

from personal_agent import config
from personal_agent.app import create_app
from personal_agent.db import Database
from personal_agent.layered_memory import MemoryStore
from personal_agent.memory_inspector import InspectorAuth
from personal_agent.service import Service


async def main():
    runtime,origin=config.RUNTIME,config.ORIGIN
    report_dir=runtime/'memory-inspector-preview';report_dir.mkdir(exist_ok=True)
    os.environ['PLAYWRIGHT_BROWSERS_PATH']=str(runtime/'playwright')
    with tempfile.TemporaryDirectory(prefix='aster-memory-ui-') as directory:
        config.RUNTIME=Path(directory);db=Database()
        user='11111111222233334444555555555555';user_two='aaaaaaaa222233334444555555555555'
        for i,uid in enumerate((user,user_two),1):db.execute('INSERT INTO users(id,username,password,must_change) VALUES(?,?,?,0)',(uid,'user0'+str(i),'unused'))
        sid=db.new_session(user);ids=[]
        for key,text in [('brand','I prefer Marriott hotels.'),('room','I prefer quiet rooms.'),('city','I prefer Tokyo.'),('dining','I prefer outdoor seating.')]:
            mid=db.message(user,sid,'user',text);fid,_=db.put_fact(user,text,mid,'preference.'+key,evidence=text);ids.append('fact:'+str(fid))
        other=db.new_session(user_two);db.message(user_two,other,'user','Second user experience.')
        store=MemoryStore(db);store.snapshot(user,'D2','preview-dream')
        for nid,kind,label in zip(ids,['HotelBrand','Preference','City','Preference'],['Marriott','quiet rooms','Tokyo','outdoor seating']):
            store.save_edge(user,'preview-dream',{'subject':{'entity_type':'Person','label':'User'},'relationship':'prefers','object':{'entity_type':kind,'label':label},'note_ids':[nid],'confidence':.99})
        store.save_profile(user,'preview-dream','Prefers Marriott hotels, quiet rooms, Tokyo and outdoor seating.',ids)
        second=db.new_session(user);sources=[]
        for session,text in [(sid,'Plan a trip to Tokyo'),(sid,'Plan a trip to Rome'),(second,'Plan a trip to Paris')]:
            sources.append((db.message(user,session,'user',text),text))
        store.snapshot(user,'D1','profile-pattern-evidence');patterns=[]
        for mid,text in sources:
            patterns.append(store.save_note(user,'profile-pattern-evidence',{'text':text,'source_message':mid,'evidence':text,
                'kind':'plan','memory_key':'plan.travel','confidence':.98,'subject':'user','sensitivity':'ordinary'}))
        store.snapshot(user,'D2','profile-pattern-preview')
        store.save_profile(user,'profile-pattern-preview','',ids+patterns,[
            {'kind':'explicit_fact','text':'Prefers Marriott hotels, quiet rooms, Tokyo and outdoor seating.','confidence':.99,'note_ids':ids},
            {'kind':'observed_pattern','text':'Observed: Requests travel planning across multiple chats.','confidence':.8,'note_ids':patterns}])
        db.execute("UPDATE memory_dream_runs SET state='completed',completed=?",(time.time(),))
        db.execute('INSERT INTO memory_user_settings VALUES(?,1,?,1800,2)',(user,'America/Phoenix'))
        token=secrets.token_urlsafe(32);db.execute('INSERT INTO logins VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),user,time.time()+3600))
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen();port=sock.getsockname()[1];config.ORIGIN=f'https://aster.localhost:{port}'
        service=Service(db,SimpleNamespace(model=None,browsers=SimpleNamespace()))
        server=uvicorn.Server(uvicorn.Config(create_app(db,service),log_level='error',access_log=False,
            ssl_certfile=str(runtime/'tls/server.pem'),ssl_keyfile=str(runtime/'tls/server.key')))
        task=asyncio.create_task(server.serve(sockets=[sock]));errors=[]
        try:
            while not server.started:
                if task.done():await task
                await asyncio.sleep(.02)
            async with async_playwright() as playwright:
                browser=await playwright.chromium.launch(headless=True)
                context=await browser.new_context(ignore_https_errors=True,viewport={'width':1440,'height':1120})
                await context.add_cookies([{'name':'pa_session','value':token,'url':config.ORIGIN,'secure':True,'httpOnly':True,'sameSite':'Strict'}])
                page=await context.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
                await page.goto(config.ORIGIN+'/memory');await page.get_by_role('heading',name='Raw experiences').wait_for()
                await page.locator('.records tbody tr').first.wait_for()
                assert await page.locator('#user-select option').count()==1
                assert await page.locator('#identity-value').inner_text()==user
                assert 'user01' in await page.locator('#identity-title').inner_text()
                assert await page.locator('#ontology-tab').is_hidden()
                await page.locator('[data-layer="l2"]').click();await page.locator('.graph-node').first.wait_for()
                assert await page.locator('.graph-node').count()==5 and await page.locator('.graph-edge').count()==4
                await page.get_by_role('button',name='Marriott, HotelBrand').click()
                assert 'Marriott' in await page.locator('.graph-detail').inner_text()
                await page.get_by_role('button',name='User prefers Marriott',exact=True).locator('.edge-label').click()
                assert '99%' in await page.locator('.graph-detail').inner_text()
                assert 'fact:' in await page.locator('.graph-detail').inner_text()
                await page.get_by_role('button',name='Zoom in').click()
                await page.get_by_role('button',name='Reset graph view').click()
                node=page.get_by_role('button',name='Marriott, HotelBrand');before=await node.get_attribute('transform');box=await node.bounding_box()
                await page.mouse.move(box['x']+box['width']/2,box['y']+18);await page.mouse.down();await page.mouse.move(box['x']+box['width']/2+35,box['y']+45,steps=4);await page.mouse.up()
                assert await node.get_attribute('transform')!=before
                await page.screenshot(path=str(report_dir/'personal-graph.png'),full_page=True)
                await page.locator('[data-layer="l1"]').click();await page.locator('.records tbody tr').first.wait_for()
                await page.locator('#search').fill('Marriott');await page.wait_for_timeout(400);await page.get_by_text('I prefer Marriott hotels.',exact=True).wait_for()
                assert await page.locator('.records tbody tr').count()==1
                await page.locator('[data-layer="l3"]').click();await page.locator('.profile-insight').first.wait_for()
                assert await page.locator('.profile-insight').count()==2
                assert '80% confidence' in await page.locator('.profile').inner_text()
                assert 'Review by' in await page.locator('.profile').inner_text()
                await page.screenshot(path=str(report_dir/'personal-profile.png'),full_page=True)
                await page.locator('#owner-open').click();await page.locator('#owner-key').fill(InspectorAuth(config.RUNTIME).path.read_text())
                await page.get_by_role('button',name='Unlock for one hour').click();await page.get_by_text('Owner workspace',exact=True).wait_for()
                assert await page.locator('#user-select option').count()==2
                await page.locator('#ontology-tab').click();await page.get_by_role('heading',name='Ontology schema',exact=True).wait_for();await page.locator('.graph-node').first.wait_for()
                assert await page.locator('.graph-node').count()>=9
                assert await page.locator('#identity-title').inner_text()=='Global ontology'
                assert await page.locator('#copy-user-id').is_hidden()
                await page.screenshot(path=str(report_dir/'owner-ontology.png'),full_page=True)
                await page.locator('#user-select').select_option(user_two);await page.get_by_role('heading',name='Raw experiences').wait_for();await page.locator('.records tbody tr').first.wait_for()
                assert 'Second user experience' in await page.locator('#content').inner_text()
                assert await page.locator('#identity-value').inner_text()==user_two
                assert 'user02' in await page.locator('#identity-title').inner_text()
                await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path=str(report_dir/'mobile.png'),full_page=True)
                assert await page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                assert await page.locator('#identity-value').is_visible()
                await page.set_viewport_size({'width':1440,'height':1120})
                await page.locator('#owner-open').click();await page.get_by_text('Personal workspace',exact=True).wait_for()
                assert await page.locator('#user-select option').count()==1
                assert await page.locator('#ontology-tab').is_hidden()
                assert not errors,errors
                print(json.dumps({'status':'passed','checks':['own-user scope','username and full user ID','ontology global scope','graph nodes/edges','selection','drag','zoom','search','L3 profile','owner unlock','ontology graph','user switching','mobile layout','owner logout','no browser errors'],'screenshots':str(report_dir)}))
                await browser.close()
        finally:
            server.should_exit=True;await task;await service.close();config.RUNTIME=runtime;config.ORIGIN=origin


if __name__=='__main__':asyncio.run(main())
