(() => {
  const dialog = document.querySelector('[data-feedback-admin-dialog]');
  if (!dialog) return;
  const body = dialog.querySelector('[data-feedback-admin-body]'); let opener;
  document.querySelectorAll('[data-feedback-response]').forEach(button => button.addEventListener('click', async () => {
    opener = button; body.textContent = 'Loading response…'; dialog.showModal();
    try {
      const response = await fetch(button.dataset.feedbackResponse, {cache: 'no-store'});
      if (!response.ok || response.redirected) throw new Error('Could not load this response. Reload the page and try again.');
      body.innerHTML = await response.text();
    } catch (error) { body.textContent = error.message; }
  }));
  dialog.querySelector('[data-feedback-admin-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { body.replaceChildren(); opener?.focus(); });
})();
