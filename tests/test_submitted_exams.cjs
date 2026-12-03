const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(tag='div'){this.dataset={};this.tag=tag;this.children=[];this.events={};this.attrs={};this.value='';this.hidden=false;this.classList={add(){},remove(){}};}
 append(...items){this.children.push(...items);}replaceChildren(...items){this.children=items;}
 setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,v){this.events[k]=v;}
 querySelector(selector){if(selector==='span')return this.walk().find(node=>node.tag==='span');if(selector.startsWith('.'))return this.walk().find(node=>(node.className||'').split(' ').includes(selector.slice(1)));return(this.nodes||={})[selector]||=(new Node());}
 walk(){return this.children.flatMap(node=>[node,...node.walk()]);}
}
const dialog=new Node(),config={dataset:{csrf:'token'}},window={},timers=new Map();let timerId=0;
const initial=()=>({name:'Session A',supervisors:['Jane Supervisor'],completed:false,can_edit:true,url:'/submitted/1',cards:[{module:'Speaking',revision:'r1',count:null,file:null},{module:'Reading and writing',revision:'r2',count:null,file:null}]});
let server=initial(),posts=[],fail=false,authorisation='EditOK';
class FormData{constructor(){this.values={};}set(k,v){this.values[k]=v;}}
const fetch=async(url,options)=>{
 const values=options.body.values;posts.push({...values});
 if(values.action==='authorise')return{ok:values.password==='EditOK',json:async()=>({ok:values.password==='EditOK',error:'Incorrect authorisation password.'})};
 if(fail)return{ok:false,json:async()=>({ok:false,error:'Drive unavailable'})};
 const item=server.cards.find(card=>card.module===values.module);item.count=values.count?Number(values.count):null;item.revision+='x';
 if(values.action==='upload')item.file={name:'Submitted exams - Session A.xlsx',url:'https://drive.google.com/file/d/123/view'};
 if(values.action==='delete')item.file=null;
 server.completed=server.cards.every(card=>card.file&&card.count>=1);server.action={active:!server.completed};
 return{ok:true,json:async()=>({ok:true,submitted_exams:structuredClone(server)})};
};
vm.runInNewContext(fs.readFileSync('app/static/js/submitted_exams.js','utf8'),{window,document:{createElement:tag=>new Node(tag)},FormData,fetch,confirm:()=>true,setTimeout:fn=>{timers.set(++timerId,fn);return timerId;},clearTimeout:id=>timers.delete(id)});
window.requestShipmentEditPassword=async()=>authorisation;
let updatedAction;const ui=window.ReturnSubmittedExams.create(dialog,config,latest=>updatedAction=latest.action),section=dialog.querySelector('[data-submitted-exams]');
const cards=()=>section.querySelector('[data-submitted-cards]').children;
const count=card=>card.walk().find(node=>node.type==='number');
const file=card=>card.walk().find(node=>node.type==='file');
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const flush=async()=>{const work=[...timers.values()];timers.clear();work.forEach(fn=>fn());await settle();};
(async()=>{
 ui.render(initial());assert.equal(cards().length,2);assert.equal(section.querySelector('[data-submitted-status]').textContent,'Pending');
 const a=cards()[0],b=cards()[1];
 count(a).value='0';count(a).events.input();await flush();assert.equal(posts.length,0);assert(ui.hasPending());
 count(a).value='3';count(a).events.input();
 count(b).value='7';count(b).events.input();
 file(a).files=[{name:'speaking.xlsx'}];file(a).events.change();await settle();
 assert.equal(posts[0].count,'3');assert.equal(count(b).value,'7');assert(ui.hasPending());
 await flush();assert.equal(server.cards[1].count,7);assert(!ui.hasPending());
 file(b).files=[{name:'reading.xls'}];file(b).events.change();await settle();assert.equal(section.querySelector('[data-submitted-status]').textContent,'Completed');assert.equal(updatedAction.active,false);
 const link=a.walk().find(node=>node.tag==='a');assert.equal(link.target,'_blank');assert.equal(link.rel,'noopener noreferrer');
 a.walk().find(node=>node.attrs['aria-label']==='Remove submitted exams — Speaking').events.click();await settle();assert.equal(server.cards[0].file,null);assert.equal(updatedAction.active,true);assert.equal(section.querySelector('[data-submitted-status]').textContent,'Pending');
 fail=true;file(a).files=[{name:'new.xlsx'}];file(a).events.change();await settle();assert(ui.hasPending());assert.equal(a.querySelector('.rp-submitted-retry').hidden,false);
 fail=false;a.querySelector('.rp-submitted-retry').events.click();await settle();assert(!ui.hasPending());assert.equal(section.querySelector('[data-submitted-status]').textContent,'Completed');assert.equal(updatedAction.active,false);
 const before=posts.length;file(a).files=[{name:'wrong.pdf'}];file(a).events.change();await settle();assert.equal(posts.length,before);
 ui.reset();server={...initial(),shipped:true};ui.render(structuredClone(server));const moduleCards=()=>cards().filter(node=>node.className==='rp-submitted-card');assert(moduleCards().every(card=>card.walk().find(node=>node.tag==='fieldset').disabled));const unlock=()=>cards().flatMap(card=>card.walk()).find(node=>node.tag==='button'&&node.textContent==='Edit shipped records');authorisation='wrong';await unlock().events.click();assert(moduleCards().every(card=>card.walk().find(node=>node.tag==='fieldset').disabled));authorisation='EditOK';await unlock().events.click();assert(moduleCards().every(card=>!card.walk().find(node=>node.tag==='fieldset').disabled));const corrected=moduleCards()[0];count(corrected).value='12';count(corrected).events.input();await flush();assert.equal(posts.at(-1).password,'EditOK');ui.reset();ui.render(structuredClone(server));assert(moduleCards().every(card=>card.walk().find(node=>node.tag==='fieldset').disabled));
 ui.reset();ui.render({...initial(),can_edit:false,enabled:false});assert.equal(section.attrs['aria-disabled'],'true');assert.equal(section.dataset.locked,'true');assert(cards().every(card=>card.walk().find(node=>node.tag==='fieldset').disabled));
 console.log('Submitted exams UI: module autosave, independent drafts, positive counts, uploads, deletion, completion, retry and locks passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
