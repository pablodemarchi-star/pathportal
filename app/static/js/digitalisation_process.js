(() => {
  const root=document.querySelector('[data-digital-process]');if(!root)return;
  const external=root.dataset.external==='1',opener=document.querySelector('[data-digital-process-open]');
  const language=external?window.DigitalisationLanguage:null;
  const t=text=>language?language.t(text):text;
  const nav=root.querySelector('[data-dpp-bundles]'),body=root.querySelector('[data-dpp-rows]'),feedback=root.querySelector('[data-dpp-feedback]'),reopen=root.querySelector('[data-dpp-reopen-dialog]');
  let state,selected,pending=0,serial=Promise.resolve(),epoch=0,reading=false,reopenId,extraHelpDialog,bundleOverviewDialog;
  const targetRow=external?null:new URLSearchParams(window.location.search).get('open_digitalisation_process');
  const targetBundle=external?null:Number(new URLSearchParams(window.location.search).get('open_digitalisation_bundle'));
  let targetFocused=false,targetBundleOpened=false;
  const busy=new Set(),downloading=new Set(),errors=new Map();
  const make=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  const inform=(text,error=false)=>{feedback.dataset.message=text;feedback.textContent=t(text);feedback.classList.toggle('is-error',error);};
  const getRow=id=>state?.bundles.flatMap(bundle=>bundle.rows).find(row=>row.id===id);
  const badge=status=>make('span',t(status),'dpp-status '+(status==='Completed'?'is-completed':status==='In progress'?'is-in-progress':'is-pending'));
  const request=async(url,options={})=>{
    const response=await fetch(url,{cache:'no-store',headers:{Accept:'application/json'},...options});let result;
    try{result=await response.json();}catch(_){throw new Error(external&&response.status===404?'This portal link is no longer available. Please contact Path Examinations.':'The record could not be loaded. Please retry.');}
    if(!response.ok||!result.ok){const error=new Error(result.error||'The record could not be saved.');error.row=result.row;throw error;}return result;
  };
  const downloadMarking=async row=>{
    if(downloading.has(row.id)||busy.has(row.id)||!row.marking.length)return;
    downloading.add(row.id);render();inform('Preparing ZIP…');
    try{
      const url=root.dataset.rowBase.replace('__row__',encodeURIComponent(row.id))+'/marking-records.zip';
      const response=await fetch(url,{cache:'no-store',credentials:'same-origin',headers:{Accept:'application/zip'}});
      if(response.redirected)throw new Error('Your session has expired. Sign in again.');
      if(!response.ok){let result;try{result=await response.json();}catch(_){}throw new Error(result?.error||'The Marking records ZIP could not be prepared. No ZIP was downloaded. Please retry.');}
      if(!(response.headers.get('Content-Type')||'').includes('application/zip'))throw new Error('The Marking records ZIP could not be prepared. No ZIP was downloaded. Please retry.');
      const blob=await response.blob(),objectUrl=URL.createObjectURL(blob),link=make('a');
      const disposition=response.headers.get('Content-Disposition')||'',encoded=disposition.match(/filename\*=UTF-8''([^;]+)/i),plain=disposition.match(/filename="([^"]+)"|filename=([^;]+)/i);let filename='Marking records.zip';
      try{if(encoded)filename=decodeURIComponent(encoded[1]);else if(plain)filename=plain[1]||plain[2];}catch(_){}
      link.href=objectUrl;link.download=filename;link.hidden=true;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(objectUrl),10000);inform('ZIP downloaded.');
    }catch(error){inform(error.message,true);}finally{downloading.delete(row.id);render();}
  };
  const setRow=row=>{for(const bundle of state.bundles){const index=bundle.rows.findIndex(item=>item.id===row.id);if(index>=0){bundle.rows[index]=row;bundle.status=bundle.rows.every(item=>item.status==='Completed in Sinapsis')?'Completed':bundle.rows.some(item=>item.started)?'In progress':'Pending';}}};
  const previewPackage=file=>{
    const viewer=make('dialog',undefined,'dpp-package-viewer');viewer.setAttribute('aria-label',file.name);const header=make('header'),title=make('strong',file.name),close=make('button',t('×'),'icon-button');close.type='button';close.setAttribute('aria-label',t('Close file preview'));header.append(title,close);const frame=make('iframe');frame.title=file.name;frame.src=file.preview;frame.setAttribute('sandbox','allow-scripts allow-same-origin allow-popups allow-downloads');frame.referrerPolicy='no-referrer';const fallback=make('a',t('Open in Drive / download ↗'));fallback.href=file.url;fallback.target='_blank';fallback.rel='noopener noreferrer';viewer.append(header,frame,fallback);document.body.append(viewer);const dismiss=()=>{viewer.close();frame.src='about:blank';viewer.remove();};close.addEventListener('click',dismiss);viewer.addEventListener('cancel',event=>{event.preventDefault();dismiss();});viewer.addEventListener('click',event=>{if(event.target!==viewer)return;const box=viewer.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dismiss();});viewer.showModal();
  };
  const accessDetails=()=>{
    const viewer=make('dialog',undefined,'dpp-access-dialog');const header=make('header'),close=make('button','×','icon-button');close.type='button';close.setAttribute('aria-label',t('Close'));header.append(make('h3',t('Sinapsis access details for markers')),close);viewer.append(header);
    const intro=make('p');intro.append(document.createTextNode(t('Use the following credentials to ')));const access=make('a',t('access Sinapsis'));access.href='https://sinapsis.pathexaminations.com/external-staff';access.target='_blank';access.rel='noopener noreferrer';intro.append(access,document.createTextNode(t(' and upload marks for the different modules of an exam session:')));viewer.append(intro);
    for(const [key,label] of [['username','Username'],['password','Password']]){const line=make('div',undefined,'dpp-access-value'),value=state.marker_access?.[key]||'';const copy=make('button','⧉','secondary-button');copy.type='button';copy.setAttribute('aria-label',t('Copy')+' '+t(label));copy.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(value);copy.textContent='✓';}catch(_){copy.textContent=t('Select and copy');}});line.append(make('strong',t(label)+':'),make('code',value),copy);viewer.append(line);}
    document.body.append(viewer);const dismiss=()=>{viewer.close();viewer.remove();};close.addEventListener('click',dismiss);viewer.addEventListener('cancel',event=>{event.preventDefault();dismiss();});viewer.addEventListener('click',event=>{if(event.target!==viewer)return;const box=viewer.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dismiss();});viewer.showModal();
  };
  const overviewContent=(overview,shipped)=>{
    const exact=shipped||overview.confirmed,modules=[['Reading and writing','RW'],['Listening and speaking','LS'],['Speaking','S']],quantity=value=>Number.isInteger(value)?String(value):'—';
    const content=make('div',undefined,'dpp-overview-body'),totals=make('section',undefined,'dpp-overview-totals');totals.setAttribute('aria-label',t(exact?'Submitted totals by module':'Provisional totals'));for(const [name,short] of modules){const tile=make('div',undefined,'dpp-overview-total');tile.append(make('span',short,'dpp-overview-code'),make('strong',quantity(overview.totals[name])),make('span',t(name)),make('small',t(exact?'Submitted exams':'Provisional totals')));totals.append(tile);}content.append(totals);
    const section=make('div',undefined,'dpp-overview-section');section.append(make('h4',t('Sessions in this bundle')),make('span',String(overview.sessions.length)+' '+t('sessions')));content.append(section);
    const table=make('table',undefined,'dpp-overview-table'),head=make('thead'),headRow=make('tr');headRow.append(make('th',t('Exam session')));for(const [name,short] of modules){const th=make('th',short);th.title=t(name);headRow.append(th);}head.append(headRow);table.append(head);const rows=make('tbody');for(const session of overview.sessions){const tr=make('tr'),name=make('td');name.append(make('strong',session.name),make('small',session.date),make('span',t(shipped||session.confirmed?'Confirmed figures':'Estimated figures'),'dpp-figure-source'+(shipped||session.confirmed?' is-confirmed':'')));tr.append(name);for(const [module] of modules){const td=make('td',quantity(session.counts[module]));td.title=t(module);tr.append(td);}rows.append(tr);}table.append(rows);content.append(table);if(!overview.sessions.length)content.append(make('p',t('No sessions added yet.')));
    const note=make('div',undefined,'dpp-overview-note');note.append(make('strong',t(exact?'Submitted exam totals':'Provisional totals')),make('p',t(exact?'Exact totals from Submitted exam records in Sinapsis for each session.':'Confirmed sessions use Submitted exam totals. Pending sessions use estimated registrations; final quantities depend on attendance.')),make('small',t(exact?'— Module not included.':'— Module not included or registration figures not yet available.')));content.append(note);return content;
  };
  const showBundleOverview=(bundle,shipped)=>{
    if(bundleOverviewDialog?.open)return;
    const viewer=make('dialog',undefined,'dpp-overview-dialog');bundleOverviewDialog=viewer;viewer.setAttribute('aria-label',t('Bundle shipment overview')+' — '+bundle.code);
    const header=make('header',undefined,'dpp-overview-header'),identity=make('div'),eyebrow=make('p',t('BUNDLE SHIPMENT OVERVIEW'),'dpp-overview-eyebrow');identity.append(eyebrow,make('h3',bundle.code));const close=make('button','×','icon-button');close.type='button';close.setAttribute('aria-label',t('Close'));header.append(identity,close);viewer.append(header);
    const meta=make('div',undefined,'dpp-overview-meta');meta.append(make('span',t(shipped?'Shipped':'To be shipped'),'dpp-overview-state'+(shipped?' is-shipped':'')),make('span',t('Shipment date')+' · '+bundle.shipment_date));viewer.append(meta);
    viewer.append(overviewContent(bundle.overview||{sessions:[],totals:{}},shipped));viewer.dataset.bundleId=String(bundle.id);viewer.dataset.shipped=shipped?'1':'0';document.body.append(viewer);
    const dismiss=()=>{viewer.close();viewer.remove();bundleOverviewDialog=undefined;};close.addEventListener('click',dismiss);viewer.addEventListener('cancel',event=>{event.preventDefault();dismiss();});viewer.addEventListener('click',event=>{if(event.target!==viewer)return;const box=viewer.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dismiss();});viewer.showModal();
  };
  const addExtraHelp=row=>{
    if(extraHelpDialog?.open)return;
    const viewer=make('dialog',undefined,'dpp-access-dialog dpp-extra-help-dialog');extraHelpDialog=viewer;
    const header=make('header'),close=make('button','×','icon-button');close.type='button';close.setAttribute('aria-label',t('Close'));header.append(make('h3',t('Candidate who received extra help')),close);viewer.append(header,make('p',row.name+' · '+row.date+' · '+t(row.module),'dpp-eh-context'));
    const form=make('form'),candidate=make('input'),link=make('input'),candidateLabel=make('label',t('Candidate number:')),linkLabel=make('label',t('Link to the '+row.extra_help_module+' exam:'));
    candidate.type='text';candidate.required=true;candidate.maxLength=80;candidate.name='candidate_number';candidate.autocomplete='off';candidate.setAttribute('aria-label',t('Candidate number:'));
    link.type='url';link.required=true;link.maxLength=2000;link.name='exam_url';link.placeholder='https://';link.setAttribute('aria-label',t('Link to the '+row.extra_help_module+' exam:'));candidateLabel.append(candidate);linkLabel.append(link);form.append(candidateLabel,linkLabel);
    const message=make('p',undefined,'dpp-error'),actions=make('div',undefined,'dpp-eh-actions'),cancel=make('button',t('Cancel'),'secondary-button'),save=make('button',t('Confirm'),'secondary-button');cancel.type='button';save.type='submit';actions.append(cancel,save);form.append(message,actions);viewer.append(form);document.body.append(viewer);
    let saving=false;const dismiss=()=>{if(saving)return;viewer.close();viewer.remove();extraHelpDialog=undefined;};close.addEventListener('click',dismiss);cancel.addEventListener('click',dismiss);viewer.addEventListener('cancel',event=>{event.preventDefault();dismiss();});viewer.addEventListener('click',event=>{if(event.target!==viewer)return;const box=viewer.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dismiss();});
    form.addEventListener('submit',async event=>{event.preventDefault();if(saving||!form.reportValidity())return;saving=true;save.disabled=true;cancel.disabled=true;close.disabled=true;const ok=await enqueue(row.id,{action:'extra_help_add',candidate_number:candidate.value,exam_url:link.value});saving=false;save.disabled=false;cancel.disabled=false;close.disabled=false;if(ok)dismiss();else message.textContent=t(errors.get(row.id)?.message||'The record could not be saved.');});viewer.showModal();candidate.focus();
  };
  const renderPendingActions=bundle=>{
    const target=root.querySelector('[data-dpp-pending]');if(!target)return;
    target.replaceChildren();if(!bundle)return;
    const title=make('div',undefined,'dpp-pending-title');title.append(make('h3',t('Pending actions')),make('p',t('Tasks for the digitalisation company · All sessions in this bundle')));target.append(title);
    const grid=make('div',undefined,'dpp-pending-grid');let count=0;
    for(const [key,label] of [['digitisation','Digitisation & closed-ended marking'],['results_file','Results file preparation'],['sinapsis_upload','Sinapsis upload']]){
      const rows=bundle.rows.filter(row=>row.results_action?.owner==='company'&&row.results_action.kind===key);if(!rows.length)continue;count+=rows.length;
      const group=make('details',undefined,'dpp-pending-group'),summary=make('summary');group.open=rows.length<=4;summary.append(make('span','▾','dpp-pending-chevron'),make('strong',t(label)),make('span',rows.length,'dpp-pending-count'));group.append(summary);
      const list=make('ul');for(const row of rows){const item=make('li'),button=make('button',row.name+' · '+t(row.module),'dpp-pending-target');button.type='button';button.addEventListener('click',()=>{const target=[...body.querySelectorAll('[data-dpp-row-id]')].find(item=>item.dataset.dppRowId===row.id);target?.scrollIntoView({block:'center',behavior:'smooth'});target?.focus({preventScroll:true});});item.append(button,make('span',t(row.results_action.title==='ACTION IN PROGRESS'?'In progress':'Next action'),'dpp-pending-state'),make('p',t(row.results_action.lead)));list.append(item);}group.append(list);grid.append(group);
    }
    if(count)target.append(grid);else target.append(make('p',t('No pending actions for the digitalisation company in this bundle.'),'dpp-pending-empty'));
  };
  const render=()=>{
    if(!state)return;
    if(bundleOverviewDialog?.open){const shipped=bundleOverviewDialog.dataset.shipped==='1',list=shipped?state.bundles:state.upcoming_bundles||[],bundle=list.find(item=>String(item.id)===bundleOverviewDialog.dataset.bundleId);if(bundle){const position=bundleOverviewDialog.scrollTop;bundleOverviewDialog.querySelector('.dpp-overview-body').replaceWith(overviewContent(bundle.overview||{sessions:[],totals:{}},shipped));bundleOverviewDialog.scrollTop=position;}}
    nav.replaceChildren();body.replaceChildren();
    if(!state.bundles.some(bundle=>bundle.id===selected))selected=state.bundles.find(bundle=>bundle.rows.some(row=>row.id===targetRow))?.id||state.bundles.find(bundle=>bundle.id===targetBundle)?.id||state.bundles[0]?.id;
    for(const [shipped,list,title] of [[true,state.bundles,'SHIPPED BUNDLES'],[false,state.upcoming_bundles||[],'BUNDLES TO BE SHIPPED']]){
      if(!list.length)continue;const group=make('div',undefined,'dpp-nav-group'),label=make('p',t(title),'dpp-label'),items=make('div',undefined,'dpp-nav-items');group.append(label,items);
      for(const bundle of list){const card=make('div',undefined,'dpp-bundle-card'+(shipped?'':' is-upcoming')),button=make('button',undefined,'dpp-bundle'+(shipped&&bundle.id===selected?' is-active':''));button.type='button';button.disabled=!shipped;button.setAttribute('aria-pressed',String(shipped&&bundle.id===selected));button.append(make('strong',bundle.code));if(shipped)button.append(badge(bundle.status));button.append(make('small',t('Shipment ')+bundle.shipment_date));if(shipped)button.addEventListener('click',()=>{selected=bundle.id;render();});
        const info=make('button','📋','dpp-shipment-info');info.type='button';info.setAttribute('aria-label',t('Bundle shipment overview')+' — '+bundle.code);info.title=t('View sessions and approximate candidates');info.addEventListener('click',()=>showBundleOverview(bundle,shipped));card.append(button,info);items.append(card);
      }nav.append(group);
    }
    const bundle=state.bundles.find(item=>item.id===selected),heading=root.querySelector('[data-dpp-heading]');heading.replaceChildren();
    if(!bundle){heading.append(make('h3',t('No shipped bundles yet')),make('p',t('Bundles appear here after the internal team confirms Shipped.')));}
    else{heading.append(make('h3',bundle.code),badge(bundle.status),make('span',bundle.rows.filter(row=>row.status==='Completed in Sinapsis').length+'/'+bundle.rows.length+' '+t('rows completed · Shipment')+' '+bundle.shipment_date));}
    if(bundle){const tools=make('div',undefined,'dpp-bundle-tools');for(const [key,label] of [['marking_criteria_l','L'],['marking_criteria_rw','RW'],...(bundle.has_pen?[['pen_marking_criteria_rw','PEN RW']]:[])]){if(bundle[key]){const link=make('a',(bundle.exam_set_number||'')+' '+label+' '+t('marking criteria set'),'dpp-folder'+(key.startsWith('pen_')?' dpp-pen-criteria':''));link.href=bundle[key];link.target='_blank';link.rel='noopener noreferrer';tools.append(link);}}const access=make('button',t('Sinapsis access details'),'secondary-button');access.type='button';access.addEventListener('click',accessDetails);tools.append(access);heading.append(tools);}
    renderPendingActions(bundle);
    for(const row of bundle?.rows||[]){
      let resultsCell;
      const tr=make('tr',undefined,row.status==='Completed in Sinapsis'?'is-completed':'');
      tr.dataset.dppRowId=row.id;tr.tabIndex=-1;
      if(row.id===targetRow&&!targetFocused){targetFocused=true;tr.tabIndex=-1;requestAnimationFrame(()=>{tr.scrollIntoView({block:'center'});tr.focus({preventScroll:true});});}
      const cell=(...nodes)=>{const td=make('td');td.dataset.label=['Exam session','Module','Shipped packaged','Submitted exams record','Digitalised exams folder','Marking record','Results record'].map(t)[tr.children.length];td.append(...nodes);tr.append(td);return td;};
      cell(make('strong',row.name),make('small',row.date));cell(make('span',t(row.module),'dpp-module'));
      const packages=cell();for(const file of row.shipped_packages||[]){const link=make('a',file.name,'dpp-submitted');link.href=file.url;link.addEventListener('click',event=>{event.preventDefault();previewPackage(file);});packages.append(link);}
      const submitted=cell();row.submitted.forEach(file=>{const link=make('a',file.name,'dpp-submitted');link.href=file.url;link.target='_blank';link.rel='noopener noreferrer';submitted.append(link);});
      const folder=cell();if(row.folder){const link=make('a',t('Access folder ↗'),'dpp-folder');link.href=row.folder;link.target='_blank';link.rel='noopener noreferrer';folder.append(link);}else folder.append(make('small',t('Not configured')));
      for(const kind of ['marking','results']){
        const td=cell();if(kind==='results')resultsCell=td;const stateBox=make('div',undefined,'dpp-record-status');const stateHeading=make('div',undefined,'dpp-status-heading');stateHeading.append(make('small',t(kind==='marking'?'Marking status':'Results status')));if(kind==='marking'&&row.can_edit){const add=make('button',t('+ Add Extra help'),'dpp-add-extra-help');add.type='button';add.disabled=busy.has(row.id);add.addEventListener('click',()=>addExtraHelp(row));stateHeading.append(add);}stateBox.append(stateHeading);const selection=make('select');const currentStatus=kind==='marking'?(row.marking_status||'Pending'):row.status;selection.className='dpp-state-select'+(kind==='results'?' dpp-results-status':'')+' is-'+currentStatus.toLowerCase().replaceAll(' ','-');selection.setAttribute('aria-label',t(kind==='marking'?'Marking status':'Results status')+' — '+row.name+' — '+t(row.module));
        for(const value of kind==='marking'?['Pending','In progress','Partially completed','Completed']:['Pending','Completed','Completed in Sinapsis']){const option=make('option',t(value));option.value=value;option.disabled=kind==='marking'?(['Partially completed','Completed'].includes(value)&&!row.marking.length||value==='Completed'&&row.extra_help_pending):['Completed','Completed in Sinapsis'].includes(value)&&!row.can_complete;selection.append(option);}selection.value=currentStatus;selection.disabled=!row.can_edit||busy.has(row.id);selection.addEventListener('change',()=>enqueue(row.id,kind==='marking'?{action:'marking_status',marking_status:selection.value}:{action:selection.value==='Completed in Sinapsis'?'complete_in_sinapsis':selection.value==='Completed'?'complete':'results_pending'}));stateBox.append(selection);td.append(stateBox);

        if(kind==='marking'&&(row.extra_help||[]).length){const list=make('div',undefined,'dpp-extra-help-list');for(const item of row.extra_help){const line=make('div',undefined,'dpp-extra-help-item'+(item.reviewed?' is-reviewed':'')),name='EH '+item.module+' '+item.candidate_number,link=make('a',name);link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';link.title=t(item.reviewed?'Reviewed':'Pending review');line.append(link);if(row.can_edit){const review=make('button',item.reviewed?'↻':'✓','dpp-file-action');review.type='button';review.disabled=busy.has(row.id);review.setAttribute('aria-label',t(item.reviewed?'Return to pending review':'Mark as reviewed')+' — '+name);review.addEventListener('click',()=>{if(item.reviewed&&!confirm(t('Return this Extra help record to pending review? Marking status will return to In progress if completed, and Results status will return to Pending.')))return;enqueue(row.id,{action:'extra_help_review',extra_help_id:item.id,reviewed:item.reviewed?'0':'1',confirmed:item.reviewed?'1':''});});const remove=make('button','×','dpp-file-action');remove.type='button';remove.disabled=busy.has(row.id);remove.setAttribute('aria-label',t('Delete')+' '+name);remove.addEventListener('click',()=>{if(confirm(t('Delete this Extra help record?')))enqueue(row.id,{action:'extra_help_delete',extra_help_id:item.id,confirmed:'1'});});line.append(review,remove);}list.append(line);}td.append(list);}

        for(const file of row[kind]){
          const line=make('div',undefined,'dpp-file');const link=make('a',file.name);link.href=file.url;link.target='_blank';link.rel='noopener noreferrer';line.append(link);
          if(kind==='marking'){const verify=make('button','✓','dpp-file-action dpp-file-verify'+(file.verified?' is-verified':''));verify.type='button';verify.disabled=!row.can_edit||busy.has(row.id);verify.setAttribute('aria-label',t(file.verified?'Mark as unverified':'Mark as verified')+' — '+file.name);verify.setAttribute('aria-pressed',String(!!file.verified));verify.title=t(file.verified?'Verified':'Not verified');verify.addEventListener('click',()=>enqueue(row.id,{action:'marking_file_verify',file_id:file.id,verified:file.verified?'0':'1'}));line.append(verify);}
          if(row.can_edit){
            const replace=make('button',t('↻'),'dpp-file-action');replace.type='button';replace.disabled=busy.has(row.id);replace.setAttribute('aria-label',t('Replace')+' '+file.name);
            const picker=make('input');picker.type='file';picker.accept='.xlsx,.xls';picker.hidden=true;picker.addEventListener('change',()=>{const files=[...picker.files];if(files.length&&confirm(t('Replace')+' '+file.name+t('? The previous file will be moved to the Drive trash.')))upload(row,kind,files,'replace',file.id);});replace.addEventListener('click',()=>picker.click());line.append(replace,picker);
            const remove=make('button',t('×'),'dpp-file-action');remove.type='button';remove.disabled=busy.has(row.id);remove.setAttribute('aria-label',t('Delete')+' '+file.name);remove.addEventListener('click',()=>{if(confirm(t('Delete')+' '+file.name+t('? It will be moved to the Drive trash.')))enqueue(row.id,{action:'delete',kind,file_id:file.id,confirmed:'1'});});line.append(remove);
          }td.append(line);
        }
        if(kind==='marking'){const download=make('button',t(downloading.has(row.id)?'Preparing ZIP…':'Download all'),'dpp-download-all');download.type='button';download.dataset.viewOnlyAllowed='true';download.disabled=!row.marking.length||busy.has(row.id)||downloading.has(row.id);download.title=t('Download all Marking records for this row (Extra help excluded).');download.setAttribute('aria-label',t('Download all')+' — '+row.name+' — '+t(row.module));download.addEventListener('click',()=>downloadMarking(row));td.append(download);}
        if(row.can_edit){const drop=make('label',undefined,'dpp-drop');drop.append(make('strong',t('+ Upload Excel')),make('small',t('Drop files or click to browse')));
          const input=make('input');input.type='file';input.accept='.xlsx,.xls';input.multiple=true;input.disabled=busy.has(row.id);input.setAttribute('aria-label',t(kind==='marking'?'Marking record':'Results record')+' — '+row.name+' — '+t(row.module));input.addEventListener('change',()=>upload(row,kind,[...input.files]));drop.append(input);
          ['dragenter','dragover'].forEach(type=>drop.addEventListener(type,event=>{event.preventDefault();if(!busy.has(row.id))drop.classList.add('is-over');}));['dragleave','drop'].forEach(type=>drop.addEventListener(type,event=>{event.preventDefault();drop.classList.remove('is-over');}));drop.addEventListener('drop',event=>{if(!busy.has(row.id))upload(row,kind,[...event.dataTransfer.files]);});td.append(drop);
        }
      }
      const controls=resultsCell;
      if(!external&&row.can_reopen){const button=make('button',row.status==='Completed in Sinapsis'?'Reopen':'External access','dpp-reopen');button.type='button';button.disabled=busy.has(row.id);button.addEventListener('click',()=>{reopenId=row.id;reopen.querySelector('[data-dpp-reopen-name]').textContent=row.name+' · '+row.module;reopen.querySelector('[data-dpp-reopen-external]').checked=false;reopen.showModal();});controls.append(button);}
      if(!external&&row.status==='Pending'&&!row.external_open)controls.append(make('small',t('External portal: locked')));
      if(busy.has(row.id))controls.append(make('small',t('Saving…'),'dpp-save'));
      const error=errors.get(row.id);if(error){controls.append(make('small',t(error.message),'dpp-error'));if(error.retry&&row.can_edit){const retry=make('button',t('Retry'),'dpp-reopen');retry.type='button';retry.disabled=busy.has(row.id);retry.addEventListener('click',error.retry);controls.append(retry);}}
      body.append(tr);
    }
    if(!external){const share=state.share;root.querySelector('[data-dpp-share-url]').value=share?.url||'';root.querySelector('[data-dpp-share-state]').textContent=share?.enabled?'Active':'Inactive';root.querySelector('[data-dpp-copy]').disabled=!share?.enabled||pending>0;
      root.querySelectorAll('[data-dpp-share-action]').forEach(button=>{button.disabled=!state.can_edit||pending>0;button.hidden=button.dataset.dppShareAction==='generate'?share?.enabled:!share?.enabled;});}
  };
  const enqueue=(id,fields,files=[],requestKey=crypto.randomUUID())=>{
    if(busy.has(id))return Promise.resolve(false);pending++;epoch++;busy.add(id);errors.delete(id);render();inform('Saving…');
    const job=serial.then(async()=>{
      try{const body=new FormData();body.set('csrf_token',root.dataset.csrf);body.set('revision',getRow(id).revision);body.set('request_key',requestKey);for(const [key,value] of Object.entries(fields))body.set(key,value);files.forEach(file=>body.append('documents',file));const result=await request(root.dataset.rowBase.replace('__row__',encodeURIComponent(id)),{method:'POST',body});setRow(result.row);inform('Saved');return true;}
      catch(error){if(error.row)setRow(error.row);errors.set(id,{message:error.message,retry:()=>enqueue(id,fields,files,requestKey)});inform(error.message,true);return false;}
      finally{pending--;epoch++;busy.delete(id);render();}
    });serial=job.then(()=>{});return job;
  };
  const upload=(row,kind,files,action='upload',fileId='')=>{
    if(!files.length)return;if(files.some(file=>!(/\.(xlsx|xls)$/i.test(file.name)))||action==='replace'&&files.length!==1){errors.set(row.id,{message:'Select Excel files (.xlsx or .xls); replacement requires one file.'});render();return;}
    enqueue(row.id,{action,kind,file_id:fileId,confirmed:action==='replace'?'1':''},files);
  };
  const load=async()=>{const token=++epoch;inform('Loading shipped bundles…');try{const result=await request(root.dataset.api);if(token===epoch&&(external||root.open)){state=result.state;render();inform('');if(targetBundle&&!targetBundleOpened){targetBundleOpened=true;const upcoming=(state.upcoming_bundles||[]).find(bundle=>bundle.id===targetBundle);if(upcoming)showBundleOverview(upcoming,false);}}}catch(error){if(token===epoch)inform(error.message,true);}};
  if(language)root.querySelector('[data-dpp-language]')?.addEventListener('change',event=>{language.set(event.target.value);render();inform(feedback.dataset.message||'',feedback.classList.contains?.('is-error')||false);});
  if(opener)opener.addEventListener('click',()=>{if(root.open)return;root.showModal();load();});else load();
  if(!external){
    root.querySelector('[data-dpp-copy]').addEventListener('click',async()=>{try{await navigator.clipboard.writeText(state.share.url);inform('Link copied');}catch(_){root.querySelector('[data-dpp-share-url]').select();inform('Select and copy the external link.');}});
    root.querySelectorAll('[data-dpp-share-action]').forEach(button=>button.addEventListener('click',()=>{
      if(pending)return;const action=button.dataset.dppShareAction;if(action!=='generate'&&!confirm('The current external link will stop working. Continue?'))return;
      pending++;epoch++;render();inform('Saving…');
      const task=serial.then(async()=>{try{const body=new FormData();body.set('csrf_token',root.dataset.csrf);body.set('action',action);body.set('year',root.dataset.year);const result=await request(root.dataset.shareApi,{method:'POST',body});state=result.state;inform('Saved');}catch(error){inform(error.message,true);}finally{pending--;epoch++;render();}});serial=task.then(()=>{});
    }));
    const close=()=>{if(pending){inform('Saving… Please wait.');return;}epoch++;root.close();};root.querySelector('[data-dpp-close]').addEventListener('click',close);root.addEventListener('cancel',event=>{event.preventDefault();close();});root.addEventListener('click',event=>{if(event.target!==root)return;const r=root.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)close();});
  }
  const closeReopen=()=>{if(!pending)reopen.close();};reopen.querySelector('[data-dpp-reopen-cancel]').addEventListener('click',closeReopen);reopen.querySelector('[data-dpp-reopen-close]').addEventListener('click',closeReopen);reopen.addEventListener('click',event=>{if(event.target!==reopen)return;const r=reopen.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeReopen();});reopen.addEventListener('cancel',event=>{if(pending)event.preventDefault();});
  reopen.querySelector('[data-dpp-reopen-form]').addEventListener('submit',async event=>{event.preventDefault();if(pending)return;const ok=await enqueue(reopenId,{action:'reopen',external_open:reopen.querySelector('[data-dpp-reopen-external]').checked?'1':'0'});if(ok)reopen.close();});
  if((targetRow||targetBundle)&&opener&&!root.open){root.showModal();load();}
  const refresh=async()=>{if(pending||reading||document.hidden||opener&&!root.open||reopen.open||extraHelpDialog?.open)return;reading=true;const token=epoch;try{const result=await request(root.dataset.api);if(!pending&&epoch===token){state=result.state;render();}}catch(_){ }finally{reading=false;}};
  setInterval(refresh,30000);window.addEventListener('focus',refresh);window.addEventListener('beforeunload',event=>{if(pending){event.preventDefault();event.returnValue='';}});
})();
