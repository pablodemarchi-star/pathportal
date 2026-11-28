(() => {
  const prompts = [...document.querySelectorAll('[data-shipment-recipient-review]')];
  const refresh = () => {
    for (const dialog of prompts) {
      const section = dialog.closest('.shipments-control-section');
      const visible = section && section.getClientRects().length > 0 && section.closest('.modal')?.classList.contains('is-open');
      if (!visible) {
        dialog.dataset.prompted = '';
        if (dialog.open) dialog.close();
      } else if (!dialog.dataset.prompted && !document.querySelector('dialog[open]')) {
        dialog.dataset.prompted = 'true';
        dialog.showModal();
      }
    }
  };
  document.addEventListener('click', event => {
    const opener = event.target.closest('[data-shipment-review-open]');
    if (opener) {
      const dialog = document.getElementById(opener.dataset.shipmentReviewOpen);
      if (dialog && !dialog.open) { dialog.dataset.prompted = 'true'; dialog.showModal(); }
    }
    const closer = event.target.closest('[data-shipment-review-close]');
    if (closer) closer.closest('dialog').close();
  });
  for (const dialog of prompts) {
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
    });
    dialog.addEventListener('submit', () => {
      // Keep the clicked button's name/value available to the browser submission.
      dialog.setAttribute('aria-busy', 'true');
    });
  }
  if (prompts.length) {
    new MutationObserver(refresh).observe(document.body, {subtree:true, attributes:true, attributeFilter:['class', 'hidden']});
    refresh();
  }
})();
