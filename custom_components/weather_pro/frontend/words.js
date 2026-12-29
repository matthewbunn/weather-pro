// Turns weather numbers into words, times and lines. No page here, so it can be tested alone.
const NAMES = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
export const compass = (from) => NAMES[Math.round((((from % 360) + 360) % 360) / 22.5) % 16];

export const escape = (text) => String(text ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// World Meteorological Organization codes, as Open-Meteo gives them: words, day icon, night icon.
const SKY = {
  0: ['Clear', 'weather-sunny', 'weather-night'],
  1: ['Mostly clear', 'weather-sunny', 'weather-night'],
  2: ['Partly cloudy', 'weather-partly-cloudy', 'weather-night-partly-cloudy'],
  3: ['Overcast', 'weather-cloudy'],
  45: ['Fog', 'weather-fog'], 48: ['Freezing fog', 'weather-fog'],
  51: ['Light drizzle', 'weather-rainy'], 53: ['Drizzle', 'weather-rainy'], 55: ['Heavy drizzle', 'weather-rainy'],
  56: ['Freezing drizzle', 'weather-snowy-rainy'], 57: ['Freezing drizzle', 'weather-snowy-rainy'],
  61: ['Light rain', 'weather-rainy'], 63: ['Rain', 'weather-rainy'], 65: ['Heavy rain', 'weather-pouring'],
  66: ['Freezing rain', 'weather-snowy-rainy'], 67: ['Freezing rain', 'weather-snowy-rainy'],
  71: ['Light snow', 'weather-snowy'], 73: ['Snow', 'weather-snowy'], 75: ['Heavy snow', 'weather-snowy-heavy'],
  77: ['Snow grains', 'weather-snowy'],
  80: ['Light showers', 'weather-rainy'], 81: ['Showers', 'weather-rainy'], 82: ['Heavy showers', 'weather-pouring'],
  85: ['Snow showers', 'weather-snowy'], 86: ['Heavy snow showers', 'weather-snowy-heavy'],
  95: ['Thunderstorms', 'weather-lightning-rainy'], 96: ['Thunderstorms, hail', 'weather-lightning-rainy'],
  99: ['Thunderstorms, hail', 'weather-lightning-rainy'],
};
const sky = (code) => SKY[code] ?? SKY[3];
export const skyIcon = (code, day = 1) => (day ? sky(code)[1] : sky(code)[2] ?? sky(code)[1]);
export const skyWords = (code) => sky(code)[0];

export function nowWords(current, metric) {
  const words = skyWords(current.weather_code);
  const speed = current.wind_speed_10m / (metric ? 1.609 : 1);
  const wind = speed >= 25 ? 'windy' : speed >= 15 ? 'breezy' : '';
  return wind ? `${words} and ${wind}` : words;
}

const wetKind = (celsius) => (celsius > 3.5 ? 'Rain' : celsius < -1 ? 'Snow' : 'Rain or snow');
export const wetWords = (temperature, metric) => wetKind(metric ? temperature : (temperature - 32) / 1.8);

/** What the next two hours bring, from 15-minute steps. */
export function soonWords(steps, now, metric, temperature) {
  const celsius = metric ? temperature : (temperature - 32) / 1.8;
  const what = wetKind(celsius);
  const wet = (step) => step.precipitation >= (metric ? 0.1 : 0.004);
  const ahead = steps.filter((step) => step.time + 900 > now);
  if (!ahead.length) return '';
  const minutes = (step) => Math.max(5, Math.round((step.time - now) / 300) * 5);
  if (wet(ahead[0])) {
    const dry = ahead.find((step) => !wet(step));
    return dry ? `Easing off in about ${minutes(dry)} min` : 'Wet for the next hour or more';
  }
  const start = ahead.find(wet);
  return start ? `${what} in about ${minutes(start)} min` : 'Dry for the next hour or more';
}

export function uvWords(uv) {
  return uv < 3 ? 'Low' : uv < 6 ? 'Moderate' : uv < 8 ? 'High' : uv < 11 ? 'Very high' : 'Extreme';
}

export function airWords(aqi) {
  return aqi <= 50 ? 'Good' : aqi <= 100 ? 'Fair' : aqi <= 150 ? 'Sensitive' : aqi <= 200 ? 'Unhealthy' : 'Very bad';
}

/** Clocks of the place, whatever the phone's own time zone is. */
export function clocks(timeZone) {
  const make = (options) => {
    const format = new Intl.DateTimeFormat('en-US', { timeZone, ...options });
    return (seconds) => format.format(new Date(seconds * 1000));
  };
  const hour = make({ hour: 'numeric', hourCycle: 'h23' });
  return {
    time: make({ hour: 'numeric', minute: '2-digit' }),
    hour: make({ hour: 'numeric' }),
    hourNumber: (seconds) => Number(hour(seconds)) % 24,
    weekday: make({ weekday: 'short' }),
    day: (seconds) => `${make({ weekday: 'short' })(seconds)} ${make({ day: 'numeric' })(seconds)}`,
    date: make({ year: 'numeric', month: 'numeric', day: 'numeric' }),
  };
}

/** "7:00 PM" today, "Tue 7:00 PM" on another day. */
export function until(seconds, now, clock) {
  const time = clock.time(seconds);
  return clock.date(seconds) === clock.date(now) ? time : `${clock.weekday(seconds)} ${time}`;
}

const PARTS = [['', null], ['Morning', 5, 12], ['Afternoon', 12, 17], ['Evening', 17, 22], ['Night', 22, 5]];

/** The next morning, evening and so on, by the clock of the place. `hours` start with the one that runs now. */
export function dayParts(hours, clock, ahead = 24) {
  const parts = PARTS.map(([name, from, to]) => {
    if (from === null) return { name: `Next ${ahead}h`, start: 0, end: ahead };
    const inside = (hour) => {
      const h = clock.hourNumber(hour.time);
      return from < to ? h >= from && h < to : h >= from || h < to;
    };
    let start = hours.findIndex(inside);
    const stop = (at) => { let i = at; while (i < hours.length && inside(hours[i])) i++; return i; };
    // Too little left of the part that runs now: show the next one.
    if (start === 0 && stop(0) < 3) start = hours.findIndex((hour, i) => i >= stop(0) && inside(hour));
    return { name, start, end: stop(start) };
  });
  const [all, ...rest] = parts.filter((part) => part.start >= 0);
  return [all, ...rest.sort((a, b) => a.start - b.start)];
}

/** National Weather Service text: "* WHAT...", "* WHERE..." and so on, wrapped at 66 letters. */
export function alertParts(text) {
  return String(text ?? '').split(/\n\s*\n/).map((block) => {
    const flat = block.replace(/\s*\n\s*/g, ' ').trim();
    const [, title, rest] = flat.match(/^\*?\s*([A-Z][A-Z /]+)\.\.\.\s*(.+)$/) ?? [];
    return title ? { title, text: rest } : { title: '', text: flat.replace(/^\*\s*/, '') };
  }).filter((part) => part.text);
}

/** Bars for the next two hours, or null when they stay dry. `share` is 0 to 1, for the height. */
export function rainBars(steps, now, metric) {
  const ahead = steps.filter((step) => step.time + 900 > now).slice(0, 8);
  const least = metric ? 0.1 : 0.004;
  if (!ahead.some((step) => step.precipitation >= least)) return null;
  const heavy = metric ? 2.5 : 0.1; // in a quarter of an hour: a downpour fills the bar
  return ahead.map((step) => ({
    time: step.time,
    // The root keeps light rain visible next to heavy rain.
    share: step.precipitation >= least ? Math.max(0.08, Math.min(1, Math.sqrt(step.precipitation / heavy))) : 0,
  }));
}

const daysFrom = (daily, now) => daily.filter((day, i) => (daily[i + 1]?.time ?? day.time + 86400) > now);
const endOf = (daily, day) => daily[daily.indexOf(day) + 1]?.time ?? day.time + 86400;
export const hoursOf = (data, day, now) => {
  const end = endOf(data.daily, day);
  return data.hourly.filter((hour) => hour.time + 3600 > now && hour.time >= day.time && hour.time < end);
};

/**
 * Snow and ice still to come, one entry for each day from today on. The National Weather Service counts
 * as far as it looks ahead; after that, and outside the United States, the forecast model does.
 */
export function snowDays(data, now) {
  const during = (spans, from, to) => spans.reduce((sum, [a, b, much]) => {
    const both = Math.min(b, to) - Math.max(a, from);
    return both > 0 ? sum + much * both / (b - a) : sum;
  }, 0);
  return daysFrom(data.daily, now).map((day) => {
    const [from, to] = [Math.max(now, day.time), endOf(data.daily, day)];
    if (data.snow && data.snow.until >= to) {
      return { day, snow: during(data.snow.snow, from, to), ice: during(data.snow.ice, from, to), official: true };
    }
    return { day, snow: hoursOf(data, day, now).reduce((sum, hour) => sum + (hour.snowfall ?? 0), 0), ice: 0, official: false };
  });
}

/** `4"`, `0.5"` or `10 cm`; nothing when it is too little to matter. */
export function snowWords(much, metric) {
  if (much < (metric ? 0.25 : 0.1)) return '';
  const number = much < 1 ? much.toFixed(1) : String(Math.round(much));
  return metric ? `${number} cm` : `${number}"`;
}

export function iceWords(much, metric) {
  if (much < (metric ? 0.25 : 0.01)) return '';
  return metric ? `${much.toFixed(1)} mm` : `${much.toFixed(2)}"`;
}

const FROZEN = new Set([71, 73, 75, 77, 85, 86]);
const ICY = new Set([56, 57, 66, 67]);

/** The day in one line: against the day before, and the one thing to get ready for. After 7 PM, about tomorrow. */
export function dayLine(data, now, clock) {
  const { metric } = data;
  const days = daysFrom(data.daily, now);
  const late = clock.hourNumber(now) >= 19 && days.length > 1;
  const day = late ? days[1] : days[0];
  const before = late ? days[0] : data.yesterday;
  if (!day) return '';
  const words = [];
  const high = (one) => Math.round(one.temperature_2m_max);
  const change = before ? high(day) - high(before) : 0;
  if (Math.abs(change) >= (metric ? 2 : 3)) {
    words.push(`${Math.abs(change)}° ${change > 0 ? 'warmer' : 'colder'} than ${late ? 'today' : 'yesterday'}`);
  } else if (before) words.push(`Much like ${late ? 'today' : 'yesterday'}`);
  // Nobody packs an umbrella for 3 AM.
  const hours = hoursOf(data, day, now).filter((hour) => !late || clock.hourNumber(hour.time) >= 6);
  const wet = hours.find((hour) => hour.precipitation_probability >= 50);
  const least = (name) => Math.min(...hours.map((hour) => hour[name] ?? Infinity));
  const gust = hours.find((hour) => (hour.wind_gusts_10m ?? 0) >= (metric ? 64 : 40));
  const cold = least('apparent_temperature');
  if (wet) {
    const soon = wet === hours[0] && !late;
    const at = clock.hour(wet.time);
    if (ICY.has(wet.weather_code)) words.push(soon ? 'Icy roads possible now' : `Icy roads possible from ${at}`);
    else if (FROZEN.has(wet.weather_code)) words.push(soon ? 'Snow likely now' : `Snow likely from ${at}`);
    else words.push(soon ? 'Take an umbrella' : `Umbrella by ${at}`);
  } else if (gust) words.push(`Strong gusts around ${clock.hour(gust.time)}`);
  else if (cold <= (metric ? -12 : 10)) words.push(`Bundle up, it will feel like ${Math.round(cold)}°`);
  else if ((day.uv_index_max ?? 0) >= 8) words.push('Wear sunscreen');
  if (!words.length) return '';
  return `${late ? 'Tomorrow: ' : ''}${words.join('. ')}.`;
}

/** "Rain in about 20 min. Kitchen window is open." */
export function houseWords(house, kind = 'Rain', home = true) {
  // The windows are at home, also when the rest of the page is about another place.
  if (!home) kind = 'At home: rain or snow';
  const when = house.wet_in > 0 ? `${kind} in about ${Math.max(5, Math.round(house.wet_in / 5) * 5)} min` : `${kind} now`;
  const { open } = house;
  const what = open.length === 1 ? `${open[0]} is open` : `${open.length} are open: ${open.join(', ')}`;
  return { when, what };
}

const QUIET_SECONDS = 1800;
const OLD_SECONDS = 3 * 3600;

/** How long ago the phone said where it is, when that is worth knowing: `text` and whether it is `old`. */
export function seenWords(place, now) {
  const ago = place.seen ? now - place.seen : 0;
  if (place.home !== false || ago < QUIET_SECONDS) return null;
  const text = ago < 5400 ? `${Math.round(ago / 60)} min` : ago < 129600 ? `${Math.round(ago / 3600)} hours` : `${Math.round(ago / 86400)} days`;
  return { text, old: ago >= OLD_SECONDS };
}
