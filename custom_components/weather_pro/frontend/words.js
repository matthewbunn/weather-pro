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

/** What the next two hours bring, from 15-minute steps. */
export function soonWords(steps, now, metric, temperature) {
  const celsius = metric ? temperature : (temperature - 32) / 1.8;
  const what = celsius > 3.5 ? 'Rain' : celsius < -1 ? 'Snow' : 'Rain or snow';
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
