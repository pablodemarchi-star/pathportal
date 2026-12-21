const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
class Element {
  constructor(value='') { this.value=value; this.dataset={}; this.handlers={}; this.hidden=false; this.disabled=false; }
  addEventListener(event, fn) { this.handlers[event]=fn; }
  setAttribute(key,value) { this[key]=value; }
  focus() { this.focused=true; }
  showModal() { this.open=true; }
  close() { this.open=false; }
}
function setup(fail=false) {
  const text=new Element('A reflection'), rating=new Element(''); text.name='comments';rating.name='rating';rating.dataset.kind='scale';
  const sections=[new Element(), new Element()]; sections.forEach((s,i)=>{s.querySelectorAll=()=>[i ? rating : text];s.querySelector=()=>new Element();});
  const radio=new Element('8');radio.dataset.rating='rating';
  const clear=new Element();clear.dataset.clearRating='rating';
  const nav=[new Element(), new Element()], buttons=[new Element(),new Element(),new Element()];
  const nodes={};
  for(const key of ['[data-progress-label]','[data-progress]','[data-save-state]','[data-cancel]','[data-save]','[data-error]','[data-confirm]','[data-no]','[data-yes]','[data-confirm-text]','[data-section-status="0"]','[data-section-status="1"]']) nodes[key]=new Element();
  const form=new Element();form.querySelector=s=>nodes[s];form.querySelectorAll=s=>({'textarea[name], input[data-kind="scale"]':[text,rating],'[data-section]':sections,'[data-section-nav]':nav,'.tf-save-actions button':buttons,'[data-rating]':[radio],'[data-clear-rating]':[clear]}[s]);
  const document={querySelector:s=>s==='[data-senior-form]' ? form : nodes[s],getElementById:()=>({textContent:JSON.stringify({api:'/api',csrf:'csrf',revision:3,exit:'/journey'})})};
  const requests=[],destinations=[];
  class FormData {constructor(){this.data={};}set(k,v){this.data[k]=v;}}
  const fetch=async(url,options)=>{requests.push(options.body.data);return {ok:!fail,json:async()=>fail?{ok:false,error:'Try again'}:{ok:true,revision:4}};};
  vm.runInNewContext(fs.readFileSync('app/static/js/senior_feedback.js','utf8'),{document,FormData,fetch,window:{location:{assign:path=>destinations.push(path),replace:path=>destinations.push(path)}}});
  return {form,nodes,text,rating,radio,clear,requests,destinations,sections,nav,buttons};
}
(async()=>{
  const p=setup();
  p.form.handlers.input();assert.equal(p.requests.length,0,'Typing must never save automatically');
  p.nav[1].handlers.click();assert.equal(p.sections[0].hidden,true);assert.equal(p.sections[1].hidden,false);assert.equal(p.requests.length,0);
  p.nodes['[data-cancel]'].handlers.click();assert.deepEqual(p.destinations,['/journey']);assert.equal(p.requests.length,0);
  const saved=setup();await saved.nodes['[data-save]'].handlers.click();assert.equal(saved.requests[0].action,'save');assert.equal(saved.requests[0].revision,'3');assert.equal(JSON.parse(saved.requests[0].answers).comments,'A reflection');
  const scored=setup();scored.radio.handlers.input();scored.form.handlers.input();assert.equal(scored.rating.value,'8');assert.equal(scored.requests.length,0);await scored.nodes['[data-save]'].handlers.click();assert.equal(JSON.parse(scored.requests[0].answers).rating,8);
  const cleared=setup();cleared.radio.handlers.input();cleared.clear.handlers.click();assert.equal(cleared.rating.value,'');assert.equal(cleared.radio.checked,false);assert.equal(cleared.requests.length,0);await cleared.nodes['[data-save]'].handlers.click();assert.equal(JSON.parse(cleared.requests[0].answers).rating,undefined);
  const submit=setup();submit.form.handlers.submit({preventDefault(){}});assert.equal(submit.requests.length,0);assert.equal(submit.nodes['[data-confirm]'].open,true);assert.match(submit.nodes['[data-confirm-text]'].textContent,/1 questions have not been answered/);
  submit.nodes['[data-no]'].handlers.click();assert.equal(submit.requests.length,0);
  submit.form.handlers.submit({preventDefault(){}});submit.nodes['[data-yes]'].handlers.click();await new Promise(resolve=>setImmediate(resolve));assert.equal(submit.requests[0].action,'submit');assert.equal(submit.requests[0].confirm_incomplete,'1');assert.deepEqual(submit.destinations,['/journey']);
  const failure=setup(true);await failure.nodes['[data-save]'].handlers.click();assert.equal(failure.nodes['[data-error]'].textContent,'Try again');assert.equal(failure.destinations.length,0);assert.ok(failure.buttons.every(b=>!b.disabled));assert.equal(failure.text.value,'A reflection');
  console.log('Senior feedback: manual saves, cancel, navigation, incomplete confirmation and failed-save recovery passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
