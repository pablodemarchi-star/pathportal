const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node {
 constructor(tag='div',text=''){this.tag=tag;this.textContent=text;this.children=[];this.dataset={};this.attrs={};this.handlers={};this.scrollTop=0;this.open=false;}
 append(...items){this.children.push(...items);}replaceChildren(...items){this.children=items;}
 setAttribute(k,v){this.attrs[k]=v;}removeAttribute(k){delete this.attrs[k];delete this[k];}
 addEventListener(k,fn){this.handlers[k]=fn;}focus(){this.focused=true;}
 showModal(){this.open=true;}close(){this.open=false;this.handlers.close?.();}
 getBoundingClientRect(){return {left:0,right:100,top:0,bottom:100};}
 walk(){return this.children.flatMap(child=>[child,...child.walk()]);}
 set innerHTML(value){throw Error('Results must render data as text');}
}
const dialog=new Node('dialog'),body=new Node(),feedback=new Node(),opener=new Node('button');opener.dataset.url='/results/12';opener.dataset.sessionId='12';dialog.dataset.summaryApi='/results-summary';const gate=new Node();opener.querySelector=()=>gate;
const nodes={};for(const key of ['#session-results-title','[data-results-context]','[data-results-progress]','[data-results-state]','[data-results-bundle]','[data-results-folder]','[data-results-bundle-reason]','[data-results-folder-reason]','[data-results-close]','[data-results-scroll]'])nodes[key]=new Node();
dialog.querySelector=s=>s==='[data-results-body]'?body:s==='[data-results-feedback]'?feedback:nodes[s];
const rowNodes={};for(const key of ['[data-results-marking-action]','[data-results-summary]','[data-results-status]'])rowNodes[key]=new Node();
const tableRow={dataset:{},querySelector:s=>rowNodes[s]};opener.closest=()=>tableRow;
const actions={title:'NEXT ACTION',lead:'Start digitising.',detail:'',lead_first:true,owner:'company'};
let state={id:12,enabled:true,gate:'SEMI-UNBLOCKED',name:'Session <img src=x>',date:'18/11/2026',rows:[{module:'Reading and Writing',marking_status:'In progress',status:'Pending',marking:[],results:[],action:actions}],completed:0,total:1,status:'Pending',bundle_url:'/bundle/1',folder:'https://drive.google.com/folder',management_modules:[],management_action:''};
let fail=false,syncs=0;const calls=[],intervals=[],events={};
vm.runInNewContext(fs.readFileSync('app/static/js/session_results.js','utf8'),{URLSearchParams,document:{hidden:false,querySelector:s=>dialog,querySelectorAll:()=>[opener],createElement:tag=>new Node(tag),createTextNode:text=>new Node('#text',text)},window:{location:{search:''},setInterval:fn=>intervals.push(fn),addEventListener:(k,fn)=>events[k]=fn,syncPostActionDepartments:()=>syncs++},fetch:async(url,options)=>{calls.push({url,options});return {ok:!fail,redirected:false,json:async()=>fail?{ok:false,error:'Try again'}:url==='/results-summary'?{ok:true,summaries:[structuredClone(state)]}:{ok:true,state:structuredClone(state)}};}});
const settle=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 opener.handlers.click();await settle();assert(dialog.open);assert.equal(nodes['#session-results-title'].textContent,'Session <img src=x>');
 assert.equal(nodes['[data-results-bundle]'].href,'/bundle/1');assert.equal(nodes['[data-results-folder]'].attrs['aria-disabled'],'false');
 assert(body.walk().some(n=>n.textContent==='Marking record'));assert(body.walk().some(n=>n.textContent==='Results record'));
 assert(!body.walk().some(n=>['input','select','textarea'].includes(n.tag)));assert.equal(nodes['[data-results-progress]'].textContent,'0/1 results completed');
 state.rows[0].marking_status='Partially completed';state.management_modules=['Reading and Writing'];state.management_action='Proceed with open-ended task marking: Reading and Writing';state.rows[0].action={...actions,owner:'MANAGEMENT',lead:'Management must now proceed with marking the open-ended tasks.'};
 await intervals[0]();await settle();assert.equal(tableRow.dataset.resultsMarkingDue,'1');assert(rowNodes['[data-results-marking-action]'].textContent.includes('Reading and Writing'));assert(syncs>=2);
 state.folder='';await intervals[0]();await settle();
 assert.equal(nodes['[data-results-folder]'].attrs['aria-disabled'],'true');assert.equal(nodes['[data-results-folder-reason]'].textContent,'Digitalised exams folder not configured');
 fail=true;await intervals[0]();await settle();assert.equal(feedback.textContent,'Try again');fail=false;
 state.rows=[];state.total=0;state.bundle_url='';state.management_modules=[];state.enabled=false;state.gate='BLOCKED';
 await intervals[0]();await settle();assert(!dialog.open);assert(opener.disabled);assert.equal(gate.textContent,'BLOCKED');
 const blockedCalls=calls.length;opener.handlers.click();await settle();assert.equal(calls.length,blockedCalls,'Disabled Results cannot open or fetch the modal');
 state.enabled=true;state.gate='SEMI-UNBLOCKED';state.status='Completed';state.completed=2;state.total=2;
 await intervals[0]();await settle();assert(!opener.disabled);assert.equal(gate.textContent,'SEMI-UNBLOCKED');assert(!dialog.open,'Background refresh enables the block without opening it');
 state.enabled=false;state.gate='BLOCKED';state.status='Pending';await intervals[0]();await settle();assert(opener.disabled);
 assert(calls.every(call=>call.options.cache==='no-store'&&!call.options.body));
 console.log('Results UI: read-only records, safe labels, links, empty/disabled states, live Management action sync and retry passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
