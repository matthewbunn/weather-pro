# Weather Pro

**A full-screen weather app that lives in your own Home Assistant.** Open it from the Home Assistant menu, or give it its own icon on your phone.

![Four phones: the weather with two alerts, the radar with wind, the eight-day list, and one alert in full](docs/screenshots.png)

![The desktop: radar at the top left, 48 hours below it, and the current weather and eight days on the right](docs/desktop.png)

- **Real radar** you can play back, with wind, temperature and nearby cities on top
- **Every National Weather Service alert** on its own page, with what to do and the official text
- **Chart, hourly and 8 days**, in the time zone of the place
- **Fits the screen:** a draggable sheet on a phone, everything at once on a desktop
- **No signal?** The last weather still opens (needs https, see below)
- No accounts and no keys

## Install

You need Home Assistant 2026.11 or newer.

1. **Settings > Marketplace > Add from link**, and paste `matthewbunn/weather-pro`. Install it, then restart Home Assistant.
2. **Settings > Devices & services > Add integration > Weather Pro.** Check the place and save.
3. **Weather Pro** is in the menu now.

On a computer, open Weather Pro from the same menu, or open your Home Assistant address with `/weather-pro-app/` at the end for the whole window.

### Its own icon on an iPhone

1. In Safari, open your Home Assistant address with `/weather-pro-app/` at the end.
2. Tap **Share > Add to Home Screen**.
3. Open it from the icon and sign in once.

Opening without a signal only works when that address starts with `https://`. Over `http://` everything else works.

## Alerts on your phone

Weather Pro does not send notifications itself. It fires the event `weather_pro_new_alert` once for each new alert, so Home Assistant can. Tapping this one opens that exact alert:

```yaml
triggers:
  - trigger: event
    event_type: weather_pro_new_alert
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "{{ trigger.event.data.event }}"
      message: "{{ trigger.event.data.headline }}"
      data:
        url: "{{ trigger.event.data.url }}"
        tag: "{{ trigger.event.data.id }}"
```

The event also carries `severity` and `official_url`.

## Good to know

- **Do not rely on this alone in dangerous weather.** Keep the emergency alerts of your phone on.
- Radar covers the contiguous United States, alerts all of the United States. The forecast works everywhere.
- **Privacy:** the place is rounded to about half a mile before it is sent to the weather services. The map pictures are loaded by your phone, so those servers see roughly which area you look at. Your weather is only shown after signing in to Home Assistant.

## Where it comes from

Forecast and air quality: [Open-Meteo](https://open-meteo.com) (CC BY 4.0, free for non-commercial use). Alerts: [National Weather Service](https://www.weather.gov). Radar: NEXRAD by the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu). Satellite picture: Esri, Maxar, Earthstar Geographics. City names: [GeoNames](https://www.geonames.org) (CC BY 4.0). Map: [Leaflet](https://leafletjs.com) (BSD-2-Clause). Icons: [Material Design Icons](https://pictogrammers.com) (Apache 2.0).

## Tests

```bash
node --test tests/words.test.mjs
uv run --no-project --python 3.14 --with-requirements tests/requirements.txt pytest tests
```
