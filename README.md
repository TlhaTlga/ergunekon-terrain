# ergunekon-terrain

**English** · [Türkçe](README.tr.md)

[![tests](https://github.com/TlhaTlga/ergunekon-terrain/actions/workflows/tests.yml/badge.svg)](https://github.com/TlhaTlga/ergunekon-terrain/actions/workflows/tests.yml)
![Python 3.12](https://img.shields.io/badge/Python%203.12-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-009688)
![three.js](https://img.shields.io/badge/three.js-000000)
[![License](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

An explainable terrain planning simulator for training. Draw a box on the world map: it downloads open data for that area, builds a 3D model, and answers questions such as "how long does it take to get there?" and "what can an observer see?".

![A 3D village with three routes and the area an observer can see](docs/ekran-goruntusu.jpg)

Blue is the fastest walk, purple is a walk that stays out of the observer's sight, and green is the vehicle route on the road network. Yellow ground is visible to the observer. Violet ground is hidden behind buildings.

> This is a student portfolio project. It uses only public data and is not meant for real operations. The interface, the code comments and the detailed docs are in Turkish.

## Features

- **Routes:** fastest walk, concealed walk and vehicle route, found with A*
- **Visibility:** what an observer sees, including Earth curvature and buildings
- **Convoys:** length, arrival of the first and last vehicle, march table and animation
- **Risk analysis:** which road closures cost the most time, where the terrain favors an ambush, which hills dominate the area
- **Plans:** save several plans, compare them side by side and print a one-page briefing
- **Explainability:** results are labeled as data, model, assumption or unknown

## Run it

```bash
git clone https://github.com/TlhaTlga/ergunekon-terrain.git && cd ergunekon-terrain
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python service/app.py          # opens at http://127.0.0.1:8000
```

Draw a box with sides of 1 to 40 km and press "Analiz et". No API key is needed. The first preparation of an area downloads its data and usually takes about a minute. After that it opens from disk.

## How it works

1. **Data:** [`terrain/sources`](terrain/sources) downloads elevation, land cover, roads, buildings and satellite images.
2. **Grid:** everything is placed on one metric grid. Cells are 10 m for areas up to 5 km and 30 m for larger ones.
3. **Speed:** walking speed comes from Tobler's hiking function and the ground type. Vehicle speed comes from the road class and the slope along the road.
4. **Browser:** visibility and routes are computed in [`engine.js`](service/static/engine.js), so they update right after a click. It mirrors the Python code in [`terrain/analysis`](terrain/analysis).

## Does the model match reality?

I compared it with public GPS tracks from two regions, Uludağ and eastern Ankara. The table shows the vehicle travel time error per track, with stops removed. Tuned results are measured on tracks that were not used for tuning.

| Vehicle model | Uludağ (12 tracks) | Eastern Ankara (14 tracks) |
|---|---|---|
| Current | 53% | 24% |
| Tuned on the same region | 14% | 20% |
| Tuned on the other region | 52% | 28% |

With this few tracks the numbers are only a first indication. Tuning helps inside a region but does not carry over to another one, so I did **not** apply it. Instead, the app shows a time range next to each route, based on the errors measured on these tracks. Details are in [docs/04](docs/04-dogrulama.md) and [docs/05](docs/05-kalibrasyon.md) (Turkish).

## Tests

```bash
python -m pytest
```

169 tests run without any downloaded data. They check that the code follows its rules, for example that A* finds the same cost as Dijkstra. They do not prove that the model is right in the field.

## Limits

- Most building heights are unknown and assumed to be 6 m.
- In areas larger than 5 km, many small buildings are drawn but are too small for the 30 m grid to block movement or sight.
- Weather, season, traffic and night are not modeled.
- Visibility has not been checked in the field.

## Ideas for later

- Separate vehicle profiles, such as armored vehicles
- A third region for calibration
- A Spring application layer

## How it was built

Developed with AI assistance (Claude). Commits written with AI are marked with a `Co-Authored-By` line.

## Data and license

The code is licensed under MIT. Downloaded data is not in this repository and keeps its own terms:

- **Elevation:** Copernicus DEM GLO-30, © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA
- **Land cover:** © ESA WorldCover project 2021, contains modified Copernicus Sentinel data (CC BY 4.0)
- **Roads, waterways and GPS tracks:** © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL)
- **Buildings:** Overture Maps Foundation (ODbL)
- **Satellite images:** Esri, Maxar, Earthstar Geographics and the GIS User Community, or Sentinel-2 cloudless by EOX (CC BY-NC-SA 4.0). Display only, non-commercial use.

Bundled libraries, 3D models, the font and the photo keep their own licenses. Sources are in the `KAYNAK.txt` files next to them.
