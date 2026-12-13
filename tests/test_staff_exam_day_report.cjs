const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app/static/js/staff_exam_sessions.js', 'utf8');
const script = source.slice(source.lastIndexOf('(() => {'));
const opening = Date.parse('2026-11-13T00:00:00-03:00');
let now = opening - 1;
const handlers = {};
const timers = [];
const attributes = {};
const link = {
  dataset: { folderUrl: 'https://example.com/report' },
  classList: { toggle(name, value) { attributes[name] = value; } },
  setAttribute(name, value) { attributes[name] = value; },
  removeAttribute(name) { delete attributes[name]; },
  getAttribute(name) { return attributes[name]; },
  addEventListener(name, callback) { handlers[name] = callback; },
};
const badge = {classList: {toggle() {}}};
const section = { classList: {toggle() {}}, dataset: { opensAt: '2026-11-13T00:00:00-03:00' }, querySelector: key => key === '[data-exam-day-report-link]' ? link : key === '[data-report-availability]' ? badge : null };
vm.runInNewContext(script, {
  Date: { parse: Date.parse, now: () => now },
  document: { querySelectorAll: () => [section], addEventListener(name, callback) { handlers[name] = callback; } },
  window: { setTimeout(callback) { timers.push(callback); }, addEventListener(name, callback) { handlers[name] = callback; } },
});
assert.equal(link.href, '#');
assert.equal(badge.textContent, 'Available on exam date');
assert.equal(attributes['aria-disabled'], 'true');
now = opening;
timers.shift()();
assert.equal(link.href, 'https://example.com/report');
assert.equal(badge.textContent, 'Available');
assert.equal(attributes['aria-disabled'], 'false');
now = opening + 24 * 3600000 - 1;
handlers.focus();
assert.equal(link.href, 'https://example.com/report');
now += 1;
let prevented = false;
handlers.click({ preventDefault() { prevented = true; } });
assert.equal(prevented, true);
assert.equal(link.href, '#');
now = opening;
link.dataset.folderUrl = '';
handlers.visibilitychange();
assert.equal(attributes['aria-disabled'], 'true');
console.log('Exam-day report: GMT-3 midnight boundaries, disabled clicks and missing URL passed.');

section.dataset.reportDateUnrestricted = 'false';
link.dataset.folderUrl = 'https://example.com/report';
for (const instant of [opening - 86400000, opening + 86400000 * 30]) {
  now = instant;
  handlers.focus();
  assert.equal(link.href, '#');
  assert.equal(attributes['aria-disabled'], 'true');
}
link.dataset.folderUrl = '';
handlers.focus();
assert.equal(attributes['aria-disabled'], 'true');
console.log('Online report stays locked outside the exam day and respects submitted locks.');
section.dataset.closesAt='2026-11-15T00:00:00-03:00';
section.dataset.availabilityLabel='Available on exam date and following day';
link.dataset.folderUrl='https://example.com/report';
now=opening+86400000;
vm.runInNewContext(script,{
 Date:{parse:Date.parse,now:()=>now},
 document:{querySelectorAll:()=>[section],addEventListener(name,callback){handlers[name]=callback;}},
 window:{setTimeout(callback){timers.push(callback);},addEventListener(name,callback){handlers[name]=callback;}},
});
assert.equal(attributes['aria-disabled'],'false');
now=opening+2*86400000-1;handlers.focus();assert.equal(attributes['aria-disabled'],'false');
now++;handlers.focus();assert.equal(attributes['aria-disabled'],'true');assert.equal(badge.textContent,'Available on exam date and following day');
now=opening+86400000;link.dataset.folderUrl='';handlers.focus();assert.equal(attributes['aria-disabled'],'true');
console.log('Online-at-centre two-day window: next-day availability, Argentina midnight closing and submitted locks passed.');

section.dataset.reportReopened='true';link.dataset.folderUrl='https://example.com/report';
now=opening+10*86400000;handlers.focus();assert.equal(attributes['aria-disabled'],'false');assert.equal(badge.textContent,'Reopened');
now=opening-1;handlers.focus();assert.equal(attributes['aria-disabled'],'true');
now=opening+10*86400000;section.dataset.reportReopened='false';handlers.focus();assert.equal(attributes['aria-disabled'],'true');
console.log('Reopened report: outside-deadline access, future-date guard and manual closure passed.');
