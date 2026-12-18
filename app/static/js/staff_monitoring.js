(() => {
  const root = document.querySelector('[data-monitoring-report]');
  if (!root) return;
  const form = document.querySelector('[data-monitoring-editor]');
  const live = root.querySelector('[data-monitoring-live]');
  let checking = false;
  const refresh = async () => {
    if (checking || document.hidden) return;
    checking = true;
    try {
      const response = await fetch(root.dataset.statusUrl, {credentials:'same-origin', cache:'no-store'});
      if (!response.ok || response.redirected) return;
      const current = await response.json();
      const sourceChanged = current.source_signature !== root.dataset.sourceSignature;
      const reviewChanged = String(current.revision) !== root.dataset.revision;
      if (sourceChanged || reviewChanged) {
        if (!form && root.dataset.mode === 'automatic') { window.location.reload(); return; }
        live.hidden = false;
        live.textContent = 'New source evidence or a newer moderated version is available. Your current view and edits have been preserved. Reload to compare versions before saving or downloading.';
      }
    } catch (_) { /* Keep the current report and any unsaved wording. */ }
    finally { checking = false; }
  };
  setInterval(refresh, 60000);
  window.addEventListener('focus', refresh);
  if (!form) return;
  const status = document.querySelector('[data-monitoring-status]');
  let dirty = false, saving = false;
  form.addEventListener('input', () => { dirty = true; });
  form.addEventListener('change', () => { dirty = true; });
  window.addEventListener('beforeunload', event => {
    if (dirty) { event.preventDefault(); event.returnValue = ''; }
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (saving || !form.reportValidity()) return;
    saving = true;
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    status.textContent = 'Saving moderated report…';
    try {
      const response = await fetch(form.action || window.location.href, {
        method: 'POST', body: new FormData(form), credentials: 'same-origin'
      });
      if (!response.ok) throw new Error(await response.text());
      if (!response.redirected || !new URL(response.url).pathname.includes('/staff-monitoring/')) {
        throw new Error('Your session may have expired. Sign in again in another tab, then retry without closing this editor.');
      }
      dirty = false;
      window.location.assign(response.url);
    } catch (error) {
      status.textContent = error.message || 'The report could not be saved. Your edits are still here; please retry.';
      status.scrollIntoView({block:'center', behavior:'smooth'});
      button.disabled = false;
      saving = false;
    }
  });
})();
