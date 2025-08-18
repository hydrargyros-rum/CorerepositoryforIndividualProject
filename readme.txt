1.FILES DESCRIPTION
Some of the files are to large to upload, so I made a 7z compress of them, please unzip them

app.py	Backend logic for the web interface, routing functions, API integration
preprocess_graph.py	Creates the weighted graph by integrating OSM, accident data, and risk scores
verify_graph_values.py	Debugging script for checking correctness of graph attributes
collision-location-data.csv	Accident data used for risk modelling (no GPS, only LSOA)
lsoa.geojson	GeoJSON file containing polygon boundaries for all London LSOAs
london_bike_enriched.graphml	The final enriched graph used during routing queries

2.SETUP INSTRUCTIONS
To run the project locally:
•	Install requirements:
pip install -r requirements.txt
•	Preprocess the road network and accident data:
python preprocess_graph.py
•	Launch the web server:
python app.py

Basically you can directly use python app.py to launch the web server
becasuse london_bike_enriched.graphml is already generated

