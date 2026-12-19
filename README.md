# :artificial_satellite: About Satellite City Viewer
Satellite City Viewer is a Streamlit application that displays recent satellite imagery for a city of choice. Currently, RGB images from Sentinel-2, Synthetic Aperture Radar (SAR) images from Sentinel-1, and Thermal Infrared images from Landsat 8 and 9 are available.
 
**Try the Web-App:**  [![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://satellite-city-viewer.streamlit.app)

## How does the filtering work?
The purpose of this app is to only show satellite images that cover a given city sufficiently. Therefore, only tiles that cover at least 80% of the city area are included. 
Additionally, only images where the overall cloud cover is less than 60% and the local cloud cover within a bounding box around the city is less than 20% are used. This filter is only applied to the RGB and thermal infrared data, as SAR passes through clouds. In the thermal infrared images, the remaining clouds and cloud shadows are replaced by the true color image of the same Landsat scene, so they can't be mistaken for cold ground.

## Where does the data come from?
All displayed data is acquired from SpatioTemporal Asset Catalogs (STAC). The images from Sentinel-2 are acquired from the [Earthsearch Catalog](https://element84.com/earth-search/) by Element84, and the terrain-corrected Sentinel-1 data (RTC) and the data from Landsat 8-9 are streamed using the API of the [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com).

## How is the app built?
The base for this application is formed by the open-source framework [Streamlit](https://streamlit.io), which makes building web apps from Python scripts possible. Within this Streamlit page, the geospatial visualisation is managed by the Python package [leafmap](https://leafmap.org) more specifically, by the folium backend integrated in leafmap. 
The city suggestions while typing come from the [Photon API](https://photon.komoot.io) by Komoot (shown with the [streamlit-searchbox](https://github.com/m-wrzr/streamlit-searchbox) component), and the retrieval of administrative borders is carried out by the [Nominatim API](https://nominatim.org) of OpenStreetMap.

## How to contribute?
Everybody is welcome to file issues, suggest changes or develop completely new features. I'm open for collaboration! :smile:

## :books: References

This application is built using open-source tools and public datasets. My thanks go to the following providers:

* **[OpenStreetMap (OSM):](https://www.openstreetmap.org/copyright)** All city boundaries and search functionalities are powered by OpenStreetMap. The data is licensed under the ODbL (Open Database License).
* **[Photon by Komoot:](https://photon.komoot.io)** The search-as-you-type city suggestions are provided by the open-source Photon geocoder, based on OpenStreetMap data.
* **[leafmap:](https://leafmap.org)** The interactive web mapping capabilities and tile layer integrations are powered by the leafmap Python library developed by Qiusheng Wu.
* **[ESA (European Space Agency):](https://www.esa.int)** The Sentinel-1 SAR (Synthetic Aperture Radar) and Sentinel-2 MSI (MultiSpectral Instrument) satellite datasets are provided by the European Space Agency through the European Union's Copernicus Programme.
* **[USGS (United States Geological Survey):](https://www.usgs.gov)** The Thermal Infrared Sensor (TIRS) data from Landsat 8 and Landsat 9 is provided courtesy of the U.S. Geological Survey and NASA (National Aeronautics and Space Administration).

*Disclaimer: This application is provided "as-is" for educational and visualisation purposes.*