/* Manual Sinapsis confirmations for approved absence reviews. */
(() => {
 window.createAttendanceRescheduling=({body,getState,hasPending,save,heading,report})=>{
  const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const moduleLabel=name=>({'Listening and speaking':'Listening and Speaking','Reading and writing':'Reading and Writing'}[name]||name);
  const candidates=()=>getState().candidates.filter(candidate=>candidate.review_status==='Confirmed');
  const render=()=>{
   const state=getState(),rows=candidates();if(!rows.length)return '';
   return `<section class="pa-section pa-step pa-rescheduling" data-step="rescheduling" data-step-status="${esc(state.steps.rescheduling.status)}">
    ${heading('rescheduling',4,'Rescheduled candidates with approved absences')}
    <fieldset${!state.rescheduling_enabled||!state.can_edit?' disabled':''}>
    <div class="pa-table-scroll"><table class="pa-rescheduling-table"><thead><tr>${['Candidate number','Candidate full name','Institution','Absent modules','Rescheduled for','Credit balance','Considerations','Sinapsis session reassignment'].map(label=>`<th>${label}</th>`).join('')}</tr></thead><tbody>
    ${rows.map(candidate=>`<tr data-rescheduling-candidate="${candidate.id}" data-version="${esc(candidate.rescheduling_version)}">
     <td data-label="Candidate number">${esc(candidate.number)}</td><td data-label="Candidate full name">${esc(candidate.name)}</td><td data-label="Institution">${esc(candidate.institution_name)}</td>
     <td data-label="Absent modules">${candidate.modules.map(module=>`<span class="pa-module-chip">${esc(moduleLabel(module))}</span>`).join(' ')}</td>
     <td data-label="Rescheduled for">${esc(candidate.rescheduled_label)}</td><td data-label="Credit balance">${candidate.credit_applicable?esc(candidate.currency+' '+Number(candidate.credit_balance).toLocaleString('en-GB',{minimumFractionDigits:2,maximumFractionDigits:2})):'Not applicable'}</td>
     <td data-label="Considerations"><textarea data-rescheduling-considerations aria-label="Considerations for ${esc(candidate.name)}" rows="3" maxlength="10000" required>${esc(candidate.rescheduling_considerations)}</textarea><small>Required · saves when you leave this field</small></td>
     <td data-label="Sinapsis session reassignment">${candidate.sinapsis_updated?`<span class="pa-sinapsis-confirmed"><span>Rescheduled on Sinapsis</span> <button type="button" class="pa-remove" data-sinapsis-revert aria-label="Reopen Sinapsis reassignment for ${esc(candidate.name)}" title="Mark as pending">×</button></span>`:`<button type="button" class="secondary-button" data-sinapsis-mark${!(candidate.rescheduling_considerations||'').trim()?' disabled':''}>Mark as updated</button>`}</td>
    </tr>`).join('')}</tbody></table></div></fieldset></section>`;
  };
  const syncControls=()=>{
   const state=getState();if(!state)return;
   body.querySelectorAll('[data-rescheduling-candidate]').forEach(row=>{
    const candidate=state.candidates.find(item=>item.id===Number(row.dataset.reschedulingCandidate));if(!candidate)return;
    const field=row.querySelector('[data-rescheduling-considerations]');
    const blocked=hasPending()||!state.rescheduling_enabled||!state.can_edit;
    field.readOnly=blocked;
    const mark=row.querySelector('[data-sinapsis-mark]'),revert=row.querySelector('[data-sinapsis-revert]');
    if(mark)mark.disabled=blocked||!field.value.trim()||field.value.trim()!==(candidate.rescheduling_considerations||'').trim();
    if(revert)revert.disabled=blocked;
   });
  };
  const sync=()=>{
   const container=body.querySelector('[data-rescheduling]');if(!container)return;
   const active=document.activeElement;
   const focused=container.contains(active)&&active.matches('[data-rescheduling-considerations]');
   const draft=focused?{id:active.closest('[data-rescheduling-candidate]').dataset.reschedulingCandidate,value:active.value,start:active.selectionStart,end:active.selectionEnd}:null;
   container.innerHTML=render();
   if(draft){const input=container.querySelector(`[data-rescheduling-candidate="${draft.id}"] textarea`);if(input){input.value=draft.value;input.focus();input.setSelectionRange(draft.start,draft.end);}}
   syncControls();
  };
  const payload=(row,action,value)=>({action,value,candidate_id:row.dataset.reschedulingCandidate,
   candidate_version:row.dataset.version,revision:String(getState().revision)});
  body.addEventListener('input',event=>{if(event.target.matches('[data-rescheduling-considerations]'))syncControls();});
  body.addEventListener('change',async event=>{
   const field=event.target;if(!field.matches('[data-rescheduling-considerations]'))return;
   const state=getState();if(hasPending()||!state.can_edit||!state.rescheduling_enabled)return;
   const row=field.closest('[data-rescheduling-candidate]');
   const candidate=state.candidates.find(item=>item.id===Number(row.dataset.reschedulingCandidate));
   if(field.value.trim()===(candidate.rescheduling_considerations||'').trim())return;
   await save(payload(row,'rescheduling_considerations',field.value));syncControls();
  });
  body.addEventListener('click',async event=>{
   const button=event.target.closest('[data-sinapsis-mark],[data-sinapsis-revert]');if(!button||button.disabled)return;
   const state=getState();if(hasPending()||!state.can_edit||!state.rescheduling_enabled)return;
   const row=button.closest('[data-rescheduling-candidate]');
   const candidate=state.candidates.find(item=>item.id===Number(row.dataset.reschedulingCandidate));
   const draft=row.querySelector('textarea').value.trim();
   if(button.matches('[data-sinapsis-mark]')&&(!draft||draft!==(candidate.rescheduling_considerations||'').trim())){
    report('Enter and save Considerations before marking this candidate as updated.',true);return;
   }
   await save(payload(row,'sinapsis_reassignment',button.matches('[data-sinapsis-mark]')?'1':'0'));syncControls();
  });
  return {render,sync,syncControls};
 };
})();
