import assert from 'node:assert/strict';
import test from 'node:test';
import {
  alertParts, clocks, compass, dayLine, dayParts, escape, houseWords, seenWords, iceWords, rainBars, snowDays, snowWords, soonWords, until,
} from '../custom_components/weather_pro/frontend/words.js';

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

/** Two days in New York from midnight on December 29, dry and even unless told otherwise. */
const weather = (change = {}) => {
  const start = at('2026-12-29T00:00:00-05:00');
  const day = (i, high) => ({ time: start + i * 86400, temperature_2m_max: high });
  return {
    metric: false, yesterday: day(-1, 40), daily: [day(0, 40), day(1, 40)], snow: null,
    hourly: Array.from({ length: 48 }, (_, i) => ({
      time: start + i * 3600, precipitation_probability: 0, weather_code: 3, snowfall: 0, wind_gusts_10m: 5, apparent_temperature: 35,
    })),
    ...change,
  };
};
const noon = at('2026-12-29T12:00:00-05:00');

test('snow is counted from now on, and split at midnight', () => {
  const snow = { until: noon + 86400 * 5, ice: [[noon, noon + 3600, 0.1]], snow: [
    [noon - 3 * 3600, noon + 3 * 3600, 4], // half of it has fallen
    [noon + 9 * 3600, noon + 15 * 3600, 6], // 9 PM to 3 AM
  ] };
  const [today, tomorrow] = snowDays(weather({ snow }), noon);
  assert.deepEqual([today.snow, today.ice, today.official], [5, 0.1, true]);
  assert.equal(tomorrow.snow, 3);
});

test('snow comes from the model where nothing official is known', () => {
  const data = weather({ snow: { until: noon + 12 * 3600, snow: [], ice: [] } });
  data.hourly[30].snowfall = 2;
  data.hourly[3].snowfall = 9; // over
  assert.deepEqual(snowDays(data, noon).map((d) => [d.snow, d.official]), [[0, true], [2, false]]);
});

test('amounts too small to matter are left out', () => {
  assert.deepEqual([0.05, 0.5, 4.4].map((n) => snowWords(n, false)), ['', '0.5"', '4"']);
  assert.deepEqual([0.001, 0.1].map((n) => iceWords(n, false)), ['', '0.10"']);
});

test('the day in one line', () => {
  assert.equal(dayLine(weather(), noon, clock), 'Much like yesterday.');
  const wet = weather();
  wet.daily[0].temperature_2m_max = 34;
  wet.hourly[16].precipitation_probability = 60;
  assert.equal(dayLine(wet, noon, clock), '6° colder than yesterday. Umbrella by 4 PM.');
  wet.hourly[16].weather_code = 73;
  assert.equal(dayLine(wet, noon, clock), '6° colder than yesterday. Snow likely from 4 PM.');
  assert.equal(dayLine(wet, noon + 8 * 3600, clock), 'Tomorrow: 6° warmer than today.');
  assert.equal(dayLine(weather({ yesterday: undefined }), noon, clock), ''); // kept by an older version
});

test('two hours of rain', () => {
  const steps = [0, 0, 0.1, 0.02].map((precipitation, i) => ({ time: 900 * i, precipitation }));
  assert.equal(rainBars(steps.slice(0, 2), 0, false), null);
  assert.deepEqual(rainBars(steps, 950, false).map((b) => Number(b.share.toFixed(2))), [0, 1, 0.45]);
});

test('what stands open', () => {
  assert.deepEqual(houseWords({ wet_in: 21, open: ['Kitchen window'] }), { when: 'Rain in about 20 min', what: 'Kitchen window is open' });
  assert.equal(houseWords({ wet_in: 0, open: ['A', 'B'] }).what, '2 are open: A, B');
});

test('an old place says how old it is, home does not', () => {
  assert.equal(seenWords({ home: true, seen: 0 }, 1e6), null);
  assert.equal(seenWords({ home: false, seen: 1000 }, 1600), null);
  assert.deepEqual(seenWords({ home: false, seen: 1000 }, 1000 + 2700), { text: '45 min', old: false });
  assert.deepEqual(seenWords({ home: false, seen: 1000 }, 1000 + 5 * 3600), { text: '5 hours', old: true });
  assert.equal(houseWords({ wet_in: 0, open: ['A'] }, 'Rain', false).when, 'At home: rain or snow now');
});
