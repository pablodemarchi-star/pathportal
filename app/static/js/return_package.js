(() => {
  const dialog=document.querySelector('[data-return-package-dialog]');
  if(!dialog)return;
  const config=document.querySelector('[data-post-config]');
  const confirmation=document.querySelector('[data-rp-early-dialog]');
  const form=dialog.querySelector('[data-rp-update-form]');
  const choices=[...form.querySelectorAll('[data-rp-choice]')];
  const review=window.PackageReview?.create(dialog,config,packageState=>{if(current&&packageState){Object.assign(current,packageState);updateProgress(current);renderMaterials(current);row(current);}});
  const submitted=window.ReturnSubmittedExams?.create(dialog,config,(latest,packageState)=>{if(current){
    current.submitted_action=latest.action;
    if(packageState){
      if(packageState.package_review)review?.render(packageState.package_review);else review?.setGate(packageState.gate==='UNBLOCKED');
      Object.assign(current,{gate:packageState.gate,message:packageState.message,revision:packageState.revision,progress:packageState.progress,completed_sections:packageState.completed_sections,total_sections:packageState.total_sections,review_action:packageState.review_action,receipt_deadline:packageState.receipt_deadline,discrepancy_action:packageState.discrepancy_action});
      if(packageState.supervisor_materials)current.supervisor_materials=packageState.supervisor_materials;
      gate(dialog.querySelector('[data-rp-summary-gate]'),current.gate);
      dialog.querySelector('[data-rp-message]').textContent=current.message;
    }
    updateProgress(current);renderMaterials(current);row(current);
  }});
  const status=dialog.querySelector('[data-rp-status]');
  let opener,current,busy=false,dirty=false,reading=false,confirmResolve,loadSequence=0,writeEpoch=0,saveTimer;
  const make=(tag,text,className)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(className)node.className=className;return node;};
  const inform=(text,error=false)=>{status.textContent=text;status.classList.toggle('is-error',error);};
  const gate=(node,value)=>{
    node.className='packages-gate-chip packages-gate-'+value.toLowerCase();node.hidden=false;
    node.setAttribute('aria-label','Return package gate '+value.toLowerCase());
    node.querySelector('[data-rp-gate-label]').textContent=value;
    node.querySelector('[data-rp-gate-path]').setAttribute('d',value==='BLOCKED'?'M8 10V7a4 4 0 0 1 8 0v3':'M8 10V7a4 4 0 0 1 7.4-2.1');
    node.querySelector('[data-rp-gate-tail]').style.display=value==='SEMI-UNBLOCKED'?'':'none';
  };
  const progressChip=(node,value)=>{node.textContent=value||'Not started';node.className='badge logistics-control-status-'+(value||'Not started').toLowerCase().replaceAll(' ','-');};
  const updateProgress=state=>{progressChip(dialog.querySelector('[data-rp-summary-progress]'),state.progress);dialog.querySelector('[data-rp-summary-controls]').textContent=`${state.completed_sections||0}/${state.total_sections||3} sections completed`;};
  const renderMaterials=state=>{
    const section=dialog.querySelector('[data-supervisor-materials]');
    if(!section)return;
    const materials=state.supervisor_materials;section.hidden=!materials?.applicable;
    if(!materials?.applicable)return;
    section.dataset.locked=String(!materials.enabled);
    const badge=section.querySelector('[data-sm-status]');badge.textContent=materials.status;
    badge.className='badge '+(materials.completed?'rp-receipt-completed':materials.issue_action?.active?'rp-receipt-pending':'pr-progress');
    section.querySelector('[data-sm-locked]').hidden=materials.enabled;
    section.querySelector('[data-sm-deadline]').textContent=materials.deadline?`Deadline ${materials.deadline} · Same as Package review and processing.`:'';
    const items=section.querySelector('[data-sm-items]');items.replaceChildren();
    for(const item of materials.items){
      const line=make('div',undefined,'sm-item');line.dataset.materialItem=item.key;
      const label=make('span',item.label,'sm-label');const actions=make('div',undefined,'sm-actions');
      actions.setAttribute('role','group');actions.setAttribute('aria-label',item.label+' return status');
      if(item.state){
        const text=item.state==='received'?'Received':'Not received';
        const chip=make('span',undefined,'sm-state '+(item.state==='received'?'sm-received':'sm-not-received'));
        chip.append(make('span',text));const reset=make('button','×','sm-reset');reset.type='button';reset.disabled=busy||!materials.can_edit;
        reset.setAttribute('aria-label',`Reset ${item.label} return status`);reset.addEventListener('click',()=>saveMaterial(item.key,''));chip.append(reset);actions.append(chip);
      }else{
        for(const [value,text,className] of [['received','Received','sm-received'],['not_received','Not received','sm-not-received']]){
          const button=make('button',text,'sm-button '+className);button.type='button';button.disabled=busy||!materials.can_edit;
          button.addEventListener('click',()=>saveMaterial(item.key,value));actions.append(button);
        }
      }
      line.append(label,actions);items.append(line);
    }
  };
  const syncChoice=()=>{
    const selected=choices.find(input=>input.checked)?.value;
    const locked=busy||!current?.can_edit||!current?.estimated||current?.gate==='BLOCKED';
    form.querySelector('fieldset').disabled=locked;
    for(const input of choices) {
      input.disabled=locked||!(input.value==='early'?current?.can_early:input.value==='receive'?current?.can_receive:current?.can_delay);
      input.closest('label').classList.toggle('is-disabled',input.disabled);
    }
    for(const [selector,show] of [['[data-rp-actual-fields]',selected==='early'],['[data-rp-location-fields]',selected==='early'||selected==='receive'],['[data-rp-delay-fields]',selected==='delay']]) {
      const section=dialog.querySelector(selector);section.hidden=!show;
      section.querySelectorAll('input, select').forEach(input=>{input.disabled=locked||!show;input.required=show;});
    }
    dialog.querySelector('[data-rp-choice-help]').textContent=current?.received?'Receipt has been confirmed.':current?.estimated?`Regular arrival and delay updates are available from ${current.estimated}.`:'';
  };
  const row=state=>document.querySelectorAll(`[data-return-package-open][data-session-id="${state.id}"]`).forEach(button=>{
    const tableRow=button.closest('[data-post-row]');
    if(tableRow){
      tableRow.dataset.bundleSortRank=state.bundle_id?(state.bundle_shipped?'2':'0'):'1';tableRow.dataset.bundleSortDate=state.bundle_shipment_iso||'';tableRow.dataset.bundleSortId=String(state.bundle_id||0);
      tableRow.dataset.arrivalSort=state.estimated?state.estimated.split('/').reverse().join('-'):'9999-12-31';
      tableRow.dataset.returnPackageDue=state.action_due?'1':'0';
      tableRow.dataset.packageDiscrepancyDue=state.discrepancy_action?.active?'1':'0';
      const discrepancyAction=tableRow.querySelector('[data-package-discrepancy-action]');if(discrepancyAction){discrepancyAction.replaceChildren();if(state.discrepancy_action?.active){discrepancyAction.append(make('span',state.discrepancy_action.description));if(state.discrepancy_action.overdue)discrepancyAction.append(make('span','Overdue','bundle-action-overdue-chip'));}}
      tableRow.dataset.packageReviewDue=state.review_action?.active?'1':'0';
      const reviewAction=tableRow.querySelector('[data-package-review-action]');if(reviewAction){reviewAction.replaceChildren();if(state.review_action?.active){reviewAction.append(make('span',state.review_action.description));if(state.review_action.overdue)reviewAction.append(make('span','Overdue','bundle-action-overdue-chip'));}}
      tableRow.dataset.submittedExamsDue=state.submitted_action?.active?'1':'0';
      for(const [kind,selector,dataKey] of [['verify_action','[data-supervisor-materials-action]','supervisorMaterialsDue'],['issue_action','[data-supervisor-materials-issue]','supervisorMaterialsIssueDue']]){
        const task=state.supervisor_materials?.[kind];tableRow.dataset[dataKey]=task?.active?'1':'0';
        const target=tableRow.querySelector(selector);if(target){target.replaceChildren();if(task?.active){target.append(make('span',task.description));if(task.overdue)target.append(make('span','Overdue','bundle-action-overdue-chip'));}}
      }
      const departments=tableRow.querySelector('[data-post-department]');departments.replaceChildren();
      const names=[tableRow.dataset.attendanceDepartment,state.action_due?'ADMIN':'',state.submitted_action?.active?'ADMIN':'',state.supervisor_materials?.verify_action?.active?'LOGISTICS':'',state.supervisor_materials?.issue_action?.active?'ADMIN':'',state.review_action?.active?'LOGISTICS':'',state.discrepancy_action?.active?'ADMIN':''].filter(value=>value&&value!=='-');
      names.forEach(name=>departments.append(make('span',name,'responsible-chip users-department-chip')));
      if(!names.length)departments.textContent=tableRow.dataset.attendanceDepartment||'';
      const submittedAction=tableRow.querySelector('[data-submitted-exams-action]');submittedAction.replaceChildren();
      if(state.submitted_action?.active){const task=state.submitted_action;submittedAction.append(make('span',task.description));if(task.overdue)submittedAction.append(make('span','Overdue','bundle-action-overdue-chip'));}
      const action=tableRow.querySelector('[data-return-package-action]');action.replaceChildren();
      if(state.action_due){action.append(make('span',state.action_description));if(state.overdue)action.append(make('span','Overdue','bundle-action-overdue-chip'));}
      window.syncPostActionDepartments?.(tableRow);window.sortPostRows?.();
    }
    const chip=button.querySelector('[data-rp-gate]');gate(chip,state.gate);progressChip(button.querySelector('[data-rp-progress]'),state.progress);
    button.querySelector('[data-rp-estimate]').textContent=state.estimated||'—';
    const deadline=button.querySelector('[data-rp-submitted-deadline]');deadline.hidden=!state.submitted_action?.deadline;
    if(state.submitted_action?.deadline){const chip=button.querySelector('[data-rp-submitted-deadline-chip]');chip.textContent='Deadline '+state.submitted_action.deadline;chip.className='workflow-deadline-chip workflow-deadline-'+state.submitted_action.deadline_status;}
    const receiptDeadline=button.querySelector('[data-rp-receipt-deadline]');if(receiptDeadline){receiptDeadline.hidden=!state.receipt_deadline?.deadline;if(state.receipt_deadline?.deadline){const chip=button.querySelector('[data-rp-receipt-deadline-chip]');chip.textContent='Deadline '+state.receipt_deadline.deadline;chip.className='workflow-deadline-chip workflow-deadline-'+state.receipt_deadline.deadline_status;}}
    const reviewDeadline=button.querySelector('[data-rp-review-deadline]');if(reviewDeadline){reviewDeadline.hidden=!state.review_action?.deadline;if(state.review_action?.deadline){const chip=button.querySelector('[data-rp-review-deadline-chip]');chip.textContent='Deadline '+state.review_action.deadline;chip.className='workflow-deadline-chip workflow-deadline-'+state.review_action.deadline_status;}}
    const received=button.querySelector('[data-rp-received]');received.hidden=!state.received;received.textContent=state.received?'Received · '+state.received+' · '+state.received_location:'';
    button.querySelector('[data-rp-delayed]').hidden=!state.overdue;
    window.updatePostControlCard?.(button,{gate:state.gate,completed:state.completed_sections,total:state.total_sections});
  });
  const render=state=>{
    review?.render(state.package_review);
    submitted?.render(state.submitted_exams);
    renderMaterials(state);
    current=state;updateProgress(state);dialog.querySelector('.pa-body').hidden=false;
    dialog.querySelector('[data-return-package-title]').textContent=state.name;
    dialog.querySelector('[data-return-package-context]').textContent=opener.dataset.sessionContext;
    const chip=dialog.querySelector('[data-rp-summary-gate]');gate(chip,state.gate);
    dialog.querySelector('[data-rp-summary-estimate]').textContent=state.estimated||'—';
    const notice=dialog.querySelector('[data-rp-message]');notice.textContent=state.message;
    notice.classList.toggle('is-warning',!state.estimated);
    notice.setAttribute('role',state.estimated?'note':'alert');
    dialog.querySelector('[data-rp-overdue]').hidden=!state.overdue;
    const combined=dialog.querySelector('[data-rp-combined]');combined.replaceChildren();combined.hidden=state.sessions.length<2;
    if(state.sessions.length>1){combined.append(make('strong','Combined return'));state.sessions.forEach(item=>combined.append(make('span',`${item.name} · ${item.date}`,'rp-session-chip')));}
    const receipt=dialog.querySelector('[data-rp-receipt-status]');receipt.textContent=state.received&&state.received_location?'Completed':'Pending';receipt.className='badge '+(state.received&&state.received_location?'rp-receipt-completed':'rp-receipt-pending');
    const saved=dialog.querySelector('[data-rp-receipt-saved]');saved.hidden=!state.received;saved.textContent=state.received?'Package received on '+state.received+' at '+state.received_location+'.':'';
    syncChoice();
    dialog.querySelector('[data-rp-actual-help]').textContent=`Allowed dates: ${state.minimum_actual} – ${state.maximum_actual}, inclusive.`;
    dialog.querySelector('[data-rp-delay-help]').textContent=`Use a date from ${state.minimum_delay} to ${state.maximum_delay}. A delayed estimate may extend into the following year.`;
    renderHistory(state.history);
    row(state);
  };
  const renderHistory=events=>{
    const history=dialog.querySelector('[data-rp-history]');history.replaceChildren();
    if(!events.length)history.append(make('li','No return updates recorded yet.','rp-history-empty'));
    events.forEach(event=>{const item=make('li');item.append(make('p',event.text));const at=new Date(event.date.endsWith('Z')||/[+-]\d\d:\d\d$/.test(event.date)?event.date:event.date+'Z');item.append(make('small',`${new Intl.DateTimeFormat('en-GB',{dateStyle:'short',timeStyle:'short',timeZone:'America/Argentina/Buenos_Aires'}).format(at)} · ${event.by}`));history.append(item);});
  };
  const request=async(url,options={})=>{
    const response=await fetch(url,{cache:'no-store',headers:{Accept:'application/json'},...options});
    const result=await response.json();
    if(!response.ok&&!result.confirmation_required)throw new Error(result.error||'The return package could not be loaded.');
    return result;
  };
  const saveMaterial=async(item,value)=>{
    if(busy||!current?.supervisor_materials?.can_edit)return;
    const feedback=dialog.querySelector('[data-sm-feedback]');feedback.classList.remove('is-error');
    if(submitted?.hasPending()||review?.hasPending()||review?.isOpen()){
      feedback.textContent='Finish saving the other return controls before updating materials.';return;
    }
    const body=new FormData();body.set('action','supervisor_material');body.set('item',item);body.set('value',value);
    body.set('materials_revision',current.supervisor_materials.revision);body.set('csrf_token',config.dataset.csrf);
    busy=true;writeEpoch++;renderMaterials(current);feedback.textContent='Saving…';
    try{
      const result=await request(opener.dataset.url,{method:'POST',body});
      Object.assign(current,result.state);updateProgress(current);renderHistory(current.history);(result.states||[result.state]).forEach(row);
      feedback.textContent='Saved';
      try{localStorage.setItem('return-arrival-updated',String(Date.now()));}catch(_){ }
    }catch(error){feedback.textContent=error.message;feedback.classList.add('is-error');}
    finally{busy=false;writeEpoch++;if(current)renderMaterials(current);}
  };
  const load=async button=>{
    if(dialog.open)return;clearTimeout(saveTimer);const sequence=++loadSequence;opener=button;review?.reset();submitted?.reset();current=null;dirty=false;form.reset();
    const materialFeedback=dialog.querySelector('[data-sm-feedback]');if(materialFeedback)materialFeedback.textContent='';
    dialog.querySelector('[data-return-package-title]').textContent=button.dataset.sessionName;
    dialog.querySelector('[data-return-package-context]').textContent=button.dataset.sessionContext;
    form.querySelector('fieldset').disabled=true;
    dialog.querySelector('.pa-body').hidden=true;
    dialog.querySelector('[data-rp-summary-gate]').hidden=true;
    dialog.querySelector('[data-rp-summary-estimate]').textContent='—';
    inform('Loading return package…');dialog.showModal();dialog.querySelector('.pa-body').scrollTop=0;
    try{const result=await request(button.dataset.url);if(dialog.open&&sequence===loadSequence){render(result.state);inform('');}}catch(error){if(dialog.open&&sequence===loadSequence)inform(error.message,true);}
  };
  document.querySelectorAll('[data-return-package-open]').forEach(button=>button.addEventListener('click',()=>load(button)));
  if(config.dataset.openReturnSession){const target=[...document.querySelectorAll('[data-return-package-open]')].find(button=>button.dataset.sessionId===config.dataset.openReturnSession);if(target)load(target);}
  const reconfirm=message=>new Promise(resolve=>{confirmResolve=resolve;confirmation.querySelector('[data-rp-early-message]').textContent=message;confirmation.showModal();});
  const answer=value=>{const resolve=confirmResolve;confirmResolve=null;confirmation.close();resolve?.(value);};
  confirmation.querySelector('[data-rp-early-confirm]').addEventListener('click',()=>answer(true));
  confirmation.querySelector('[data-rp-early-cancel]').addEventListener('click',()=>answer(false));
  confirmation.addEventListener('cancel',event=>{event.preventDefault();answer(false);});
  const save=async()=>{
    if(busy||!current||!dirty||!current.can_edit||current.gate==='BLOCKED'||!current.estimated||current.received||!form.checkValidity())return;
    const selected=choices.find(input=>input.checked&&!input.disabled);
    if(!selected)return;
    const field=selected.value==='early'?'actual_arrival_date':selected.value==='delay'?'estimated_arrival_date':null;
    if(field&&!/^\d{2}\/\d{2}\/\d{4}$/.test(form.elements.namedItem(field).value))return;
    clearTimeout(saveTimer);
    const body=new FormData(form);body.set('revision',current.revision);body.set('csrf_token',config.dataset.csrf);
    busy=true;writeEpoch++;syncChoice();inform('Saving…');
    try{
      let result=await request(opener.dataset.url,{method:'POST',body});
      if(result.confirmation_required){
        if(!await reconfirm(result.error)){inform('Receipt was not confirmed.');return;}
        body.set('confirm_early','1');result=await request(opener.dataset.url,{method:'POST',body});
      }
      if(!result.ok)throw new Error(result.error||'The return update could not be saved.');
      dirty=false;form.reset();busy=false;render(result.state);(result.states||[]).forEach(row);inform('Saved');
      try{localStorage.setItem('return-arrival-updated',String(Date.now()));}catch(_){ }
    }catch(error){inform(error.message,true);}finally{busy=false;writeEpoch++;if(current)syncChoice();}
  };
  form.addEventListener('submit',event=>{event.preventDefault();save();});
  const scheduleSave=()=>{clearTimeout(saveTimer);if(dirty&&!busy){inform('Unsaved changes');saveTimer=setTimeout(save,650);}};
  choices.forEach(input=>input.addEventListener('change',()=>{dirty=true;syncChoice();scheduleSave();}));
  form.addEventListener('change',()=>{dirty=true;scheduleSave();});
  dialog.addEventListener('input',event=>{
    if(!form.contains(event.target))return;
    if(event.target.matches('input[type="text"]'))event.target.value=event.target.value.replace(/\D/g,'').slice(0,8).replace(/^(\d{2})(\d)/,'$1/$2').replace(/^(\d{2}\/\d{2})(\d)/,'$1/$2');
    dirty=true;scheduleSave();
  });
  const close=()=>{if(busy||submitted?.isBusy()||review?.isBusy())return;if((dirty||submitted?.hasPending()||review?.hasPending())&&!confirm('Close Return package? Your unsaved entries will be discarded.'))return;clearTimeout(saveTimer);dialog.close();};
  dialog.querySelector('[data-return-package-close]').addEventListener('click',close);
  dialog.addEventListener('cancel',event=>{event.preventDefault();close();});
  dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const box=dialog.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)close();});
  dialog.addEventListener('close',()=>{clearTimeout(saveTimer);loadSequence++;current=null;opener?.focus();});
  const refresh=async()=>{
    if(document.hidden||reading||busy)return;reading=true;const epoch=writeEpoch,submittedEpoch=submitted?.epoch(),reviewEpoch=review?.epoch();
    try{
      const url=new URL(config.dataset.returnPackageListUrl,window.location.href);url.searchParams.set('session_year',config.dataset.returnPackageYear);
      const result=await request(url.href);if(busy||epoch!==writeEpoch)return;(result.states||[]).forEach(row);
      if(dialog.open&&!dirty&&!submitted?.hasPending()&&!review?.hasPending()&&!review?.isOpen()&&opener&&current){const target=opener;const latest=await request(target.dataset.url);if(dialog.open&&opener===target&&!dirty&&!busy&&epoch===writeEpoch&&!submitted?.hasPending()&&submittedEpoch===submitted?.epoch()&&!review?.hasPending()&&!review?.isOpen()&&reviewEpoch===review?.epoch())render(latest.state);}
    }catch(_){ }finally{reading=false;}
  };
  setInterval(refresh,30000);
  window.addEventListener('focus',refresh);
  window.addEventListener('storage',event=>{if(event.key==='return-arrival-updated')refresh();});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
  window.addEventListener('beforeunload',event=>{if(dirty||busy||submitted?.hasPending()||review?.hasPending()){event.preventDefault();event.returnValue='';}});
})();
