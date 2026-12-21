const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const source = fs.readFileSync('app/static/js/post_attendance.js', 'utf8');
const current = {
  can_edit: true, documentation_enabled: false, documentation_accessible: true, review_allowed: false,
  candidates: [], currencies: ['ARS'], reschedule_options: [], documentation_url: '',
  steps: {documentation: {status: 'in_progress'}}, window: {state: 'open', expires_at: '2000-01-01T00:00:00Z'}
};
const context = {current, esc: x => String(x ?? ''), option: () => '', moduleLabel: x => x,
  stepHeading: () => '', candidateRows: () => '', finalReviewControl: () => '',
  body: {querySelector: () => ({classList: {toggle() {}}})}, editor: {open: false}, syncWorkflow() {}, syncCandidates() {}};
vm.runInNewContext(source.slice(source.indexOf(' const isReviewed='), source.indexOf(' function candidateRows()'))
  + source.slice(source.indexOf(' function absenceWindowHeading()'), source.indexOf(' function render()'))
  + source.slice(source.indexOf(' function tick()'), source.indexOf('\n window.setInterval(tick'))
  + '\nglobalThis.api = {reviewActions, candidateModules, documentation, absenceWindowHeading, tick};', context);
const reported = {id: 1, review_status: 'Pending', edit_allowed: true, review_allowed: true,
  can_confirm: false, can_decline: true, component_reason: 'Supervisor evidence', exam: 'B2 Competency',
  allowed_modules: ['Listening'], modules: ['Listening'], fields_complete: true, confirmation_complete: false};
const institutional = {...reported, id: 2, edit_allowed: false, review_allowed: false,
  can_decline: false, component_reason: '', fields_complete: true, confirmation_complete: true};
assert.match(context.api.reviewActions(reported), /data-review-confirm="1" disabled/);
assert.doesNotMatch(context.api.reviewActions(reported), /data-review-decline="1" disabled/);
assert.match(context.api.reviewActions(institutional), /data-review-decline="2" disabled/);
assert.match(context.api.candidateModules(reported), /aria-disabled="false"/);
assert.match(context.api.candidateModules(institutional), /aria-disabled="true"/);
assert.match(context.api.documentation(), /<fieldset data-documentation-fields>/);
assert.match(context.api.documentation(), /data-add-candidate disabled/);
assert.match(context.api.documentation(), /data-group-message disabled/);
current.documentation_accessible = false;
assert.match(context.api.documentation(), /<fieldset data-documentation-fields disabled>/);
current.candidates = [{delete_allowed:true}];
assert.match(context.api.documentation(), /<fieldset data-documentation-fields>/, 'Deletion remains available without unlocking document editing or institutional review');
assert.match(context.api.documentation(), /data-add-candidate disabled/);
assert.match(context.api.documentation(), /data-group-message disabled/);
current.can_edit=false;assert.match(context.api.documentation(), /<fieldset data-documentation-fields disabled>/);
current.can_edit=true;

current.format = 'Online'; current.candidates = [reported, institutional];
context.api.tick();
assert.equal(current.review_allowed, false, 'Deadline alone must not bypass institution workflow gates');
assert.equal(institutional.review_allowed, false);
assert.equal(institutional.can_decline, false);
assert.equal(reported.review_allowed, true);
assert.equal(reported.can_decline, true);
assert.equal(reported.can_confirm, false, 'Confirmation requires rescheduling and credit where applicable');
const confirmButton = {}, declineButton = {};
const field = {dataset: {field: 'name'}, value: 'Saved candidate'};
const row = {querySelectorAll: () => [field], querySelector: selector => selector.includes('confirm') ? confirmButton : declineButton};
const draftContext = {current: {candidates: [{id: 1, name: 'Saved candidate', can_confirm: true, can_decline: true}]},
  pending: 0, body: {querySelector: () => row}};
vm.runInNewContext(source.slice(source.indexOf(' const candidateDraftPending='), source.indexOf(' function syncCandidates()'))
  + '\nglobalThis.sync = syncReviewActions;', draftContext);
draftContext.sync(); assert.equal(confirmButton.disabled, false);
field.value = ''; draftContext.sync();
assert.equal(confirmButton.disabled, true); assert.equal(declineButton.disabled, true, 'An empty unsaved field cannot use an older complete snapshot');
field.value = 'Saved candidate'; draftContext.pending = 1; draftContext.sync();
assert.equal(confirmButton.disabled, true, 'Wait until the candidate autosave completes');
draftContext.pending = 0; draftContext.sync(); assert.equal(confirmButton.disabled, false);
let heading = 'Verify the absence records first.';
const incidentState = {notification_institution_ids: ['1'], format: 'Online', pending_supervisor_reviews: 1, notifications_enabled: false, can_edit: true,
  steps: {notifications: {status: 'locked'}}, institutions: [{id: '1', name: 'School', main: false,
    modules: {Speaking: true}, sent: {}, notification_actions: [{label: 'Copy absence notification', language: 'en', disabled_reason: 'Review incidents first'}]}]};
const incidentContext = {current: incidentState, esc: x => String(x ?? ''), stepHeading: () => `<header><p>${heading}</p></header>`};
vm.runInNewContext(source.slice(source.indexOf(' const onlineIncidentWarning='), source.indexOf(' const isReviewed='))
  + '\nglobalThis.render = notifications;', incidentContext);
let html = incidentContext.render();
assert.ok(html.indexOf(heading) < html.indexOf('data-online-incidents-warning'));
assert.ok(html.indexOf('data-online-incidents-warning') < html.indexOf('<fieldset data-notification-fields disabled>'),
  'The yellow warning must remain outside the dimmed, disabled controls');
for (const text of ['Important – Online examination incidents', '<strong>Absent in Sinapsis</strong>',
  '<strong>Before notifying institutions of candidate absences, these cases must be reviewed individually in the Absence documentation review section</strong>',
  '<strong>notified directly of the outcome</strong>', 'without requiring them to submit any additional absence justification or supporting documentation.']) assert.ok(html.includes(text));
heading = 'Review all online examination incidents before notifying institutions of absences.';
assert.ok(incidentContext.render().includes('data-online-incidents-warning'), 'Verification cannot hide unresolved incidents');
incidentState.pending_supervisor_reviews = 0; incidentState.notifications_enabled = true;
html = incidentContext.render();
assert.ok(!html.includes('data-online-incidents-warning')); assert.ok(html.includes('<fieldset data-notification-fields>'));
incidentState.pending_supervisor_reviews = 1; incidentState.notifications_enabled = false;
assert.ok(incidentContext.render().includes('data-online-incidents-warning'), 'Reopened incidents restore the warning');
for (const format of ['Onsite', 'Online at exam centre']) {
  incidentState.format = format; assert.ok(!incidentContext.render().includes('data-online-incidents-warning'));
}
console.log('Attendance review: per-candidate editing/decisions, required-field controls, locked institutional actions and deadline isolation passed.');

incidentState.notification_institution_ids = [];
assert.ok(!incidentContext.render().includes('pa-notify-institution'), 'No eligible institutions means no disabled notification cards');
incidentState.notification_institution_ids = ['1'];
incidentState.institutions[0].modules = {Speaking: null};
incidentState.institutions[0].reported_absence = true;
assert.ok(incidentContext.render().includes('pa-notify-institution'), 'Supervisor reported absences remain eligible without lists');

incidentState.institutions[0].notification_applicable = false;
html = incidentContext.render();
assert.match(html, /Not applicable/);
assert.doesNotMatch(html, /data-sent-institution|data-absence-notice/);
incidentState.institutions[0].notification_applicable = true;
html = incidentContext.render();
assert.match(html, /data-sent-institution/);
assert.match(html, /data-absence-notice/);

// The shared overdue chip survives live updates and clears with the completed task.
const actionContext={document:{createElement:()=>({})}};
vm.runInNewContext(source.slice(source.indexOf(' function renderAttendanceAction('),source.indexOf(' function rowStatus('))
  +'\nglobalThis.renderAction=renderAttendanceAction;',actionContext);
const actionTarget={children:[],set textContent(value){this.text=value;this.children=[];},append(...nodes){this.children.push(...nodes);}};
actionContext.renderAction(actionTarget,{action:'Update absent candidates in Sinapsis',action_overdue:true});
assert.equal(actionTarget.children[1].className,'bundle-action-overdue-chip');
assert.equal(actionTarget.children[1].textContent,'Overdue');
actionContext.renderAction(actionTarget,{action:'Update absent candidates in Sinapsis',action_overdue:true});
assert.equal(actionTarget.children.length,2,'Refreshing cannot duplicate the overdue chip');
actionContext.renderAction(actionTarget,{action:'Update absent candidates in Sinapsis',action_overdue:false});
assert.equal(actionTarget.children.length,0);
actionContext.renderAction(actionTarget,{action:'',action_overdue:true});
assert.equal(actionTarget.children.length,0,'A completed task cannot leave an orphan overdue chip');
console.log('Attendance overdue: shared chip, live refresh, threshold changes and task completion passed.');

current.can_manage_absence_window = true;
current.window.state = 'open';
current.absence_window_control = {forced_closed:false};
assert.match(context.api.absenceWindowHeading(), />Force end<\/button>/);
current.can_manage_absence_window = false;
assert.doesNotMatch(context.api.absenceWindowHeading(), /data-absence-window-action/);
current.can_manage_absence_window = true;
current.absence_window_control = {forced_closed:true, actor:'Root <admin>', changed_at:'18/11/2026'};
assert.match(context.api.absenceWindowHeading(), />Reactivate section<\/button>/);
assert.match(context.api.absenceWindowHeading(), /Root <admin>/); // esc is stubbed in this unit harness.
const windowClock = {classList:{toggle(){}}}, windowAction = {};
context.body.querySelector = selector => selector === '[data-attendance-clock]' ? windowClock : windowAction;
current.window = {state:'expired',expires_at:'2099-01-01T00:00:00Z'};
context.api.tick();
assert.equal(windowClock.textContent,'◷ Deadline ended manually');
assert.equal(windowAction.hidden,false,'Reactivate remains available while manually closed');
current.absence_window_control.forced_closed=false;
current.window = {state:'expired',expires_at:'2000-01-01T00:00:00Z'};
context.api.tick();assert.equal(windowAction.hidden,true,'Force end is hidden after the natural deadline');
console.log('Absence deadline controls: Superadmin visibility, reactivation and manual-close clock passed.');
