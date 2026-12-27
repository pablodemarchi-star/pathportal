const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(tag='div',text=''){Object.assign(this,{tag,textContent:text,children:[],dataset:{},attrs:{},handlers:{},scrollTop:0,open:false});}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}
 setAttribute(key,value){this.attrs[key]=value;}removeAttribute(key){delete this.attrs[key];delete this[key];}
 addEventListener(key,fn){this.handlers[key]=fn;}focus(){}showModal(){this.open=true;}close(){this.open=false;this.handlers.close?.();}
 walk(){return this.children.flatMap(node=>[node,...node.walk()]);}
 querySelectorAll(selector){return this.walk().filter(node=>selector.split(',').includes(node.tag));}
 set innerHTML(_){throw Error('Use safe DOM text');}
}
const dialog=new Node('dialog'),body=new Node(),feedback=new Node(),opener=new Node('button'),gate=new Node();
Object.assign(dialog.dataset,{summaryApi:'/summary',csrf:'csrf'});Object.assign(opener.dataset,{url:'/results/12',sessionId:'12'});
const nodes={};for(const key of ['#session-results-title','[data-results-context]','[data-results-progress]','[data-results-state]','[data-results-bundle]','[data-results-bundle-container]','[data-results-folder]','[data-results-bundle-reason]','[data-results-folder-reason]','[data-results-close]','[data-results-scroll]'])nodes[key]=new Node();
dialog.querySelector=selector=>selector==='[data-results-body]'?body:selector==='[data-results-feedback]'?feedback:nodes[selector];opener.querySelector=()=>gate;
const tableRow={dataset:{},querySelector:()=>new Node()};opener.closest=()=>tableRow;
let state={id:12,enabled:true,gate:'UNBLOCKED',name:'Results',date:'17/11/2026',rows:[],bundle_url:'',folder:'',status:'In progress',total:1,completed:1,management_modules:[],management_action:'',communication_department:'MANAGEMENT',communication_action:'Moderate',communication:{enabled:true,revision:1,signature:'group',sessions:[{id:12,name:'Session',date:'17/11/2026'}],moderated:false,released:false,completed:false,permissions:{moderate:false,release:true,notify:true},history:[],institutions:[{key:'school',name:'School',sessions:[{name:'Session',date:'17/11/2026'}],sent:false,message:'Results available'}],status:'Not started',can_complete:false}};
const calls=[],intervals=[],confirmations=[];let confirmAllowed=true;
vm.runInNewContext(fs.readFileSync('app/static/js/session_results.js','utf8'),{URLSearchParams,FormData,document:{hidden:false,querySelector:()=>dialog,querySelectorAll:()=>[opener],createElement:tag=>new Node(tag),createTextNode:text=>new Node('#text',text)},window:{location:{search:''},setInterval:fn=>intervals.push(fn),addEventListener(){},confirm:text=>{confirmations.push(text);return confirmAllowed;}},fetch:async(url,options)=>{
 calls.push({url,options});
 if(options.method==='POST'){
  assert.equal(url,'/results/12/communication');assert.equal(options.body.get('csrf_token'),'csrf');assert.equal(options.body.get('revision'),String(state.communication.revision));
  const flow=state.communication,action=options.body.get('action');flow.revision++;
  if(action==='release')flow.released=true;
  else if(action==='message_sent'){flow.institutions[0].sent=true;flow.can_complete=true;flow.status='In progress';}
  else if(action==='complete_notifications'){flow.completed=true;flow.status='Completed';state.status='Completed';}
  else if(action==='reopen_release'){assert.equal(options.body.get('confirmed'),'1');flow.released=false;flow.completed=false;flow.institutions[0].sent=false;flow.can_complete=false;flow.status='Not started';state.status='In progress';}
  else throw Error('Unexpected action '+action);
 }
 return {ok:true,redirected:false,json:async()=>url==='/summary'?{ok:true,summaries:[structuredClone(state)]}:{ok:true,state:structuredClone(state)}};
}});
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const card=title=>body.walk().find(node=>node.tag==='article'&&node.walk().some(child=>child.tag==='h4'&&child.textContent===title));
const complete=title=>card(title).walk().find(node=>node.tag==='button'&&node.textContent==='Mark as Completed');
(async()=>{
 opener.handlers.click();await settle();
 const titles=body.walk().filter(node=>node.tag==='h4').map(node=>node.textContent);assert.deepEqual(titles,['Results moderation','Results release','Institution notification']);
 assert(card('Results release').walk().some(node=>node.textContent==='Admin must release the exam session results and verify that they are visible in the institutions’ respective Sinapsis profiles.'));
 assert(complete('Results release').disabled);assert(complete('Institution notification').disabled);
 state.communication.moderated=true;await intervals[0]();await settle();
 assert(!complete('Results release').disabled);assert(complete('Institution notification').disabled);
 assert(card('Institution notification').walk().find(node=>node.tag==='button'&&node.textContent==='Copy message').disabled);
 complete('Results release').handlers.click();await settle();assert(state.communication.released);
 assert(!card('Institution notification').walk().find(node=>node.tag==='button'&&node.textContent==='Copy message').disabled);
 const sent=card('Institution notification').walk().find(node=>node.tag==='input');assert(!sent.disabled);sent.checked=true;sent.handlers.change();await settle();
 assert(!complete('Institution notification').disabled);complete('Institution notification').handlers.click();await settle();assert.equal(state.status,'Completed');
 confirmAllowed=false;card('Results release').walk().find(node=>node.tag==='input').handlers.change();await settle();assert(state.communication.released);
 confirmAllowed=true;card('Results release').walk().find(node=>node.tag==='input').handlers.change();await settle();assert(!state.communication.released);assert(state.communication.moderated);assert.equal(state.status,'In progress');assert(complete('Institution notification').disabled);assert(confirmations[0].includes('concatenated sessions'));
 state.communication.permissions.release=false;await intervals[0]();await settle();assert(complete('Results release').disabled);
 console.log('Results release UI: ordered cards, Admin gate, disabled notification controls, completion and confirmed reopening passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
