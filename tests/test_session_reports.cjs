const assert=require('node:assert/strict');const fs=require('node:fs');const vm=require('node:vm');
const control=(value='')=>({value,checked:false,addEventListener(event,fn){this[event]=fn;}});
const query=control(),format=control(),sort=control('date'),status=control(),attention=control(),year=control('2026');
const fields={'[data-reports-query]':query,'[data-reports-format]':format,'[data-reports-sort]':sort,'[data-reports-status]':status,'[data-reports-attention]':attention,'[data-reports-year]':year};
const form={querySelector:key=>fields[key],addEventListener(){},submit(){this.submitted=true;}};
const rows=[
 {dataset:{name:'Zulu onsite',format:'Onsite',date:'2026-12-10',score:'',report:'0',reportApplicable:'1',feedback:'0',complete:'0',attention:'0'}},
 {dataset:{name:'Alpha online',format:'Online',date:'2026-12-01',score:'6.5',report:'0',reportApplicable:'0',feedback:'1',complete:'1',attention:'2'}},
 {dataset:{name:'Beta onsite',format:'Onsite',date:'2026-11-20',score:'9',report:'1',reportApplicable:'1',feedback:'1',complete:'1',attention:'0'}}];
const order=[];const body={querySelectorAll:()=>rows,appendChild:row=>order.push(row.dataset.name)};
const stats={};for(const key of ['total','supervisor','feedback','complete','alerts'])stats[`[data-reports-${key}]`]={};
const empty={},content={...control(),replaceChildren(frame){this.frame=frame;}},heading={};
const dialog={open:false,showModal(){this.open=true;},querySelector:key=>key==='[data-reports-content]'?content:key==='h2'?heading:control(),addEventListener(){}};
const open=control();open.dataset={url:'/quality-control/session-reports/1',name:'Exam session'};
const messageHandlers={};let fetches=0;let toggleFailure=false;const requests=[];

let lastURL;
const document={querySelector:key=>key==='[data-reports-filters]'?form:key==='[data-reports-body]'?body:key==='[data-reports-dialog]'?dialog:key==='[data-reports-empty]'?empty:key==='[data-form-access-csrf]'?{dataset:{formAccessCsrf:'test-csrf'}}:stats[key],querySelectorAll:key=>key==='[data-reports-open]'?[open]:[],createElement:()=>({contentWindow:{},style:{}})};
vm.runInNewContext(fs.readFileSync('app/static/js/session_reports.js','utf8'),{document,window:{addEventListener(name,fn){messageHandlers[name]=fn;},location:{origin:'https://portal.test',href:'https://portal.test/quality-control?tab=reports'},history:{replaceState(a,b,url){lastURL=String(url);}}},URL,FormData:class{constructor(){this.values={};}append(key,value){this.values[key]=value;}},fetch:async(url,options={})=>{fetches++;requests.push({url,options});if(options.method==='POST')return{ok:!toggleFailure,json:async()=>({ok:!toggleFailure,error:'Permission denied'})};return {ok:true,redirected:false,text:async()=>'<p>Updated report</p>'};}});
assert.deepEqual(order.slice(-3),['Beta onsite','Alpha online','Zulu onsite']);
assert.equal(stats['[data-reports-total]'].textContent,3);
assert.equal(stats['[data-reports-supervisor]'].textContent,1);
query.value='beta';query.input();assert.equal(rows.filter(row=>!row.hidden).length,1);assert.match(lastURL,/q=beta/);
query.value='';format.value='Online';format.change();assert.equal(stats['[data-reports-total]'].textContent,1);
format.value='';status.value='supervisor_pending';status.change();assert.equal(rows.find(row=>!row.hidden).dataset.name,'Zulu onsite');
status.value='';attention.checked=true;attention.change();assert.equal(rows.find(row=>!row.hidden).dataset.name,'Alpha online');
attention.checked=false;sort.value='score';sort.change();assert.deepEqual(order.slice(-3),['Alpha online','Beta onsite','Zulu onsite']);
status.value='both';status.change();assert.equal(stats['[data-reports-total]'].textContent,2);
// A Path-run online session without applicable feedback must not enter the pending filter.
const notApplicable=rows.find(row=>row.dataset.name==='Alpha online');
notApplicable.dataset.feedback='0';notApplicable.dataset.feedbackApplicable='0';
status.value='feedback_pending';status.change();assert.equal(notApplicable.hidden,true);
status.value='both';status.change();assert.equal(notApplicable.hidden,false);
year.change();assert.equal(form.submitted,true);
console.log('Session reports: live search, format/status/attention filters, score sorting, counters and year navigation passed.');

(async()=>{
 await open.click();
 assert.equal(content.innerHTML,'<p>Updated report</p>');
 content.click({target:{closest:()=>({dataset:{reportEditUrl:'/quality-control/session-reports/1/edit'}})}});
 const frame=content.frame;
 assert.equal(frame.src,'/quality-control/session-reports/1/edit');
 await messageHandlers.message({origin:'https://attacker.test',source:frame.contentWindow,data:{type:'quality-report-editor-closed'}});
 assert.equal(fetches,1);
 await messageHandlers.message({origin:'https://portal.test',source:{},data:{type:'quality-report-editor-closed'}});
 assert.equal(fetches,1);
 await messageHandlers.message({origin:'https://portal.test',source:frame.contentWindow,data:{type:'quality-report-editor-closed'}});
 assert.equal(fetches,2);
 const accessMessage={};content.querySelector=()=>accessMessage;
 const switchControl={checked:true,disabled:false,dataset:{url:'/quality-control/session-reports/1/access',kind:'external',institutionId:'4',revision:'2'}};
 await content.change({target:{closest:()=>switchControl}});
 const posted=requests.find(item=>item.options.method==='POST');assert.equal(posted.options.body.values.csrf_token,'test-csrf');assert.equal(posted.options.body.values.institution_id,'4');assert.equal(posted.options.body.values.revision,'2');assert.equal(posted.options.body.values.is_open,'1');assert.equal(content.innerHTML,'<p>Updated report</p>');
 toggleFailure=true;switchControl.checked=true;await content.change({target:{closest:()=>switchControl}});assert.equal(switchControl.checked,false);assert.equal(switchControl.disabled,false);assert.equal(accessMessage.textContent,'Permission denied');
 console.log('Reopening switches: CSRF, individual institution scope, version, refreshed history and permission failure feedback passed.');
 // My actions links open the exact session detail automatically.
 open.dataset.sessionId='1';const autoRequests=[];
 vm.runInNewContext(fs.readFileSync('app/static/js/session_reports.js','utf8'),{document,window:{addEventListener(){},location:{origin:'https://portal.test',href:'https://portal.test/quality-control?tab=reports&open_report=1'},history:{replaceState(){}}},URL,fetch:async(url)=>{autoRequests.push(url);return{ok:true,redirected:false,text:async()=>'<p>Requested session</p>'};}});
 assert.equal(autoRequests[0],'/quality-control/session-reports/1');
 await new Promise(resolve=>setImmediate(resolve));assert.equal(content.innerHTML,'<p>Requested session</p>');
 console.log('My actions navigation: requested session report detail opens automatically.');
 console.log('Report editor: opens shared form, reloads corrected report and rejects unrelated messages.');
})().catch(error=>{console.error(error);process.exitCode=1;});
