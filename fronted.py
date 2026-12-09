import streamlit as st
import requests
import json
from copy import deepcopy
import folium
from streamlit_folium import st_folium

API_URL = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="CEOS-ARD & OGC RAINBOW Metadata Builder",
    layout="wide",
    page_icon="🛰️"
)

st.title("🛰️ CEOS-ARD Semantic Metadata Builder (NISAR & Landsat)")
st.markdown(
    "Upload **Landsat MTL XML** or **NISAR ISO 19115 XML** to map against "
    "CEOS-ARD Glossary terms and OGC RAINBOW URIs."
)

# ----------------------------------------------------------------------
# Helper: small folium map of the bbox as a red rectangle
# ----------------------------------------------------------------------
def render_extent_map(bbox, height=280):
    """bbox = [west, south, east, north] (floats)."""
    west, south, east, north = bbox
    center = [(south + north) / 2, (west + east) / 2]

    m = folium.Map(
        location=center,
        zoom_start=5,
        tiles="OpenStreetMap",
        control_scale=True,
    )

    folium.Rectangle(
        bounds=[[south, west], [north, east]],
        color="#d62728",
        weight=2,
        fill=True,
        fill_color="#d62728",
        fill_opacity=0.15,
        tooltip=(
            f"W: {west:.4f}  S: {south:.4f}<br>"
            f"E: {east:.4f}  N: {north:.4f}"
        ),
    ).add_to(m)

    m.fit_bounds([[south, west], [north, east]], padding=(20, 20))
    # returned_objects=[] keeps the component passive (no reruns on pan/zoom)
    st_folium(m, height=height, width=None, returned_objects=[])


# ----------------------------------------------------------------------
# File upload & parsing
# ----------------------------------------------------------------------
uploaded_file = st.file_uploader("Upload Mission XML File", type=["xml"])

if uploaded_file is not None:
    if (
        "parsed_data" not in st.session_state
        or st.session_state.get("filename") != uploaded_file.name
    ):
        with st.spinner("Parsing XML and resolving OGC RAINBOW URIs..."):
            files = {
                "file": (
                    uploaded_file.name,
                    uploaded_file.getvalue(),
                    "application/xml",
                )
            }
            try:
                res = requests.post(f"{API_URL}/parse-xml", files=files, timeout=60)
                if res.status_code == 200:
                    st.session_state["parsed_data"] = res.json()
                    st.session_state["filename"] = uploaded_file.name
                    st.session_state.pop("stac_output", None)
                    st.success(f"Successfully parsed **{uploaded_file.name}**")
                else:
                    st.error(f"Parse failed ({res.status_code}): {res.text}")
            except requests.exceptions.RequestException as e:
                st.error(f"Could not reach API at {API_URL}: {e}")

# ----------------------------------------------------------------------
# Main UI
# ----------------------------------------------------------------------
if "parsed_data" in st.session_state:
    data = st.session_state["parsed_data"]
    meta = data.get("extracted", {})
    ogc_crs = data.get("ogc_crs", {})
    profile = data.get("ceos_profile", {})

    col1, col2 = st.columns([1, 1])

    # ------------------------------------------------------------------
    # LEFT COLUMN – Semantic Mapping & Gap-Filling
    # ------------------------------------------------------------------
    with col1:
        st.subheader("1. Semantic Mapping & Gap-Filling")

        pfs_name = profile.get("pfs_name", "Unknown")
        st.info(f"**Detected CEOS-ARD Family:** {pfs_name}")

        measurement_def = profile.get("measurement_def", "")
        if measurement_def:
            st.caption(f"**CEOS Glossary Definition:** *{measurement_def}*")

        verified = ogc_crs.get("verified", False)
        status_icon = "Verified" if verified else "Cached URI"
        st.markdown(
            f"**OGC RAINBOW CRS ({status_icon}):** `{ogc_crs.get('uri', '—')}`"
        )
        st.markdown(
            f"**OGC Property URI:** `{profile.get('ogc_property_uri', '—')}`"
        )

        st.divider()
        st.markdown("#### CEOS-ARD Threshold Requirements")

        platform = st.text_input(
            "Platform", value=meta.get("platform", ""), key="platform"
        )
        instrument = st.text_input(
            "Instrument", value=meta.get("instrument", ""), key="instrument"
        )

        mission_type = meta.get("mission_type", "").lower()

        dem_reference = None
        speckle_filtering = None
        atmospheric_correction = None
        cloud_mask = None

        if mission_type in ("nisar_nrb", "nisar", "nrb", "radar"):
            dem_reference = st.selectbox(
                "Reference DEM (CEOS NRB Threshold)",
                options=[
                    "Copernicus GLO-30",
                    "SRTM 1 Arc-Second",
                    "NASADEM",
                    "Other / Custom",
                ],
                index=0,
                key="dem_reference",
            )
            speckle_filtering = st.selectbox(
                "Speckle Filtering Applied (CEOS NRB Requirement)",
                options=[
                    "None (Unfiltered GCOV)",
                    "Boxcar 5x5",
                    "Refined Lee",
                    "Other",
                ],
                index=0,
                key="speckle_filtering",
            )
        else:
            atmospheric_correction = st.text_input(
                "Atmospheric Correction Algorithm",
                value=meta.get("atmospheric_correction", "LaSRC"),
                key="atmospheric_correction",
            )
            cloud_mask = st.text_input(
                "Per-Pixel Cloud/Quality Mask",
                value=meta.get("cloud_mask", "QA_PIXEL"),
                key="cloud_mask",
            )

        # ---- Spatial & Temporal Extent (above Generate button) ----
        st.divider()
        st.markdown("#### Spatial & Temporal Extent")

        bbox = meta.get("bbox")
        if bbox and len(bbox) == 4:
            try:
                bbox_f = [float(x) for x in bbox]
                render_extent_map(bbox_f, height=280)
                west, south, east, north = bbox_f
                st.caption(
                    f"**Spatial extent (bbox):** "
                    f"W {west:.4f}, S {south:.4f}, "
                    f"E {east:.4f}, N {north:.4f}"
                )
            except (TypeError, ValueError):
                st.warning("Could not render map: bbox values are not numeric.")
        else:
            st.warning("No bbox found in parsed metadata; skipping map.")

        dt = meta.get("datetime")
        if dt:
            st.caption(f"**Temporal extent:** `{dt}`")
        else:
            st.caption("**Temporal extent:** not available")

        st.divider()

        # ---- Generate button ----
        if st.button("Generate CEOS-ARD STAC JSON-LD", type="primary"):
            payload = deepcopy(data)
            extracted = payload.setdefault("extracted", {})

            extracted["platform"] = platform
            extracted["instrument"] = instrument

            if dem_reference is not None:
                extracted["dem_reference"] = dem_reference
                extracted["speckle_filtering"] = speckle_filtering
            else:
                extracted["atmospheric_correction"] = atmospheric_correction
                extracted["cloud_mask"] = cloud_mask

            with st.spinner("Generating and validating STAC Item..."):
                try:
                    stac_res = requests.post(
                        f"{API_URL}/generate-stac",
                        data={"payload": json.dumps(payload)},
                        timeout=90,
                    )
                    if stac_res.status_code == 200:
                        st.session_state["stac_output"] = stac_res.json()
                        st.success("STAC Item generated successfully")
                    else:
                        st.error(
                            f"Generation failed ({stac_res.status_code}): "
                            f"{stac_res.text}"
                        )
                except requests.exceptions.RequestException as e:
                    st.error(f"API request failed: {e}")

    # ------------------------------------------------------------------
    # RIGHT COLUMN – Validation & Preview
    # ------------------------------------------------------------------
    with col2:
        st.subheader("2. Schema Validation & STAC JSON-LD")

        if "stac_output" in st.session_state:
            output = st.session_state["stac_output"]
            val = output.get("validation", {})
            stac_item = output.get("stac_item", {})
            stac_json = json.dumps(stac_item, indent=2)

            if val.get("valid_stac"):
                version = val.get("version", "1.0.0")
                st.success(f"**STAC v{version} & CEOS-ARD Schema Validated**")

                schemas = val.get("schema", [])
                if schemas:
                    with st.expander("Validated Schemas"):
                        for s in schemas:
                            st.code(s, language="text")

                item_id = (
                    meta.get("id") or stac_item.get("id") or "ceos_ard_item"
                )
                st.download_button(
                    label="Download Validated STAC JSON-LD",
                    data=stac_json,
                    file_name=f"{item_id}_ceos_ard_stac.json",
                    mime="application/json",
                    type="primary",
                )
            else:
                st.error("**STAC Schema Validation Failed — Download Blocked**")
                error_type = val.get("error_type", "ValidationError")
                error_msg = val.get("error_message", "Unknown error")
                st.warning(f"**{error_type}:** {error_msg}")
                st.button("Download Locked (Fix Errors Above)", disabled=True)

            st.markdown("#### Preview")
            st.code(stac_json, language="json")
        else:
            st.info(
                "Review the CEOS-ARD threshold fields on the left and click "
                "**Generate CEOS-ARD STAC JSON-LD** to validate and preview."
            )

else:
    st.info("👆 Upload a Landsat MTL or NISAR ISO 19115 XML file to begin.")