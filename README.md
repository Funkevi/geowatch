<p align="center">
  <img src="docs/images/icon.png" width="96" alt="GeoWatch logo">
</p>

<h1 align="center">GeoWatch</h1>

<p align="center">
  <b>Automatic satellite monitoring for deforestation and illegal mining, with live alerts for cyclones, floods, earthquakes, fires and other hazards. Runs in the browser and as an Android app.</b>
</p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="Sentinel-2" src="https://img.shields.io/badge/imagery-Sentinel--2-1f8a57">
  <img alt="Android 8+" src="https://img.shields.io/badge/Android-8.0%2B-3DDC84?logo=android&logoColor=white">
  <img alt="PWA" src="https://img.shields.io/badge/web-installable%20PWA-5A0FC8">
</p>

<p align="center">
  <img src="docs/images/demo-la-pampa.jpg" alt="GeoWatch detecting gold-mining expansion and forest loss in La Pampa, Peru, from Sentinel-2 imagery (2016 vs 2019)">
  <br><sub>A real GeoWatch run on La Pampa, Madre de Dios, Peru, comparing 2016 with 2019. It found <b>1,072 ha</b> of new mining (magenta), <b>224 ha</b> of cleared forest (red) and <b>181 ha</b> of burn scars (yellow).</sub>
</p>

---

## Contents

- [What is GeoWatch?](#what-is-geowatch)
- [Who it is for](#who-it-is-for)
- [Features](#features)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Step-by-step guide](#step-by-step-guide)
- [Android app](#android-app)
- [Install as a web app (PWA)](#install-as-a-web-app-pwa)
- [Command line](#command-line)
- [REST API](#rest-api)
- [Configuration](#configuration)
- [Detection methods](#detection-methods)
- [Data sources](#data-sources)
- [Accuracy and limitations](#accuracy-and-limitations)
- [Security](#security)
- [Project structure](#project-structure)
- [Development](#development)
- [Roadmap](#roadmap)
- [Acknowledgements](#acknowledgements)

---

## What is GeoWatch?

GeoWatch is an AI-powered earth-observation and alerting system. Once it is running, it works
on its own: you draw the areas you care about on a map and it tells you when something
changes or a disaster is approaching.

It does two jobs:

**1. Satellite change detection for areas you watch.** Every time a new cloud-free
[Sentinel-2](https://sentinels.copernicus.eu/web/sentinel/missions/sentinel-2) image of a watched
area is published (about every 5 days), GeoWatch compares it with the same season one year
earlier and maps:

- **Deforestation**: forest that has been clear-cut.
- **Forest degradation**: selective logging and thinning.
- **Mining and excavation**: new open pits, spoil heaps and sediment-laden tailings ponds.
- **Possible illegal mining**: mining outside the licensed concessions you supply. It is
  raised to urgent if it is inside a protected area.
- **Burn scars**, kept separate so fires don't count as deforestation.
- **New flooding**: land that has become water.
- **Geology anomalies**: iron-oxide and clay alteration hot spots on exposed ground.

Each finding is a polygon with its area in hectares, a confidence score and a severity.
**Claude** (Anthropic's AI model) then reads the before/after imagery and the statistics and
writes an analyst-style report: a summary, a legality check, priority sites for field
verification, and the limitations of the analysis.

**2. Live hazard alerts, worldwide and for your areas.** Every 5 minutes GeoWatch pulls
real-time feeds from the UN/EU **GDACS**, **USGS**, **NASA EONET** and the **NOAA National
Hurricane Center**. These cover tropical cyclones and hurricanes, floods, earthquakes,
wildfires, volcanoes and droughts. For each watched area it also checks:

- the **10-day river discharge forecast** against that river's 20-year flood levels (river
  overflow warnings),
- the **7-day weather forecast** for extreme rain and storm-force gusts,
- whether any live disaster is **close enough to matter** (for example, a cyclone within 500 km
  or a wildfire within 30 km).

Alerts appear in the app, as phone or desktop notifications, and optionally in Slack, Microsoft
Teams, Discord, Google Chat or Telegram.

## Who it is for

| User | Typical use |
|---|---|
| **Environmental agencies and NGOs** | Watch protected areas and indigenous territories for illegal logging and mining, and get evidence (maps, hectares, coordinates) for enforcement. |
| **Mining regulators** | Compare actual excavation with licensed concession boundaries and spot unlicensed operations. |
| **Mining and forestry companies** | Monitor your own concessions, show compliance and track disturbance and rehabilitation. |
| **Disaster-risk and civil-protection teams** | One feed for cyclones, floods, quakes and fires, with river-overflow forecasts for your sites. |
| **Geologists** | Screen exposed ground for iron-oxide (gossan) and clay/hydroxyl alteration signatures. |
| **Researchers, journalists, communities** | Check what is happening on the ground anywhere on Earth, using only free and open data. |

## Features

- **Fully automatic.** There are no manual runs: feeds, forecasts and new satellite images are
  all handled by a built-in scheduler.
- **Draw-and-watch.** Search for a place, drag a rectangle (up to 2,500 km²) and click *Start
  watching*.
- **Legality checks.** Upload licensed concession and protected-area polygons (GeoJSON) and
  mining is checked against them.
- **AI reports.** Claude writes an analyst report for every run, with a template report used
  when no API key is set.
- **Live hazard map.** About 300 active global events, filterable by type, with severity
  colours, popups and links to the agencies' pages.
- **River-overflow forecasting.** GloFAS discharge is compared with 90th/95th/99th percentile
  flood levels from 20 years of data.
- **Notifications everywhere.** In-app alerts, Android notifications, Web Push (installed PWA),
  webhooks (Slack, Teams, Discord, Google Chat) and Telegram. You set separate thresholds for
  your areas and for the rest of the world.
- **Native Android app.** A first-run setup screen, background alert checks even when the app
  is closed, a clear "server unreachable" screen, and tapping a notification opens that event.
- **Light and dark mode.** *Auto* follows the device, or force Light or Dark, in both the web
  app and the Android app.
- **Mobile-first web app.** A responsive layout with a bottom tab bar on phones, installable
  as a PWA, and it opens offline with the last loaded data.
- **Open outputs.** Each run produces before/after/change PNGs, a `findings.geojson` (open it
  in QGIS or ArcGIS) and a Markdown report.
- **Free data, no accounts.** Imagery comes from Microsoft Planetary Computer, and all hazard
  feeds are public.

## Screenshots

| Live alerts (light) | Watched area with live conditions (dark) |
|---|---|
| ![Live alerts](docs/images/web-live-light.jpg) | ![Area view in dark mode](docs/images/web-area-dark.jpg) |

| Android: connect to your server | Android: live alerts | Android: dark mode |
|---|---|---|
| <img src="docs/images/android-setup.jpg" width="260" alt="Android setup screen"> | <img src="docs/images/android-live.jpg" width="260" alt="Android live alerts"> | <img src="docs/images/android-area-dark.jpg" width="260" alt="Android area view in dark mode"> |

## How it works

```mermaid
flowchart LR
    subgraph Sources["Free data sources"]
        S2["Sentinel-2 L2A<br/>(Planetary Computer)"]
        HZ["GDACS · USGS ·<br/>NASA EONET · NOAA NHC"]
        OM["Open-Meteo<br/>GloFAS river + weather"]
    end

    subgraph Server["GeoWatch server (Python)"]
        SCH["Scheduler<br/>5 min · 2 h · 3 h"]
        DET["Change detection<br/>cloud/haze mask → composites →<br/>spectral indices → change classes"]
        LEG["Licence and<br/>protected-area check"]
        AI["Claude report"]
        AW["Area watch<br/>river · weather · nearby"]
        DB[("SQLite")]
        API["FastAPI<br/>REST + web app"]
        NT["Notifier"]
    end

    subgraph Clients["You"]
        WEB["Web app / PWA"]
        AND["Android app"]
        CH["Slack · Teams · Discord ·<br/>Telegram · Web Push"]
    end

    S2 --> DET --> LEG --> AI --> DB
    HZ --> SCH
    OM --> AW
    SCH --> DET
    SCH --> AW --> DB
    SCH --> DB
    DB --> API --> WEB
    API --> AND
    DB --> NT --> CH
```

| Job | How often | What it does |
|---|---|---|
| Hazard feeds | every 5 min | Pulls GDACS, USGS, NASA EONET and NOAA NHC, stores new or escalated events, links them to nearby watched areas and sends notifications. |
| Area forecasts | every 3 h | River discharge vs flood levels (10 days) and heavy rain and gusts (7 days) for each area. |
| Imagery watch | every 2 h | Checks whether a new clear Sentinel-2 image covers an area, and if so queues a satellite analysis. |
| Safety net | every 1 h | Re-runs any area whose own check interval has passed. |

Satellite analyses run one at a time in a background worker, so the server stays responsive. A
typical 50 km² area takes 2 to 5 minutes.

## Quick start

**Requirements:** Python 3.11 or newer (developed on 3.13), Windows, macOS or Linux, and an
internet connection. No accounts are needed for the data.

```bash
git clone https://github.com/Funkevi/geowatch.git
cd geowatch
python -m venv .venv

# Windows
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m geowatch serve

# macOS / Linux
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m geowatch serve
```

Open **http://localhost:8000**. Within a few seconds the *Live alerts* tab fills with active
disasters worldwide. Go to *My areas*, click **▶ Add the Peru mining example** and wait about 4 minutes
to see a full satellite analysis of a real gold-mining region.

**Optional: AI reports.** Sign in to the Claude API once with `ant auth login`, or set an API
key:

```bash
export ANTHROPIC_API_KEY=sk-ant-...        # Windows PowerShell: $env:ANTHROPIC_API_KEY="sk-ant-..."
```

Without a key, GeoWatch still works and writes a template report instead.

## Step-by-step guide

### 1. Start the server

```bash
python -m geowatch serve            # only this computer can open it
python -m geowatch serve --lan      # phones and PCs on your network can open it too
```

With `--lan`, the server prints the address to open on other devices, for example
`http://192.168.1.20:8000`. Keep this window open: GeoWatch only monitors and sends alerts while
the server is running. For around-the-clock monitoring, run it on an always-on PC or a small
server.

### 2. Explore live alerts

The **Live alerts** tab lists active disasters worldwide, newest and most severe first.

- Use the chips to filter by type: *Cyclones, Floods, Quakes, Fires, Volcanoes, Mining &
  forest, Drought*, or *My areas* for events near your watched areas.
- Switch between **Warnings & severe** and **Everything**.
- Click an event to fly the map to it. The popup links to the agency's full report.
- The 🔔 bell counts unread alerts for you.

### 3. Watch an area

1. Open **My areas → Watch a new area**.
2. Search for a place, or pan and zoom the map to it.
3. Click **✏️ Draw a box on the map** and drag a rectangle over the region (up to 2,500 km²,
   about 50 × 50 km).
4. Give it a name and choose how often to re-check it as a fallback (weekly, every 2 weeks or
   monthly). New images trigger checks automatically anyway.
5. *Optional:* upload GeoJSON of **licensed mining concessions** and **protected areas**. Mining
   outside a concession is then flagged as *possible illegal mining*, and raised to *urgent*
   inside a protected area.
6. Click **Start watching**.

The first satellite analysis starts immediately, and you can watch its progress on screen. From
then on everything runs on its own.

### 4. Read the results

Open an area to see:

- **Live conditions:** the river level against its flood level, the rain and wind forecast,
  hazards nearby and the satellite status.
- **The map:** switch between *Changes*, *Before*, *After* and *Plain map*. The legend shows each
  change class.
- **Findings:** each detected site with its type, severity, area in hectares, confidence and
  licence status. Click one to zoom to it. You can mark it **confirmed** or a **false alarm**,
  which helps you track field checks.
- **Report:** the AI-written analysis. Download it with `findings.geojson` and the images from
  `data/runs/<id>/`.

### 5. Choose how you get alerts

Open **Settings**:

| Setting | Recommended |
|---|---|
| Events in or near my areas | *Watches, warnings and severe* |
| Disasters anywhere in the world | *Severe only* |
| Notifications on this device | On (PWA or Android app) |
| Slack / Teams / Discord / Google Chat | Paste an *incoming webhook* URL |
| Telegram | A bot token from **@BotFather** and your chat ID from **@userinfobot** |
| Appearance | Auto, Light or Dark |

Click **Send test alert** to check every channel you have set up.

## Android app

A native Android app (Android 8.0 or newer) that connects to your GeoWatch server.

### Install

1. Build the APK (see below), or download `GeoWatch.apk` from this repository's
   [Releases](https://github.com/Funkevi/geowatch/releases) page if one has been published.
2. On the computer, run `python -m geowatch serve --lan` and note the address it prints. On
   Windows, allow Python through the firewall on **private** networks if asked.
3. Copy `GeoWatch.apk` to the phone (USB, Google Drive or email) and open it. Android asks once
   for permission to install apps from that source.
4. Open **GeoWatch**, enter the server address (and access code, if you set one), tap
   **Connect** and allow notifications.

Alternatively, with USB debugging on, run `adb install GeoWatch.apk`.

### What it does

- **Background alerts.** The phone checks the server about every 15 minutes (the shortest
  interval Android allows), including when the app is closed and after a restart. Only alerts
  that pass your Settings thresholds notify you. Severe alerts use a high-priority channel.
- **Tap to open.** Tapping a notification opens the event on the map, or the affected area.
- **Clear errors.** If the server can't be reached, you get a *Can't reach the GeoWatch server*
  screen with **Try again** and **Change server**.
- **Light and dark mode** for both the app's own screens and the system bars.
- **Native behaviour.** The back button steps back through GeoWatch's screens, links to agency
  pages open in your browser, and GeoJSON files can be uploaded from the phone.

> The phone needs to reach the server. On the same Wi-Fi, use the `--lan` address. To get alerts
> anywhere, expose the server securely (see [Install as a web app](#install-as-a-web-app-pwa)) and
> enter that address in the app.

### Build the APK

Requirements: **JDK 17+** (Android Studio's bundled JBR works) and the **Android SDK** (platform 36).

```powershell
cd android
# Optional: edit devenv.ps1 if your JDK, SDK or cache folders differ from the defaults
.\make-key.ps1      # once: creates your private signing key (git-ignored)
.\build.ps1         # builds and signs ..\GeoWatch.apk
.\emulator.ps1      # optional: start the test emulator
```

On macOS or Linux, set `JAVA_HOME` and `ANDROID_HOME` and run `./gradlew assembleRelease`.

> **Keep `android/geowatch-release.jks` and `android/keystore.properties` safe and private.**
> Every update to an installed app must be signed with the same key. Raise `versionCode` in
> `android/app/build.gradle.kts` for each release.

## Install as a web app (PWA)

The web app can be installed on any device and can receive **push notifications even when
closed**. Browsers only allow this over **https** or on `localhost`.

| Where you open it | Use in browser | Install | Push notifications |
|---|---|---|---|
| The server's own computer, `http://localhost:8000` | ✅ | ✅ | ✅ |
| Another device on the same Wi-Fi, `--lan` (http) | ✅ | ❌ | ❌ (use the Android app or Telegram) |
| Any device, through an **https** address | ✅ | ✅ | ✅ (iPhone: iOS 16.4+, after *Add to Home Screen*) |

The simplest private way to get an https address is [Tailscale](https://tailscale.com). Install
it on the server and your phone, then run:

```bash
tailscale serve --bg 8000
```

Open the `https://<machine>.<tailnet>.ts.net` address on the phone, install it (Android: **Install
app**; iPhone: **Share → Add to Home Screen**), then turn on **Settings → Notifications on this
device**. You can also run the server with your own certificate:
`python -m geowatch serve --cert cert.pem --key key.pem`.

## Command line

```bash
python -m geowatch serve [--lan] [--host H] [--port P] [--cert F --key F]
python -m geowatch add "Madre de Dios" -70.60 -12.95 -70.40 -12.80 --every 7 \
       --concessions concessions.geojson --protected parks.geojson
python -m geowatch run 1                                   # analyse area 1 now
python -m geowatch run 1 --baseline 2023-06-01 2023-08-31 --current 2025-06-01 2025-08-31
python -m geowatch run-due                                 # for cron / Task Scheduler
python -m geowatch list
```

Bounding boxes are `min_lon min_lat max_lon max_lat` in WGS84 degrees.

## REST API

Interactive documentation is served at **`/docs`** (Swagger UI).

| Method | Path | Purpose |
|---|---|---|
| `GET` / `POST` | `/api/aois` | List or create watched areas |
| `GET` / `PATCH` / `DELETE` | `/api/aois/{id}` | Read, update or delete an area |
| `POST` | `/api/aois/{id}/run` | Queue a satellite analysis now |
| `POST` | `/api/demo` | Create and run the La Pampa demo |
| `GET` | `/api/runs`, `/api/runs/{id}` | Analysis runs and their progress |
| `GET` | `/api/runs/{id}/report` | Markdown report |
| `GET` | `/api/runs/{id}/files/{name}` | `before.png`, `after.png`, `change.png`, `findings.geojson` |
| `GET` | `/api/alerts`, `/api/alerts.geojson` | Satellite findings (filter with `?min_severity=high`) |
| `POST` | `/api/alerts/{id}/status?status=confirmed\|dismissed` | Record a field check |
| `GET` | `/api/events?scope=global\|areas&min_level=orange&hours=72` | Live hazard events |
| `GET` | `/api/events/unread` | Unread alerts that pass your thresholds |
| `POST` | `/api/feeds/refresh` | Poll the hazard feeds now |
| `GET` / `PUT` | `/api/settings` | Alert thresholds and channels |
| `POST` | `/api/settings/test` | Send a test alert |
| `GET` | `/api/push/key`, `POST` `/api/push/subscribe` | Web Push |
| `GET` | `/api/status` | Feed health and the analysis queue |

When `GW_ACCESS_TOKEN` is set, every API call needs the access code, either in an
`X-GeoWatch-Key` header or through the cookie set by `POST /api/login`.

## Configuration

GeoWatch is configured with environment variables. Everything has a sensible default.

| Variable | Default | Meaning |
|---|---|---|
| `GW_ACCESS_TOKEN` | *(none)* | Access code for the app and API. **Set this whenever other devices can reach the server.** |
| `ANTHROPIC_API_KEY` | *(none)* | Enables AI reports (or sign in with `ant auth login`) |
| `GW_CLAUDE_MODEL` | `claude-opus-5-5` | Model used for reports |
| `GW_USE_CLAUDE` | `1` | `0` = template reports only |
| `GW_ALERT_WEBHOOK` | *(none)* | Fallback webhook URL (the Settings page takes precedence) |
| `GW_PUSH_CONTACT` | `mailto:geowatch-admin@example.com` | Contact sent to push services; use your own `mailto:` or https URL |
| `GW_DATA_DIR`, `GW_DB` | `./data`, `./data/geowatch.db` | Where runs and the database are stored |
| `GW_MAX_AREA_KM2` | `2500` | Largest area one watch may cover |
| `GW_WINDOW_DAYS` | `90` | Length of each compositing window (raise it in persistently cloudy regions) |
| `GW_MAX_SCENE_CLOUD` | `60` | Skip scenes with more cloud than this percentage |
| `GW_MAX_SCENES_PER_TILE` | `10` | Use only the N clearest scenes per tile |
| `GW_MAX_PIXELS` | `2500000` | Above this, resolution is coarsened automatically |
| `GW_HAZE_SCENE_HOT`, `GW_HAZE_PIXEL_HOT` | `0.03` | Smoke and haze screening (Haze Optimised Transform) |
| `GW_SCHEDULER_MINUTES` | `60` | Safety-net check interval |

**Detector thresholds** can be tuned per region:

| Variable | Default | Meaning |
|---|---|---|
| `GW_FOREST_NDVI` | `0.60` | NDVI above which a pixel counts as forest |
| `GW_CLEARCUT_DNDVI` | `-0.30` | NDVI drop that counts as clear-cut |
| `GW_DEGRADATION_DNDVI` | `-0.12` | Smaller drop that counts as degradation |
| `GW_MINING_BSI` | `0.12` | Bare Soil Index of fresh pits and spoil |
| `GW_BURN_DNBR` | `0.27` | NBR drop that counts as a burn |
| `GW_WATER_MNDWI` | `0.10` | MNDWI above which a pixel counts as water |
| `GW_MIN_HA_DEFOREST`, `GW_MIN_HA_MINING`, … | `0.3`–`2` ha | Smallest patch reported, per class |

## Detection methods

GeoWatch uses transparent, explainable **spectral-index change rules**. Every alert can be traced
back to the numbers behind it.

**Pre-processing**

1. Search Sentinel-2 L2A scenes for the baseline window (the same season one year earlier) and
   the current window, and keep the clearest scenes per tile.
2. Mask clouds, shadows and snow with the Scene Classification Layer (SCL), and correct the
   processing-baseline offset on scenes from 2022 onward.
3. Screen out smoke and haze with the Haze Optimised Transform (HOT), both per date and per
   pixel.
4. Build a per-pixel **median composite** for each window, in the local UTM projection.

**Indices:** NDVI (vegetation), NBR (burn), BSI (bare soil), MNDWI (water), NDBI, iron oxide
(B4/B2), clay/hydroxyl (B11/B12) and ferrous minerals (B11/B8).

**Change classes**

| Class | Rule (simplified) |
|---|---|
| Deforestation | Was forest (NDVI > 0.6), NDVI fell by more than 0.3 and is no longer forest |
| Degradation | Still forest, but NDVI fell by more than 0.12 |
| Mining | Was vegetated, is now very bright bare ground (high BSI), plus new turbid ponds next to it |
| Burn scar | Large NBR drop with NBR still low, kept out of deforestation |
| Flooding | New water that isn't a mining pond |
| Geology anomaly | Iron-oxide or clay index hot spots on exposed ground |

The masks are cleaned with morphological filters, split into separate patches, turned into
polygons and filtered by minimum area. Mining patches are then intersected with the concession
and protected-area polygons to set their **licence status** and **severity**.

## Data sources

| Data | Provider | Used for |
|---|---|---|
| Sentinel-2 L2A (10 m, ~5-day revisit) | ESA Copernicus, via [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com) | Change detection |
| GDACS | UN OCHA and the European Commission JRC | Cyclones, floods, earthquakes, volcanoes, wildfires, droughts |
| Earthquake feed (M4.5+) | [USGS](https://earthquake.usgs.gov) | Earthquakes |
| EONET v3 | [NASA](https://eonet.gsfc.nasa.gov) | Storms, wildfires, volcanoes |
| Current storms | [NOAA National Hurricane Center](https://www.nhc.noaa.gov) | Atlantic and Pacific hurricanes |
| GloFAS river discharge | Copernicus EMS, via [Open-Meteo](https://open-meteo.com) | River-overflow forecasts |
| Weather forecast | [Open-Meteo](https://open-meteo.com) | Heavy rain and wind gusts |
| Basemap imagery | Esri World Imagery | Map background |
| Place search | OpenStreetMap Nominatim | Finding places |

## Accuracy and limitations

- **Calibrate before enforcement.** The detectors use global default thresholds. Check them
  against a few known sites in your region and adjust the `GW_*` thresholds before treating
  alerts as evidence.
- **"Possibly illegal" means unlicensed**: no concession polygon you provided covers the site. It
  is not proof of illegality, and it only works if your concession data is complete.
- **Clouds.** Persistent cloud (for example, the Amazon or Congo in the wet season) can leave
  gaps. Each run reports its cloud-free coverage. Widen `GW_WINDOW_DAYS` if needed. Radar
  (Sentinel-1) is on the roadmap.
- **Resolution.** At 10 m, very small workings (under about 0.3 ha) and fine selective logging
  may be missed.
- **Coverage.** Satellite checks cover **only the areas you watch**. GeoWatch doesn't scan the
  whole planet for deforestation.
- **Hazard levels** come from the source agencies. GeoWatch raises a strong cyclone's level based
  on its wind speed when GDACS rates it too low. The same storm may appear from more than one
  agency.
- **River forecasts** are model output on a grid of about 5 km, so small streams and flash
  floods are not captured.
- **AI reports** are written by a language model from the detection data. Treat them as a
  well-informed first draft, not a final assessment.

## Security

- **Set `GW_ACCESS_TOKEN`** whenever the server can be reached from other devices (`--lan`,
  Tailscale or the internet). Without it, anyone who can reach the server can view and change
  your areas and settings.
- `data/vapid_private.pem` identifies your server to the push services. It is created on first
  run and git-ignored. Keep it private; deleting it unsubscribes every device.
- The Android signing key (`android/*.jks`, `android/keystore.properties`) is git-ignored. Never
  commit it.
- The Telegram bot token is stored in the local database and masked in the API.

## Project structure

```
geowatch/
├── geowatch/               Python package (server)
│   ├── api.py              FastAPI app: REST API, access control, serves the web app
│   ├── jobs.py             Scheduler jobs and background analysis queue
│   ├── imagery.py          Sentinel-2 search, cloud/haze masking, median composites
│   ├── indices.py          Spectral indices
│   ├── detect.py           Change classes, vectorisation, statistics
│   ├── monitor.py          One full analysis run: imagery → detection → report → alerts
│   ├── report.py           Claude-written and template reports
│   ├── feeds.py            GDACS, USGS, NASA EONET, NOAA NHC
│   ├── area_watch.py       River, weather and nearby-hazard checks per area
│   ├── notify.py, push.py  Webhook, Telegram and Web Push delivery
│   ├── store.py            SQLite storage
│   ├── config.py           Settings and thresholds (environment variables)
│   └── __main__.py         Command line
├── web/                    Single-page web app (Leaflet), PWA manifest, service worker, icons
├── android/                Native Android app (Java, no third-party libraries)
│   ├── app/src/main/java/app/geowatch/   MainActivity, SetupActivity, AlertJob, Notifier, …
│   ├── build.ps1, make-key.ps1, emulator.ps1, devenv.ps1
├── tests/                  Detection tests on synthetic scenes
├── docs/images/            README images
└── requirements.txt
```

## Development

```bash
python -m pytest -q          # detection tests: clear-cut, mining pit + pond, burn scar, flood, cloud gaps
```

The tests build synthetic Sentinel-2 scenes containing a clear-cut, a mining pit with a
tailings pond, a burn scar and floodwater. They check that each is detected, kept apart from
the others, licence-checked, and that cloud gaps don't cause false alerts.

The web app is plain HTML, CSS and JavaScript in `web/index.html`, with no build step. Edit it
and reload. The Android app is plain Java with no dependencies beyond the Android SDK.

## Roadmap

- Sentinel-1 radar for cloud-proof detection
- A trained segmentation model (for example U-Net) alongside the spectral rules
- River turbidity monitoring downstream of mines
- Merging the same storm reported by several agencies
- Email and SMS alerts, PDF export, multi-user accounts
- A Play Store release of the Android app

## Acknowledgements

Contains modified Copernicus Sentinel data, processed through Microsoft Planetary Computer.
Hazard data © GDACS (UN OCHA / EC JRC), USGS, NASA EONET and NOAA. River and weather forecasts
by Open-Meteo using Copernicus GloFAS. Basemap © Esri. Place search © OpenStreetMap
contributors. Maps by [Leaflet](https://leafletjs.com). AI reports by
[Claude](https://www.anthropic.com/claude).
