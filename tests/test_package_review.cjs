const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(tag='div'){this.tag=tag;this.children=[];this.events={};this.attrs={};this.dataset={};this.style={};this.value='';this.hidden=false;this.classList={add(){},remove(){}};}
 append(...nodes){nodes.forEach(node=>{node.parent=this;this.children.push(node);});}replaceChildren(...nodes){this.children=[];this.append(...nodes);}
 setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,v){this.events[k]=v;}
 querySelector(selector){return(this.nodes||={})[selector]||=(new Node());}
 walk(){return this.children.flatMap(node=>[node,...node.walk()]);}
 querySelectorAll(selector){const nodes=this.walk();return selector==='input:checked'?nodes.filter(node=>node.tag==='input'&&node.checked):nodes.filter(node=>selector.split(',').includes(node.tag));}
 focus(){this.focused=true;}showModal(){this.open=true;}close(){this.open=false;}remove(){this.parent.children=this.parent.children.filter(node=>node!==this);}
 getBoundingClientRect(){return{left:0,right:100,top:0,bottom:100};}
}
const root=new Node(),modal=new Node(),reopen=new Node(),config={dataset:{csrf:'token'}},window={},timers=new Map();let timerId=0,confirmations=0;
const pointDefs=[[1,'A','Verify Absent exams'],[2,'A','Store Absent exams'],[3,'B','Verify exam order and attendance'],[4,'B','Verify candidate list attendance'],[5,'B','Count and repack Submitted exams'],[6,'C','Verify the total number of Submitted exams'],[7,'C','Seal and label the return package']];
const initial=()=>({enabled:true,can_edit:true,completed:false,started:false,url:'/review',staff:[{id:'member:1',name:'Jane Doe',roles:['Examiner']}],controls:['rw','ls'].map((key,index)=>({key,label:index?'Listening and speaking':'Reading and writing',modules:index?['Listening and speaking','Speaking']:['Reading and writing'],total:index?8:3,checked:0,source_ready:true,no_absents:true,files:[],version:1,points:pointDefs.map(([number,section,title])=>({number,section,title,status:'Pending',reset:false,source_ready:true,can_edit:number===1,can_reopen:false,revision:'1',discrepancies:[],history:[]}))}))});
let server=initial(),posts=[],fail=false,sequence=0;
class FormData{constructor(){this.values={};}set(k,v){this.values[k]=v;}append(k,v){(this.values[k]||=[]).push(v);}}
const recompute=()=>{server.started=server.controls.some(col=>col.points.some(point=>point.status!=='Pending'));for(const col of server.controls){let prior=true;col.checked=0;for(const point of col.points){point.can_edit=server.enabled&&server.can_edit&&col.source_ready&&prior&&point.status!=='Checked';point.can_reopen=server.enabled&&server.can_edit&&prior&&point.status==='Checked';point.revision=String(col.version);prior=prior&&point.status==='Checked';if(point.status==='Checked')col.checked++;}}};
const fetch=async(url,options)=>{
 const values=options.body.values;posts.push({...values});if(fail)return{ok:false,json:async()=>({error:'Connection failed'})};
 if(url==='/package-files'){const col=server.controls.find(item=>item.key===values.group);if(values.action==='upload')col.addition.files.push({id:'package-1',name:'Submitted package.png',url:'https://drive.google.com/file/d/pkg/view'});else col.addition.files=[];col.addition.can_add=col.addition.files.length>0;return{ok:true,json:async()=>({ok:true,review:structuredClone(server)})};}
 const col=server.controls.find(item=>item.key===values.group),item=col.points.find(point=>point.number===values.step);assert.equal(values.revision,item.revision);
 if(values.action==='checked')item.status='Checked';
 else if(values.action==='reopen'){
  if(values.password!=='EditOK')return{ok:false,json:async()=>({error:'Incorrect authorisation password.'})};
  col.points.filter(point=>point.number>=values.step).forEach(point=>{point.status='Pending';point.reset=true;point.reset_reason='Point reopened. Review again.';});
 }
 else if(values.action==='delete'){item.discrepancies=item.discrepancies.filter(row=>row.id!==values.id);item.status=item.discrepancies.length&&item.discrepancies.every(row=>row.status==='Resolved')&&!item.reset?'Checked':'Pending';}
 else{const row={...values,id:values.id||'new-'+(++sequence),staff:values.staff||[]};const existing=item.discrepancies.findIndex(row=>row.id===values.id);if(existing<0)item.discrepancies.push(row);else item.discrepancies[existing]=row;item.status=item.discrepancies.every(row=>row.status==='Resolved')&&!item.reset?'Checked':'With discrepancy';}
 col.version++;recompute();
 return{ok:true,json:async()=>({ok:true,review:structuredClone(server)})};
};
vm.runInNewContext(fs.readFileSync('app/static/js/package_review.js','utf8'),{window,document:{querySelector:s=>s==='[data-discrepancy-dialog]'?modal:reopen,createElement:tag=>new Node(tag),createTextNode:text=>{const node=new Node('text');node.textContent=text;return node;}},FormData,fetch,Date,Intl,confirm:()=>{confirmations++;return true;},setTimeout:fn=>{timers.set(++timerId,fn);return timerId;},clearTimeout:id=>timers.delete(id)});
const ui=window.PackageReview.create(root,config),section=root.querySelector('[data-package-review]');
const columns=()=>section.querySelector('[data-review-columns]').children;
const button=(node,name)=>node.walk().find(node=>node.tag==='button'&&node.textContent===name);
const point=(col,number)=>col.walk().find(node=>node.tag==='h6'&&node.textContent.startsWith(number+'.')).parent.parent.parent;
const rows=()=>modal.querySelector('[data-discrepancy-rows]').children;
const description=row=>row.walk().find(node=>node.attrs['aria-label']==='Discrepancy description');
const changes=row=>row.walk().find(node=>node.attrs['aria-label']==='Sinapsis changes');
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const flush=async()=>{const jobs=[...timers.values()];timers.clear();jobs.forEach(fn=>fn());await settle();await settle();};
(async()=>{
 ui.render(structuredClone(server));assert.equal(columns().length,2);assert.equal(section.dataset.locked,'false');assert.equal(columns()[0].walk().filter(node=>node.tag==='h5').length,3);
 assert(button(point(columns()[0],2),'Checked').disabled);button(point(columns()[0],1),'Checked').events.click();await settle();assert.equal(server.controls[0].points[0].status,'Checked');assert(!button(point(columns()[0],2),'Checked').disabled);assert(button(point(columns()[1],2),'Checked').disabled);
 assert.equal(columns()[1].walk().find(node=>node.className==='pr-total-chip').textContent,8);
 button(point(columns()[1],1),'With discrepancy').events.click();assert(modal.open);assert.equal(rows().length,1);
 const row=rows()[0];description(row).value='One missing paper';description(row).events.input();await flush();assert.equal(posts.length,1);assert(ui.hasPending());
 changes(row).value='Required';changes(row).events.change();await flush();assert.equal(server.controls[1].points[0].status,'With discrepancy');assert.equal(button(row,'Resolved').disabled,true);assert(!ui.hasPending());
 changes(row).value='Changed';changes(row).events.change();button(row,'Resolved').events.click();await flush();assert.equal(server.controls[1].points[0].status,'Checked');assert.equal(section.querySelector('[data-review-status]').textContent,'In progress');assert(button(row,'In process').disabled);assert(modal.querySelector('[data-discrepancy-add]').disabled);
 modal.querySelector('[data-discrepancy-close]').events.click();button(point(columns()[1],1),'Reopen').events.click();assert(reopen.open);assert.equal(reopen.querySelector('[data-review-password]').value,'');
 const reopenForm=reopen.querySelector('form'),password=reopen.querySelector('[data-review-password]');password.value='wrong';await reopenForm.events.submit({preventDefault(){}});assert(reopen.open);assert.equal(password.value,'');assert.equal(server.controls[1].points[0].status,'Checked');
 password.value='EditOK';await reopenForm.events.submit({preventDefault(){}});assert(!reopen.open);assert.equal(server.controls[1].points[0].status,'Pending');assert.equal(server.controls[0].points[0].status,'Checked');
 button(point(columns()[1],1),'With discrepancy').events.click();modal.querySelector('[data-discrepancy-add]').events.click();const second=rows()[1];description(second).value='Additional paper';description(second).events.input();changes(second).value='Not required';changes(second).events.change();await flush();assert.equal(server.controls[1].points[0].discrepancies.length,2);
 const notes=rows()[0].walk().find(node=>node.attrs['aria-label']==='Additional notes');fail=true;notes.value='Retained after failure';notes.events.input();await flush();assert(ui.hasPending());assert.equal(button(rows()[0],'Retry').hidden,false);assert.equal(notes.value,'Retained after failure');
 fail=false;button(rows()[0],'Retry').events.click();await settle();await settle();assert(!ui.hasPending());
 second.walk().find(node=>node.attrs['aria-label']==='Delete discrepancy').events.click();await settle();await settle();assert.equal(posts.at(-1).confirmed,'1');assert.equal(rows().length,1);
 modal.querySelector('[data-discrepancy-add]').events.click();const draft=rows()[1];description(draft).value='Incomplete';description(draft).events.input();modal.querySelector('[data-discrepancy-close]').events.click();assert(!modal.open);assert(confirmations>=2);assert(!ui.hasPending());
 server=initial();server.enabled=false;recompute();ui.render(structuredClone(server));assert.equal(section.dataset.locked,'true');assert(button(point(columns()[0],1),'Checked').disabled);
 server=initial();server.controls[0].points.forEach(point=>point.status='Checked');server.controls[0].addition={bundle_id:1,bundle_code:'D1-26',files:[],files_url:'/package-files',revision:'file-revision',can_add:false,added:false,shipped:false};recompute();ui.render(structuredClone(server));assert(button(columns()[0],'Add to digitalisation bundle D1-26').disabled);let upload=columns()[0].walk().find(node=>node.tag==='input'&&node.attrs['aria-label']==='Return package files — Reading and writing');assert(!upload.disabled);upload.files=[{name:'photo.png'}];upload.events.change();await settle();await settle();assert.equal(posts.at(-1).documents.length,1);assert(!button(columns()[0],'Add to digitalisation bundle D1-26').disabled);let remove=columns()[0].walk().find(node=>node.attrs['aria-label']==='Delete Submitted package.png');remove.events.click();await settle();await settle();assert(button(columns()[0],'Add to digitalisation bundle D1-26').disabled);
 server.controls[0].addition.files=[{id:'file-1',name:'Submitted package.png',url:'https://drive.google.com/file/d/pkg/view'}];server.controls[0].addition.shipped=true;ui.render(structuredClone(server));assert(!columns()[0].walk().some(node=>node.tag==='input'&&node.attrs['aria-label']==='Return package files — Reading and writing'));assert(columns()[0].walk().find(node=>node.attrs['aria-label']==='Delete Submitted package.png').disabled);
 ui.reset();console.log('Package review UI: seven sequential checks, A/B/C stages, independent columns, totals, discrepancy autosave, password reopen, retries and draft protection passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
