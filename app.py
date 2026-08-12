# --- USER INTERFACE & MAPPING ---
import streamlit as st
import leafmap.foliumap as leafmap
# --- VISUALIZATION & MATH ---
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import math
import pandas as pd
import altair as alt
# --- LOCAL TIME CONVERSION ---
from datetime import datetime
from timezonefinder import TimezoneFinder
from zoneinfo import ZoneInfo
# --- URL FORMATTING ---
import urllib.parse
# --- CUSTOM ENGINE LIBRARIES ---
from utils import (
    DATA_CONFIG,
    get_city_borders,
    get_satellite_images,
    get_auto_stretch_values
)

# markdown configuration
st.markdown("""
    <style>
        
        /* disable cursor and editing in selectboxes */

        /* target every single element inside the selectbox container */
        div[data-testid="stSelectbox"] * {
            cursor: pointer !important;
            user-select: none !important; /* Prevents text highlighting */
            -webkit-user-select: none !important;
        }

        /* lock the input field specifically */
        div[data-testid="stSelectbox"] input {
            caret-color: transparent !important; /* Ensures no blinking line appears */
        }

        /* target the 'Value Container' where the text sits */
        div[data-baseweb="select"] > div {
            cursor: pointer !important;
        }
        
        /* ensure the dropdown arrow also shows the hand */
        div[data-testid="stSelectbox"] svg {
            cursor: pointer !important;
        }

        /* iframe format */
        
        iframe {
            border-radius: 8px;      /* rounds the map edges slightly */
        }

        /* sidebar format */
              
        section[data-testid="stSidebar"] {
            width: 400px !important;
        }

        /* hide the Streamlit element toolbar (fullscreen, save, etc.) */
        [data-testid="stElementToolbar"] {
            display: none !important;
            visibility: hidden !important;
        }

        /* hide the Vega-Lite specific action menu (the three dots on the chart) */
        .vega-embed summary {
            display: none !important;
        }
    </style>
""", unsafe_allow_html=True)

# initialise web app
st.set_page_config(
    page_title="Satellite City Viewer", 
    layout="wide",
    page_icon=":material/satellite_alt:"
)

st.title("Satellite City Viewer")
col1, col2, col3 = st.columns(3)

# add sidebar
with st.sidebar:
    st.markdown("""
    # About this app:
    This application enables you to comfortably view recent satellite imagery for a city of your choice. 
    Currently RGB images from Sentinel-2, Synthetic Aperture Radar (SAR) images from Sentinel-1 and
    Thermal Infrared images from Landsat 8 and 9 are available.
    """)

    st.info("""          
    **How to use the app:**
    1. choose the data source in the left menu box
    2. type your desired city in the text box and confirm by pressing the Enter key
    3. choose your desired date in the menu box on the right
    """, icon=":material/info:")
            
    with st.expander("How does the filtering work?"):       
        st.markdown("""The purpose of this app is to only show satellite images that cover a given city sufficiently. 
        Therefore only tiles that cover at least 80% of the city area are included.
        Additionally only images where the overall cloud cover is less than 60% and the local cloud cover
        within a bounding box around the city is less than 20%. 
        This filter is only applied to the RGB and thermal infrared data as SAR passes through clouds.
        """)

    with st.expander("Where does the data come from?"):            
        st.markdown("""All displayed data is acquired from  SpatioTemporal Asset Catalogs (STAC).
        The images from Sentinel-1 and 2 are acquired from the [Earthsearch Catalog](https://element84.com/earth-search/) by Element84 
        and the data from Landsat 8-9 is streamed using the API of [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com).
        """)

    with st.expander("How is the app built?"):          
        st.markdown("""The base for this application is formed by the open source framework [Streamlit](https://streamlit.io) that makes building webapps from Python scripts possible.
        Within this Streamlit page the geospatial visualisation is managed by the Python package [leafmap](https://leafmap.org), more specifically by the folium backend
        integrated in leafmap. The city search mechanism and the retrieval of administrative borders is carried out by the Nominatim API within [OSMnx](https://osmnx.readthedocs.io/).
        """)

    st.divider()
    st.markdown("""
    <style>
    .gray-text {
        color: #b0b0b0;
    }
    /* Style links specifically inside the gray-text block */
    .gray-text a {
        color: #a0a0a0 !important;      /* Makes the link text a similar light gray */
        text-decoration: underline;    /* Keeps the underline so users know it's clickable */
    }
    /* Optional: change color when hovering over the link */
    .gray-text a:hover {
        color: #1e90ff !important;      /* Brightens to white on hover */
    }
    </style>
                
    <div class="gray-text">
    <h2>References:</h2>
    This application is built using open-source tools and public datasets. My thanks go to the following providers:

    * **[OpenStreetMap (OSM):](https://www.openstreetmap.org/copyright)** All city boundaries and search functionalities are powered by OpenStreetMap. The data is licensed under the ODbL (Open Database License).
    * **[leafmap:](https://leafmap.org)** The interactive web mapping capabilities and tile layer integrations are powered by the leafmap Python library developed by Qiusheng Wu.
    * **[ESA (European Space Agency):](https://www.esa.int)** The Sentinel-1 SAR (Synthetic Aperture Radar) and Sentinel-2 MSI (MultiSpectral Instrument) satellite datasets are provided by the European Space Agency through the European Union's Copernicus Programme.
    * **[USGS (United States Geological Survey):](https://www.usgs.gov)** The Thermal Infrared Sensor (TIRS) data from Landsat 8 and Landsat 9 is provided courtesy of the U.S. Geological Survey and NASA (National Aeronautics and Space Administration).

    *Disclaimer: This application is provided "as-is" for educational and visualisation purposes.*
    </div>
    """, unsafe_allow_html=True)

# data selection
data_source = col1.selectbox("Which data source?", options=list(DATA_CONFIG.keys()))
config = DATA_CONFIG[data_source]

# city selection
city_name = col2.text_input("Which city?", value="Darmstadt, Germany")

# run script when new city is selected
if city_name and data_source:

    # get city borders
    city_gdf, bbox, is_buffered = get_city_borders(city_name)
    
    if city_gdf is None or bbox is None:
        st.warning("No city found for you search!")
    
    else:
        city_geom = city_gdf.geometry.unary_union

        # get satellite imagery
        items, timeline_data, next_overpass = get_satellite_images(config["catalog_url"], config["collection"], bbox, city_geom)
        
        if items:

            # create map and align with the central point of the city
            center_lat = city_gdf.geometry.centroid.y.iloc[0]
            center_lon = city_gdf.geometry.centroid.x.iloc[0]

            # Initialise the map
            m = leafmap.Map(
            center=[center_lat, center_lon], 
            scrollWheelZoom=False,
            basemap="SATELLITE"
            )

            # format date on time slider as DD-MM-YYYY
            def format_date_display(date_str):
                return datetime.strptime(date_str, "%Y-%m-%d").strftime("%d-%m-%Y")

            # add time selection
            image_options = {item.properties["datetime"][:10]: item for item in items}
            options_list = sorted(image_options.keys(), reverse=True)

            selected_date = col3.selectbox(
                "Which date?:", 
                options=options_list,
                format_func=format_date_display,
                index=0
            )

            selected_item = image_options[selected_date]

            # construct URL of selected item
            item_url = f"{config['catalog_url']}/collections/{config['collection']}/items/{selected_item.id}"

            # fetch min/max values
            auto_min, auto_max = get_auto_stretch_values(
                config["catalog_url"],
                config["collection"],
                selected_item.id,
                item_url, 
                config["assets"],
                bbox
            )

            # scale thermal data
            if "landsat" in config["collection"]:
                celsius_min = (auto_min * 0.00341802) + 149.0 - 273.15
                celsius_max = (auto_max * 0.00341802) + 149.0 - 273.15
            else:
                # fallback for sentinel
                celsius_min = auto_min
                celsius_max = auto_max

            # construct TiTiler URL manually
            if "planetarycomputer" in config["catalog_url"]:
                titiler_base = "https://planetarycomputer.microsoft.com/api/data/v1/item/tiles/WebMercatorQuad/{z}/{x}/{y}"
                params = [
                    f"collection={config['collection']}",
                    f"item={selected_item.id}"
                ]
            else:
                titiler_base = "https://titiler.xyz/stac/tiles/WebMercatorQuad/{z}/{x}/{y}"
                encoded_url = urllib.parse.quote(item_url, safe="")
                params = [
                    f"url={encoded_url}"
                ]

            # Apply appropriate stretching (rescale)
            if "sentinel-2" in config["collection"].lower():
                # tighter stretch to increase base contrast (0 to 20% reflectance)
                params.append("rescale=1100,3500")
                # apply stronger gamma and boost the saturation by 20%
                params.append("color_formula=gamma RGB 1.3 saturation 1.2")
            else:
                # dynamic stretch for thermal and radar data
                params.append(f"rescale={auto_min},{auto_max}")

            # add assets properly (TiTiler expects repeated parameters for lists, not commas)
            for asset in config["assets"]:
                params.append(f"assets={asset}")

            # add colormap if specified in the configuration
            if len(config["assets"]) == 1 and config.get("colormap"):
                params.append(f"colormap_name={config['colormap']}")

            # build final URL
            tile_url = f"{titiler_base}?{'&'.join(params)}"

            # add layer using the core tile rendering function
            m.add_tile_layer(
                url=tile_url,
                name=f"{data_source}: {selected_date}",
                attribution="Data: ESA/USGS, Tiles: TiTiler"
            )

            # --- City Borders ---

            # name layer and adjust colour based on the buffer status
            boundary_label = "buffer" if is_buffered else "border"
            boundary_colour = "red" if is_buffered else None

            # display city borders 
            m.add_gdf(
                city_gdf, 
                layer_name= f"{city_name} - {boundary_label}", 
                color=boundary_colour,
                fill_colors=["none"],
                info_mode=None
            )

            # force the initial bounds framing
            m.zoom_to_gdf(city_gdf)

            # export raw HTML
            map_html = m.to_html()

            # sanitize the city name to use it as a memory key
            city_key = urllib.parse.quote(city_name)

            # inject dual-fix javascript (scroll-jump fix + local memory tracking)
            map_html += f"""
            <script>
                // fix leafmap scroll jump bug
                function fixZoomScrollJump() {{
                    const elements = document.querySelectorAll('.leaflet-control a, .leaflet-bar a');
                    elements.forEach(el => {{
                        if (el.getAttribute('href') === '#') {{
                            el.removeAttribute('href'); // browser will no longer treat this as a link
                            el.style.cursor = 'pointer'; // manually restore the pointing hand cursor
                        }}
                    }});
                }}

                // client-side memory for map position
                function applyMapState() {{
                    var mapInstance = null;
                    // find the internal map object created by folium
                    for (var key in window) {{
                        if (key.startsWith("map_") && window[key] && typeof window[key].setView === 'function') {{
                            mapInstance = window[key];
                            break;
                        }}
                    }}

                    if (mapInstance) {{
                        var storageKey = "map_state_{city_key}";
                        
                        // restore state instantly if it exists for this specific city
                        var savedState = sessionStorage.getItem(storageKey);
                        if (savedState) {{
                            var state = JSON.parse(savedState);
                            mapInstance.setView([state.lat, state.lng], state.zoom, {{animate: false}});
                        }}

                        // save state to the browser every time the user finishes panning or zooming
                        mapInstance.on('moveend zoomend', function() {{
                            var center = mapInstance.getCenter();
                            var zoom = mapInstance.getZoom();
                            sessionStorage.setItem(storageKey, JSON.stringify({{lat: center.lat, lng: center.lng, zoom: zoom}}));
                        }});

                        // enable scroll wheel in fullscreen mode
                        document.addEventListener("fullscreenchange", function() {{
                            if (document.fullscreenElement) {{
                                mapInstance.scrollWheelZoom.enable();
                            }} else {{
                                mapInstance.scrollWheelZoom.disable();
                            }}
                        }});

                        // fallback for Safari browsers
                        document.addEventListener("webkitfullscreenchange", function() {{
                            if (document.webkitFullscreenElement) {{
                                mapInstance.scrollWheelZoom.enable();
                            }} else {{
                                mapInstance.scrollWheelZoom.disable();
                            }}
                        }});

                    }} else {{
                        // retry in 50ms if the map hasn't fully booted up yet
                        setTimeout(applyMapState, 50);
                    }}
                }}

                // Execute immediately! The DOMContentLoaded event has already passed.
                fixZoomScrollJump();
                
                // Observe the document for any UI elements Leaflet dynamically adds later
                const observer = new MutationObserver(fixZoomScrollJump);
                observer.observe(document.documentElement, {{ childList: true, subtree: true }});
                
                // Trigger the map state tracker
                applyMapState();
                
            </script>
            """

            # display map
            st.iframe(map_html, height=700)

            # read out UTC
            utc_time_str = selected_item.properties["datetime"]
            utc_dt = datetime.fromisoformat(utc_time_str.replace("Z", "+00:00"))
            
            # initialise timezone finder and locate timezone string for specific coordinates
            tf = TimezoneFinder()
            tz_string = tf.timezone_at(lng=center_lon, lat=center_lat)
            
            # convert UTC to the local timezone
            if tz_string:
                local_dt = utc_dt.astimezone(ZoneInfo(tz_string))
                local_display = local_dt.strftime("%d-%m-%Y %H:%M")
            else:
                tz_string = "Unknown"
                local_display = "N/A"

            utc_display = utc_dt.strftime("%d-%m-%Y %H:%M")

            # display times
            st.subheader("Image Acquisition Time")
            col1, col2 = st.columns(2)
            col1.metric("UTC (Universal Time Coordinated)", utc_display)
            col2.metric(f"Local Time ({tz_string})", local_display)

            # --- OVERPASS TIMELINE ---
            
            st.divider()
            st.subheader("Satellite Overpass Timeline")
            
            df = pd.DataFrame(timeline_data)

            # format cloud cover to be a readable string instead of a float/NaN
            df["Cloud Cover (%)"] = df["Cloud Cover (%)"].apply(
                lambda x: f"{x}%" if pd.notnull(x) else "N/A"
            )
            
            # map statuses to distinct colors
            domain = ["Valid", "Filtered (Low Area Coverage)", "Filtered (High Cloud Cover)", "Next Predicted Overpass"]
            range_ = ["#1f77b4", "#d3d3d3", "#a9a9a9", "#ff7f0e"] # Blue, light grey, dark grey, orange
            
            # build the interactive chart
            chart = alt.Chart(df).mark_tick(
                thickness=5,
                size=40,
                opacity=0.9
            ).encode(
                x=alt.X(
                    'Date:T', 
                    title='Timeline (Last 6 Months)',
                    axis=alt.Axis(
                        offset=15, 
                        labelPadding=5,
                        format="%B",
                        tickCount="month",
                        labelAlign="left",  # start text exactly on the 1st of the month
                    )
                ),
                color=alt.Color(
                    'Status:N', 
                    scale=alt.Scale(domain=domain, range=range_), 
                    legend=alt.Legend(
                        title="Overpass Status", 
                        orient="bottom",
                        labelLimit=0
                    )
                ),
                tooltip=['Date:T', 'Status:N', 'Cloud Cover (%):N']
            ).properties(height=140)

            st.altair_chart(chart, width="stretch")

            # --- TEMPERATURE SCALE ---
            
            # display temperature scale when thermal imagery selected
            if "landsat" in config["collection"] and config.get("colormap"): 

                st.subheader("Temperature Scale")
                
                legend_label = "Surface Temperature (°C)" if "landsat" in config["collection"] else "Value"
                cmap_name = config["colormap"]
                
                # mathematically extract the colors from the Matplotlib colormap
                cmap = plt.get_cmap(cmap_name)
                hex_colors = [mcolors.to_hex(cmap(i / 10)) for i in range(11)]
                css_gradient = f"linear-gradient(to right, {', '.join(hex_colors)})"
                
                # calculate ticks at every 5 degrees
                start_tick = math.ceil(celsius_min / 5) * 5
                end_tick = math.floor(celsius_max / 5) * 5
                
                ticks_html = ""
                if celsius_max > celsius_min:
                    tick_values = range(start_tick, end_tick + 1, 5)
                    for val in tick_values:
                        pct = ((val - celsius_min) / (celsius_max - celsius_min)) * 100
                        # Notice we removed the \n from the end of this line!
                        ticks_html += f'<span style="position: absolute; left: {pct}%; transform: translateX(-50%);">{val}</span>'
                
                # build the HTML string
                legend_html = f"""<div style="width: 100%; padding: 10px 0;">
                <div style="width: 100%; height: 25px; background: {css_gradient}; border-radius: 4px;"></div>
                <div style="position: relative; width: 100%; height: 20px; margin-top: 4px; color: var(--text-color); font-family: sans-serif; font-size: 15px;">
                {ticks_html}
                </div>
                <div style="text-align: center; width: 100%; margin-top: 8px; color: var(--text-color); font-family: sans-serif; font-size: 16px; font-weight: 500;">
                {legend_label}
                </div>
                </div>"""
                
                # render the HTML directly into the Streamlit app
                st.markdown(legend_html, unsafe_allow_html=True)

        else:
            st.warning("No clear images found in the last 6 months!")
else:
    st.warning("No city selected!")