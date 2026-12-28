// Weather Pro: a map with a sheet of weather over it. Used in Home Assistant's menu and on the home screen.
// Whoever shows it sets `get`, a function that reads /api/<path>, and may set `alert`, an alert's id.
import { icon } from './icons.js';
import { WeatherMap } from './map.js';
import {
  airWords, alertParts, clocks, compass, dayParts, escape, nowWords, skyIcon, skyWords, soonWords, until, uvWords,
} from './words.js';

const KEPT = 'weather-pro-last';
const EVERY_MS = 120000;
const STALE_SECONDS = 1800;
const SNAPS = [0.16, 0.42, 0.84]; // where the sheet's top rests, as a share of the height
const LAYERS = [['radar', 'Radar'], ['wind', 'Wind'], ['temp', 'Temp'], ['cities', 'Cities']];
const LEGENDS = {
  radar: ['Light', 'Heavy', '#22d3ee,#2563eb,#22c55e,#facc15,#f97316,#ef4444,#d946ef'],
  temp: ['5°', '100°', '#3b82f6,#60a5fa,#22d3ee,#4ade80,#facc15,#f97316,#ef4444'],
  wind: ['Calm', 'Strong', '#bae6fd,#fdba74,#f87171'],
};

const HINT = matchMedia('(hover: hover)').matches ? 'Point at the chart to read it' : 'Touch the chart to read it';
const deg = (value) => (value == null ? '–' : `${Math.round(value)}°`);

const STYLE = `
:host { display: block; position: relative; overflow: hidden; background: #0b1220; color: #e8edf5; -webkit-text-size-adjust: 100%;
  font-family: -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif; --side: max(16px, env(safe-area-inset-left)); --muted: #a3b0c2; }
* { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
button { font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; touch-action: manipulation; }
button:focus-visible, a:focus-visible { outline: 2px solid #67e8f9; outline-offset: 2px; }
[hidden] { display: none !important; }
.icon { width: 22px; height: 22px; fill: currentColor; flex: none; display: block; }
.glass { background: rgba(10, 16, 28, .74); border: 1px solid rgba(255, 255, 255, .18); backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px); }

.mapbox { position: absolute; inset: 0 0 auto; height: calc(var(--top) + 22px); isolation: isolate; }
.map { position: absolute; inset: 0; background: #0b1220; }
.layer { position: absolute; left: 0; top: 0; pointer-events: none; }
.satellite { filter: brightness(.8) saturate(.85); }
.radar { image-rendering: auto; }
.home { border-radius: 50%; background: #67e8f9; border: 3px solid #fff; box-shadow: 0 0 10px rgba(0, 0, 0, .7); }
.city span { position: absolute; transform: translate(-50%, -50%); white-space: nowrap; padding: 3px 8px; border-radius: 99px; font-size: 12px; font-weight: 600;
  background: rgba(10, 16, 28, .8); border: 1px solid rgba(255, 255, 255, .2); }
.bar { position: absolute; z-index: 500; left: var(--side); right: var(--side); display: flex; gap: 8px; align-items: center; pointer-events: none; }
.bar > * { pointer-events: auto; }
.bar.top { top: calc(var(--inset-top, 0px) + 10px); }
.place { flex: 1; min-width: 0; font-size: 17px; font-weight: 700; text-shadow: 0 1px 6px #000; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; pointer-events: none; }
.pill { height: 44px; padding: 0 14px; border-radius: 22px; display: flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; white-space: nowrap; }
.pill .icon { width: 18px; height: 18px; }
.lower { position: absolute; z-index: 500; left: 0; right: 0; bottom: 30px; pointer-events: none; }
.layers { display: flex; gap: 6px; padding: 0 var(--side); }
.layers button { pointer-events: auto; flex: 0 1 auto; height: 44px; padding: 0 14px; border-radius: 22px; font-size: 13px; font-weight: 700; }
.layers button[aria-pressed=true] { background: #67e8f9; border-color: #67e8f9; color: #082f36; }
.keys { display: flex; align-items: center; gap: 10px; padding: 8px var(--side) 0; font-size: 11px; color: #dbe4f0; text-shadow: 0 1px 3px #000; }
.key { display: flex; align-items: center; gap: 5px; }
.key i { width: 54px; height: 6px; border-radius: 3px; }
.zoom { position: absolute; z-index: 500; right: var(--side); bottom: 104px; display: grid; gap: 8px; }
.zoom button { width: 44px; height: 44px; border-radius: 14px; display: grid; place-items: center; }
.credit { margin-left: auto; font-size: 9px; color: rgba(255, 255, 255, .75); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.low .lower, .low .zoom, .snug [data-do=in], .snug [data-do=out] { display: none; }

.sheet { position: absolute; inset: var(--top) 0 0; z-index: 2; display: flex; flex-direction: column; border-radius: 22px 22px 0 0; border-top: 1px solid rgba(255, 255, 255, .12);
  background: linear-gradient(180deg, #131c2e, #0d1422 40%); box-shadow: 0 -8px 30px rgba(0, 0, 0, .4); }
:host(.slide) .sheet, :host(.slide) .mapbox { transition: inset .25s ease, height .25s ease; }
.handle { flex: none; width: 100%; height: 26px; display: grid; place-items: center; touch-action: none; cursor: grab; }
.handle::after { content: ''; width: 40px; height: 5px; border-radius: 3px; background: rgba(255, 255, 255, .3); }
.scroll { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 var(--side) calc(env(safe-area-inset-bottom) + 20px); }
.now { display: flex; align-items: center; gap: 16px; }
.degrees { font-size: 68px; font-weight: 200; letter-spacing: -.03em; line-height: 1; }
.sky { font-size: 17px; font-weight: 600; }
.sub { font-size: 14px; color: var(--muted); margin-top: 3px; }
.note { display: flex; align-items: center; gap: 8px; margin: 10px 0 0; font-size: 13px; color: #fcd34d; min-height: 44px; width: 100%; text-align: left; }
.alerts { display: grid; gap: 8px; margin-top: 12px; }
.alert { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 56px; padding: 8px 12px; text-align: left; border-radius: 14px;
  background: color-mix(in srgb, var(--tone) 20%, #0d1422); border: 1px solid color-mix(in srgb, var(--tone) 60%, transparent); }
.alert .icon:first-child { color: var(--tone); }
.alert .icon:last-child { margin-left: auto; opacity: .7; }
.alert b { display: block; font-size: 15px; }
.alert span span { font-size: 13px; color: #cdd7e4; }
.Extreme { --tone: #f472b6; } .Severe { --tone: #f87171; } .Moderate { --tone: #fb923c; } .Minor, .Unknown { --tone: #facc15; }
.strip { display: flex; gap: 8px; overflow-x: auto; scrollbar-width: none; margin: 12px calc(-1 * var(--side)) 0; padding: 0 var(--side); }
.strip::-webkit-scrollbar { display: none; }
.tile { flex: none; min-width: 96px; padding: 10px 12px; border-radius: 14px; background: rgba(255, 255, 255, .06); }
.tile small, h2 { display: block; font-size: 12px; font-weight: 600; color: var(--muted); }
.tile b { font-size: 18px; font-weight: 600; white-space: nowrap; }
.tile b small { display: inline; font-weight: 500; }
.tabs { display: grid; grid-template-columns: repeat(3, 1fr); margin-top: 16px; padding: 3px; border-radius: 14px; background: rgba(255, 255, 255, .06); }
.tabs button { height: 44px; border-radius: 11px; font-size: 14px; font-weight: 600; color: var(--muted); }
.tabs button[aria-selected=true] { background: rgba(255, 255, 255, .14); color: #fff; }
.chips button { flex: none; height: 44px; padding: 0 14px; border-radius: 22px; font-size: 13px; font-weight: 600; color: var(--muted); border: 1px solid rgba(255, 255, 255, .12); }
.chips button[aria-pressed=true] { color: #fdba74; border-color: rgba(251, 146, 60, .6); background: rgba(251, 146, 60, .12); }
.chart { margin-top: 8px; position: relative; touch-action: pan-y; }
.chart svg { display: block; width: 100%; }
.chart text { font-size: 11px; fill: var(--muted); }
.chart .read { height: 22px; font-size: 13px; color: #cdd7e4; text-align: center; }
.hour { flex: none; width: 64px; padding: 10px 4px; border-radius: 14px; background: rgba(255, 255, 255, .06); display: grid; gap: 5px; justify-items: center; font-size: 12px; color: var(--muted); }
.hour b { font-size: 17px; color: #fff; }
.wet { color: #7dd3fc; font-weight: 600; min-height: 15px; }
.day { display: grid; grid-template-columns: 78px 24px 44px 36px 1fr 36px; align-items: center; gap: 8px; min-height: 48px; font-size: 15px; border-bottom: 1px solid rgba(255, 255, 255, .07); }
.day .low-t { color: var(--muted); text-align: right; }
.range { height: 6px; border-radius: 3px; background: rgba(255, 255, 255, .1); position: relative; }
.range i { position: absolute; inset: 0 var(--r) 0 var(--l); border-radius: 3px; background: linear-gradient(90deg, #38bdf8, #fbbf24); }
.foot { margin-top: 18px; font-size: 12px; color: var(--muted); display: flex; align-items: center; justify-content: space-between; }
.foot button { height: 44px; display: flex; gap: 6px; align-items: center; }
.foot .icon { width: 18px; height: 18px; }
.empty { padding: 32px 0; text-align: center; color: var(--muted); line-height: 1.5; }

.page { position: absolute; inset: 0; z-index: 5; overflow-y: auto; background: #0d1422; padding: calc(var(--inset-top, 0px) + 6px) var(--side) calc(env(safe-area-inset-bottom) + 24px); animation: in .2s ease; }
.page[hidden] { display: none; }
@keyframes in { from { transform: translateX(24px); opacity: 0; } }
.back { height: 48px; display: flex; align-items: center; gap: 8px; font-weight: 600; }
.hero { padding: 16px; border-radius: 18px; background: color-mix(in srgb, var(--tone) 22%, #0d1422); border: 1px solid color-mix(in srgb, var(--tone) 60%, transparent); }
.hero .icon { width: 32px; height: 32px; color: var(--tone); }
.hero h1 { margin: 8px 0 4px; font-size: 26px; }
.hero p { margin: 0; color: #dbe4f0; }
.page section { margin-top: 18px; }
.page section p { margin: 4px 0 0; font-size: 16px; line-height: 1.5; }
h2 { margin: 0; }
.page section.do { padding: 14px; border-radius: 14px; background: rgba(103, 232, 249, .1); }
.official { margin-top: 22px; min-height: 50px; display: flex; align-items: center; justify-content: center; gap: 8px; border-radius: 25px; background: #67e8f9; color: #082f36; font-weight: 700; text-decoration: none; }
.areas { color: var(--muted); }

/* A phone on its side: the map and the sheet next to each other. */
:host(.side) .mapbox { height: auto; bottom: 0; right: 380px; }
:host(.side) .sheet { inset: 0 0 0 auto; width: 380px; border-radius: 0; border-top: 0; padding-top: 10px; }
:host(.side) .page { left: auto; width: 380px; }
:host(.side) .handle, :host(.wide) .handle { display: none; }

/* A desktop: the map, everything about now and the days on the right, the hours along the bottom. */
:host(.wide) { --side: 20px; --panel: clamp(360px, 30%, 460px); --dock: 262px; }
:host(.wide.tall) { --dock: 404px; }
:host(.wide) .mapbox { height: auto; right: var(--panel); bottom: var(--dock); }
:host(.wide) .sheet { inset: 0 0 0 auto; width: var(--panel); border-radius: 0; border-top: 0; border-left: 1px solid rgba(255, 255, 255, .1); padding-top: 18px; }
:host(.wide) .page { left: auto; width: var(--panel); }
:host(.wide) .dock { position: absolute; left: 0; right: var(--panel); bottom: 0; height: var(--dock); z-index: 2; padding: 0 20px; overflow: hidden;
  background: #101828; border-top: 1px solid rgba(255, 255, 255, .1); }
:host(.wide) .tabs { display: none; }
:host(.wide) .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(118px, 1fr)); margin: 12px 0 0; padding: 0; }
:host(.wide) .tile { min-width: 0; }
:host(.wide) .daysbox { margin-top: 18px; }
:host(.wide) .degrees { font-size: 84px; }
:host(.wide) .sky { font-size: 20px; }
:host(.wide) .lower { bottom: 12px; }
:host(.wide) .zoom { bottom: 24px; }
:host(.wide) .credit { margin-right: 60px; font-size: 11px; }
:host(.wide) .chart { margin-top: 0; cursor: crosshair; }
:host(.wide) .chart .read { position: absolute; right: 0; top: -38px; }
:host(.wide) .hoursbox .strip { scrollbar-width: thin; scrollbar-color: rgba(255, 255, 255, .3) transparent; padding-bottom: 8px; margin-top: 4px; }
:host(.wide) .hoursbox .strip::-webkit-scrollbar { display: block; height: 6px; }
:host(.wide) .hoursbox .strip::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, .3); border-radius: 3px; }

@media (hover: hover) {
  .glass:hover, .chips button:hover, .tabs button:hover, .foot button:hover, .back:hover { filter: brightness(1.35); }
  .layers button[aria-pressed=true]:hover, .official:hover { filter: brightness(1.1); }
  .alert:hover { background: color-mix(in srgb, var(--tone) 30%, #0d1422); }
}
@media (prefers-reduced-motion: reduce) { .page { animation: none; } :host(.slide) .sheet, :host(.slide) .mapbox { transition: none; } }
`;

class WeatherProApp extends HTMLElement {
  #root; #get = null; #data = null; #failed = false; #map = null; #timer = 0; #tab = 'chart'; #part = ''; #wide = false; #tall = false;
  #alert = null; #snap = 1; #dragging = false; #size; #points = []; #asking = null; #soon = 0;

  constructor() {
    super();
    this.#root = this.attachShadow({ mode: 'open' });
    this.#root.innerHTML = `
      <link rel="stylesheet" href="${new URL('leaflet.css', import.meta.url).href}">
      <style>${STYLE}</style>
      <div class="mapbox">
        <div class="map"></div>
        <div class="bar top"><div class="place"></div>
          <button type="button" class="pill glass play" data-do="play"></button></div>
        <div class="zoom">
          <button type="button" class="glass" data-do="in" aria-label="Zoom in">${icon('plus')}</button>
          <button type="button" class="glass" data-do="out" aria-label="Zoom out">${icon('minus')}</button>
          <button type="button" class="glass" data-do="home" aria-label="Back to home">${icon('crosshairs-gps')}</button></div>
        <div class="lower"><div class="layers">${LAYERS.map(([id, name]) =>
          `<button type="button" class="glass" data-layer="${id}">${name}</button>`).join('')}</div>
          <div class="keys"><span class="legend"></span><span class="credit">NEXRAD/IEM · Esri · Open-Meteo</span></div></div>
      </div>
      <div class="sheet"><button type="button" class="handle" aria-label="Resize the map"></button>
        <div class="scroll"><div class="head"></div><div class="alerts"></div><div class="strip tiles"></div>
          <div class="tabs" role="tablist">${[['chart', 'Chart'], ['hours', 'Hourly'], ['days', '8 days']].map(([id, name]) =>
            `<button type="button" role="tab" data-tab="${id}">${name}</button>`).join('')}</div>
          <div class="dock"><div class="chartbox"></div><div class="hoursbox"></div></div><div class="daysbox"></div><div class="foot"></div></div></div>
      <div class="page" hidden></div>`;
    this.#root.addEventListener('click', (event) => this.#click(event));
    // A mouse wheel only turns up and down, and these lists run sideways.
    this.#root.addEventListener('wheel', (event) => {
      const strip = event.target.closest('.strip');
      if (!strip || !event.deltaY || event.deltaX || strip.scrollWidth <= strip.clientWidth) return;
      event.preventDefault();
      strip.scrollLeft += event.deltaY;
    }, { passive: false });
    this.#bindHandle();
    this.#size = new ResizeObserver(() => this.#place());
  }

  connectedCallback() {
    this.#size.observe(this);
    document.addEventListener('visibilitychange', this.#wake);
    document.addEventListener('keydown', this.#key);
    this.#timer = setInterval(() => { if (!document.hidden) this.#load(); }, EVERY_MS);
    try { this.#data ??= JSON.parse(localStorage.getItem(KEPT)); } catch { /* nothing kept */ }
    this.#place();
    this.#render();
    this.#load();
  }

  disconnectedCallback() {
    this.#size.disconnect();
    document.removeEventListener('visibilitychange', this.#wake);
    document.removeEventListener('keydown', this.#key);
    clearInterval(this.#timer);
    clearTimeout(this.#soon);
    this.#map?.stop();
    this.#map = null;
  }

  #key = (event) => {
    if (event.key === 'Escape' && this.#alert) { this.alert = null; this.#tell('alert-closed'); }
  };

  #wake = () => {
    if (document.hidden) return;
    // A phone that wakes up often has no network for a moment.
    clearTimeout(this.#soon);
    this.#soon = setTimeout(() => { this.#load(); this.#map?.refresh(); }, 300);
  };

  set get(get) { this.#get = get; this.#load(); }

  /** The id of the alert to show in full, or null for the weather. */
  set alert(id) {
    if (id === this.#alert) return;
    this.#alert = id;
    this.#renderAlert();
  }

  async #load() {
    if (!this.#get || !this.isConnected) return;
    this.#asking ??= this.#get('weather_pro/data').then((data) => {
      this.#data = data;
      this.#failed = false;
      try { localStorage.setItem(KEPT, JSON.stringify(data)); } catch { /* full or not allowed */ }
    }).catch(() => { this.#failed = true; }).finally(() => { this.#asking = null; });
    await this.#asking;
    this.#render();
    if (!this.#failed && this.#map && Date.now() - this.#mapAt > 300000) { this.#mapAt = Date.now(); this.#map.refresh(); }
  }

  #mapAt = 0;

  #$(selector) { return this.#root.querySelector(selector); }

  /** Changes only what is different, so nothing jumps back while somebody scrolls. */
  #put(selector, html) {
    const box = this.#$(selector);
    if (box.shown === html) return;
    const strip = box.matches('.strip') ? box : box.querySelector('.strip.hours');
    const left = strip?.scrollLeft ?? 0;
    box.innerHTML = html;
    box.shown = html;
    const again = box.matches('.strip') ? box : box.querySelector('.strip.hours');
    if (again) again.scrollLeft = left;
  }

  #render() {
    const data = this.#data;
    for (const tab of this.#root.querySelectorAll('[data-tab]')) tab.setAttribute('aria-selected', tab.dataset.tab === this.#tab);
    this.#$('.tabs').hidden = !data;
    if (!data) {
      this.#put('.head', `<div class="empty">${this.#failed ? 'The weather could not be read.<br>Trying again by itself.' : 'Reading the weather…'}</div>`);
      this.#renderMapButtons();
      return;
    }
    const now = Date.now() / 1000;
    const { current: c, metric } = data;
    const clock = clocks(data.tz);
    const today = data.daily.find((day) => clock.date(day.time) === clock.date(now)) ?? data.daily[0];
    const age = now - data.updated;
    const stale = age > STALE_SECONDS;
    this.#$('.place').textContent = data.place.name;
    this.#put('.head', `<div class="now"><div class="degrees">${deg(c.temperature_2m)}</div><div>
      <div class="sky">${escape(nowWords(c, metric))}</div>
      <div class="sub">${escape(stale ? `Read ${until(data.updated, now, clock)}` : soonWords(data.minutely, now, metric, c.temperature_2m))}</div>
      <div class="sub">High ${deg(today.temperature_2m_max)} · Low ${deg(today.temperature_2m_min)} · Feels ${deg(c.apparent_temperature)}</div></div></div>
      ${stale || this.#failed ? `<button type="button" class="note" data-do="reload">${icon('refresh')}${stale ? 'This is old weather.' : 'No connection just now.'} Tap to try again.</button>` : ''}
      ${data.alerts_ok ? '' : `<div class="note">${icon('alert')}Alerts can’t be checked right now.</div>`}`);
    const live = this.#liveAlerts();
    this.#put('.alerts', live.map((a) => `<button type="button" class="alert ${escape(a.severity)}" data-alert="${escape(a.id)}">${icon('alert')}
      <span><b>${escape(a.event)}</b><span>${escape(this.#when(a, now, clock))}</span></span>${icon('chevron-right')}</button>`).join(''));
    const speed = metric ? 'km/h' : 'mph';
    const sun = [today.sunrise, today.sunset, data.daily[data.daily.indexOf(today) + 1]?.sunrise].find((time) => time > now);
    const tile = (name, value, more = '') => `<div class="tile"><small>${name}</small><b>${value} <small>${more}</small></b></div>`;
    this.#put('.tiles', [
      tile('Wind', Math.round(c.wind_speed_10m), `${speed} ${compass(c.wind_direction_10m)}`),
      tile('Gusts', Math.round(c.wind_gusts_10m), speed),
      tile('Humidity', Math.round(c.relative_humidity_2m), '%'),
      tile('Dew point', deg(c.dew_point_2m)),
      tile('UV index', c.uv_index.toFixed(0), uvWords(c.uv_index)),
      c.aqi == null ? '' : tile('Air quality', Math.round(c.aqi), airWords(c.aqi)),
      sun ? tile(sun === today.sunset ? 'Sunset' : 'Sunrise', clock.time(sun)) : '',
      metric ? tile('Pressure', Math.round(c.pressure_msl), 'hPa') : tile('Pressure', (c.pressure_msl * 0.02953).toFixed(2), 'inHg'),
      metric ? tile('Visibility', (c.visibility / 1000).toFixed(0), 'km') : tile('Visibility', (c.visibility / 5280).toFixed(0), 'mi'),
      tile('Clouds', Math.round(c.cloud_cover), '%'),
    ].join(''));
    this.#renderBody(now, clock);
    this.#put('.foot', `<span>Updated ${escape(until(data.updated, now, clock))}</span><button type="button" data-do="reload">${icon('refresh')}Refresh</button>`);
    this.#renderAlert();
    this.#startMap();
    this.#renderMapButtons();
  }

  #liveAlerts() {
    const now = Date.now() / 1000;
    return this.#data.alerts.filter((a) => !a.ends || a.ends > now);
  }

  #when(a, now, clock) {
    if (a.starts > now) return `From ${until(a.starts, now, clock)}${a.ends ? ` to ${until(a.ends, now, clock)}` : ''}`;
    return a.ends ? `Until ${until(a.ends, now, clock)}` : 'In effect now';
  }

  #renderBody(now, clock) {
    const { hourly, daily, current } = this.#data;
    // The hour that runs now comes first; the ones before it are over.
    const hours = hourly.filter((hour) => hour.time + 3600 > now);
    const show = (tab) => this.#wide || this.#tab === tab;
    if (!show('days')) this.#put('.daysbox', '');
    else {
      const days = daily.filter((day) => day.time + 86400 > now);
      const low = Math.min(...days.map((d) => d.temperature_2m_min));
      const span = Math.max(1, Math.max(...days.map((d) => d.temperature_2m_max)) - low);
      this.#put('.daysbox', days.map((d, i) => `<div class="day"><b>${i ? clock.day(d.time) : 'Today'}</b><span title="${escape(skyWords(d.weather_code))}">${icon(skyIcon(d.weather_code))}</span>
        <span class="wet">${d.precipitation_probability_max >= 10 ? `${Math.round(d.precipitation_probability_max)}%` : ''}</span><span class="low-t">${deg(d.temperature_2m_min)}</span>
        <div class="range"><i style="--l:${((d.temperature_2m_min - low) / span * 100).toFixed(1)}%;--r:${(100 - (d.temperature_2m_max - low) / span * 100).toFixed(1)}%"></i></div><b>${deg(d.temperature_2m_max)}</b></div>`).join(''));
    }
    if (hours.length < 3) {
      this.#put('.hoursbox', '');
      this.#put('.chartbox', this.#tab === 'days' && !this.#wide ? '' : '<div class="empty">The forecast is too old to show.</div>');
      return;
    }
    hours[0] = { ...hours[0], temperature_2m: current.temperature_2m, wind_speed_10m: current.wind_speed_10m, wind_direction_10m: current.wind_direction_10m, weather_code: current.weather_code, now: true };
    if (!(this.#wide ? this.#tall : show('hours'))) this.#put('.hoursbox', '');
    else {
      this.#put('.hoursbox', `<div class="strip hours">${hours.slice(0, 48).map((h) => `<div class="hour"><span>${h.now ? 'Now' : clock.hour(h.time)}</span>${icon(skyIcon(h.weather_code, h.is_day))}
        <b>${deg(h.temperature_2m)}</b><span class="wet">${h.precipitation_probability >= 10 ? `${Math.round(h.precipitation_probability)}%` : ''}</span><span>${Math.round(h.wind_speed_10m)} ${compass(h.wind_direction_10m)}</span></div>`).join('')}</div>`);
    }
    if (!show('chart')) { this.#put('.chartbox', ''); return; }
    const parts = dayParts(hours, clock, this.#wide ? Math.min(48, hours.length) : 24);
    const part = parts.find((p) => p.name === this.#part) ?? parts[0];
    this.#put('.chartbox', `<div class="strip hours chips">${parts.map((p) => `<button type="button" data-part="${p.name}" aria-pressed="${p === part}">${p.name}</button>`).join('')}</div>
      <div class="chart">${this.#chart(hours.slice(part.start, part.end), clock)}</div>`);
    this.#bindChart(clock);
  }

  #chart(hours, clock) {
    const width = Math.max(260, this.#$('.chartbox').clientWidth || 340);
    const [height, left, right, top, bottom] = [this.#wide ? 190 : 220, 34, 14, 34, 66];
    const temps = hours.map((h) => h.temperature_2m);
    const min = Math.floor((Math.min(...temps) - 2) / 5) * 5;
    const max = Math.ceil((Math.max(...temps) + 2) / 5) * 5;
    const x = (i) => left + i / Math.max(1, hours.length - 1) * (width - left - right);
    const y = (t) => top + (max - t) / (max - min) * (height - top - bottom);
    const points = this.#points = hours.map((h, i) => ({ x: x(i), y: y(h.temperature_2m), h }));
    let line = `M${points[0].x.toFixed(1)},${points[0].y.toFixed(1)}`;
    points.slice(1).forEach((p, i) => {
      const [a, b, d] = [points[Math.max(0, i - 1)], points[i], points[Math.min(points.length - 1, i + 2)]];
      line += `C${[b.x + (p.x - a.x) / 6, b.y + (p.y - a.y) / 6, p.x - (d.x - b.x) / 6, p.y - (d.y - b.y) / 6, p.x, p.y].map((n) => n.toFixed(1)).join(',')}`;
    });
    const floor = height - 24;
    let marks = '';
    const step = max - min > 25 ? 10 : 5;
    for (let t = Math.ceil(min / step) * step; t <= max; t += step) {
      marks += `<line x1="${left}" x2="${width - right}" y1="${y(t)}" y2="${y(t)}" stroke="rgba(255,255,255,.08)"/><text x="${left - 8}" y="${y(t) + 4}" text-anchor="end">${t}°</text>`;
    }
    const each = Math.max(1, Math.ceil(hours.length / Math.max(6, Math.floor(width / 75))));
    points.forEach(({ x: px, y: py, h }, i) => {
      if (i && clock.hourNumber(h.time) === 0 && hours.length > 24) {
        marks += `<line x1="${px}" x2="${px}" y1="12" y2="${floor}" stroke="rgba(255,255,255,.2)" stroke-dasharray="3 4"/><text x="${px + 6}" y="16">${clock.day(h.time)}</text>`;
      }
      const tall = h.precipitation_probability / 100 * 36;
      if (tall >= 2) marks += `<rect x="${(px - 3).toFixed(1)}" y="${(floor - tall).toFixed(1)}" width="6" height="${tall.toFixed(1)}" rx="2" fill="#3b82f6"/>`;
      if (i % each === 0) {
        marks += `<text x="${px.toFixed(1)}" y="${height - 6}" text-anchor="${i ? 'middle' : 'start'}">${h.now ? 'Now' : clock.hour(h.time)}</text>`;
        // Wind is named by where it comes from; the arrow points where it goes.
        marks += `<path d="M0,-6L4.5,5L0,2.5L-4.5,5Z" fill="#fb923c" transform="translate(${px.toFixed(1)},${(py - 16).toFixed(1)}) rotate(${h.wind_direction_10m + 180})"/>`;
      }
    });
    const dot = hours[0].now ? `<circle cx="${points[0].x}" cy="${points[0].y}" r="4.5" fill="#22d3ee"/>` : '';
    return `<div class="read">${HINT}</div><svg viewBox="0 0 ${width} ${height}" height="${height}" role="img" aria-label="Temperature, wind and chance of rain">
      <defs><linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#22d3ee" stop-opacity=".3"/><stop offset="1" stop-color="#22d3ee" stop-opacity="0"/></linearGradient></defs>
      <path d="${line}L${points.at(-1).x},${floor}L${points[0].x},${floor}Z" fill="url(#fade)"/>${marks}
      <path d="${line}" fill="none" stroke="#22d3ee" stroke-width="2.5" stroke-linecap="round"/>${dot}
      <line class="cursor" y1="${top - 6}" y2="${floor}" stroke="#fff" stroke-opacity="0"/></svg>`;
  }

  #bindChart(clock) {
    const chart = this.#$('.chart');
    if (chart.bound) return;
    chart.bound = true;
    const read = (event) => {
      const left = chart.getBoundingClientRect().left;
      const near = this.#points.reduce((a, b) => (Math.abs(b.x + left - event.clientX) < Math.abs(a.x + left - event.clientX) ? b : a));
      const { h } = near;
      chart.querySelector('.read').textContent = `${h.now ? 'Now' : clock.hour(h.time)}: ${deg(h.temperature_2m)}, rain ${Math.round(h.precipitation_probability)}%, wind ${Math.round(h.wind_speed_10m)} ${compass(h.wind_direction_10m)}`;
      const cursor = chart.querySelector('.cursor');
      cursor.setAttribute('x1', near.x);
      cursor.setAttribute('x2', near.x);
      cursor.setAttribute('stroke-opacity', '.5');
    };
    chart.addEventListener('pointerdown', read);
    chart.addEventListener('pointermove', read);
    chart.addEventListener('pointerleave', (event) => {
      if (event.pointerType !== 'mouse') return;
      chart.querySelector('.read').textContent = HINT;
      chart.querySelector('.cursor').setAttribute('stroke-opacity', '0');
    });
  }

  #renderAlert() {
    const page = this.#$('.page');
    page.hidden = !this.#alert || !this.#data;
    if (page.hidden) return;
    const now = Date.now() / 1000;
    const clock = clocks(this.#data.tz);
    // An old notification may name an alert that has a newer wording by now.
    const a = this.#data.alerts.find((one) => one.id === this.#alert) ?? this.#data.alerts.find((one) => one.replaces.includes(this.#alert));
    const back = `<button type="button" class="back" data-do="back">${icon('arrow-left')}Weather</button>`;
    if (!a) {
      this.#put('.page', `${back}<div class="empty">This alert is over.</div>`);
      return;
    }
    const part = (title, text, kind = '') => (text ? `<section class="${kind}"><h2>${escape(title)}</h2><p>${escape(text)}</p></section>` : '');
    const nice = (title) => title[0] + title.slice(1).toLowerCase();
    this.#put('.page', `${back}<div class="hero ${escape(a.severity)}">${icon('alert')}<h1>${escape(a.event)}</h1><p>${escape(this.#when(a, now, clock))}</p></div>
      ${part('What to do', a.instruction?.replace(/\s*\n\s*/g, ' '), 'do')}
      ${alertParts(a.description).map((p) => part(p.title ? nice(p.title) : 'Details', p.text)).join('')}
      <section class="areas"><h2>Areas</h2><p>${escape(a.areas)}</p></section>
      <a class="official" href="${escape(a.url)}" target="_blank" rel="noopener noreferrer">Official NWS page ${icon('open-in-new')}</a>`);
  }

  // Map

  #startMap() {
    if (this.#map || !this.isConnected) return;
    const map = this.#map = new WeatherMap(this.#$('.map'), {
      place: this.#data.place,
      metric: this.#data.metric,
      getGrid: () => (this.#get ? this.#get('weather_pro/grid') : Promise.reject(new Error('signed out'))),
      onChange: () => this.#renderMapButtons(),
    });
    this.#mapAt = Date.now();
    // Without a signal the sheet still works; the next refresh tries the map again.
    map.start().then(() => map.resize()).catch(() => { if (this.#map === map) this.#map = null; });
  }

  #renderMapButtons() {
    const layers = this.#map?.layers ?? {};
    for (const button of this.#root.querySelectorAll('[data-layer]')) button.setAttribute('aria-pressed', Boolean(layers[button.dataset.layer]));
    this.#put('.play', `${icon(this.#map?.playing ? 'pause' : 'play')}${escape(this.#map?.radarLabel || 'Play radar')}`);
    const on = ['radar', 'temp', 'wind'].filter((name) => layers[name]).slice(0, this.#wide ? 3 : 2);
    this.#put('.legend', this.#map?.missing ? 'Map layer not available now' : `<span class="keys" style="padding:0">${on.map((name) => {
      const [from, to, colors] = LEGENDS[name];
      const ends = name === 'temp' && this.#data?.metric ? ['-15°', '38°'] : [from, to];
      return `<span class="key">${ends[0]}<i style="background:linear-gradient(90deg,${colors})"></i>${ends[1]}</span>`;
    }).join('')}</span>`);
  }

  // Touch

  #click(event) {
    const button = event.target.closest('button');
    if (!button) return;
    const { do: act, layer, tab, part, alert } = button.dataset;
    if (layer) this.#map?.toggle(layer);
    else if (tab) { this.#tab = tab; this.#render(); }
    else if (part) { this.#part = part; this.#render(); }
    else if (alert) { this.alert = alert; this.#$('.page').scrollTop = 0; this.#tell('alert-opened', alert); }
    else if (act === 'back') { this.alert = null; this.#tell('alert-closed'); }
    else if (act === 'reload') { this.#load(); this.#map?.refresh(); }
    else if (act === 'play') { if (this.#map?.playing) this.#map.pause(); else this.#map?.play(); this.#renderMapButtons(); }
    else if (act === 'in' || act === 'out') this.#map?.zoom(act === 'in' ? 1 : -1);
    else if (act === 'home') this.#map?.home();
  }

  #tell(name, detail) { this.dispatchEvent(new CustomEvent(name, { detail })); }

  #place(top = SNAPS[this.#snap] * this.clientHeight) {
    if (this.#dragging && arguments.length === 0) return;
    this.#shape();
    this.style.setProperty('--top', `${Math.round(top)}px`);
    this.#$('.mapbox').classList.toggle('low', this.#flat && top < 230);
    this.#$('.mapbox').classList.toggle('snug', this.#flat && top < 340);
    this.#map?.resize();
    if (this.#data && !arguments.length) { this.#$('.chartbox').shown = null; this.#render(); }
  }

  /** Picks the layout from the room there is, which in Home Assistant is less than the window. */
  #shape() {
    const [w, h] = [this.clientWidth, this.clientHeight];
    const wide = w >= 900 && h >= 560;
    this.#wide = wide;
    this.#tall = h >= 820;
    this.#flat = !wide && !(w >= 700 && h < 560);
    this.classList.toggle('wide', wide);
    this.classList.toggle('tall', wide && this.#tall);
    this.classList.toggle('side', !wide && !this.#flat);
    // On a desktop the hours leave the sheet and lie along the bottom.
    const dock = this.#$('.dock');
    const inSheet = Boolean(dock.closest('.sheet'));
    if (wide && inSheet) this.#$('.sheet').before(dock);
    else if (!wide && !inSheet) this.#$('.tabs').after(dock);
  }

  #flat = true; // the sheet lies over the map and can be dragged

  #bindHandle() {
    const handle = this.#$('.handle');
    let from = null;
    handle.addEventListener('pointerdown', (event) => {
      from = { y: event.clientY, top: SNAPS[this.#snap] * this.clientHeight, moved: false };
      handle.setPointerCapture(event.pointerId);
    });
    handle.addEventListener('pointermove', (event) => {
      if (!from) return;
      const moved = event.clientY - from.y;
      if (!from.moved && Math.abs(moved) < 6) return;
      from.moved = this.#dragging = true;
      this.#place(Math.min(Math.max(from.top + moved, this.clientHeight * 0.12), this.clientHeight * 0.88));
    });
    const end = () => {
      if (!from) return;
      const share = this.#$('.sheet').offsetTop / this.clientHeight;
      if (from.moved) this.#snap = SNAPS.reduce((best, s, i) => (Math.abs(s - share) < Math.abs(SNAPS[best] - share) ? i : best), 0);
      this.#dragging = false;
      this.#glide();
      // A tap is handled by `click`, so that a keyboard works too.
      this.#dragged = from.moved;
      from = null;
    };
    handle.addEventListener('pointerup', end);
    handle.addEventListener('pointercancel', end);
    handle.addEventListener('click', () => {
      if (!this.#dragged) { this.#snap = this.#snap === 2 ? 1 : 2; this.#glide(); }
      this.#dragged = false;
    });
  }

  #dragged = false;

  #glide() {
    this.classList.add('slide');
    this.#place(SNAPS[this.#snap] * this.clientHeight);
    setTimeout(() => { this.classList.remove('slide'); this.#map?.resize(); }, 280);
  }
}

if (!customElements.get('weather-pro-app')) customElements.define('weather-pro-app', WeatherProApp);
