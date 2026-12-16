(() => {
  const host = document.querySelector('[data-staff-feedback]');
  if (!host) return;
  const dialog = document.querySelector('[data-feedback-dialog]'), body = dialog.querySelector('[data-feedback-body]');
  const error = dialog.querySelector('[data-feedback-error]'), next = dialog.querySelector('[data-feedback-next]'), back = dialog.querySelector('[data-feedback-back]');
  const opener = host.querySelector('[data-feedback-open]');
  let state, values = {}, steps = [], step = 0, busy = false, submitted = false;
  const draftKey = 'path-staff-feedback:' + host.dataset.api;
  const el = (tag, text, cls) => { const item = document.createElement(tag); if (text !== undefined) item.textContent = text; if (cls) item.className = cls; return item; };
  const identitySelected = () => ['anonymous', 'profile'].includes(values.identity_mode);
  const anonymous = () => values.identity_mode !== 'profile';
  const saveDraft = () => { if (submitted || !state) return; try { localStorage.setItem(draftKey, JSON.stringify({revision: state.revision, values})); dialog.querySelector('[data-feedback-saved]').textContent = 'Draft saved on this device'; } catch (_) { dialog.querySelector('[data-feedback-saved]').textContent = ''; } };
  const showError = text => { error.textContent = text; error.hidden = !text; if (text) error.focus(); };
  const activeQuestion = q => !(q.condition === 'explore_roles' && (anonymous() || values.explore_roles !== 'Yes')) && !(q.condition === 'roles' && (anonymous() || !(values.roles || []).includes('Other (not listed above)')));
  function question(q) {
    const locked = !identitySelected();
    const disabled = locked || Boolean(q.identified_only && anonymous());
    const box = el('fieldset', undefined, 'sf-question' + (locked ? ' is-locked' : disabled ? ' is-unavailable' : '')); box.dataset.question = q.key; box.disabled = disabled;
    const title = el('legend');
    if (q.number) title.append(el('span', q.number, 'sf-question-number'));
    title.append(document.createTextNode(q.text + (q.optional ? ' (optional)' : ''))); box.append(title);
    if (q.hint) box.append(el('p', q.hint, 'sf-help'));
    if (!locked && disabled) box.append(el('p', 'This question is unavailable for anonymous submissions because your answer needs to be linked to your staff profile.', 'sf-anonymous-note'));
    const changed = () => { saveDraft(); showError(''); };
    if (q.kind === 'scale') {
      const ratings = el('div', undefined, 'sf-ratings');
      for (let n = 1; n <= 10; n++) {
        const label = el('label'), input = el('input'); input.type = 'radio'; input.name = q.key; input.value = String(n); input.checked = values[q.key] === n; input.disabled = values[q.key] === 'not_applicable';
        input.setAttribute('aria-label', n + (n === 1 ? ' · ' + q.low : n === 10 ? ' · ' + q.high : ''));
        input.addEventListener('change', () => { values[q.key] = n; changed(); }); label.append(input, el('span', String(n))); ratings.append(label);
      }
      box.append(ratings);
      const scale = el('div', undefined, 'sf-scale-labels'); scale.append(el('span', '1 · ' + q.low), el('span', '10 · ' + q.high)); box.append(scale);
      if (q.skip) { const label = el('label', undefined, 'sf-choice sf-skip'), input = el('input'); input.type = 'checkbox'; input.checked = values[q.key] === 'not_applicable'; input.addEventListener('change', () => { values[q.key] = input.checked ? 'not_applicable' : null; changed(); render(false); }); label.append(input, el('span', q.skip)); box.append(label); }
    } else if (q.kind === 'text') {
      const input = el('textarea'); input.rows = 4; input.maxLength = 5000; input.value = values[q.key] || ''; input.setAttribute('aria-label', q.text); input.addEventListener('input', () => { values[q.key] = input.value; changed(); }); box.append(input);
    } else {
      const list = el('div', undefined, 'sf-options');
      for (const choice of q.choices) {
        const label = el('label', undefined, 'sf-choice'), input = el('input'); input.type = q.kind === 'multi' ? 'checkbox' : 'radio'; input.name = q.key; input.value = choice;
        input.checked = q.kind === 'multi' ? (values[q.key] || []).includes(choice) : values[q.key] === choice;
        input.addEventListener('change', () => { values[q.key] = q.kind === 'multi' ? Array.from(list.querySelectorAll('input:checked'), item => item.value) : choice; changed(); if (q.key === 'explore_roles' || q.key === 'roles') render(false); });
        label.append(input, el('span', choice)); list.append(label);
      }
      box.append(list);
    }
    return box;
  }
  function render(scroll = true) {
    const focused = !scroll ? document.activeElement : null;
    const focusedKey = focused?.closest?.('[data-question]')?.dataset.question;
    const focusedValue = focused?.value;
    const previousScroll = body.scrollTop;
    body.replaceChildren();
    back.disabled = step === 0 || busy; next.disabled = busy; next.textContent = step === steps.length - 1 ? 'Submit feedback' : 'Continue';
    dialog.querySelector('[data-feedback-step]').textContent = 'Step ' + (step + 1) + ' of ' + steps.length;
    dialog.querySelector('[data-feedback-position]').textContent = steps[step].title;
    dialog.querySelector('[data-feedback-progress]').value = ((step + 1) / steps.length) * 100;
    if (step === 0) {
      body.append(el('p', state.intro, 'sf-intro'));
      const note = el('aside', undefined, 'sf-feedback-note');
      const icon = el('span', '✦', 'sf-feedback-note-icon'); icon.setAttribute('aria-hidden', 'true');
      note.append(icon, el('p', state.feedback_note)); body.append(note);
      const identity = el('fieldset', undefined, 'sf-identity'); identity.dataset.question = 'identity_mode';
      identity.append(el('legend', 'How would you like to submit your feedback?'));
      const options = el('div', undefined, 'sf-identity-options');
      for (const [mode, title, description] of [
        ['anonymous', 'Anonymous feedback', 'Your answers will not be linked to your staff profile.'],
        ['profile', 'Feedback linked to my profile', 'Your answers will be linked to your staff profile and name.']
      ]) {
        const label = el('label', undefined, 'sf-identity-choice'), input = el('input');
        input.type = 'radio'; input.name = 'feedback_identity'; input.value = mode; input.checked = values.identity_mode === mode;
        input.addEventListener('change', () => {
          values.identity_mode = mode; delete values.full_name;
          if (anonymous()) for (const group of state.groups) for (const q of group.questions) if (q.identified_only) delete values[q.key];
          saveDraft(); showError(''); render(false);
        });
        const text = el('span'); text.append(el('strong', title), el('small', description)); label.append(input, text); options.append(label);
      }
      identity.append(options); body.append(identity);
      body.append(el('p', 'Anonymous responses are not linked to your staff profile. We record separately only that you completed this survey. Questions about future work and roles are unavailable for anonymous submissions.', 'sf-help'));
    }
    for (const group of steps[step].groups) {
      const section = el('section', undefined, 'sf-group'); section.append(el('h3', group.number + '. ' + group.title));
      if (group.number === 1) section.append(el('p', state.scale_intro, 'sf-scale-intro'));
      for (const q of group.questions) if (activeQuestion(q)) section.append(question(q));
      body.append(section);
    }
    if (step === steps.length - 1) body.append(el('p', 'Your feedback will be submitted ' + (anonymous() ? 'anonymously. Your answers will not be linked to your profile.' : 'with your staff profile name. After submission, your answers will only be available to Path Examinations.'), 'sf-submit-note'));
    if (scroll) { dialog.scrollTop = 0; body.scrollTop = 0; body.querySelector('h3')?.setAttribute('tabindex', '-1'); body.querySelector('h3')?.focus({preventScroll: true}); }
    else { body.scrollTop = previousScroll; if (focusedKey) { const box = body.querySelector('[data-question="' + focusedKey + '"]'); Array.from(box?.querySelectorAll('input, textarea') || []).find(input => input.value === focusedValue)?.focus({preventScroll: true}); } }
  }
  function validateStep() {
    if (step === 0 && !identitySelected()) {
      showError('Please choose anonymous feedback or feedback linked to your profile before continuing.');
      body.querySelector('[data-question="identity_mode"]')?.querySelector('input')?.focus(); return false;
    }
    for (const group of steps[step].groups) for (const q of group.questions) {
      if (!activeQuestion(q) || q.optional || q.identified_only && anonymous()) continue;
      const v = values[q.key]; let valid;
      if (q.kind === 'scale') valid = Number.isInteger(v) && v >= 1 && v <= 10 || q.skip && v === 'not_applicable';
      else if (q.kind === 'choice') valid = q.choices.includes(v);
      else if (q.kind === 'multi') valid = Array.isArray(v) && v.length && v.every(item => q.choices.includes(item));
      else valid = typeof v === 'string' && Boolean(v.trim());
      if (!valid) { showError(q.key === 'other_role' ? 'Please specify the other role you are interested in.' : 'Please complete question ' + q.number + ' before continuing.'); const target = body.querySelector('[data-question="' + q.key + '"]'); target?.classList.add('has-error'); target?.querySelector('input:not(:disabled), textarea')?.focus(); return false; }
    }
    return true;
  }
  function unlockInvoice(allowed) {
    const form = document.querySelector('[data-staff-invoice-form]');
    if (!form) return;
    form.dataset.feedbackBlocked = allowed ? 'false' : 'true';
    form.querySelector('[data-staff-invoice-input]').disabled = !allowed;
    form.querySelector('[data-staff-invoice-submit]').disabled = !allowed;
    form.querySelector('[data-invoice-gate]').hidden = allowed;
  }
  function completed(message) {
    submitted = true; values = {}; try { localStorage.removeItem(draftKey); } catch (_) {}
    host.querySelector('[data-feedback-chip]').textContent = 'Completed'; host.querySelector('[data-feedback-chip]').className = 'sf-chip is-completed';
    host.querySelector('[data-feedback-context]').textContent = 'Thank you for sharing your experience.'; opener.disabled = true;
    unlockInvoice(true);
    body.replaceChildren(el('div', '✓', 'sf-success-symbol'), el('h3', 'Thank you!'), el('p', message, 'sf-intro'));
    dialog.querySelector('.sf-footer').hidden = true; dialog.querySelector('.sf-progress-area').hidden = true; state = null; steps = [];
    dialog.querySelector('[data-feedback-close]').setAttribute('aria-label', 'Close');
  }
  opener.addEventListener('click', async () => {
    if (opener.disabled || busy) return;
    busy = true; opener.disabled = true;
    try {
      const response = await fetch(host.dataset.api, {cache: 'no-store', headers: {Accept: 'application/json'}}), result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'Could not open Staff feedback.');
      if (result.state.completed) { try { localStorage.removeItem(draftKey); } catch (_) {} values = {}; host.querySelector('[data-feedback-chip]').textContent = 'Completed'; host.querySelector('[data-feedback-chip]').className = 'sf-chip is-completed'; unlockInvoice(result.state.invoice_allowed); return; }
      if (!result.state.available) throw new Error(result.state.reason);
      state = {...result.state, intro: result.intro, scale_intro: result.scale_intro, feedback_note: result.feedback_note}; values = {...state.values}; submitted = false;
      try { const draft = JSON.parse(localStorage.getItem(draftKey)); if (draft?.revision === state.revision) values = {...values, ...draft.values}; delete values.full_name; } catch (_) {}
      const groups = state.groups;
      steps = [ {title: 'Your experience', groups: groups.filter(g => [1,2].includes(g.number))},
                {title: 'Tools and your role', groups: groups.filter(g => [3,4,5].includes(g.number))},
                {title: 'Online examinations', groups: groups.filter(g => g.number === 6)},
                {title: 'Looking forward', groups: groups.filter(g => g.number === 7)},
                {title: 'Final thoughts', groups: groups.filter(g => g.number === 8)} ].filter(s => s.groups.length);
      step = 0; busy = false; showError(''); dialog.querySelector('.sf-footer').hidden = false; dialog.querySelector('.sf-progress-area').hidden = false;
      dialog.showModal(); document.body.classList.add('sf-dialog-open'); render();
    } catch (err) { host.querySelector('[data-feedback-context]').textContent = err.message; }
    finally { busy = false; if (!submitted && state?.completed !== true && host.querySelector('[data-feedback-chip]').textContent !== 'Completed') opener.disabled = false; }
  });
  back.addEventListener('click', () => { if (step > 0 && !busy) { saveDraft(); showError(''); step--; render(); } });
  next.addEventListener('click', async () => {
    if (busy || !validateStep()) return;
    saveDraft();
    if (step < steps.length - 1) { step++; render(); return; }
    busy = true; next.disabled = true; back.disabled = true; next.textContent = 'Submitting…'; showError('');
    try {
      const data = new FormData(); data.append('csrf_token', host.dataset.csrf); data.append('revision', String(state.revision)); data.append('answers', JSON.stringify(values));
      const response = await fetch(host.dataset.api, {method: 'POST', body: data, headers: {Accept: 'application/json'}}), result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'Your feedback could not be submitted. Please try again.');
      completed(result.message);
    } catch (err) { showError(err.message); next.disabled = false; back.disabled = false; next.textContent = 'Submit feedback'; }
    finally { busy = false; }
  });
  const close = () => { if (busy) return; saveDraft(); dialog.close(); };
  dialog.querySelector('[data-feedback-close]').addEventListener('click', close);
  dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
  dialog.addEventListener('close', () => { document.body.classList.remove('sf-dialog-open'); if (!opener.disabled) opener.focus(); });
})();
