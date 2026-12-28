(() => {
  const root=document.querySelector('[data-certificate-issuance]');if(!root)return;
  let state=JSON.parse(document.getElementById('ci-initial').textContent),busy=false,editing=null,detailsGroup=null,labelGroup=null,labelKind='label',preview=null;
  const base=root.dataset.api,csrf=root.dataset.csrf,filters=root.querySelector('[data-ci-filters]'),groups=root.querySelector('[data-ci-groups]'),feedback=root.querySelector('[data-ci-feedback]');
  const editor=root.querySelector('[data-ci-editor]'),editorForm=root.querySelector('[data-ci-editor-form]'),details=root.querySelector('[data-ci-details]'),detailsForm=root.querySelector('[data-ci-details-form]'),labelDialog=root.querySelector('[data-ci-label]'),labelForm=root.querySelector('[data-ci-label-form]'),importDialog=root.querySelector('[data-ci-import-dialog]'),historyDialog=root.querySelector('[data-ci-history]');
  const make=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=String(text);if(cls)node.className=cls;return node;};
  const message=(text,error=false)=>{feedback.textContent=text;feedback.classList.toggle('is-error',error);};
  const name=group=>group.names.join(' + ');
  const color=status=>({'In progress':'yellow','Verified':'violet','Payment and address request sent':'violet','Address request sent':'violet','Released':'blue','Issued':'blue','Beneficiary details request sent':'blue','Institution(s) notified':'green','Dispatched':'green','Payment received and label issued':'green','Label issued':'blue','Payment scheduled':'green'})[status]||'pending';
  const badge=(text,shade)=>make('span',text,'ci-status is-'+(shade||color(text)));
  function button(text,fn,danger=false){const node=make('button',text,'ci-text-button'+(danger?' is-danger':''));node.type='button';node.addEventListener('click',fn);return node;}
  function link(text,href){const node=make('a',text,'ci-label-link');node.href=href;node.target='_blank';node.rel='noopener noreferrer';return node;}
  function fd(values){const data=new FormData();data.set('csrf_token',csrf);for(const [key,value]of Object.entries(values))data.set(key,typeof value==='object'?JSON.stringify(value):String(value));return data;}
  async function request(path,options={}){
    const response=await fetch(base+path,{cache:'no-store',credentials:'same-origin',headers:{Accept:'application/json'},...options});
    if(response.redirected)throw Error('Your session has expired. Sign in again and refresh this page.');
    let result;try{result=await response.json();}catch(_){throw Error('The request could not be completed. Refresh the page and try again.');}
    if(!response.ok||!result.ok){const error=Error(result.error||'Could not save this change.');error.confirm=result.requires_confirmation;throw error;}
    return result;
  }
  function replace(group){const index=state.groups.findIndex(item=>item.id===group.id);if(index<0)state.groups.unshift(group);else state.groups[index]=group;render();}
  async function updateControl(group,action,value){
    if(busy)return;busy=true;message('Saving…');
    try{const data=fd({revision:group.revision,action,value});let result;try{result=await request(`/groups/${group.id}/control`,{method:'POST',body:data});}catch(error){if(!error.confirm)throw error;if(!window.confirm(error.message)){message('Change cancelled.');return;}data.set('confirmed','1');result=await request(`/groups/${group.id}/control`,{method:'POST',body:data});}replace(result.group);message('Saved.');}
    catch(error){message(error.message,true);}finally{busy=false;}
  }
  function statusControl(group,field,choices){
    const current=group[field];if(!state.can_edit||group.archived)return badge(current);
    const select=make('select',undefined,'ci-status is-'+color(current));select.setAttribute('aria-label',`${field.replaceAll('_',' ')} · ${name(group)}`);
    for(const value of choices){const option=make('option',value);option.value=value;option.selected=value===current;const allowed=field==='shipping_status'?group.shipping_allowed:field==='fees_status'?group.fees_allowed:null;if(field==='digital_status'&&value==='Institution(s) notified'&&!group.notification.available){option.disabled=true;option.title='Release digital certificates and complete any applicable paper dispatch first.';}if(allowed&&!allowed.includes(value)){option.disabled=true;option.title=value==='Pending'?'Uncheck Sent to return to Pending.':!group.initial_message.sent?'Mark Sent to unlock this step.':'Complete the previous step first.';}select.append(option);}
    select.value=current;
    select.addEventListener('change',()=>{const value=select.value;select.value=current;if(field==='paper_status'&&value==='Issued'&&!group.certificates_record){openRecord(group);return;}if(field==='shipping_status'&&value===group.label_status&&!group.label){openLabel(group);return;}updateControl(group,field,value);});return select;
  }
  function digitalDecision(group){
    if(!state.can_edit||group.archived)return badge('To be determined','undecided');
    const select=make('select',undefined,'ci-status is-undecided');select.setAttribute('aria-label','Digital certificates decision · '+name(group));
    for(const [value,label]of [['','To be determined'],['Yes','Yes'],['No','No']]){const option=make('option',label);option.value=value;select.append(option);}select.value='';
    select.addEventListener('change',async()=>{
      const choice=select.value;select.value='';if(!choice||busy)return;busy=true;message('Saving…');
      const data={year:group.year,names:group.names,paper:group.paper,digital:choice==='Yes',delivery:group.delivery,shipping_payment:group.shipping_payment,fees_payment:group.fees_payment};
      try{const result=await request(`/groups/${group.id}`,{method:'POST',body:fd({data,revision:group.revision})});replace(result.group);message('Digital certificate decision saved.');}
      catch(error){message(error.message,true);}finally{busy=false;}
    });return select;
  }
  async function copyInitialMessage(group,trigger,notification=false){
    if(busy)return;busy=true;trigger.disabled=true;message(notification?'Copying institution notification…':'Copying initial message…');
    try{const result=await request(`/groups/${group.id}/${notification?'notification':'initial-message'}`);await copyTextToClipboard(result.message);replace(result.group);message(notification?'Institution notification copied.':'Initial message copied.');}
    catch(error){message(error.message,true);}finally{busy=false;trigger.disabled=!(notification?group.notification:group.initial_message).available;}
  }
  function initialMessageControls(group,notification=false){
    const info=notification?group.notification:group.initial_message;
    const row=make('div',undefined,'ci-initial-message-row'),copy=make('button',undefined,'ci-copy-initial');copy.type='button';copy.dataset.viewOnlyAllowed='true';
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
    const rect=document.createElementNS('http://www.w3.org/2000/svg','rect');for(const [key,value]of Object.entries({x:9,y:9,width:10,height:10,rx:2}))rect.setAttribute(key,value);
    const path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d','M5 15V7a2 2 0 0 1 2-2h8');svg.append(rect,path);
    copy.append(svg,make('span',notification?'Notify institution':'Copy initial message'));copy.disabled=!info.available;copy.title=info.reason||'Copy the WhatsApp message';copy.addEventListener('click',()=>copyInitialMessage(group,copy,notification));
    const label=make('label',undefined,'ci-sent-control'),sent=make('input');sent.type='checkbox';sent.checked=info.sent;sent.disabled=!state.can_edit||group.archived||!info.available;sent.setAttribute('aria-label',(notification?'Institution notification Sent · ':'Initial message Sent · ')+name(group));
    sent.addEventListener('change',()=>{const value=sent.checked?'1':'0';sent.checked=info.sent;updateControl(group,notification?'notification_sent':'initial_message_sent',value);});
    if(info.sent_at)label.title='Sent by '+info.sent_by+' · '+new Date(info.sent_at).toLocaleString();
    label.append(sent,make('span','Sent'));row.append(copy,label);return row;
  }
  const kicker=(cell,text)=>cell.append(make('span',text,'ci-kicker'));
  const help=(cell,text)=>cell.append(make('p',text,'ci-help'));
  function cell(){return make('div',undefined,'ci-cell');}
  function shippingLabelControls(cell,group){
    if(!group.paper){cell.append(badge('Not applicable','na'));return;}
    cell.append(statusControl(group,'shipping_status',group.shipping_choices),make('span',group.shipping_payment?'Institution(s) pay shipping':'No shipping charge','ci-small-chip '+(group.shipping_payment?'is-payment-required':'is-no-charge')));
    const upload=button(group.label?'Replace':'Upload label PDF',()=>openLabel(group));upload.disabled=!group.label_upload_allowed;upload.title=group.label_upload_allowed?'Upload the shipping label PDF':'Mark Sent and complete the address request step first.';
    if(group.label){cell.append(link('View label PDF ↗',group.label.url));const actions=make('div',undefined,'ci-file-actions');if(state.can_edit&&!group.archived)actions.append(upload,button('Delete',()=>deleteLabel(group),true));cell.append(actions);}
    else{help(cell,'Label not issued yet.');if(state.can_edit&&!group.archived)cell.append(upload);}
  }
  function renderCard(group){
    const card=make('article',undefined,'ci-card'+(group.archived?' is-archived':''));card.dataset.groupId=group.id;card.setAttribute('aria-label','Institution group: '+name(group));
    const identity=cell();kicker(identity,`${group.names.length} institution${group.names.length===1?'':'s'} · ${group.year}${group.archived?' · Archived':''}`);
    const names=make('ul',undefined,'ci-institutions');for(const value of group.names)names.append(make('li',value));identity.append(names,initialMessageControls(group));if(group.notification.visible){identity.append(initialMessageControls(group,true));if(!group.notification.available)help(identity,group.notification.reason);}if(!group.initial_message.available)help(identity,group.initial_message.reason);
    const tools=make('div',undefined,'ci-group-tools');
    if(state.can_edit&&!group.archived)tools.append(button('Edit group',()=>openEditor(group)));
    tools.append(button('History',()=>openHistory(group)));
    if(state.can_edit)tools.append(button(group.archived?'Restore':'Archive',()=>{if(window.confirm((group.archived?'Restore':'Archive')+' this institution group?'))updateControl(group,'archive',group.archived?'0':'1');},!group.archived));identity.append(tools);card.append(identity);
    const digital=cell();kicker(digital,'Issuance status');digital.append(group.digital===null?digitalDecision(group):group.digital?statusControl(group,'digital_status',state.digital_choices):badge('Not applicable','na'));if(group.digital===null)help(digital,'Choose Yes or No when confirmed.');if(group.digital)help(digital,group.digital_status==='Institution(s) notified'?'Institutions have been notified.':'Follow issuance, release and institution notification.');card.append(digital);
    const paper=cell();kicker(paper,'Certificate status');paper.append(group.paper?statusControl(group,'paper_status',state.paper_choices):badge('Not applicable','na'));if(group.paper){help(paper,'A PDF record is required to complete Issued. Dispatch is recorded under Delivery & label.');if(group.certificates_record){paper.append(link('View certificates record PDF ↗',group.certificates_record.url));if(state.can_edit&&!group.archived){const actions=make('div',undefined,'ci-file-actions');actions.append(button('Replace',()=>openRecord(group)),button('Delete',()=>deleteRecord(group),true));paper.append(actions);}}else{if(group.paper_status==='Issued')paper.append(badge('Certificates record required'));if(state.can_edit&&!group.archived)paper.append(button('Upload certificates record',()=>openRecord(group)));}}card.append(paper);
    const delivery=cell();kicker(delivery,state.delivery[group.delivery]);
    if(group.delivery==='domestic'){
      shippingLabelControls(delivery,group);
    }else if(group.delivery==='ceremony'){
      if(group.shipping_choices.length)delivery.append(statusControl(group,'shipping_status',group.shipping_choices));
      if(!group.ceremony_dates.length)delivery.append(badge('Dates not agreed yet'));
      for(const value of group.ceremony_dates){const date=new Date(value),item=make('div',date.toLocaleDateString('en-GB',{timeZone:'America/Argentina/Buenos_Aires'})+' · '+date.toLocaleTimeString('en-GB',{timeZone:'America/Argentina/Buenos_Aires',hour:'2-digit',minute:'2-digit'}),'ci-date');item.append(make('small','Agreed ceremony · GMT-3'));delivery.append(item);}
      if(state.can_edit&&!group.archived)delivery.append(button('Manage agreed dates',()=>openDetails(group)));
    }else if(group.delivery==='international'){
      shippingLabelControls(delivery,group);
      const complete=Boolean(group.international_mode&&group.recipient_id&&group.recipient_phone&&(group.international_mode==='home'?group.full_address:group.branch_name));
      delivery.append(badge(complete?'Recipient details complete':'Recipient details pending',complete?'green':'pending'));
      if(group.international_mode)help(delivery,(group.international_mode==='home'?'Home delivery: ':'Nearby branch: ')+(group.international_mode==='home'?group.full_address:group.branch_name));
      if(state.can_edit&&!group.archived)delivery.append(button('Manage recipient details',()=>openDetails(group)));
      help(delivery,'Dispatched confirms the certificates have been sent.');
    }else{delivery.append(group.shipping_status==='Dispatched'?badge('Dispatched'):badge('Not applicable','na'));}
    card.append(delivery);
    const fees=cell();kicker(fees,'100% of Registration fees');fees.append(group.fees_payment?statusControl(group,'fees_status',state.fees_choices):badge('Not applicable','na'));if(group.fees_payment)help(fees,'Payment to the institution(s) of the total fees collected.');card.append(fees);return card;
  }
  function active(){return state.groups.filter(group=>group.year===state.year&&!group.archived);}
  function render(){
    const items=active(),metrics=root.querySelector('[data-ci-metrics]');metrics.replaceChildren();
    root.querySelector('[data-ci-payment-year]').textContent=state.year;const payment=state.payment_settings.payment_date;root.querySelector('[data-ci-payment-date]').textContent=payment?payment.split('-').reverse().join('/'):'Not configured';const recess=state.payment_settings;root.querySelector('[data-ci-recess-summary]').textContent=recess.recess_enabled?'Summer recess notice · Return: '+(recess.recess_return_date?recess.recess_return_date.split('-').reverse().join('/'):'Not configured'):'Summer recess notice · Off';
    const count=(predicate)=>items.filter(predicate).length;
    for(const [value,label]of [[items.length,'Active institution groups'],[`${count(g=>g.digital&&g.digital_status==='Institution(s) notified')}/${count(g=>g.digital)}`,'Digital · institutions notified'],[`${count(g=>g.paper&&g.delivery!=='none'&&g.shipping_status==='Dispatched')}/${count(g=>g.paper&&g.delivery!=='none')}`,'Delivery · dispatched'],[`${count(g=>g.paper&&['domestic','international'].includes(g.delivery)&&g.label)}/${count(g=>g.paper&&['domestic','international'].includes(g.delivery))}`,'Shipping labels issued'],[`${count(g=>g.fees_payment&&g.fees_status==='Payment scheduled')}/${count(g=>g.fees_payment)}`,'Registration fees · scheduled']]){const metric=make('div',undefined,'ci-metric');metric.append(make('strong',value),make('span',label));metrics.append(metric);}
    const fields=filters.elements,search=fields.search.value.trim().toLocaleLowerCase();
    const visible=state.groups.filter(group=>group.year===state.year&&(!search||name(group).toLocaleLowerCase().includes(search))&&(!fields.delivery.value||group.delivery===fields.delivery.value)&&(!fields.paper.value||(group.paper&&group.paper_status===fields.paper.value))&&(!fields.digital.value||(fields.digital.value==='undecided'?group.digital===null:group.digital&&group.digital_status===fields.digital.value))&&(!fields.label.value||(['dispatched','needs_dispatch'].includes(fields.label.value)?group.paper&&group.delivery!=='none'&&(fields.label.value==='dispatched'?group.shipping_status==='Dispatched':group.shipping_status!=='Dispatched'):group.paper&&['domestic','international'].includes(group.delivery)&&(fields.label.value==='issued'?Boolean(group.label):!group.label)))&&(fields.archived.value==='all'||group.archived===(fields.archived.value==='archived')));
    groups.replaceChildren(...visible.map(renderCard));root.querySelector('[data-ci-empty]').hidden=visible.length>0;
    root.querySelector('[data-ci-template]').href=base+'/template.xlsx?year='+state.year;
    root.querySelector('.ci-header .eyebrow').textContent='CERTIFICATES / '+state.year;
  }
  async function loadYear(year){message('Loading groups…');try{const result=await request('/data?year='+year);state=result.state;const field=filters.elements.year;if(![...field.options].some(option=>option.value===String(year))){const option=make('option',year);option.value=year;field.append(option);}field.value=String(year);render();message('');const url=new URL(window.location.href);url.searchParams.set('year',year);window.history.replaceState(null,'',url);}catch(error){message(error.message,true);}}
  filters.addEventListener('submit',event=>event.preventDefault());filters.addEventListener('input',event=>{if(event.target.name!=='year')render();});filters.elements.year.addEventListener('change',()=>loadYear(filters.elements.year.value));
  function clearError(dialog){dialog.querySelector('[data-ci-form-error]')?.replaceChildren();}
  function openEditor(group=null){editing=group;editorForm.reset();const fields=editorForm.elements;fields.year.value=group?.year||state.year;fields.names.value=group?.names.join('\n')||'';for(const key of ['paper','shipping_payment','fees_payment'])fields[key].checked=Boolean(group?.[key]);fields.digital.value=group?.digital==null?'':group.digital?'Yes':'No';fields.delivery.value=group?.delivery||'ceremony';editor.querySelector('h2').textContent=group?'Edit institution group':'Add institution group';syncDelivery();clearError(editor);editor.showModal();}
  function syncDelivery(){root.querySelector('[data-ci-shipping-payment]').hidden=['ceremony','none'].includes(editorForm.elements.delivery.value);}
  editorForm.elements.delivery.addEventListener('change',syncDelivery);root.querySelector('[data-ci-add]')?.addEventListener('click',()=>openEditor());
  editorForm.addEventListener('submit',async event=>{
    event.preventDefault();if(busy)return;busy=true;const submit=editorForm.querySelector('[type="submit"]');submit.disabled=true;clearError(editor);
    const fields=editorForm.elements,data={year:Number(fields.year.value),names:fields.names.value,delivery:fields.delivery.value};for(const key of ['paper','shipping_payment','fees_payment'])data[key]=fields[key].checked;data.digital=fields.digital.value===''?null:fields.digital.value==='Yes';
    const path=editing?`/groups/${editing.id}`:'/groups',body=fd({data,...(editing?{revision:editing.revision}:{})});
    try{let result;try{result=await request(path,{method:'POST',body});}catch(error){if(!error.confirm||!window.confirm(error.message))throw error;body.set('confirmed','1');result=await request(path,{method:'POST',body});}editor.close();if(result.group.year!==state.year)await loadYear(result.group.year);else replace(result.group);message('Institution group saved.');}
    catch(error){editor.querySelector('[data-ci-form-error]').textContent=error.message;}finally{busy=false;submit.disabled=false;}
  });
  function inputField(label,name,value='',type='text',required=false,maxLength){const wrapper=make('label',label),input=make(type==='textarea'?'textarea':'input');input.name=name;if(type!=='textarea')input.type=type;input.value=value;input.required=required;if(maxLength)input.maxLength=maxLength;wrapper.append(input);return wrapper;}
  function openDetails(group){
    detailsGroup=group;clearError(details);details.querySelector('h2').textContent=group.delivery==='ceremony'?'Agreed ceremony dates':'International shipping';details.querySelector('[data-ci-details-context]').textContent=name(group);const fields=details.querySelector('[data-ci-details-fields]');fields.replaceChildren();
    if(group.delivery==='ceremony'){
      fields.append(make('p','Up to 3 agreed dates · dd/mm/yyyy · time in GMT-3','ci-notice'));
      for(let i=0;i<3;i++){const value=group.ceremony_dates[i],date=value?new Date(value):null,row=make('div',undefined,'ci-ceremony-row');const dateField=inputField('Date '+(i+1),'date_'+i,date?date.toLocaleDateString('en-GB',{timeZone:'America/Argentina/Buenos_Aires'}):'');dateField.querySelector('input').placeholder='dd/mm/yyyy';row.append(dateField,inputField('Time · GMT-3','time_'+i,date?date.toLocaleTimeString('en-GB',{timeZone:'America/Argentina/Buenos_Aires',hour:'2-digit',minute:'2-digit'}):'','time'));fields.append(row);}
    }else{
      const modeLabel=make('label','Delivery option'),mode=make('select');mode.name='international_mode';mode.required=true;for(const [value,label]of [['','Choose an option'],['home','Home delivery'],['branch','Nearby branch']]){const option=make('option',label);option.value=value;mode.append(option);}mode.value=group.international_mode;modeLabel.append(mode);fields.append(modeLabel,inputField('Cédula / ID','recipient_id',group.recipient_id,'text',true,150),inputField('Celular / Phone','recipient_phone',group.recipient_phone,'tel',true,100));
      const branch=inputField('Sucursal / Branch name','branch_name',group.branch_name,'text',false,300),address=inputField('Domicilio completo / Full address','full_address',group.full_address,'textarea',false,700);fields.append(branch,address);const sync=()=>{branch.hidden=mode.value!=='branch';address.hidden=mode.value!=='home';branch.querySelector('input').required=mode.value==='branch';address.querySelector('textarea').required=mode.value==='home';};mode.addEventListener('change',sync);sync();
    }
    details.showModal();
  }
  detailsForm.addEventListener('submit',async event=>{
    event.preventDefault();if(busy)return;busy=true;const submit=detailsForm.querySelector('[type="submit"]');submit.disabled=true;clearError(details);
    try{let data,action;if(detailsGroup.delivery==='ceremony'){action='ceremony';data=[];for(let i=0;i<3;i++){const date=detailsForm.elements['date_'+i].value.trim(),time=detailsForm.elements['time_'+i].value;if(date||time)data.push({date,time});}}else{action='international';data={};for(const field of ['international_mode','recipient_id','recipient_phone','branch_name','full_address'])data[field]=detailsForm.elements[field].value;}
      const result=await request(`/groups/${detailsGroup.id}/control`,{method:'POST',body:fd({revision:detailsGroup.revision,action,data})});replace(result.group);details.close();message('Delivery details saved.');
    }catch(error){details.querySelector('[data-ci-form-error]').textContent=error.message;}finally{busy=false;submit.disabled=false;}
  });
  function openLabel(group){openPdf(group,'label');}
  function openRecord(group){openPdf(group,'certificates-record');}
  function openPdf(group,kind){
    const record=kind==='certificates-record';if(!state.can_edit||group.archived||!group.paper)return;
    if(!record&&!group.label_upload_allowed){message('Mark Sent and complete the address request step first.',true);return;}
    labelGroup=group;labelKind=kind;labelForm.reset();clearError(labelDialog);
    labelDialog.querySelector('h2').textContent=record?'Printed certificates record':'Shipping label';
    labelDialog.querySelector('.eyebrow').textContent=record?'PAPER CERTIFICATES':'CERTIFICATE SHIPPING';
    labelDialog.querySelector('[data-ci-label-context]').textContent=name(group)+' · '+group.year+' · Completing: '+(record?'Issued':group.label_status);
    const old=labelDialog.querySelector('[data-ci-existing-label]'),document=record?group.certificates_record:group.label;old.replaceChildren();if(document)old.append(link('View current PDF ↗',document.url));
    labelDialog.querySelector('.ci-notice').textContent=record?'Paper certificates changes to Issued only after the PDF is saved to Drive. Replaced and deleted records, and records returned to Verified or Pending, are moved to the Drive trash.':'This step is completed only after the PDF is saved to Drive. Replaced and deleted labels are moved to the Drive trash.';
    labelForm.querySelector('[type="submit"]').textContent=record?'Save record & complete':'Save label & complete';labelDialog.querySelector('[data-ci-file-name]').textContent='Drop one PDF here or click to browse';labelDialog.showModal();
  }
  const file=labelForm.querySelector('[data-ci-label-file]'),zone=labelForm.querySelector('[data-ci-dropzone]');
  file.addEventListener('change',()=>{labelDialog.querySelector('[data-ci-file-name]').textContent=file.files[0]?.name||'Drop one PDF here or click to browse';});
  zone.addEventListener('dragover',event=>{event.preventDefault();zone.classList.add('is-dragging');});zone.addEventListener('dragleave',()=>zone.classList.remove('is-dragging'));
  zone.addEventListener('drop',event=>{event.preventDefault();zone.classList.remove('is-dragging');if(event.dataTransfer.files.length!==1){labelDialog.querySelector('[data-ci-form-error]').textContent='Select exactly one PDF.';return;}const transfer=new DataTransfer();transfer.items.add(event.dataTransfer.files[0]);file.files=transfer.files;file.dispatchEvent(new Event('change'));});
  labelForm.addEventListener('submit',async event=>{
    event.preventDefault();if(busy)return;busy=true;clearError(labelDialog);const submit=labelForm.querySelector('[type="submit"]');submit.disabled=true;
    try{
      if(file.files.length!==1)throw Error('Select exactly one PDF.');const record=labelKind==='certificates-record',existing=record?labelGroup.certificates_record:labelGroup.label;
      if(existing&&!window.confirm('Replace the current '+(record?'certificates record':'label')+'? The previous PDF will be moved to the Drive trash.'))return;
      const data=fd({revision:labelGroup.revision,action:'upload'});data.append('document',file.files[0]);const result=await request(`/groups/${labelGroup.id}/${labelKind}`,{method:'POST',body:data});replace(result.group);labelDialog.close();message(record?'Certificates record saved to Drive. Paper certificates marked Issued.':'Label saved to Drive. Delivery label control completed.');
    }catch(error){labelDialog.querySelector('[data-ci-form-error]').textContent=error.message;}finally{busy=false;submit.disabled=false;}
  });
  async function deleteRecord(group){
    if(busy||!window.confirm('Move the certificates record to the Drive trash? Paper certificates will return to Verified.'))return;busy=true;
    try{const result=await request(`/groups/${group.id}/certificates-record`,{method:'POST',body:fd({revision:group.revision,action:'delete'})});replace(result.group);message('Certificates record moved to the Drive trash. Paper certificates returned to Verified.');}
    catch(error){message(error.message,true);}finally{busy=false;}
  }
  async function deleteLabel(group){if(busy||!window.confirm('Move this label to the Drive trash? '+(group.shipping_status==='Dispatched'?'The recorded dispatch will be preserved.':'The shipping label status will return to '+(group.initial_message.sent?group.shipping_choices[1]:'Pending')+'.')))return;busy=true;try{const result=await request(`/groups/${group.id}/label`,{method:'POST',body:fd({revision:group.revision,action:'delete'})});replace(result.group);message('Label moved to the Drive trash.');}catch(error){message(error.message,true);}finally{busy=false;}}
  function historyText(raw){try{const value=JSON.parse(raw);if(Array.isArray(value))return value.map(item=>new Date(item).toLocaleString('en-GB',{timeZone:'America/Argentina/Buenos_Aires'})+' GMT-3').join('\n');const describe=config=>'Institutions: '+config.names.join(' + ')+'\nExam year: '+config.year+'\nCertificate types: '+([config.paper?'Paper':'',config.digital===null?'Digital: To be determined':config.digital?'Digital':''].filter(Boolean).join(' + ')||'None')+'\nDelivery: '+state.delivery[config.delivery]+'\nShipping payment: '+(config.shipping_payment?'Yes':'No')+'\nRegistration fees payment: '+(config.fees_payment?'Yes':'No');if(value.before&&value.after)return 'Previous configuration\n'+describe(value.before)+'\n\nUpdated configuration\n'+describe(value.after);if(value.names)return describe(value);}catch(_){}return raw;}
  async function openHistory(group){const target=historyDialog.querySelector('[data-ci-history-body]');target.replaceChildren(make('p','Loading history…','ci-help'));historyDialog.showModal();try{const result=await request(`/groups/${group.id}/history`);target.replaceChildren();for(const event of result.events){const entry=make('article',undefined,'ci-history-entry');entry.append(make('strong',event.action),make('small',event.actor+' · '+new Date(event.at).toLocaleString()));if(event.detail)entry.append(make('pre',historyText(event.detail)));target.append(entry);}}catch(error){target.replaceChildren(make('p',error.message,'ci-form-error'));}}
  root.querySelector('[data-ci-import]')?.addEventListener('click',()=>{preview=null;root.querySelector('[data-ci-import-year]').textContent=state.year;root.querySelector('[data-ci-preview]').replaceChildren();root.querySelector('[data-ci-import-summary]').textContent='';root.querySelector('[data-ci-import-error]').textContent='';root.querySelector('[data-ci-confirm-import]').disabled=true;importDialog.querySelector('form').reset();importDialog.showModal();});
  function importCount(){const selected=[...root.querySelectorAll('[data-ci-import-row]:checked')];const institutions=selected.reduce((total,input)=>total+preview.rows.find(row=>row.row===Number(input.value)).data.names.length,0);root.querySelector('[data-ci-import-summary]').textContent=`${selected.length} group${selected.length===1?'':'s'} · ${institutions} institution${institutions===1?'':'s'} selected · Exam year ${preview.year}. ${preview.rows.filter(row=>row.errors.length).length} invalid rows blocked.`;root.querySelector('[data-ci-confirm-import]').disabled=!selected.length;}
  function showPreview(){const target=root.querySelector('[data-ci-preview]'),table=make('table',undefined,'ci-preview-table'),thead=make('thead'),heading=make('tr');for(const title of ['Import','Institutions','Paper','Digital','Delivery','Shipping payment','Registration fees payment'])heading.append(make('th',title));thead.append(heading);table.append(thead);const body=make('tbody');for(const row of preview.rows){const tr=make('tr',undefined,row.errors.length?'is-invalid':''),check=make('input');check.type='checkbox';check.dataset.ciImportRow='';check.value=row.row;check.checked=!row.errors.length;check.disabled=Boolean(row.errors.length);check.setAttribute('aria-label','Import Excel row '+row.row);check.addEventListener('change',importCount);const first=make('td');first.append(check,make('span','Row '+row.row,'ci-excel-row'));tr.append(first);const values=row.data?[row.data.names.join(' + '),row.data.paper?'Yes':'No',row.data.digital===null?'To be determined':row.data.digital?'Yes':'No',state.delivery[row.data.delivery],row.data.shipping_payment?'Yes':'No',row.data.fees_payment?'Yes':'No']:row.values;values.forEach((value,index)=>{const td=make('td',value);if(index===0)for(const error of row.errors)td.append(make('small',error));tr.append(td);});body.append(tr);}table.append(body);target.replaceChildren(table);importCount();}
  function clearImportPreview(){preview=null;root.querySelector('[data-ci-preview]').replaceChildren();root.querySelector('[data-ci-import-summary]').textContent='';root.querySelector('[data-ci-confirm-import]').disabled=true;}
  root.querySelector('[data-ci-import-form] input[type=file]').addEventListener('change',clearImportPreview);
  root.querySelector('[data-ci-import-form]').addEventListener('submit',async event=>{event.preventDefault();if(busy)return;busy=true;const form=event.currentTarget,submit=form.querySelector('[type="submit"]');submit.disabled=true;clearImportPreview();root.querySelector('[data-ci-import-error]').textContent='';try{const data=new FormData(form);data.set('csrf_token',csrf);data.set('year',state.year);preview=await request('/imports/preview',{method:'POST',body:data});showPreview();}catch(error){root.querySelector('[data-ci-import-error]').textContent=error.message;}finally{busy=false;submit.disabled=false;}});
  root.querySelector('[data-ci-confirm-import]').addEventListener('click',async()=>{if(busy||!preview)return;const rows=[...root.querySelectorAll('[data-ci-import-row]:checked')].map(input=>Number(input.value));if(!window.confirm(`Create ${rows.length} institution groups for ${preview.year}? Existing groups will be preserved.`))return;busy=true;root.querySelector('[data-ci-confirm-import]').disabled=true;try{const result=await request('/imports/confirm',{method:'POST',body:fd({batch:preview.batch,rows})});state=result.state;filters.elements.year.value=String(state.year);render();importDialog.close();message(`${result.count} institution group${result.count===1?'':'s'} imported.`);preview=null;}catch(error){root.querySelector('[data-ci-import-error]').textContent=error.message;root.querySelector('[data-ci-confirm-import]').disabled=false;}finally{busy=false;}});
  const settingsDialog=root.querySelector('[data-ci-settings-dialog]'),settingsForm=root.querySelector('[data-ci-settings-form]');let settingsYear,settingsRevision;
  root.querySelector('[data-ci-settings]')?.addEventListener('click',()=>{settingsYear=state.year;settingsRevision=state.payment_settings.revision;settingsForm.elements.payment_date.value=state.payment_settings.payment_date;settingsForm.elements.recess_enabled.checked=state.payment_settings.recess_enabled;settingsForm.elements.recess_return_date.value=state.payment_settings.recess_return_date;syncRecess();settingsDialog.querySelector('[data-ci-settings-year]').textContent='Exam year '+settingsYear;clearError(settingsDialog);settingsDialog.showModal();});
  function syncRecess(){settingsForm.elements.recess_return_date.required=settingsForm.elements.recess_enabled.checked;settingsForm.elements.recess_return_date.disabled=!settingsForm.elements.recess_enabled.checked;}
  settingsForm.elements.recess_enabled.addEventListener('change',syncRecess);
  settingsForm.addEventListener('submit',async event=>{
    event.preventDefault();if(busy)return;busy=true;clearError(settingsDialog);const submit=settingsForm.querySelector('[type="submit"]');submit.disabled=true;
    const body=fd({revision:settingsRevision,payment_date:settingsForm.elements.payment_date.value,recess_enabled:settingsForm.elements.recess_enabled.checked?'1':'0',recess_return_date:settingsForm.elements.recess_return_date.value});
    try{let result;try{result=await request('/settings/'+settingsYear,{method:'POST',body});}catch(error){if(!error.confirm||!window.confirm(error.message))throw error;body.set('confirmed','1');result=await request('/settings/'+settingsYear,{method:'POST',body});}state=result.state;render();settingsDialog.close();message('Annual message settings saved.'+(result.reset_count?' '+result.reset_count+' Sent confirmation(s) reset.':''));}
    catch(error){settingsDialog.querySelector('[data-ci-form-error]').textContent=error.message;}finally{busy=false;submit.disabled=false;}
  });
  root.querySelectorAll('[data-ci-close]').forEach(button=>button.addEventListener('click',()=>button.closest('dialog').close()));
  root.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const bounds=dialog.getBoundingClientRect();if(event.clientX<bounds.left||event.clientX>bounds.right||event.clientY<bounds.top||event.clientY>bounds.bottom)dialog.close();}));
  window.addEventListener('focus',()=>{if(!busy&&!root.querySelector('dialog[open]'))loadYear(state.year);});
  render();
})();
