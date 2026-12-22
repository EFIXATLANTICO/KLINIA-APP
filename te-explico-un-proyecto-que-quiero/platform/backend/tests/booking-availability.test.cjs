const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

async function setup() {
  const elements = new Map();
  function getElementById(id) {
    if (!elements.has(id)) elements.set(id, {
      addEventListener(name, fn) { this[name] = fn; },
      querySelectorAll: () => [],
      scrollIntoView() {},
      textContent: ''
    });
    return elements.get(id);
  }
  const requests = [];
  const response = body => ({ ok: true, json: async () => body });
  const config = { clinic: {name: 'Test'}, settings: {allow_professional_selection: true},
    services: [], practitioners: [] };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../../app/reservar/booking.js'), 'utf8'), {
    document: { getElementById, querySelectorAll: () => [] },
    window: { location: { hostname: 'test.vercel.app', pathname: '/reservar/test' }, setTimeout, clearTimeout },
    AbortController, URLSearchParams,
    fetch: async url => url.includes('/availability?')
      ? new Promise((resolve, reject) => requests.push({ done: start => resolve(response({slots: [{start}]})), reject }))
      : response(config)
  });
  await new Promise(resolve => setImmediate(resolve));
  const form = getElementById('booking-form');
  for (const name of ['service', 'practitioner']) form.change({target: {name, value: 'test'}});
  const date = getElementById('booking-date');
  date.min = '2026-12-22';
  date.max = '2027-03-22';
  return { requests, change(value) { date.value = value; return date.change(); },
    slots: getElementById('booking-slots'), alert: getElementById('booking-alert') };
}

test('partial years and out-of-range dates do not query availability', async () => {
  const ui = await setup();
  for (const date of ['0002-12-29', '0020-12-29', '0202-12-29', '2027-04-01']) ui.change(date);
  assert.equal(ui.requests.length, 0);
});

for (const outcome of ['success','error','clear']) {
  test('ignores stale availability after a date change: ' + outcome, async () => {
    const ui = await setup();
    const first = ui.change('2026-12-28');
    if (outcome === 'clear') await ui.change('');
    else {
      const last = ui.change('2026-12-29');
      ui.requests[1].done('13:00');
      await last;
    }
    if (outcome === 'error') ui.requests[0].reject(new Error('stale'));
    else ui.requests[0].done('11:00');
    await first;
    assert.equal(ui.slots.innerHTML.includes('13:00'), outcome !== 'clear');
    assert.doesNotMatch(ui.slots.innerHTML, /11:00/);
    assert.equal(ui.alert.textContent, '');
  });
}
