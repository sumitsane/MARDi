# MARDi

**M**etadata for **A**RD: interactive **R**endering and **D**ata validation.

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

## Architecture
+---------------------+        HTTP        +---------------------+
|  Streamlit frontend |  --------------->  |  FastAPI backend    |
|  (fronted.py)       |                    |  (backend.py)       |
|                     |  <---------------  |                     |
|  - upload XML       |   JSON responses   |  - parse XML        |
|  - edit thresholds  |                    |  - build STAC Item  |
|  - map preview      |                    |  - validate STAC    |
|  - download JSON-LD |                    |  - read config.yaml |
+---------------------+                    +---------------------+

