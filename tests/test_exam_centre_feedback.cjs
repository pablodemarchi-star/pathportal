const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const classList = () => ({toggle() {}});
const keys=['organisation','candidate_experience','communication','overall'];
const copy={questions:keys.map(key=>({key})),submitted:'Submitted',available:'Available',unavailable:'Exam day only',open:'Open',invalid_score:'Choose a score',missing_comment:'Explain',missing:'Missing required answers',too_long:'Too long',submit:'Submit',submitting:'Sending',thanks:'Thank you',locked:'Locked'};
const fields=[];
const errors={};
const makeInput=(name,type,value='')=>({name,type,value,checked:false,disabled:false,handlers:{},setAttribute(){},focus(){},closest:()=>({scrollIntoView(){}}),addEventListener(event,fn){this.handlers[event]=fn;}});
const questions=keys.map(key=>{
  const radios=Array.from({length:10},(_,i)=>makeInput(key+'_score','radio',String(i+1)));
  const comment=makeInput(key+'_comment','textarea');
  const conditional={querySelector:()=>comment,hidden:true};
  fields.push(...radios,comment);
  for(const name of [key+'_score',key+'_comment'])errors[name]={dataset:{errorFor:name},hidden:true};
  return {radios,comment,conditional,querySelector(selector){
    if(selector==='input:checked')return radios.find(r=>r.checked);
    if(selector==='[data-feedback-conditional]')return conditional;
    if(selector.startsWith('[data-error-for='))return errors[comment.name];
  }};
});
const message={},submit={},institutionId={},institutionTitle={};let institution=null;
const form={action:'/submit',handlers:{},querySelector(selector){
  if(selector==='[data-feedback-institution-id]')return institutionId;
  if(selector==='[data-feedback-institution-title]')return institutionTitle;
  if(selector==='[data-feedback-message]')return message;
  if(selector==='[type="submit"]')return submit;
  const name=selector.match(/name="([^"]+)"/)?.[1];
  return fields.find(input=>input.name===name && (!selector.endsWith(':checked') || input.checked));
},querySelectorAll(selector){
  if(selector==='input[type="radio"], textarea')return fields;
  if(selector==='[data-feedback-question]')return questions;
  if(selector==='[data-error-for]')return Object.values(errors);
  if(selector==='textarea')return fields.filter(input=>input.type==='textarea');
},addEventListener(event,fn){this.handlers[event]=fn;}};
const dialog={open:false,querySelector:()=>form,querySelectorAll:()=>[],addEventListener(){},showModal(){this.open=true;},close(){this.open=false;}};
const opener={handlers:{},addEventListener(event,fn){this.handlers[event]=fn;}};
const badge={classList:classList()},thanks={hidden:true};
const opening=Date.parse('2026-11-13T00:00:00-03:00');let now=opening;
const root={dataset:{copy:JSON.stringify(copy),opensAt:'2026-11-13T00:00:00-03:00',submitted:'false',preview:'false',draftKey:'session-1'},querySelector: selector=>({'[data-feedback-institution]':institution,'[data-centre-feedback-open]':opener,'[data-feedback-status]':badge,'[data-feedback-thanks]':thanks,'dialog':dialog}[selector])};
const storage=new Map();let sent=0;
vm.runInNewContext(fs.readFileSync('app/static/js/exam_centre_feedback.js','utf8'),{
  document:{querySelectorAll:()=>[root],addEventListener(){}},window:{addEventListener(){}},
  Date:{parse:Date.parse,now:()=>now},setTimeout(){},sessionStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)},
  FormData:class {},fetch:async()=>{sent++;return {ok:true,status:200,json:async()=>({ok:true,message:'Thank you'})};}
});
(async()=>{
  assert.equal(opener.disabled,false);
  assert.ok(fields.filter(input=>input.type==='radio').every(input=>!input.checked));
  await form.handlers.submit({preventDefault(){}});
  assert.equal(sent,0);
  assert.equal(errors.organisation_score.hidden,false);
  const choose=(index,score)=>{
    const question=questions[index];
    question.radios.forEach(r=>{r.checked=r.value===String(score);});
    question.radios[score-1].handlers.change();
  };
  choose(0,7);
  assert.equal(questions[0].conditional.hidden,false);
  assert.equal(questions[0].comment.required,true);
  questions[0].comment.value='Please improve timing';
  questions[0].comment.handlers.input();
  choose(0,8);
  assert.equal(questions[0].conditional.hidden,true);
  assert.equal(questions[0].comment.disabled,true);
  assert.equal(questions[0].comment.value,'Please improve timing');
  choose(0,6);
  assert.equal(questions[0].comment.value,'Please improve timing');
  assert.equal(questions[0].comment.required,true);
  assert.equal(JSON.parse(storage.get('session-1')).organisation_comment,'Please improve timing');
  for(let i=1;i<4;i++)choose(i,8);
  await form.handlers.submit({preventDefault(){}});
  assert.equal(sent,1);
  assert.equal(root.dataset.submitted,'true');
  assert.equal(opener.disabled,true);
  assert.equal(thanks.hidden,false);
  assert.equal(storage.has('session-1'),false);
  // External institutions share one original form, with separate drafts and one response each.
  institution={value:'',options:[{value:'',textContent:'Choose'},{value:'1',textContent:'North Institute'},{value:'2',textContent:'South Institute'}],handlers:{},get selectedOptions(){return this.options.filter(option=>option.value===this.value);},addEventListener(event,fn){this.handlers[event]=fn;}};
  root.dataset.submitted='false';root.dataset.draftKey='external-session';fields.forEach(input=>{input.checked=false;input.value=input.type==='radio'?input.value:'';});
  vm.runInNewContext(fs.readFileSync('app/static/js/exam_centre_feedback.js','utf8'),{
    document:{querySelectorAll:()=>[root],addEventListener(){}},window:{addEventListener(){}},Date:{parse:Date.parse,now:()=>now},setTimeout(){},sessionStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)},FormData:class {},fetch:async()=>{sent++;return{ok:true,status:200,json:async()=>({ok:true,message:'Thank you'})};}
  });
  assert(opener.disabled);institution.value='1';institution.handlers.change();assert(!opener.disabled);assert.equal(institutionId.value,'1');assert.equal(institutionTitle.textContent,'North Institute');choose(0,7);questions[0].comment.value='North comments';questions[0].comment.handlers.input();
  institution.value='2';institution.handlers.change();assert.equal(questions[0].comment.value,'');choose(0,8);
  institution.value='1';institution.handlers.change();assert(questions[0].radios[6].checked);assert.equal(questions[0].comment.value,'North comments');
  for(let i=1;i<4;i++)choose(i,8);await form.handlers.submit({preventDefault(){}});assert.equal(sent,2);assert(institution.options[1].disabled);assert.equal(root.dataset.submitted,'false');assert(opener.disabled);assert(!storage.has('external-session-1'));
  institution.value='2';institution.handlers.change();for(let i=0;i<4;i++)choose(i,8);await form.handlers.submit({preventDefault(){}});assert.equal(sent,3);assert(institution.options[2].disabled);assert.equal(root.dataset.submitted,'true');assert(opener.disabled);
  // Reopening loads authoritative saved answers after expiry and consumes the grant on send.
  institution=null;root.dataset.submitted='false';root.dataset.reopened='true';root.dataset.feedbackStateUrl='/feedback';root.dataset.reopenings='{}';
  now=opening+10*86400000;
  form.append=input=>fields.push(input);
  vm.runInNewContext(fs.readFileSync('app/static/js/exam_centre_feedback.js','utf8'),{
    document:{querySelectorAll:()=>[root],addEventListener(){},createElement:()=>({})},window:{location:{origin:'https://portal.test'},addEventListener(){}},URL,
    Date:{parse:Date.parse,now:()=>now},setTimeout(){},sessionStorage:{getItem:()=>null,removeItem(){},setItem(){}},FormData:class {},
    fetch:async(url,options)=>({ok:true,status:200,json:async()=>options.method==='POST'?{ok:true,message:'Updated'}:{ok:true,reopened:true,submitted:true,access_revision:'3',values:{organisation_score:'6',organisation_comment:'Saved explanation'}}})
  });
  assert(!opener.disabled);await opener.handlers.click();assert(dialog.open);assert(questions[0].radios[5].checked);assert.equal(questions[0].comment.value,'Saved explanation');assert(!questions[0].conditional.hidden);
  assert.equal(fields.find(input=>input.name==='_access_revision').value,'3');
  await form.handlers.submit({preventDefault(){}});assert.equal(root.dataset.reopened,'false');assert(opener.disabled);assert(!dialog.open);
  for(const duration of [86400000,4*86400000]){
    const opening=Date.parse('2026-12-08T00:00:00-03:00'),closing=opening+duration,events={};let clock=opening-1,nextTimer;
    const control={},chip={classList:classList()},popup={open:false,querySelector:()=>null,close(){this.open=false;}};
    const windowRoot={dataset:{copy:JSON.stringify({...copy,closed:'Submission period closed'}),opensAt:new Date(opening).toISOString(),closesAt:new Date(closing).toISOString(),submitted:'false',preview:'false'},querySelector:key=>({'[data-centre-feedback-open]':control,'[data-feedback-status]':chip,'[data-feedback-thanks]':{},dialog:popup}[key])};
    vm.runInNewContext(fs.readFileSync('app/static/js/exam_centre_feedback.js','utf8'),{document:{querySelectorAll:()=>[windowRoot],addEventListener(){}},window:{addEventListener:(key,fn)=>events[key]=fn},Date:{parse:Date.parse,now:()=>clock},setTimeout:fn=>nextTimer=fn});
    assert(control.disabled);clock=opening;events.focus();assert(!control.disabled);clock=closing-1;events.focus();assert(!control.disabled);popup.open=true;clock=closing;nextTimer();assert(control.disabled);assert.equal(chip.textContent,'Submission period closed');assert(!popup.open);
  }
  console.log('Institution feedback: unselected ratings, inline validation, conditional text retention, draft persistence and submission lock passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
