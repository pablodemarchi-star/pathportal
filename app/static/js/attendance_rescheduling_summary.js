(() => {
  const dialog = document.querySelector('[data-rescheduling-summary]');
  if (!dialog) return;
  const body = dialog.querySelector('[data-rescheduling-summary-body]');
  const status = dialog.querySelector('[data-rescheduling-summary-status]');
  const refreshButton = dialog.querySelector('[data-rescheduling-summary-refresh]');
  const make = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = String(text);
    if (className) node.className = className;
    return node;
  };
  const moduleLabel = value => ({'Listening and speaking':'Listening and Speaking','Reading and writing':'Reading and Writing'}[value] || value);
  let busy = false, opener;
  const downloadPdf = async (group, button, row) => {
    if (button.disabled) return;
    button.disabled = true; button.textContent = 'Preparing PDF…';
    try {
      const response = await fetch(group.pdf_url, {method:'GET', credentials:'same-origin', cache:'no-store', headers:{Accept:'application/pdf'}});
      if (response.redirected) throw new Error('Your session has expired. Sign in again to download.');
      if (!response.ok) {
        const result = await response.json();
        if (response.status === 409) {
          group.pdf_available = false;
          row.append(make('p', result.error, 'pa-rescheduling-download-blocked'));
        }
        throw new Error(result.error || 'The PDF could not be downloaded. Refresh the counts and retry.');
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl; link.download = group.name + '-considerations.pdf';
      document.body.append(link); link.click(); link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (error) {
      status.textContent = error.message || 'The PDF could not be downloaded. Please retry.';
      status.classList.add('is-error');
    } finally {
      button.disabled = !group.pdf_available; button.textContent = 'Download PDF';
    }
  };
  const render = result => {
    body.replaceChildren();
    if (!result.groups.length) {
      body.append(make('p', 'No candidates with Confirmed justifications.', 'pa-rescheduling-summary-empty'));
      return;
    }
    for (const group of result.groups) {
      const section = make('section', undefined, 'pa-rescheduling-destination');
      const heading = make('header', undefined, 'pa-rescheduling-destination-heading');
      const identity = make('div');
      identity.append(make('h3', group.name));
      const date = group.date ? group.date.split('-').reverse().join('/') : group.date_pending ? 'Date to be confirmed' : 'Destination needs review';
      identity.append(make('p', `${date} · ${group.format}`));
      const count = make('div', undefined, 'pa-rescheduling-destination-count');
      count.append(make('strong', group.total), make('span', group.total === 1 ? 'unique candidate' : 'unique candidates'));
      heading.append(identity, count);
      const scroll = make('div', undefined, 'pa-rescheduling-summary-table-wrap');
      scroll.tabIndex = 0;
      scroll.setAttribute('role', 'region');
      scroll.setAttribute('aria-label', `Counts by level and module for ${group.name}`);
      const table = make('table', undefined, 'pa-rescheduling-summary-table');
      const head = make('thead'), header = make('tr');
      for (const text of ['Exam level', ...group.modules.map(moduleLabel), 'Unique candidates']) {
        const cell = make('th', text); cell.scope = 'col'; header.append(cell);
      }
      head.append(header); table.append(head);
      const rows = make('tbody');
      for (const level of group.levels) {
        const row = make('tr');
        const name = make('th', level.level); name.scope = 'row'; row.append(name);
        for (const module of group.modules) row.append(make('td', level.module_counts[module] || 0));
        row.append(make('td', level.total, 'pa-rescheduling-unique'));
        rows.append(row);
      }
      table.append(rows);
      const foot = make('tfoot'), totals = make('tr');
      const title = make('th', 'Destination total'); title.scope = 'row'; totals.append(title);
      for (const module of group.modules) totals.append(make('td', group.module_totals[module] || 0));
      totals.append(make('td', group.total, 'pa-rescheduling-unique'));
      foot.append(totals); table.append(foot); scroll.append(table);
      section.append(heading, scroll); body.append(section);
    }
    const downloads = make('section', undefined, 'pa-rescheduling-downloads');
    downloads.append(make('h3', 'Candidate considerations · PDF downloads'));
    downloads.append(make('p', 'One compact A4 portrait PDF per rescheduling destination, covering all origin sessions.'));
    for (const group of result.groups) {
      const row = make('div', undefined, 'pa-rescheduling-download');
      const identity = make('div');
      identity.append(make('strong', group.name), make('small', group.format));
      const button = make('button', 'Download PDF', 'secondary-button'); button.type = 'button';
      button.disabled = !group.pdf_available;
      button.setAttribute('aria-label', 'Download considerations PDF for ' + group.name + ' · ' + group.format);
      button.addEventListener('click', () => downloadPdf(group, button, row));
      row.append(identity, button);
      if (!group.pdf_available) {
        const reason = group.pending_sinapsis ? 'All candidates must be rescheduled in Sinapsis before downloading the PDF.' : 'Review the rescheduling destination before downloading the PDF.';
        const note = make('p', reason, 'pa-rescheduling-download-blocked');
        button.title = reason; row.append(note);
      }
      downloads.append(row);
    }
    body.append(downloads);
  };
  const load = async () => {
    if (busy) return;
    busy = true; refreshButton.disabled = true;
    dialog.setAttribute('aria-busy', 'true');
    status.textContent = 'Loading consolidated counts…';
    status.classList.remove('is-error');
    try {
      const response = await fetch(dialog.dataset.url, {method:'GET', credentials:'same-origin', cache:'no-store', headers:{Accept:'application/json'}});
      if (response.redirected) throw new Error('Your session has expired. Sign in again to view these counts.');
      if (!response.ok) throw new Error('The consolidated counts could not be loaded. Please retry.');
      const result = await response.json();
      if (!result.ok || !Array.isArray(result.groups)) throw new Error('The consolidated counts could not be loaded. Please retry.');
      render(result);
      status.textContent = `${result.destination_count} rescheduling destination${result.destination_count === 1 ? '' : 's'} · Counts updated just now`;
    } catch (error) {
      status.textContent = error.message || 'The consolidated counts could not be loaded. Please retry.';
      status.classList.add('is-error');
    } finally {
      busy = false; refreshButton.disabled = false; dialog.removeAttribute('aria-busy');
    }
  };
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-rescheduling-summary-open]');
    if (!button || button.disabled) return;
    opener = button;
    if (!dialog.open) dialog.showModal();
    load();
  });
  const close = () => dialog.close();
  dialog.querySelector('[data-rescheduling-summary-close]').addEventListener('click', close);
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) close();
  });
  dialog.addEventListener('close', () => opener?.focus());
  refreshButton.addEventListener('click', load);
  const refresh = () => { if (dialog.open && !document.hidden) load(); };
  window.setInterval(refresh, 30000);
  window.addEventListener('focus', refresh);
})();
