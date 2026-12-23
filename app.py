# --- USER INTERFACE & MAPPING ---
import streamlit as st
import leafmap.foliumap as leafmap
import folium
from folium.plugins import SideBySideLayers
from folium.template import Template
from streamlit_searchbox import st_searchbox
# --- VISUALIZATION & MATH ---
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
from matplotlib.ticker import MaxNLocator
import pandas as pd
import altair as alt
# --- LOCAL TIME CONVERSION ---
from datetime import datetime, timedelta, timezone
from timezonefinder import TimezoneFinder
from zoneinfo import ZoneInfo
# --- URL FORMATTING ---
import urllib.parse
import json
import requests
# --- FILE PATHS ---
from pathlib import Path
# --- CUSTOM ENGINE LIBRARIES ---
from utils import (
    DATA_CONFIG,
    TIME_MACHINE_CONFIGS,
    TILERS,
    FORECAST_DAYS,
    get_item_params,
    get_cloud_masked_expression,
    get_city_borders,
    get_city_suggestions,
    get_satellite_images,
    get_cloud_forecast,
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

        /* fold the selectbox menus out (clip-path, because the popover is positioned with transform) */
        @keyframes fold-out {
            from { clip-path: inset(0 -20px 100% -20px); opacity: 0; }
            to { clip-path: inset(0 -20px -30px -20px); opacity: 1; }
        }
        div[data-baseweb="popover"]:has([data-testid="stSelectboxVirtualDropdown"]) {
            animation: fold-out 0.25s ease-out;
        }
        /* when closing, delay BaseWeb's own fade so the menu stays until the close animation takes over (see script below) */
        body:not(:has(input[aria-expanded="true"])) div[data-baseweb="popover"]:has([data-testid="stSelectboxVirtualDropdown"]) {
            transition-delay: 1s !important;
        }

        /* turn the selectbox arrow up while its menu is open */
        div[data-baseweb="select"] svg[title="open"] {
            transition: transform 0.25s ease;
        }
        div[data-baseweb="select"]:has(input[aria-expanded="true"]) svg[title="open"] {
            transform: rotate(180deg);
        }

        /* the script-only element (menu close animation) shouldn't add a gap to the layout */
        div[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] > script:only-child) {
            display: none;
        }

        /* target the 'Value Container' where the text sits */
        div[data-baseweb="select"] > div {
            cursor: pointer !important;
        }
        
        /* ensure the dropdown arrow also shows the hand */
        div[data-testid="stSelectbox"] svg {
            cursor: pointer !important;
        }

        /* black legend and axis label text in light mode, white in dark mode */
        .vega-embed .role-legend text,
        .vega-embed .role-axis-label text {
            fill: light-dark(#000, #fff);
        }

        /* smoothly resize the columns when the time machine boxes appear */
        div[data-testid="stColumn"] {
            transition: flex 0.4s ease, width 0.4s ease, min-width 0.4s ease, margin-left 0.4s ease;
        }

        /* gray box around the time machine (same gray as the chart legend), only visible while the toggle is on */
        .st-key-time_machine_box {
            position: relative;
            border-radius: 10px;
            transition: background-color 0.4s ease, padding 0.4s ease;
        }
        .st-key-time_machine_box:has(.st-key-time_machine input:checked) {
            padding: 2.5rem 0.75rem 0.75rem;
            background-color: rgba(128, 128, 128, 0.07);
        }

        /* the heading is placed in the top padding of the box */
        .st-key-time_machine_box > :first-child {
            position: absolute;
            top: 0.5rem;
            left: 0.75rem;
            white-space: nowrap;
            visibility: hidden;
            opacity: 0;
            transition: opacity 0.4s ease;
        }
        .st-key-time_machine_box:has(.st-key-time_machine input:checked) > :first-child {
            visibility: visible;
            opacity: 1;
        }

        /* hide the year and compare date columns on narrow (stacked) screens while the time machine is off */
        @media (max-width: 639px) {
            .st-key-time_machine_box:not(:has(.st-key-time_machine input:checked)) div[data-testid="stColumn"]:not(:last-child) {
                display: none;
            }
        }

        /* keep the "Which year?" and "Which date?" labels on one line and clip them while their columns slide open */
        .st-key-time_machine_box div[data-testid="stColumn"]:not(:last-child) {
            overflow: hidden;
        }
        .st-key-time_machine_box div[data-testid="stColumn"]:not(:last-child) [data-testid="stWidgetLabel"] * {
            white-space: nowrap;
        }

        /* keep all columns in one row while they resize (narrow screens still stack) */
        @media (min-width: 640px) {
            div[data-testid="stHorizontalBlock"] {
                flex-wrap: nowrap;
            }

            /* lock the toggle to the right edge with a fixed width, so only the other boxes resize */
            .st-key-time_machine_box div[data-testid="stColumn"]:last-child {
                flex: 0 0 auto;
                width: auto;
                margin-left: auto;
                white-space: nowrap;
            }

            /* the time machine box wraps onto a second line instead of squeezing the other boxes */
            div[data-testid="stHorizontalBlock"]:has(.st-key-time_machine_box) {
                flex-wrap: wrap;
                margin-top: -1.5rem;
            }
            /* the margin and padding keep the space of the gray box free, so nothing moves up or down when it appears */
            div[data-testid="stHorizontalBlock"]:has(.st-key-time_machine_box) > div[data-testid="stColumn"]:not(:has(.st-key-time_machine_box)) {
                flex: 1 1 8.5rem;
                min-width: 8.5rem;
                margin-top: 2.5rem;
                padding-bottom: 0.75rem;
            }
            .st-key-time_machine_box {
                padding-bottom: 0.75rem;
            }

            /* the year and compare date columns (and their gaps) open directly on the toggle state, so they slide as soon as it is clicked */
            div[data-testid="stColumn"]:has(> * .st-key-time_machine_box) {
                flex: 0 0 8.75rem;
                min-width: 8.75rem;
            }
            div[data-testid="stColumn"]:has(> * .st-key-time_machine_box):has(.st-key-time_machine input:checked) {
                flex: 2 1 29.25rem;
                min-width: 29.25rem;
            }
            .st-key-time_machine_box div[data-testid="stColumn"]:not(:last-child) {
                flex: 1 1 0px;
                min-width: 0;
            }
            .st-key-time_machine_box:not(:has(.st-key-time_machine input:checked)) div[data-testid="stColumn"]:not(:last-child) {
                flex: 0 0 0px;
                margin-right: -1rem;
            }
        }

        /* keep the city searchbox at its collapsed height, so the opened list overlays the map instead of moving the layout */
        div[data-testid="stElementContainer"]:has(iframe[title="streamlit_searchbox.searchbox"]) {
            height: 68px !important;
            position: relative;
            /* keep Streamlit's loading skeleton at the bottom, aligned with the other boxes */
            display: flex;
            flex-direction: column;
            justify-content: flex-end;
            overflow: visible;
            z-index: 10;
        }
        /* no height transition: react-select would scroll its menu into view inside the still small iframe (box jumps) */
        iframe[title="streamlit_searchbox.searchbox"] {
            position: absolute;
            top: 28px;
            left: 0;
            width: 100%;
        }
        /* the searchbox's own label can't be styled inside its iframe, so draw it like a Streamlit widget label */
        div[data-testid="stElementContainer"]:has(iframe[title="streamlit_searchbox.searchbox"])::before {
            content: "Which city?";
            position: absolute;
            top: 0;
            height: 1.5rem;
            display: flex;
            align-items: center;
            font-size: 0.875rem;
            line-height: 1.6;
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

# the menus are removed as soon as they close, so put a copy back in their place and fold it in
st.html("""
<script>
if (!window.menuCloseAnimation) {
    window.menuCloseAnimation = true;
    const foldIn = [{clipPath: "inset(0 -20px -30px -20px)", opacity: 1}, {clipPath: "inset(0 -20px 100% -20px)", opacity: 0}];
    const copies = new WeakSet();

    function animateClose(doc, selector, onClose) {
        // removed elements forget their scroll position, so remember it for the copy
        doc.addEventListener("scroll", e => e.target.lastScrollTop = e.target.scrollTop, true);
        new doc.defaultView.MutationObserver(records => records.forEach(record => {
            // BaseWeb swaps the menu's classes for a shifted closing state first: remember the open ones
            if (record.type === "attributes") {
                if (record.target.matches(selector)) record.target.openClass = record.oldValue;
                return;
            }
            record.removedNodes.forEach(node => {
                const menu = node.nodeType === 1 && !copies.has(node) && (node.matches(selector) ? node : node.querySelector(selector));
                if (!menu) return;
                const copy = node.cloneNode(true);
                const copyMenu = copy.matches(selector) ? copy : copy.querySelector(selector);
                copies.add(copy);
                copy.style.pointerEvents = "none";
                copyMenu.style.animation = "none";
                if (menu.openClass) copyMenu.className = menu.openClass;
                // BaseWeb first removes the menu's layer from the page, then the menu from that layer
                if (record.target.isConnected) {
                    record.target.insertBefore(copy, record.nextSibling?.parentNode === record.target ? record.nextSibling : null);
                } else {
                    doc.body.appendChild(copy);
                }
                const copyParts = copy.querySelectorAll("*");
                node.querySelectorAll("*").forEach((el, i) => { if (el.lastScrollTop) copyParts[i].scrollTop = el.lastScrollTop; });
                const done = onClose && onClose(copyMenu);
                copyMenu.animate(foldIn, {duration: 200, easing: "ease-in", fill: "forwards"}).onfinish = () => {
                    copy.remove();
                    done && done();
                };
            });
        })).observe(doc.body, {childList: true, subtree: true, attributes: true, attributeFilter: ["class"], attributeOldValue: true});
    }

    // selectbox menus (data source, dates)
    animateClose(document, '[data-baseweb="popover"]:has([data-testid="stSelectboxVirtualDropdown"])');

    // a click on the (up) arrow of an open selectbox closes its menu, BaseWeb would keep it open
    let closedByArrow = false;
    document.addEventListener("mousedown", e => {
        const arrow = e.target.closest('[data-baseweb="select"] svg[title="open"]');
        closedByArrow = !!(arrow && arrow.closest('[data-baseweb="select"]').querySelector('input[aria-expanded="true"]'));
        if (!closedByArrow) return;
        e.preventDefault();
        e.stopPropagation();
    }, true);
    document.addEventListener("click", e => {
        if (!closedByArrow) return;
        closedByArrow = false;
        e.stopPropagation();
        document.body.click(); // BaseWeb closes its menu on a click outside of it
    }, true);

    // city suggestions: keep the searchbox iframe at its open height until the copy has folded in.
    // the copy is fixed, so the searchbox doesn't count it when it measures its own iframe height
    function hookSearchbox() {
        const frame = document.querySelector('iframe[title="streamlit_searchbox.searchbox"]');
        const doc = frame && frame.contentDocument;
        if (!doc || !doc.body || doc.menuCloseAnimation) return;
        doc.menuCloseAnimation = true;
        animateClose(doc, '[class*="-menu"]', copyMenu => {
            const rect = copyMenu.getBoundingClientRect();
            Object.assign(copyMenu.style, {position: "fixed", top: rect.top + "px", left: rect.left + "px", width: rect.width + "px", margin: "0"});
            frame.style.minHeight = frame.offsetHeight + "px";
            return () => frame.style.minHeight = "";
        });
    }
    new MutationObserver(hookSearchbox).observe(document.body, {childList: true, subtree: true});
    hookSearchbox();
}
</script>
""", unsafe_allow_javascript=True)

st.title("Satellite City Viewer")
# the columns for the year and the second date always exist (so the toggle never moves), but are collapsed by CSS while the toggle is off
col1, col2, col3, col4 = st.columns([3, 3, 3, 10], vertical_alignment="bottom")
with col4.container(key="time_machine_box"):
    st.markdown("**Compare with**")
    year_col, compare_col, toggle_col = st.columns([3, 3, 4], vertical_alignment="bottom")

# split README.md into sections by "## " headings so the sidebar text has a single source
def load_readme_sections() -> dict:
    sections = {"intro": ""}
    heading = "intro"
    for line in (Path(__file__).parent / "README.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            sections[heading] = ""
        elif not line.startswith("# "):
            sections[heading] += line.rstrip() + "\n"
    return sections

readme = load_readme_sections()

# folium's side-by-side control, but with a list of layers per side
# (leaflet-side-by-side clips only one layer per side, so its clip is copied to the other layers of that side)
class SideBySideStacks(SideBySideLayers):
    _template = Template("""
        {% macro script(this, kwargs) %}
            var {{ this.get_name() }}_sides = [
                [{% for layer in this.layer_left %}{{ layer.get_name() }},{% endfor %}],
                [{% for layer in this.layer_right %}{{ layer.get_name() }},{% endfor %}]
            ];
            var {{ this.get_name() }} = L.control.sideBySide(...{{ this.get_name() }}_sides);
            {{ this.get_name() }}._updateClip = function () {
                L.Control.SideBySide.prototype._updateClip.call(this);
                var clips = [this._leftLayer, this._rightLayer].map(function (l) { return l ? l.getContainer().style.clip : ""; });
                {{ this.get_name() }}_sides.forEach(function (layers, i) {
                    layers.forEach(function (l) { if (l.getContainer()) l.getContainer().style.clip = clips[i]; });
                });
            };
            {{ this.get_name() }}.addTo({{ this._parent.get_name() }});
        {% endmacro %}
    """)

# add sidebar
with st.sidebar:
    st.markdown("# About this app:")
    # only the first paragraph of the intro (skips the web app badge)
    st.markdown(readme["intro"].strip().split("\n\n")[0])

    st.info("""          
    **How to use the app:**
    1. choose the data source in the left menu box
    2. type your desired city in the search box and pick a suggestion (or press Enter to search exactly what you typed)
    3. choose your desired date in the menu box on the right
    4. optionally switch on the *Time machine*, pick a year (back to 1984) and a second date, and drag the slider on the map to compare both images
    """,icon=":material/info:")
            
    for heading in ["How does the filtering work?", "Where does the data come from?", "How is the app built?"]:
        with st.expander(heading):
            st.markdown(readme[heading])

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
    """, unsafe_allow_html=True)

    # blank lines around the README text let markdown render inside the HTML div
    st.markdown(
        f'<div class="gray-text">\n\n<h2>References:</h2>\n\n{readme[":books: References"]}\n</div>',
        unsafe_allow_html=True
    )

# data selection
data_source = col1.selectbox("Which data source?", options=list(DATA_CONFIG.keys()))
config = DATA_CONFIG[data_source]

# city selection
# fragment: typing only reruns the searchbox, a selection or reset reruns the whole app
@st.fragment
def city_searchbox():
    # Darmstadt is a greyed-out placeholder on first load, so clicking in the empty box starts a new search
    current_city = st.session_state.get("city_search", {}).get("result", "Darmstadt, Germany")
    react_key = st.session_state.get("city_search", {}).get("key_react")
    if react_key and (st.session_state.get(react_key) or {}).get("interaction") != "reset":
        st.session_state["reset_done"] = False

    # the library gives the component a new key on reset, which rebuilds its iframe (loading skeleton): keep the old one.
    # the component then keeps reporting "reset" on every rerun, so stop once the box has been updated
    def on_reset():
        st.session_state["city_search"]["key_react"] = react_key
        if st.session_state.get("reset_done"):
            st.stop()
        st.session_state.update(reset_done=True, city_cleared=True)

    st_searchbox(
        get_city_suggestions,
        placeholder="Type city..." if st.session_state.get("city_cleared") else current_city,
        default=current_city,
        debounce=300,
        edit_after_submit="option",
        # the nested selectors hide the "No options" menu, so it only opens once there are suggestions, and fold the menu out
        # (the iframe body is made transparent, otherwise its background shows the full menu area at once)
        style_overrides={"searchbox": {"control": {"borderRadius": "0.5rem", "minHeight": "40px",
                                                   "body:has(&)": {"backgroundColor": "transparent"},
                                                   "& + div[class*='-menu']": {"animation": "fold-out 0.25s ease-out"},
                                                   # arrow turns up while suggestions are shown (not for the closing copy, which has pointer-events set)
                                                   "& > div:last-child > :last-child svg": {"transition": "transform 0.25s ease"},
                                                   "&:has(+ div[class*='-menu']:not([style*='pointer-events']) [id*='-option-']) > div:last-child > :last-child svg": {"transform": "rotate(180deg)"},
                                                   "& + div[class*='-menu']:not(:has([id*='-option-']))": {"display": "none"},
                                                   "@keyframes fold-out": {"from": {"clipPath": "inset(0 -20px 100% -20px)", "opacity": 0},
                                                                           "to": {"clipPath": "inset(0 -20px -30px -20px)", "opacity": 1}}},
                                       "menuList": {"borderRadius": "0.5rem"},
                                       "placeholder": {"whiteSpace": "nowrap", "overflow": "hidden", "textOverflow": "ellipsis"}}},
        rerun_scope="fragment",
        submit_function=lambda _: st.rerun(),
        reset_function=on_reset,
        key="city_search",
    )

with col2:
    city_searchbox()
city_name = st.session_state["city_search"]["result"]

# run script when new city is selected
if city_name and data_source:

    # get city borders
    try:
        city_gdf, bbox, is_buffered = get_city_borders(city_name)
    except requests.RequestException as e:
        st.error(f"The city search (Nominatim) is not reachable right now: {e}")
        st.stop()

    if city_gdf is None or bbox is None:
        st.warning("No city found for you search!")
    
    else:
        city_geom = city_gdf.geometry.unary_union

        # get satellite imagery
        images, timeline_data, upcoming_passes = get_satellite_images(config, bbox, city_geom)

        if images:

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
            image_options = {tiles[0].properties["datetime"][:10]: tiles for tiles in images}
            options_list = sorted(image_options.keys(), reverse=True)

            selected_date = col3.selectbox(
                "Which date?",
                options=options_list,
                format_func=format_date_display,
                index=0
            )

            # before/after comparison with a second date, from the last 6 months (same source) or a chosen year
            time_machine = toggle_col.toggle("Time machine", key="time_machine")

            # shown images as (date, config, tiles)
            shown = [(selected_date, config, image_options[selected_date])]
            hist_timeline = None
            if time_machine:
                recent = "Last 6 months"
                year_configs = {}
                for cfg in TIME_MACHINE_CONFIGS:
                    for y in range(cfg["years"][0], (cfg["years"][1] or datetime.now().year) + 1):
                        year_configs.setdefault(y, []).append(cfg)
                compare_year = year_col.selectbox("Which year?", options=[recent] + sorted(year_configs, reverse=True), key="compare_year")

                if compare_year == recent:
                    compare_config, compare_images = config, dict(image_options)
                else:
                    # sharpest satellite first, the next one only if there is no clear image
                    for compare_config in year_configs[compare_year]:
                        hist_images, hist_timeline, _ = get_satellite_images(compare_config, bbox, city_geom, year=compare_year)
                        if hist_images:
                            break
                    compare_images = {tiles[0].properties["datetime"][:10]: tiles for tiles in hist_images}

                # don't compare an image with itself
                if compare_config["collection"] == config["collection"]:
                    compare_images.pop(selected_date, None)

                if not compare_images:
                    if compare_year == recent:
                        st.info("Only one clear image in the last 6 months. Pick a year to compare it with the past.")
                    else:
                        st.warning(f"No clear image found in {compare_year}!")

                compare_options = sorted(compare_images.keys(), reverse=True)
                compare_date = compare_col.selectbox(
                    "Which date?",
                    options=compare_options,
                    format_func=format_date_display,
                    index=len(compare_options) - 1 if compare_year == recent and compare_options else 0,
                    disabled=not compare_options
                )
                if compare_date:
                    shown.append((compare_date, compare_config, compare_images[compare_date]))

            # older date on the left (before), newer on the right (after)
            shown.sort(key=lambda s: s[0])
            compare = len(shown) > 1
            shown_dates = [date for date, _, _ in shown]
            shown_items = [tiles[0] for _, _, tiles in shown]

            # fetch min/max values of the current source (shared across both dates, so colours stay comparable)
            stretch_values = [get_auto_stretch_values(config, tiles[0].id, bbox) for _, cfg, tiles in shown if cfg is config]
            auto_min = min(v[0] for v in stretch_values)
            auto_max = max(v[1] for v in stretch_values)

            def build_tile_url(cfg, item):
                # construct TiTiler URL parameters
                params = get_item_params(cfg, item.id)

                # cloud pixels are 0 and lie outside every colour interval, so the tiler draws them transparent
                if cfg["cloud_fill"]:
                    params["expression"] = get_cloud_masked_expression(cfg)
                    params["asset_as_band"] = "true"
                    cmap = plt.get_cmap(cfg["colormap"])
                    steps = 128
                    edges = [round(auto_min + (auto_max - auto_min) * i / steps) for i in range(steps + 1)]
                    edges[0], edges[-1] = 1, 65536
                    intervals = [[[edges[i], edges[i + 1]], [round(c * 255) for c in cmap(i / (steps - 1))]] for i in range(steps)]
                    params["colormap"] = json.dumps(intervals, separators=(",", ":"))
                    return f"{TILERS[cfg['tiler']]['tiles']}?{urllib.parse.urlencode(params)}"

                # apply fixed stretch from config if given, otherwise dynamic stretch
                params["rescale"] = cfg["rescale"] or f"{auto_min},{auto_max}"
                if cfg.get("rescale_without_offset") and float(item.properties["s2:processing_baseline"]) < 4:
                    params["rescale"] = cfg["rescale_without_offset"]
                if cfg["color_formula"]:
                    params["color_formula"] = cfg["color_formula"]

                # add assets (TiTiler expects repeated parameters for lists, which doseq handles)
                params["assets"] = cfg["assets"]
                if cfg["expression"]:
                    params["expression"] = cfg["expression"]
                    params["asset_as_band"] = "true"

                # add colormap if specified in the configuration
                if len(cfg["assets"]) == 1 and cfg.get("colormap"):
                    params["colormap_name"] = cfg["colormap"]

                # build final URL
                return f"{TILERS[cfg['tiler']]['tiles']}?{urllib.parse.urlencode(params, doseq=True)}"

            # true colour image of the same scene, shown below the masked clouds
            def build_fill_url(cfg, item):
                params = get_item_params(cfg, item.id)
                params.update({"assets": cfg["cloud_fill"]["assets"], "color_formula": cfg["cloud_fill"]["color_formula"], "nodata": 0})
                return f"{TILERS[cfg['tiler']]['tiles']}?{urllib.parse.urlencode(params, doseq=True)}"

            # tile layers per date: true colour (if configured) below the data layer
            def build_layers(cfg, tiles, date):
                layer_args = {"attr": cfg["attribution"], "overlay": True, "max_zoom": 30, "max_native_zoom": 30}
                layers = []

                # the group gives all tiles of an image a single entry in the layer menu
                def add_tiles(build_url, name):
                    group = folium.FeatureGroup(name=name).add_to(m)
                    for item in tiles:
                        west, south, east, north = item.bbox
                        layers.append(folium.TileLayer(tiles=build_url(cfg, item), bounds=[[south, west], [north, east]], **layer_args).add_to(group))

                if cfg["cloud_fill"]:
                    add_tiles(build_fill_url, f"True color (clouds): {date}")
                add_tiles(build_tile_url, f"{cfg.get('name', data_source)}: {date}")
                return layers

            layers_per_date = [build_layers(cfg, tiles, date) for date, cfg, tiles in shown]

            if compare:
                # swipe map: the tile layers of each date on one side, separated by a draggable vertical slider
                SideBySideStacks(*layers_per_date).add_to(m)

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

            # hide the map from the very first paint, so that it can fade in smoothly once it is ready
            map_html = map_html.replace(
                "<head>",
                """<head><style>
                    html, body { background: #fff; }
                    .leaflet-container { opacity: 0; transition: opacity 0.6s ease; }
                    .leaflet-container.map-ready { opacity: 1; }
                    /* without href the control symbols count as text, so fast clicks would select them */
                    .leaflet-control a, .leaflet-bar a { user-select: none; -webkit-user-select: none; }
                </style>""",
                1
            )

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
                        // Leaflet focuses the map on every click (keyboard control), which scrolls the Streamlit page to the map
                        var container = mapInstance.getContainer();
                        var nativeFocus = container.focus;
                        container.focus = function() {{ nativeFocus.call(container, {{preventScroll: true}}); }};

                        var storageKey = "map_state_{city_key}";
                        
                        // restore state instantly if it exists for this specific city
                        var savedState = sessionStorage.getItem(storageKey);
                        if (savedState) {{
                            var state = JSON.parse(savedState);
                            mapInstance.setView([state.lat, state.lng], state.zoom, {{animate: false}});
                        }}

                        // fade the map in once the saved view is applied and the visible tiles have loaded
                        function revealMap() {{
                            mapInstance.getContainer().classList.add('map-ready');
                        }}
                        var loadingLayers = [];
                        mapInstance.eachLayer(function(layer) {{
                            if (layer instanceof L.GridLayer && layer.isLoading()) {{
                                loadingLayers.push(layer);
                            }}
                        }});
                        var remaining = loadingLayers.length;
                        if (remaining === 0) {{
                            revealMap();
                        }}
                        loadingLayers.forEach(function(layer) {{
                            layer.once('load', function() {{
                                if (--remaining === 0) revealMap();
                            }});
                        }});
                        // never stay hidden if a tile server is slow
                        setTimeout(revealMap, 1500);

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

            # attach the date labels to the slider divider, so that they move with it
            if compare:
                map_html += f"""
                <style>
                    .sbs-label {{
                        position: absolute;
                        top: 12px;
                        padding: 4px 10px;
                        background: white;
                        border-radius: 6px;
                        box-shadow: 0 1px 4px rgba(0, 0, 0, 0.3);
                        font: 600 13px sans-serif;
                        color: #333;
                        white-space: nowrap;
                    }}
                </style>
                <script>
                    function addSliderLabels() {{
                        var divider = document.querySelector('.leaflet-sbs-divider');
                        if (!divider) {{
                            setTimeout(addSliderLabels, 50);
                            return;
                        }}
                        divider.insertAdjacentHTML('beforeend',
                            '<div class="sbs-label" style="right: 12px;">{format_date_display(shown_dates[0])}</div>' +
                            '<div class="sbs-label" style="left: 12px;">{format_date_display(shown_dates[1])}</div>'
                        );
                    }}
                    addSliderLabels();
                </script>
                """

            # display map
            st.iframe(map_html, height=700)

            # initialise timezone finder and locate timezone string for specific coordinates
            tf = TimezoneFinder()
            tz_string = tf.timezone_at(lng=center_lon, lat=center_lat)

            st.subheader("Image Acquisition Time")
            time_cols = st.columns(2) if compare else None

            for i, item in enumerate(shown_items):
                # read out UTC
                utc_time_str = item.properties["datetime"]
                utc_dt = datetime.fromisoformat(utc_time_str.replace("Z", "+00:00"))

                # convert UTC to the local timezone
                if tz_string:
                    local_dt = utc_dt.astimezone(ZoneInfo(tz_string))
                    local_display = local_dt.strftime("%d-%m-%Y %H:%M")
                else:
                    local_display = "N/A"

                utc_display = utc_dt.strftime("%d-%m-%Y %H:%M")

                utc_label = "UTC (Universal Time Coordinated)"
                local_label = f"Local Time ({tz_string or 'Unknown'})"

                # display times: before/after stacked in two columns, single image side by side
                if compare:
                    with time_cols[i]:
                        st.markdown(f"##### {['Before', 'After'][i]}")
                        st.metric(utc_label, utc_display)
                        st.metric(local_label, local_display)
                else:
                    col1, col2 = st.columns(2)
                    col1.metric(utc_label, utc_display)
                    col2.metric(local_label, local_display)

            # --- OVERPASS TIMELINE ---
            
            st.divider()
            st.subheader("Satellite Overpass Timeline")

            def format_local(dt):
                return dt.astimezone(ZoneInfo(tz_string)).strftime("%d-%m-%Y %H:%M") if tz_string else dt.strftime("%d-%m-%Y %H:%M UTC")

            # forecast cloud cover per predicted pass (None = forecast not available)
            pass_clouds = None
            if config["cloud_mask"] is not None:
                try:
                    forecast = get_cloud_forecast(center_lat, center_lon)
                    # look up each pass at its nearest full hour
                    pass_clouds = {p: forecast.get((p + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)) for p in upcoming_passes}
                except requests.RequestException:
                    pass

            # only passes still in the future count (the image list is cached for 6 h)
            future_passes = [p for p in upcoming_passes if p > datetime.now(timezone.utc)]

            if future_passes:
                if config["cloud_mask"] is None:
                    st.metric("Next Overpass (Local Time)", format_local(future_passes[0]))
                    st.caption("Radar sees through clouds, so every overpass gives a usable image.")
                elif pass_clouds is None:
                    st.metric("Next Overpass (Local Time)", format_local(future_passes[0]))
                    st.caption("The cloud forecast (Open-Meteo) is not available right now.")
                else:
                    # clear = same threshold as the local cloud filter
                    clear_pass = next((p for p in future_passes if pass_clouds.get(p) is not None and pass_clouds[p] < 20), None)
                    if clear_pass:
                        col1, col2 = st.columns(2)
                        col1.metric("Next Likely Clear Image (Local Time)", format_local(clear_pass))
                        col2.metric("Forecast Cloud Cover", f"{pass_clouds[clear_pass]:g}%")
                    else:
                        st.info(f"No clear overpass forecast in the next {FORECAST_DAYS} days. Next overpass: {format_local(future_passes[0])}")
                    st.caption("Cloud forecast by Open-Meteo. Forecasts more than about a week ahead are uncertain.")

            # add the forecast to the predicted passes of the timeline
            if pass_clouds:
                for row in timeline_data:
                    if row["Status"] == "Predicted Overpass":
                        row["Cloud Cover (%)"] = pass_clouds.get(row["Date"])

            def show_timeline_chart(timeline_data, chart_config):
                df = pd.DataFrame(timeline_data)

                # format cloud cover to be a readable string instead of a float/NaN
                df["Cloud Cover (%)"] = df["Cloud Cover (%)"].apply(
                    lambda x: f"{x}%" if pd.notnull(x) else "N/A"
                )
                is_forecast = (df["Status"] == "Predicted Overpass") & (df["Cloud Cover (%)"] != "N/A")
                df.loc[is_forecast, "Cloud Cover (%)"] += " (forecast)"

                # highlight the dates of this source currently displayed on the map
                chart_dates = [date for date, cfg, _ in shown if cfg is chart_config]
                is_shown = (df["Status"] == "Valid") & df["Date"].apply(lambda d: d.strftime("%Y-%m-%d")).isin(chart_dates)
                df.loc[is_shown, "Status"] = "Shown on Map"

                # map statuses to distinct colors (no forecast in historical years)
                domain = ["Shown on Map", "Valid", "Filtered (Low Area Coverage)", "Filtered (High Cloud Cover)", "Predicted Overpass"]
                range_ = ["#2ca02c", "#1f77b4", "#d3d3d3", "#a9a9a9", "#ff7f0e"] # Green, blue, light grey, dark grey, orange
                if not (df["Status"] == "Predicted Overpass").any():
                    domain, range_ = domain[:-1], range_[:-1]

                # build the interactive chart
                chart = alt.Chart(df).mark_tick(
                    thickness=5,
                    size=40,
                    opacity=0.9
                ).encode(
                    x=alt.X(
                        'Date:T',
                        title=None,
                        scale=alt.Scale(range=[20, {"expr": "width - 20"}]),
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
                            titleFontSize=20,
                            titleFontWeight=600,
                            orient="bottom",
                            labelLimit=0,
                            fillColor="rgba(128, 128, 128, 0.07)",
                            cornerRadius=10,
                            padding=12
                        )
                    ),
                    tooltip=['Date:T', 'Status:N', 'Cloud Cover (%):N']
                ).properties(height=140)

                st.altair_chart(chart, width="stretch")

            show_timeline_chart(timeline_data, config)

            # overpasses of the time machine year (explains why a date is missing)
            if hist_timeline:
                st.subheader(f"Overpasses in {compare_year}: {compare_config['name']}")
                show_timeline_chart(hist_timeline, compare_config)

            # --- TEMPERATURE SCALE ---
            
            # display value scale when the data source defines a legend
            legend = config.get("legend")
            if legend and config.get("colormap"):

                st.subheader(legend["title"])

                legend_label = legend["label"]
                cmap_name = config["colormap"]

                # convert stretch values (DN) to physical units
                celsius_min = auto_min * legend["scale"] + legend["offset"]
                celsius_max = auto_max * legend["scale"] + legend["offset"]
                
                # mathematically extract the colors from the Matplotlib colormap
                cmap = plt.get_cmap(cmap_name)
                hex_colors = [mcolors.to_hex(cmap(i / 10)) for i in range(11)]
                css_gradient = f"linear-gradient(to right, {', '.join(hex_colors)})"
                
                # calculate readable ticks (1, 2, 5 or 10 degree steps) depending on the range
                ticks_html = ""
                if celsius_max > celsius_min:
                    tick_values = MaxNLocator(nbins=8, steps=[1, 2, 5, 10]).tick_values(celsius_min, celsius_max)
                    for val in tick_values:
                        if not celsius_min <= val <= celsius_max:
                            continue
                        pct = ((val - celsius_min) / (celsius_max - celsius_min)) * 100
                        # Notice we removed the \n from the end of this line!
                        ticks_html += f'<span style="position: absolute; left: {pct}%; transform: translateX(-50%);">{val:g}</span>'
                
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

        elif timeline_data and all(row["Status"] in ("Filtered (Low Area Coverage)", "Predicted Overpass") for row in timeline_data):
            st.warning("Images were found in the last 6 months, but none of them covers at least 80% of the city area!")

        else:
            st.warning("No clear images found in the last 6 months!")
else:
    st.warning("No city selected!")