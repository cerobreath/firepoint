<p align="center">
  <img src="docs/images/readme/logo-light.svg#gh-light-mode-only" width="300" alt="Fire Point">
  <img src="docs/images/readme/logo-dark.svg#gh-dark-mode-only" width="300" alt="Fire Point">
</p>

<h3 align="center">where to look first after a strike</h3>

<p align="center">
  Copernicus Sentinel-1, Sentinel-2, Sentinel-3 · Raspberry Pi 5 with a Kurbas-640 thermal camera · operator console
</p>

<p align="center">
  <a href="LICENSE#gh-light-mode-only"><img alt="Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-1A1914?style=for-the-badge&labelColor=1A1914"></a><a href="LICENSE#gh-dark-mode-only"><img alt="Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-E6DCC3?style=for-the-badge&labelColor=E6DCC3"></a>
  <a href="https://github.com/cerobreath/firepoint/actions/workflows/ci.yml#gh-light-mode-only"><img alt="CI build status" src="https://img.shields.io/github/actions/workflow/status/cerobreath/firepoint/ci.yml?style=for-the-badge&label=CI&labelColor=1A1914&color=1A1914"></a><a href="https://github.com/cerobreath/firepoint/actions/workflows/ci.yml#gh-dark-mode-only"><img alt="CI build status" src="https://img.shields.io/github/actions/workflow/status/cerobreath/firepoint/ci.yml?style=for-the-badge&label=CI&labelColor=E6DCC3&color=E6DCC3"></a>
  <a href="https://taikai.network/cassinihackathons/hackathons/space-for-peace-resilience#gh-light-mode-only"><img alt="CASSINI Hackathon 2026" src="https://img.shields.io/badge/CASSINI_Hackathon-2026-1A1914?style=for-the-badge&labelColor=1A1914"></a><a href="https://taikai.network/cassinihackathons/hackathons/space-for-peace-resilience#gh-dark-mode-only"><img alt="CASSINI Hackathon 2026" src="https://img.shields.io/badge/CASSINI_Hackathon-2026-E6DCC3?style=for-the-badge&labelColor=E6DCC3"></a>
</p>

<p align="center">
  <a href="#quick-start"><b>Run the demo</b></a> ·
  <a href="#contributing">Contributing</a>
</p>

<p align="center">
  <a href="https://youtu.be/_89t6ZkStUM"><img src="docs/images/readme/video.jpg" width="100%" alt="Preview of the Fire Point promo video: the title Where to look first after a strike next to a live thermal frame from the Raspberry Pi 5, with green boxes around a warm moving person and two hot spots, and the line Sentinel-1/2/3 plus Pi 5 thermal."></a>
</p>

<p align="center">
  <a href="https://youtu.be/_89t6ZkStUM"><b>▶ Watch the promo video</b></a>
</p>

---

Fire Point tells a field crew where to point a thermal camera first after a strike or a fire. Copernicus satellites screen the area around aid and emergency sites, a Raspberry Pi 5 with a thermal camera checks the spot, and an operator confirms or rejects every finding. Built in one weekend for the [CASSINI Hackathon 2026](https://taikai.network/cassinihackathons/hackathons/space-for-peace-resilience), Fire Point challenge.

## Features

- **Satellite screening** with Sentinel-1 radar, Sentinel-2 and Sentinel-3 fire data finds fires, burn scars, damage and blocked roads near designated sites.
- **Thermal node** on a Raspberry Pi 5 with the Kurbas-640 spots hot spots and moving people at 10 fps, and keeps working without a network.
- **One queue** for the operator: satellite and ground evidence on one offline map, ranked, with the reason for each item.
- **Nothing happens on its own**: a person confirms every item, and every decision goes into a log that cannot be edited.
- **Open source**, Apache-2.0. Everything here runs on synthetic data.

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/pipeline-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/readme/pipeline-light.svg">
    <img src="docs/images/readme/pipeline-light.svg" width="880" alt="How Fire Point works: satellite screening with Sentinel-1, Sentinel-2 and Sentinel-3 and a Raspberry Pi 5 thermal node both feed one inspection queue at the ground station. The node keeps an offline outbox and syncs when the link returns. An operator confirms or rejects every item, and each decision goes into a hash chain.">
  </picture>
</p>

## Quick start

You need Docker with Compose and `make`.

```sh
git clone https://github.com/cerobreath/firepoint.git
cd firepoint/ground
make dev && make seed    # http://localhost:5173
```

Press **Sign in with Microsoft** (a local mock signs you in as Demo Operator) and work through the demo queue. `make down` stops it.

## Contributing

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]' -e './edge[desktop,dev]' -e './ground[dev]' -e './eval[dev]'
.venv/bin/python -m pytest -q tests
(cd ground/web && npm ci && npm run verify)
```

---

<sub>Apache-2.0 · Copyright 2026 Bogdan Nahornyy, Denys Lysenok, Andrii Savenko, Mariia Chornonoh · Contains modified Copernicus Sentinel data · [third-party notices](NOTICE)</sub>
