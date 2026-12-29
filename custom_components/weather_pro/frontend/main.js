// The app on the home screen: signs in to Home Assistant and remembers it.
import './app.js';

const HOME = '/weather-pro-app/';
const CLIENT = `${location.origin}/`;
const TOKEN = 'weather-pro-token';
const STATE = 'weather-pro-state';

const app = document.querySelector('weather-pro-app');
const gate = document.querySelector('#gate');
let access = null;
let refreshing = null;

class SignedOut extends Error {}

const askToken = (fields) =>
  fetch('/auth/token', { method: 'POST', body: new URLSearchParams({ client_id: CLIENT, ...fields }) });

function keep(answer) {
  access = { token: answer.access_token, until: Date.now() + (answer.expires_in - 60) * 1000 };
}

function signOut() {
  localStorage.removeItem(TOKEN);
  access = null;
  gate.hidden = false;
}

async function refresh() {
  const token = localStorage.getItem(TOKEN);
  if (!token) throw new SignedOut();
  const answer = await askToken({ grant_type: 'refresh_token', refresh_token: token });
  // 400: the sign-in was ended. Anything else is trouble that passes.
  if (answer.status === 400) { signOut(); throw new SignedOut(); }
  if (!answer.ok) throw new Error(`sign-in ${answer.status}`);
  keep(await answer.json());
}

async function get(path, method = 'GET', body) {
  if (!access || Date.now() > access.until) {
    refreshing ??= refresh().finally(() => { refreshing = null; });
    await refreshing;
  }
  const answer = await fetch(`/api/${path}`, {
    method,
    headers: { authorization: `Bearer ${access.token}`, ...(body && { 'content-type': 'application/json' }) },
    body: body && JSON.stringify(body),
  });
  if (answer.status === 401) access = null;
  if (!answer.ok) throw new Error(`${path} ${answer.status}`);
  return answer.json();
}

function signIn() {
  const state = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
  sessionStorage.setItem(STATE, state);
  location.assign(`/auth/authorize?${new URLSearchParams({
    response_type: 'code', client_id: CLIENT, redirect_uri: location.origin + HOME, state,
  })}`);
}

/** Back from Home Assistant's sign-in page, with a code to trade for a token. */
async function finishSignIn() {
  const query = new URLSearchParams(location.search);
  const code = query.get('code');
  if (!code) return;
  history.replaceState(null, '', HOME);
  if (query.get('state') !== sessionStorage.getItem(STATE)) return;
  sessionStorage.removeItem(STATE);
  const answer = await askToken({ grant_type: 'authorization_code', code });
  if (!answer.ok) return;
  const tokens = await answer.json();
  localStorage.setItem(TOKEN, tokens.refresh_token);
  keep(tokens);
}

const inAddress = (name) => new URLSearchParams(location.hash.slice(1)).get(name);

gate.querySelector('button').addEventListener('click', signIn);
await finishSignIn().catch(() => {});
gate.hidden = Boolean(localStorage.getItem(TOKEN));

app.addEventListener('alert-opened', (event) => {
  history.pushState(null, '', `${HOME}#${new URLSearchParams({ alert: event.detail })}`);
});
app.addEventListener('alert-closed', () => history.replaceState(null, '', HOME));
app.addEventListener('section-opened', (event) => {
  history.replaceState(null, '', event.detail === 'driving' ? `${HOME}#section=driving` : HOME);
});
const follow = () => {
  app.alert = inAddress('alert');
  if (!inAddress('alert')) app.section = inAddress('section') === 'driving' ? 'driving' : 'weather';
};
window.addEventListener('popstate', follow);
window.addEventListener('hashchange', follow);
follow();
if (gate.hidden) app.get = get;

// Only a secure (https) address may keep the app for use without a signal.
navigator.serviceWorker?.register('sw.js').catch(() => {});
