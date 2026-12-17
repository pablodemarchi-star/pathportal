// Apply the saved palette before styles load, including when storage is blocked.
(() => {
  let theme = 'light';
  try {
    if (localStorage.getItem('onsite-overview-theme') === 'dark') theme = 'dark';
  } catch (_) { /* The default light palette works without storage. */ }
  document.documentElement.dataset.theme = theme;
})();
