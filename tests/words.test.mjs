import assert from 'node:assert/strict';
import test from 'node:test';
import { alertParts, clocks, compass, dayParts, escape, soonWords, until } from '../custom_components/weather_pro/frontend/words.js';

const clock = clocks('America/New_York');
const at = (text) => Date.parse(text) / 1000;
const from = (text) => Array.from({ length: 48 }, (_, i) => ({ time: at(text) + i * 3600 }));

test('day parts follow the clock, not the hours from now', () => {
  const hours = from('2026-12-28T14:00:00-05:00');
  const shown = Object.fromEntries(dayParts(hours, clock).map((p) => [p.name, hours.slice(p.start, p.end).map((h) => clock.hourNumber(h.time))]));
  assert.deepEqual(shown.Evening, [17, 18, 19, 20, 21]);
  assert.deepEqual(shown.Night, [22, 23, 0, 1, 2, 3, 4]);
  assert.deepEqual(shown.Morning, [5, 6, 7, 8, 9, 10, 11]);
  assert.equal(shown['Next 24h'].length, 24);
});

test('a part that is nearly over gives way to the next one', () => {
  const hours = from('2026-12-28T21:00:00-05:00');
  const evening = dayParts(hours, clock).find((p) => p.name === 'Evening');
  assert.equal(hours[evening.start].time, at('2026-12-29T17:00:00-05:00'));
});

test('alert text is split into its parts and joined again', () => {
  assert.deepEqual(alertParts('* WHAT...Gusts up to 50\nmph.\n\n* WHEN...Until 7 PM.\n\nPlain words.'), [
    { title: 'WHAT', text: 'Gusts up to 50 mph.' }, { title: 'WHEN', text: 'Until 7 PM.' }, { title: '', text: 'Plain words.' }]);
});

test('rain ahead', () => {
  const steps = [0, 0, 0.02, 0].map((precipitation, i) => ({ time: 900 * i, precipitation }));
  assert.equal(soonWords(steps, 300, false, 50), 'Rain in about 25 min');
  assert.equal(soonWords(steps, 300, false, 20), 'Snow in about 25 min');
  assert.equal(soonWords(steps, 1900, false, 50), 'Easing off in about 15 min');
});

test('small things', () => {
  assert.equal(compass(315), 'NW');
  assert.equal(compass(359), 'N');
  assert.equal(escape('<b a="1">'), '&lt;b a=&quot;1&quot;&gt;');
  assert.equal(until(at('2026-12-29T19:00:00-05:00'), at('2026-12-28T19:00:00-05:00'), clock), 'Tue 7:00 PM');
});
