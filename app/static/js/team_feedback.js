(() => {
  'use strict';
  const root = document.querySelector('[data-team-feedback]');
  if (!root) return;
  const config = JSON.parse(document.getElementById('tf-config').textContent);
  const form = root.querySelector('[data-feedback-form]');
  const errorBox = root.querySelector('[data-tf-error]');
  const locked = config.own.submitted;
  const fields = config.sections.flatMap(section => section.fields.flatMap(field => field.note ? [field, field.note] : [field]));
  const sections = [...config.sections.map(section => section.key), 'summary'];
  let revision = config.own.revision;
  let position = 0;
  let timer;
  let queue = Promise.resolve(true);
  let conflicted = false;
  let exiting = false;
  let submitting = false;
  let lastSaved = '';
  const node = (tag, text, className) => {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  };
  const showError = message => {
    errorBox.textContent = message;
    errorBox.hidden = false;
    errorBox.scrollIntoView({behavior: 'smooth', block: 'center'});
  };
  const saveStatus = message => {
    const target = root.querySelector('[data-save-state]');
    if (target) target.textContent = message;
  };
  const confirmation = (title, text) => new Promise(resolve => {
    const dialog = root.querySelector('[data-confirm-dialog]');
    if (dialog.open) { resolve(false); return; }
    dialog.querySelector('[data-confirm-title]').textContent = title;
    dialog.querySelector('[data-confirm-text]').textContent = text;
    const finish = result => {
      dialog.close();
      dialog.querySelector('[data-confirm-yes]').onclick = null;
      dialog.querySelector('[data-confirm-no]').onclick = null;
      dialog.oncancel = null;
      resolve(result);
    };
    dialog.querySelector('[data-confirm-yes]').onclick = () => finish(true);
    dialog.querySelector('[data-confirm-no]').onclick = () => finish(false);
    dialog.oncancel = event => { event.preventDefault(); finish(false); };
    dialog.showModal();
  });
  const collect = () => {
    if (locked) return config.own.answers;
    const answers = {};
    fields.forEach(field => {
      if (field.kind === 'rows') {
        const container = root.querySelector(`[data-rows="${field.key}"]`);
        answers[field.key] = [...container.querySelectorAll('[data-row]')].map(row => Object.fromEntries(
          [...row.querySelectorAll('[data-column]')].map(input => [input.dataset.column, input.value.trim()])
        )).filter(row => Object.values(row).some(Boolean));
      } else {
        answers[field.key] = root.querySelector(`[data-answer="${field.key}"]`).value.trim();
      }
    });
    return answers;
  };
  const sectionProgress = (section, answers) => {
    const required = section.fields.filter(field => field.required);
    const complete = required.every(field => {
      const value = answers[field.key];
      return field.kind === 'rows' ? value && value.length > 0 && value.every(row => field.columns.every(column => row[column.key])) : Boolean(value);
    });
    return {required: required.length > 0, complete};
  };
  const updateProgress = () => {
    if (!form) return;
    const answers = collect();
    let required = 0;
    let completed = 0;
    config.sections.forEach(section => {
      const state = sectionProgress(section, answers);
      const hasContent = section.fields.some(field => field.kind === 'rows' ? answers[field.key]?.length : answers[field.key]);
      if (state.required) { required++; if (state.complete) completed++; }
      const button = root.querySelector(`[data-section-nav="${section.key}"]`);
      const label = button.querySelector('[data-section-status]');
      label.textContent = !state.required ? hasContent ? 'Completada · Opcional' : 'Opcional' : state.complete ? 'Completada' : 'Pendiente';
      button.classList.toggle('is-complete', state.complete && (state.required || hasContent));
      button.querySelector('.tf-step-check').textContent = state.complete && (state.required || hasContent) ? '✓' : '';
    });
    root.querySelector('[data-progress-label]').textContent = `${completed} de ${required} secciones obligatorias listas`;
    root.querySelector('[data-progress-bar]').value = required ? completed / required * 100 : 100;
    fields.filter(field => field.kind === 'rating').forEach(field => {
      const help = root.querySelector(`[data-scale-help="${field.key}"]`);
      if (help) help.textContent = config.scale.find(item => item.value === answers[field.key])?.description || '';
    });
  };
  const rowControls = field => {
    const container = root.querySelector(`[data-rows="${field.key}"]`);
    if (!container) return;
    const rows = [...container.querySelectorAll('[data-row]')];
    rows.forEach((row, index) => {
      row.querySelector('legend').textContent = `${field.key === 'goals' ? 'Logro' : 'Prioridad'} ${index + 1}`;
      const remove = row.querySelector('[data-remove-row]');
      remove.hidden = rows.length <= (field.min_rows || 0);
    });
    root.querySelector(`[data-add-row="${field.key}"]`).disabled = rows.length >= field.max_rows;
  };
  const addRow = (field, values = {}) => {
    const container = root.querySelector(`[data-rows="${field.key}"]`);
    const row = node('fieldset', undefined, 'tf-row-editor');
    row.dataset.row = '';
    row.append(node('legend'));
    field.columns.forEach(column => {
      const label = node('label', column.label + (field.required ? ' *' : ''));
      const input = node('textarea');
      input.rows = 3;
      input.maxLength = 8000;
      input.value = values[column.key] || '';
      input.dataset.column = column.key;
      input.placeholder = 'Escribí tu respuesta…';
      label.append(input);
      row.append(label);
    });
    const remove = node('button', 'Remove row', 'tf-button tf-quiet');
    remove.type = 'button';
    remove.dataset.removeRow = field.key;
    row.append(remove);
    container.append(row);
    rowControls(field);
    return row;
  };
  const renderValue = (container, field, answers) => {
    const value = answers[field.key];
    if (field.kind === 'rating') {
      const option = config.scale.find(item => item.value === value);
      container.append(node('span', option?.label || 'Sin completar', `tf-rating tf-rating-${value || 'empty'}`));
    } else if (field.kind === 'rows') {
      (value || []).forEach(row => {
        const block = node('div', undefined, 'tf-answer-row');
        field.columns.forEach(column => {
          const p = node('p');
          p.append(node('strong', column.label), node('span', row[column.key] || 'Sin completar'));
          block.append(p);
        });
        container.append(block);
      });
      if (!value?.length) container.append(node('p', 'Sin comentarios.', 'tf-muted'));
    } else container.append(node('p', value || 'Sin comentarios.'));
  };
  const renderSummary = () => {
    const container = root.querySelector('[data-feedback-summary]');
    if (!container) return;
    container.replaceChildren();
    const answers = collect();
    config.sections.forEach(section => {
      const block = node('section', undefined, 'tf-summary-section');
      const title = node('button', section.title + ' ↗');
      title.type = 'button';
      title.dataset.sectionNav = section.key;
      block.append(title);
      const state = sectionProgress(section, answers);
      block.append(node('small', state.required ? state.complete ? 'Completada' : 'Faltan respuestas obligatorias' : 'Sección opcional'));
      section.fields.forEach(field => {
        block.append(node('h4', field.label));
        renderValue(block, field, answers);
        if (field.note) {
          block.append(node('h4', field.note.label));
          renderValue(block, field.note, answers);
        }
      });
      container.append(block);
    });
  };
  const showSection = (key, focus = true) => {
    position = sections.indexOf(key);
    if (position < 0) return;
    root.querySelectorAll('[data-section]').forEach(section => { section.hidden = section.dataset.section !== key; });
    root.querySelectorAll('[data-section-nav]').forEach(button => {
      if (button.dataset.sectionNav === key) button.setAttribute('aria-current', 'step');
      else button.removeAttribute('aria-current');
    });
    root.querySelector('[data-previous]').disabled = position === 0;
    root.querySelector('[data-next]').hidden = position === sections.length - 1;
    const submit = root.querySelector('[data-submit]');
    if (submit) submit.hidden = key !== 'summary';
    root.querySelector('[data-section-position]').textContent = `${position + 1} / ${sections.length}`;
    if (key === 'summary') renderSummary();
    if (focus) {
      const heading = root.querySelector(`[data-section="${key}"] h2`);
      heading.focus({preventScroll: true});
      heading.scrollIntoView({behavior: 'smooth', block: 'start'});
    }
  };
  const requestAction = async payload => {
    const response = await fetch(config.save_url, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({...payload, csrf: config.csrf})});
    if (response.redirected || !(response.headers.get('Content-Type') || '').includes('application/json')) throw new Error('La sesión expiró. Volvé a iniciar sesión antes de guardar.');
    const result = await response.json();
    if (!response.ok) {
      if (result.conflict || response.status === 409) conflicted = true;
      throw new Error(result.error || 'No se pudo guardar. Tus cambios siguen en pantalla.');
    }
    return result;
  };
  const scheduleSave = () => {
    clearTimeout(timer);
    if (locked || conflicted || exiting || submitting) return;
    saveStatus('Cambios pendientes de guardar…');
    timer = setTimeout(() => save(), 900);
  };
  const save = (action = 'save') => {
    clearTimeout(timer);
    queue = queue.then(async () => {
      if (conflicted || exiting) return false;
      const answers = collect();
      const serialized = JSON.stringify(answers);
      if (action === 'save' && serialized === lastSaved) return true;
      saveStatus('Guardando…');
      try {
        const result = await requestAction({action, revision, answers});
        revision = result.revision;
        lastSaved = serialized;
        saveStatus('✓ Guardado');
        errorBox.hidden = true;
        if (JSON.stringify(collect()) !== lastSaved && action !== 'submit') scheduleSave();
        return true;
      } catch (error) {
        saveStatus(conflicted ? 'Hay otra versión. Conservá tus cambios antes de recargar.' : 'No se guardó. Intentá nuevamente.');
        showError(error.message);
        return false;
      }
    });
    return queue;
  };
  const leave = () => { exiting = true; clearTimeout(timer); window.location.assign(config.exit_url); };
  if (form) {
    if (!locked) fields.filter(field => field.kind === 'rows').forEach(field => {
      const values = config.own.answers[field.key] || [];
      if (!values.length && field.min_rows) addRow(field);
      else values.forEach(row => addRow(field, row));
      rowControls(field);
    });
    lastSaved = JSON.stringify(collect());
    updateProgress();
    showSection(locked ? 'summary' : sections[0], false);
    form.addEventListener('input', event => {
      if (locked) return;
      const input = event.target;
      if (input.matches('[data-date-mask]')) {
        const digitPosition = input.value.slice(0, input.selectionStart).replace(/\D/g, '').length;
        const digits = input.value.replace(/\D/g, '').slice(0, 8);
        input.value = digits.slice(0, 2) + (digits.length > 2 ? '/' + digits.slice(2, 4) : '') + (digits.length > 4 ? '/' + digits.slice(4) : '');
        const caret = digitPosition + (digitPosition > 2 ? 1 : 0) + (digitPosition > 4 ? 1 : 0);
        input.setSelectionRange(caret, caret);
      }
      input.closest('.tf-field')?.classList.remove('has-error');
      updateProgress();
      scheduleSave();
    });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (locked || submitting || conflicted) return;
      if (sections[position] !== 'summary') { showSection('summary'); return; }
      const answers = collect();
      const missing = config.sections.filter(section => { const state = sectionProgress(section, answers); return state.required && !state.complete; });
      const invalidDate = fields.find(field => field.kind === 'date' && answers[field.key] && !/^\d{2}\/\d{2}\/\d{4}$/.test(answers[field.key]));
      if (missing.length) {
        showError('Faltan secciones obligatorias: ' + missing.map(section => section.title).join(', ') + '.');
        showSection(missing[0].key);
        return;
      }
      if (invalidDate) { showError('Revisá la fecha de ' + invalidDate.label + ': usá dd/mm/yyyy.'); return; }
      if (!await confirmation('¿Enviar tu parte?', 'Tus respuestas quedarán en modo lectura. Cuando ambas partes estén enviadas, MANAGEMENT podrá ver el feedback completo.')) return;
      submitting = true;
      form.querySelectorAll('input,textarea,select,button').forEach(input => { input.disabled = true; });
      const success = await save('submit');
      if (success) { exiting = true; window.location.reload(); }
      else {
        submitting = false;
        form.querySelectorAll('input,textarea,select,button').forEach(input => { input.disabled = false; });
        fields.filter(field => field.kind === 'rows').forEach(rowControls);
        showSection('summary', false);
      }
    });
    root.querySelector('[data-save-later]')?.addEventListener('click', async event => {
      event.target.disabled = true;
      if (await save()) leave();
      else event.target.disabled = false;
    });
    root.querySelector('[data-cancel]')?.addEventListener('click', async () => {
      clearTimeout(timer);
      await queue;
      clearTimeout(timer);
      if (JSON.stringify(collect()) !== lastSaved && !await confirmation('¿Cerrar el formulario?', 'Los últimos cambios todavía no se guardaron y se descartarán. Los borradores ya guardados se conservan.')) { scheduleSave(); return; }
      leave();
    });
    window.addEventListener('beforeunload', event => {
      if (!locked && !exiting && JSON.stringify(collect()) !== lastSaved) { event.preventDefault(); event.returnValue = ''; }
    });
  }
  root.querySelector('[data-feedback-year]')?.addEventListener('change', event => {
    window.location.assign(event.target.value);
  });
  root.addEventListener('click', async event => {
    const nav = event.target.closest('[data-section-nav]');
    if (nav) { showSection(nav.dataset.sectionNav); return; }
    if (event.target.closest('[data-next]')) { showSection(sections[position + 1]); return; }
    if (event.target.closest('[data-previous]')) { showSection(sections[position - 1]); return; }
    const add = event.target.closest('[data-add-row]');
    if (add) {
      const field = fields.find(item => item.key === add.dataset.addRow);
      const container = root.querySelector(`[data-rows="${field.key}"]`);
      if (container.children.length >= field.max_rows) return;
      addRow(field).querySelector('textarea').focus();
      updateProgress(); scheduleSave(); return;
    }
    const remove = event.target.closest('[data-remove-row]');
    if (remove) {
      const row = remove.closest('[data-row]');
      if ([...row.querySelectorAll('textarea')].some(input => input.value.trim()) && !await confirmation('¿Eliminar esta fila?', 'Se quitarán los datos de esta fila del borrador. Los registros anteriores se conservan en el historial.')) return;
      const field = fields.find(item => item.key === remove.dataset.removeRow);
      row.remove(); rowControls(field); updateProgress(); scheduleSave(); return;
    }
    const button = event.target.closest('[data-tf-action]');
    if (!button) return;
    const action = button.dataset.tfAction;
    const messages = {
      reopen: ['¿Reabrir para ADMIN?', 'Se conservan todas las respuestas y el historial. ADMIN podrá editar su parte y deberá enviarla nuevamente. El feedback completo volverá a estar disponible cuando ambas partes estén enviadas.'],
      edit: ['¿Editar la evaluación de MANAGEMENT?', 'Tus respuestas se conservan como borrador. Deberás enviarlas nuevamente para habilitar la comparación.'],
      acknowledge: ['¿Marcar los cambios como revisados?', 'Se registrará que MANAGEMENT revisó las respuestas actualizadas de ADMIN.']
    };
    if (!await confirmation(...messages[action])) return;
    button.disabled = true;
    if (form && !locked && !await save()) { button.disabled = false; return; }
    try {
      await requestAction({action, revision: Number(button.dataset.revision)});
      exiting = true;
      window.location.reload();
    } catch (error) { showError(error.message); button.disabled = false; }
  });
})();
