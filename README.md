# Weather Pro

**A full-screen weather app that lives in your own Home Assistant.** Open it from the Home Assistant menu, or give it its own icon on your phone.

![Four phones: the weather with two alerts, the radar with wind, the eight-day list, and one alert in full](docs/screenshots.png)

![The desktop: radar at the top left, 48 hours below it, and the current weather and eight days on the right](docs/desktop.png)

- **Follows you:** everybody gets the weather, alerts and driving advice for where they are
- **Real radar** you can play back, and a forecast radar for the next 6 hours, with wind, temperature and nearby cities on top
- **Snow and ice in inches**, day by day, from the National Weather Service
- **The next two hours of rain** as a chart, and the day in one line
- **Windows open and rain coming?** It says so
- **Can I take the motorcycle?** Advice for each of your vehicles, also when the rain is over but the road is still wet
- **What to take to work?** Your commute there and back, the week ahead for each vehicle, and tips such as low tires or ice on the windshield
- **Every National Weather Service alert** on its own page, with what to do and the official text
- **Chart, hourly and 8 days**, in the time zone of the place. Tap a day to open it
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

## The weather where you are

Everybody who signs in gets the weather, alerts and advice for where **they** are, not only for the home. It uses the location that the Home Assistant app on their phone already shares:

1. On the phone: **Settings > Companion app > Location**, and allow it always.
2. In Home Assistant: **Settings > People**, open the person, link their user, and pick their phone under the devices that track them.

Within about a mile of home you see the home. Without a location you see the home too. When the phone has been out of touch for a while, the app says how long ago it was there.

## Notifications for everybody

Weather Pro finds out what each person should know where they are. Two ready-made automations send it to their own phones. Add them under **Settings > Automations & scenes > Blueprints > Import blueprint**:

| Automation | Address to import |
|---|---|
| Alerts, storms, rain, and driving that got worse | `https://github.com/matthewbunn/weather-pro/blob/main/blueprints/automation/weather_pro/notices.yaml` |
| Morning briefing, or an umbrella reminder | `https://github.com/matthewbunn/weather-pro/blob/main/blueprints/automation/weather_pro/briefing.yaml` |

Severe and extreme alerts are loud, also on a silent phone. The rest makes a normal sound, and everything but alerts waits while it is night.

<details><summary>For your own automations</summary>

- Event `weather_pro_notice`: one for each person and thing. It carries `kind` (`alert`, `storm`, `rain_start`, `rain_stop` or `driving`), `person`, `phones` (the notify actions), `title`, `message`, `level` (2 is the worst), `place`, `home`, `url` and `tag`. Alerts also have `severity` and `official_url`.
- Action `weather_pro.briefing`: returns `people`, with the numbers and a text for each.
- Event `weather_pro_new_alert`: each new alert for the home, wherever everybody is. It carries `id`, `event`, `severity`, `headline`, `url` and `official_url`.

</details>

## Open windows and rain

Weather Pro watches your window and garage sensors, and shows a warning when one is open and rain or snow is less than 30 minutes away. Doors are not watched unless you pick them. Change the list, or empty it to turn this off, under **Settings > Devices & services > Weather Pro > Configure**.

For a notification, use the event `weather_pro_open_in_rain`. It carries `names`, `entities`, `wet_in` (minutes) and `url`.

## Driving advice

Tap **Driving** at the bottom of the app, then **Add a vehicle**: a car, a 4x4, a van or a motorcycle. Everybody with a Home Assistant account adds their own, and sees only those. Vehicles are kept on your Home Assistant and sent nowhere.

Each vehicle gets a verdict, the reason, and a bar for each hour. A 4x4 also gets the mode to drive in. The app works out how wet the road is from the last day of rain, and how fast sun, wind and traffic dry it. Ice, frost, snow, gusts, fog, lightning, cold and official alerts count too.

**Commute:** tap **Set your commute** and pick the days, the times and how long it takes. If you work in another town, pick the city or a zone of your Home Assistant, and the weather there counts too. The trip always starts at the home of this Home Assistant. You see which vehicle suits the way there *and* back, how much extra time to allow, and if leaving up to an hour earlier or later is better. The morning briefing includes it.

**Week ahead and tips:** a mark for each day and vehicle, the best day to ride, and up to four tips that fit the weather that comes.

**It is worked out, not measured.** It can't see a puddle, a shaded bridge or salt on the road. Look before you go. The 4x4 modes are general advice, based on Toyota's 4Runner manuals. Your own manual comes first.

## Good to know

- **Do not rely on this alone in dangerous weather.** Keep the emergency alerts of your phone on.
- The yellow part of the radar slider is a forecast, not a measurement. It can be wrong about where and when.
- Snow totals are official for about the next three days. After that, and outside the United States, they come from the forecast model, which does not give ice.
- Wind, temperature and cities follow the map wherever you move it. A very busy day of moving around can use up the free service's share for the map; the forecast itself keeps going.
- Radar covers the contiguous United States, alerts all of the United States. The forecast works everywhere.
- **Privacy:** nobody sees somebody else's place or commute in the app. Notifications name the place, and whoever manages Home Assistant can see those. Each place is rounded to about half a mile before it is sent to the weather services. The map pictures are loaded by your phone, so those servers see roughly which area you look at. Your weather is only shown after signing in to Home Assistant.

## Where it comes from

Forecast and air quality: [Open-Meteo](https://open-meteo.com) (CC BY 4.0, free for non-commercial use). Alerts: [National Weather Service](https://www.weather.gov). Radar: NEXRAD by the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu), which also draws the forecast radar from NOAA's HRRR model. Snow and ice: National Weather Service. Satellite picture: Esri, Maxar, Earthstar Geographics. City names: [GeoNames](https://www.geonames.org) (CC BY 4.0). Map: [Leaflet](https://leafletjs.com) (BSD-2-Clause). Icons: [Material Design Icons](https://pictogrammers.com) (Apache 2.0).

Extra travel time: [Federal Highway Administration](https://ops.fhwa.dot.gov/publications/weatherempirical/sect2.htm). Tires, batteries and winter washing: [AAA](https://cluballiance.aaa.com/the-extra-mile/advice/car/how-temperature-changes-affect-your-tire-pressure).

Road drying: after [RoadSurf](https://gmd.copernicus.org/articles/17/4837/2024/) by the Finnish Meteorological Institute.

## Tests

```bash
node --test tests/words.test.mjs
uv run --no-project --python 3.14 --with-requirements tests/requirements.txt pytest tests
```
