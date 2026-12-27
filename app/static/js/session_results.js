(() => {
  const dialog=document.querySelector('[data-session-results]');if(!dialog)return;
  const body=dialog.querySelector('[data-results-body]'),feedback=dialog.querySelector('[data-results-feedback]');
  const scroller=dialog.querySelector('[data-results-scroll]');
  const buttons=[...document.querySelectorAll('[data-results-open]')];
  let currentState,url,opener,busy=false,checkingTriggers=false,epoch=0;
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
  function completionControl(card,done,allowed,action,reopen,canComplete=true){
    if(done){
      const label=make('label',undefined,'rs-completed-control'),input=make('input');input.type='checkbox';input.checked=true;input.disabled=!allowed;
      input.addEventListener('change',()=>{input.checked=true;mutate(reopen,{},true);});label.append(input,make('span','Completed · uncheck to reopen'));card.append(label);
    }else{
      const button=make('button','Mark as Completed','primary-button');button.type='button';button.disabled=!allowed||!canComplete;
      button.addEventListener('click',()=>mutate(action));card.append(button);
    }
  }
  function renderCommunication(state){
    const flow=state.communication;if(!flow)return;
    const section=make('section',undefined,'rs-communication'+(flow.enabled?'':' is-locked'));
    section.append(make('h3','2. Communication of exam results','rs-section-title'));
    const peerNames=flow.sessions.filter(s=>s.id!==state.id).map(s=>s.name);
    const group=make('p',flow.sessions.length>1?'Shared workflow · '+flow.sessions.map(s=>s.name+' ('+s.date+')').join(' / '):'Moderation, results release and institution notification for this exam session.','rs-group-context');section.append(group);
    if(!flow.enabled)section.append(make('p','Locked · All exam results for this session and its concatenated sessions must be Completed in Sinapsis.','rs-lock-note'));
    const moderation=make('article',undefined,'rs-workflow-card');
    const moderationHeader=make('div',undefined,'rs-workflow-heading');moderationHeader.append(make('h4','Results moderation'),badge(flow.moderated?'Completed':flow.enabled?'Pending':'Blocked'));moderation.append(moderationHeader);
    moderation.append(make('p',peerNames.length?'Management must review and verify that all exam results for this session and session(s) '+peerNames.join(', ')+' are consistent and reasonable, and ensure that no significant alerts remain unresolved.':'Management must review and verify that all exam results are consistent and reasonable, and ensure that no significant alerts remain unresolved.'));
    completionControl(moderation,flow.moderated,flow.enabled&&flow.permissions.moderate,'moderate','reopen_moderation');
    if(!flow.permissions.moderate)moderation.append(make('small','Managed by MANAGEMENT or Superadmin.','rs-muted'));
    section.append(moderation);
    const release=make('article',undefined,'rs-workflow-card'+(flow.moderated?'':' is-locked'));
    const releaseHeading=make('div',undefined,'rs-workflow-heading');releaseHeading.append(make('h4','Results release'),badge(flow.released?'Completed':flow.moderated?'Pending':'Blocked'));release.append(releaseHeading);
    release.append(make('p','Admin must release the exam session results and verify that they are visible in the institutions’ respective Sinapsis profiles.'));
    if(!flow.moderated)release.append(make('p','Complete Results moderation to unlock this step.','rs-lock-note'));
    completionControl(release,flow.released,flow.enabled&&flow.moderated&&flow.permissions.release,'release','reopen_release');
    if(!flow.permissions.release)release.append(make('small','Managed by ADMIN or Superadmin.','rs-muted'));
    section.append(release);
    const notification=make('article',undefined,'rs-workflow-card'+(flow.released?'':' is-locked'));
    const heading=make('div',undefined,'rs-workflow-heading');heading.append(make('h4','Institution notification'),badge(flow.released?flow.status:'Blocked'));notification.append(heading);
    notification.append(make('p','Notify the following institutions of their results for this exam session'+(peerNames.length?' and for session(s) '+peerNames.join(', '):'')+':'));
    if(!flow.released)notification.append(make('p','Complete Results release to unlock this step.','rs-lock-note'));
    const list=make('ul',undefined,'rs-institutions');
    for(const institution of flow.institutions){
      const item=make('li'),info=make('div',undefined,'rs-institution-info');info.append(make('strong',institution.name));
      info.append(make('small',institution.sessions.map(s=>s.name+' · '+s.date).join(' / ')));
      const controls=make('div',undefined,'rs-institution-controls'),copy=make('button','Copy message','secondary-button');copy.type='button';
      copy.disabled=!flow.enabled||!flow.released||!flow.permissions.notify||!institution.message;
      copy.addEventListener('click',async()=>{try{await copyTextToClipboard(institution.message);copy.textContent='Copied';}catch(_){feedback.textContent='Could not copy the message. Please try again.';}});
      const label=make('label',undefined,'rs-sent-control'),input=make('input');input.type='checkbox';input.checked=institution.sent;
      input.disabled=!flow.enabled||!flow.released||!flow.permissions.notify||flow.completed||!institution.message;
      input.addEventListener('change',()=>{const checked=input.checked;input.checked=institution.sent;mutate('message_sent',{institution:institution.key,checked:checked?'1':'0'});});
      label.append(input,make('span','Message sent'));controls.append(copy,label);const line=make('div',undefined,'rs-institution-row');line.append(info,controls);item.append(line);
      if(institution.sent_record)item.append(make('small','Marked sent by '+institution.sent_record.actor+' · '+new Date(institution.sent_record.at).toLocaleString(),'rs-institution-audit'));
      if(institution.message_reason)item.append(make('small',institution.message_reason,'rs-lock-note'));
      list.append(item);
    }
    notification.append(list);
    if(!flow.institutions.length)notification.append(make('p','No institutions available. Review Attendance institution records.','rs-lock-note'));
    completionControl(notification,flow.completed,flow.enabled&&flow.released&&flow.permissions.notify,'complete_notifications','reopen_notifications',flow.can_complete);
    if(flow.released&&!flow.completed)notification.append(make('small',flow.can_complete?'All messages are marked sent. Confirm completion to close this action.':'Mark every institution message as sent before completing this step.','rs-muted'));
    if(!flow.permissions.notify)notification.append(make('small','Managed by ADMIN or Superadmin.','rs-muted'));
    section.append(notification);
    if(flow.history.length){
      const history=make('details',undefined,'rs-history');history.append(make('summary','Activity history ('+flow.history.length+')'));
      const entries=make('ol');for(const event of flow.history){const li=make('li');li.append(make('strong',event.action),make('span',event.actor+' · '+new Date(event.at).toLocaleString()));if(event.detail)li.append(make('small',event.detail));entries.append(li);}history.append(entries);section.append(history);
    }
    body.append(section);
  }
  function renderMarking(state){
    const marking=state.marking,section=make('section',undefined,'rs-marking');
    section.append(make('h3','1. Marking','rs-section-title'));
    const card=make('article',undefined,'rs-workflow-card'),heading=make('div',undefined,'rs-workflow-heading');
    heading.append(make('h4','MANAGEMENT · All session modules'),badge(marking.status));card.append(heading);
    card.append(make('p','MANAGEMENT must complete marking for all session modules and upload the final results to Sinapsis. Marking as Completed confirms that both steps are finished.'));
    const label=make('label','Marking status','rs-marking-label'),select=make('select');select.setAttribute('aria-label','Marking status');
    for(const value of ['Pending','In progress','Completed']){const option=make('option',value);option.value=value;option.selected=value===marking.status;select.append(option);}
    select.value=marking.status;select.disabled=!marking.can_edit;
    select.addEventListener('change',()=>{const status=select.value;select.value=marking.status;mutate('marking',{status},marking.status==='Completed');});
    label.append(select);card.append(label);
    if(!marking.can_edit)card.append(make('small','Managed by MANAGEMENT or Superadmin.','rs-muted'));
    section.append(card);
    if(marking.history.length){
      const history=make('details',undefined,'rs-history');history.append(make('summary','Marking history ('+marking.history.length+')'));
      const entries=make('ol');for(const event of marking.history){const item=make('li');item.append(make('strong',event.action),make('span',event.actor+' · '+new Date(event.at).toLocaleString()),make('small',event.detail));entries.append(item);}history.append(entries);section.append(history);
    }
    body.append(section);
  }
  async function mutate(action,fields={},confirmReset=false){
    if(busy||!currentState)return;
    if(confirmReset&&!window.confirm(action==='marking'?'Reopen Marking? Moderation, Results release and all institution notification marks for this session and its concatenated sessions will be cleared. The activity history will be preserved.':action==='reopen_moderation'?'Reopen moderation? Results release and all institution notification marks will be cleared. This change will be recorded.':action==='reopen_release'?'Reopen Results release? All institution notification marks for this session and its concatenated sessions will be cleared. Moderation and activity history will be preserved.':'Reopen institution notification and clear all Message sent marks? This change will be recorded.'))return;
    busy=true;const current=epoch;feedback.textContent='Saving…';
    const payload=new FormData();payload.append('csrf_token',dialog.dataset.csrf);payload.append('action',action);payload.append('revision',action==='marking'?currentState.marking.revision:currentState.communication.revision);payload.append('signature',currentState.communication.signature);
    if(confirmReset)payload.append('confirmed','1');for(const [key,value] of Object.entries(fields))payload.append(key,value);
    dialog.setAttribute('aria-busy','true');body.querySelectorAll('button,input,select').forEach(control=>control.disabled=true);
    try{
      const response=await fetch(url+(action==='marking'?'/marking':'/communication'),{method:'POST',body:payload,headers:{Accept:'application/json'}});
      if(response.redirected)throw Error('Your session has expired. Sign in again.');
      const result=await response.json();if(!response.ok||!result.ok)throw Error(result.error||'Could not save. Reload and try again.');
      if(current===epoch&&dialog.open){render(result.state);feedback.textContent=action==='marking'?'Saved · Marking applies to this session. Moderation waits for every concatenated session.':'Saved · Changes apply to all concatenated sessions.';}
    }catch(error){if(current===epoch&&dialog.open){render(currentState);feedback.textContent=error.message;}}
    finally{busy=false;dialog.removeAttribute('aria-busy');await refreshTriggers();}
  }

  function render(state){
    currentState=state;
    const position=scroller.scrollTop;
    dialog.querySelector('#session-results-title').textContent=state.name;
    dialog.querySelector('[data-results-context]').textContent=state.date+' · Results';
    dialog.querySelector('[data-results-progress]').textContent=`${state.completed}/${state.total} results completed`;
    const status=dialog.querySelector('[data-results-state]');status.textContent=state.status;status.className='rs-badge is-'+state.status.toLowerCase().replaceAll(' ','-');
    shortcut('[data-results-bundle]','[data-results-bundle-reason]',state.bundle_url,'No Digitalisation bundle assigned');
    const bundleContainer=dialog.querySelector('[data-results-bundle-container]');if(bundleContainer)bundleContainer.hidden=Boolean(state.online);
    shortcut('[data-results-folder]','[data-results-folder-reason]',state.folder,'Digitalised exams folder not configured');
    body.replaceChildren();
    if(state.online)renderMarking(state);
    else body.append(make('h3','1. Exam results','rs-section-title'));
    if(!state.online&&!state.rows.length)body.append(make('p','No exam results have been configured for this session.','rs-empty'));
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
    body.append(list);renderCommunication(state);scroller.scrollTop=position;
    if(opener)syncTrigger(state,opener);
  }
  function syncTrigger(state,button){
    const tableRow=button.closest('[data-post-row]');
    button.disabled=!state.enabled;
    button.title=state.enabled?'Open exam results':'Results are blocked until at least one Marking or Results status is no longer Pending.';
    const gate=button.querySelector('[data-results-gate]');if(gate){gate.textContent=state.gate;gate.className='rs-gate is-'+state.gate.toLowerCase();}
    window.updatePostControlCard?.(button,{gate:state.gate,completed:state.completed,total:state.total});
    if(tableRow){
      tableRow.dataset.resultsCommunicationDepartment=state.communication_department||'';
      tableRow.dataset.resultsCommunicationDue=state.communication_department?'1':'0';
      const communicationAction=tableRow.querySelector('[data-results-communication-action]');if(communicationAction)communicationAction.textContent=state.communication_action||'';
      tableRow.dataset.resultsMarkingDue=state.management_modules.length?'1':'0';
      const action=tableRow.querySelector('[data-results-marking-action]');if(action)action.textContent=state.management_modules.length?state.management_action:'';
      const label=tableRow.querySelector('[data-results-summary]');if(label)label.textContent=state.total?`${state.completed}/${state.total} results completed`:'No results configured';
      const chip=tableRow.querySelector('[data-results-status]');if(chip){chip.textContent=state.status;chip.className='rs-badge is-'+state.status.toLowerCase().replaceAll(' ','-');}
      window.syncPostActionDepartments?.(tableRow);
    }
  }
  async function load(){
    if(busy||!url)return;busy=true;const current=epoch;feedback.textContent='Loading results…';
    try{const response=await fetch(url,{cache:'no-store',headers:{Accept:'application/json'}});if(response.redirected)throw new Error('Your session has expired. Sign in again.');const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||'Could not load results. Please reopen and retry.');if(current===epoch&&dialog.open){if(!result.state.enabled){syncTrigger(result.state,opener);body.replaceChildren();dialog.close();return;}render(result.state);feedback.textContent=result.state.online?'Updated just now · Marking is managed by MANAGEMENT.':'Updated just now · Exam records are managed in Digitalisation process.';}}
    catch(error){if(current===epoch)feedback.textContent=error.message;}finally{busy=false;}
  }
  buttons.forEach(button=>button.addEventListener('click',()=>{if(busy||button.disabled)return;opener=button;url=button.dataset.url;epoch++;body.replaceChildren();dialog.showModal();scroller.scrollTop=0;load();}));
  dialog.querySelector('[data-results-close]').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{epoch++;opener?.focus();});
  dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const box=dialog.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dialog.close();});
  async function refreshTriggers(){
    if(checkingTriggers||document.hidden||!dialog.dataset.summaryApi)return;
    checkingTriggers=true;const current=epoch;
    try{
      const response=await fetch(dialog.dataset.summaryApi,{cache:'no-store',headers:{Accept:'application/json'}});
      if(!response.ok||response.redirected)return;
      const result=await response.json();if(!result.ok||current!==epoch)return;
      const summaries=new Map(result.summaries.map(state=>[String(state.id),state]));
      for(const button of buttons){const state=summaries.get(button.dataset.sessionId);if(state)syncTrigger(state,button);}
    }catch(_){ }finally{checkingTriggers=false;}
  }
  const requestedSession=new URLSearchParams(window.location.search).get('open_results');
  const requestedButton=buttons.find(button=>button.dataset.sessionId===requestedSession);if(requestedButton&&!requestedButton.disabled)requestedButton.click();
  window.setInterval(()=>{if(document.hidden)return;if(dialog.open)load();else refreshTriggers();},30000);
  window.addEventListener('focus',()=>{if(dialog.open)load();else refreshTriggers();});
})();
