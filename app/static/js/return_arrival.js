(() => {
  const forms = [...document.querySelectorAll('[data-return-arrival-form]')];
  const states = new Map();
  const format = value => String(value).replace(/\D/g, '').slice(0, 8).replace(/^(\d{2})(\d)/, '$1/$2').replace(/^(\d{2}\/\d{2})(\d)/, '$1/$2');
  const number = value => {
    if (!/^\d{2}\/\d{2}\/\d{4}$/.test(value)) return null;
    const [d,m,y] = value.split('/').map(Number);
    const date = new Date(y,m-1,d);
    return date.getFullYear() === y && date.getMonth() === m-1 && date.getDate() === d ? y*10000+m*100+d : null;
  };
  const feedback = (form, state, text='') => {
    form.dataset.saveState = state;
    form.querySelector('[data-return-arrival-status]').textContent = {saving:'Saving…',saved:'Saved',error:'Not saved',required:'Required',pending:'Unsaved'}[state];
    const message = form.querySelector('[data-return-arrival-message]');
    message.textContent = text; message.hidden = !text;
    form.querySelector('[data-return-arrival-date]').setAttribute('aria-invalid', state === 'error' ? 'true' : 'false');
    const current = states.get(form);
    form.dispatchEvent(new CustomEvent('return-arrival:state', {bubbles:true, detail:{dirty:Boolean(current?.dirty || current?.busy)}}));
  };
  window.syncReturnArrival = payload => {
    try { localStorage.setItem('return-arrival-updated', String(Date.now())); } catch (_) { }
    forms.filter(form => payload.session_ids.includes(Number(form.dataset.sessionId))).forEach(form => {
      const state = states.get(form);
      const input = form.querySelector('[data-return-arrival-date]');
      form.dataset.minimum = payload.minimum; form.dataset.maximum = payload.maximum;
      form.dataset.incompatible = String(payload.incompatible);
      form.dataset.extended = String(Boolean(payload.extended));
      const materials = document.querySelector(`[data-return-materials-form][data-session-id="${form.dataset.sessionId}"]`);
      if (materials) {
        materials.dataset.returnArrivalComplete = String(payload.complete);
        if (typeof syncReturnMaterialsOptions === 'function') syncReturnMaterialsOptions(materials);
      }
      input.defaultValue = payload.value;
      if (!state.busy && !state.dirty) {
        input.value = payload.value;
        feedback(form, payload.value ? 'saved' : 'required', payload.incompatible ? 'Combined sessions must be in the same year. Adjust the combination first.' : '');
      }
    });
  };
  for (const form of forms) {
    const input = form.querySelector('[data-return-arrival-date]');
    const state = {busy:false,dirty:false,queued:false}; states.set(form,state);
    const validate = () => {
      const value = number(input.value);
      if (value === null) return 'Enter a valid date in dd/mm/yyyy format.';
      if (form.dataset.incompatible === 'true') return 'Combined sessions must be in the same year. Adjust the combination first.';
      if (form.dataset.extended === 'true' && input.value === input.defaultValue) return '';
      if (value < number(form.dataset.minimum) || value > number(form.dataset.maximum)) return `Use a date between ${form.dataset.minimum} and ${form.dataset.maximum}, inclusive.`;
      return '';
    };
    const save = async () => {
      const error = validate();
      if (error) { feedback(form,'error',error); return; }
      if (!state.dirty) { feedback(form, 'saved'); return; }
      if (state.busy) {state.queued=true;return;}
      state.busy=true;
      const value=input.value;
      feedback(form,'saving');
      try {
        const body=new FormData(form); body.set('estimated_arrival_date',value);
        const response=await fetch(form.action,{method:'POST',body,headers:{Accept:'application/json','X-Requested-With':'XMLHttpRequest'}});
        const result=await response.json();
        if (!response.ok || !result.ok) throw new Error(result.error || 'The arrival date could not be saved. Please retry.');
        input.defaultValue=value;
        state.dirty=input.value!==value;
        state.busy=false;
        window.syncReturnArrival(result.arrival);
        if (!state.dirty) feedback(form,'saved');
      } catch(error) {feedback(form,'error',error.message);}
      finally {
        state.busy=false;
        if (state.queued) {state.queued=false;save();}
      }
    };
    input.addEventListener('input',()=>{
      const position=input.selectionStart;
      const digits=input.value.slice(0,position ?? input.value.length).replace(/\D/g,'').length;
      input.value=format(input.value);
      if (position !== null) {
        let caret=0,count=0;
        while(caret<input.value.length && count<digits) {if(/\d/.test(input.value[caret]))count++;caret++;}
        input.setSelectionRange(caret,caret);
      }
      state.dirty=input.value!==input.defaultValue;
      feedback(form,state.dirty?'pending':input.value?'saved':'required');
      if (input.value.length===10) save();
    });
    input.addEventListener('change',save);
    input.addEventListener('blur',()=>{if(state.dirty)save();});
    form.addEventListener('submit',event=>{event.preventDefault();save();});
    const initialError = input.value ? validate() : form.dataset.incompatible === 'true' ? 'Combined sessions must be in the same year. Adjust the combination first.' : '';
    feedback(form, input.value ? initialError ? 'error' : 'saved' : 'required', initialError);
  }
  window.addEventListener('beforeunload',event=>{
    if([...states.values()].some(state=>state.dirty||state.busy)){event.preventDefault();event.returnValue='';}
  });
})();
