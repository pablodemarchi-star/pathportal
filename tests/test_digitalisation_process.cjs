const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Node{
 constructor(tag='div'){this.tag=tag;this.children=[];this.events={};this.attrs={};this.dataset={};this.value='';this.hidden=false;this.classList={toggle(){},add(){},remove(){}};}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,v){this.events[k]=v;}
 walk(){return this.children.flatMap(node=>[node,...node.walk()]);}querySelector(s){return(this.nodes||={})[s]||=(new Node());}querySelectorAll(){return[];}
 reportValidity(){return true;}focus(){}
 remove(){this.removed=true;}showModal(){this.open=true;}close(){this.open=false;}click(){this.events.click?.();}select(){}getBoundingClientRect(){return{left:0,right:100,top:0,bottom:100};}
}
const root=new Node(),opener=new Node();root.dataset={external:'0',api:'/process/data',rowBase:'/process/rows/__row__',shareApi:'/process/share',year:'2026',csrf:'test'};
const makeRow=(id,module)=>({extra_help:[],extra_help_pending:false,extra_help_module:module==='Reading and writing'?'RW':'LS',id,name:'Exam session',date:'10/11/2026',module,shipped_packages:[{name:'Submitted package.png',url:'https://drive.google.com/file/d/pkg/view',preview:'https://drive.google.com/file/d/pkg/preview'}],submitted:[{name:'Submitted '+module+'.xlsx',url:'https://drive.google.com/submitted'}],folder:'https://drive.google.com/folder',marking:[],results:[],marking_status:'Pending',status:'Pending',can_edit:true,can_complete:false,can_reopen:false,external_open:true,revision:'1'});
const overview={sessions:[{name:'Rainbow Institute',date:'05/12/2026',counts:{'Reading and writing':25,'Listening and speaking':18,'Speaking':7}}],totals:{'Reading and writing':25,'Listening and speaking':18,'Speaking':7}};
const server={upcoming_bundles:[{id:3,code:'D3-26',shipment_date:'10/12/2026',overview}],external:false,can_edit:true,share:{enabled:true,url:'https://portal.test/public-token'},bundles:[{id:1,code:'D1-26',has_pen:true,exam_set_number:'W1026',pen_marking_criteria_l:'https://drive.google.com/PEN-L',pen_marking_criteria_rw:'https://drive.google.com/PEN-RW',shipment_date:'15/11/2026',status:'Pending',rows:[makeRow('r1','Reading and writing'),makeRow('r2','Listening and speaking')]}]};
let posts=[],fail=false,files=0,copied,confirmation=true;const confirmations=[];const intervals=[],events={};
class FormData{constructor(){this.values={};}set(k,v){this.values[k]=v;}append(k,v){(this.values[k]||=[]).push(v);}}
const fetch=async(url,options={})=>{
 if(fail)return{ok:false,status:500,json:async()=>({error:'Connection failed'})};
 if(options.method==='POST'){
  const values=options.body.values;posts.push({...values});const id=url.split('/').at(-1),row=server.bundles[0].rows.find(row=>row.id===id);assert.equal(values.revision,row.revision);
  if(values.action==='upload'||values.action==='replace'){
   if(values.action==='replace')row[values.kind]=row[values.kind].filter(item=>item.id!==values.file_id);
   (values.documents||[]).forEach(file=>row[values.kind].push({id:'f'+(++files),name:file.name,url:'https://drive.google.com/file/'+files}));
  }
  if(values.action==='extra_help_add')row.extra_help.push({id:'eh'+(++files),candidate_number:values.candidate_number,url:values.exam_url,module:row.extra_help_module,reviewed:false});
  if(values.action==='extra_help_review')row.extra_help.find(item=>item.id===values.extra_help_id).reviewed=values.reviewed==='1';
  if(values.action==='extra_help_delete')row.extra_help=row.extra_help.filter(item=>item.id!==values.extra_help_id);
  if(values.action==='extra_help_add'||values.action==='extra_help_review'&&values.reviewed==='0'){row.status='Pending';if(row.marking_status==='Completed')row.marking_status='In progress';}
  row.extra_help_pending=row.extra_help.some(item=>!item.reviewed);
  if(values.action==='delete')row[values.kind]=row[values.kind].filter(item=>item.id!==values.file_id);
  if(values.action==='complete'){row.status='Completed';row.external_open=false;}
  if(values.action==='reopen'){row.status='Pending';row.external_open=values.external_open==='1';}
  if(values.action==='marking_status')row.marking_status=values.marking_status;
  if(['upload','replace','delete'].includes(values.action)){row.status='Pending';if(!row.marking.length&&['Completed','Partially completed'].includes(row.marking_status))row.marking_status='In progress';}
  row.can_edit=row.status==='Pending';row.can_complete=!row.extra_help_pending&&row.can_edit&&row.marking_status==='Completed'&&row.marking.length>0&&row.results.length>0;row.can_reopen=row.status==='Completed'||!row.external_open;row.revision=String(Number(row.revision)+1);
  return{ok:true,json:async()=>({ok:true,row:structuredClone(row)})};
 }
 return{ok:true,json:async()=>({ok:true,state:structuredClone(server)})};
};
const popupHost=new Node();
vm.runInNewContext(fs.readFileSync('app/static/js/digitalisation_process.js','utf8'),{document:{body:popupHost,hidden:false,querySelector:s=>s==='[data-digital-process]'?root:opener,createElement:tag=>new Node(tag)},window:{addEventListener:(n,fn)=>events[n]=fn},navigator:{clipboard:{writeText:async text=>copied=text}},crypto:{randomUUID:()=>String(Math.random())},fetch,FormData,confirm:message=>{confirmations.push(message);return confirmation;},setInterval:fn=>intervals.push(fn),encodeURIComponent});
const settle=()=>new Promise(resolve=>setImmediate(resolve));const body=root.querySelector('[data-dpp-rows]');
const row=id=>body.children[server.bundles[0].rows.findIndex(row=>row.id===id)];
const input=(id,kind)=>row(id).walk().find(node=>node.tag==='input'&&node.attrs['aria-label']?.startsWith(kind));
const status=id=>row(id).walk().find(node=>node.tag==='select'&&node.attrs['aria-label']?.startsWith('Results status'));
const button=(node,text)=>node.walk().find(node=>node.tag==='button'&&node.textContent===text);
(async()=>{
 opener.events.click();await settle();assert(root.open);assert.equal(body.children.length,2);assert(status('r1').children.find(option=>option.value==='Completed').disabled);
 const futureCard=root.querySelector('[data-dpp-bundles]').walk().find(node=>node.className==='dpp-bundle-card is-upcoming');assert(futureCard);assert(futureCard.walk().find(node=>node.className==='dpp-bundle').disabled);const summaryButton=futureCard.walk().find(node=>node.className==='dpp-shipment-info');assert(!summaryButton.disabled);summaryButton.events.click();const summary=popupHost.children.at(-1);assert(summary.open);assert(summary.walk().some(node=>node.tag==='strong'&&node.textContent==='25'));assert(summary.walk().some(node=>node.tag==='strong'&&node.textContent==='Rainbow Institute'));button(summary,'×').events.click();assert(!summary.open);
 const penLinks=root.querySelector('[data-dpp-heading]').walk().filter(node=>node.tag==='a'&&node.className.includes('dpp-pen-criteria'));assert.equal(penLinks.length,2);assert.equal(penLinks[0].textContent,'W1026 PEN L marking criteria set');assert.equal(penLinks[1].textContent,'W1026 PEN RW marking criteria set');assert.equal(penLinks[0].target,'_blank');
 assert.equal(row('r1').children.length,7);const packageLink=row('r1').walk().find(node=>node.textContent==='Submitted package.png');packageLink.events.click({preventDefault(){}});let viewer=popupHost.children.at(-1);assert(viewer.open);assert.equal(viewer.walk().find(node=>node.tag==='iframe').src,'https://drive.google.com/file/d/pkg/preview');button(viewer,'×').events.click();assert(!viewer.open);assert(viewer.removed);packageLink.events.click({preventDefault(){}});viewer=popupHost.children.at(-1);viewer.events.click({target:viewer,clientX:200,clientY:200});assert(!viewer.open);
 const extraButton=button(row('r1'),'+ Add Extra help');extraButton.events.click();let extraModal=popupHost.children.at(-1);assert(extraModal.open);assert(extraModal.walk().some(node=>node.tag==='label'&&node.textContent==='Link to the RW exam:'));const candidate=extraModal.walk().find(node=>node.name==='candidate_number'),exam=extraModal.walk().find(node=>node.name==='exam_url');assert(candidate.required);assert(exam.required);candidate.value='0012345';exam.value='https://drive.google.com/exam';await extraModal.walk().find(node=>node.tag==='form').events.submit({preventDefault(){}});await settle();await settle();assert(!extraModal.open);
 const ehLink=()=>row('r1').walk().find(node=>node.tag==='a'&&node.textContent==='EH RW 0012345');assert.equal(ehLink().href,'https://drive.google.com/exam');assert.equal(ehLink().target,'_blank');assert.equal(server.bundles[0].rows[0].extra_help_pending,true);assert(row('r1').walk().find(node=>node.tag==='select'&&node.attrs['aria-label'].startsWith('Marking status')).children.find(node=>node.value==='Completed').disabled);
 const reviewButton=()=>row('r1').walk().find(node=>node.attrs['aria-label']==='Mark as reviewed — EH RW 0012345');reviewButton().events.click();await settle();await settle();assert(row('r1').walk().some(node=>node.className==='dpp-extra-help-item is-reviewed'));const resetButton=()=>row('r1').walk().find(node=>node.attrs['aria-label']==='Return to pending review — EH RW 0012345');confirmation=false;resetButton().events.click();await settle();assert(server.bundles[0].rows[0].extra_help[0].reviewed);confirmation=true;resetButton().events.click();await settle();await settle();assert(!server.bundles[0].rows[0].extra_help[0].reviewed);assert(confirmations.at(-1).includes('pending review'));
 const deleteExtra=()=>row('r1').walk().find(node=>node.attrs['aria-label']==='Delete EH RW 0012345');confirmation=false;deleteExtra().events.click();await settle();assert(ehLink());confirmation=true;deleteExtra().events.click();await settle();await settle();assert(!ehLink());assert(confirmations.at(-1).includes('Delete this Extra help'));
 const link=row('r1').walk().find(node=>node.tag==='a'&&node.href==='https://drive.google.com/submitted');assert.equal(link.target,'_blank');assert.equal(link.rel,'noopener noreferrer');
 input('r1','Marking record').files=[{name:'marking.xlsx'}];input('r1','Marking record').events.change();await settle();await settle();assert.equal(server.bundles[0].rows[0].marking.length,1);assert(status('r1').children.find(option=>option.value==='Completed').disabled);
 const marking=row('r1').walk().find(node=>node.tag==='select'&&node.attrs['aria-label']?.startsWith('Marking status'));assert(!marking.children.find(option=>option.value==='Completed').disabled);marking.value='Completed';marking.events.change();await settle();await settle();
 input('r1','Results record').files=[{name:'results.xls'}];input('r1','Results record').events.change();await settle();await settle();assert(!status('r1').children.find(option=>option.value==='Completed').disabled);
 status('r1').value='Completed';status('r1').events.change();await settle();await settle();assert(status('r1').disabled);assert(!input('r1','Marking record'));assert.equal(root.querySelector('[data-dpp-feedback]').textContent,'Saved');
 button(row('r1'),'Reopen').events.click();const reopen=root.querySelector('[data-dpp-reopen-dialog]');assert(reopen.open);assert(!reopen.querySelector('[data-dpp-reopen-external]').checked);reopen.querySelector('[data-dpp-reopen-form]').events.submit({preventDefault(){}});await settle();await settle();assert(!reopen.open);assert.equal(posts.at(-1).external_open,'0');assert(!status('r1').disabled);
 const remove=row('r1').walk().find(node=>node.attrs['aria-label']==='Delete marking.xlsx');remove.events.click();await settle();await settle();assert.equal(server.bundles[0].rows[0].marking.length,0);assert.equal(posts.at(-1).confirmed,'1');
 fail=true;input('r2','Marking record').files=[{name:'retry.xlsx'}];input('r2','Marking record').events.change();await settle();await settle();assert(button(row('r2'),'Retry'));fail=false;button(row('r2'),'Retry').events.click();await settle();await settle();assert.equal(server.bundles[0].rows[1].marking[0].name,'retry.xlsx');
 const before=posts.length;input('r2','Results record').files=[{name:'wrong.pdf'}];input('r2','Results record').events.change();await settle();assert.equal(posts.length,before);
 await root.querySelector('[data-dpp-copy]').events.click();assert.equal(copied,server.share.url);
 input('r2','Results record').files=[{name:'result.xlsx'}];input('r2','Results record').events.change();root.querySelector('[data-dpp-close]').events.click();assert(root.open);await settle();await settle();root.querySelector('[data-dpp-close]').events.click();assert(!root.open);
 console.log('Digitalisation process UI: bundle navigation, Excel uploads, required records, completed-row locks, controlled reopening, deletion, retries and save protection passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
