(() => {
  const form = document.querySelector('[data-reports-filters]');
  if (!form) return;
  const body = document.querySelector('[data-reports-body]');
  const rows = Array.from(body.querySelectorAll('[data-report-row]'));
  const summary = document.querySelector('[data-score-summary]');
  const ratingValues = new Map(rows.map(row => [row, JSON.parse(row.dataset.scores || '[]')]));
  const updateSummary = visible => {
    if (!summary) return;
    const criteria = Array.from(summary.querySelectorAll('[data-summary-criterion]'));
    const groups = new Map(criteria.map(node => [node.dataset.summaryCriterion, {node, sum:0, count:0}]));
    let sum = 0, count = 0, sessions = 0, responses = 0;
    for (const row of visible) {
      let hasRatings = false;
      for (const score of ratingValues.get(row)) {
        const group = groups.get(score.key);
        if (!group || !Number.isFinite(score.value) || score.value < 1 || score.value > 10) continue;
        group.sum += score.value; group.count++;
        sum += score.value; count++; hasRatings = true;
      }
      if (hasRatings) { sessions++; responses += Number(row.dataset.feedbackCount); }
    }
    const average = (total, size) => size ? (Math.round(total * 10 / size) / 10).toFixed(1) : '—';
    summary.querySelector('[data-summary-average]').textContent = average(sum, count);
    summary.querySelector('[data-summary-sessions]').textContent = sessions;
    summary.querySelector('[data-summary-responses]').textContent = responses;
    for (const {node, sum, count} of groups.values()) node.textContent = average(sum, count);
    summary.querySelector('[data-summary-empty]').hidden = count > 0;
  };
  const query = form.querySelector('[data-reports-query]');
  const format = form.querySelector('[data-reports-format]');
  const sort = form.querySelector('[data-reports-sort]');
  const status = form.querySelector('[data-reports-status]');
  const attention = form.querySelector('[data-reports-attention]');
  const apply = () => {
    const term = query.value.trim().toLocaleLowerCase();
    const visible = rows.filter(row => {
      const data = row.dataset;
      const statusMatch = !status.value || status.value === 'both' && data.complete === '1' || status.value === 'supervisor_pending' && data.report === '0' && data.reportApplicable === '1' || status.value === 'feedback_pending' && data.feedback === '0' && data.feedbackApplicable !== '0';
      row.hidden = !(data.name.toLocaleLowerCase().includes(term) && (!format.value || data.format === format.value) && statusMatch && (!attention.checked || Number(data.attention) > 0));
      return !row.hidden;
    });
    const compare = (a,b) => {
      const x=a.dataset,y=b.dataset;
      if (sort.value === 'priority' && Number(x.attention)!==Number(y.attention)) return Number(y.attention)-Number(x.attention);
      if (sort.value === 'score') {
        if (x.score === '' || y.score === '') { if (x.score !== y.score) return x.score === '' ? 1 : -1; }
        else if (Number(x.score)!==Number(y.score)) return Number(x.score)-Number(y.score);
      }
      if (sort.value.startsWith('name')) return x.name.localeCompare(y.name) * (sort.value.endsWith('_desc')?-1:1);
      return x.date.localeCompare(y.date)*(sort.value==='date_desc'?-1:1) || x.name.localeCompare(y.name);
    };
    rows.sort(compare).forEach(row=>body.appendChild(row));
    const set=(key,value)=>{ const target=document.querySelector(`[data-reports-${key}]`); if(target)target.textContent=value; };
    set('total',visible.length);
    set('supervisor',visible.filter(row=>row.dataset.report==='1').length);
    set('feedback',visible.filter(row=>row.dataset.feedback==='1').length);
    set('complete',visible.filter(row=>row.dataset.complete==='1').length);
    set('alerts',visible.filter(row=>Number(row.dataset.attention)>0).length);
    updateSummary(visible);
    document.querySelector('[data-reports-empty]').hidden=visible.length>0;
    const url=new URL(window.location.href);
    for (const [key,value] of [['q',query.value],['format',format.value],['sort',sort.value],['report_status',status.value],['attention',attention.checked?'1':'']]) {
      if(value)url.searchParams.set(key,value);else url.searchParams.delete(key);
    }
    url.searchParams.set('tab','reports');
    window.history.replaceState(null,'',url);
    document.querySelectorAll('.qc-tabs:not(.qc-format-tabs) a').forEach(anchor => { const next=new URL(anchor.href); for(const [key,value] of url.searchParams)if(key!=='tab')next.searchParams.set(key,value); anchor.href=next.toString(); });
  };
  form.addEventListener('submit',event=>event.preventDefault());
  query.addEventListener('input',apply);
  [format,sort,status,attention].forEach(input=>input.addEventListener('change',apply));
  form.querySelector('[data-reports-year]').addEventListener('change',()=>form.submit());
  apply();
  const dialog=document.querySelector('[data-reports-dialog]');
  const content=dialog.querySelector('[data-reports-content]');
  let requestId=0;
  let lastDetailUrl='';
  let editorFrame=null;
  content.addEventListener('change',async event=>{
    const control=event.target.closest('[data-form-access]');if(!control)return;
    const message=content.querySelector('[data-form-access-message]');
    control.disabled=true;message.textContent='Saving…';
    try{
      const values=new FormData();values.append('csrf_token',document.querySelector('[data-form-access-csrf]').dataset.formAccessCsrf);
      for(const [key,value] of Object.entries({kind:control.dataset.kind,institution_id:control.dataset.institutionId,revision:control.dataset.revision,is_open:control.checked?'1':'0'}))values.append(key,value);
      const response=await fetch(control.dataset.url,{method:'POST',body:values,headers:{Accept:'application/json'}});
      const result=await response.json();if(!response.ok||!result.ok)throw new Error(result.error||'Could not update form access.');
      const updated=await fetch(lastDetailUrl,{cache:'no-store'});if(!updated.ok)throw new Error('Reload the session details.');
      content.innerHTML=await updated.text();
    }catch(error){control.checked=!control.checked;control.disabled=false;message.textContent=error.message;}
  });
  content.addEventListener('click', event=>{
    const edit=event.target.closest('[data-report-edit-url]');
    if(!edit)return;
    editorFrame=document.createElement('iframe');
    editorFrame.src=edit.dataset.reportEditUrl;
    editorFrame.title='Edit end-of-session report';
    editorFrame.style.cssText='width:100%;height:80dvh;border:0;display:block';
    content.replaceChildren(editorFrame);
  });
  window.addEventListener('message', async event=>{
    if(event.origin!==window.location.origin || event.source!==editorFrame?.contentWindow || event.data?.type!=='quality-report-editor-closed')return;
    editorFrame=null;
    content.textContent='Loading updated report…';
    try {
      const response=await fetch(lastDetailUrl,{cache:'no-store'});
      if(!response.ok || response.redirected)throw new Error();
      content.innerHTML=await response.text();
    }catch{content.textContent='Could not reload the report. Close this window and open it again.';}
  });
  document.querySelectorAll('[data-reports-open]').forEach(button=>button.addEventListener('click',async()=>{
    const current=++requestId;
    lastDetailUrl=button.dataset.url;
    editorFrame=null;
    dialog.querySelector('h2').textContent=button.dataset.name;
    content.textContent='Loading reports…';
    if(!dialog.open)dialog.showModal();
    try {
      const response=await fetch(button.dataset.url,{headers:{Accept:'text/html'},cache:'no-store'});
      if(response.redirected)throw new Error('Your sign-in session expired. Please sign in again.');
      if(!response.ok)throw new Error('Reports could not be loaded. Close this window and try again.');
      const html=await response.text();
      if(current===requestId)content.innerHTML=html;
    } catch(error){if(current===requestId)content.textContent=error.message;}
  }));
  const requestedSession=new URL(window.location.href).searchParams.get('open_report');
  if(requestedSession && /^\d+$/.test(requestedSession)){
    const requestedButton=Array.from(document.querySelectorAll('[data-reports-open]')).find(button=>button.dataset.sessionId===requestedSession);
    requestedButton?.click();
  }
  dialog.querySelector('[data-reports-close]').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('click',event=>{
    if(event.target!==dialog)return;
    const rect=dialog.getBoundingClientRect();
    if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close();
  });
})();
