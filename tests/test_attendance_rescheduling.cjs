const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const handlers={},calls=[];let pending=false;
const candidate={id:1,number:'001',name:'A <script>',institution_name:'School & Co',review_status:'Confirmed',
 modules:['Listening and speaking'],rescheduled_label:'July, next year | Online | Digital certificate only',
 credit_applicable:true,currency:'USD',credit_balance:'12.50',rescheduling_considerations:'',rescheduling_version:'v1',sinapsis_updated:false};
const state={can_edit:true,rescheduling_enabled:true,revision:7,candidates:[candidate,{...candidate,id:2,review_status:'Declined'}],steps:{rescheduling:{status:'ready'}}};
const mark={},revert={},field={value:'',matches:s=>s==='[data-rescheduling-considerations]',closest:()=>row};
const row={dataset:{reschedulingCandidate:'1',version:'v1'},querySelector:s=>s==='[data-rescheduling-considerations]'||s==='textarea'?field:s==='[data-sinapsis-mark]'?mark:revert};
const body={addEventListener:(event,fn)=>handlers[event]=fn,querySelectorAll:()=>[row]};
const context={window:{},document:{activeElement:null}};
vm.runInNewContext(fs.readFileSync('app/static/js/attendance_rescheduling.js','utf8'),context);
const api=context.window.createAttendanceRescheduling({body,getState:()=>state,hasPending:()=>pending,
 save:async values=>{calls.push(values);return true;},heading:()=>'<header>4. Rescheduled candidates with approved absences</header>',report(){}});
let html=api.render();
for(const label of ['Candidate number','Candidate full name','Institution','Absent modules','Rescheduled for','Credit balance','Considerations','Sinapsis session reassignment'])assert.ok(html.includes(label));
assert.ok(html.includes('A &lt;script&gt;'));assert.ok(html.includes('School &amp; Co'));assert.ok(html.includes('Listening and Speaking'));
assert.equal((html.match(/data-rescheduling-candidate=/g)||[]).length,1);
assert.ok(html.includes('USD 12.50'));assert.ok(html.includes('July, next year'));
assert.match(html,/data-sinapsis-mark disabled/,'The initial render must block marking without saved Considerations');
api.syncControls();assert.equal(mark.disabled,true);
field.value='Draft notes';handlers.input({target:field});assert.equal(mark.disabled,true,'Unsaved notes cannot mark the candidate');
(async()=>{
 await handlers.change({target:field});assert.equal(calls[0].action,'rescheduling_considerations');assert.equal(calls[0].candidate_version,'v1');assert.equal(calls[0].revision,'7');assert.equal(calls[0].value,'Draft notes');
 candidate.rescheduling_considerations='Draft notes';api.syncControls();assert.equal(mark.disabled,false);
 pending=true;api.syncControls();assert.equal(mark.disabled,true);assert.equal(field.readOnly,true);
 pending=false;api.syncControls();assert.equal(mark.disabled,false);
 const button={disabled:false,closest:()=>row,matches:s=>s==='[data-sinapsis-mark]'};
 await handlers.click({target:{closest:()=>button}});assert.equal(calls[1].action,'sinapsis_reassignment');assert.equal(calls[1].value,'1');
 candidate.sinapsis_updated=true;html=api.render();assert.ok(html.includes('Rescheduled on Sinapsis'));assert.ok(html.includes('data-sinapsis-revert'));assert.ok(!html.includes('data-sinapsis-mark'));
 button.matches=()=>false;await handlers.click({target:{closest:()=>button}});assert.equal(calls[2].value,'0');
 state.can_edit=false;html=api.render();assert.ok(html.includes('<fieldset disabled>'));
 const count=calls.length;await handlers.change({target:field});await handlers.click({target:{closest:()=>button}});assert.equal(calls.length,count);
 state.can_edit=true;state.rescheduling_enabled=false;assert.ok(api.render().includes('<fieldset disabled>'));
 candidate.credit_applicable=false;assert.ok(api.render().includes('Not applicable'));
 state.candidates=[{...candidate,review_status:'Declined'}];assert.equal(api.render(),'');
 console.log('Absence rescheduling: table, confirmed-only scope, escaped text, saved mandatory notes, stale-write payload, mark/reopen and permission/gate controls passed.');
})().catch(error=>{console.error(error);process.exitCode=1});
