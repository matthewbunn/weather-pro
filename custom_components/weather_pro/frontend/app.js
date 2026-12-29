// Weather Pro: a map with a sheet of weather over it. Used in Home Assistant's menu and on the home screen.
// Whoever shows it sets `get`, a function (path, method, body) for /api/<path>, and may set `alert`, an alert's id,
// or `section`, 'weather' or 'driving'.
import { icon } from './icons.js';
import { WeatherMap } from './map.js';
import {
  airWords, alertParts, clocks, compass, dayLine, dayParts, escape, hoursOf, houseWords, iceWords, nowWords, rainBars, seenWords, skyIcon,
  skyWords, snowDays, snowWords, soonWords, until, uvWords, wetWords,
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

// What people can drive: icon, name, and how to tell.
const KINDS = {
  car: ['car', 'Front- or rear-wheel drive', 'Most cars. Not sure? Pick this one'],
  awd: ['car', 'All-wheel drive', 'It sends power to all four wheels by itself'],
  '4x4_part': ['truck', '4x4 you switch on', '2WD and 4WD, without a center lock'],
  '4x4_center': ['truck', '4x4 with a center lock', 'You can lock and unlock the center differential'],
  tall: ['van', 'Van, camper or trailer', 'Tall or towing, so wind counts more'],
  motorcycle: ['motorbike', 'Motorcycle or scooter', 'Wet roads, cold and wind count much more'],
};
const ride = (kind) => icon((KINDS[kind] ?? KINDS.car)[0]);
const LEVELS = ['good', 'care', 'no'];
const VERDICTS = ['Good', 'Care', 'Don’t'];
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const WAYS = { out: ['briefcase', 'To work'], back: ['home', 'Way home'] };

const HINT = matchMedia('(hover: hover)').matches ? 'Point at the chart to read it' : 'Touch the chart to read it';
const tile = (name, value, more = '') => `<div class="tile"><small>${name}</small><b>${value} <small>${more}</small></b></div>`;
const deg = (value) => (value == null ? '–' : `${Math.round(value)}°`);

const STYLE = `
:host { display: block; position: relative; overflow: hidden; background: #0b1220; color: #e8edf5; -webkit-text-size-adjust: 100%;
  font-family: -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif; --side: max(16px, env(safe-area-inset-left)); --muted: #a3b0c2;
  --nav: calc(56px + env(safe-area-inset-bottom)); }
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
.time { margin: 0 calc(var(--side) + 60px) 0 var(--side); height: 44px; display: flex; align-items: center; pointer-events: auto; }
.time input { -webkit-appearance: none; appearance: none; width: 100%; height: 44px; margin: 0; background: none; cursor: pointer; touch-action: none; }
.time input::-webkit-slider-runnable-track { height: 6px; border-radius: 3px; background: linear-gradient(90deg, #cbd5e1 var(--now), #fbbf24 var(--now)); box-shadow: 0 0 6px rgba(0, 0, 0, .7); }
.time input::-moz-range-track { height: 6px; border-radius: 3px; background: linear-gradient(90deg, #cbd5e1 var(--now), #fbbf24 var(--now)); }
.time input::-webkit-slider-thumb { -webkit-appearance: none; width: 22px; height: 22px; margin-top: -8px; border-radius: 50%; background: #fff; box-shadow: 0 1px 6px rgba(0, 0, 0, .7); }
.time input::-moz-range-thumb { width: 22px; height: 22px; border: 0; border-radius: 50%; background: #fff; }
.time input:focus-visible { outline: 2px solid #67e8f9; border-radius: 12px; }
.play.coming { color: #fcd34d; border-color: rgba(251, 191, 36, .7); }
.credit { margin-left: auto; font-size: 9px; color: rgba(255, 255, 255, .75); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.low .lower, .low .zoom, .snug [data-do=in], .snug [data-do=out] { display: none; }

.sheet { position: absolute; inset: var(--top) 0 var(--nav); z-index: 2; display: flex; flex-direction: column; border-radius: 22px 22px 0 0; border-top: 1px solid rgba(255, 255, 255, .12);
  background: linear-gradient(180deg, #131c2e, #0d1422 40%); box-shadow: 0 -8px 30px rgba(0, 0, 0, .4); }
:host(.slide) .sheet, :host(.slide) .mapbox { transition: inset .25s ease, height .25s ease; }
.handle { flex: none; width: 100%; height: 26px; display: grid; place-items: center; touch-action: none; cursor: grab; }
.handle::after { content: ''; width: 40px; height: 5px; border-radius: 3px; background: rgba(255, 255, 255, .3); }
.scroll { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 var(--side) 20px; }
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
.line { margin: 10px 0 0; font-size: 15px; line-height: 1.4; color: #cffafe; }
.house { display: flex; align-items: center; gap: 12px; margin-top: 12px; padding: 10px 12px; border-radius: 14px; background: rgba(56, 189, 248, .16); border: 1px solid rgba(56, 189, 248, .55); }
.house .icon { color: #7dd3fc; }
.house b { display: block; font-size: 15px; }
.house span span { font-size: 13px; color: #cdd7e4; }
.card { margin-top: 12px; padding: 12px; border-radius: 14px; background: rgba(255, 255, 255, .06); }
.card header { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; font-weight: 600; color: var(--muted); }
.bars { display: flex; align-items: flex-end; gap: 4px; height: 56px; margin-top: 8px; border-bottom: 1px solid rgba(255, 255, 255, .2); }
.bars i { flex: 1; border-radius: 3px 3px 0 0; background: #38bdf8; }
.ends { display: flex; justify-content: space-between; margin-top: 5px; font-size: 12px; color: var(--muted); }
.fall { display: flex; gap: 6px; margin-top: 8px; }
.fall div { flex: 1; min-width: 0; text-align: center; font-size: 12px; color: var(--muted); }
.fall b { display: block; font-size: 15px; color: #fff; white-space: nowrap; }
.fall span { display: flex; align-items: flex-end; height: 40px; margin: 4px 0; }
.fall i { width: 100%; max-width: 34px; margin: 0 auto; min-height: 1px; border-radius: 4px 4px 0 0; background: linear-gradient(#f0f9ff, #7dd3fc); }
.icy { margin: 8px 0 0; font-size: 13px; color: #fcd34d; }
.good { --tone: #4ade80; } .care { --tone: #fbbf24; } .no { --tone: #f87171; }
.ride { display: grid; grid-template-columns: 28px 1fr 18px; gap: 2px 12px; align-items: center; width: 100%; padding: 14px; text-align: left; }
.ride > .icon:first-child { width: 28px; height: 28px; color: var(--tone); }
.ride > .icon:last-child { width: 18px; height: 18px; opacity: .6; }
.ride small { display: block; font-size: 13px; color: var(--muted); }
.ride b { display: block; font-size: 17px; color: var(--tone); }
.ride span span { font-size: 13px; color: #cdd7e4; }
.ride .outlook { grid-column: 1 / -1; margin-top: 8px; }
.ride .day-long { grid-column: 1 / -1; display: flex; justify-content: space-between; color: var(--muted); }
.outlook { display: flex; align-items: flex-end; gap: 2px; height: 22px; }
.outlook i { flex: 1; border-radius: 2px; background: var(--tone); }
.outlook .good { height: 100%; } .outlook .care { height: 60%; } .outlook .no { height: 25%; }
.outlook.big { height: 44px; margin-top: 10px; }
.times { display: flex; margin-top: 5px; font-size: 12px; color: var(--muted); }
.times span { flex: 1; white-space: nowrap; }
.gear { display: inline-block; padding: 6px 12px; border-radius: 10px; background: rgba(255, 255, 255, .14); font-size: 20px; font-weight: 700; }
.gear small { font-size: 14px; font-weight: 500; }
/* The way to work and back, the week, and the tips. */
.road h2 { margin: 26px 0 0; font-size: 19px; }
.trip { display: grid; grid-template-columns: 24px 1fr auto 24px; gap: 2px 10px; align-items: center; margin-top: 14px; }
.trip > .icon:first-child { color: #67e8f9; }
.trip b { font-size: 16px; } .trip small { font-size: 13px; color: var(--muted); }
.trip ul { grid-column: 2 / -1; margin: 0; padding: 0; list-style: none; font-size: 14px; line-height: 1.4; color: #fcd34d; }
.plan h3 { margin: 4px 0 2px; font-size: 22px; color: var(--tone); }
.plan p { margin: 0; font-size: 15px; line-height: 1.4; color: #dbe4f0; }
.grid { display: grid; gap: 6px; align-items: center; margin-top: 12px; }
.grid > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; }
.grid > small { text-align: center; font-size: 12px; color: var(--muted); }
.grid i { height: 30px; border-radius: 8px; display: grid; place-items: center; font: 700 14px/1 system-ui; color: #0b1220; background: var(--tone); }
.grid i.guess { opacity: .55; }
.grid p { grid-column: 1 / -1; margin: -2px 0 6px; font-size: 13px; line-height: 1.35; color: var(--muted); }
.grid.days p { margin: 6px 0 -2px; font-size: 14px; color: #fff; }
.best { margin: 10px 0 0; font-size: 15px; color: #cffafe; }
.tip { display: flex; gap: 14px; align-items: flex-start; }
.tip .icon { width: 26px; height: 26px; color: #67e8f9; }
.tip b { display: block; font-size: 16px; } .tip span span { font-size: 14px; line-height: 1.4; color: #cdd7e4; }
.small { height: 44px; padding: 0 4px; font-size: 14px; font-weight: 600; color: #67e8f9; }
.pick { display: grid; grid-template-columns: repeat(7, 1fr); gap: 5px; margin-top: 8px; }
.pick label { position: relative; }
.pick input { position: absolute; opacity: 0; inset: 0; width: 100%; height: 100%; margin: 0; }
.pick span { height: 46px; display: grid; place-items: center; border-radius: 12px; font-size: 13px; font-weight: 600; background: rgba(255, 255, 255, .08); }
.pick :checked + span { background: #67e8f9; color: #082f36; }
.pick :focus-visible + span { outline: 2px solid #fff; outline-offset: 2px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.page form :is(select, input[type=time]) { width: 100%; min-width: 0; height: 50px; margin-top: 8px; padding: 0 12px; border-radius: 12px; border: 1px solid rgba(255, 255, 255, .25);
  background: #1a2436; color: #fff; font: inherit; font-size: 17px; color-scheme: dark; }
.hint { font-size: 13px !important; color: var(--muted); }
.road h1 { margin: 8px 0 0; font-size: 28px; }
.where { margin: 2px 0 0; font-size: 14px; color: var(--muted); }
.state { display: flex; align-items: center; gap: 14px; }
.state .icon { width: 28px; height: 28px; color: #67e8f9; }
.state small { display: block; font-size: 13px; color: var(--muted); }
.road .empty b { font-size: 20px; color: #fff; }
.road .official { width: 100%; font-size: 16px; }
.nav { position: absolute; z-index: 6; left: 0; right: 0; bottom: 0; height: var(--nav); padding-bottom: env(safe-area-inset-bottom); display: flex; background: #101828; border-top: 1px solid rgba(255, 255, 255, .14); }
.nav button { flex: 1; display: grid; place-content: center; justify-items: center; gap: 2px; font-size: 12px; font-weight: 600; color: var(--muted); }
.nav button[aria-current] { color: #67e8f9; }
.nav span { position: relative; }
.nav i { position: absolute; top: -2px; right: -7px; width: 10px; height: 10px; border-radius: 50%; border: 2px solid #101828; box-sizing: content-box; background: var(--tone); }
form h1 { margin: 6px 0 0; font-size: 26px; }
form input[type=text] { width: 100%; height: 50px; margin-top: 6px; padding: 0 14px; border-radius: 12px; border: 1px solid rgba(255, 255, 255, .25); background: rgba(255, 255, 255, .06); color: #fff; font: inherit; font-size: 17px; }
.kinds { display: grid; gap: 8px; margin-top: 8px; }
.kinds label { display: grid; grid-template-columns: 28px 1fr; gap: 14px; align-items: center; min-height: 60px; padding: 8px 14px; border-radius: 14px; border: 2px solid rgba(255, 255, 255, .12); background: rgba(255, 255, 255, .04); cursor: pointer; }
.kinds label:has(:checked) { border-color: #67e8f9; background: rgba(103, 232, 249, .12); }
.kinds label:has(:focus-visible) { outline: 2px solid #67e8f9; outline-offset: 2px; }
.kinds input { position: absolute; opacity: 0; pointer-events: none; }
.kinds .icon { width: 28px; height: 28px; }
.kinds b { display: block; font-size: 16px; }
.kinds span span { font-size: 13px; color: var(--muted); }
form .official { width: 100%; font-size: 16px; }
form .official:disabled { opacity: .5; }
.plain { width: 100%; min-height: 48px; margin-top: 10px; font-weight: 600; color: #fca5a5; }
.change { width: 100%; min-height: 48px; margin-top: 18px; border-radius: 24px; border: 1px solid rgba(255, 255, 255, .25); font-weight: 600; }
.wrong { color: #fca5a5; }
.whys { display: grid; gap: 10px; margin-top: 8px; }
.whys div { padding: 10px 14px; border-radius: 12px; border-left: 4px solid var(--tone); background: rgba(255, 255, 255, .06); font-size: 15px; line-height: 1.4; color: #cdd7e4; }
.whys b { display: block; font-size: 17px; color: #fff; }
.key-row { display: flex; gap: 16px; margin-top: 10px; font-size: 13px; color: var(--muted); }
.key-row span::before { content: ''; display: inline-block; width: 10px; height: 10px; margin-right: 6px; border-radius: 3px; background: var(--tone); }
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
.day { width: 100%; text-align: left; display: grid; grid-template-columns: 70px 24px 44px 36px 1fr 36px 16px; align-items: center; gap: 8px; min-height: 48px; font-size: 15px; border-bottom: 1px solid rgba(255, 255, 255, .07); }
.day .icon:last-child { width: 16px; height: 16px; opacity: .6; }
.day .wet small { display: block; font-size: 12px; color: #f0f9ff; }
.day .low-t { color: var(--muted); text-align: right; }
.range { height: 6px; border-radius: 3px; background: rgba(255, 255, 255, .1); position: relative; }
.range i { position: absolute; inset: 0 var(--r) 0 var(--l); border-radius: 3px; background: linear-gradient(90deg, #38bdf8, #fbbf24); }
.foot { margin-top: 18px; font-size: 12px; color: var(--muted); display: flex; align-items: center; justify-content: space-between; }
.foot button { height: 44px; display: flex; gap: 6px; align-items: center; }
.foot .icon { width: 18px; height: 18px; }
.empty { padding: 32px 0; text-align: center; color: var(--muted); line-height: 1.5; }

.page, .road { position: absolute; inset: 0 0 var(--nav); z-index: 5; overflow-y: auto; background: #0d1422; padding: calc(var(--inset-top, 0px) + 6px) var(--side) 24px; }
.page { animation: in .2s ease; }
.road { z-index: 4; }
@keyframes in { from { transform: translateX(24px); opacity: 0; } }
.back { height: 48px; display: flex; align-items: center; gap: 8px; font-weight: 600; }
.hero { padding: 16px; border-radius: 18px; background: color-mix(in srgb, var(--tone) 22%, #0d1422); border: 1px solid color-mix(in srgb, var(--tone) 60%, transparent); }
.hero .icon { width: 32px; height: 32px; color: var(--tone); }
.hero h1 { margin: 8px 0 4px; font-size: 26px; }
.hero p { margin: 0; color: #dbe4f0; }
.daytop { display: flex; align-items: center; gap: 14px; }
.daytop > .icon { width: 52px; height: 52px; }
.daytop h1 { margin: 0; font-size: 26px; }
.daytop p { margin: 2px 0 0; color: #cdd7e4; }
.page .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(100px, 1fr)); }
.page .tile { min-width: 0; }
.page section { margin-top: 18px; }
.page section p { margin: 4px 0 0; font-size: 16px; line-height: 1.5; }
h2 { margin: 0; }
.page section.do { padding: 14px; border-radius: 14px; background: rgba(103, 232, 249, .1); }
.official { margin-top: 22px; min-height: 50px; display: flex; align-items: center; justify-content: center; gap: 8px; border-radius: 25px; background: #67e8f9; color: #082f36; font-weight: 700; text-decoration: none; }
.areas { color: var(--muted); }

/* A phone on its side: the map and the sheet next to each other. */
:host(.side) .mapbox { height: auto; bottom: 0; right: 380px; }
:host(.side) .sheet { inset: 0 0 var(--nav) auto; width: 380px; border-radius: 0; border-top: 0; padding-top: 10px; }
:host(.side) :is(.page, .road, .nav) { left: auto; width: 380px; }
:host(.side) .handle, :host(.wide) .handle { display: none; }

/* A desktop: the map, everything about now and the days on the right, the hours along the bottom. */
:host(.wide) { --side: 20px; --panel: clamp(360px, 30%, 460px); --dock: 262px; }
:host(.wide.tall) { --dock: 404px; }
:host(.wide) .mapbox { height: auto; right: var(--panel); bottom: var(--dock); }
:host(.wide) .sheet { inset: 0 0 var(--nav) auto; width: var(--panel); border-radius: 0; border-top: 0; border-left: 1px solid rgba(255, 255, 255, .1); padding-top: 18px; }
:host(.wide) :is(.page, .road, .nav) { left: auto; width: var(--panel); }
:host(.wide) .nav { border-left: 1px solid rgba(255, 255, 255, .1); }
:host(.wide) .dock { position: absolute; left: 0; right: var(--panel); bottom: 0; height: var(--dock); z-index: 2; padding: 0 20px; overflow: hidden;
  background: #101828; border-top: 1px solid rgba(255, 255, 255, .1); }
:host(.wide) .tabs { display: none; }
:host(.wide) .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(118px, 1fr)); margin: 12px 0 0; padding: 0; }
:host(.wide) .tile { min-width: 0; }
:host(.wide) .daysbox { margin-top: 12px; }
/* The days stay in sight when snow, rain and warnings need room above them. */
:host(.wide) .scroll { display: flex; flex-direction: column; }
:host(.wide) .scroll > * { flex: none; }
:host(.wide) .scroll > .tiles { order: 1; }
:host(.wide) .scroll > .foot { order: 2; }
:host(.wide) .degrees { font-size: 84px; }
:host(.wide) .sky { font-size: 20px; }
:host(.wide) .lower { bottom: 12px; }
:host(.wide) .zoom { bottom: 24px; }
:host(.wide) .credit { margin-right: 60px; font-size: 11px; }
:host(.wide) .chart { margin-top: 0; cursor: crosshair; }
:host(.wide) .chartbox .read { position: absolute; right: 0; top: -38px; }
:host(.wide) .hoursbox .strip { scrollbar-width: thin; scrollbar-color: rgba(255, 255, 255, .3) transparent; padding-bottom: 8px; margin-top: 4px; }
:host(.wide) .hoursbox .strip::-webkit-scrollbar { display: block; height: 6px; }
:host(.wide) .hoursbox .strip::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, .3); border-radius: 3px; }

@media (hover: hover) {
  .glass:hover, .nav button:hover, .ride:hover, .chips button:hover, .tabs button:hover, .foot button:hover, .back:hover { filter: brightness(1.35); }
  .layers button[aria-pressed=true]:hover, .official:hover { filter: brightness(1.1); }
  .day:hover { background: rgba(255, 255, 255, .05); }
  .alert:hover { background: color-mix(in srgb, var(--tone) 30%, #0d1422); }
}
@media (prefers-reduced-motion: reduce) { .page { animation: none; } :host(.slide) .sheet, :host(.slide) .mapbox { transition: none; } }
`;

class WeatherProApp extends HTMLElement {
  #root; #get = null; #data = null; #failed = false; #map = null; #timer = 0; #tab = 'chart'; #part = ''; #wide = false; #tall = false;
  #alert = null; #day = null; #ride = null; #form = null; #section = 'weather'; #snap = 1; #dragging = false; #size; #asking = null; #soon = 0;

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
          <button type="button" class="glass" data-do="home" aria-label="Back to where you are">${icon('crosshairs-gps')}</button></div>
        <div class="lower"><div class="time"><input type="range" min="0" step="1" aria-label="Radar time"></div><div class="layers">${LAYERS.map(([id, name]) =>
          `<button type="button" class="glass" data-layer="${id}">${name}</button>`).join('')}</div>
          <div class="keys"><span class="legend"></span><span class="credit">NEXRAD/IEM · Esri · Open-Meteo</span></div></div>
      </div>
      <div class="sheet"><button type="button" class="handle" aria-label="Resize the map"></button>
        <div class="scroll"><div class="head"></div><div class="alerts"></div><div class="housebox"></div><div class="rainbox"></div><div class="snowbox"></div><div class="strip tiles"></div>
          <div class="tabs" role="tablist">${[['chart', 'Chart'], ['hours', 'Hourly'], ['days', '8 days']].map(([id, name]) =>
            `<button type="button" role="tab" data-tab="${id}">${name}</button>`).join('')}</div>
          <div class="dock"><div class="chartbox"></div><div class="hoursbox"></div></div><div class="daysbox"></div><div class="foot"></div></div></div>
      <div class="road" hidden></div><div class="page" hidden></div><nav class="nav" aria-label="Sections"></nav>`;
    this.#root.addEventListener('click', (event) => this.#click(event));
    this.#$('.time input').addEventListener('input', (event) => this.#map?.show(this.#map.steps[event.target.value]));
    // A mouse wheel only turns up and down, and these lists run sideways.
    this.#root.addEventListener('wheel', (event) => {
      const strip = event.target.closest('.strip');
      if (!strip || !event.deltaY || event.deltaX || strip.scrollWidth <= strip.clientWidth) return;
      event.preventDefault();
      strip.scrollLeft += event.deltaY;
    }, { passive: false });
    this.#root.addEventListener('submit', (event) => { event.preventDefault(); this.#save(event.target); });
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
    if (event.key !== 'Escape') return;
    if (this.#alert) { this.alert = null; this.#tell('alert-closed'); } else if (this.#day || this.#form || this.#ride) this.#back();
  };

  #wake = () => {
    if (document.hidden) return;
    // A phone that wakes up often has no network for a moment.
    clearTimeout(this.#soon);
    this.#soon = setTimeout(() => { this.#load(); this.#map?.now(); this.#map?.refresh(); }, 300);
  };

  set get(get) { this.#get = get; this.#load(); }

  /** The id of the alert to show in full, or null for the weather. */
  set alert(id) {
    if (id === this.#alert) return;
    this.#alert = id;
    this.#day = this.#ride = this.#form = null;
    this.#renderPage();
  }

  /** 'weather' or 'driving'. */
  set section(name) {
    if (name === this.#section) return;
    this.#section = name;
    this.#day = this.#ride = this.#form = null;
    this.#$('.road').scrollTop = 0;
    if (this.isConnected) this.#render();
    this.#renderPage();
  }

  #go(name) {
    this.#alert = this.#day = this.#ride = this.#form = null;
    this.section = name;
    this.#renderPage();
    this.#$(`[data-section=${name}]`)?.focus({ preventScroll: true });
    this.#tell('section-opened', name);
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
      this.#renderDrive(false);
      this.#renderMapButtons();
      return;
    }
    const now = Date.now() / 1000;
    const { current: c, metric } = data;
    const clock = clocks(data.tz);
    const today = data.daily.find((day) => clock.date(day.time) === clock.date(now)) ?? data.daily[0];
    const age = now - data.updated;
    const stale = age > STALE_SECONDS;
    const line = stale ? '' : dayLine(data, now, clock);
    const seen = seenWords(data.place, now);
    this.#$('.place').textContent = data.place.name;
    this.#put('.head', `<div class="now"><div class="degrees">${deg(c.temperature_2m)}</div><div>
      <div class="sky">${escape(nowWords(c, metric))}</div>
      <div class="sub">${escape(stale ? `Read ${until(data.updated, now, clock)}` : soonWords(data.minutely, now, metric, c.temperature_2m))}</div>
      <div class="sub">High ${deg(today.temperature_2m_max)} · Low ${deg(today.temperature_2m_min)} · Feels ${deg(c.apparent_temperature)}</div></div></div>
      ${line ? `<p class="line">${escape(line)}</p>` : ''}
      ${stale || this.#failed ? `<button type="button" class="note" data-do="reload">${icon('refresh')}${stale ? 'This is old weather.' : 'No connection just now.'} Tap to try again.</button>` : ''}
      ${seen ? `<div class="${seen.old ? 'note' : 'sub'}">${seen.old ? icon('crosshairs-gps') : ''}Your phone was here ${escape(seen.text)} ago.${seen.old ? ' You may have moved since.' : ''}</div>` : ''}
      ${data.alerts_ok ? '' : `<div class="note">${icon('alert')}Alerts can’t be checked right now.</div>`}`);
    const live = this.#liveAlerts();
    this.#put('.alerts', live.map((a) => `<button type="button" class="alert ${escape(a.severity)}" data-alert="${escape(a.id)}">${icon('alert')}
      <span><b>${escape(a.event)}</b><span>${escape(this.#when(a, now, clock))}</span></span>${icon('chevron-right')}</button>`).join(''));
    this.#renderExtras(now, clock, stale);
    this.#renderDrive(stale);
    const speed = metric ? 'km/h' : 'mph';
    const sun = [today.sunrise, today.sunset, data.daily[data.daily.indexOf(today) + 1]?.sunrise].find((time) => time > now);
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
    this.#renderPage();
    this.#startMap();
    this.#renderMapButtons();
  }

  #renderExtras(now, clock, stale) {
    const { house, metric, minutely, current } = this.#data;
    const kind = wetWords(current.temperature_2m, metric);
    let box = '';
    // Kept weather may name a window that was closed long ago.
    if (house && !stale && !this.#failed) {
      const { when, what } = houseWords(house, kind, this.#data.place.home !== false);
      box = `<div class="house">${icon('window-open')}<span><b>${escape(what)}</b><span>${escape(when)}</span></span></div>`;
    }
    this.#put('.housebox', box);
    const bars = stale ? null : rainBars(minutely, now, metric);
    this.#put('.rainbox', bars ? `<div class="card"><header><span>${kind}, next 2 hours</span></header>
      <div class="bars" role="img" aria-label="${escape(soonWords(minutely, now, metric, current.temperature_2m))}">${bars.map((b) => `<i style="height:${Math.round(b.share * 100)}%"></i>`).join('')}</div>
      <div class="ends"><span>Now</span><span>${clock.time(bars[Math.floor(bars.length / 2)].time)}</span><span>${clock.time(bars.at(-1).time + 900)}</span></div></div>` : '');
    const falls = snowDays(this.#data, now);
    const last = falls.findLastIndex((f) => snowWords(f.snow, metric) || iceWords(f.ice, metric));
    if (last < 0) { this.#put('.snowbox', ''); return; }
    const shown = falls.slice(0, Math.max(last + 1, 3));
    const most = Math.max(...shown.map((f) => f.snow), metric ? 5 : 2);
    const ice = shown.filter((f) => iceWords(f.ice, metric));
    const total = snowWords(shown.reduce((sum, f) => sum + f.snow, 0), metric);
    const name = (f) => (f === falls[0] ? 'Today' : clock.weekday(f.day.time));
    this.#put('.snowbox', `<div class="card"><header><span>Snow still to come</span><span>${total ? `${total} in all` : ''}</span></header>
      <div class="fall">${shown.map((f) => `<div><b>${snowWords(f.snow, metric) || '–'}</b><span><i style="height:${Math.round(f.snow / most * 100)}%"></i></span>${name(f)}</div>`).join('')}</div>
      ${ice.length ? `<p class="icy">Ice: ${ice.map((f) => `${name(f)} ${iceWords(f.ice, metric)}`).join(', ')}</p>` : ''}</div>`);
  }

  /** The bars say it twice, in color and in height, for who can't tell the colors apart. */
  #outlook(hours, big = '') {
    return `<div class="outlook ${big}" aria-hidden="true">${hours.map((h) => `<i class="${LEVELS[h.level]}"></i>`).join('')}</div>`;
  }

  #renderDrive(stale) {
    const { driving, place } = this.#data ?? {};
    // Old weather must not send anybody out.
    const known = driving && !stale && !this.#failed;
    const rides = driving?.vehicles ?? [];
    const worst = known ? Math.max(0, ...rides.map((v) => v.level)) : 0;
    this.#put('.nav', [['weather', 'weather-partly-cloudy', 'Weather'], ['driving', 'road', 'Driving']].map(([id, image, name]) =>
      `<button type="button" data-section="${id}"${this.#section === id ? ' aria-current="page"' : ''}><span>${icon(image)}${id === 'driving' && worst ? `<i class="${LEVELS[worst]}" title="${worst === 2 ? 'Not a good time for a vehicle of yours' : 'Take care'}"></i>` : ''}</span>${name}</button>`).join(''));
    this.#$('.road').hidden = this.#section !== 'driving';
    const { commute, tz } = this.#data ?? {};
    const add = `<button type="button" class="official" data-do="add">${icon('plus')}Add a vehicle</button>`;
    const top = `<h1>Driving</h1><p class="where">${escape(place?.name)}</p>`;
    if (!place) { this.#put('.road', `<h1>Driving</h1><div class="empty">${this.#failed ? 'The weather could not be read.<br>Trying again by itself.' : 'Reading the weather…'}</div>`); return; }
    if (!known) {
      this.#put('.road', `${top}<div class="empty">${this.#failed ? 'No connection just now.' : 'The weather is too old for advice.'}<br>Trying again by itself.</div>${this.#failed ? '' : add}`);
      return;
    }
    const state = `<div class="card state">${icon('road')}<span><small>Road now</small><b>${escape(driving.road_words)}</b></span></div>`;
    if (!rides.length) {
      this.#put('.road', `${top}${state}<div class="empty"><b>What do you drive?</b><br>Add it, and see here if the road suits it.</div>${add}${this.#commute(commute, tz)}${this.#tips(driving.tips)}`);
      return;
    }
    this.#put('.road', `${top}${state}
      ${rides.map((v) => `<button type="button" class="card ride ${LEVELS[v.level]}" data-ride="${escape(v.id)}">${ride(v.kind)}
        <span><small>${escape(v.name)}${v.mode ? ` · ${escape(v.mode.name)}` : ''}</small><b>${escape(v.verdict)}</b><span>${escape(v.reasons[0] ? `${v.reasons[0].words}. ${v.change}` : v.change)}</span></span>
        ${icon('chevron-right')}${this.#outlook(v.hours.slice(0, 24))}<span class="day-long"><span>Now</span><span>24 hours</span></span></button>`).join('')}
      <div class="key-row"><span class="good">Good</span><span class="care">Care</span><span class="no">Don’t</span></div>
      ${this.#commute(commute, tz)}${this.#week(driving.week)}${this.#tips(driving.tips)}${add}`);
  }

  /** A row of cells for each vehicle. The sign says it again for who can't tell the colors apart. */
  #cells(days) {
    return days.map((d) => `<i class="${LEVELS[d.level]}${d.sure === false ? ' guess' : ''}" role="img" aria-label="${escape(`${d.name}: ${VERDICTS[d.level]}`)}">${['✓', '!', '✕'][d.level]}</i>`).join('');
  }

  #commute(commute, tz) {
    if (!commute) return '';
    const { mine, plan, place } = commute;
    if (!mine) {
      return `<h2>Commute</h2><div class="card plan"><p>Say when you leave and come back, and see what to take before you go.</p></div>
        <button type="button" class="official" data-do="commute">${icon('briefcase')}Set your commute</button>`;
    }
    const change = '<button type="button" class="small" data-do="commute">Change commute</button>';
    if (!plan) return `<h2>Commute</h2><div class="card plan"><p>No forecast for your next commute yet.</p></div>${change}`;
    const clock = clocks(tz);
    const ways = plan.trips.map((t) => t.way);
    return `<h2>Commute</h2><div class="card plan ${LEVELS[plan.level]}"><header><span>${escape(plan.day)}${place ? ` · ${escape(place)}` : ''}</span>${plan.sure ? '' : '<span>Can still change</span>'}</header>
      <h3>${escape(plan.title)}</h3><p>${escape(plan.why)}.</p>
      ${plan.trips.map((t) => `<div class="trip">${icon(WAYS[t.way][0])}<span><b>${WAYS[t.way][1]}</b> <small>${escape(clock.time(t.start))}${t.extra ? ` · allow ${t.extra} min extra` : ''}</small></span><b>${deg(t.temperature)}</b><span title="${escape(skyWords(t.code))}">${icon(skyIcon(t.code, t.day))}</span>
        ${t.notes.length ? `<ul>${t.notes.map((n) => `<li>${escape(n)}</li>`).join('')}</ul>` : ''}</div>`).join('')}
      ${plan.vehicles.length ? `<div class="grid" style="grid-template-columns:minmax(0,1fr) repeat(${ways.length},64px)"><span></span>${ways.map((w) => `<small>${w === 'out' ? 'There' : 'Back'}</small>`).join('')}
        ${plan.vehicles.map((v, i) => {
          const why = (one) => [one.words, ...new Set(one.ways.map((w) => w.better).filter(Boolean))].join('. ');
          // The same reason once is enough.
          const said = plan.vehicles.slice(0, i).some((one) => why(one) === why(v));
          return `<span>${escape(v.name)}</span>${this.#cells(v.ways.map((w) => ({ name: WAYS[w.way][1], level: w.level })))}${v.level && !said ? `<p>${escape(why(v))}.</p>` : ''}`;
        }).join('')}</div>` : ''}</div>${change}`;
  }

  #week(week) {
    if (!week) return '';
    const { days, vehicles, best } = week;
    return `<h2>Week ahead</h2>${best ? `<p class="best">${escape(best)}</p>` : ''}<div class="card">
      <div class="grid days" style="grid-template-columns:repeat(${days.length},minmax(0,1fr));margin:0">${days.map((d) => `<small>${escape(d.name)}</small>`).join('')}
      ${vehicles.map((v) => `<p>${escape(v.name)}</p>${this.#cells(v.days.map((d, i) => ({ ...days[i], level: d.level })))}`).join('')}</div></div>
      ${days.some((d) => !d.sure) ? '<p class="where">Faded days are less certain. Tap a vehicle for the reasons.</p>' : ''}`;
  }

  #tips(tips) {
    if (!tips?.length) return '';
    return `<h2>Tips</h2>${tips.map((t) => `<div class="card tip">${icon(t.icon)}<span><b>${escape(t.title)}</b><span>${escape(t.text)}</span></span></div>`).join('')}`;
  }

  #openRide(id) {
    this.#ride = id;
    this.#form = null;
    this.#renderPage();
    this.#$('.page').scrollTop = 0;
  }

  #back() {
    if (this.#form) this.#form = null;
    else this.#ride = this.#day = null;
    this.#renderPage();
  }

  /** The questions for a new vehicle, or for the one with this id. */
  #openForm(id = null) {
    this.#form = { id };
    this.#$('.page').shown = null; // start clean, also after the same form was used before
    this.#renderPage();
    this.#$('.page').scrollTop = 0;
  }

  #openCommute() {
    this.#openForm();
    this.#form.commute = true;
    this.#renderPage();
  }

  #renderCommute() {
    const { mine, places } = this.#data.commute;
    const { days, leave, back, minutes, place } = mine ?? { days: [0, 1, 2, 3, 4], leave: '08:00', back: '17:00', minutes: 30, place: null };
    const lengths = [...new Set([5, 10, 15, 20, 25, 30, 40, 50, 60, 75, 90, 120, 180, minutes])].sort((a, b) => a - b);
    this.#put('.page', `<button type="button" class="back" data-do="back">${icon('arrow-left')}Back</button>
      <form><h1>Your commute</h1>
      <section><h2>Which days?</h2><div class="pick">${WEEKDAYS.map((name, i) => `<label><input type="checkbox" name="days" value="${i}"${days.includes(i) ? ' checked' : ''}><span>${name}</span></label>`).join('')}</div></section>
      <section class="two"><div><h2><label for="leave">Leave home</label></h2><input type="time" id="leave" name="leave" required value="${escape(leave)}"></div>
        <div><h2><label for="back">Head back</label></h2><input type="time" id="back" name="back" required value="${escape(back)}"></div></section>
      <section><h2><label for="minutes">One way takes</label></h2><select id="minutes" name="minutes">${lengths.map((n) => `<option value="${n}"${n === minutes ? ' selected' : ''}>${n} minutes</option>`).join('')}</select></section>
      <section><h2><label for="place">Where to?</label></h2><select id="place" name="place"><option value="">Close to home</option>${places.map((p) => `<option value="${escape(p.id)}"${p.id === place ? ' selected' : ''}>${escape(p.name)}</option>`).join('')}</select>
        <p class="hint">Pick the city closest to it, and the weather there counts too. Only you see this.</p></section>
      <p class="wrong" role="alert"></p>
      <button type="submit" class="official">Save</button>${mine ? '<button type="button" class="plain" data-do="drop">Remove it</button>' : ''}</form>`);
  }

  #renderForm() {
    const { id, commute } = this.#form;
    if (commute) { this.#renderCommute(); return; }
    const known = this.#data.driving?.vehicles.find((v) => v.id === id);
    this.#put('.page', `<button type="button" class="back" data-do="back">${icon('arrow-left')}Back</button>
      <form><h1>${known ? 'Change it' : 'What do you drive?'}</h1>
      <section><h2><label for="name">Name</label></h2><input type="text" id="name" name="name" maxlength="40" required autocomplete="off" placeholder="My car" value="${escape(known?.name)}"></section>
      <section><h2>What is it?</h2><div class="kinds">${Object.entries(KINDS).map(([kind, [, name, more]]) => `<label><input type="radio" name="kind" value="${kind}" required${known?.kind === kind ? ' checked' : ''}>
        ${ride(kind)}<span><b>${name}</b><span>${more}</span></span></label>`).join('')}</div></section>
      <p class="wrong" role="alert"></p>
      <button type="submit" class="official">Save</button>${known ? '<button type="button" class="plain" data-do="drop">Remove it</button>' : ''}</form>`);
  }

  async #save(form) {
    const { id, commute } = this.#form;
    if (commute) {
      const all = new FormData(form);
      const days = all.getAll('days').map(Number);
      if (!days.length) { this.#$('.page .wrong').textContent = 'Pick at least one day.'; return; }
      await this.#send('weather_pro/commute', 'POST', { days, leave: all.get('leave').slice(0, 5), back: all.get('back').slice(0, 5), minutes: Number(all.get('minutes')), place: all.get('place') || null });
      return;
    }
    await this.#send(`weather_pro/vehicles${id ? `/${id}` : ''}`, 'POST', { name: form.elements.name.value.trim(), kind: form.elements.kind.value });
  }

  async #drop(button) {
    // One tap must not lose it.
    if (!button.sure) { button.sure = true; button.textContent = 'Tap again to remove it'; return; }
    await this.#send(this.#form.commute ? 'weather_pro/commute' : `weather_pro/vehicles/${this.#form.id}`, 'DELETE');
  }

  async #send(path, method, body) {
    const save = this.#$('.page .official');
    save.disabled = true;
    try {
      await this.#get(path, method, body);
    } catch {
      save.disabled = false;
      this.#$('.page .wrong').textContent = 'That did not work. Check your connection and try again.';
      return;
    }
    // An answer that was already on its way does not know about the change.
    await this.#asking;
    await this.#load();
    if (method === 'DELETE') this.#ride = null;
    this.#form = null;
    this.#renderPage();
  }

  #renderRide() {
    const { driving, tz } = this.#data;
    const back = `<button type="button" class="back" data-do="back">${icon('arrow-left')}Driving</button>`;
    const v = driving?.vehicles.find((one) => one.id === this.#ride);
    const old = this.#failed || Date.now() / 1000 - this.#data.updated > STALE_SECONDS;
    if (!v || old) {
      this.#put('.page', `${back}<div class="empty">${v ? 'The weather is too old for advice.' : 'This vehicle is gone.'}</div>`);
      return;
    }
    const clock = clocks(tz);
    const day = (from, name) => {
      const hours = v.hours.slice(from, from + 24);
      if (hours.length < 24) return '';
      return `<section><h2>${name}</h2>${this.#outlook(hours, 'big')}
        <div class="times">${[0, 6, 12, 18].map((i) => `<span>${from + i ? clock.hour(hours[i].time) : 'Now'}</span>`).join('')}</div></section>`;
    };
    this.#put('.page', `${back}<div class="hero ${LEVELS[v.level]}">${ride(v.kind)}<h1>${escape(v.verdict)}</h1><p>${escape(v.name)}</p><p>${escape(v.change)}</p></div>
      ${v.mode ? `<section><h2>Drive in</h2><p><span class="gear">${escape(v.mode.name)}${v.mode.extra ? ` <small>${escape(v.mode.extra)}</small>` : ''}</span></p><p>${escape(v.mode.tip)}</p></section>` : ''}
      ${v.reasons.length ? `<section><h2>Why</h2><div class="whys">${v.reasons.map((r) => `<div class="${LEVELS[r.level]}"><b>${escape(r.words)}</b>${escape(r.tip)}</div>`).join('')}</div></section>` : ''}
      ${day(0, 'Next 24 hours')}${day(24, 'The 24 hours after that')}
      <div class="key-row"><span class="good">Good</span><span class="care">Care</span><span class="no">Don’t</span></div>
      ${this.#days(v.id)}
      <section class="areas"><h2>Road now</h2><p>${escape(driving.road_words)}. Worked out from the weather, not measured. Look at the road before you go.${v.mode ? ' The names of the 4WD modes differ, so check your own manual.' : ''}</p></section>
      <button type="button" class="change" data-do="change">Change this vehicle</button>`);
  }

  /** The week in words, for one vehicle. */
  #days(id) {
    const { days, vehicles } = this.#data.driving.week ?? {};
    const mine = vehicles?.find((v) => v.id === id);
    return mine ? `<section><h2>Week ahead</h2><div class="whys">${mine.days.map((d, i) => `<div class="${LEVELS[d.level]}"><b>${escape(days[i].name)}</b>${escape(d.words)}${days[i].sure ? '' : ' (less certain)'}</div>`).join('')}</div></section>` : '';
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
    const { hourly, current, metric } = this.#data;
    // The hour that runs now comes first; the ones before it are over.
    const hours = hourly.filter((hour) => hour.time + 3600 > now);
    const show = (tab) => this.#wide || this.#tab === tab;
    if (!show('days')) this.#put('.daysbox', '');
    else {
      const falls = snowDays(this.#data, now);
      const days = falls.map((f) => f.day);
      const low = Math.min(...days.map((d) => d.temperature_2m_min));
      const span = Math.max(1, Math.max(...days.map((d) => d.temperature_2m_max)) - low);
      this.#put('.daysbox', days.map((d, i) => `<button type="button" class="day" data-day="${d.time}"><b>${i ? clock.day(d.time) : 'Today'}</b><span title="${escape(skyWords(d.weather_code))}">${icon(skyIcon(d.weather_code))}</span>
        <span class="wet">${d.precipitation_probability_max >= 10 ? `${Math.round(d.precipitation_probability_max)}%` : ''}${falls[i].snow ? `<small>${snowWords(falls[i].snow, metric)}</small>` : ''}</span><span class="low-t">${deg(d.temperature_2m_min)}</span>
        <div class="range"><i style="--l:${((d.temperature_2m_min - low) / span * 100).toFixed(1)}%;--r:${(100 - (d.temperature_2m_max - low) / span * 100).toFixed(1)}%"></i></div><b>${deg(d.temperature_2m_max)}</b>${icon('chevron-right')}</button>`).join(''));
    }
    if (hours.length < 3) {
      this.#put('.hoursbox', '');
      this.#put('.chartbox', this.#tab === 'days' && !this.#wide ? '' : '<div class="empty">The forecast is too old to show.</div>');
      return;
    }
    hours[0] = { ...hours[0], temperature_2m: current.temperature_2m, wind_speed_10m: current.wind_speed_10m, wind_direction_10m: current.wind_direction_10m, weather_code: current.weather_code, now: true };
    if (!(this.#wide ? this.#tall : show('hours'))) this.#put('.hoursbox', '');
    else {
      this.#put('.hoursbox', `<div class="strip hours">${this.#hours(hours.slice(0, 48), clock)}</div>`);
    }
    if (!show('chart')) { this.#put('.chartbox', ''); return; }
    const parts = dayParts(hours, clock, this.#wide ? Math.min(48, hours.length) : 24);
    const part = parts.find((p) => p.name === this.#part) ?? parts[0];
    this.#put('.chartbox', `<div class="strip hours chips">${parts.map((p) => `<button type="button" data-part="${p.name}" aria-pressed="${p === part}">${p.name}</button>`).join('')}</div>
      <div class="chart">${this.#chart(hours.slice(part.start, part.end), clock, this.#$('.chartbox').clientWidth)}</div>`);
    this.#bindChart(this.#$('.chartbox .chart'), hours.slice(part.start, part.end), clock);
  }

  #hours(hours, clock) {
    return hours.map((h) => `<div class="hour"><span>${h.now ? 'Now' : clock.hour(h.time)}</span>${icon(skyIcon(h.weather_code, h.is_day))}
      <b>${deg(h.temperature_2m)}</b><span class="wet">${h.precipitation_probability >= 10 ? `${Math.round(h.precipitation_probability)}%` : ''}</span><span>${Math.round(h.wind_speed_10m)} ${compass(h.wind_direction_10m)}</span></div>`).join('');
  }

  /** The same places for the drawing and for the finger on it. */
  #chartX(hours, wide) {
    const width = Math.max(260, wide || 340);
    return { width, left: 34, right: 14, x: (i) => 34 + i / Math.max(1, hours.length - 1) * (width - 48) };
  }

  #chart(hours, clock, room) {
    const { width, left, right, x } = this.#chartX(hours, room);
    const [height, top, bottom] = [this.#wide ? 190 : 220, 34, 66];
    const temps = hours.map((h) => h.temperature_2m);
    const min = Math.floor((Math.min(...temps) - 2) / 5) * 5;
    const max = Math.ceil((Math.max(...temps) + 2) / 5) * 5;
    const y = (t) => top + (max - t) / (max - min) * (height - top - bottom);
    const points = hours.map((h, i) => ({ x: x(i), y: y(h.temperature_2m), h }));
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

  #bindChart(chart, hours, clock) {
    const { x } = this.#chartX(hours, chart.clientWidth);
    chart.points = hours.map((h, i) => ({ x: x(i), h }));
    if (chart.bound) return;
    chart.bound = true;
    const read = (event) => {
      const left = chart.getBoundingClientRect().left;
      const near = chart.points.reduce((a, b) => (Math.abs(b.x + left - event.clientX) < Math.abs(a.x + left - event.clientX) ? b : a));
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

  #openDay(time) {
    this.#day = time;
    this.#ride = this.#form = null;
    this.#renderPage();
    this.#$('.page').scrollTop = 0;
  }

  #renderDay() {
    const data = this.#data;
    const { metric } = data;
    const now = Date.now() / 1000;
    const clock = clocks(data.tz);
    const fall = snowDays(data, now).find((f) => f.day.time === this.#day);
    if (!fall) { this.#day = null; this.#$('.page').hidden = true; return; } // the day is over
    const { day } = fall;
    const hours = hoursOf(data, day, now);
    const speed = metric ? 'km/h' : 'mph';
    const long = new Intl.DateTimeFormat('en-US', { timeZone: data.tz, weekday: 'long', month: 'long', day: 'numeric' });
    const round = (value) => (value == null ? '–' : Math.round(value));
    const wet = day.precipitation_sum ?? 0;
    const [snow, ice] = [snowWords(fall.snow, metric), iceWords(fall.ice, metric)];
    this.#put('.page', `<button type="button" class="back" data-do="back">${icon('arrow-left')}Weather</button>
      <div class="daytop">${icon(skyIcon(day.weather_code))}<div><h1>${escape(long.format(new Date(day.time * 1000)))}</h1>
        <p>${escape(skyWords(day.weather_code))} · High ${deg(day.temperature_2m_max)} · Low ${deg(day.temperature_2m_min)}</p></div></div>
      <div class="strip tiles">${[
        tile('Chance of rain or snow', round(day.precipitation_probability_max), '%'),
        tile('Rain and melted snow', metric ? wet.toFixed(1) : wet.toFixed(2), metric ? 'mm' : 'in'),
        snow ? tile('Snow to come', snow) : '',
        ice ? tile('Ice to come', ice) : '',
        tile('Wind up to', round(day.wind_speed_10m_max), speed),
        tile('Gusts up to', round(day.wind_gusts_10m_max), speed),
        day.uv_index_max == null ? '' : tile('UV index', round(day.uv_index_max), uvWords(day.uv_index_max)),
        tile('Sunrise', clock.time(day.sunrise)),
        tile('Sunset', clock.time(day.sunset)),
      ].join('')}</div>
      ${hours.length > 2 ? `<section><h2>Temperature and chance of rain</h2><div class="chart">${this.#chart(hours, clock, this.#$('.page').clientWidth - 2 * this.#side())}</div></section>` : ''}
      ${hours.length ? `<section><h2>Hour by hour</h2><div class="strip hours">${this.#hours(hours, clock)}</div></section>` : ''}`);
    if (hours.length > 2) this.#bindChart(this.#$('.page .chart'), hours, clock);
  }

  #side() { return parseFloat(getComputedStyle(this.#$('.page')).paddingLeft) || 16; }

  #renderPage() {
    const page = this.#$('.page');
    page.hidden = !(this.#alert || this.#day || this.#ride || this.#form) || !this.#data;
    if (page.hidden) return;
    if (this.#form) { this.#renderForm(); return; }
    if (this.#ride) { this.#renderRide(); return; }
    if (!this.#alert) { this.#renderDay(); return; }
    const now = Date.now() / 1000;
    const clock = clocks(this.#data.tz);
    // An old notification may name an alert that has a newer wording by now.
    const a = this.#data.alerts.find((one) => one.id === this.#alert) ?? this.#data.alerts.find((one) => one.replaces.includes(this.#alert));
    const back = `<button type="button" class="back" data-do="back">${icon('arrow-left')}Weather</button>`;
    if (!a) {
      this.#put('.page', `${back}<div class="empty">This alert is over, or it is not for where you are now.</div>`);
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
    if (this.#map) { this.#map.run = this.#data.radar_run; this.#map.place = this.#data.place; }
    if (this.#map || !this.isConnected) return;
    const map = this.#map = new WeatherMap(this.#$('.map'), {
      place: this.#data.place,
      metric: this.#data.metric,
      run: this.#data.radar_run,
      time: (seconds) => clocks(this.#data.tz).time(seconds),
      getGrid: (view) => (this.#get ? this.#get(`weather_pro/grid?${new URLSearchParams(view)}`) : Promise.reject(new Error('signed out'))),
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
    const steps = this.#map?.steps ?? [];
    this.#$('.play').classList.toggle('coming', Boolean(layers.radar) && this.#map.at > 0);
    const time = this.#$('.time');
    time.hidden = !layers.radar;
    const slider = time.firstElementChild;
    slider.max = Math.max(1, steps.length - 1);
    slider.value = Math.max(0, steps.indexOf(this.#map?.at));
    slider.setAttribute('aria-valuetext', this.#map?.radarLabel ?? '');
    slider.style.setProperty('--now', `${steps.length ? steps.indexOf(0) / (steps.length - 1) * 100 : 100}%`);
    const on = ['radar', 'temp', 'wind'].filter((name) => layers[name]).slice(0, this.#wide ? 3 : 2);
    const state = this.#map?.gridState;
    this.#put('.legend', state ? (state === 'loading' ? 'Loading this area…' : 'No wind or temperature for this area now') : `<span class="keys" style="padding:0">${on.map((name) => {
      const [from, to, colors] = LEGENDS[name];
      const ends = name === 'temp' && this.#data?.metric ? ['-15°', '38°'] : [from, to];
      return `<span class="key">${ends[0]}<i style="background:linear-gradient(90deg,${colors})"></i>${ends[1]}</span>`;
    }).join('')}</span>`);
  }

  // Touch

  #click(event) {
    const button = event.target.closest('button');
    if (!button) return;
    const { do: act, layer, tab, part, alert, day, section, ride: vehicle } = button.dataset;
    if (section) this.#go(section);
    else if (layer) this.#map?.toggle(layer);
    else if (tab) { this.#tab = tab; this.#render(); }
    else if (part) { this.#part = part; this.#render(); }
    else if (alert) { this.alert = alert; this.#$('.page').scrollTop = 0; this.#tell('alert-opened', alert); }
    else if (day) this.#openDay(Number(day));
    else if (vehicle) this.#openRide(vehicle);
    else if (act === 'add') this.#openForm();
    else if (act === 'commute') this.#openCommute();
    else if (act === 'change') this.#openForm(this.#ride);
    else if (act === 'drop') this.#drop(button);
    else if (act === 'back' && (this.#day || this.#ride || this.#form)) this.#back();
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
