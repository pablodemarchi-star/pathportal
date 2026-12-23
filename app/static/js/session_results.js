(() => {
  const dialog=document.querySelector('[data-session-results]');if(!dialog)return;
  const body=dialog.querySelector('[data-results-body]'),feedback=dialog.querySelector('[data-results-feedback]');
  const buttons=[...document.querySelectorAll('[data-results-open]')];
  let url,opener,busy=false,checkingTriggers=false,epoch=0;
  const make=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=String(text);if(cls)node.className=cls;return node;};
  const badge=value=>make('span',value,'rs-badge is-'+value.toLowerCase().replaceAll(' ','-'));
  const shortcut=(selector,reasonSelector,href,reason)=>{
    const link=dialog.querySelector(selector);link.removeAttribute('href');link.setAttribute('aria-disabled',String(!href));link.tabIndex=href?0:-1;
    if(href)link.href=href;dialog.querySelector(reasonSelector).textContent=href?'':reason;
  };
  function recordCell(row,kind){
    const cell=make('td');cell.dataset.label=kind==='marking'?'Marking record':'Results record';
    cell.append(badge(kind==='marking'?row.marking_status:row.status));
    const files=row[kind]||[];
    for(const file of files){const line=make('div',undefined,'rs-file'),link=make('a',file.name);link.href=file.url;link.target='_blank';link.rel='noopener noreferrer';line.append(link);if(kind==='marking')line.append(make('small',file.verified?'Verified':'Not verified'));cell.append(line);}
    if(!files.length)cell.append(make('small','No records uploaded','rs-muted'));
    if(kind==='marking')for(const extra of row.extra_help||[]){const link=make('a',`EH ${extra.module} ${extra.candidate_number} · ${extra.reviewed?'Reviewed':'Pending review'}`,'rs-extra-help');link.href=extra.url;link.target='_blank';link.rel='noopener noreferrer';cell.append(link);}
    return cell;
  }
  function render(state){
    const position=body.scrollTop;
    dialog.querySelector('#session-results-title').textContent=state.name;
    dialog.querySelector('[data-results-context]').textContent=state.date+' · Exam results · Read only';
    dialog.querySelector('[data-results-progress]').textContent=`${state.completed}/${state.total} results completed`;
    const status=dialog.querySelector('[data-results-state]');status.textContent=state.status;status.className='rs-badge is-'+state.status.toLowerCase().replaceAll(' ','-');
    shortcut('[data-results-bundle]','[data-results-bundle-reason]',state.bundle_url,'No Digitalisation bundle assigned');
    shortcut('[data-results-folder]','[data-results-folder-reason]',state.folder,'Digitalised exams folder not configured');
    body.replaceChildren(make('h3','Exam results','rs-section-title'));
    if(!state.rows.length)body.append(make('p','No exam results have been configured for this session.','rs-empty'));
    const list=make('ul',undefined,'rs-result-list');
    for(const row of state.rows){
      const item=make('li',undefined,'rs-result-card');item.append(make('h4',row.module));
      const table=make('table',undefined,'rs-records'),head=make('thead'),heading=make('tr'),tbody=make('tbody'),tr=make('tr');
      for(const label of ['Marking record','Results record']){const th=make('th',label);th.scope='col';heading.append(th);}head.append(heading);
      tr.append(recordCell(row,'marking'),recordCell(row,'results'));tbody.append(tr);table.append(head,tbody);item.append(table);
      const action=row.action,callout=make('aside',undefined,'rs-callout '+(action.title==='PROCESS COMPLETED'?'is-completed':action.owner==='MANAGEMENT'?'is-management':action.title==='ACTION IN PROGRESS'?'is-progress':''));
      callout.append(make('h5',action.title));const text=make('p');
      if(action.lead_first){if(action.lead)text.append(make('strong',action.lead));if(action.detail)text.append(document.createTextNode(' '+action.detail));}
      else{if(action.detail)text.append(document.createTextNode(action.detail+' '));if(action.lead)text.append(make('strong',action.lead));}
      callout.append(text);item.append(callout);list.append(item);
    }
    body.append(list);body.scrollTop=position;
    if(opener)syncTrigger(state,opener);
  }
  function syncTrigger(state,button){
    const tableRow=button.closest('[data-post-row]');
    button.disabled=!state.enabled;
    button.title=state.enabled?'Open exam results':'Results are blocked until at least one Marking or Results status is no longer Pending.';
    const gate=button.querySelector('[data-results-gate]');if(gate){gate.textContent=state.gate;gate.className='rs-gate is-'+state.gate.toLowerCase();}
    window.updatePostControlCard?.(button,{gate:state.gate,completed:state.completed,total:state.total});
    if(tableRow){
      tableRow.dataset.resultsMarkingDue=state.management_modules.length?'1':'0';
      const action=tableRow.querySelector('[data-results-marking-action]');if(action)action.textContent=state.management_modules.length?state.management_action:'';
      const label=tableRow.querySelector('[data-results-summary]');if(label)label.textContent=state.total?`${state.completed}/${state.total} results completed`:'No results configured';
      const chip=tableRow.querySelector('[data-results-status]');if(chip){chip.textContent=state.status;chip.className='rs-badge is-'+state.status.toLowerCase().replaceAll(' ','-');}
      window.syncPostActionDepartments?.(tableRow);
    }
  }
  async function load(){
    if(busy||!url)return;busy=true;const current=epoch;feedback.textContent='Loading results…';
    try{const response=await fetch(url,{cache:'no-store',headers:{Accept:'application/json'}});if(response.redirected)throw new Error('Your session has expired. Sign in again.');const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||'Could not load results. Please reopen and retry.');if(current===epoch&&dialog.open){if(!result.state.enabled){syncTrigger(result.state,opener);body.replaceChildren();dialog.close();return;}render(result.state);feedback.textContent='Updated just now · Changes are made in Digitalisation process.';}}
    catch(error){if(current===epoch)feedback.textContent=error.message;}finally{busy=false;}
  }
  buttons.forEach(button=>button.addEventListener('click',()=>{if(busy||button.disabled)return;opener=button;url=button.dataset.url;epoch++;body.replaceChildren();dialog.showModal();load();}));
  dialog.querySelector('[data-results-close]').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{epoch++;opener?.focus();});
  dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const box=dialog.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dialog.close();});
  async function refreshTriggers(){
    if(checkingTriggers||document.hidden||!dialog.dataset.summaryApi)return;
    checkingTriggers=true;const current=epoch;
    try{
      const response=await fetch(dialog.dataset.summaryApi,{cache:'no-store',headers:{Accept:'application/json'}});
      if(!response.ok||response.redirected)return;
      const result=await response.json();if(!result.ok||current!==epoch||dialog.open)return;
      const summaries=new Map(result.summaries.map(state=>[String(state.id),state]));
      for(const button of buttons){const state=summaries.get(button.dataset.sessionId);if(state)syncTrigger(state,button);}
    }catch(_){ }finally{checkingTriggers=false;}
  }
  window.setInterval(()=>{if(document.hidden)return;if(dialog.open)load();else refreshTriggers();},30000);
  window.addEventListener('focus',()=>{if(dialog.open)load();else refreshTriggers();});
})();
