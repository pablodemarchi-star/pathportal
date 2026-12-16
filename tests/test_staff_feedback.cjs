const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
class Element {
  constructor(tag='div', text='') { this.tag=tag; this.textContent=text; this.children=[]; this.dataset={}; this.handlers={}; this.className=''; this.disabled=false; this.hidden=false; this.value=''; this.checked=false; this.scrollTop=0; this.classList={add:()=>{},remove:()=>{}}; }
  append(...nodes){for(const n of nodes){n.parent=this;this.children.push(n);}}
  replaceChildren(...nodes){this.children=[];this.append(...nodes);}
  setAttribute(key,value){this[key]=value;}
  addEventListener(key,handler){this.handlers[key]=handler;}
  focus(){this.focused=true;}
  showModal(){this.open=true;}
  close(){this.open=false;this.handlers.close?.();}
  matches(selector){
    if(selector==='[data-question]')return Boolean(this.dataset.question);
    if(selector.startsWith('[data-question='))return this.dataset.question===selector.match(/"([^"]+)"/)[1];
    if(selector.startsWith('.'))return this.className.split(' ').includes(selector.slice(1));
    if(selector==='input:checked')return this.tag==='input'&&this.checked;
    if(selector==='input:not(:disabled)')return this.tag==='input'&&!this.disabled;
    return this.tag===selector;
  }
  querySelectorAll(selector){const selectors=selector.split(',').map(s=>s.trim());const found=[];const visit=e=>{for(const child of e.children){if(selectors.some(s=>child.matches(s)))found.push(child);visit(child);}};visit(this);return found;}
  querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
  closest(selector){return this.matches(selector)?this:this.parent?.closest(selector);}
}
class FormData {constructor(){this.data={};} append(k,v){this.data[k]=v;}}
const source=fs.readFileSync('app/static/js/staff_feedback.js','utf8');
const scale=(key,number,skip)=>({key,number,text:key,kind:'scale',low:'Poor',high:'Excellent',skip});
function setup({named=false,revision=0,draft=null}={}){
  const nodes={};for(const selector of ['[data-feedback-body]','[data-feedback-error]','[data-feedback-next]','[data-feedback-back]','[data-feedback-step]','[data-feedback-saved]','[data-feedback-position]','[data-feedback-progress]','[data-feedback-close]'])nodes[selector]=new Element();
  const footer=new Element();footer.className='sf-footer';const progress=new Element();progress.className='sf-progress-area';
  const dialog=new Element('dialog');dialog.querySelector=s=>nodes[s]||({' .sf-footer':footer,'.sf-footer':footer,'.sf-progress-area':progress}[s]);
  const host=new Element();host.dataset={api:'/feedback',csrf:'csrf'};
  const open=new Element('button'),chip=new Element('span','Pending'),context=new Element();
  host.querySelector=s=>({'[data-feedback-open]':open,'[data-feedback-chip]':chip,'[data-feedback-context]':context}[s]);
  const form=new Element('form');form.dataset.feedbackBlocked='true';const invoiceInput=new Element('input'),upload=new Element('button'),gate=new Element();invoiceInput.disabled=true;upload.disabled=true;
  form.querySelector=s=>({'[data-staff-invoice-input]':invoiceInput,'[data-staff-invoice-submit]':upload,'[data-invoice-gate]':gate}[s]);
  const groups=[{number:1,title:'Experience',questions:[scale('experience','1.1')]},{number:2,title:'Modules',questions:[scale('modules','2.1','Not both modules')]},{number:3,title:'Tools',questions:[scale('tools','3.1')]},{number:7,title:'Suggestions',questions:[{key:'suggestion',number:'7.1',kind:'text',optional:true,text:'Suggestion'}]},
    {number:8,title:'Future',questions:[scale('overall','8.1'),{key:'continue_next_year',number:'8.2',kind:'choice',choices:['Yes','No'],text:'Continue?',identified_only:true},{key:'explore_roles',number:'8.3',kind:'choice',choices:['Yes','No'],text:'Explore?',identified_only:true},{key:'roles',number:'8.4',kind:'multi',choices:['Other (not listed above)'],text:'Roles',condition:'explore_roles',identified_only:true},{key:'other_role',number:'',kind:'text',text:'Specify',condition:'roles',identified_only:true}]}];
  const state={completed:false,available:true,invoice_allowed:false,revision,groups,values:{identity_mode:named?'profile':'anonymous',experience:8,modules:7,tools:9,overall:8,continue_next_year:'Yes',explore_roles:'No'}};
  const storage=new Map(draft?[['path-staff-feedback:/feedback',JSON.stringify(draft)]]:[]),requests=[];
  const document={activeElement:null,body:new Element(),createElement:tag=>new Element(tag),createTextNode:text=>new Element('text',text),querySelector:s=>({'[data-staff-feedback]':host,'[data-feedback-dialog]':dialog,'[data-staff-invoice-form]':form}[s])};
  const fetch=async(url,options={})=>{requests.push(options);return {ok:true,json:async()=>options.method==='POST'?{ok:true,message:'Thank you for your feedback'}:{ok:true,state,intro:'Introduction',scale_intro:'Choose ratings'}};};
  vm.runInNewContext(source,{document,fetch,localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},FormData});
  return {open,chip,context,dialog,nodes,body:nodes['[data-feedback-body]'],next:nodes['[data-feedback-next]'],back:nodes['[data-feedback-back]'],storage,requests,form,upload,invoiceInput,state};
}
(async()=>{
  const unselected=setup();delete unselected.state.values.identity_mode;await unselected.open.handlers.click();
  assert.ok(unselected.body.querySelector('[data-question="identity_mode"]'));
  assert.ok(unselected.body.querySelector('[data-question="identity_mode"]').querySelectorAll('input').every(input=>!input.checked));
  assert.equal(unselected.body.querySelector('[data-question="experience"]').disabled,true);
  assert.match(unselected.body.querySelector('[data-question="experience"]').className,/is-locked/);
  const intro=unselected.body.querySelector('.sf-scale-intro');assert.equal(intro.parent,unselected.body);
  const firstGroup=unselected.body.children[unselected.body.children.indexOf(intro)+1];
  assert.equal(firstGroup.children[0].tag,'h3');assert.equal(firstGroup.children[1].dataset.question,'experience');
  assert.ok(unselected.body.children.findIndex(e=>e.className==='sf-feedback-note')<unselected.body.children.indexOf(intro));
  await unselected.next.handlers.click();assert.match(unselected.nodes['[data-feedback-error]'].textContent,/choose anonymous feedback/);
  const radio=unselected.body.querySelector('[data-question="identity_mode"]').querySelectorAll('input')[0];radio.checked=true;radio.handlers.change();
  assert.equal(unselected.body.querySelector('[data-question="experience"]').disabled,false);
  await unselected.next.handlers.click();assert.match(unselected.nodes['[data-feedback-step]'].textContent,/Step 2/);
  const p=setup();await p.open.handlers.click();assert.equal(p.dialog.open,true);assert.match(p.nodes['[data-feedback-step]'].textContent,/Step 1 of 4/);
  const skip=p.body.querySelector('[data-question="modules"]').querySelectorAll('input').find(i=>i.type==='checkbox');skip.checked=true;skip.handlers.change();
  assert.ok(p.body.querySelector('[data-question="modules"]').querySelectorAll('input').filter(i=>i.type==='radio').every(i=>i.disabled));
  await p.next.handlers.click();await p.next.handlers.click();await p.next.handlers.click();
  assert.equal(p.body.querySelector('[data-question="continue_next_year"]').disabled,true);
  assert.equal(p.body.querySelector('[data-question="explore_roles"]').disabled,true);
  assert.equal(p.body.querySelector('[data-question="roles"]'),null);
  await p.next.handlers.click();assert.equal(p.chip.textContent,'Completed');assert.equal(p.upload.disabled,false);assert.equal(p.invoiceInput.disabled,false);assert.equal(p.storage.size,0);
  assert.equal(p.body.querySelector('[data-question="overall"]'),null,'Submitted answers are removed from the visible modal');
  const posted=JSON.parse(p.requests.at(-1).body.data.answers);assert.equal(posted.modules,'not_applicable');
  const identified=setup({named:true});await identified.open.handlers.click();for(let i=0;i<3;i++)await identified.next.handlers.click();
  assert.equal(identified.body.querySelector('[data-question="explore_roles"]').disabled,false);
  const yes=identified.body.querySelector('[data-question="explore_roles"]').querySelectorAll('input')[0];yes.checked=true;yes.handlers.change();
  assert.ok(identified.body.querySelector('[data-question="roles"]'));
  await identified.next.handlers.click();assert.match(identified.nodes['[data-feedback-error]'].textContent,/8.4/);
  const other=identified.body.querySelector('[data-question="roles"]').querySelector('input');other.checked=true;other.handlers.change();
  assert.ok(identified.body.querySelector('[data-question="other_role"]'));
  await identified.next.handlers.click();assert.match(identified.nodes['[data-feedback-error]'].textContent,/specify the other role/);
  const text=identified.body.querySelector('[data-question="other_role"]').querySelector('textarea');text.value='Mentoring';text.handlers.input();
  await identified.next.handlers.click();assert.equal(identified.chip.textContent,'Completed');
  const reopened=setup({revision:2,draft:{revision:0,values:{experience:1}}});await reopened.open.handlers.click();
  assert.equal(reopened.body.querySelector('[data-question="experience"]').querySelectorAll('input').find(i=>i.checked).value,'8','Old drafts cannot overwrite reopened server values');
  reopened.nodes['[data-feedback-close]'].handlers.click();assert.equal(reopened.dialog.open,false);assert.equal(reopened.storage.size,1);
  console.log('Staff feedback: steps, skipped ratings, anonymous restrictions, conditional roles, validation, completion, invoice unlock and draft revisions passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
