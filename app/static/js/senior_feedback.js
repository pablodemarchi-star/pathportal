(() => {
  const form = document.querySelector('[data-senior-form]');
  if (!form) return;
  const config = JSON.parse(document.getElementById('senior-config').textContent);
  const fields = [...form.querySelectorAll('textarea[name], input[data-kind="scale"]')];
  const sections = [...form.querySelectorAll('[data-section]')];
  const nav = [...form.querySelectorAll('[data-section-nav]')];
  const error = document.querySelector('[data-error]');
  const status = form.querySelector('[data-save-state]');
  const dialog = document.querySelector('[data-confirm]');
  let busy = false;
  const answered = field => Boolean(field.value.trim());
  function progress() {
    const count = fields.filter(answered).length;
    form.querySelector('[data-progress-label]').textContent = `${count} of ${fields.length} questions answered`;
    form.querySelector('[data-progress]').value = count / fields.length * 100;
    sections.forEach((section, index) => {
      const inputs = [...section.querySelectorAll('textarea[name], input[data-kind="scale"]')];
      form.querySelector(`[data-section-status="${index}"]`).textContent = `${inputs.filter(answered).length} / ${inputs.length} answered`;
    });
  }
  nav.forEach((button, index) => button.addEventListener('click', () => {
    sections.forEach((section, n) => { section.hidden = n !== index; });
    nav.forEach((item, n) => item.setAttribute('aria-current', n === index ? 'step' : 'false'));
    sections[index].querySelector('h2').focus();
  }));
  const changed = () => { status.textContent = 'Unsaved changes'; progress(); };
  form.querySelectorAll('[data-rating]').forEach(radio => radio.addEventListener('input', () => {
    fields.find(field => field.name === radio.dataset.rating).value = radio.value;
  }));
  form.querySelectorAll('[data-clear-rating]').forEach(button => button.addEventListener('click', () => {
    fields.find(field => field.name === button.dataset.clearRating).value = '';
    form.querySelectorAll('[data-rating]').forEach(radio => {
      if (radio.dataset.rating === button.dataset.clearRating) radio.checked = false;
    });
    changed();
  }));
  form.addEventListener('input', changed);
  form.querySelector('[data-cancel]').addEventListener('click', () => { if (!busy) window.location.assign(config.exit); });
  async function send(action, confirmed = false) {
    if (busy) return;
    busy = true; error.hidden = true;
    const buttons = [...form.querySelectorAll('.tf-save-actions button')];
    buttons.forEach(button => { button.disabled = true; });
    try {
      const answers = {};
      fields.filter(answered).forEach(field => { answers[field.name] = field.dataset.kind === 'scale' ? Number(field.value) : field.value; });
      const data = new FormData();
      data.set('csrf_token', config.csrf); data.set('revision', String(config.revision));
      data.set('action', action); data.set('answers', JSON.stringify(answers));
      if (confirmed) data.set('confirm_incomplete', '1');
      const response = await fetch(config.api, {method:'POST', body:data, headers:{Accept:'application/json'}});
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'Could not save your feedback. Please try again.');
      config.revision = result.revision;
      window.location.replace(config.exit);
    } catch (err) { error.textContent = err.message; error.hidden = false; error.focus(); }
    finally { busy = false; buttons.forEach(button => { button.disabled = false; }); }
  }
  form.querySelector('[data-save]').addEventListener('click', () => send('save'));
  form.addEventListener('submit', event => {
    event.preventDefault(); if (busy) return;
    const missing = fields.filter(field => !answered(field)).length;
    document.querySelector('[data-confirm-text]').textContent = (missing ? `${missing} questions have not been answered. Do you want to submit anyway? ` : 'Do you want to submit your feedback? ') + 'After submission, you will no longer be able to view or edit your responses.';
    dialog.showModal();
  });
  document.querySelector('[data-no]').addEventListener('click', () => dialog.close());
  document.querySelector('[data-yes]').addEventListener('click', () => { dialog.close(); send('submit', true); });
  progress(); nav[0].setAttribute('aria-current', 'step');
})();
