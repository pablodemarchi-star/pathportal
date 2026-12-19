const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node {
 constructor(tag='div'){this.tag=tag;this.children=[];this.handlers={};this.attrs={};this.dataset={};this.open=false;this.focused=0;this.classNames=new Set();this.classList={add:v=>this.classNames.add(v),remove:v=>this.classNames.delete(v)};}
 append(...children){this.children.push(...children);}replaceChildren(...children){this.children=children;}
 setAttribute(key,value){this.attrs[key]=value;}removeAttribute(key){delete this.attrs[key];}
 addEventListener(name,handler){this.handlers[name]=handler;}querySelector(selector){return this.nodes[selector];}
 showModal(){this.open=true;}close(){this.open=false;this.handlers.close?.();}focus(){this.focused++;}
 getBoundingClientRect(){return{left:0,right:100,top:0,bottom:100};}
 walk(){return this.children.flatMap(child=>[child,...child.walk()]);}
 set innerHTML(value){throw new Error('Summary must render destination labels as text, never HTML');}
}
const root=new Node('dialog'),body=new Node(),status=new Node(),refresh=new Node('button'),close=new Node('button'),opener=new Node('button');
root.dataset.url='/summary';root.nodes={'[data-rescheduling-summary-body]':body,'[data-rescheduling-summary-status]':status,'[data-rescheduling-summary-refresh]':refresh,'[data-rescheduling-summary-close]':close};
const events={},intervals=[],calls=[];
let fail=false,redirected=false;
let data={ok:true,destination_count:1,groups:[{name:'Rescheduled <img onerror=alert(1)>',date:'2026-12-26',format:'Online',date_pending:false,total:2,
 modules:['Listening and speaking','Reading and writing'],levels:[{level:'B2 Competency',module_counts:{'Listening and speaking':1,'Reading and writing':2},total:2}],module_totals:{'Listening and speaking':1,'Reading and writing':2}}]};
const context={document:{hidden:false,querySelector:selector=>selector==='[data-rescheduling-summary]'?root:null,createElement:tag=>new Node(tag),addEventListener:(name,fn)=>events[name]=fn},
 window:{setInterval:fn=>intervals.push(fn),addEventListener:(name,fn)=>events['window:'+name]=fn},
 fetch:async(url,options)=>{calls.push({url,options});return{ok:!fail,redirected,json:async()=>structuredClone(data)};}};
vm.runInNewContext(fs.readFileSync('app/static/js/attendance_rescheduling_summary.js','utf8'),context);
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const texts=()=>body.walk().map(node=>node.textContent);
(async()=>{
 events.click({target:{closest:()=>opener}});await settle();
 assert(root.open);assert.equal(calls.length,1);assert.equal(calls[0].options.method,'GET');assert.equal(calls[0].options.cache,'no-store');assert.equal(calls[0].options.body,undefined);
 for(const wanted of ['Rescheduled <img onerror=alert(1)>','26/12/2026 · Online','Listening and Speaking','Reading and Writing','Destination total','B2 Competency'])assert(texts().includes(wanted));
 assert.equal(body.walk().find(node=>node.tag==='tfoot').walk().filter(node=>node.tag==='td').at(-1).textContent,'2');
 fail=true;refresh.handlers.click();await settle();assert(status.classNames.has('is-error'));assert(texts().includes('B2 Competency'));assert(!refresh.disabled);
 fail=false;data.groups[0].date='';data.groups[0].date_pending=true;refresh.handlers.click();await settle();assert(texts().includes('Date to be confirmed · Online'));assert(!status.classNames.has('is-error'));
 data={ok:true,destination_count:0,groups:[]};refresh.handlers.click();await settle();assert(texts().includes('No candidates with Confirmed justifications.'));
 close.handlers.click();assert(!root.open);assert(opener.focused>0);const count=calls.length;intervals[0]();await settle();assert.equal(calls.length,count);
 redirected=true;events.click({target:{closest:()=>opener}});await settle();assert(status.textContent.includes('session has expired'));
 assert(calls.every(call=>call.options.method==='GET'&&!call.options.body));
 console.log('Consolidated rescheduling UI: global GET-only requests, unique totals, literal labels, tentative dates, empty state, refresh/retry, session expiry and close passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
