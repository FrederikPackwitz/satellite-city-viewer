# --- WEB API & NETWORK LIBRARIES ---
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from requests.exceptions import RequestException, JSONDecodeError
from pystac_client import Client
# --- SPATIAL & GEODETIC LIBRARIES ---
import geopandas as gpd
import numpy as np
from shapely.geometry import shape, box, mapping
from shapely.geometry.base import BaseGeometry
# --- SYSTEM & CONCURRENCY LIBRARIES ---
import concurrent.futures
from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx
# --- TIME LIBRARIES ---
from datetime import datetime, timedelta, timezone
# --- STREAMLIT ---
import streamlit as st
# --- TYPE HINTING ---
from typing import Tuple, List, Dict, Union, Optional, Any

# identifies the app to API operators (Nominatim, Photon, tilers)
HEADERS = {"User-Agent": "SatelliteCityViewer/1.0 (https://satellite-city-viewer.streamlit.app)"}

# days ahead for overpass prediction (maximum of the Open-Meteo forecast)
FORECAST_DAYS = 16

# tile servers used for rendering and statistics
TILERS = {
    "titiler": {
        "tiles": "https://titiler.xyz/stac/tiles/WebMercatorQuad/{z}/{x}/{y}",
        "statistics": "https://titiler.xyz/stac/statistics"
    },
    "planetary": {
        "tiles": "https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/WebMercatorQuad/{z}/{x}/{y}",
        "statistics": "https://planetarycomputer.microsoft.com/api/data/v1/item/statistics"
    }
}

# configuration dictionary
DATA_CONFIG = {
    "Sentinel-2 (visual)": {
        "catalog_url": "https://earth-search.aws.element84.com/v1",
        "collection": "sentinel-2-c1-l2a",
        "assets": ["red", "green", "blue"],
        "colormap": None,
        "tiler": "titiler",
        "max_global_cloud": 60,                                 # None = no global cloud query
        "cloud_mask": {"asset": "scl", "classes": [8, 9, 10]},  # None = no local cloud filter
        "cloud_fill": None,                                     # None = clouds not replaced by true color
        "repeat_cycle_days": 10,                                # per satellite, not constellation
        "rescale": "1100,3500",                                 # None = auto stretch
        "color_formula": "gamma RGB 1.3 saturation 1.2",
        "expression": None,                                     # None = assets shown as they are
        "nodata": 0,
        "stretch_fallback": (0, 3000),
        "legend": None,
        "attribution": "Data: ESA Copernicus, Tiles: TiTiler"
    },
    "Sentinel-1 (radar)": {
        "catalog_url": "https://planetarycomputer.microsoft.com/api/stac/v1",
        "collection": "sentinel-1-rtc",
        "assets": ["vv"],
        "colormap": "gray",
        "tiler": "planetary",
        "max_global_cloud": None,
        "cloud_mask": None,
        "cloud_fill": None,
        "repeat_cycle_days": 12,
        "rescale": None,
        "color_formula": None,
        # linear gamma0 backscatter -> decibels (offset avoids log10(0))
        "expression": "10*log10(vv+0.0001)",
        "nodata": -32768,
        "stretch_fallback": (-25, 5),
        "legend": None,
        "attribution": "Data: ESA Copernicus (RTC by Catalyst), Tiles: Microsoft Planetary Computer"
    },
    "Landsat 8-9 (thermal)": {
        "catalog_url": "https://planetarycomputer.microsoft.com/api/stac/v1",
        "collection": "landsat-c2-l2",
        "assets": ["lwir11"],
        "colormap": "magma",
        "tiler": "planetary",
        "max_global_cloud": 60,
        # bit 1: dilated cloud, bit 2: cirrus, bit 3: cloud, bit 4: cloud shadow -> 0b11110 = 30
        "cloud_mask": {"asset": "qa_pixel", "bitmask": 30},
        # masked pixels are drawn transparent over the true color image of the same scene
        "cloud_fill": {"assets": ["red", "green", "blue"], "color_formula": "gamma RGB 2.7, saturation 1.5, sigmoidal RGB 15 0.55"},
        "repeat_cycle_days": 16,
        "rescale": None,
        "color_formula": None,
        "expression": None,
        "nodata": 0,
        "stretch_fallback": (35000, 45000),
        # DN -> °C: DN * scale + offset
        "legend": {"title": "Temperature Scale", "label": "Surface Temperature (°C)", "scale": 0.00341802, "offset": 149.0 - 273.15},
        "attribution": "Data: USGS/NASA, Tiles: Microsoft Planetary Computer"
    }
}

# historical true color images for the time machine (searched one year at a time)
TIME_MACHINE_CONFIG = {
    "name": "Landsat 4-5 (true colour)",
    "catalog_url": "https://planetarycomputer.microsoft.com/api/stac/v1",
    "collection": "landsat-c2-l2",
    "platforms": ["landsat-4", "landsat-5"],
    "years": (1984, 2011),
    "assets": ["red", "green", "blue"],
    "colormap": None,
    "tiler": "planetary",
    "max_global_cloud": 60,
    # TM has no cirrus band, the other bits match Landsat 8-9
    "cloud_mask": {"asset": "qa_pixel", "bitmask": 30},
    "cloud_fill": None,
    "repeat_cycle_days": 16,
    # surface reflectance 0-24% (DN * 0.0000275 - 0.2)
    "rescale": "7300,16000",
    "color_formula": "gamma RGB 1.3 saturation 1.2",
    "expression": None,
    "nodata": 0,
    "stretch_fallback": (0, 65535),
    "legend": None,
    "attribution": "Data: USGS/NASA, Tiles: Microsoft Planetary Computer"
}

# function for building the item-specific query parameters of the tile server
def get_item_params(config: Dict[str, Any], item_id: str) -> Dict[str, str]:
    if config["tiler"] == "planetary":
        return {"collection": config["collection"], "item": item_id}
    item_url = f"{config['catalog_url']}/collections/{config['collection']}/items/{item_id}"
    return {"url": item_url}

# tiler expression that sets every pixel flagged by the cloud bitmask to 0
def get_cloud_masked_expression(config: Dict[str, Any]) -> str:
    mask = config["cloud_mask"]
    return f"where(({mask['asset']} & {mask['bitmask']}) > 0, 0, {config['assets'][0]})"

# function for getting asset statistics within the bbox (GET /statistics ignores bbox, POST with a feature does not)
def get_area_statistics(
    config: Dict[str, Any],
    item_id: str,
    asset: str,
    bbox: List[float],
    extra_params: Dict[str, Any],
    _session: Union[requests.Session, Any] = requests,
    timeout: int = 10
    ) -> Optional[Dict[str, Any]]:

    feature = {"type": "Feature", "properties": {}, "geometry": mapping(box(*bbox))}
    params = {"assets": asset, "max_size": 256, **extra_params, **get_item_params(config, item_id)}

    response = _session.post(TILERS[config["tiler"]]["statistics"], params=params, json=feature, headers=HEADERS, timeout=timeout)
    if response.status_code != 200:
        return None

    # band key differs per tiler ("lwir11_b1", "b1", ...), so take the first one
    return next(iter(response.json()["properties"]["statistics"].values()), None)

# function for getting city borders as GeoDataFrame
@st.cache_data(show_spinner="Retrieving city borders...")
def get_city_borders(city_name: str) -> Tuple[gpd.GeoDataFrame, List[float], bool]:
    try:
        # call Nominatim and ask for GeoJSON geometry
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": city_name, 
            "format": "json", 
            "limit": 1, 
            "polygon_geojson": 1 
        }
        response = requests.get(url, params=params, headers=HEADERS, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        if not data:
            return None, None, False

        best_match = data[0]
        
        # construct the GDF from Nominatim's GeoJSON response
        geom = shape(best_match["geojson"])
        gdf = gpd.GeoDataFrame({"name": [best_match["display_name"]]}, geometry=[geom], crs="EPSG:4326")

        # initialise tracking flag
        is_buffered = False
        
        # check if the geometry is a point or line and create a buffer
        if gdf.iloc[0].geometry.geom_type in ['Point', 'MultiPoint', 'LineString', 'MultiLineString']:

            # set tracking flag
            is_buffered = True

            # project to a local metric coordinate system to buffer in meters
            local_crs = gdf.estimate_utm_crs()
            gdf = gdf.to_crs(local_crs)
            
            # create a 5km (5000 meters) buffer to give the point an area
            gdf['geometry'] = gdf.geometry.buffer(5000)
            
            # project back to WGS84
            gdf = gdf.to_crs("EPSG:4326")

        # separate polygons, sort by size and only keep the largest (aviod influence of exclaves)
        exploded_gdf = gdf.explode(index_parts=False)
        exploded_gdf['relative_area'] = exploded_gdf.geometry.area
        gdf = exploded_gdf.sort_values(by='relative_area', ascending=False).head(1)
        gdf = gdf.drop(columns=['relative_area'])

        # get the bounding box
        bbox = gdf.total_bounds.tolist() 
        return gdf, bbox, is_buffered
    
    # re-raise request errors so st.cache_data does not cache the failure
    except requests.RequestException:
        raise

    # if the city cannot be found, catch the crash and return empty variables
    except Exception:
        return None, None, False

# fetch up to 5 matching cities/towns/villages from Photon (Nominatim forbids autocomplete)
@st.cache_data(show_spinner=False, ttl="1d")
def fetch_city_suggestions(search_term: str) -> List[str]:
    url = "https://photon.komoot.io/api/"
    params = {"q": search_term, "limit": 5, "layer": "city", "lang": "en"}
    response = requests.get(url, params=params, headers=HEADERS, timeout=5)
    response.raise_for_status()

    labels = []
    for feature in response.json()["features"]:
        props = feature["properties"]
        parts = list(dict.fromkeys(p for p in (props.get("name"), props.get("state"), props.get("country")) if p))
        label = ", ".join(parts)
        if label not in labels:
            labels.append(label)
    return labels

# search function for the city searchbox: the typed text always comes first, so Enter searches exactly that
def get_city_suggestions(search_term: str) -> List[str]:
    if not search_term or len(search_term) < 2:
        return []
    try:
        suggestions = fetch_city_suggestions(search_term)
    # failed requests are not cached, so suggestions come back once Photon is reachable again
    except (RequestException, KeyError):
        suggestions = []
    return [search_term] + [s for s in suggestions if s != search_term]

# function for listing available satellite imagery
@st.cache_data(show_spinner="Retrieving satellite data...", ttl="6h")
def get_satellite_images(
    config: Dict[str, Any],
    bbox: List[float],
    _city_geom: BaseGeometry,
    year: Optional[int] = None
    ) -> List[Any]:

    # get the time range (a whole year for the time machine)
    if year:
        time_range = f"{year}-01-01/{year}-12-31"
    else:
        end_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        start_date = end_date - timedelta(days=180)
        time_range = f"{start_date.strftime('%Y-%m-%d')}/{end_date.strftime('%Y-%m-%d')}"
    
    # open catalog
    catalog = Client.open(config["catalog_url"], headers=HEADERS)

    # set up base search parameters
    search_params = {
        "collections": [config["collection"]],
        "bbox": bbox,
        "datetime": time_range,
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        "max_items": 200
    }

    # only apply the cloud cover query if the data source is affected by clouds
    if config["max_global_cloud"] is not None:
        search_params["query"] = {"eo:cloud_cover": {"lt": config["max_global_cloud"]}}

    # only the configured satellites of a shared collection (e.g. no Landsat 7 stripes)
    if config.get("platforms"):
        search_params.setdefault("query", {})["platform"] = {"in": config["platforms"]}

    # search catalogue
    search = catalog.search(**search_params)
    items = list(search.items())

    # convert raw shapely geometry to GDF
    city_gdf_unprojected = gpd.GeoDataFrame(geometry=[_city_geom], crs="EPSG:4326")
    
    # automatically find the correct local UTM zone and project to it
    local_utm_crs = city_gdf_unprojected.estimate_utm_crs()
    city_gdf_proj = city_gdf_unprojected.to_crs(local_utm_crs)

    # simplify city geometry for area filter (in meters)
    simplified_city_proj = city_gdf_proj.geometry.iloc[0].simplify(tolerance=50, preserve_topology=True)
    city_area = simplified_city_proj.area

    # initialise lists for valid items regarding spatial cover and timeline data
    spatially_valid_items = []
    timeline_data = []

    # --- SPATIAL FILTERING ---

    # cycle trough all images to asses spatial coverage
    for item in items:

        # extract geometries 
        item_geom = shape(item.geometry)
        item_gdf_unprojected = gpd.GeoDataFrame(geometry=[item_geom], crs="EPSG:4326")
        item_gdf_proj = item_gdf_unprojected.to_crs(city_gdf_proj.crs)
        item_geom_proj = item_gdf_proj.geometry.iloc[0]

        # create coverage ratio to assess how much of the city is covered by the image
        intersection_area = item_geom_proj.intersection(simplified_city_proj).area
        coverage_ratio = intersection_area / city_area
        
        # only include datasets, which cover at least 80% of the city area 
        if coverage_ratio >= 0.8:
            spatially_valid_items.append(item)
        
        else:
            # read date of the image
            dt = datetime.fromisoformat(item.properties["datetime"].replace("Z", "+00:00"))

            # read global cloud cover value to display in the timeline
            cloud = item.properties.get("eo:cloud_cover")

            # add excluded datasets to timeline
            timeline_data.append({
                "Date": dt,
                "Status": "Filtered (Low Area Coverage)",
                "Cloud Cover (%)": round(cloud, 1) if cloud is not None else None
            })

    # --- PERFORMANCE OPMIMISATION ---

    # grab main thread's context
    ctx = get_script_run_ctx()

    # initialise HTTP session
    http_session = requests.Session()

    # instruct the app to back off and retry up to 3 times if the server is overwhelmed
    retry_strategy = Retry(
        total=3,
        backoff_factor=1, 
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
    )

    adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8, max_retries=retry_strategy)
    http_session.mount("https://", adapter)

    # --- CLOUD FILTERING ---

    # helper function to start cloud cover evaluation process
    def evaluate_cloud_cover(item):
        # inject context into background thread
        add_script_run_ctx(ctx=ctx)

        return get_local_cloud_cover(config, item.id, bbox, _session=http_session)

    # use ThreadPoolExecutor to make multiple HTTP requests simultaneously
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        cloud_results = list(executor.map(evaluate_cloud_cover, spatially_valid_items))

    # initialise list for images that have to be filtered out
    filtered_items = []

    # cycle through all images to perfom cloud filtering
    for item, local_cloud_pct in zip(spatially_valid_items, cloud_results):

        # read time and initialise variables
        dt = datetime.fromisoformat(item.properties["datetime"].replace("Z", "+00:00"))
        is_valid = False
        status = "Evaluated"

        # automatically accept data sources without cloud mask (e.g. SAR penetrates clouds)
        if config["cloud_mask"] is None:
            is_valid = True
            status = "Valid"

        # only accept local cloud cover <20%
        elif local_cloud_pct is not None:
            if local_cloud_pct < 20: 
                is_valid = True
                status = "Valid"
            else:
                status = "Filtered (High Cloud Cover)"
        
        # global fallback
        else:
            if item.properties.get("eo:cloud_cover", 100) < 20:
                is_valid = True
                status = "Valid"
            else:
                status = "Filtered (High Cloud Cover)"
        
        if is_valid:
            filtered_items.append(item)

        # Use local_cloud_pct if it succeeded, otherwise fall back to the global eo:cloud_cover
        final_cloud = local_cloud_pct if local_cloud_pct is not None else item.properties.get("eo:cloud_cover")
        
        timeline_data.append({
            "Date": dt,
            "Status": status,
            "Cloud Cover (%)": round(final_cloud, 1) if final_cloud is not None else None
        })

    # --- PREDICT NEXT SATELLITE OVERPASS ---

    # repeat cycle of the satellite constellation
    repeat_cycle = timedelta(days=config["repeat_cycle_days"])

    # keyed by UTC day, since several tiles belong to the same pass
    future_passes = {}
    now = datetime.now(timezone.utc)
    forecast_end = now + timedelta(days=FORECAST_DAYS)

    # no predictions for historical years
    for item in items if not year else []:
        pass_time = datetime.fromisoformat(item.properties["datetime"].replace("Z", "+00:00"))

        # Fast-forward this specific orbital track until it enters the future
        while pass_time < now:
            pass_time += repeat_cycle

        # collect every pass of this track within the forecast window
        while pass_time < forecast_end:
            future_passes.setdefault(pass_time.date(), pass_time)
            pass_time += repeat_cycle

    upcoming_passes = sorted(future_passes.values())

    for pass_time in upcoming_passes:
        timeline_data.append({
            "Date": pass_time,
            "Status": "Predicted Overpass",
            "Cloud Cover (%)": None
        })

    # close http session to free up system resources
    http_session.close()

    # return all valid items for mapping and the timeline data
    return filtered_items, timeline_data, upcoming_passes

# hourly cloud cover forecast (%) at the city centre from Open-Meteo, keyed by UTC hour
@st.cache_data(show_spinner=False, ttl="1h")
def get_cloud_forecast(lat: float, lon: float) -> Dict[datetime, float]:
    url = "https://api.open-meteo.com/v1/forecast"
    params = {"latitude": lat, "longitude": lon, "hourly": "cloud_cover", "forecast_days": FORECAST_DAYS}
    response = requests.get(url, params=params, headers=HEADERS, timeout=10)
    response.raise_for_status()

    hourly = response.json()["hourly"]
    return {
        datetime.fromisoformat(t).replace(tzinfo=timezone.utc): cloud
        for t, cloud in zip(hourly["time"], hourly["cloud_cover"])
    }

# funtion for filtering for the cloud cover over the city
def get_local_cloud_cover(
    config: Dict[str, Any],
    item_id: str,
    bbox: List[float],
    _session: Union[requests.Session, Any] = requests
    ) -> Optional[float]:

    try:
        # skip data sources without cloud mask (e.g. SAR is not affected by clouds)
        cloud_mask = config["cloud_mask"]
        if cloud_mask is None:
            return None

        stats = get_area_statistics(config, item_id, cloud_mask["asset"], bbox, {"categorical": "true"}, _session=_session)

        if stats:
            # categorical histogram: [[counts], [pixel values]]
            categories = {int(val): count for count, val in zip(*stats["histogram"])}

            # initialise values
            total_pixels = 0
            cloud_pixels = 0

            # classification layer logic (e.g. Sentinel-2 SCL)
            if "classes" in cloud_mask:
                cat_counts = {k: v for k, v in categories.items() if k in range(12)}
                if not cat_counts:
                    return None

                total_pixels = sum(cat_counts.values())
                cloud_pixels = sum(cat_counts.get(c, 0) for c in cloud_mask["classes"])
                return (cloud_pixels / total_pixels) * 100 if total_pixels > 0 else None

            # bitmask layer logic (e.g. Landsat QA_PIXEL)
            elif "bitmask" in cloud_mask:
                cloud_bitmask = cloud_mask["bitmask"]

                for pixel_val, count in categories.items():
                    # skip fill values (bit 0) so they don't influence real target statistics
                    if pixel_val & 1:
                        continue

                    total_pixels += count

                    # execute a bitwise AND operator to check if any cloud flags are flipped
                    if pixel_val & cloud_bitmask:
                        cloud_pixels += count

                return (cloud_pixels / total_pixels) * 100 if total_pixels > 0 else None
                    
    # catch network-level issues (timeouts, dropped connections)
    except RequestException as e:
        st.warning(f"Network error during local cloud check: {e}")
    # catch issues where the response isn't valid JSON
    except JSONDecodeError:
        st.warning(f"Received invalid JSON data from STAC API for item {item_id}")
    # catch issues where the dictionary structure doesn't match expectations
    except KeyError as e:
        st.warning(f"Unexpected data structure received: missing key {e}")
        
    return None

# function for stretching histogram to ensure adequate brightness
@st.cache_data(show_spinner="Adjusting lighting...")
def get_auto_stretch_values(
    config: Dict[str, Any],
    item_id: str,
    bbox: List[float]
    ) -> Tuple[float, float]:

    try:
        # stretch only on cloud-free pixels: clouds are 0, so the histogram range starts at 1
        if config["cloud_fill"]:
            extra_params = {"expression": get_cloud_masked_expression(config), "asset_as_band": "true", "histogram_bins": 4096, "histogram_range": "1,65536"}
            stats = get_area_statistics(config, item_id, config["assets"][0], bbox, extra_params, timeout=15)
            if stats and sum(stats["histogram"][0]) > 0:
                counts, edges = stats["histogram"]
                cumulative = np.cumsum(counts) / sum(counts)
                return edges[np.searchsorted(cumulative, 0.02)], edges[np.searchsorted(cumulative, 0.98) + 1]
            return config["stretch_fallback"]

        # bounding box is the area considered for the brighness adjustment
        extra_params = {"nodata": config["nodata"]}
        if config["expression"]:
            extra_params.update({"expression": config["expression"], "asset_as_band": "true"})
        stats = get_area_statistics(config, item_id, config["assets"][0], bbox, extra_params, timeout=15)

        if stats:
            return stats["percentile_2"], stats["percentile_98"]

    # catch network-level issues (timeouts, dropped connections)
    except RequestException as e:
        st.warning(f"Network error during auto-stretch calculation: {e}")
    # catch issues where the response isn't valid JSON
    except JSONDecodeError:
        st.warning(f"Received invalid JSON data from STAC API for item {item_id}")
    # catch issues where the dictionary structure doesn't match expectations
    except KeyError as e:
        st.warning(f"Unexpected data structure receivedin auto-stretch: missing key or index {e}")
    
    # fallback values of the data source
    return config["stretch_fallback"]

# test block to execute utils.py directly from the terminal
if __name__ == "__main__":
    print("Testing API Connection...")
    city_gdf, bbox, is_buffered = get_city_borders("Darmstadt, Germany")
    print(f"Successfully retrieved bounding box: {bbox}")
    print(f"Was it buffered? {is_buffered}")