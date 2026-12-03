(() => {
  const opener=document.querySelector('[data-digitalisation-open]'),dialog=document.querySelector('[data-digitalisation-dialog]');if(!opener||!dialog)return;
  const list=dialog.querySelector('[data-dbd-sessions]'),bundles=dialog.querySelector('[data-dbd-bundles]'),status=dialog.querySelector('[data-dbd-status]');
  const search=dialog.querySelector('[data-dbd-search]'),createDate=dialog.querySelector('[data-dbd-create-date]'),createButton=dialog.querySelector('[data-dbd-create]');
  let state,selected=new Set(),drafts=new Map(),addresses=new Map(),criteria=new Map(),pending=0,serial=Promise.resolve(),loading=false,epoch=0,creationIntent='',creationKey='',requestedBundle='';
  const make=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
  const inform=(text,error=false)=>{status.textContent=text;status.classList.toggle('is-error',error);};
  const mask=value=>value.replace(/\D/g,'').slice(0,8).replace(/^(\d{2})(\d)/,'$1/$2').replace(/^(\d{2}\/\d{2})(\d)/,'$1/$2');
  const iso=value=>{if(!/^\d{2}\/\d{2}\/\d{4}$/.test(value||''))return '';const [d,m,y]=value.split('/').map(Number),date=new Date(Date.UTC(y,m-1,d));return y>=100&&date.getUTCFullYear()===y&&date.getUTCMonth()===m-1&&date.getUTCDate()===d?`${y.toString().padStart(4,'0')}-${String(m).padStart(2,'0')}-${String(d).padStart(2,'0')}`:'';};
  const dirty=()=>[...drafts.values(),...addresses.values(),...criteria.values()].some(draft=>draft.dirty)||Boolean(createDate.value);
  const selectedRows=()=>state?.sessions.filter(item=>selected.has(item.id))||[];
  const latest=rows=>rows.reduce((maximum,item)=>item.arrival_iso>maximum?item.arrival_iso:maximum,'');
  const dateError=(value,rows)=>!iso(value)?'Enter a valid Shipment date (dd/mm/yyyy).':rows.some(item=>!item.arrival_iso)?'Configure Estimated arrival date for every session first.':iso(value)<latest(rows)?'Shipment date must be on or after '+latest(rows).split('-').reverse().join('/')+'.':'';
  const revisions=()=>{
    const values={};state.bundles.forEach(item=>values[item.id]=item.revision);state.sessions.forEach(item=>{if(item.bundle_id)values[item.bundle_id]=item.owner_revision;});return values;
  };
  const request=async options=>{
    const response=await fetch(opener.dataset.url,{cache:'no-store',headers:{Accept:'application/json'},...options});let result;try{result=await response.json();}catch(_){throw new Error('The request could not be completed. Your entries have been kept; please retry.');}
    if(!response.ok||!result.ok){const error=new Error(result.error||'Digitalisation bundles could not be loaded.');error.state=result.state;throw error;}return result.state;
  };
  const render=()=>{
    if(!state)return;window.updateDigitalisationAlerts?.(state.alerts);
    const assignmentCodes=new Map(state.sessions.map(item=>[String(item.id),item.bundle_code||'']));
    document.querySelectorAll('[data-post-digitalisation]').forEach(tag=>{if(!assignmentCodes.has(tag.dataset.postDigitalisation))return;const code=assignmentCodes.get(tag.dataset.postDigitalisation);tag.textContent=code||'Unassigned to Digitalisation bundle';tag.classList.toggle('is-unassigned',!code);const row=tag.closest?.('[data-post-row]'),session=state.sessions.find(item=>String(item.id)===tag.dataset.postDigitalisation);if(row&&session){row.dataset.bundleSortRank=session.bundle_id?(session.bundle_shipped?'2':'0'):'1';row.dataset.bundleSortDate=session.bundle_shipment_iso||'';row.dataset.bundleSortId=String(session.bundle_id||0);}});
    window.sortPostRows?.();
    const active=document.activeElement,bundleFocus=active?.dataset?.dbdBundleDate,addressFocus=active?.dataset?.dbdBundleAddress,criteriaFocus=active?.dataset?.dbdCriteria,sessionFocus=active?.dataset?.dbdSessionId,position=active?.selectionStart;
    for(const id of selected)if(!state.sessions.some(item=>item.id===id&&item.can_assign&&!item.bundle_id))selected.delete(id);
    dialog.querySelector('[data-dbd-body]').hidden=false;list.replaceChildren();bundles.replaceChildren();
    const visible=state.sessions.filter(item=>item.name.toLowerCase().includes(search.value.toLowerCase()));
    for(const item of visible){
      const label=make('label',undefined,'dbd-session'+(!item.can_assign||item.bundle_id?' is-unavailable':''));const check=make('input');check.type='checkbox';check.dataset.dbdSessionId=String(item.id);check.checked=selected.has(item.id);check.disabled=!state.can_edit||!item.can_assign||Boolean(item.bundle_id);check.setAttribute('aria-label','Select '+item.name);
      check.addEventListener('change',()=>{if(check.checked)selected.add(item.id);else selected.delete(item.id);render();});
      const identity=make('span',undefined,'dbd-session-name'),meta=make('span',undefined,'dbd-session-meta');meta.append(make('small',item.date));
      if(item.bundle_code)meta.append(make('span',item.bundle_code+(item.bundle_shipped?' · Shipped':''),'dbd-owner'));identity.append(make('strong',item.name),meta);label.append(check,identity);
      const arrival=make('span',undefined,'dbd-arrival');arrival.append(make('small','Estimated arrival'),make('strong',item.arrival||'Not configured'));label.append(arrival);list.append(label);
    }
    if(!visible.length)list.append(make('p','No matching Onsite sessions.','dbd-empty'));
    dialog.querySelector('[data-dbd-selected]').textContent=selected.size+' selected';
    createDate.disabled=!state.can_edit;createDate.required=true;createButton.disabled=!state.can_edit||pending>0||!selected.size||Boolean(dateError(createDate.value,selectedRows()));
    const selectedMinimum=latest(selectedRows()),createError=createDate.value.length===10?dateError(createDate.value,selectedRows()):'';const help=dialog.querySelector('[data-dbd-create-help]');help.textContent=createError||(selectedMinimum?'Earliest Shipment date: '+selectedMinimum.split('-').reverse().join('/'):'Shipment date is required.');help.classList.toggle('is-error',Boolean(createError));
    for(const item of state.bundles){
      const draft=drafts.get(item.id),card=make('article',undefined,'dbd-bundle'+(item.needs_review?' needs-review':'')+(requestedBundle===String(item.id)?' is-requested':''));card.dataset.dbdBundle=String(item.id);card.tabIndex=-1;
      const header=make('header',undefined,'dbd-bundle-heading');header.append(make('h4',item.code),make('span',item.sessions.length+' session'+(item.sessions.length===1?'':'s'),'dbd-counter'));
      const removeBundle=make('button','×','icon-button');removeBundle.type='button';removeBundle.disabled=!state.can_edit||pending>0||item.shipped;removeBundle.setAttribute('aria-label','Delete '+item.code);
      removeBundle.addEventListener('click',()=>{if(!confirm('Delete '+item.code+'? Its sessions will become available again. The bundle number will not be reused.'))return;const value=drafts.get(item.id);clearTimeout(value?.timer);clearTimeout(addresses.get(item.id)?.timer);mutate({action:'delete',bundle_id:item.id,confirmed:'1'},()=>{drafts.delete(item.id);addresses.delete(item.id);for(const [key,value] of criteria){if(key.startsWith(item.id+':')){clearTimeout(value.timer);criteria.delete(key);}}});});header.append(removeBundle);card.append(header);
      const label=make('label','Shipment date','dbd-date-field'),input=make('input');input.type='text';input.required=true;input.inputMode='numeric';input.placeholder='dd/mm/yyyy';input.maxLength=10;input.autocomplete='off';input.value=draft?.value??item.shipment_date;input.disabled=!state.can_edit||item.shipped;input.dataset.dbdBundleDate=String(item.id);input.setAttribute('aria-label','Shipment date for '+item.code);
      input.addEventListener('input',()=>{
        input.value=mask(input.value);let current=drafts.get(item.id)||{};clearTimeout(current.timer);current={...current,value:input.value,dirty:input.value!==state.bundles.find(bundle=>bundle.id===item.id)?.shipment_date,error:''};drafts.set(item.id,current);
        inform(current.dirty?'Unsaved changes':'Saved');current.timer=setTimeout(()=>saveDate(item.id),650);
      });
      label.append(input);card.append(label);
      if(item.minimum_date)card.append(make('small','Earliest Shipment date: '+item.minimum_date,'dbd-minimum'));
      const addressDraft=addresses.get(item.id),addressLabel=make('label','Shipment address','dbd-address-field'),address=make('textarea');
      address.rows=2;address.maxLength=2000;address.placeholder='Company, street address, city and postal code';address.value=addressDraft?.value??item.shipment_address??'';address.disabled=!state.can_edit||item.shipped;address.dataset.dbdBundleAddress=String(item.id);address.setAttribute('aria-label','Shipment address for '+item.code);
      address.addEventListener('input',()=>{let current=addresses.get(item.id)||{};clearTimeout(current.timer);current={...current,value:address.value,dirty:address.value.trim()!==(state.bundles.find(bundle=>bundle.id===item.id)?.shipment_address||''),error:''};addresses.set(item.id,current);inform(current.dirty?'Unsaved changes':'Saved');current.timer=setTimeout(()=>saveAddress(item.id),650);});addressLabel.append(address);card.append(addressLabel);
      const criteriaBox=make('div',undefined,'dbd-criteria');for(const [field,title] of [['exam_set_number','Exam set number'],['marking_criteria_l','Marking criteria set for L'],['marking_criteria_rw','Marking criteria set for RW'],...(item.has_pen?[['pen_marking_criteria_l','PEN Marking criteria set for L'],['pen_marking_criteria_rw','PEN Marking criteria set for RW']]:[])]){const key=item.id+':'+field,draft=criteria.get(key),label=make('label',title),input=make('input');input.type=field==='exam_set_number'?'text':'url';input.maxLength=field==='exam_set_number'?80:2000;input.required=true;input.value=draft?.value??item[field]??'';input.disabled=!state.can_edit;input.dataset.dbdCriteria=key;input.setAttribute('aria-label',title+' for '+item.code);input.addEventListener('input',()=>{const previous=criteria.get(key);clearTimeout(previous?.timer);const current={value:input.value,dirty:input.value.trim()!==(state.bundles.find(bundle=>bundle.id===item.id)?.[field]||'')};criteria.set(key,current);inform(current.dirty?'Unsaved changes':'Saved');current.timer=setTimeout(()=>saveCriteria(item.id,field),650);});label.append(input);criteriaBox.append(label);if(draft?.error){criteriaBox.append(make('p',draft.error,'dbd-error'));const retry=make('button','Retry criteria','dbd-retry');retry.type='button';retry.disabled=pending>0;retry.addEventListener('click',()=>saveCriteria(item.id,field));criteriaBox.append(retry);}}card.append(criteriaBox);
      if(!item.shipped&&!item.shipment_address)card.append(make('small','Required before confirming Shipped.','dbd-address-help'));
      if(addressDraft?.error){card.append(make('p',addressDraft.error,'dbd-error'));const retry=make('button','Retry address','dbd-retry');retry.type='button';retry.disabled=pending>0;retry.addEventListener('click',()=>saveAddress(item.id));card.append(retry);}
      if(item.warning){const warning=make('p',item.warning,'dbd-warning');warning.setAttribute('role','alert');card.append(warning);}
      if(draft?.error){const error=make('p',draft.error,'dbd-error');error.setAttribute('role','status');card.append(error);const retry=make('button','Retry','dbd-retry');retry.type='button';retry.disabled=pending>0;retry.addEventListener('click',()=>saveDate(item.id));card.append(retry);}
      const members=make('div',undefined,'dbd-members');
      for(const member of item.sessions){const row=make('div',undefined,'dbd-member'+(member.added_to_bundle?' is-added':''));row.setAttribute('aria-label',member.name+(member.added_to_bundle?' — All modules added to bundle':''));const name=make('span');name.append(make('strong',member.name),make('small','Estimated arrival: '+(member.arrival||'Not configured')));row.append(name);
        const remove=make('button','×','icon-button');remove.type='button';remove.disabled=!state.can_edit||pending>0||item.shipped;remove.setAttribute('aria-label','Remove '+member.name+' from '+item.code);remove.addEventListener('click',()=>mutate({action:'remove',bundle_id:item.id,session_ids:[member.id]}));row.append(remove);members.append(row);}
      if(!item.sessions.length)members.append(make('p','No sessions in this bundle.','dbd-empty'));card.append(members);
      const move=make('button','Add selected here','secondary-button dbd-move');move.type='button';move.disabled=!state.can_edit||pending>0||item.shipped||!selected.size||selectedRows().every(row=>row.bundle_id===item.id);
      move.addEventListener('click',()=>{
        const ids=[...selected],value=drafts.get(item.id)?.value??item.shipment_date;
        const all=[...item.sessions,...selectedRows().filter(row=>!item.sessions.some(member=>member.id===row.id))];const error=dateError(value,all);
        if(error){inform(error,true);return;}
        clearTimeout(drafts.get(item.id)?.timer);
        mutate({action:'move',bundle_id:item.id,shipment_date:value,session_ids:ids},()=>{ids.forEach(id=>selected.delete(id));if(drafts.get(item.id)?.value===value)drafts.delete(item.id);});
      });card.append(move);
      if(item.shipped)card.append(make('span','Shipped','dbd-shipped'));
      else{const ship=make('button','Confirm Shipped','secondary-button dbd-ship');ship.type='button';ship.disabled=!(state.can_confirm_ship??state.can_edit)||pending>0||!item.can_ship||Boolean(drafts.get(item.id)?.dirty||addresses.get(item.id)?.dirty||[...criteria].some(([key,value])=>key.startsWith(item.id+':')&&value.dirty));ship.addEventListener('click',()=>{if(pending||drafts.get(item.id)?.dirty||addresses.get(item.id)?.dirty||[...criteria].some(([key,value])=>key.startsWith(item.id+':')&&value.dirty)){inform('Please wait until the bundle changes are saved.');return;}if(confirm('Confirm that '+item.code+' has been shipped? Its sessions, Shipment date and Shipment address will be locked.'))mutate({action:'ship',bundle_id:item.id,confirmed:'1'});});card.append(ship);if(item.ship_reasons?.length){const requirements=make('details',undefined,'dbd-requirements');requirements.append(make('summary','Shipment requirements ('+item.ship_reasons.length+')'));const reasons=make('ul');item.ship_reasons.forEach(reason=>reasons.append(make('li',reason)));requirements.append(reasons);card.append(requirements);}}
      bundles.append(card);
    }
    if(!state.bundles.length)bundles.append(make('p','No bundles yet. Select sessions and create the first one.','dbd-empty'));
    if(criteriaFocus){const input=[...bundles.querySelectorAll('[data-dbd-criteria]')].find(node=>node.dataset.dbdCriteria===criteriaFocus);input?.focus();if(input&&position!==null)input.setSelectionRange(Math.min(position,input.value.length),Math.min(position,input.value.length));}
    if(addressFocus){const input=[...bundles.querySelectorAll('[data-dbd-bundle-address]')].find(node=>node.dataset.dbdBundleAddress===addressFocus);input?.focus();if(input&&position!==null)input.setSelectionRange(Math.min(position,input.value.length),Math.min(position,input.value.length));}
    if(sessionFocus){[...list.querySelectorAll('[data-dbd-session-id]')].find(node=>node.dataset.dbdSessionId===sessionFocus)?.focus();}
    if(bundleFocus){const input=[...bundles.querySelectorAll('[data-dbd-bundle-date]')].find(node=>node.dataset.dbdBundleDate===bundleFocus);input?.focus();if(input&&position!==null)input.setSelectionRange(Math.min(position,input.value.length),Math.min(position,input.value.length));}
  };
  const mutate=(fields,afterSuccess,onError)=>{
    pending++;epoch++;render();inform('Saving…');
    serial=serial.then(async()=>{
      try{
        const body=new FormData();body.set('year',state.year);body.set('csrf_token',dialog.dataset.csrf);body.set('revisions',JSON.stringify(revisions()));
        for(const [key,value] of Object.entries(fields)){if(Array.isArray(value))value.forEach(item=>body.append(key,item));else body.set(key,value);}
        state=await request({method:'POST',body});afterSuccess?.();inform('Saved');
      }catch(error){if(error.state)state=error.state;onError?.(error.message);inform(error.message,true);}
      finally{pending--;epoch++;render();}
    });return serial;
  };
  const saveDate=id=>{
    const draft=drafts.get(id),bundle=state?.bundles.find(item=>item.id===id);if(!draft?.dirty||draft.saving||!bundle)return;
    clearTimeout(draft.timer);const error=dateError(draft.value,bundle.sessions);
    if(error){draft.error=error;render();return;}
    const value=draft.value;draft.saving=true;draft.error='';
    mutate({action:'date',bundle_id:id,shipment_date:value},()=>{const current=drafts.get(id);if(current?.value===value)drafts.delete(id);},message=>{const current=drafts.get(id);if(current)current.error=message;}).then(()=>{
      const current=drafts.get(id);if(current){current.saving=false;if(current.value!==value)saveDate(id);}
    });
  };
  const saveCriteria=async(id,field)=>{
    const key=id+':'+field,draft=criteria.get(key);if(!draft?.dirty||draft.saving)return;clearTimeout(draft.timer);const value=draft.value.trim();if(!value)return;draft.saving=true;
    let password='';if(state?.bundles.find(bundle=>bundle.id===id)?.shipped){password=await window.requestShipmentEditPassword('This bundle has been shipped. Enter the authorisation password to change its marking criteria.');if(password===null){criteria.delete(key);render();return;}}
    mutate({action:'criteria',bundle_id:id,field,value,password},()=>{if(criteria.get(key)?.value.trim()===value)criteria.delete(key);},message=>{if(criteria.has(key))criteria.get(key).error=message;}).then(()=>{const current=criteria.get(key);if(current){current.saving=false;if(current.value.trim()!==value)saveCriteria(id,field);}});
  };
  const saveAddress=id=>{
    const draft=addresses.get(id),bundle=state?.bundles.find(item=>item.id===id);if(!draft?.dirty||draft.saving||!bundle||bundle.shipped)return;
    clearTimeout(draft.timer);if(draft.value.trim().length>2000){draft.error='Shipment address must not exceed 2,000 characters.';render();return;}
    const value=draft.value;draft.saving=true;draft.error='';
    mutate({action:'address',bundle_id:id,shipment_address:value.trim()},()=>{if(addresses.get(id)?.value===value)addresses.delete(id);},message=>{const current=addresses.get(id);if(current)current.error=message;}).then(()=>{const current=addresses.get(id);if(current){current.saving=false;if(current.value!==value)saveAddress(id);}});
  };
  createButton.addEventListener('click',()=>{
    if(!state?.can_edit||pending||!selected.size)return;const ids=[...selected],value=createDate.value,error=dateError(value,selectedRows());if(error){inform(error,true);return;}
    const intent=JSON.stringify([[...ids].sort((a,b)=>a-b),value]);if(intent!==creationIntent){creationIntent=intent;creationKey=crypto.randomUUID();}
    mutate({action:'create',request_key:creationKey,shipment_date:value,session_ids:ids},()=>{ids.forEach(id=>selected.delete(id));if(createDate.value===value)createDate.value='';creationIntent='';creationKey='';});
  });
  search.addEventListener('input',render);createDate.addEventListener('input',()=>{createDate.value=mask(createDate.value);render();});
  const focusBundle=()=>{if(!requestedBundle)return;const card=[...bundles.querySelectorAll('[data-dbd-bundle]')].find(node=>node.dataset.dbdBundle===requestedBundle);card?.scrollIntoView?.({block:'nearest',behavior:'smooth'});card?.focus();requestedBundle='';};
  const openBundle=async id=>{
    requestedBundle=id?String(id):'';if(dialog.open){render();focusBundle();return;}const token=++epoch;loading=true;creationIntent='';creationKey='';selected.clear();drafts.clear();addresses.clear();criteria.forEach(draft=>clearTimeout(draft.timer));criteria.clear();createDate.value='';search.value='';state=null;dialog.querySelector('[data-dbd-body]').hidden=true;dialog.showModal();inform('Loading digitalisation bundles…');
    try{const latest=await request();if(dialog.open&&token===epoch){state=latest;render();inform('');focusBundle();}}catch(error){if(dialog.open&&token===epoch)inform(error.message,true);}finally{if(token===epoch)loading=false;}
  };
  window.openDigitalisationBundle=openBundle;opener.addEventListener('click',()=>openBundle());
  const close=()=>{if(pending){inform('Saving… Please wait.');return;}if(dirty()&&!confirm('Close digitalisation bundling? Unsaved changes will be discarded.'))return;drafts.forEach(draft=>clearTimeout(draft.timer));addresses.forEach(draft=>clearTimeout(draft.timer));drafts.clear();addresses.clear();criteria.forEach(draft=>clearTimeout(draft.timer));criteria.clear();createDate.value='';epoch++;loading=false;dialog.close();opener.focus();};
  dialog.querySelector('[data-dbd-close]').addEventListener('click',close);dialog.addEventListener('cancel',event=>{event.preventDefault();close();});dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const r=dialog.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)close();});
  const refresh=async()=>{if(!dialog.open||loading||pending||dirty()||document.hidden)return;loading=true;const token=epoch;try{const latest=await request();if(dialog.open&&!pending&&!dirty()&&token===epoch){state=latest;render();}}catch(_){ }finally{loading=false;}};
  setInterval(refresh,30000);window.addEventListener('focus',refresh);window.addEventListener('storage',event=>{if(event.key==='return-arrival-updated')refresh();});
  if(dialog.dataset.openBundle)openBundle(dialog.dataset.openBundle);
  window.addEventListener('beforeunload',event=>{if(dialog.open&&(pending||dirty())){event.preventDefault();event.returnValue='';}});
})();
