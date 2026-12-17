const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(){this.style={};this.attrs={};this.dataset={};this.events={};this.children=[];this.hidden=false;this.classList={toggle(){},add(){},remove(){}};this.values={};}
 setAttribute(k,v){this.attrs[k]=v;}
 addEventListener(n,fn){this.events[n]=fn;}append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}
 querySelector(s){return(this.nodes||={})[s]||=((new Node()));}querySelectorAll(){return this.list||[];}closest(){return this.label||null;}
 showModal(){this.open=true;}close(){this.open=false;this.events.close?.();}focus(){this.focused=true;}reportValidity(){return true;}reset(){this.values={};}
 getBoundingClientRect(){return{left:10,right:100,top:10,bottom:100};}
}
const dialog=new Node(),confirmation=new Node(),button=new Node(),config=new Node(),events={},intervals=[];
button.dataset={sessionId:'1',sessionName:'Session 1',sessionContext:'10/11/2026 · Onsite',url:'https://portal.test/return/1'};
config.dataset={csrf:'token',returnPackageYear:'2026',returnPackageListUrl:'https://portal.test/returns'};
const initial=()=>({id:1,name:'Session 1',date:'10/11/2026',format:'Onsite',gate:'SEMI-UNBLOCKED',estimated:'20/11/2026',received:'',received_location:'',overdue:false,can_edit:true,can_early:true,can_receive:false,can_delay:false,minimum_actual:'10/11/2026',maximum_actual:'15/11/2026',minimum_delay:'',maximum_delay:'31/12/2027',revision:'r1',history:[],message:'Awaiting receipt.',sessions:[{id:1,name:'Session 1',date:'10/11/2026'}]});
const materialFixture=(states={})=>{
 const items=['dice','speaker','labels','emergency_pack'].map(key=>({key,label:key,state:states[key]||''}));
 const missing=items.some(item=>item.state==='not_received'),pending=items.some(item=>!item.state),completed=items.every(item=>item.state==='received');
 return{applicable:true,enabled:true,can_edit:true,items,completed,status:completed?'Completed':missing?'Issue reported':'Pending',revision:'material-'+posts.length,
  verify_action:{active:pending,description:'Verify all Supervisor materials have been returned',overdue:true},issue_action:{active:missing,description:'Check Supervisor material return issue with Logistics',overdue:true}};
};
const tableRow=new Node();tableRow.dataset.attendanceDepartment='ADMIN';button.label=tableRow;
const form=dialog.querySelector('[data-rp-update-form]');
const choices=['early','receive','delay'].map(value=>{const node=new Node();node.value=value;node.label=new Node();return node;});
form.checkValidity=()=>Boolean(form.values.action&&(form.values.action==='delay'?form.values.estimated_arrival_date:form.values.received_location&&(form.values.action!=='early'||form.values.actual_arrival_date)));
form.elements={namedItem:name=>({value:form.values[name]||''})};
form.list=choices;form.reset=()=>{form.values={};choices.forEach(node=>node.checked=false);};
for(const selector of ['[data-rp-actual-fields]','[data-rp-location-fields]','[data-rp-delay-fields]'])dialog.querySelector(selector).list=[new Node()];
const choose=value=>{choices.forEach(node=>node.checked=node.value===value);choices.find(node=>node.value===value).events.change();form.values.action=value;};
let server=initial(),fail=false,posts=[],timer;
const setTimeout=fn=>{timer=fn;return 1;};const clearTimeout=()=>{timer=null;};
class FormData{constructor(form){this.values={...form?.values};}set(k,v){this.values[k]=v;}}
const fetch=async(url,opts={})=>{
 if(fail)return{ok:false,json:async()=>({ok:false,error:'Connection failed'})};
 if(opts.method==='POST'){
  const values=opts.body.values;posts.push({...values});
  if(values.action==='early'&&!values.confirm_early)return{ok:false,json:async()=>({ok:false,confirmation_required:true,error:'Reconfirm early receipt and update estimate.'})};
  if(values.action==='supervisor_material'){
   const states=Object.fromEntries(server.supervisor_materials.items.map(item=>[item.key,item.state]));states[values.item]=values.value;
   server={...server,supervisor_materials:materialFixture(states)};
  }
  else if(values.action==='early'){server={...server,gate:'UNBLOCKED',received:values.actual_arrival_date,received_location:values.received_location,estimated:values.actual_arrival_date,can_early:false,can_receive:false,can_delay:false,history:[{date:'2026-11-15T12:00:00',by:'Manager',text:'20/11/2026 → 14/11/2026'}]};}
  else if(values.action==='receive')server={...server,gate:'UNBLOCKED',received:'15/11/2026',received_location:values.received_location,can_early:false,can_receive:false,can_delay:false};
  else server={...server,gate:'SEMI-UNBLOCKED',estimated:values.estimated_arrival_date,can_delay:false,overdue:false,action_due:false};
  return{ok:true,json:async()=>({ok:true,state:structuredClone(server),states:[structuredClone(server)]})};
 }
 return{ok:true,json:async()=>String(url).endsWith('/returns?session_year=2026')?{ok:true,states:[structuredClone(server)]}:{ok:true,state:structuredClone(server)}};
};
const document={hidden:false,querySelector:s=>s==='[data-return-package-dialog]'?dialog:s==='[data-post-config]'?config:confirmation,
 querySelectorAll:()=>[button],createElement:()=>new Node(),addEventListener(n,fn){events[n]=fn;}};
let submittedUpdated;
const window={ReturnSubmittedExams:{create(dialog,config,onUpdate){submittedUpdated=onUpdate;return{render(){},reset(){},hasPending:()=>false,isBusy:()=>false,epoch:()=>0};}},location:{href:'https://portal.test/post'},addEventListener(n,fn){events[n]=fn;}};
vm.runInNewContext(fs.readFileSync('app/static/js/return_package.js','utf8'),{document,window,fetch,FormData,Date,Intl,URL,setTimeout,clearTimeout,localStorage:{setItem(){}},confirm:()=>true,setInterval:fn=>intervals.push(fn)});
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const autosave=async()=>{form.events.change();const run=timer;timer=null;run?.();await settle();};
(async()=>{
 button.events.click();await settle();assert(dialog.open);assert.equal(dialog.querySelector('[data-rp-summary-gate]').querySelector('[data-rp-gate-label]').textContent,'SEMI-UNBLOCKED');
 dialog.querySelector('[data-return-package-close]').events.click();
 server={...initial(),estimated:'',can_early:false,message:'Set the estimated arrival date in Final checks.'};button.events.click();await settle();
 assert.equal(form.querySelector('fieldset').disabled,true);assert(choices.every(node=>node.disabled));
 assert.equal(dialog.querySelector('[data-rp-message]').attrs.role,'alert');
 dialog.querySelector('[data-return-package-close]').events.click();server=initial();button.events.click();await settle();
 assert.equal(form.querySelector('fieldset').disabled,false);assert.equal(dialog.querySelector('[data-rp-message]').attrs.role,'note');
 const receive=form;assert.equal(dialog.querySelector('[data-rp-receipt-status]').textContent,'Pending');assert.match(dialog.querySelector('[data-rp-receipt-status]').className,/rp-receipt-pending/);assert(choices[1].disabled);assert(choices[2].disabled);choose('early');assert.equal(dialog.querySelector('[data-rp-actual-fields]').hidden,false);assert.equal(dialog.querySelector('[data-rp-location-fields]').hidden,false);receive.values={action:'early',actual_arrival_date:'14/11/2026',received_location:'Depot'};
 receive.values.received_location='';await autosave();assert.equal(posts.length,0);receive.values.received_location='Depot';await autosave();assert(confirmation.open);assert.equal(server.received,'');
 confirmation.querySelector('[data-rp-early-cancel]').events.click();await settle();assert.equal(server.received,'');assert.equal(receive.values.actual_arrival_date,'14/11/2026');
 await autosave();confirmation.querySelector('[data-rp-early-confirm]').events.click();await settle();
 assert.equal(posts.at(-1).confirm_early,'1');assert.equal(server.received,'14/11/2026');
 assert.equal(dialog.querySelector('[data-rp-receipt-status]').textContent,'Completed');assert.match(dialog.querySelector('[data-rp-receipt-status]').className,/rp-receipt-completed/);assert.equal(posts.at(-1).received_location,'Depot');assert.match(dialog.querySelector('[data-rp-receipt-saved]').textContent,/at Depot/);
 assert.equal(dialog.querySelector('[data-rp-summary-gate]').className,'packages-gate-chip packages-gate-unblocked');
 assert.equal(dialog.querySelector('[data-rp-summary-gate]').querySelector('[data-rp-gate-path]').attrs.d,'M8 10V7a4 4 0 0 1 7.4-2.1');
 assert.equal(dialog.querySelector('[data-rp-summary-gate]').querySelector('[data-rp-gate-tail]').style.display,'none');
 assert.equal(dialog.querySelector('[data-rp-summary-gate]').querySelector('[data-rp-gate-label]').textContent,'UNBLOCKED');assert.equal(button.querySelector('[data-rp-estimate]').textContent,'14/11/2026');
 dialog.querySelector('[data-return-package-close]').events.click();assert(!dialog.open);assert(button.focused);
 server={...initial(),estimated:'12/11/2026',overdue:true,can_delay:true,action_due:true};button.events.click();await settle();
 assert.deepEqual(tableRow.querySelector('[data-post-department]').children.map(node=>node.textContent),['ADMIN','ADMIN']);
 assert.equal(choices[2].disabled,false);choose('delay');assert.equal(dialog.querySelector('[data-rp-delay-fields]').hidden,false);assert.equal(dialog.querySelector('[data-rp-location-fields]').hidden,true);
 const delay=form;delay.values={action:'delay',estimated_arrival_date:'03/01/2027'};await autosave();
 assert.deepEqual(tableRow.querySelector('[data-post-department]').children.map(node=>node.textContent),['ADMIN']);assert.equal(button.querySelector('[data-rp-estimate]').textContent,'03/01/2027');assert.equal(dialog.querySelector('[data-rp-delay-fields]').hidden,true);
 dialog.querySelector('[data-return-package-close]').events.click();
 server={...initial(),estimated:'12/11/2026',can_receive:true,can_delay:true};button.events.click();await settle();
 choose('receive');form.values={action:'receive'};const before=posts.length;await autosave();assert.equal(posts.length,before);
 form.values.received_location='Delivery point';await autosave();assert.equal(posts.length,before+1);assert.equal(server.received_location,'Delivery point');assert.equal(dialog.querySelector('[data-rp-receipt-status]').textContent,'Completed');
 dialog.querySelector('[data-return-package-close]').events.click();server=initial();button.events.click();await settle();
 choose('delay');form.values={action:'delay',estimated_arrival_date:'03/01/202'};const partial=posts.length;await autosave();assert.equal(posts.length,partial);
 form.reset();dialog.querySelector('[data-return-package-close]').events.click();button.events.click();await settle();
 server={...initial(),estimated:'21/11/2026'};await intervals[0]();assert.equal(button.querySelector('[data-rp-estimate]').textContent,'21/11/2026');
 server.submitted_action={active:true,description:"Complete session's submitted exam records",deadline:'16/11/2026',deadline_status:'on-track',overdue:false};await intervals[0]();
 assert.deepEqual(tableRow.querySelector('[data-post-department]').children.map(node=>node.textContent),['ADMIN','ADMIN']);
 assert.equal(button.querySelector('[data-rp-submitted-deadline]').hidden,false);assert.equal(button.querySelector('[data-rp-submitted-deadline-chip]').textContent,'Deadline 16/11/2026');assert.equal(tableRow.querySelector('[data-submitted-exams-action]').children.length,1);
 assert.equal(tableRow.dataset.submittedExamsDue,'1');assert.equal(tableRow.querySelector('[data-submitted-exams-action]').children[0].textContent,"Complete session's submitted exam records");
 server.submitted_action.overdue=true;server.submitted_action.deadline_status='overdue';await intervals[0]();assert.equal(tableRow.querySelector('[data-submitted-exams-action]').children[1].textContent,'Overdue');assert.match(button.querySelector('[data-rp-submitted-deadline-chip]').className,/workflow-deadline-overdue/);
 server.submitted_action={active:false};await intervals[0]();assert.deepEqual(tableRow.querySelector('[data-post-department]').children.map(node=>node.textContent),['ADMIN']);assert.equal(tableRow.querySelector('[data-submitted-exams-action]').children.length,0);assert.equal(button.querySelector('[data-rp-submitted-deadline]').hidden,true);
 submittedUpdated({action:{active:false}},{gate:'UNBLOCKED',message:'All requirements met.',revision:'latest'});
 assert.equal(button.querySelector('[data-rp-gate]').querySelector('[data-rp-gate-label]').textContent,'UNBLOCKED');assert.equal(dialog.querySelector('[data-rp-summary-gate]').querySelector('[data-rp-gate-label]').textContent,'UNBLOCKED');
 submittedUpdated({action:{active:true}},{gate:'SEMI-UNBLOCKED',message:'Complete submitted records.',revision:'newer'});
 assert.equal(button.querySelector('[data-rp-gate]').querySelector('[data-rp-gate-label]').textContent,'SEMI-UNBLOCKED');assert.equal(dialog.querySelector('[data-rp-summary-gate]').querySelector('[data-rp-gate-label]').textContent,'SEMI-UNBLOCKED');
 dialog.querySelector('[data-return-package-close]').events.click();server={...initial(),received:'14/11/2026',supervisor_materials:materialFixture()};button.events.click();await settle();
 const materials=dialog.querySelector('[data-supervisor-materials]'),lines=()=>materials.querySelector('[data-sm-items]').children;
 assert.equal(materials.hidden,false);assert.equal(lines().length,4);assert.equal(lines()[0].children[1].children[0].textContent,'Received');assert.equal(lines()[0].children[1].children[1].textContent,'Not received');
 await lines()[0].children[1].children[1].events.click();
 assert.equal(posts.at(-1).action,'supervisor_material');assert.equal(posts.at(-1).item,'dice');assert.equal(posts.at(-1).value,'not_received');assert(posts.at(-1).materials_revision);assert.equal(posts.at(-1).csrf_token,'token');
 assert.equal(lines()[0].children[1].children[0].children[0].textContent,'Not received');assert.equal(tableRow.dataset.supervisorMaterialsDue,'1');assert.equal(tableRow.dataset.supervisorMaterialsIssueDue,'1');
 assert.equal(tableRow.querySelector('[data-supervisor-materials-action]').children[1].textContent,'Overdue');assert.equal(tableRow.querySelector('[data-supervisor-materials-issue]').children[1].textContent,'Overdue');
 await lines()[0].children[1].children[0].children[1].events.click();assert.equal(posts.at(-1).value,'');assert.equal(lines()[0].children[1].children.length,2);assert.equal(tableRow.dataset.supervisorMaterialsIssueDue,'0');
 for(let index=0;index<4;index++)await lines()[index].children[1].children[0].events.click();
 assert.equal(materials.querySelector('[data-sm-status]').textContent,'Completed');assert.equal(tableRow.dataset.supervisorMaterialsDue,'0');assert.equal(tableRow.dataset.supervisorMaterialsIssueDue,'0');
 fail=true;await lines()[0].children[1].children[0].children[1].events.click();assert.equal(dialog.querySelector('[data-sm-feedback]').textContent,'Connection failed');assert.equal(lines()[0].children[1].children[0].children[0].textContent,'Received');
 fail=false;dialog.querySelector('[data-return-package-close]').events.click();server=initial();button.events.click();await settle();
 fail=true;choose('early');receive.values={action:'early',actual_arrival_date:'14/11/2026',received_location:'Depot'};await autosave();assert.equal(receive.values.actual_arrival_date,'14/11/2026');assert.equal(dialog.querySelector('[data-rp-status]').textContent,'Connection failed');
 console.log('Return package autosave UI: modal, early reconfirmation/cancel, dates, delay, cross-year display, live refresh, errors and focus passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
