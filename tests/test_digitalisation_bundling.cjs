const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
let document;
class Node{
 constructor(tag='div'){this.tag=tag;this.children=[];this.events={};this.attrs={};this.dataset={};this.value='';this.selectionStart=0;this.hidden=false;this.classList={toggle(){}};}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,v){this.events[k]=v;}
 walk(){return this.children.flatMap(node=>[node,...node.walk()]);}querySelector(s){return(this.nodes||={})[s]||=(new Node());}
 querySelectorAll(s){return this.walk().filter(node=>s==='[data-dbd-bundle-date]'?Boolean(node.dataset.dbdBundleDate):s==='[data-dbd-bundle-address]'?Boolean(node.dataset.dbdBundleAddress):s==='[data-dbd-session-id]'?Boolean(node.dataset.dbdSessionId):s==='[data-dbd-criteria]'?Boolean(node.dataset.dbdCriteria):false);}
 showModal(){this.open=true;}close(){this.open=false;}focus(){document.activeElement=this;}setSelectionRange(a){this.selectionStart=a;}getBoundingClientRect(){return{left:0,right:100,top:0,bottom:100};}
}
const dialog=new Node(),opener=new Node();opener.dataset.url='/bundles?year=2026';dialog.dataset={year:'2026',csrf:'test'};
const server={year:2026,can_edit:true,sessions:[{id:1,name:'First session',date:'10/11/2026',arrival:'20/11/2026',arrival_iso:'2026-11-20',can_assign:true,bundle_id:null,bundle_code:''},{id:2,name:'Future session',date:'10/12/2026',arrival:'15/12/2026',arrival_iso:'2026-12-15',can_assign:true,bundle_id:null,bundle_code:''},{id:3,name:'No date',date:'12/12/2026',arrival:'',arrival_iso:'',can_assign:false,bundle_id:null,bundle_code:''}],bundles:[]};
let sequence=0,posts=[],fail=false,confirmations=0,timerId=0;const timers=new Map(),intervals=[];
class FormData{constructor(){this.values={};}set(k,v){this.values[k]=v;}append(k,v){(this.values[k]||=[]).push(v);}}
const iso=value=>value.split('/').reverse().join('-');
const refreshServer=()=>{
 for(const bundle of server.bundles){bundle.sessions=server.sessions.filter(item=>item.bundle_id===bundle.id).map(item=>({...item}));bundle.minimum_iso=bundle.sessions.reduce((max,item)=>item.arrival_iso>max?item.arrival_iso:max,'');bundle.minimum_date=bundle.minimum_iso.split('-').reverse().join('/');bundle.needs_review=iso(bundle.shipment_date)<bundle.minimum_iso;bundle.warning=bundle.needs_review?'Shipment date is earlier than Estimated arrival date.':'';}
 for(const session of server.sessions){const owner=server.bundles.find(item=>item.id===session.bundle_id);session.bundle_code=owner?.code||'';session.owner_revision=owner?.revision||'';}
};
const fetch=async(url,options={})=>{
 if(fail)return{ok:false,json:async()=>({error:'Connection failed'})};
 if(options.method==='POST'){
  const fields=options.body.values;posts.push({...fields});const ids=(fields.session_ids||[]).map(Number);let bundle=server.bundles.find(item=>item.id===fields.bundle_id);
  if(fields.action==='create'){bundle={id:++sequence,code:'D'+sequence+'-26',shipment_date:fields.shipment_date,revision:'r'+sequence,sessions:[]};server.bundles.push(bundle);}
  if(['create','move'].includes(fields.action)){server.sessions.filter(item=>ids.includes(item.id)).forEach(item=>item.bundle_id=bundle.id);bundle.shipment_date=fields.shipment_date;}
  if(fields.action==='date')bundle.shipment_date=fields.shipment_date;
  if(fields.action==='address')bundle.shipment_address=fields.shipment_address;
  if(fields.action==='criteria')bundle[fields.field]=fields.value;
  if(fields.action==='remove')server.sessions.filter(item=>ids.includes(item.id)).forEach(item=>item.bundle_id=null);
  if(fields.action==='delete'){server.bundles=server.bundles.filter(item=>item.id!==bundle.id);server.sessions.filter(item=>item.bundle_id===bundle.id).forEach(item=>item.bundle_id=null);}
 }
 refreshServer();return{ok:true,json:async()=>({ok:true,state:structuredClone(server)})};
};
const rowTag=new Node('span');rowTag.dataset.postDigitalisation='1';
document={querySelectorAll:()=>[rowTag],activeElement:null,hidden:false,createElement:tag=>new Node(tag),querySelector:s=>s==='[data-digitalisation-open]'?opener:dialog};
const window={addEventListener(){}};
vm.runInNewContext(fs.readFileSync('app/static/js/digitalisation_bundling.js','utf8'),{document,window,fetch,FormData,Date,Set,Map,JSON,crypto:{randomUUID:()=>`creation-request-${sequence+1}`},confirm:()=>{confirmations++;return true;},setTimeout:fn=>{timers.set(++timerId,fn);return timerId;},clearTimeout:id=>timers.delete(id),setInterval:fn=>intervals.push(fn)});
const settle=()=>new Promise(resolve=>setImmediate(resolve));const flush=async()=>{const work=[...timers.values()];timers.clear();work.forEach(fn=>fn());await settle();await settle();};
const sessions=()=>dialog.querySelector('[data-dbd-sessions]').children;
const cards=()=>dialog.querySelector('[data-dbd-bundles]').children;
const check=id=>sessions().flatMap(node=>node.walk()).find(node=>node.dataset.dbdSessionId===String(id));
const select=id=>{const input=check(id);input.checked=true;input.events.change();};
const dateInput=id=>cards().flatMap(node=>node.walk()).find(node=>node.dataset.dbdBundleDate===String(id));
const criteriaInput=(id,field)=>cards().flatMap(node=>node.walk()).find(node=>node.dataset.dbdCriteria===id+':'+field);
const addressInput=id=>cards().flatMap(node=>node.walk()).find(node=>node.dataset.dbdBundleAddress===String(id));
const button=(node,text)=>node.walk().find(item=>item.tag==='button'&&item.textContent===text);
const createDate=dialog.querySelector('[data-dbd-create-date]'),create=dialog.querySelector('[data-dbd-create]');
(async()=>{
 await opener.events.click();assert(dialog.open);assert.equal(rowTag.textContent,'Unassigned to Digitalisation bundle');assert(check(3).disabled);assert(create.disabled);
 select(1);createDate.value='20112026';createDate.events.input();assert.equal(createDate.value,'20/11/2026');assert(!create.disabled);create.events.click();await settle();await settle();assert.equal(server.bundles.length,1);assert.equal(server.sessions[0].bundle_id,1);assert.equal(posts[0].request_key,'creation-request-1');assert.equal(rowTag.textContent,'D1-26');
 select(2);createDate.value='14122026';createDate.events.input();assert(create.disabled);createDate.value='15122026';createDate.events.input();create.events.click();await settle();await settle();assert.equal(server.bundles.length,2);
 addressInput(1).value='Company A\nStreet 123';addressInput(1).events.input();addressInput(2).value='Company B';addressInput(2).events.input();await flush();assert.equal(server.bundles[0].shipment_address,'Company A\nStreet 123');assert.equal(server.bundles[1].shipment_address,'Company B');
 // Edit two bundle dates before either autosave finishes. Both drafts must survive rerenders.
 dateInput(1).value='21112026';dateInput(1).events.input();dateInput(2).value='16122026';dateInput(2).events.input();await flush();
 assert.equal(server.bundles[0].shipment_date,'21/11/2026');assert.equal(server.bundles[1].shipment_date,'16/12/2026');assert.equal(dialog.querySelector('[data-dbd-status]').textContent,'Saved');
 dateInput(1).value='22112026';dateInput(1).events.input();addressInput(1).value='Company A updated';addressInput(1).events.input();await flush();assert.equal(server.bundles[0].shipment_date,'22/11/2026');assert.equal(server.bundles[0].shipment_address,'Company A updated');
 assert(check(1).disabled);assert(check(2).disabled);
 const unassign=cards()[0].walk().find(node=>node.attrs['aria-label']==='Remove First session from D1-26');unassign.events.click();await settle();await settle();assert(!check(1).disabled);
 for(const [field,value] of [['exam_set_number','W1026'],['marking_criteria_l','https://drive.google.com/drive/folders/L'],['marking_criteria_rw','https://drive.google.com/drive/folders/RW']]){criteriaInput(1,field).value=value;criteriaInput(1,field).events.input();}await flush();await settle();assert.equal(server.bundles[0].exam_set_number,'W1026');assert(server.bundles[0].marking_criteria_rw.endsWith('/RW'));
 assert(!criteriaInput(1,'pen_marking_criteria_l'));server.bundles[0].has_pen=true;await intervals[0]();assert(!criteriaInput(1,'pen_marking_criteria_l'));for(const field of ['pen_marking_criteria_rw']){const input=criteriaInput(1,field);assert(input.required);input.value='https://drive.google.com/drive/folders/'+field;input.events.input();}await flush();await settle();assert(server.bundles[0].pen_marking_criteria_rw.endsWith('/pen_marking_criteria_rw'));
 select(1);button(cards()[1],'Add selected here').events.click();await settle();await settle();assert.equal(server.sessions[0].bundle_id,2);assert.equal(server.bundles[1].sessions.length,2);
 fail=true;dateInput(2).value='18122026';dateInput(2).events.input();await flush();assert.equal(dateInput(2).value,'18/12/2026');assert(button(cards()[1],'Retry'));assert.equal(server.bundles[1].shipment_date,'16/12/2026');
 fail=false;button(cards()[1],'Retry').events.click();await settle();await settle();assert.equal(server.bundles[1].shipment_date,'18/12/2026');
 server.sessions[1].arrival='20/12/2026';server.sessions[1].arrival_iso='2026-12-20';await intervals[0]();assert(server.bundles[1].needs_review);assert.equal(server.bundles[1].sessions.length,2);assert(cards()[1].walk().some(node=>node.className==='dbd-warning'));
 const remove=cards()[1].walk().find(node=>node.attrs['aria-label']==='Remove First session from D2-26');remove.events.click();await settle();await settle();assert.equal(server.sessions[0].bundle_id,null);assert.equal(rowTag.textContent,'Unassigned to Digitalisation bundle');
 const deletion=cards()[1].walk().find(node=>node.attrs['aria-label']==='Delete D2-26');deletion.events.click();await settle();await settle();assert.equal(server.bundles.length,1);assert(confirmations>0);assert.equal(server.sessions[1].bundle_id,null);
 server.bundles[0].can_ship=true;await intervals[0]();addressInput(1).value='New shipping destination';addressInput(1).events.input();const unchanged=posts.length;button(cards()[0],'Confirm Shipped').events.click();await settle();assert.equal(posts.length,unchanged);await flush();assert.equal(server.bundles[0].shipment_address,'New shipping destination');
 server.can_edit=false;server.can_confirm_ship=true;await intervals[0]();assert(dateInput(1).disabled);assert(addressInput(1).disabled);assert(create.disabled);assert(check(1).disabled);assert(button(cards()[0],'Add selected here').disabled);assert(!button(cards()[0],'Confirm Shipped').disabled);
 server.can_confirm_ship=false;await intervals[0]();assert(button(cards()[0],'Confirm Shipped').disabled);server.can_edit=true;server.can_confirm_ship=true;await intervals[0]();
 dateInput(1).value='';dateInput(1).events.input();await flush();dialog.querySelector('[data-dbd-close]').events.click();assert(!dialog.open);assert(confirmations>1);
 console.log('Digitalisation bundling UI: selection, required dates, creation, independent autosaves, moves, retry, dynamic alerts, deletion and draft protection passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
