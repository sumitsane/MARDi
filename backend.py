from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import JSONResponse
from lxml import etree
import requests
import pystac
from stac_validator import stac_validator
from datetime import datetime, timezone
import tempfile
import traceback
import os
import re
import json
import yaml
from copy import deepcopy

# ----------------------------------------------------------------------
# Load configuration
# ----------------------------------------------------------------------
CONFIG_PATH = os.environ.get("CEOS_ARD_CONFIG", "config.yaml")
with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)

CEOS_OGC_CROSSWALK = CONFIG["ceos_ogc_crosswalk"]
LANDSAT_BAND_SPECS = CONFIG["landsat_band_specs"]
EXTENSIONS = CONFIG["extensions"]
DEFAULT_PROPERTIES = CONFIG["default_properties"]
NISAR_DEFAULTS = CONFIG["nisar_defaults"]
NISAR_ASSET_TEMPLATES = CONFIG["nisar_asset_templates"]
LANDSAT_QA_ASSET = CONFIG["landsat_qa_asset"]

app = FastAPI(title="CEOS-ARD Semantic Metadata Enricher")


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def parse_safe_datetime(dt_str: str) -> datetime:
    if not dt_str:
        return datetime.now(timezone.utc)
    cleaned = dt_str.strip().replace("Z", "+00:00")
    cleaned = re.sub(r"(\.\d{6})\d+", r"\1", cleaned)
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.now(timezone.utc)


def resolve_ogc_rainbow_crs(epsg_code: str) -> dict:
    code = "".join(filter(str.isdigit, str(epsg_code))) or "4326"
    uri = f"http://www.opengis.net/def/crs/EPSG/0/{code}"
    try:
        resp = requests.get(
            uri, headers={"Accept": "application/json"}, timeout=5, allow_redirects=True
        )
        if resp.status_code == 200:
            try:
                data = resp.json()
                label = data.get("prefLabel") or data.get("label") or f"EPSG:{code}"
            except Exception:
                label = f"EPSG:{code}"
            return {"uri": uri, "label": label, "verified": True, "epsg": code}
    except Exception:
        pass
    return {"uri": uri, "label": f"EPSG:{code}", "verified": False, "epsg": code}


def _fmt_href(template: str, **kwargs) -> str:
    return template.format(**kwargs)


def parse_mission_xml(xml_bytes: bytes) -> dict:
    root = etree.fromstring(xml_bytes)
    xml_text = etree.tostring(root, encoding="unicode")

    # -------------------- Landsat --------------------
    if "LANDSAT_METADATA_FILE" in xml_text or root.findtext(".//SPACECRAFT_ID") is not None:
        utm_zone = root.findtext(".//UTM_ZONE") or "43"
        epsg = f"326{utm_zone.zfill(2)}"

        ul_lat = float(root.findtext(".//CORNER_UL_LAT_PRODUCT") or 19.3)
        ul_lon = float(root.findtext(".//CORNER_UL_LON_PRODUCT") or 72.7)
        lr_lat = float(root.findtext(".//CORNER_LR_LAT_PRODUCT") or 18.9)
        lr_lon = float(root.findtext(".//CORNER_LR_LON_PRODUCT") or 73.1)

        assets = []
        for idx, b_key in enumerate(LANDSAT_BAND_SPECS.keys(), start=2):
            fname = root.findtext(f".//FILE_NAME_BAND_{idx}") or f"LC09_{b_key}.TIF"
            assets.append(
                {
                    "key": b_key,
                    "href": f"./{fname}",
                    "media_type": "image/tiff; application=geotiff; profile=cloud-optimized",
                    "roles": ["data", "reflectance"],
                    "band_info": LANDSAT_BAND_SPECS[b_key],
                }
            )

        qa_file = root.findtext(".//FILE_NAME_QUALITY_L2_PIXEL") or "LC09_QA_PIXEL.TIF"
        assets.append(
            {
                "key": LANDSAT_QA_ASSET["key"],
                "href": _fmt_href(LANDSAT_QA_ASSET["href"], qa_file=qa_file),
                "media_type": LANDSAT_QA_ASSET["media_type"],
                "roles": LANDSAT_QA_ASSET["roles"],
            }
        )

        date_acq = (root.findtext(".//DATE_ACQUIRED") or "2026-01-01").strip()
        center_time = (root.findtext(".//SCENE_CENTER_TIME") or "05:30:00Z").strip()

        return {
            "mission_type": "landsat_sr",
            "id": (root.findtext(".//LANDSAT_PRODUCT_ID") or "LC09_L2SP_UNKNOWN").strip(),
            "platform": (root.findtext(".//SPACECRAFT_ID") or "LANDSAT_9").strip(),
            "instrument": (root.findtext(".//SENSOR_ID") or "OLI_TIRS").strip(),
            "datetime": f"{date_acq}T{center_time}",
            "epsg": epsg,
            "bbox": [ul_lon, lr_lat, lr_lon, ul_lat],
            "atmospheric_correction": (root.findtext(".//PROCESSING_LEVEL") or "LaSRC").strip(),
            "cloud_mask": "QA_PIXEL",
            "assets": assets,
        }

    # -------------------- NISAR / ISO 19115 --------------------
    ns = {
        "gmd": "http://www.isotc211.org/2005/gmd",
        "gco": "http://www.isotc211.org/2005/gco",
    }

    file_id = (
        root.findtext(".//gmd:fileIdentifier/gco:CharacterString", namespaces=ns)
        or "NISAR_L2_GCOV_ITEM"
    )
    dt_str = (
        root.findtext(".//gmd:dateStamp/gco:DateTime", namespaces=ns)
        or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    epsg_raw = (
        root.findtext(".//gmd:referenceSystemInfo//gmd:code/gco:CharacterString", namespaces=ns)
        or "32643"
    )
    epsg_clean = "".join(filter(str.isdigit, epsg_raw)) or "32643"

    west = float(root.findtext(".//gmd:westBoundLongitude/gco:Decimal", namespaces=ns) or 72.7)
    east = float(root.findtext(".//gmd:eastBoundLongitude/gco:Decimal", namespaces=ns) or 73.1)
    south = float(root.findtext(".//gmd:southBoundLatitude/gco:Decimal", namespaces=ns) or 18.9)
    north = float(root.findtext(".//gmd:northBoundLatitude/gco:Decimal", namespaces=ns) or 19.3)

    assets = []
    for tmpl in NISAR_ASSET_TEMPLATES:
        asset = {
            "key": tmpl["key"],
            "href": _fmt_href(tmpl["href"], id=file_id.strip()),
            "media_type": tmpl["media_type"],
            "roles": tmpl["roles"],
        }
        if tmpl.get("sar_polarizations_from_meta"):
            asset["sar_polarizations_from_meta"] = True
        assets.append(asset)

    return {
        "mission_type": "nisar_nrb",
        "id": file_id.strip(),
        "platform": NISAR_DEFAULTS["platform"],
        "instrument": NISAR_DEFAULTS["instrument"],
        "datetime": dt_str.strip(),
        "epsg": epsg_clean,
        "bbox": [west, south, east, north],
        "dem_reference": NISAR_DEFAULTS["dem_reference"],
        "speckle_filtering": NISAR_DEFAULTS["speckle_filtering"],
        "sar_polarizations": NISAR_DEFAULTS["sar_polarizations"],
        "sar_frequency_band": NISAR_DEFAULTS["sar_frequency_band"],
        "assets": assets,
    }


def validate_stac_dict(stac_dict: dict) -> dict:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tmp:
        json.dump(stac_dict, tmp, default=str)
        tmp_path = tmp.name
    try:
        validator = stac_validator.StacValidate(tmp_path)
        validator.run()
        msg = validator.message
        result = {}
        if isinstance(msg, list) and len(msg) > 0:
            result = msg[0] if isinstance(msg[0], dict) else {}
        elif isinstance(msg, dict):
            result = msg
        return {
            "valid_stac": bool(result.get("valid_stac", False)),
            "version": result.get("version", "1.0.0"),
            "schema": result.get("schema", []),
            "error_type": result.get("error_type", ""),
            "error_message": result.get("error_message", ""),
        }
    except Exception as e:
        return {
            "valid_stac": False,
            "version": "1.0.0",
            "schema": [],
            "error_type": type(e).__name__,
            "error_message": str(e),
        }
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


# ----------------------------------------------------------------------
# Endpoints
# ----------------------------------------------------------------------
@app.post("/parse-xml")
async def parse_xml_endpoint(file: UploadFile = File(...)):
    try:
        content = await file.read()
        extracted = parse_mission_xml(content)
        ogc_crs = resolve_ogc_rainbow_crs(extracted["epsg"])
        profile = CEOS_OGC_CROSSWALK[extracted["mission_type"]]
        return {"extracted": extracted, "ogc_crs": ogc_crs, "ceos_profile": profile}
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "trace": traceback.format_exc()},
        )


@app.post("/generate-stac")
async def generate_stac_endpoint(payload: str = Form(...)):
    try:
        data = json.loads(payload)
        meta = data["extracted"]
        ogc_crs = data["ogc_crs"]
        mission = meta["mission_type"]
        profile = CEOS_OGC_CROSSWALK[mission]

        bbox = [float(x) for x in meta["bbox"]]
        geometry = {
            "type": "Polygon",
            "coordinates": [[
                [bbox[0], bbox[1]],
                [bbox[2], bbox[1]],
                [bbox[2], bbox[3]],
                [bbox[0], bbox[3]],
                [bbox[0], bbox[1]],
            ]],
        }

        # ---- Extensions from config ----
        extensions = list(EXTENSIONS.get("base", []))
        extensions.extend(EXTENSIONS.get(mission, []))

        # ---- Properties: start with defaults, overlay core, then parser output ----
        props = {}
        props.update(DEFAULT_PROPERTIES.get(mission, {}))
        props.update({
            "platform": meta.get("platform"),
            "instruments": [meta.get("instrument")] if meta.get("instrument") else [],
            "proj:epsg": int(meta["epsg"]),
            "ceosard:type": profile["ceosard_type"],
            "ceosard:specification": profile["ceosard_spec"],
            "ceosard:specification_version": profile["ceosard_version"],
            "ogc:crs_uri": ogc_crs.get("uri"),
        })

        # Mission-specific parser-provided properties
        if mission == "nisar_nrb":
            props.update({
                "sar:polarizations": meta.get("sar_polarizations") or ["HH", "HV"],
                "sar:frequency_band": meta.get("sar_frequency_band", "L"),
            })
            if meta.get("dem_reference"):
                props["dem_reference"] = meta["dem_reference"]
            if meta.get("speckle_filtering"):
                props["speckle_filtering"] = meta["speckle_filtering"]
        else:
            if meta.get("atmospheric_correction"):
                props["atmospheric_correction"] = meta["atmospheric_correction"]
            if meta.get("cloud_mask"):
                props["cloud_mask"] = meta["cloud_mask"]

        item = pystac.Item(
            id=meta["id"],
            geometry=geometry,
            bbox=bbox,
            datetime=parse_safe_datetime(meta["datetime"]),
            properties=props,
            stac_extensions=extensions,
        )

        item.add_link(
            pystac.Link(
                rel="ceos-ard-specification",
                target=profile["ceos_uri"],
                media_type="application/pdf",
                title=profile["pfs_name"],
            )
        )

        # ---- Assets ----
        for asset_cfg in meta.get("assets", []):
            extra_fields = {}
            if "band_info" in asset_cfg:
                extra_fields["eo:bands"] = [asset_cfg["band_info"]]
            if mission == "nisar_nrb" and asset_cfg.get("sar_polarizations_from_meta"):
                extra_fields["sar:polarizations"] = (
                    meta.get("sar_polarizations") or ["HH", "HV"]
                )
            item.add_asset(
                key=asset_cfg["key"],
                asset=pystac.Asset(
                    href=asset_cfg["href"],
                    media_type=asset_cfg["media_type"],
                    roles=asset_cfg.get("roles"),
                    extra_fields=extra_fields or None,
                ),
            )

        stac_dict = item.to_dict()
        validation_report = validate_stac_dict(stac_dict)
        return {"validation": validation_report, "stac_item": stac_dict}

    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "trace": traceback.format_exc()},
        )


@app.get("/health")
async def health():
    return {"status": "ok"}