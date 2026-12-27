const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node {
 constructor(tag='div',text=''){Object.assign(this,{tag,textContent:text,children:[],dataset:{},attrs:{},handlers:{},scrollTop:0,open:false});}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}
 setAttribute(key,value){this.attrs[key]=value;}removeAttribute(key){delete this.attrs[key];delete this[key];}
 addEventListener(key,fn){this.handlers[key]=fn;}click(){this.handlers.click?.();}focus(){}showModal(){this.open=true;}close(){this.open=false;this.handlers.close?.();}
 walk(){return this.children.flatMap(node=>[node,...node.walk()]);}
 querySelectorAll(selector){return this.walk().filter(node=>selector.split(',').includes(node.tag));}
 set innerHTML(_){throw Error('Use safe DOM text');}
}
const dialog=new Node('dialog'),body=new Node(),feedback=new Node(),opener=new Node('button'),gate=new Node();
Object.assign(dialog.dataset,{summaryApi:'/summary?tower=online',csrf:'csrf'});Object.assign(opener.dataset,{url:'/results/12',sessionId:'12',onlineResults:'1'});
const nodes={};for(const key of ['#session-results-title','[data-results-context]','[data-results-progress]','[data-results-state]','[data-results-bundle]','[data-results-bundle-container]','[data-results-folder]','[data-results-bundle-reason]','[data-results-folder-reason]','[data-results-close]','[data-results-scroll]'])nodes[key]=new Node();
dialog.querySelector=selector=>selector==='[data-results-body]'?body:selector==='[data-results-feedback]'?feedback:nodes[selector];opener.querySelector=()=>gate;
const actionNode=new Node(),communicationNode=new Node(),tableRow={dataset:{},querySelector:selector=>selector==='[data-results-marking-action]'?actionNode:selector==='[data-results-communication-action]'?communicationNode:new Node()};opener.closest=()=>tableRow;
let state={id:12,online:true,enabled:true,gate:'SEMI-UNBLOCKED',name:'Online <script>',date:'17/11/2026',rows:[],bundle_url:'',folder:'',status:'Pending',total:1,completed:0,management_modules:['All modules'],management_action:'Complete marking and upload results to Sinapsis.',communication_department:'',communication_action:'',marking:{status:'Pending',revision:0,can_edit:true,history:[]},communication:{enabled:false,revision:0,signature:'group',sessions:[{id:12,name:'Online',date:'17/11/2026'}],moderated:false,completed:false,permissions:{moderate:true,notify:false},history:[],institutions:[],status:'Not started',can_complete:false}};
let confirmAllowed=true;const calls=[],intervals=[],confirmations=[];
vm.runInNewContext(fs.readFileSync('app/static/js/session_results.js','utf8'),{URLSearchParams,FormData,document:{hidden:false,querySelector:()=>dialog,querySelectorAll:()=>[opener],createElement:tag=>new Node(tag),createTextNode:text=>new Node('#text',text)},window:{location:{search:'?open_results=12'},setInterval:fn=>intervals.push(fn),addEventListener(){},confirm:text=>{confirmations.push(text);return confirmAllowed;}},fetch:async(url,options)=>{
 calls.push({url,options});
 if(options.method==='POST'){
  assert.equal(url,'/results/12/marking');assert.equal(options.body.get('csrf_token'),'csrf');assert.equal(options.body.get('revision'),String(state.marking.revision));
  state.marking.status=options.body.get('status');state.marking.revision++;state.status=state.marking.status;
  const done=state.marking.status==='Completed';state.completed=Number(done);state.management_modules=done?[]:['All modules'];state.communication.enabled=done;state.communication_department=done?'MANAGEMENT':'';state.communication_action=done?'Start results moderation':'';
 }
 return {ok:true,redirected:false,json:async()=>url.startsWith('/summary')?{ok:true,summaries:[structuredClone(state)]}:{ok:true,state:structuredClone(state)}};
}});
const settle=()=>new Promise(resolve=>setImmediate(resolve)),select=()=>body.walk().find(node=>node.tag==='select');
(async()=>{
 await settle();assert(dialog.open,'My actions deep link opens Results while Pending');
 assert(nodes['[data-results-bundle-container]'].hidden);assert.equal(nodes['[data-results-folder-reason]'].textContent,'Digitalised exams folder not configured');
 assert(body.walk().some(node=>node.textContent==='1. Marking'));assert(!body.walk().some(node=>node.textContent==='No exam results have been configured for this session.'));
 assert.equal(select().value,'Pending');assert(!select().disabled);assert.equal(tableRow.dataset.resultsMarkingDue,'1');
 const moderationButton=body.walk().find(node=>node.tag==='button'&&node.textContent==='Mark as Completed');assert(moderationButton.disabled);
 select().value='In progress';select().handlers.change();await settle();assert.equal(state.marking.status,'In progress');assert.equal(tableRow.dataset.resultsMarkingDue,'1');
 state.folder='https://drive.google.com/folder';await intervals[0]();await settle();assert.equal(nodes['[data-results-folder]'].href,state.folder);
 select().value='Completed';select().handlers.change();await settle();assert.equal(state.marking.status,'Completed');assert.equal(tableRow.dataset.resultsMarkingDue,'0');assert.equal(tableRow.dataset.resultsCommunicationDepartment,'MANAGEMENT');
 confirmAllowed=false;select().value='Pending';select().handlers.change();await settle();assert.equal(state.marking.status,'Completed');assert(confirmations[0].includes('concatenated sessions'));
 confirmAllowed=true;select().value='Pending';select().handlers.change();await settle();assert.equal(state.marking.status,'Pending');assert.equal(calls.filter(call=>call.options.method==='POST').at(-1).options.body.get('confirmed'),'1');assert.equal(tableRow.dataset.resultsMarkingDue,'1');
 state.marking.can_edit=false;await intervals[0]();await settle();assert(select().disabled);
 console.log('Online Results UI: Pending deep link, Management marking, safe text, folder state, permissions, live actions and confirmed reopening passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
