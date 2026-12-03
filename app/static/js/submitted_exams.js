/* Per-session Sinapsis submissions; each module saves independently. */
window.ReturnSubmittedExams={create(dialog,config,onUpdate){
  const section=dialog.querySelector('[data-submitted-exams]');
  const cards=section.querySelector('[data-submitted-cards]');
  const badge=section.querySelector('[data-submitted-status]');
  const drafts=new Map();let state,writeEpoch=0,shipmentPassword='',authorising=false;
  const make=(tag,text,className)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(className)node.className=className;return node;};
  const pending=()=>[...drafts.values()].some(card=>card.dirty||card.busy);
  const render=data=>{
    if(!data||pending())return;
    state=data;drafts.clear();cards.replaceChildren();
    section.dataset.locked=data.enabled===false?'true':'false';
    section.setAttribute('aria-disabled',data.enabled===false?'true':'false');
    badge.textContent=data.completed?'Completed':'Pending';badge.className='badge '+(data.completed?'rp-receipt-completed':'rp-receipt-pending');
    const supervisors=section.querySelector('[data-submitted-supervisors]');supervisors.replaceChildren();
    (data.supervisors.length?data.supervisors:['Supervisor not assigned']).forEach(name=>supervisors.append(make('span',name,'rp-session-chip')));
    section.querySelector('[data-submitted-locked]').hidden=data.enabled!==false;
    if(data.shipped){const notice=make('div',undefined,'rp-shipped-protection');notice.append(make('span',shipmentPassword?'Shipped records · Authorised editing for this visit':'This bundle has been shipped. Submitted records are protected.'));if(!shipmentPassword&&data.can_edit){const unlock=make('button','Edit shipped records','secondary-button');unlock.type='button';unlock.disabled=authorising;unlock.addEventListener('click',async()=>{if(authorising)return;authorising=true;unlock.disabled=true;const target=data.url;try{const password=await window.requestShipmentEditPassword('Enter the authorisation password to correct Submitted totals or replace files for this shipped bundle.');if(password===null)return;const body=new FormData();body.set('csrf_token',config.dataset.csrf);body.set('action','authorise');body.set('password',password);const response=await fetch(target,{method:'POST',body,headers:{Accept:'application/json'},cache:'no-store'}),result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||'Authorisation failed.');if(state?.url===target){shipmentPassword=password;render(state);}}catch(error){notice.querySelector('span').textContent=error.message;}finally{authorising=false;unlock.disabled=false;}});notice.append(unlock);}cards.append(notice);}
    for(const item of data.cards){
      const card={item,dirty:false,busy:false,file:null,action:'count',timer:null};drafts.set(item.module,card);
      const article=make('article',undefined,'rp-submitted-card');
      const heading=make('header');heading.append(make('small',data.name,'rp-submitted-session'),make('h4',item.module));article.append(heading);
      const fields=make('fieldset');fields.disabled=!data.can_edit||data.shipped&&!shipmentPassword;
      const drop=make('label',undefined,'pa-drop rp-submitted-drop');
      drop.append(make('strong','Submitted exams'),make('span','Drop or select one Excel file (.xlsx / .xls)'));
      const upload=make('input');upload.type='file';upload.accept='.xlsx,.xls';upload.setAttribute('aria-label',`Submitted exams — ${item.module}`);drop.append(upload);fields.append(drop);
      const saved=make('div',undefined,'rp-submitted-file');
      if(item.file){const link=make('a',item.file.name);link.href=item.file.url;link.target='_blank';link.rel='noopener noreferrer';if(data.enabled===false)link.tabIndex=-1;saved.append(link);
        const remove=make('button','×','icon-button rp-submitted-remove');remove.type='button';remove.setAttribute('aria-label',`Remove submitted exams — ${item.module}`);
        remove.addEventListener('click',()=>{if(!confirm('Remove this Excel file? It will be moved to the Drive trash.'))return;card.action='delete';card.file=null;card.dirty=true;save(card);});if(!data.shipped)saved.append(remove);}
      fields.append(saved);
      const countLabel=make('label','Total number of candidates:','rp-submitted-count');
      const count=make('input');count.type='number';count.min='1';count.max='2147483647';count.step='1';count.required=true;count.inputMode='numeric';count.placeholder='1 or more';count.value=item.count??'';countLabel.append(count);fields.append(countLabel);article.append(fields);
      const status=make('p','', 'rp-submitted-save');status.setAttribute('role','status');status.setAttribute('aria-live','polite');article.append(status);
      const retry=make('button','Retry','link-button rp-submitted-retry');retry.type='button';retry.hidden=true;retry.addEventListener('click',()=>save(card));article.append(retry);
      Object.assign(card,{fields,count,status,retry,upload});
      const queue=()=>{card.dirty=true;status.textContent='Unsaved changes';clearTimeout(card.timer);card.timer=setTimeout(()=>save(card),650);};
      count.addEventListener('input',()=>{card.action=card.file?'upload':'count';queue();});
      const choose=files=>{
        if(card.busy||!data.can_edit||data.shipped&&!shipmentPassword)return;
        if(files.length!==1||!/\.(xlsx|xls)$/i.test(files[0].name)){status.textContent='Select exactly one Excel file (.xlsx or .xls).';status.classList.add('is-error');return;}
        card.file=files[0];card.action='upload';card.dirty=true;save(card);
      };
      upload.addEventListener('change',()=>choose([...upload.files]));
      ['dragenter','dragover'].forEach(type=>drop.addEventListener(type,event=>{event.preventDefault();if(data.can_edit&&(!data.shipped||shipmentPassword)&&!card.busy)drop.classList.add('is-over');}));
      ['dragleave','drop'].forEach(type=>drop.addEventListener(type,event=>{event.preventDefault();drop.classList.remove('is-over');}));
      drop.addEventListener('drop',event=>choose([...event.dataTransfer.files]));
      cards.append(article);
    }
    if(!data.cards.length)cards.append(make('p','No exam modules are configured for this session.','rp-date-help'));
  };
  const updateCompletion=()=>{
    const complete=state.cards.length>0&&state.cards.every(item=>item.file&&item.count>=1);
    badge.textContent=complete?'Completed':'Pending';badge.className='badge '+(complete?'rp-receipt-completed':'rp-receipt-pending');
  };
  async function save(card){
    clearTimeout(card.timer);
    if(card.busy||!card.dirty||!state?.can_edit||state.shipped&&!shipmentPassword)return;
    const value=card.count.value.trim();
    if(value&&(!/^[0-9]+$/.test(value)||Number(value)<1||Number(value)>2147483647)){
      card.status.textContent='Enter a whole number of at least 1.';card.status.classList.add('is-error');return;
    }
    if(card.action==='count'&&!value){card.status.textContent='Total number of candidates is required.';return;}
    const body=new FormData();body.set('csrf_token',config.dataset.csrf);body.set('module',card.item.module);body.set('revision',card.item.revision);body.set('action',card.action);body.set('count',value);
    if(shipmentPassword)body.set('password',shipmentPassword);
    if(card.file)body.set('document',card.file);
    writeEpoch++;card.busy=true;card.fields.disabled=true;card.retry.hidden=true;card.status.classList.remove('is-error');card.status.textContent='Saving…';
    try{
      const response=await fetch(state.url,{method:'POST',body,headers:{Accept:'application/json'},cache:'no-store'});const result=await response.json();
      if(!response.ok||!result.ok)throw new Error(result.error||'The submitted exam records could not be saved.');
      const latest=result.submitted_exams;const updated=latest.cards.find(item=>item.module===card.item.module);
      // Update only this card: never discard another module's in-progress draft.
      state.cards=state.cards.map(item=>item.module===updated.module?updated:item);card.item=updated;card.dirty=false;card.file=null;card.action='count';
      const saved=card.fields.querySelector('.rp-submitted-file');saved.replaceChildren();
      if(updated.file){const link=make('a',updated.file.name);link.href=updated.file.url;link.target='_blank';link.rel='noopener noreferrer';saved.append(link);
        const remove=make('button','×','icon-button rp-submitted-remove');remove.type='button';remove.setAttribute('aria-label',`Remove submitted exams — ${updated.module}`);remove.addEventListener('click',()=>{if(confirm('Remove this Excel file? It will be moved to the Drive trash.')){card.action='delete';card.dirty=true;save(card);}});if(!state.shipped)saved.append(remove);}
      card.upload.value='';card.status.textContent='Saved';updateCompletion();onUpdate?.(latest,result.return_package);
    }catch(error){card.status.textContent=error.message;card.status.classList.add('is-error');card.retry.hidden=false;}
    finally{writeEpoch++;card.busy=false;card.fields.disabled=!state.can_edit||state.shipped&&!shipmentPassword;}
  }
  return {render,hasPending:pending,epoch:()=>writeEpoch,isBusy:()=>authorising||[...drafts.values()].some(card=>card.busy),reset(){writeEpoch++;shipmentPassword='';for(const card of drafts.values())clearTimeout(card.timer);drafts.clear();state=null;cards.replaceChildren();}};
}};
