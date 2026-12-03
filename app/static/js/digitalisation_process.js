(() => {
  const root=document.querySelector('[data-digital-process]');if(!root)return;
  const external=root.dataset.external==='1',opener=document.querySelector('[data-digital-process-open]');
  const language=external?window.DigitalisationLanguage:null;
  const t=text=>language?language.t(text):text;
  const nav=root.querySelector('[data-dpp-bundles]'),body=root.querySelector('[data-dpp-rows]'),feedback=root.querySelector('[data-dpp-feedback]'),reopen=root.querySelector('[data-dpp-reopen-dialog]');
  let state,selected,pending=0,serial=Promise.resolve(),epoch=0,reading=false,reopenId;
  const busy=new Set(),errors=new Map();
  const make=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  const inform=(text,error=false)=>{feedback.dataset.message=text;feedback.textContent=t(text);feedback.classList.toggle('is-error',error);};
  const getRow=id=>state?.bundles.flatMap(bundle=>bundle.rows).find(row=>row.id===id);
  const badge=status=>make('span',t(status),'dpp-status '+(status==='Completed'?'is-completed':'is-pending'));
  const request=async(url,options={})=>{
    const response=await fetch(url,{cache:'no-store',headers:{Accept:'application/json'},...options});let result;
    try{result=await response.json();}catch(_){throw new Error(external&&response.status===404?'This portal link is no longer available. Please contact Path Examinations.':'The record could not be loaded. Please retry.');}
    if(!response.ok||!result.ok){const error=new Error(result.error||'The record could not be saved.');error.row=result.row;throw error;}return result;
  };
  const setRow=row=>{for(const bundle of state.bundles){const index=bundle.rows.findIndex(item=>item.id===row.id);if(index>=0){bundle.rows[index]=row;bundle.status=bundle.rows.every(item=>item.status==='Completed')?'Completed':'Pending';}}};
  const previewPackage=file=>{
    const viewer=make('dialog',undefined,'dpp-package-viewer');viewer.setAttribute('aria-label',file.name);const header=make('header'),title=make('strong',file.name),close=make('button',t('×'),'icon-button');close.type='button';close.setAttribute('aria-label',t('Close file preview'));header.append(title,close);const frame=make('iframe');frame.title=file.name;frame.src=file.preview;frame.setAttribute('sandbox','allow-scripts allow-same-origin allow-popups allow-downloads');frame.referrerPolicy='no-referrer';const fallback=make('a',t('Open in Drive / download ↗'));fallback.href=file.url;fallback.target='_blank';fallback.rel='noopener noreferrer';viewer.append(header,frame,fallback);document.body.append(viewer);const dismiss=()=>{viewer.close();frame.src='about:blank';viewer.remove();};close.addEventListener('click',dismiss);viewer.addEventListener('cancel',event=>{event.preventDefault();dismiss();});viewer.addEventListener('click',event=>{if(event.target!==viewer)return;const box=viewer.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dismiss();});viewer.showModal();
  };
  const accessDetails=()=>{
    const viewer=make('dialog',undefined,'dpp-access-dialog');const header=make('header'),close=make('button','×','icon-button');close.type='button';close.setAttribute('aria-label',t('Close'));header.append(make('h3',t('Sinapsis access details for markers')),close);viewer.append(header);
    const intro=make('p');intro.append(document.createTextNode(t('Use the following credentials to ')));const access=make('a',t('access Sinapsis'));access.href='https://sinapsis.pathexaminations.com/external-staff';access.target='_blank';access.rel='noopener noreferrer';intro.append(access,document.createTextNode(t(' and upload marks for the different modules of an exam session:')));viewer.append(intro);
    for(const [key,label] of [['username','Username'],['password','Password']]){const line=make('div',undefined,'dpp-access-value'),value=state.marker_access?.[key]||'';const copy=make('button','⧉','secondary-button');copy.type='button';copy.setAttribute('aria-label',t('Copy')+' '+t(label));copy.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(value);copy.textContent='✓';}catch(_){copy.textContent=t('Select and copy');}});line.append(make('strong',t(label)+':'),make('code',value),copy);viewer.append(line);}
    document.body.append(viewer);const dismiss=()=>{viewer.close();viewer.remove();};close.addEventListener('click',dismiss);viewer.addEventListener('cancel',event=>{event.preventDefault();dismiss();});viewer.addEventListener('click',event=>{if(event.target!==viewer)return;const box=viewer.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dismiss();});viewer.showModal();
  };
  const render=()=>{
    if(!state)return;nav.replaceChildren();body.replaceChildren();
    if(!state.bundles.some(bundle=>bundle.id===selected))selected=state.bundles[0]?.id;
    for(const bundle of state.bundles){const button=make('button',undefined,'dpp-bundle'+(bundle.id===selected?' is-active':''));button.type='button';button.setAttribute('aria-pressed',String(bundle.id===selected));button.append(make('strong',bundle.code),badge(bundle.status),make('small',t('Shipment ')+bundle.shipment_date));button.addEventListener('click',()=>{selected=bundle.id;render();});nav.append(button);}
    const bundle=state.bundles.find(item=>item.id===selected),heading=root.querySelector('[data-dpp-heading]');heading.replaceChildren();
    if(!bundle){heading.append(make('h3',t('No shipped bundles yet')),make('p',t('Bundles appear here after the internal team confirms Shipped.')));}
    else{heading.append(make('h3',bundle.code),badge(bundle.status),make('span',bundle.rows.filter(row=>row.status==='Completed').length+'/'+bundle.rows.length+' '+t('rows completed · Shipment')+' '+bundle.shipment_date));}
    if(bundle){const tools=make('div',undefined,'dpp-bundle-tools');for(const [key,label] of [['marking_criteria_l','L'],['marking_criteria_rw','RW']]){if(bundle[key]){const link=make('a',(bundle.exam_set_number||'')+' '+label+' '+t('marking criteria set'),'dpp-folder');link.href=bundle[key];link.target='_blank';link.rel='noopener noreferrer';tools.append(link);}}const access=make('button',t('Sinapsis access details'),'secondary-button');access.type='button';access.addEventListener('click',accessDetails);tools.append(access);heading.append(tools);}
    for(const row of bundle?.rows||[]){
      let resultsCell;
      const tr=make('tr',undefined,row.status==='Completed'?'is-completed':'');
      const cell=(...nodes)=>{const td=make('td');td.dataset.label=['Exam session','Module','Shipped packaged','Submitted exams record','Digitalised exams folder','Marking record','Results record'].map(t)[tr.children.length];td.append(...nodes);tr.append(td);return td;};
      cell(make('strong',row.name),make('small',row.date));cell(make('span',t(row.module),'dpp-module'));
      const packages=cell();for(const file of row.shipped_packages||[]){const link=make('a',file.name,'dpp-submitted');link.href=file.url;link.addEventListener('click',event=>{event.preventDefault();previewPackage(file);});packages.append(link);}
      const submitted=cell();row.submitted.forEach(file=>{const link=make('a',file.name,'dpp-submitted');link.href=file.url;link.target='_blank';link.rel='noopener noreferrer';submitted.append(link);});
      const folder=cell();if(row.folder){const link=make('a',t('Access folder ↗'),'dpp-folder');link.href=row.folder;link.target='_blank';link.rel='noopener noreferrer';folder.append(link);}else folder.append(make('small',t('Not configured')));
      for(const kind of ['marking','results']){
        const td=cell();if(kind==='results')resultsCell=td;const stateBox=make('div',undefined,'dpp-record-status');stateBox.append(make('small',t(kind==='marking'?'Marking status':'Results status')));const selection=make('select');const currentStatus=kind==='marking'?(row.marking_status||'Pending'):row.status;selection.className='dpp-state-select is-'+currentStatus.toLowerCase().replaceAll(' ','-');selection.setAttribute('aria-label',t(kind==='marking'?'Marking status':'Results status')+' — '+row.name+' — '+t(row.module));
        for(const value of kind==='marking'?['Pending','In progress','Partially completed','Completed']:['Pending','Completed']){const option=make('option',t(value));option.value=value;option.disabled=kind==='marking'?['Partially completed','Completed'].includes(value)&&!row.marking.length:value==='Completed'&&!row.can_complete;selection.append(option);}selection.value=currentStatus;selection.disabled=!row.can_edit||busy.has(row.id);selection.addEventListener('change',()=>enqueue(row.id,kind==='marking'?{action:'marking_status',marking_status:selection.value}:{action:selection.value==='Completed'?'complete':'results_pending'}));stateBox.append(selection);td.append(stateBox);

        for(const file of row[kind]){
          const line=make('div',undefined,'dpp-file');const link=make('a',file.name);link.href=file.url;link.target='_blank';link.rel='noopener noreferrer';line.append(link);
          if(row.can_edit){
            const replace=make('button',t('↻'),'dpp-file-action');replace.type='button';replace.disabled=busy.has(row.id);replace.setAttribute('aria-label',t('Replace')+' '+file.name);
            const picker=make('input');picker.type='file';picker.accept='.xlsx,.xls';picker.hidden=true;picker.addEventListener('change',()=>{const files=[...picker.files];if(files.length&&confirm(t('Replace')+' '+file.name+t('? The previous file will be moved to the Drive trash.')))upload(row,kind,files,'replace',file.id);});replace.addEventListener('click',()=>picker.click());line.append(replace,picker);
            const remove=make('button',t('×'),'dpp-file-action');remove.type='button';remove.disabled=busy.has(row.id);remove.setAttribute('aria-label',t('Delete')+' '+file.name);remove.addEventListener('click',()=>{if(confirm(t('Delete')+' '+file.name+t('? It will be moved to the Drive trash.')))enqueue(row.id,{action:'delete',kind,file_id:file.id,confirmed:'1'});});line.append(remove);
          }td.append(line);
        }
        if(row.can_edit){const drop=make('label',undefined,'dpp-drop');drop.append(make('strong',t('+ Upload Excel')),make('small',t('Drop files or click to browse')));
          const input=make('input');input.type='file';input.accept='.xlsx,.xls';input.multiple=true;input.disabled=busy.has(row.id);input.setAttribute('aria-label',t(kind==='marking'?'Marking record':'Results record')+' — '+row.name+' — '+t(row.module));input.addEventListener('change',()=>upload(row,kind,[...input.files]));drop.append(input);
          ['dragenter','dragover'].forEach(type=>drop.addEventListener(type,event=>{event.preventDefault();if(!busy.has(row.id))drop.classList.add('is-over');}));['dragleave','drop'].forEach(type=>drop.addEventListener(type,event=>{event.preventDefault();drop.classList.remove('is-over');}));drop.addEventListener('drop',event=>{if(!busy.has(row.id))upload(row,kind,[...event.dataTransfer.files]);});td.append(drop);
        }
      }
      const controls=resultsCell;
      if(!external&&row.can_reopen){const button=make('button',row.status==='Completed'?'Reopen':'External access','dpp-reopen');button.type='button';button.disabled=busy.has(row.id);button.addEventListener('click',()=>{reopenId=row.id;reopen.querySelector('[data-dpp-reopen-name]').textContent=row.name+' · '+row.module;reopen.querySelector('[data-dpp-reopen-external]').checked=false;reopen.showModal();});controls.append(button);}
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
  const load=async()=>{const token=++epoch;inform('Loading shipped bundles…');try{const result=await request(root.dataset.api);if(token===epoch&&(external||root.open)){state=result.state;render();inform('');}}catch(error){if(token===epoch)inform(error.message,true);}};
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
  const refresh=async()=>{if(pending||reading||document.hidden||opener&&!root.open||reopen.open)return;reading=true;const token=epoch;try{const result=await request(root.dataset.api);if(!pending&&epoch===token){state=result.state;render();}}catch(_){ }finally{reading=false;}};
  setInterval(refresh,30000);window.addEventListener('focus',refresh);window.addEventListener('beforeunload',event=>{if(pending){event.preventDefault();event.returnValue='';}});
})();
