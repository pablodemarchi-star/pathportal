(() => {
  document.querySelectorAll('[data-announcement-routing]').forEach(root=>{
    const select=root.querySelector('[data-announcement-owner]'),status=root.querySelector('[data-announcement-owner-status]');
    const section=root.closest('[data-announcements-section]');let state,busy=false;
    const request=async options=>{const response=await fetch(root.dataset.api,{cache:'no-store',...options});const result=await response.json();if(!response.ok||!result.ok)throw Error(result.error||'The playback assignment could not be saved.');return result;};
    const paint=()=>{select.replaceChildren();const empty=document.createElement('option');empty.value='';empty.textContent='Choose a confirmed staff member';select.append(empty);for(const person of state.people){const option=document.createElement('option');option.value=person.ref;option.textContent=person.name+' · '+person.roles.join(', ');select.append(option);}select.value=state.owner_ref;select.disabled=busy||!state.can_edit;};
    const load=async()=>{try{state=await request();paint();status.textContent=state.owner_ref?'This person controls playback and staff access from their session portal.':'Assign a responsible person before using session audio.';}catch(error){status.textContent=error.message;}};
    select.addEventListener('change',async()=>{const value=select.value;if(state.owner_ref!==value&&!confirm('Change the playback responsible person? The current device will disconnect and audio permissions will need to be assigned again.')){paint();return;}busy=true;select.disabled=true;status.textContent='Saving…';const body=new FormData();body.set('csrf_token',section.dataset.csrf);body.set('revision',state.revision);body.set('owner_ref',value);try{state=await request({method:'POST',body});status.textContent='Saved';}catch(error){status.textContent=error.message;await load();}finally{busy=false;paint();}});
    load();
  });
})();
