(() => {
  document.querySelectorAll('[data-staff-invoice-form]').forEach(form => {
    const input = form.querySelector('[data-staff-invoice-input]');
    const zone = form.querySelector('[data-staff-invoice-dropzone]');
    const selected = form.querySelector('[data-staff-invoice-selected]');
    const filename = form.querySelector('[data-staff-invoice-filename]');
    const error = form.querySelector('[data-staff-invoice-error]');
    const button = form.querySelector('[data-staff-invoice-submit]');
    let uploading = false, csrfReady = false, submitted = false;
    const blocked = () => form.dataset.feedbackBlocked === 'true';
    const showSelected = () => {
      selected.hidden = !input.files.length;
      filename.textContent = input.files[0]?.name || '';
      error.hidden = true;
    };
    input.addEventListener('change', showSelected);
    zone.addEventListener('dragover', event => { event.preventDefault(); zone.classList.add('is-drag-over'); });
    zone.addEventListener('dragleave', event => { if (!zone.contains(event.relatedTarget)) zone.classList.remove('is-drag-over'); });
    zone.addEventListener('drop', event => {
      event.preventDefault(); zone.classList.remove('is-drag-over');
      if (blocked()) return;
      const files = event.dataTransfer?.files;
      if (!files?.length) return;
      if (files.length !== 1) { error.textContent = 'Please select exactly one invoice file.'; error.hidden = false; return; }
      const transfer = new DataTransfer(); transfer.items.add(files[0]); input.files = transfer.files;
      showSelected();
    });
    form.querySelector('[data-staff-invoice-remove]').addEventListener('click', () => { input.value = ''; showSelected(); });
    form.addEventListener('submit', async event => {
      if (blocked()) { event.preventDefault(); return; }
      if (input.files.length !== 1) { event.preventDefault(); error.textContent = 'Please select exactly one invoice file.'; error.hidden = false; return; }
      if (csrfReady) {
        csrfReady = false; submitted = true;
        button.disabled = true; button.textContent = 'Uploading…';
        return;
      }
      event.preventDefault();
      if (uploading) return;
      uploading = true; error.hidden = true;
      button.disabled = true; button.textContent = 'Preparing upload…';
      try {
        const response = await fetch(form.dataset.csrfUrl, {cache: 'no-store', credentials: 'same-origin', headers: {Accept: 'application/json'}});
        if (!response.ok || response.redirected) throw Error('Could not prepare your invoice upload. Please try again.');
        const result = await response.json();
        if (!result.ok || typeof result.csrf_token !== 'string' || !result.csrf_token) throw Error('Could not prepare your invoice upload. Please try again.');
        form.querySelector('[name="csrf_token"]').value = result.csrf_token;
        if (blocked() || input.files.length !== 1) throw Error('Please check your invoice and try again.');
        csrfReady = true;
        form.requestSubmit();
        csrfReady = false;
      } catch (err) {
        error.textContent = err.message || 'Could not prepare your invoice upload. Please try again.';
        error.hidden = false;
        button.disabled = blocked(); button.textContent = button.dataset.originalLabel;
      } finally {
        if (!submitted) uploading = false;
      }
    });
    window.addEventListener('pageshow', () => { uploading = false; csrfReady = false; submitted = false; button.disabled = blocked(); button.textContent = button.dataset.originalLabel; });
    button.dataset.originalLabel = button.textContent;
  });
})();
