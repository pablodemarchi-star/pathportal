(() => {
  'use strict';
  const root = document.querySelector('[data-overview]');
  if (!root) return;
  let data = JSON.parse(document.getElementById('overview-data').textContent);
  let language = document.documentElement.lang === 'es' ? 'es' : 'en';
  let phase, stale = false, requestId = 0, controller, animationId;
  let syncTime = performance.now(), serverTime = Date.parse(data.server_now);
  const $ = selector => root.querySelector(selector);
  const all = selector => root.querySelectorAll(selector);
  const copy = {
    en: {
      quality: 'Quality control', view: 'Onsite session overview', year: 'Year', fullscreen: 'Full screen', exitFullscreen: 'Exit full screen',
      lightTheme: 'Light theme', darkTheme: 'Dark theme',
      edition: 'THE ONSITE EXPERIENCE', artCaption: 'Great things happen when we connect.',
      startTitle: 'The journey begins in', endTitle: 'The season finishes in',
      days: 'Days', hours: 'Hours', minutes: 'Minutes', seconds: 'Seconds',
      cities: 'Cities visited', citiesNote: 'Distinct session cities × 3', sessions: 'Number of exam sessions', sessionsNote: 'Onsite sessions × 3',
      growth: 'Annual growth', growthNote: 'Together, we keep growing.', preparing: 'The anticipation', inProgress: 'The experience', completed: 'The impact', argentina: 'ARGENTINA · GMT−3',
      satisfaction: 'Satisfaction', satisfactionNote: 'Based on {count} feedback responses', noFeedback: 'No feedback submitted yet',
      upcoming: ['Every journey.', 'A new possibility.', 'A season of connections, shared experiences and new opportunities.', 'The countdown is on'],
      live: ['We are here.', 'Creating opportunities.', 'Connecting cities and people, one exam session at a time.', 'Onsite season in progress'],
      complete: ['What a journey.', 'Look at our impact.', 'A season to remember. Thank you to everyone who made it possible.', 'Onsite season completed'],
      awaiting: ['The next chapter.', 'Coming together.', 'The journey takes shape as our staff schedules are confirmed.', 'Awaiting staff schedules'],
      empty: ['New journeys.', 'On the horizon.', 'The next experience starts with a new Onsite session.', 'No Onsite sessions this year'],
      active: 'LIVE COUNTDOWN', waiting: 'Starts after launch', finished: 'We have started!', pending: 'Schedule pending', ended: 'Season completed',
      startPending: 'First session · staff start times pending', endPending: 'Last session · staff end times pending',
      noSession: 'No Onsite sessions scheduled', first: 'First session', last: 'Last session',
      scheduleNotice: 'Complete staff schedules for the first and last Onsite dates to confirm both countdowns.',
      citiesNotice: 'Some sessions have no city yet; the city total includes only configured locations.',
      staleNotice: 'Live data could not be refreshed. Reconnecting…',
      fullscreenError: 'Full screen is unavailable. Use your browser’s full screen option.',
      pageTitle: 'Onsite session overview · Path Examinations',
    },
    es: {
      quality: 'Control de calidad', view: 'Panorama de sesiones presenciales', year: 'Año', fullscreen: 'Pantalla completa', exitFullscreen: 'Salir de pantalla completa',
      lightTheme: 'Tema claro', darkTheme: 'Tema oscuro',
      edition: 'LA EXPERIENCIA PRESENCIAL', artCaption: 'Conectarnos nos lleva más lejos.',
      startTitle: 'La experiencia comienza en', endTitle: 'La temporada termina en',
      days: 'Días', hours: 'Horas', minutes: 'Minutos', seconds: 'Segundos',
      cities: 'Ciudades visitadas', citiesNote: 'Ciudades distintas de las sesiones × 3', sessions: 'Sesiones de examen', sessionsNote: 'Sesiones presenciales × 3',
      growth: 'Crecimiento anual', growthNote: 'Juntos, seguimos creciendo.', preparing: 'La expectativa', inProgress: 'La experiencia', completed: 'El impacto', argentina: 'ARGENTINA · GMT−3',
      satisfaction: 'Satisfacción', satisfactionNote: 'Basado en {count} evaluaciones', noFeedback: 'Sin evaluaciones todavía',
      upcoming: ['Cada viaje.', 'Una nueva posibilidad.', 'Una temporada de encuentros, experiencias y nuevas oportunidades.', 'Comienza la cuenta regresiva'],
      live: ['Ya estamos aquí.', 'Creando oportunidades.', 'Conectando ciudades y personas, una sesión de examen a la vez.', 'Temporada presencial en marcha'],
      complete: ['Un gran recorrido.', 'Un impacto que crece.', 'Una temporada para recordar. Gracias a quienes la hicieron posible.', 'Temporada presencial finalizada'],
      awaiting: ['Un nuevo capítulo.', 'Ya toma forma.', 'La experiencia toma forma a medida que se confirman los horarios del equipo.', 'Esperando los horarios del equipo'],
      empty: ['Nuevos viajes.', 'En el horizonte.', 'La próxima experiencia comienza con una nueva sesión presencial.', 'No hay sesiones presenciales este año'],
      active: 'CUENTA REGRESIVA', waiting: 'Se activa al comenzar', finished: '¡Ya comenzamos!', pending: 'Horario pendiente', ended: 'Temporada finalizada',
      startPending: 'Primera sesión · faltan horarios de inicio', endPending: 'Última sesión · faltan horarios de cierre',
      noSession: 'No hay sesiones presenciales programadas', first: 'Primera sesión', last: 'Última sesión',
      scheduleNotice: 'Completá los horarios del equipo de la primera y última fecha presencial para confirmar ambas cuentas regresivas.',
      citiesNotice: 'Hay sesiones sin ciudad; el total de ciudades incluye solo las ubicaciones configuradas.',
      staleNotice: 'No se pudieron actualizar los datos. Reconectando…',
      fullscreenError: 'Pantalla completa no disponible. Usá la opción de pantalla completa del navegador.',
      pageTitle: 'Panorama de sesiones presenciales · Path Examinations',
    },
  };
  const t = key => copy[language][key];
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const now = () => serverTime + performance.now() - syncTime;

  // Kept pure so exact second boundaries and both stage transitions are testable.
  function stateAt(snapshot, timestamp) {
    if (!snapshot.session_count) return 'empty';
    if (!snapshot.start_at) return 'awaiting';
    if (timestamp < Date.parse(snapshot.start_at)) return 'upcoming';
    if (!snapshot.end_at || timestamp < Date.parse(snapshot.end_at)) return 'live';
    return 'complete';
  }
  function remaining(target, timestamp) {
    let seconds = Math.max(0, Math.ceil((target - timestamp) / 1000));
    const days = Math.floor(seconds / 86400); seconds %= 86400;
    const hours = Math.floor(seconds / 3600); seconds %= 3600;
    return [days, hours, Math.floor(seconds / 60), seconds % 60];
  }
  function digits(kind, values) {
    const elements = $(`[data-timer="${kind}"]`).querySelectorAll('[data-unit]');
    elements.forEach((node, i) => {
      const value = values ? String(values[i]).padStart(2, '0') : '—';
      if (node.textContent === value) return;
      node.textContent = value;
      node.classList.remove('tick');
      if (values && !reducedMotion.matches) {
        void node.offsetWidth;
        node.classList.add('tick');
      }
    });
  }
  function dateLabel(kind) {
    const value = data[`${kind}_at`];
    if (!data.session_count) return t('noSession');
    if (!value) return t(`${kind}Pending`);
    const formatted = new Intl.DateTimeFormat(language === 'es' ? 'es-AR' : 'en-GB', {
      day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
      hour12: false, timeZone: 'America/Argentina/Buenos_Aires',
    }).format(new Date(value));
    return `${t(kind === 'start' ? 'first' : 'last')} · ${formatted}`;
  }
  function notice() {
    $('[data-notice]').textContent = stale ? t('staleNotice') :
      data.session_count && (!data.start_at || !data.end_at) ? t('scheduleNotice') :
      data.missing_cities ? t('citiesNotice') : '';
  }
  function resultText(key, value) {
    if (value == null) return '—';
    const locale = language === 'es' ? 'es-AR' : 'en-GB';
    return key === 'satisfaction' ? value.toLocaleString(locale, {minimumFractionDigits:1, maximumFractionDigits:1}) :
      Math.round(value).toLocaleString(locale);
  }
  function animateResults() {
    cancelAnimationFrame(animationId);
    const started = performance.now();
    function frame(timestamp) {
      const fraction = reducedMotion.matches ? 1 : Math.min(1, (timestamp - started) / 1400);
      const eased = 1 - Math.pow(1 - fraction, 3);
      all('[data-result]').forEach(node => {
        const key = node.dataset.result;
        node.textContent = resultText(key, data[key] == null ? null : data[key] * eased);
      });
      if (fraction < 1) animationId = requestAnimationFrame(frame);
    }
    animationId = requestAnimationFrame(frame);
  }
  function renderPhase(next, force = false) {
    if (next === phase && !force) return;
    const changed = next !== phase;
    phase = next;
    root.dataset.phase = phase;
    const words = t(phase);
    $('[data-headline-one]').textContent = words[0];
    $('[data-headline-two]').textContent = words[1];
    $('[data-description]').textContent = words[2];
    $('[data-status]').textContent = words[3];
    $('[data-countdowns]').hidden = phase === 'complete';
    $('[data-results]').hidden = phase !== 'complete';
    if (phase === 'complete') {
      if (changed) animateResults();
      else all('[data-result]').forEach(node => {
        node.textContent = resultText(node.dataset.result, data[node.dataset.result]);
      });
      if (changed && !reducedMotion.matches) {
        $('.celebration').classList.remove('play');
        void root.offsetWidth;
        $('.celebration').classList.add('play');
      }
    } else {
      cancelAnimationFrame(animationId);
      $('.celebration').classList.remove('play');
    }
    $('[data-satisfaction-note]').textContent = data.submitted_feedback_count ?
      t('satisfactionNote').replace('{count}', resultText('feedback_count', data.feedback_count)) : t('noFeedback');
    for (const kind of ['start', 'end']) {
      const active = kind === 'start' ? phase === 'upcoming' : phase === 'live' && !!data.end_at;
      $(`[data-card="${kind}"]`).classList.toggle('is-active', active);
      let label = active ? 'active' : 'pending';
      if (kind === 'start' && ['live', 'complete'].includes(phase)) label = 'finished';
      if (kind === 'end' && phase === 'upcoming' && data.end_at) label = 'waiting';
      if (phase === 'complete') label = 'ended';
      $(`[data-card-state="${kind}"]`).textContent = t(label);
      $(`[data-date="${kind}"]`).textContent = dateLabel(kind);
    }
    all('[data-step]').forEach(node => {
      const reached = node.dataset.step === 'start' ? !['empty', 'awaiting'].includes(phase) :
        node.dataset.step === 'live' ? ['live', 'complete'].includes(phase) : phase === 'complete';
      node.classList.toggle('reached', reached);
    });
    notice();
  }
  function tick() {
    const timestamp = now();
    renderPhase(stateAt(data, timestamp));
    if (phase !== 'complete') {
      digits('start', data.start_at ? remaining(Date.parse(data.start_at), timestamp) : null);
      digits('end', phase === 'live' && data.end_at ? remaining(Date.parse(data.end_at), timestamp) : null);
    }
    let progress = phase === 'complete' ? 100 : 0;
    if (phase === 'live') {
      progress = 50;
      if (data.end_at) progress += 50 * Math.min(1, Math.max(0, (timestamp - Date.parse(data.start_at)) / (Date.parse(data.end_at) - Date.parse(data.start_at))));
    }
    $('[data-progress]').style.width = `${progress}%`;
    $('[data-local-clock]').textContent = new Intl.DateTimeFormat('en-GB', {
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
      timeZone: 'America/Argentina/Buenos_Aires',
    }).format(new Date(timestamp));
  }
  function fullscreenLabel() {
    $('[data-fullscreen] span').textContent = t(document.fullscreenElement ? 'exitFullscreen' : 'fullscreen');
  }
  function themeLabel() {
    const dark = document.documentElement.dataset.theme === 'dark';
    const button = $('[data-theme-toggle]');
    const label = t(dark ? 'lightTheme' : 'darkTheme');
    button.setAttribute('aria-checked', String(dark));
    button.setAttribute('aria-label', t('darkTheme'));
    button.title = label;
  }
  function translate() {
    document.documentElement.lang = language;
    document.title = t('pageTitle');
    all('[data-i18n]').forEach(node => { node.textContent = t(node.dataset.i18n); });
    all('[data-language]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.language === language)));
    $('[name="lang"]').value = language;
    $('[data-countdowns]').setAttribute('aria-label', language === 'es' ? 'Cuentas regresivas' : 'Countdowns');
    $('[data-results]').setAttribute('aria-label', language === 'es' ? 'Resultados de la temporada' : 'Season results');
    $('[data-back]').textContent = `↖ ${t('quality')}`;
    $('.brand').setAttribute('aria-label', t('quality'));
    fullscreenLabel();
    themeLabel();
    renderPhase(stateAt(data, now()), true);
    tick();
  }
  function updateUrl() {
    const url = new URL(location.href);
    url.searchParams.set('lang', language);
    url.searchParams.set('session_year', data.year);
    history.replaceState(null, '', url);
    const back = new URL($('[data-back]').href);
    back.searchParams.set('session_year', data.year);
    $('[data-back]').href = back;
    $('.brand').href = back;
  }
  async function refresh(year = data.year) {
    const id = ++requestId;
    controller?.abort();
    controller = new AbortController();
    const activeController = controller;
    const timeout = setTimeout(() => activeController.abort(), 15000);
    try {
      const url = new URL(location.href);
      url.searchParams.set('session_year', year);
      url.searchParams.set('overview_data', '1');
      const response = await fetch(url, {signal: controller.signal, cache: 'no-store', headers: {'Accept': 'application/json'}});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('Unavailable');
      const updated = await response.json();
      if (id !== requestId) return;
      data = updated;
      serverTime = Date.parse(data.server_now);
      syncTime = performance.now();
      stale = false;
      $('[data-year]').value = data.year;
      $('[data-edition-year]').textContent = data.year;
      updateUrl();
      renderPhase(stateAt(data, now()), true);
      tick();
    } catch (error) {
      if (id !== requestId) return;
      stale = true;
      $('[data-year]').value = data.year;
      notice();
    } finally { clearTimeout(timeout); }
  }
  all('[data-language]').forEach(button => button.addEventListener('click', () => {
    language = button.dataset.language;
    translate();
    updateUrl();
  }));
  $('[data-year]').addEventListener('change', event => refresh(event.target.value));
  $('[data-theme-toggle]').addEventListener('click', () => {
    const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('onsite-overview-theme', theme); } catch (_) { /* Session-only preference. */ }
    themeLabel();
  });
  $('.year-form').addEventListener('submit', event => { event.preventDefault(); refresh($('[data-year]').value); });
  $('[data-fullscreen]').addEventListener('click', async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await root.requestFullscreen();
    } catch (error) { $('[data-notice]').textContent = t('fullscreenError'); }
  });
  document.addEventListener('fullscreenchange', fullscreenLabel);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { tick(); refresh(); } });
  translate();
  setInterval(tick, 250);
  // Refresh in place so a long-running TV presentation stays in full screen.
  setInterval(() => { if (!document.hidden) refresh($('[data-year]').value); }, 60000);
})();
