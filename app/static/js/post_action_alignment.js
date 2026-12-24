/* Keep the department for each task aligned with its description's full height. */
(() => {
  window.sortPostRows=()=>{const table=document.querySelector('[data-post-sort-arrival]');if(!table)return;const body=table.querySelector('tbody');const rows=[...body.querySelectorAll('[data-post-row]')];rows.sort((a,b)=>Number(a.dataset.bundleSortRank??1)-Number(b.dataset.bundleSortRank??1)||(a.dataset.bundleSortDate||'').localeCompare(b.dataset.bundleSortDate||'')||Number(a.dataset.bundleSortId||0)-Number(b.dataset.bundleSortId||0)||Number(a.dataset.attendanceComplete)-Number(b.dataset.attendanceComplete)||(a.dataset.attendanceComplete==='1'?a.dataset.arrivalSort.localeCompare(b.dataset.arrivalSort):0)||Number(a.dataset.postOriginalOrder)-Number(b.dataset.postOriginalOrder));rows.forEach(row=>body.append(row));};
  const slots=['attendance','receipt','submitted','materials','materials_issue','review','discrepancy','results','results_communication'];
  const selectors={'attendance':'[data-post-action]','receipt':'[data-return-package-action]','submitted':'[data-submitted-exams-action]','materials':'[data-supervisor-materials-action]','materials_issue':'[data-supervisor-materials-issue]','review':'[data-package-review-action]','discrepancy':'[data-package-discrepancy-action]','results':'[data-results-marking-action]','results_communication':'[data-results-communication-action]'};
  const align=row=>{
    if(!row)return;
    const descriptions=row.querySelector('[data-post-actions]');
    const stack=row.querySelector('.pa-department-stack');
    if(!descriptions||!stack)return;
    const pairs=slots.map(slot=>({department:row.querySelector(`[data-department-slot="${slot}"]`),description:row.querySelector(`[data-action-slot="${slot}"]`)}))
      .filter(pair=>pair.department&&pair.description&&!pair.description.hidden);
    // First make room for each chip, then use the actual positions of the descriptions.
    pairs.forEach(({department,description})=>{department.style.minHeight='';description.style.minHeight='';});
    pairs.forEach(({department,description})=>{
      const height=Math.ceil(Math.max(description.getBoundingClientRect().height,department.getBoundingClientRect().height));
      department.style.minHeight=description.style.minHeight=`${height}px`;
    });
    const bounds=descriptions.getBoundingClientRect();
    pairs.forEach(({department,description})=>{department.style.top=`${description.getBoundingClientRect().top-bounds.top}px`;});
    stack.style.height=`${Math.ceil(bounds.height)}px`;
  };
  window.syncPostActionDepartments=row=>{
    const cell=row.querySelector('[data-post-department]');
    const stack=document.createElement('div');stack.className='pa-department-stack';
    for(const slot of slots){
      const description=row.querySelector(`[data-action-slot="${slot}"]`);
      const text=row.querySelector(selectors[slot])?.textContent.trim();
      const name=slot==='attendance'?row.dataset.attendanceDepartment:slot==='results'?'MANAGEMENT':slot==='results_communication'?row.dataset.resultsCommunicationDepartment:['review','materials'].includes(slot)?'LOGISTICS':'ADMIN';
      const due={receipt:'returnPackageDue',submitted:'submittedExamsDue',review:'packageReviewDue',discrepancy:'packageDiscrepancyDue',materials:'supervisorMaterialsDue',materials_issue:'supervisorMaterialsIssueDue',results:'resultsMarkingDue',results_communication:'resultsCommunicationDue'};
      const active=slot==='attendance'?Boolean(text||(name&&name!=='-')):row.dataset[due[slot]]==='1';
      if(description)description.hidden=!active;
      const wrapper=document.createElement('div');wrapper.dataset.departmentSlot=slot;wrapper.hidden=!active;
      if(name&&name!=='-'){
        const chip=document.createElement('span');chip.className='responsible-chip users-department-chip';chip.textContent=name;wrapper.append(chip);
      }else if(active&&name)wrapper.textContent=name;
      stack.append(wrapper);
    }
    cell.replaceChildren(stack);align(row);
  };
  const resize=typeof ResizeObserver==='function'?new ResizeObserver(entries=>entries.forEach(entry=>align(entry.target.closest('[data-post-row]')))):null;
  document.querySelectorAll('[data-post-row]').forEach(row=>{
    window.syncPostActionDepartments(row);
    const descriptions=row.querySelector('[data-post-actions]');
    if(descriptions){resize?.observe(descriptions);descriptions.querySelectorAll('[data-action-slot]').forEach(slot=>resize?.observe(slot));}
  });
})();
