# MARDi

**M**etadata for **A**RD: **R**endering and **D**ata validation **i**nteractively.

A two-tier web application for building, visualising, and validating **CEOS-ARD** (Analysis Ready Data) semantic metadata as **STAC Items**. Upload mission metadata, review and gap-fill the CEOS-ARD threshold fields, preview the spatial and temporal extent on a map, and download a schema-validated STAC JSON-LD document.

MARDi is format-agnostic: mission behaviour is driven by `config.yaml` and a pluggable parser registry, not by code branches. Any ARD mission whose metadata can be reduced to a mission-neutral record — identifier, platform, instrument, acquisition time, EPSG, bbox, assets — can be onboarded by adding a parser and a configuration entry. The STAC generation, validation, and UI layers need no changes.

The repository currently includes example parsers and configuration for two formats, provided as reference implementations of the onboarding pattern. Additional formats can be added without touching the core application.

---

## Features

- Pluggable parser registry with a stable mission-neutral output contract; onboarding a new format means writing a detector and a parser, not editing the endpoints.
- CEOS-ARD crosswalk to Product Family Specifications and OGC RAINBOW CRS/property URIs.
- Gap-filling UI for CEOS-ARD threshold fields (platform, instrument, EPSG, atmospheric correction, cloud mask, DEM reference, speckle filtering).
- Folium map preview of the spatial extent (bbox as a red rectangle) with the temporal extent shown alongside.
- STAC Item generation with the `ceos-ard`, `projection`, `processing`, `eo`/`sar`, and `sat` extensions.
- Schema validation via `stac-valid`; download is locked until the Item passes.
- Configuration-driven: extensions, defaults, asset templates, and crosswalk entries live in `config.yaml`.

---

## Requirements

Python 3.10+.

~~~
fastapi
uvicorn[standard]
python-multipart
lxml
requests
pystac
stac-valid
pyyaml
streamlit
folium
streamlit-folium
~~~

> The validator is published as **`stac-valid`** but imported as `import stac_validator`.

~~~
pip install -r requirements.txt
~~~

---

## Running locally

**1. Backend** (repo root):

~~~
python -m uvicorn backend:app --reload --port 8000
~~~

API at `http://127.0.0.1:8000`; health check at `GET /health`.

**2. Frontend** (second terminal):

~~~
streamlit run fronted.py
~~~

Open the printed URL (typically `http://localhost:8501`). The frontend targets `http://127.0.0.1:8000` via the `API_URL` constant at the top of `fronted.py`.

---

## Usage

1. Upload a mission metadata file.
2. Review the detected CEOS-ARD family and glossary definition.
3. Gap-fill the threshold fields (atmospheric correction + cloud mask for optical; DEM reference + speckle filtering for radar).
4. Inspect the spatial extent on the map and the temporal extent below it.
5. Generate the STAC JSON-LD — validated against STAC core and every declared extension.
6. Download the validated Item. The button is locked on validation failure, with the error type and message shown instead.

---

## Supported formats

The core application is format-independent. Whether a given metadata file can be processed depends on whether a parser exists for its format and a matching entry exists in `config.yaml`.

**Included in this repository (reference implementations):**

| Format | Status |
|---|---|
| Landsat 8/9 MTL XML | Implemented, validated end-to-end |
| NISAR ISO 19115-2 XML | Implemented, validated end-to-end |

These two are examples of the onboarding pattern, not the boundary of what MARDi can handle. Adding a third format requires no changes to the backend endpoints, STAC generation, validation, or UI.

---

## Contributing

Fork, branch, commit, push, open a PR. Prefer `config.yaml` changes over parser edits; add a parser branch only when the source XML differs structurally from the existing formats.

---

## License

The documentation, configuration files, and other non-software content in this repository are licensed under the [Creative Commons Attribution-NonCommercial 4.0 International License (CC BY-NC 4.0)](https://creativecommons.org/licenses/by-nc/4.0/).

You are free to share and adapt this content for non-commercial purposes, provided you give appropriate credit, provide a link to the license, and indicate if changes were made. Commercial use is not permitted.

The source code (`backend.py`, `fronted.py`) is licensed separately. See `LICENSE-CODE` for terms.
