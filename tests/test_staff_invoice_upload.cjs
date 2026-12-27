const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const events=()=>({listeners:{},addEventListener(type,fn){this.listeners[type]=fn;}});
const input={...events(),files:[]};Object.defineProperty(input,'value',{set(value){if(value==='')this.files=[];}});
const zone={...events(),classList:{add(){},remove(){}},contains:()=>false};
const selected={},filename={},error={},button={textContent:'Upload invoice',dataset:{}},remove=events(),csrf={value:'stale-token'};
const nodes={'[data-staff-invoice-input]':input,'[data-staff-invoice-dropzone]':zone,'[data-staff-invoice-selected]':selected,
 '[data-staff-invoice-filename]':filename,'[data-staff-invoice-error]':error,'[data-staff-invoice-submit]':button,'[data-staff-invoice-remove]':remove,'[name="csrf_token"]':csrf};
let submitted=0,fail=false;const calls=[];
const form={...events(),dataset:{feedbackBlocked:'false',csrfUrl:'/my-exam-sessions/private/invoices/csrf?session_year=2026'},querySelector:selector=>nodes[selector],requestSubmit(){let prevented=false;this.listeners.submit({preventDefault(){prevented=true;}});if(!prevented)submitted++;}};const window=events();
class DataTransfer{constructor(){this.files=[];this.items={add:file=>this.files.push(file)};}}
vm.runInNewContext(fs.readFileSync('app/static/js/staff_invoice_upload.js','utf8'),{document:{querySelectorAll:()=>[form]},window,DataTransfer,fetch:async(url,options)=>{calls.push({url,options});return {ok:!fail,json:async()=>({ok:true,csrf_token:'fresh-token'})};}});
const drop=files=>zone.listeners.drop({preventDefault(){},dataTransfer:{files}});
(async()=>{
 drop([{name:'one.pdf'},{name:'two.pdf'}]);assert.equal(error.hidden,false);assert.equal(input.files.length,0);
 drop([{name:'invoice.pdf'}]);assert.equal(input.files.length,1);assert.equal(filename.textContent,'invoice.pdf');assert.equal(selected.hidden,false);
 drop([{name:'one.pdf'},{name:'two.pdf'}]);assert.equal(input.files[0].name,'invoice.pdf');assert.equal(error.hidden,false);
 remove.listeners.click();assert.equal(input.files.length,0);assert.equal(selected.hidden,true);
 let blocked=false;await form.listeners.submit({preventDefault(){blocked=true;}});assert.equal(blocked,true);assert.equal(calls.length,0);
 drop([{name:'final.pdf'}]);let prevented=false;const pending=form.listeners.submit({preventDefault(){prevented=true;}});
 assert(prevented,'Submission waits for fresh CSRF');assert.equal(button.disabled,true);
 await form.listeners.submit({preventDefault(){}});assert.equal(calls.length,1,'Double clicks must not send duplicate requests');
 await pending;assert.equal(submitted,1);assert.equal(csrf.value,'fresh-token');assert.equal(button.textContent,'Uploading…');
 assert.equal(calls[0].url,form.dataset.csrfUrl);assert.equal(calls[0].options.cache,'no-store');assert.equal(calls[0].options.credentials,'same-origin');
 window.listeners.pageshow();assert.equal(button.disabled,false);assert.equal(button.textContent,'Upload invoice');
 fail=true;await form.listeners.submit({preventDefault(){}});assert.equal(submitted,1);assert.equal(button.disabled,false);assert.equal(error.hidden,false);assert.equal(input.files[0].name,'final.pdf','Failed refresh preserves the selected invoice');
 fail=false;await form.listeners.submit({preventDefault(){}});assert.equal(submitted,2,'Retry refreshes the token and submits the selected file');
 form.dataset.feedbackBlocked='true';window.listeners.pageshow();assert.equal(button.disabled,true,'Reload must preserve the feedback gate');
 let gatePrevented=false;const count=calls.length;await form.listeners.submit({preventDefault(){gatePrevented=true;}});assert(gatePrevented);assert.equal(calls.length,count);
 input.files=[];drop([{name:'blocked.pdf'}]);assert.equal(input.files.length,0,'A blocked dropzone cannot accept files');
 console.log('Staff invoice: single-file validation, CSRF refresh before submission, duplicate guard, retry without file loss and feedback gate passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
