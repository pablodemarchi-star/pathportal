window.PackageReview={create(root,config,onUpdate){
  const section=root.querySelector('[data-package-review]'),columns=section.querySelector('[data-review-columns]');
  const modal=document.querySelector('[data-discrepancy-dialog]'),body=modal.querySelector('[data-discrepancy-rows]');
  const notice=modal.querySelector('[data-discrepancy-status]');
  let data,selected,selectedStep=1,drafts=[],pending=0,serial=Promise.resolve(),epoch=0,mainBusy=false;
  const make=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
  const column=()=>data?.controls.find(item=>item.key===selected);
  const control=()=>column()?.points.find(item=>item.number===selectedStep);
  const isBusy=()=>pending>0||mainBusy;
  const hasPending=()=>isBusy()||drafts.some(row=>row.dirty);
  const chip=(text,active,kind)=>{const node=make('button',text,'pr-chip'+(active?' is-selected is-'+kind:''));node.type='button';node.setAttribute('aria-pressed',String(active));return node;};
  const rich=(text,tag='p')=>{const node=make(tag);text.split('**').forEach((part,index)=>node.append(index%2?make('strong',part):document.createTextNode(part)));return node;};
  const sectionNames={A:'ABSENT EXAMS VERIFICATION',B:'SUBMITTED EXAMS – ROOM PACKAGE VERIFICATION',C:'FINAL RECONCILIATION AND SEALING'};
  const content=(number,names)=>({
    1:[`Verify that **all Absent ${names} exams** in the return package match the candidates on the Absent candidate list for this module, with no missing or additional exams:`],
    2:[`Confirm that **all Absent ${names} exams** have been placed in the designated storage area.`],
    3:['Check every room pack to ensure that:',['all Submitted exams are arranged **in the exact order shown on the candidate list attached to the front of the room pack**.',"**no Absent candidates’ exams** are included in the pack."]],
    4:['Check the candidate list attached to each room pack and ensure that:',['every Submitted candidate has a **tick (✓)**.','every Absent candidate is marked **Absent**.','the **entire row of every Absent candidate is highlighted**.']],
    5:[`Count and record the **total number of Submitted exams in each room pack**. Once all room packs have been checked, place them back inside the **Submitted ${names} return package**.`],
    6:['Confirm that the **total number of Submitted exams across all room packs** matches the total on the **Submitted candidate list for this module**, with no missing or additional exams.'],
    7:[`Once all verifications have been successfully completed, **reseal the ${names} return package** and write the **total number of Submitted exams** on the front label using a **black permanent marker**.`]
  })[number];
  const renderMain=()=>{
    if(!data)return;columns.replaceChildren();section.dataset.locked=data.enabled?'false':'true';section.setAttribute('aria-disabled',String(!data.enabled));
    const badge=section.querySelector('[data-review-status]');badge.textContent=data.completed?'Completed':data.started?'In progress':'Pending';badge.className='badge '+(data.completed?'rp-receipt-completed':data.started?'pr-progress':'rp-receipt-pending');
    section.querySelector('[data-review-locked]').hidden=data.enabled;
    for(const item of data.controls){
      const panel=make('article',undefined,'pr-column');const header=make('header',undefined,'pr-module-heading');header.append(make('h4',item.label+' module'),make('span',`${item.checked}/7 checked`,'pr-module-count'));panel.append(header);
      const firstReset=item.points.find(point=>point.reset);if(firstReset)panel.append(make('p',`Review required from point ${firstReset.number}. ${firstReset.reset_reason}`,'pr-warning'));
      const names=item.modules.join(' and ');
      for(const letter of ['A','B','C']){
        const group=make('section',undefined,'pr-stage');group.append(make('h5',letter+'. '+sectionNames[letter]));
        if(letter==='B')group.append(rich(`Open the **Submitted ${names} return package** and review each room pack individually.`));
        for(const point of item.points.filter(point=>point.section===letter)){
          const block=make('div',undefined,'pr-point'+(!point.can_edit&&point.status!=='Checked'?' is-locked':''));
          const top=make('div',undefined,'pr-control');const text=make('div',undefined,'pr-point-copy');text.append(make('h6',point.number+'. '+point.title));
          const [description,bullets]=content(point.number,names);text.append(rich(description));
          if(bullets){const list=make('ul');bullets.forEach(bullet=>list.append(rich(bullet,'li')));text.append(list);}
          if(point.number===6){const total=make('p',undefined,'pr-total');total.append(document.createTextNode('The total should be '),make('span',item.total??'Not available','pr-total-chip'));text.append(total);}
          top.append(text);const actions=make('div',undefined,'pr-control-actions');
          const checked=chip('Checked',point.status==='Checked','checked');checked.disabled=!point.can_edit||mainBusy;checked.addEventListener('click',()=>check(item.key,point));actions.append(checked);
          if(point.status==='Checked'){const reopen=make('button','Reopen','pr-reopen');reopen.type='button';reopen.disabled=!point.can_reopen||mainBusy;reopen.addEventListener('click',()=>reopenPoint(item.key,point));actions.append(reopen);}
          else{const discrepancy=chip('With discrepancy',point.status==='With discrepancy','discrepancy');discrepancy.disabled=!point.can_edit||mainBusy;discrepancy.addEventListener('click',()=>open(item.key,point.number));actions.append(discrepancy);}
          top.append(actions);block.append(top);
          if(point.reset){const reset=make('p','Review required','pr-reset-note');reset.title=point.reset_reason;block.append(reset);}
          if(point.number===1){
            if(!item.source_ready)block.append(make('p','Complete and verify the absence records in Attendance before reviewing these checks.','pr-warning'));
            const files=make('div',undefined,'pr-files');
            for(const file of item.files){const entry=make('div');entry.append(make('small',file.institution+' · '+file.module));const link=make('a',file.name);link.href=file.url;link.target='_blank';link.rel='noopener noreferrer';if(!data.enabled)link.tabIndex=-1;entry.append(link);files.append(entry);}
            if(item.no_absents)files.append(make('span','No absent candidates','pr-no-absents'));block.append(files);
          }
          if(point.discrepancies.length||point.history.length){const view=make('button',`View discrepancies and history (${point.discrepancies.length})`,'pr-history-link');view.type='button';view.disabled=!data.enabled;view.addEventListener('click',()=>open(item.key,point.number));block.append(view);}
          group.append(block);
        }
        panel.append(group);
      }
      const addition=item.addition;
      if(addition&&(item.checked===7||addition.files?.length)){
        const uploads=make('section',undefined,'pr-package-files');uploads.append(make('h5','Digitalisation bundles – Return packages to be shipped'));
        const locked=mainBusy||!data.can_edit||!data.enabled||item.checked!==7||!item.source_ready||addition.shipped;
        for(const file of addition.files||[]){const line=make('div',undefined,'pr-package-file'),link=make('a',file.name);link.href=file.url;link.target='_blank';link.rel='noopener noreferrer';line.append(link);const remove=make('button','×','icon-button');remove.type='button';remove.disabled=locked;remove.setAttribute('aria-label','Delete '+file.name);remove.addEventListener('click',()=>{if(confirm('Delete '+file.name+'? The file will be moved to the Drive trash.'))savePackageFiles(item,[],file.id);});line.append(remove);uploads.append(line);}
        if(!addition.shipped){const drop=make('label',undefined,'pr-package-drop'+(locked?' is-disabled':''));drop.append(make('strong','Drag and drop files'),make('small','Any format · At least one file required'));const input=make('input');input.type='file';input.multiple=true;input.disabled=locked;input.setAttribute('aria-label','Return package files — '+item.label);input.addEventListener('change',()=>savePackageFiles(item,[...input.files]));drop.append(input);['dragenter','dragover','dragleave','drop'].forEach(type=>drop.addEventListener(type,event=>{event.preventDefault();drop.classList.toggle('is-over',!locked&&['dragenter','dragover'].includes(type));}));drop.addEventListener('drop',event=>{if(!locked)savePackageFiles(item,[...event.dataTransfer.files]);});uploads.append(drop);}
        if(!addition.files?.length)uploads.append(make('small','Upload at least one file to enable Add to digitalisation bundle.'));panel.append(uploads);
      }

      if(addition){const footer=make('div',undefined,'pr-addition');const add=make('button',addition.added?'Added to bundle '+addition.bundle_code:addition.bundle_code?'Add to digitalisation bundle '+addition.bundle_code:'Add to digitalisation bundle','pr-add-bundle'+(addition.added?' is-added':''));add.type='button';add.disabled=mainBusy||!data.can_edit||!data.enabled||!item.source_ready||!addition.can_add;
        add.addEventListener('click',async()=>{if(mainBusy)return;mainBusy=true;epoch++;renderMain();const feedback=section.querySelector('[data-review-feedback]');feedback.textContent='Saving…';try{const body=new FormData();body.set('csrf_token',config.dataset.csrf);body.set('group',item.key);body.set('action','add_to_bundle');body.set('revision',addition.revision);const response=await fetch(data.url,{method:'POST',body,headers:{Accept:'application/json'}});const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||'The module could not be added.');data=result.review;onUpdate?.(result.return_package);feedback.textContent='Saved';}catch(error){feedback.textContent=error.message;}finally{mainBusy=false;epoch++;renderMain();}});
        footer.append(add);if(!addition.bundle_id)footer.append(make('p','Assign this session to a digitalisation bundle first.'));panel.append(footer);}
      columns.append(panel);
    }
  };
  const savePackageFiles=async(item,files,fileId)=>{
    if(mainBusy||!files.length&&!fileId)return;mainBusy=true;epoch++;renderMain();const feedback=section.querySelector('[data-review-feedback]');feedback.textContent='Saving…';
    try{const body=new FormData();body.set('csrf_token',config.dataset.csrf);body.set('group',item.key);body.set('revision',item.addition.revision);body.set('action',fileId?'delete':'upload');if(fileId){body.set('file_id',fileId);body.set('confirmed','1');}files.forEach(file=>body.append('documents',file));const response=await fetch(item.addition.files_url,{method:'POST',body,headers:{Accept:'application/json'}});const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||'The files could not be saved.');data=result.review;onUpdate?.(result.return_package);feedback.textContent='Saved';}catch(error){feedback.textContent=error.message;}finally{mainBusy=false;epoch++;renderMain();}
  };
  const history=()=>{
    const list=modal.querySelector('[data-discrepancy-history]');list.replaceChildren();
    for(const item of control()?.history||[]){const entry=make('li');entry.append(make('p',item.note));const at=new Date(/[Z]|[+-]\d\d:\d\d$/.test(item.date)?item.date:item.date+'Z');const details=item.payload?.after||item.payload?.before;if(details){const detail=make('details');detail.append(make('summary','View saved details'),make('p',details.description),make('p','Sinapsis changes: '+details.sinapsis_changes+' · '+details.status));if(details.staff?.length)detail.append(make('p','Staff: '+details.staff.map(id=>item.payload?.staff_names?.[id]||id).join(', ')));if(details.notes)detail.append(make('p',details.notes));entry.append(detail);}entry.append(make('small',new Intl.DateTimeFormat('en-GB',{dateStyle:'short',timeStyle:'short',timeZone:'America/Argentina/Buenos_Aires'}).format(at)+' · '+item.by));list.append(entry);}
  };
  const formState=row=>({id:row.id,description:row.description.value.trim(),sinapsis_changes:row.changes.value,staff:[...row.staff.querySelectorAll('input:checked')].map(input=>input.value),notes:row.notes.value.trim(),status:row.status});
  const rowStatus=row=>{
    row.inProcess.setAttribute('aria-pressed',String(row.status==='In process'));row.resolved.setAttribute('aria-pressed',String(row.status==='Resolved'));
    row.inProcess.className='pr-chip'+(row.status==='In process'?' is-selected is-process':'');row.resolved.className='pr-chip'+(row.status==='Resolved'?' is-selected is-checked':'');
    const otherDrafts=drafts.some(other=>other!==row&&(other.dirty||other.busy||!other.id));
    row.resolved.disabled=!control()?.can_edit||row.busy||otherDrafts||!row.description.value.trim()||!['Not required','Changed'].includes(row.changes.value);
    row.resolved.title=otherDrafts?'Save or remove the other draft rows before resolving this discrepancy.':row.changes.value==='Required'?'Complete required Sinapsis changes before resolving this discrepancy.':'';
  };
  const addRow=values=>{
    const row={id:values?.id||'',status:values?.status||'In process',dirty:false,busy:false,timer:null};
    const tr=make('tr');row.node=tr;
    const cell=input=>{const td=make('td');td.append(input);tr.append(td);return input;};
    row.description=make('textarea');row.description.rows=3;row.description.required=true;row.description.maxLength=10000;row.description.placeholder='Describe the discrepancy';row.description.value=values?.description||'';row.description.setAttribute('aria-label','Discrepancy description');cell(row.description);
    row.changes=make('select');row.changes.required=true;row.changes.setAttribute('aria-label','Sinapsis changes');
    for(const [value,label] of [['','Select status'],['Required','Required'],['Not required','Not required'],['Changed','Changed']]){const option=make('option',label);option.value=value;row.changes.append(option);}row.changes.value=values?.sinapsis_changes||'';cell(row.changes);
    row.staff=make('details',undefined,'pr-staff-picker');const summary=make('summary','Select staff');row.staff.append(summary);
    const options=make('div',undefined,'pr-staff-options');
    for(const person of data.staff){const label=make('label');const input=make('input');input.type='checkbox';input.value=person.id;input.checked=Boolean(values?.staff.includes(person.id));label.append(input,make('span',person.name+' · '+person.roles.join(', ')));options.append(label);}
    if(!data.staff.length)options.append(make('small','No staff assigned to this session.'));row.staff.append(options);cell(row.staff);
    const staffSummary=()=>{const checked=[...row.staff.querySelectorAll('input:checked')];summary.textContent=checked.length?checked.length+' staff selected':'Select staff';};staffSummary();
    row.notes=make('textarea');row.notes.rows=3;row.notes.maxLength=10000;row.notes.placeholder='Optional notes';row.notes.value=values?.notes||'';row.notes.setAttribute('aria-label','Additional notes');cell(row.notes);
    const statuses=make('div',undefined,'pr-row-status');row.inProcess=chip('In process',false,'process');row.resolved=chip('Resolved',false,'checked');statuses.append(row.inProcess,row.resolved);row.message=make('p','', 'pr-row-save');row.message.setAttribute('role','status');row.message.setAttribute('aria-live','polite');statuses.append(row.message);
    row.retry=make('button','Retry','pr-history-link');row.retry.type='button';row.retry.hidden=true;row.retry.addEventListener('click',()=>queue(row));statuses.append(row.retry);cell(statuses);
    const remove=make('button','×','icon-button pr-remove');remove.type='button';remove.setAttribute('aria-label','Delete discrepancy');remove.addEventListener('click',()=>{if(row.id&&drafts.some(other=>other!==row&&(other.dirty||other.busy||!other.id))){notice.textContent='Save or remove the other draft rows before deleting this discrepancy.';return;}if(!confirm('Delete this discrepancy? Its history will be retained.'))return;if(row.id)queue(row,'delete');else{clearTimeout(row.timer);drafts=drafts.filter(item=>item!==row);tr.remove();drafts.forEach(rowStatus);}});cell(remove);
    const mark=()=>{if(!control()?.can_edit||row.busy)return;row.dirty=true;row.message.textContent='Unsaved changes';row.retry.hidden=true;staffSummary();if(row.changes.value==='Required')row.status='In process';drafts.forEach(rowStatus);clearTimeout(row.timer);row.timer=setTimeout(()=>queue(row),650);};
    row.description.addEventListener('input',mark);row.notes.addEventListener('input',mark);row.changes.addEventListener('change',mark);row.staff.addEventListener('change',mark);
    row.inProcess.addEventListener('click',()=>{row.status='In process';mark();});row.resolved.addEventListener('click',()=>{row.status='Resolved';mark();});
    row.inputs=[...tr.querySelectorAll('input,textarea,select,button')];row.inputs.forEach(input=>input.disabled=!control()?.can_edit);rowStatus(row);body.append(tr);drafts.push(row);drafts.forEach(rowStatus);return row;
  };
  const post=async fields=>{
    const body=new FormData();body.set('csrf_token',config.dataset.csrf);body.set('group',selected);body.set('step',selectedStep);body.set('revision',control().revision);
    for(const [key,value] of Object.entries(fields)){if(Array.isArray(value))value.forEach(item=>body.append(key,item));else body.set(key,value);}
    const response=await fetch(data.url,{method:'POST',body,headers:{Accept:'application/json'},cache:'no-store'});const result=await response.json();
    if(!response.ok||!result.ok)throw new Error(result.error||'The package review could not be saved.');onUpdate?.(result.return_package);return result.review;
  };
  const queue=(row,action='discrepancy')=>{
    clearTimeout(row.timer);if(row.busy||!control()?.can_edit)return;
    const values=formState(row);
    if(action!=='delete'&&(!values.description||!values.sinapsis_changes)){row.message.textContent='Complete the required fields to save.';return;}
    row.busy=true;row.dirty=true;pending++;epoch++;row.inputs.forEach(input=>input.disabled=true);row.retry.hidden=true;row.message.textContent='Saving…';modal.querySelector('[data-discrepancy-add]').disabled=true;drafts.forEach(rowStatus);
    serial=serial.then(async()=>{
      try{
        data=await post({...values,action,confirmed:action==='delete'?'1':''});
        const updated=control().discrepancies.find(item=>item.id===row.id)||(row.id?null:control().discrepancies.find(item=>!drafts.some(other=>other.id===item.id)));
        if(action==='delete'){row.node.remove();drafts=drafts.filter(item=>item!==row);}else{row.id=updated.id;row.dirty=false;row.message.textContent='Saved';}
        renderMain();history();notice.textContent=control().reset?control().reset_reason:'';modal.querySelector('[data-discrepancy-add]').disabled=!control().can_edit;
      }catch(error){row.message.textContent=error.message;row.retry.hidden=false;}
      finally{row.busy=false;pending--;epoch++;row.inputs.forEach(input=>input.disabled=!control()?.can_edit);modal.querySelector('[data-discrepancy-add]').disabled=pending>0||!control()?.can_edit;drafts.forEach(rowStatus);}
    });
  };
  async function check(key,item){
    if(mainBusy||!item.can_edit)return;
    mainBusy=true;epoch++;selected=key;selectedStep=item.number;const feedback=section.querySelector('[data-review-feedback]');feedback.textContent='Saving…';feedback.classList.remove('is-error');renderMain();
    try{data=await post({action:'checked'});feedback.textContent='Saved';renderMain();}
    catch(error){const feedback=section.querySelector('[data-review-feedback]');feedback.textContent=error.message;feedback.classList.add('is-error');}
    finally{mainBusy=false;epoch++;renderMain();}
  }
  function open(key,number){
    if(modal.open||isBusy())return;selected=key;selectedStep=number;drafts=[];body.replaceChildren();const item=control();
    modal.querySelector('[data-discrepancy-title]').textContent=column().label+' · '+item.number+'. '+item.title;notice.textContent=item.reset?item.reset_reason:'';
    modal.querySelector('[data-discrepancy-add]').disabled=!item.can_edit;
    for(const values of item.discrepancies)addRow(values);
    if(!item.discrepancies.length&&item.can_edit)addRow();history();modal.showModal();
  }
  const reopenDialog=document.querySelector('[data-review-reopen-dialog]');
  const password=reopenDialog.querySelector('[data-review-password]');
  let reopening=false;
  function reopenPoint(key,point){
    if(isBusy()||reopenDialog.open)return;selected=key;selectedStep=point.number;password.value='';
    reopenDialog.querySelector('[data-review-reopen-description]').textContent=`Reopen point ${point.number}: ${point.title}? This point and every following point in the ${column().label} column will require a new review. Discrepancies and history will be kept.`;
    reopenDialog.querySelector('[data-review-reopen-status]').textContent='';reopenDialog.showModal();password.focus();
  }
  const closeReopen=()=>{if(reopening)return;password.value='';reopenDialog.close();};
  reopenDialog.querySelector('[data-review-reopen-cancel]').addEventListener('click',closeReopen);
  reopenDialog.querySelector('[data-review-reopen-close]').addEventListener('click',closeReopen);
  reopenDialog.addEventListener('cancel',event=>{event.preventDefault();closeReopen();});
  reopenDialog.addEventListener('click',event=>{if(event.target!==reopenDialog)return;const r=reopenDialog.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeReopen();});
  reopenDialog.querySelector('form').addEventListener('submit',async event=>{
    event.preventDefault();if(reopening||!password.value)return;reopening=true;mainBusy=true;epoch++;
    const status=reopenDialog.querySelector('[data-review-reopen-status]');status.textContent='Saving…';
    const submit=reopenDialog.querySelector('[data-review-reopen-confirm]');submit.disabled=true;
    try{data=await post({action:'reopen',password:password.value});password.value='';reopenDialog.close();renderMain();}
    catch(error){status.textContent=error.message;password.value='';password.focus();}
    finally{reopening=false;mainBusy=false;submit.disabled=false;epoch++;renderMain();}
  });
  const close=()=>{if(isBusy()){notice.textContent='Please wait while the changes are saved.';return;}if(drafts.some(row=>row.dirty)&&!confirm('Close discrepancies? Incomplete or unsaved entries will be discarded.'))return;drafts.forEach(row=>clearTimeout(row.timer));drafts=[];modal.close();};
  modal.querySelector('[data-discrepancy-close]').addEventListener('click',close);modal.querySelector('[data-discrepancy-add]').addEventListener('click',()=>addRow());
  modal.addEventListener('cancel',event=>{event.preventDefault();close();});modal.addEventListener('click',event=>{if(event.target!==modal)return;const r=modal.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)close();});
  return{render(value){if(!value||hasPending()||modal.open||reopenDialog.open)return;data=value;renderMain();},setGate(enabled){if(data){data.enabled=enabled;data.controls.forEach(item=>{let previous=true;item.points.forEach(point=>{point.can_edit=enabled&&data.can_edit&&item.source_ready&&previous&&point.status!=='Checked';point.can_reopen=enabled&&data.can_edit&&previous&&point.status==='Checked';previous=previous&&point.status==='Checked';});});renderMain();}},hasPending,isBusy,isOpen:()=>modal.open||reopenDialog.open,epoch:()=>epoch,reset(){drafts.forEach(row=>clearTimeout(row.timer));drafts=[];data=null;epoch++;columns.replaceChildren();}};
}};
