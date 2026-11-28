const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const listeners={},requests=[],forms=[],states=[];let fail=false;
const makeForm=id=>{
 const handlers={};
 const input={value:'',defaultValue:'',selectionStart:0,attrs:{},addEventListener(n,fn){handlers[n]=fn;},setAttribute(k,v){this.attrs[k]=v;},setSelectionRange(a){this.selectionStart=a;}};
 const status={},message={};
 const material={dataset:{},querySelectorAll:()=>[]};
 const form={dispatchEvent(event){states.push({form:this,dirty:event.detail.dirty});},dataset:{sessionId:String(id),minimum:'10/11/2026',maximum:'31/12/2026',incompatible:'false'},action:'/save/'+id,
 querySelector:s=>s==='[data-return-arrival-date]'?input:s==='[data-return-arrival-status]'?status:message,addEventListener(n,fn){handlers['form:'+n]=fn;}};
 forms.push(form);
 return {form,input,status,message,handlers,material,type:async value=>{input.value=value;input.selectionStart=value.length;handlers.input();await settle();}};
};
const a=makeForm(1),b=makeForm(2);
const settle=()=>new Promise(resolve=>setImmediate(resolve));
class FormData {constructor(form){this.form=form;this.values={};}set(k,v){this.values[k]=v;}}
const fetch=async(url,options)=>{
 requests.push(options.body.values.estimated_arrival_date);
 return {ok:!fail,json:async()=>fail?{ok:false,error:'Connection failed'}:{ok:true,arrival:{session_ids:[1,2],value:options.body.values.estimated_arrival_date,minimum:'10/11/2026',maximum:'31/12/2026',incompatible:false,complete:true}}};
};
const window={addEventListener(n,fn){listeners[n]=fn;}};
const document={querySelectorAll:()=>forms,querySelector:selector=>selector.includes('"1"')?a.material:b.material};
vm.runInNewContext(fs.readFileSync('app/static/js/return_arrival.js','utf8'),{document,window,fetch,FormData,Date,CustomEvent:class {constructor(type,options){this.type=type;Object.assign(this,options);}}});
(async()=>{
 await a.type('1');assert.equal(a.input.value,'1');assert.equal(requests.length,0);
 await a.type('101');assert.equal(a.input.value,'10/1');
 await a.type('10112026');assert.equal(a.input.value,'10/11/2026');assert.equal(a.status.textContent,'Saved');
 assert.equal(states.filter(item=>item.form===a.form).at(-1).dirty,false);
 await a.handlers.change();assert.equal(states.filter(item=>item.form===a.form).at(-1).dirty,false);
 assert.equal(b.input.value,'10/11/2026');assert.equal(b.material.dataset.returnArrivalComplete,'true');
 const count=requests.length;
 await a.type('09112026');assert.equal(requests.length,count);assert.match(a.message.textContent,/between/);
 await a.type('31112026');assert.equal(requests.length,count);assert.match(a.message.textContent,/valid date/);
 assert.equal(b.input.value,'10/11/2026');
 await a.type('31122026');assert.equal(a.status.textContent,'Saved');assert.equal(b.input.value,'31/12/2026');
 fail=true;await a.type('30122026');assert.equal(a.status.textContent,'Not saved');assert.equal(a.input.value,'30/12/2026');
 let prevented=false;listeners.beforeunload({preventDefault(){prevented=true;}});assert(prevented);
 fail=false;await a.handlers.change();assert.equal(a.status.textContent,'Saved');assert.equal(b.input.value,'30/12/2026');
 console.log('Return arrival: date masking, range/calendar validation, autosave, combined-session sync, retry and unsaved-change warning passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
