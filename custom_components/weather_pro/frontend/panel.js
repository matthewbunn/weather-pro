// The app in the menu of Home Assistant, which gives this element `hass`, `narrow` and `route`.
import './app.js';
import { icon } from './icons.js';

const STYLE = `
:host { display: flex; flex-direction: column; box-sizing: border-box; height: 100vh; height: 100dvh; background: #0b1220; color: #e8edf5;
  padding: var(--safe-area-inset-top, 0px) var(--safe-area-content-inset-right, var(--safe-area-inset-right, 0px)) 0
    var(--safe-area-content-inset-left, var(--safe-area-inset-left, 0px)); }
header { display: flex; align-items: center; flex: none; height: 48px; font: 600 17px/1 -apple-system, 'Segoe UI', Roboto, sans-serif; }
header[hidden] { display: none; }
button { width: 48px; height: 48px; padding: 12px; border: 0; background: none; color: inherit; cursor: pointer; }
svg { display: block; width: 24px; height: 24px; fill: currentColor; }
weather-pro-app { flex: 1; min-height: 0; }`;

class WeatherProPanel extends HTMLElement {
  #app = document.createElement('weather-pro-app');
  #header = document.createElement('header');
  #hass;
  #narrow = false;

  constructor() {
    super();
    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = `<style>${STYLE}</style>`;
    this.#header.innerHTML = `<button type="button" aria-label="Menu">${icon('menu')}</button>Weather`;
    this.#header.querySelector('button').addEventListener('click', () => {
      this.dispatchEvent(new CustomEvent('hass-toggle-menu', { bubbles: true, composed: true }));
    });
    this.#app.addEventListener('alert-opened', (event) => this.#go(`/alert/${event.detail}`, false));
    this.#app.addEventListener('alert-closed', () => this.#go('', true));
    this.#app.addEventListener('section-opened', (event) => this.#go(event.detail === 'driving' ? '/driving' : '', true));
    root.append(this.#header, this.#app);
  }

  set hass(hass) {
    const first = !this.#hass;
    this.#hass = hass;
    if (first) this.#app.get = (path, method = 'GET', body) => this.#hass.callApi(method, path, body);
    this.#placeHeader();
  }

  set narrow(narrow) { this.#narrow = narrow; this.#placeHeader(); }

  /** A tapped notification lands here with /alert/<id> or /driving. */
  set route(route) {
    const [, page, id] = (route?.path ?? '').split('/');
    this.#app.alert = page === 'alert' && id ? decodeURIComponent(id) : null;
    if (page !== 'alert') this.#app.section = page === 'driving' ? 'driving' : 'weather';
  }

  #go(path, replace) {
    history[replace ? 'replaceState' : 'pushState'](null, '', `/weather-pro${path}`);
    window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace } }));
  }

  #placeHeader() {
    this.#header.hidden = !(this.#narrow || this.#hass?.dockedSidebar === 'always_hidden') || Boolean(this.#hass?.kioskMode);
  }
}

if (!customElements.get('weather-pro-panel')) customElements.define('weather-pro-panel', WeatherProPanel);
