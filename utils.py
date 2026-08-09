# --- WEB API & NETWORK LIBRARIES ---
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from requests.exceptions import RequestException, JSONDecodeError
from pystac_client import Client
# --- SPATIAL & GEODETIC LIBRARIES ---
import osmnx as ox
import geopandas as gpd
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
# --- SYSTEM & CONCURRENCY LIBRARIES ---
import concurrent.futures
from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx
# --- TIME LIBRARIES ---
from datetime import datetime, timedelta
# --- STREAMLIT ---
import streamlit as st
# --- TYPE HINTING ---
from typing import Tuple, List, Dict, Union, Optional, Any

# configuration dictionary
DATA_CONFIG = {
    "Sentinel-2 (visual)": {
        "catalog_url": "https://earth-search.aws.element84.com/v1",
        "collection": "sentinel-2-c1-l2a",
        "assets": ["red", "green", "blue"],
        "colormap": None
    },
    "Sentinel-1 (radar)": {
        "catalog_url": "https://earth-search.aws.element84.com/v1",
        "collection": "sentinel-1-grd",
        "assets": ["vv"],
        "colormap": "gray"
    },
    "Landsat 8-9 (thermal)": {
        "catalog_url": "https://planetarycomputer.microsoft.com/api/stac/v1",
        "collection": "landsat-c2-l2",
        "assets": ["lwir11"],
        "colormap": "magma" 
    }
}

# function to find most likely search result for city search
""""
@st.cache_data(show_spinner=False)
def get_most_popular_location(city_input: str) -> Union[Dict[str, str], str]:
    
    # get 10 results    
    url = "https://nominatim.openstreetmap.org/search"
    params = {"q": city_input, "format": "json", "limit": 10, "addressdetails": 1}
    headers = {"User-Agent": "SatelliteCityViewer/1.0"} 
    
    try:
        response = requests.get(url, params=params, headers=headers, timeout=5)
        if response.status_code == 200:
            data = response.json()
            
            if data:
                # sort by global importance 
                data.sort(key=lambda x: x.get("importance", 0), reverse=True)
                best_match = data[0]
                
                return best_match["display_name"]
            
    except Exception as e:
        st.warning(f"Geocoding pre-flight failed: {e}")
        
    return city_input
"""
    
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
        headers = {"User-Agent": "SatelliteCityViewer/1.0"} 
        
        response = requests.get(url, params=params, headers=headers, timeout=5)
        data = response.json()
        
        if not data:
            return None, None
            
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
    
    # if the city cannot be found, catch the crash and return empty variables
    except Exception:
        return None, None, False

# function for listing available satellite imagery
@st.cache_data(show_spinner="Retrieving satellite data...")
def get_satellite_images(
    catalog_url: str, 
    collection_id: str, 
    bbox: List[float], 
    _city_geom: BaseGeometry
    ) -> List[Any]:
    
    # get the time range
    end_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start_date = end_date - timedelta(days=180)
    time_range = f"{start_date.strftime('%Y-%m-%d')}/{end_date.strftime('%Y-%m-%d')}"
    
    # open catalog
    catalog = Client.open(catalog_url)

    # set up base search parameters
    search_params = {
        "collections": [collection_id], 
        "bbox": bbox,
        "datetime": time_range,
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        "max_items": 50
    }

    # only apply the cloud cover query if the collection is not Sentinel-1
    if "sentinel-1" not in collection_id.lower():
        search_params["query"] = {"eo:cloud_cover": {"lt": 60}}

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

    # only include datasets, which cover at least 80% of the city area 
    spatially_valid_items = []
    for item in items:
            
        item_geom = shape(item.geometry)
        item_gdf_unprojected = gpd.GeoDataFrame(geometry=[item_geom], crs="EPSG:4326")
        item_gdf_proj = item_gdf_unprojected.to_crs(city_gdf_proj.crs)
        item_geom_proj = item_gdf_proj.geometry.iloc[0]
        
        intersection_area = item_geom_proj.intersection(simplified_city_proj).area
        coverage_ratio = intersection_area / city_area
        
        # city covered?
        if coverage_ratio >= 0.8:
            spatially_valid_items.append(item)

    # grab main thread's context
    ctx = get_script_run_ctx()

    # initialise HTTP session
    http_session = requests.Session()

    # instruct the app to back off and retry up to 3 times if the server is overwhelmed
    retry_strategy = Retry(
        total=3,
        backoff_factor=1, 
        status_forcelist=[429, 500, 502, 503, 504], 
    )

    adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=4, max_retries=retry_strategy)
    http_session.mount("https://", adapter)

    # helper function to start cloud cover evaluation process
    def evaluate_cloud_cover(item):
        # inject context into background thread
        add_script_run_ctx(ctx=ctx)
        
        item_url = f"{catalog_url}/collections/{collection_id}/items/{item.id}"
        return get_local_cloud_cover(catalog_url, collection_id, item.id, item_url, bbox, _session=http_session)

    filtered_items = []

    # use ThreadPoolExecutor to make multiple HTTP requests simultaneously
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        cloud_results = list(executor.map(evaluate_cloud_cover, spatially_valid_items))

    # compile final list of images
    for item, local_cloud_pct in zip(spatially_valid_items, cloud_results):

        # automatically accept all SAR imagery (it penetrates clouds)
        if "sentinel-1" in collection_id.lower():
            filtered_items.append(item)

        # only accept local cloud cover <20% for sentinel-2 and landsat
        elif ("sentinel-2" in collection_id.lower() or "landsat" in collection_id.lower()) and local_cloud_pct is not None:
            if local_cloud_pct < 20: 
                filtered_items.append(item)
        
        # global fallback if API statistics fail
        else:
            if item.properties.get("eo:cloud_cover", 100) < 20:
                filtered_items.append(item)
        
        # stop, when target number of images reached
        if len(filtered_items) == 5:
            break

    # close http session to free up system resources
    http_session.close()

    return filtered_items

# funtion for filtering for the cloud cover over the city
def get_local_cloud_cover(
    catalog_url: str, 
    collection_id: str, 
    item_id: str, 
    item_url:str, 
    bbox: List[float], 
    _session: Union[requests.Session, Any] = requests
    ) -> Optional[float]:
    
    try:
        # determine target asset based on satellite platform
        if "sentinel-2" in collection_id.lower():
            target_asset = "scl"
        elif "landsat" in collection_id.lower():
            target_asset = "qa_pixel"
        else:
            return None # skip Sentinel-1 as SAR is not affected by clouds
            
        bbox_str = f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}"
        base_params = {"assets": "scl", "bbox": bbox_str, "categorical": "true", "max_size": 256}

        if "planetarycomputer" in catalog_url:
            endpoint = "https://planetarycomputer.microsoft.com/api/data/v1/item/statistics"
            params = {**base_params, "collection": collection_id, "item": item_id}
        else:
            endpoint = "https://titiler.xyz/stac/statistics"
            params = {**base_params, "url": item_url}
            
        response = _session.get(endpoint, params=params, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            asset_data = data.get(target_asset, {})
            categories = asset_data.get("categories") or asset_data
            
            if isinstance(categories, dict):
                # initialise values
                total_pixels = 0
                cloud_pixels = 0
                
                # Sentinel-2 logic
                if target_asset == "scl":
                    valid_classes = [str(i) for i in range(12)]
                    cat_counts = {str(k): v for k, v in categories.items() if str(k) in valid_classes}
                    if not cat_counts: 
                        return None
                    
                    total_pixels = sum(cat_counts.values())
                    cloud_pixels = cat_counts.get("8", 0) + cat_counts.get("9", 0) + cat_counts.get("10", 0)
                    return (cloud_pixels / total_pixels) * 100 if total_pixels > 0 else None
                
                # Landsat logic
                elif target_asset == "qa_pixel":
                    # bit 1: dilated cloud, bit 2: cirrus, bit 3: cloud, bit 4: cloud shadow
                    # binary combination: 0b11110 -> decimal evaluation: 2 + 4 + 8 + 16 = 30
                    cloud_bitmask = 30
                    
                    for pixel_val_str, count in categories.items():
                        try:
                            pixel_val = int(pixel_val_str)
                            
                            # skip fill values (bit 0) so they don't influence real target statistics
                            if pixel_val & 1:
                                continue
                                
                            total_pixels += count
                            
                            # execute a bitwise AND operator to check if any cloud flags are flipped
                            if pixel_val & cloud_bitmask:
                                cloud_pixels += count
                        except ValueError:
                            continue
                            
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
    catalog_url: str, 
    collection_id: str, 
    item_id: str, 
    item_url: str, 
    assets: List[str], 
    bbox: List[float]
    ) -> Tuple[float, float]:
    
    try:
        target_asset = assets[0]

        # get bounding box as the area considered for the brighness adjustment
        bbox_str = f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}"

        base_params = {"assets": target_asset, "bbox": bbox_str, "nodata": 0, "max_size": 256}

        if "planetarycomputer" in catalog_url:
            stats_endpoint = "https://planetarycomputer.microsoft.com/api/data/v1/item/statistics"
            params = {**base_params, "collection": collection_id, "item": item_id}
        else:
            stats_endpoint = "https://titiler.xyz/stac/statistics"
            params = {**base_params, "url": item_url}
            
        response = requests.get(stats_endpoint, params=params, timeout=15)
        
        if response.status_code == 200:
            data = response.json()
            stats = data.get(target_asset) or data.get("b1")
            
            if stats:
                if "percentile_2" in stats:
                    return stats["percentile_2"], stats["percentile_98"]
                elif "statistics" in stats:
                    s = stats["statistics"]
                    return s.get("pc2", 0), s.get("pc98", 3000)
            
    # catch network-level issues (timeouts, dropped connections)
    except RequestException as e:
        st.warning(f"Network error during auto-stretch calculation: {e}")
    # catch issues where the response isn't valid JSON
    except JSONDecodeError:
        st.warning(f"Received invalid JSON data from STAC API for item {item_id}")
    # catch issues where the dictionary structure doesn't match expectations
    except KeyError as e:
        st.warning(f"Unexpected data structure receivedin auto-stretch: missing key or index {e}")
    
    # fallback for thermal data
    if "landsat" in item_url.lower():
        return 35000, 45000 
    return 0, 3000

# test block to execute utils.py directly from the terminal
if __name__ == "__main__":
    print("Testing API Connection...")
    city_gdf, bbox, is_buffered = get_city_borders("Darmstadt, Germany")
    print(f"Successfully retrieved bounding box: {bbox}")
    print(f"Was it buffered? {is_buffered}")