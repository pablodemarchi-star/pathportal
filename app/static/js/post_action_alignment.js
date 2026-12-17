/* Keep the department for each task aligned with its description's full height. */
(() => {
  window.sortPostRows=()=>{const table=document.querySelector('[data-post-sort-arrival]');if(!table)return;const body=table.querySelector('tbody');const rows=[...body.querySelectorAll('[data-post-row]')];rows.sort((a,b)=>Number(a.dataset.bundleSortRank??1)-Number(b.dataset.bundleSortRank??1)||(a.dataset.bundleSortDate||'').localeCompare(b.dataset.bundleSortDate||'')||Number(a.dataset.bundleSortId||0)-Number(b.dataset.bundleSortId||0)||Number(a.dataset.attendanceComplete)-Number(b.dataset.attendanceComplete)||(a.dataset.attendanceComplete==='1'?a.dataset.arrivalSort.localeCompare(b.dataset.arrivalSort):0)||Number(a.dataset.postOriginalOrder)-Number(b.dataset.postOriginalOrder));rows.forEach(row=>body.append(row));};
  const slots=['attendance','receipt','submitted','materials','materials_issue','review','discrepancy'];
  const selectors={'attendance':'[data-post-action]','receipt':'[data-return-package-action]','submitted':'[data-submitted-exams-action]','materials':'[data-supervisor-materials-action]','materials_issue':'[data-supervisor-materials-issue]','review':'[data-package-review-action]','discrepancy':'[data-package-discrepancy-action]'};
  const align=row=>{
    for(const slot of slots){
      const department=row.querySelector(`[data-department-slot="${slot}"]`);
      const description=row.querySelector(`[data-action-slot="${slot}"]`);
      if(department&&description&&!description.hidden){
        department.style.minHeight='';description.style.minHeight='';
        const height=Math.ceil(Math.max(description.getBoundingClientRect().height,department.getBoundingClientRect().height));
        department.style.minHeight=description.style.minHeight=`${height}px`;
      }
    }
  };
  window.syncPostActionDepartments=row=>{
    const cell=row.querySelector('[data-post-department]');
    const stack=document.createElement('div');stack.className='pa-department-stack';
    for(const slot of slots){
      const description=row.querySelector(`[data-action-slot="${slot}"]`);
      const text=row.querySelector(selectors[slot])?.textContent.trim();
      const name=slot==='attendance'?row.dataset.attendanceDepartment:['review','materials'].includes(slot)?'LOGISTICS':'ADMIN';
      const due={receipt:'returnPackageDue',submitted:'submittedExamsDue',review:'packageReviewDue',discrepancy:'packageDiscrepancyDue',materials:'supervisorMaterialsDue',materials_issue:'supervisorMaterialsIssueDue'};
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
    if(descriptions)resize?.observe(descriptions);
  });
})();
