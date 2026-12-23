# --- WEB API & NETWORK LIBRARIES ---
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from requests.exceptions import RequestException, JSONDecodeError
from pystac_client import Client
# --- SPATIAL & GEODETIC LIBRARIES ---
import geopandas as gpd
import numpy as np
from shapely.geometry import shape, box, mapping, Polygon
from shapely.geometry.base import BaseGeometry
import rasterio
from rasterio.errors import RasterioError
from rio_tiler.errors import RioTilerError
from rio_tiler.io import Reader
# --- SYSTEM & CONCURRENCY LIBRARIES ---
import concurrent.futures
import logging
# --- TIME LIBRARIES ---
from datetime import datetime, timedelta, timezone
# --- STREAMLIT ---
import streamlit as st
# --- TYPE HINTING ---
from typing import Tuple, List, Dict, Union, Optional, Any

logger = logging.getLogger(__name__)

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
        # None = no local cloud filter, direct = read from the file itself instead of the tile server (rate limit)
        "cloud_mask": {"asset": "scl", "classes": [8, 9, 10], "direct": True},
        "cloud_fill": None,                                     # None = clouds not replaced by true color
        "repeat_cycle_days": 10,                                # per satellite, not constellation
        "mosaic_tiles": True,                                   # combine the tiles of one pass into one image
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

# true color images for the time machine (searched one year at a time)
LANDSAT_4_5_CONFIG = {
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

SENTINEL_2_CONFIG = {**DATA_CONFIG["Sentinel-2 (visual)"], "name": "Sentinel-2 (true colour)"}

# for the years with almost no Sentinel-2 images in the Earth Search catalog
SENTINEL_2_PLANETARY_CONFIG = {
    **SENTINEL_2_CONFIG,
    "catalog_url": "https://planetarycomputer.microsoft.com/api/stac/v1",
    "collection": "sentinel-2-l2a",
    "assets": ["B04", "B03", "B02"],
    "tiler": "planetary",
    # check_coverage: many footprints of 2015-2016 are larger than the actual image
    "cloud_mask": {"asset": "SCL", "classes": [8, 9, 10], "check_coverage": True},
    # images before processing baseline 04.00 (January 2022) don't have the +1000 offset
    "rescale_without_offset": "100,2500",
    "attribution": "Data: ESA Copernicus, Tiles: Microsoft Planetary Computer"
}

# the chosen year decides the satellite, sharpest first: later entries of the same year are only used if there is no clear image
# (None = up to the current year, 2012 only has striped Landsat 7 images)
TIME_MACHINE_CONFIGS = [
    LANDSAT_4_5_CONFIG,
    {**SENTINEL_2_PLANETARY_CONFIG, "years": (2015, 2017)},
    {**LANDSAT_4_5_CONFIG, "name": "Landsat 8 (true colour)", "platforms": ["landsat-8"], "years": (2013, 2017)},
    {**SENTINEL_2_CONFIG, "years": (2018, 2021)},
    {**SENTINEL_2_PLANETARY_CONFIG, "years": (2022, 2022)},
    {**SENTINEL_2_CONFIG, "years": (2023, None)}
]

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

# fallback if Nominatim fails: Photon finds the city, OpenStreetMap France has its outline (same format as Nominatim)
def get_city_fallback(city_name: str) -> List[Dict[str, Any]]:
    params = {"q": city_name, "limit": 1, "layer": "city", "lang": "en"}
    response = requests.get("https://photon.komoot.io/api/", params=params, headers=HEADERS, timeout=10)
    response.raise_for_status()

    results = []
    for feature in response.json()["features"]:
        props = feature["properties"]
        geojson = feature["geometry"]
        # only relations have an outline, everything else stays a point and gets buffered
        if props["osm_type"] == "R":
            params = {"id": props["osm_id"], "params": 0}
            outline = requests.get("https://polygons.openstreetmap.fr/get_geojson.py", params=params, headers=HEADERS, timeout=10)
            if outline.ok:
                geojson = outline.json()
        results.append({"display_name": props["name"], "geojson": geojson})
    return results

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
        response = None
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=10)
            response.raise_for_status()
            data = response.json()
        except RequestException as e:
            reply = e if response is None else f"status {response.status_code}, {response.text[:500]!r}"
            logger.warning(f"Nominatim failed, using fallback: {reply}")
            data = get_city_fallback(city_name)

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
    ) -> Tuple[List[List[Any]], List[Dict[str, Any]], List[datetime]]:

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
        "max_items": 1000,
        "limit": 100    # results per page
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

    # initialise lists for valid images (tiles + covered city share per tile) and timeline data
    spatially_valid_images = []
    timeline_data = []

    # --- SPATIAL FILTERING ---

    # tiles of the same satellite and day form one image (if configured), otherwise every tile is its own image
    images = {}
    for item in items:
        key = (item.properties["datetime"][:10], item.properties["platform"]) if config.get("mosaic_tiles") else item.id
        images.setdefault(key, []).append(item)

    # cycle trough all images to asses spatial coverage
    for image_items in images.values():

        # extract the part of the city covered by each tile
        item_geoms = gpd.GeoSeries([shape(item.geometry) for item in image_items], crs="EPSG:4326")
        city_parts = item_geoms.to_crs(local_utm_crs).intersection(simplified_city_proj)

        # start with the largest part and skip tiles that add less than 1% of the city area
        tiles, shares, covered = [], [], Polygon()
        for item, part in sorted(zip(image_items, city_parts), key=lambda x: x[1].area, reverse=True):
            share = part.difference(covered).area / city_area
            if not tiles or share >= 0.01:
                tiles.append(item)
                shares.append(share)
                covered = covered.union(part)

        # only include images, which cover at least 80% of the city area
        if sum(shares) >= 0.8:
            spatially_valid_images.append((tiles, shares))

        else:
            # read date of the image
            dt = datetime.fromisoformat(tiles[0].properties["datetime"].replace("Z", "+00:00"))

            # read global cloud cover value to display in the timeline
            cloud = tiles[0].properties.get("eo:cloud_cover")

            # add excluded datasets to timeline
            timeline_data.append({
                "Date": dt,
                "Status": "Filtered (Low Area Coverage)",
                "Cloud Cover (%)": round(cloud, 1) if cloud is not None else None
            })

    # --- PERFORMANCE OPMIMISATION ---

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

    # helper function to start cloud cover evaluation process (mean of all tiles, weighted by their share of the city)
    def evaluate_cloud_cover(image):
        # automatically accept data sources without cloud mask (e.g. SAR penetrates clouds)
        if config["cloud_mask"] is None:
            return None

        tiles, shares = image
        clouds = []
        for item in tiles:
            cloud = get_local_cloud_cover(config, item, bbox, _session=http_session)
            if cloud is None:
                # global fallback
                failed_checks.append(item.id)
                cloud = item.properties.get("eo:cloud_cover", 100)
            clouds.append(cloud)

            # skip the remaining tiles once the image can't get below 20% anymore
            if np.dot(clouds, shares[:len(clouds)]) >= 20 * sum(shares):
                break
        return float(np.average(clouds, weights=shares[:len(clouds)]))

    # use ThreadPoolExecutor to make multiple HTTP requests simultaneously (tile servers get fewer than the file storage)
    failed_checks = []
    max_workers = 16 if config["cloud_mask"] and config["cloud_mask"].get("direct") else 8
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        cloud_results = list(executor.map(evaluate_cloud_cover, spatially_valid_images))

    # one warning from the main thread (simultaneous warnings from the workers crash the Streamlit page)
    if failed_checks:
        st.warning(f"The local cloud check failed for {len(failed_checks)} image tiles (the tile server may be busy), so their overall cloud cover was used instead.")

    # initialise list for images that pass all filters
    filtered_images = []

    # cycle through all images to perfom cloud filtering
    for (tiles, _), cloud_pct in zip(spatially_valid_images, cloud_results):

        # read time
        dt = datetime.fromisoformat(tiles[0].properties["datetime"].replace("Z", "+00:00"))

        # only accept local cloud cover <20%
        if cloud_pct is None or cloud_pct < 20:
            status = "Valid"
            filtered_images.append(tiles)
        elif np.isnan(cloud_pct):
            status = "Filtered (Low Area Coverage)"
        else:
            status = "Filtered (High Cloud Cover)"

        timeline_data.append({
            "Date": dt,
            "Status": status,
            "Cloud Cover (%)": round(cloud_pct, 1) if cloud_pct is not None else None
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

    # return all valid images (lists of tiles, largest city share first) for mapping and the timeline data
    return filtered_images, timeline_data, upcoming_passes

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
    item: Any,
    bbox: List[float],
    _session: Union[requests.Session, Any] = requests
    ) -> Optional[float]:

    try:
        # skip data sources without cloud mask (e.g. SAR is not affected by clouds)
        cloud_mask = config["cloud_mask"]
        if cloud_mask is None:
            return None

        if cloud_mask.get("direct"):
            # EMPTY_DIR: don't list the whole bucket folder before opening the file
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT=10):
                with Reader(item.assets[cloud_mask["asset"]].href) as src:
                    band_stats = src.part(bbox, max_size=256).statistics(categorical=True)
            stats = {"histogram": next(iter(band_stats.values())).histogram}
        else:
            stats = get_area_statistics(config, item.id, cloud_mask["asset"], bbox, {"categorical": "true"}, _session=_session)

        if stats:
            # categorical histogram: [[counts], [pixel values]]
            categories = {int(val): count for count, val in zip(*stats["histogram"])}

            # NaN if less than 80% of the area claimed by the footprint contains data (class 0 is nodata)
            if cloud_mask.get("check_coverage"):
                area = box(*bbox)
                claimed_share = shape(item.geometry).intersection(area).area / area.area
                data_pixels = sum(count for val, count in categories.items() if val != 0)
                if data_pixels / (stats["valid_pixels"] + stats["masked_pixels"]) < 0.8 * claimed_share:
                    return float("nan")

            # initialise values
            total_pixels = 0
            cloud_pixels = 0

            # classification layer logic (e.g. Sentinel-2 SCL)
            if "classes" in cloud_mask:
                # class 0 is nodata
                cat_counts = {k: v for k, v in categories.items() if k in range(1, 12)}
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
                    
    # network issues, invalid JSON or an unexpected structure: the caller falls back to the global cloud cover
    except (RequestException, JSONDecodeError, KeyError, RasterioError, RioTilerError):
        pass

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