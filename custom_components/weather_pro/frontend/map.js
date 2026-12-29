// The map: real radar, and wind, temperature and cities drawn over it.
const RADAR = 'https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/nexrad-n0q-900913';
const SATELLITE = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
// The High-Resolution Rapid Refresh model draws what the radar should look like, every 15 minutes up to 18 hours ahead.
const AHEAD = 'https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/hrrr::REFD-F';
const PAST = [-50, -40, -30, -20, -10, 0]; // minutes from now
const COMING = [30, 60, 90, 120, 150, 180, 240, 300, 360];
const LAST_MINUTE = 1080;
const OLDEST_RUN_SECONDS = 8 * 3600;
const RADAR_OPACITY = 0.75;
const FRAME_MS = 700;
const LAST_FRAME_MS = 1800;
const LOAD_LIMIT_MS = 20000;
const GRID_MS = 1800000;
const SETTLE_MS = 600; // after the last move, before the new area is read
const HOUR_KMH = 1.609;

// Degrees Celsius to red, green, blue.
const HEAT = [[-15, 59, 130, 246], [-5, 96, 165, 250], [5, 34, 211, 238], [12, 74, 222, 128], [20, 250, 204, 21], [28, 249, 115, 22], [38, 239, 68, 68]];

let leaflet;
/** Leaflet puts itself on `window`, so it is a plain script and not a module. */
function loadLeaflet() {
  if (window.L?.map) return Promise.resolve();
  leaflet ??= new Promise((done, fail) => {
    const script = document.createElement('script');
    script.src = new URL('leaflet.js', import.meta.url).href;
    script.onload = done;
    script.onerror = () => { leaflet = null; script.remove(); fail(new Error('leaflet')); };
    document.head.append(script);
  });
  return leaflet;
}

function heat(celsius) {
  if (celsius <= HEAT[0][0]) return HEAT[0].slice(1);
  for (let i = 1; i < HEAT.length; i++) {
    if (celsius > HEAT[i][0]) continue;
    const [a, b] = [HEAT[i - 1], HEAT[i]];
    const k = (celsius - a[0]) / (b[0] - a[0]);
    return [1, 2, 3].map((c) => Math.round(a[c] + k * (b[c] - a[c])));
  }
  return HEAT.at(-1).slice(1);
}

export class WeatherMap {
  layers = { radar: true, wind: false, temp: false, cities: false };
  playing = false;
  at = 0; // the picture shown, in minutes from now
  run = null; // when the forecast radar was started, in seconds
  #time; #box; #map; #onChange; #getGrid; #place; #metric;
  #frames = new Map(); #grid = null; #gridAt = 0; #gridAsk = null; #short = false; #settle = 0;
  #marker = null; #temp; #wind; #particles = []; #frameAsk = 0; #timer = 0; #cities; #loading = false;

  constructor(box, { place, metric, run, time, getGrid, onChange }) {
    this.#box = box;
    this.#place = place;
    this.#metric = metric;
    this.run = run;
    this.#time = time;
    this.#getGrid = getGrid;
    this.#onChange = onChange;
  }

  async start() {
    await loadLeaflet();
    const { L } = window;
    this.#map = L.map(this.#box, { zoomControl: false, attributionControl: false, minZoom: 4, maxZoom: 13 })
      .setView([this.#place.lat, this.#place.lon], 8);
    L.tileLayer(SATELLITE, { maxZoom: 13, className: 'satellite' }).addTo(this.#map);
    this.#marker = L.marker([this.#place.lat, this.#place.lon], {
      icon: L.divIcon({ className: 'home', iconSize: [14, 14] }), interactive: false, keyboard: false,
    }).addTo(this.#map);
    this.#cities = L.layerGroup().addTo(this.#map);
    this.#map.createPane('drawn').style.zIndex = 450; // over the radar, under the names
    this.#temp = this.#canvas('temp');
    this.#wind = this.#canvas('wind');
    this.#map.on('move zoom resize', () => this.#drawTemp());
    this.#map.on('zoomend', () => this.#drawCities());
    this.#map.on('moveend resize', () => {
      // The world repeats sideways, and everything drawn is only on the first one.
      const center = this.#map.getCenter();
      if (Math.abs(center.lng) > 180) { this.#map.setView(center.wrap(), undefined, { animate: false }); return; }
      clearTimeout(this.#settle);
      this.#settle = setTimeout(() => { if (this.#wantsGrid) this.#needGrid(); }, SETTLE_MS);
    });
    this.#map.on('movestart zoomstart', () => { this.#particles = []; });
    this.#showFrame(0);
  }

  stop() {
    this.pause();
    clearTimeout(this.#settle);
    cancelAnimationFrame(this.#frameAsk);
    this.#map?.remove();
    this.#map = null;
  }

  resize() { this.#map?.invalidateSize({ animate: false }); }
  zoom(step) { this.#map?.setZoom(this.#map.getZoom() + step); }
  home() { this.#map?.setView([this.#place.lat, this.#place.lon], 8); }

  /** Moves the dot along with the person, and the map too when it was still looking at them. */
  set place(place) {
    const [from, to] = [this.#place, place];
    if (from.lat === to.lat && from.lon === to.lon) return;
    this.#place = to;
    if (!this.#map) return;
    this.#marker.setLatLng([to.lat, to.lon]);
    const spot = this.#map.latLngToContainerPoint([from.lat, from.lon]);
    const { x, y } = this.#map.getSize();
    if (Math.abs(spot.x - x / 2) < x / 4 && Math.abs(spot.y - y / 2) < y / 4) this.#map.panTo([to.lat, to.lon]);
  }

  /** Newest radar and layers, while somebody looks. */
  refresh() {
    if (!this.#map || this.playing || this.#loading) return;
    this.#dropFrames();
    if (this.layers.radar) this.#showFrame(this.steps.includes(this.at) ? this.at : 0);
    if (this.#wantsGrid) this.#needGrid();
  }

  toggle(name) {
    if (!this.#map) return;
    this.layers[name] = !this.layers[name];
    const on = this.layers[name];
    if (name === 'radar') {
      if (on) this.#showFrame(0);
      else { this.pause(); this.#dropFrames(); this.at = 0; }
    } else if (on) this.#needGrid();
    this.#drawAll();
    this.#onChange();
  }

  #canvas(name) {
    const canvas = document.createElement('canvas');
    canvas.className = `layer ${name}`;
    this.#map.getPane('drawn').append(canvas);
    return canvas;
  }

  // Radar

  /** The pictures there are, in minutes from now. */
  get steps() {
    const now = Date.now() / 1000;
    if (!this.run || now - this.run > OLDEST_RUN_SECONDS) return PAST;
    return [...PAST, ...COMING.filter((at) => this.#comes(at).minute <= LAST_MINUTE)];
  }

  /** The forecast picture nearest to that many minutes from now. */
  #comes(at) {
    const time = Math.round((Date.now() / 1000 + at * 60) / 900) * 900;
    return { time, minute: Math.round((time - this.run) / 60) };
  }

  #frame(at) {
    let frame = this.#frames.get(at);
    if (!frame) {
      const coming = at > 0 ? this.#comes(at) : null;
      const run = coming && new Date(this.run * 1000).toISOString().replace(/\D/g, '').slice(0, 12);
      const name = coming ? `${AHEAD}${String(coming.minute).padStart(4, '0')}-${run}`
        : at ? `${RADAR}-m${String(-at).padStart(2, '0')}m` : RADAR;
      // The pictures change every five minutes under the same name.
      const mark = Math.floor(Date.now() / 300000);
      frame = window.L.tileLayer(`${name}/{z}/{x}/{y}.png?t=${mark}`, { opacity: 0, maxZoom: 13, maxNativeZoom: coming ? 8 : 10, className: 'radar' });
      frame.time = coming?.time;
      frame.ready = new Promise((done) => { frame.once('load', done); });
      // An empty map must not pass for a dry one: say when pictures are on their way or missing.
      frame.on('loading', () => { frame.busy = true; frame.missed = 0; this.#onChange(); });
      frame.on('tileerror', () => { frame.missed += 1; });
      frame.on('load', () => { frame.busy = false; this.#onChange(); });
      frame.addTo(this.#map);
      this.#frames.set(at, frame);
    }
    return frame;
  }

  #dropFrames() {
    for (const frame of this.#frames.values()) frame.remove();
    this.#frames.clear();
  }

  /** Moves to one of `steps`, as the slider does. */
  show(at) {
    if (!this.#map || !this.layers.radar) return;
    this.#halt();
    this.#showFrame(at);
  }

  #showFrame(at) {
    this.#frame(at);
    for (const [key, frame] of this.#frames) frame.setOpacity(key === at ? RADAR_OPACITY : 0);
    this.at = at;
    this.#onChange();
  }

  get radarLabel() {
    if (!this.layers.radar) return '';
    if (this.#loading) return 'Loading…';
    const frame = this.#frames.get(this.at);
    if (frame?.busy && !this.playing) return 'Loading…';
    if (frame?.missed) return 'Radar incomplete';
    if (this.at > 0) return `Forecast ${this.#time(frame?.time ?? Date.now() / 1000)}`;
    return this.at ? `${-this.at} min ago` : 'Radar now';
  }

  async play() {
    if (!this.#map || this.playing || this.#loading) return;
    if (!this.layers.radar) this.toggle('radar');
    this.#loading = true;
    this.#onChange();
    // A slow old picture must not hold up the loop.
    const limit = new Promise((done) => { setTimeout(done, LOAD_LIMIT_MS); });
    const steps = this.steps;
    await Promise.race([Promise.all(steps.map((at) => this.#frame(at).ready)), limit]);
    if (!this.#loading) return;
    this.#loading = false;
    if (!this.#map) return;
    this.playing = true;
    // From where the slider stands, or from the start when that is now or the end.
    let i = this.at === 0 || this.at === steps.at(-1) ? 0 : Math.max(0, steps.indexOf(this.at));
    const next = () => {
      if (!document.hidden) { this.#showFrame(steps[i]); i = (i + 1) % steps.length; }
      this.#timer = setTimeout(next, i === 0 ? LAST_FRAME_MS : FRAME_MS);
    };
    next();
  }

  #halt() {
    clearTimeout(this.#timer);
    this.playing = false;
    this.#loading = false;
  }

  /** Stops where it is; the label says which time that shows. */
  pause() {
    this.#halt();
    this.#onChange();
  }

  /** Back to the radar of now, for somebody who opens the app again. */
  now() {
    if (!this.playing) this.at = 0;
  }

  // Wind, temperature and cities

  get #wantsGrid() { return this.layers.wind || this.layers.temp || this.layers.cities; }

  /** What the map shows, inside the world; null when it is all beyond the edge. */
  get #view() {
    const box = this.#map.getBounds();
    const clamp = (value, most) => Math.min(most, Math.max(-most, value));
    const view = { south: clamp(box.getSouth(), 90), west: clamp(box.getWest(), 180), north: clamp(box.getNorth(), 90), east: clamp(box.getEast(), 180) };
    return view.south < view.north && view.west < view.east ? view : null;
  }

  /** Whether the known points lie under the whole view, and near enough together for it. */
  #covers(view) {
    const g = this.#grid;
    if (!g || g.south > view.south || g.west > view.west || g.north < view.north || g.east < view.east) return false;
    return (g.north - g.south) / (g.rows - 1) <= Math.max(1, (view.north - view.south) / 4);
  }

  async #needGrid() {
    if (this.#gridAsk) return; // looks again when the answer is in
    const view = this.#view;
    if (!view || (this.#covers(view) && Date.now() - this.#gridAt < GRID_MS)) { this.#short = false; this.#onChange(); return; }
    // The old area stays on the map until the new one is there.
    this.#gridAsk = this.#getGrid(view).then((grid) => {
      this.#grid = grid;
      this.#gridAt = Date.now();
      this.#short = false;
    }).catch(() => { this.#short = !this.#grid || !this.#covers(view); }).finally(() => { this.#gridAsk = null; });
    this.#onChange();
    await this.#gridAsk;
    if (!this.#map) return;
    this.#drawAll();
    this.#onChange();
    const after = this.#view;
    const moved = after && Object.keys(view).some((side) => Math.abs(view[side] - after[side]) > 1e-6);
    if (moved && this.#wantsGrid) this.#needGrid();
  }

  /** The layers do not fill the view: "loading", "missing" or nothing to say. */
  get gridState() {
    if (!this.#wantsGrid) return '';
    if (this.#gridAsk) return 'loading';
    return this.#short ? 'missing' : '';
  }

  /** Temperature, and wind as east and north parts, between the known points. */
  #at(lat, lon) {
    const g = this.#grid;
    const x = (lon - g.west) / (g.east - g.west) * (g.cols - 1);
    const y = (lat - g.south) / (g.north - g.south) * (g.rows - 1);
    if (x < 0 || y < 0 || x > g.cols - 1 || y > g.rows - 1) return null;
    const [x0, y0] = [Math.min(Math.floor(x), g.cols - 2), Math.min(Math.floor(y), g.rows - 2)];
    const out = { temp: 0, east: 0, north: 0 };
    for (const [dx, dy] of [[0, 0], [1, 0], [0, 1], [1, 1]]) {
      const share = (dx ? x - x0 : 1 - x + x0) * (dy ? y - y0 : 1 - y + y0);
      const [temp, speed, from] = g.points[(y0 + dy) * g.cols + x0 + dx];
      const angle = from * Math.PI / 180;
      out.temp += share * temp;
      out.east -= share * speed * Math.sin(angle);
      out.north -= share * speed * Math.cos(angle);
    }
    return out;
  }

  #fit(canvas) {
    const { x, y } = this.#map.getSize();
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(x * scale) || canvas.height !== Math.round(y * scale)) {
      canvas.width = Math.round(x * scale);
      canvas.height = Math.round(y * scale);
    }
    canvas.style.width = `${x}px`;
    canvas.style.height = `${y}px`;
    // The pane moves with the map, so put the drawing back over the window.
    window.L.DomUtil.setPosition(canvas, this.#map.containerPointToLayerPoint([0, 0]));
    const pen = canvas.getContext('2d');
    pen.setTransform(scale, 0, 0, scale, 0, 0);
    pen.clearRect(0, 0, x, y);
    return { pen, w: x, h: y };
  }

  #drawAll() {
    this.#drawTemp();
    this.#drawCities();
    cancelAnimationFrame(this.#frameAsk);
    this.#fit(this.#wind);
    if (this.layers.wind && this.#grid) this.#blow();
  }

  #drawTemp() {
    if (!this.#map) return;
    const { pen, w, h } = this.#fit(this.#temp);
    if (!this.layers.temp || !this.#grid || !w || !h) return;
    const n = 24;
    const small = document.createElement('canvas');
    small.width = small.height = n;
    const dots = small.getContext('2d');
    const image = dots.createImageData(n, n);
    for (let i = 0; i < n * n; i++) {
      const spot = this.#map.containerPointToLatLng([(i % n + 0.5) / n * w, (Math.floor(i / n) + 0.5) / n * h]);
      const here = this.#at(spot.lat, spot.lng);
      if (here) image.data.set([...heat(this.#metric ? here.temp : (here.temp - 32) / 1.8), 115], i * 4);
    }
    dots.putImageData(image, 0, 0);
    pen.imageSmoothingEnabled = true;
    pen.drawImage(small, 0, 0, w, h);
  }

  #drawCities() {
    this.#cities.clearLayers();
    if (!this.layers.cities || !this.#grid) return;
    const taken = [];
    for (const city of this.#grid.cities) { // the biggest first
      const spot = this.#map.project([city.lat, city.lon]);
      if (taken.some((t) => Math.abs(t.x - spot.x) < 115 && Math.abs(t.y - spot.y) < 28)) continue;
      taken.push(spot);
      const label = document.createElement('span');
      label.textContent = `${city.name} ${Math.round(city.temp)}°`;
      window.L.marker([city.lat, city.lon], {
        icon: window.L.divIcon({ className: 'city', html: label, iconSize: [0, 0] }), interactive: false, keyboard: false,
      }).addTo(this.#cities);
    }
  }

  #blow() {
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const step = () => {
      if (!this.#map || !this.layers.wind) return;
      const { pen, w, h } = this.#fit(this.#wind);
      const count = Math.min(900, Math.round(w * h / 900));
      while (this.#particles.length < count) {
        this.#particles.push({ x: Math.random() * w, y: Math.random() * h, life: 20 + Math.random() * 60 });
      }
      pen.lineCap = 'round';
      pen.lineWidth = 1.7;
      for (const p of this.#particles) {
        const spot = this.#map.containerPointToLatLng([p.x, p.y]);
        const here = this.#at(spot.lat, spot.lng);
        if (!here || p.life-- < 0 || p.x < 0 || p.y < 0 || p.x > w || p.y > h) {
          Object.assign(p, { x: Math.random() * w, y: Math.random() * h, life: 20 + Math.random() * 60 });
          continue;
        }
        const unit = this.#metric ? 1 : HOUR_KMH; // the same speed on screen in either unit
        const [dx, dy] = [here.east * unit * 0.045, -here.north * unit * 0.045];
        const speed = Math.hypot(here.east, here.north) * unit;
        pen.strokeStyle = speed > 60 ? 'rgba(248,113,113,.9)' : speed > 35 ? 'rgba(253,186,116,.85)' : 'rgba(186,230,253,.8)';
        pen.beginPath();
        pen.moveTo(p.x - dx * 8, p.y - dy * 8);
        pen.lineTo(p.x, p.y);
        pen.stroke();
        p.x += dx;
        p.y += dy;
      }
      if (!calm) this.#frameAsk = requestAnimationFrame(step);
    };
    this.#particles = [];
    step();
  }
}
