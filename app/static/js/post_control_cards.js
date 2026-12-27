/* Shared presentation for post-control cards; workflow states remain authoritative. */
(() => {
  const table=document.querySelector('.pc-table');if(!table)return;
  const make=(cls,text)=>{const node=document.createElement('span');node.className=cls;if(text!==undefined)node.textContent=text;return node;};
  const configurations=new WeakMap(),pending=new Set();let scheduled=false;
  const align=row=>{
    const cards=[...row.querySelectorAll('.pc-card')];if(!cards.length)return;
    cards.forEach(card=>{card.style.minHeight='';});
    const height=Math.ceil(Math.max(...cards.map(card=>card.getBoundingClientRect().height)));
    cards.forEach(card=>{card.style.minHeight=height+'px';});
  };
  const schedule=row=>{if(!row)return;pending.add(row);if(scheduled)return;scheduled=true;requestAnimationFrame(()=>{scheduled=false;pending.forEach(align);pending.clear();});};
  const icon=(gate,value)=>{
    let svg=gate.querySelector('[data-post-card-icon]');
    if(!svg){const ns='http://www.w3.org/2000/svg';svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');svg.setAttribute('data-post-card-icon','');const rect=document.createElementNS(ns,'rect');rect.setAttribute('x','5');rect.setAttribute('y','10');rect.setAttribute('width','14');rect.setAttribute('height','10');rect.setAttribute('rx','2');const path=document.createElementNS(ns,'path');svg.append(rect,path);gate.prepend(svg);}
    svg.querySelector('path').setAttribute('d',value==='BLOCKED'?'M8 10V7a4 4 0 0 1 8 0v3':'M8 10V7a4 4 0 0 1 7.4-2.1');
  };
  window.updatePostControlCard=(button,state)=>{
    const config=configurations.get(button);if(!config)return;
    const completed=Number(state.completed)||0,total=Number(state.total)||0,blocked=state.gate==='BLOCKED';
    button.disabled=blocked;button.classList.toggle('is-blocked',blocked);
    config.gate.dataset.postCardGate=state.gate.toLowerCase();icon(config.gate,state.gate);
    config.counter.textContent=total?`${completed}/${total} ${config.kind==='results'?'results':total===1?'control':'controls'}`:'Not configured';
    config.meter.setAttribute('aria-valuemax',String(total||1));config.meter.setAttribute('aria-valuenow',String(completed));
    config.meter.setAttribute('aria-valuetext',total?`${completed} of ${total} completed`:'Not configured');
    button.querySelectorAll('.workflow-deadline-chip').forEach(chip=>{chip.textContent=chip.textContent.replace(/^Deadline\s+/,'');});
    config.fill.style.width=(total?Math.min(100,completed/total*100):0)+'%';
    if(config.help)config.help.textContent=button.dataset.onlineResults==='1'?'Review Management marking, results moderation and institution notification.':blocked?'Available when at least one Marking or Results status is no longer Pending.':'Review marking records, results files and the next action for each module.';
    config.footerLabel.textContent=blocked?'Not available yet':'Open details';config.arrow.hidden=blocked;
    schedule(button.closest('[data-post-row]'));
  };
  for(const [selector,kind,title] of [['[data-attendance-open]','attendance','Attendance'],['[data-return-package-open]','return','Return package'],['[data-results-open]','results','Results']]){
    table.querySelectorAll(selector).forEach(button=>{
      const gate=button.querySelector(kind==='attendance'?'[data-attendance-gate]':kind==='return'?'[data-rp-gate]':'[data-results-gate]');
      const status=button.querySelector(kind==='attendance'?'[data-attendance-progress]':kind==='return'?'[data-rp-progress]':'[data-results-status]');
      if(!gate||!status)return;
      const gateValue=gate.textContent.trim(),counter=kind==='return'?make('pc-counter'):button.querySelector(kind==='attendance'?'[data-attendance-controls]':'[data-results-summary]');
      const counts=(counter.textContent||'').match(/(\d+)\s*\/\s*(\d+)/),completed=kind==='return'?button.dataset.completedSections:Number(counts?.[1]||0),total=kind==='return'?button.dataset.totalSections:Number(counts?.[2]||0);
      counter.classList.add('pc-counter');
      const details=make('pc-card-details');
      if(kind==='attendance')details.append(button.querySelector('[data-attendance-deadlines]'));
      else if(kind==='return'){
        const estimate=button.querySelector('[data-rp-estimate]'),line=make('pc-detail');line.append(make('pc-detail-label','Estimated arrival'),estimate);details.append(line);
        for(const selector of ['[data-rp-received]','[data-rp-delayed]','.rp-deadlines']){const node=button.querySelector(selector);if(node)details.append(node);}
      }else details.append(make('pc-help','Review marking records, results files and the next action for each module.'));
      const top=make('pc-card-top'),progress=make('pc-progress'),meter=make('pc-meter'),fill=make('pc-meter-fill'),footer=make('pc-card-footer'),footerLabel=make('pc-footer-label'),arrow=make('pc-arrow','↗');
      meter.setAttribute('role','progressbar');meter.setAttribute('aria-label',title+' completion');meter.setAttribute('aria-valuemin','0');meter.append(fill);
      progress.append(status,counter);top.append(gate,make('pc-title',title),progress,meter);footer.append(footerLabel,arrow);
      button.replaceChildren(top,details,footer);button.classList.add('pc-card');
      configurations.set(button,{kind,gate,counter,meter,fill,footerLabel,arrow,help:details.querySelector('.pc-help')});
      window.updatePostControlCard(button,{gate:gateValue,completed,total});
    });
  }
  const observer=typeof ResizeObserver==='function'?new ResizeObserver(entries=>entries.forEach(entry=>schedule(entry.target.closest('[data-post-row]')))):null;
  table.querySelectorAll('.pc-card-details').forEach(node=>observer?.observe(node));
  window.addEventListener('resize',()=>table.querySelectorAll('[data-post-row]').forEach(schedule));
  document.fonts?.ready.then(()=>table.querySelectorAll('[data-post-row]').forEach(schedule));
})();
