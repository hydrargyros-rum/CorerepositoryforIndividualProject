import os
import osmnx as ox
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point

GRAPH_FILE = "london_bike.graphml"
ENRICHED_GRAPH_FILE = "london_bike_enriched.graphml"
LSOA_FILE = "lsoa.geojson"
ACCIDENT_FILE = "collision-location-data.csv"

# -------------------- Load base graph --------------------
if os.path.exists(GRAPH_FILE):
    print(" Loading graph file:", GRAPH_FILE)
    G = ox.load_graphml(GRAPH_FILE)
else:
    print(" Generating graph file...")
    G = ox.graph_from_place("London, UK", network_type="bike", simplify=True, retain_all=True)
    ox.save_graphml(G, GRAPH_FILE)

G = ox.add_edge_bearings(G)

# -------------------- Load LSOA polygons --------------------
print(" Reading LSOA polygons...")
gdf_lsoa = gpd.read_file(LSOA_FILE)
lsoa_code_col = "LSOA11CD" if "LSOA11CD" in gdf_lsoa.columns else gdf_lsoa.columns[0]
gdf_lsoa = gdf_lsoa[[lsoa_code_col, "geometry"]].rename(columns={lsoa_code_col: "lsoa"})
gdf_lsoa = gdf_lsoa.set_geometry("geometry").to_crs(epsg=4326)
spatial_index = gdf_lsoa.sindex

# -------------------- Load accident data --------------------
print(" Reading accident data...")
df_acc = pd.read_csv(ACCIDENT_FILE)
lsoa_acc_col = [col for col in df_acc.columns if "LSOA" in col.upper()][0]
accident_counts = df_acc[lsoa_acc_col].value_counts().to_dict()

# -------------------- Annotate graph edges --------------------
print(" Processing each edge...")
count = 0
for u, v, k, data in G.edges(keys=True, data=True):
    # Calculate midpoint coordinates
    if "geometry" in data:
        geom = data["geometry"]
        try:
            midpoint = geom.interpolate(0.5, normalized=True)
        except:
            midpoint = Point((G.nodes[u]["x"] + G.nodes[v]["x"]) / 2, (G.nodes[u]["y"] + G.nodes[v]["y"]) / 2)
    else:
        midpoint = Point((G.nodes[u]["x"] + G.nodes[v]["x"]) / 2, (G.nodes[u]["y"] + G.nodes[v]["y"]) / 2)

    # Match LSOA
    matches = list(spatial_index.intersection(midpoint.bounds))
    match = gdf_lsoa.iloc[matches][gdf_lsoa.iloc[matches].contains(midpoint)]
    lsoa = match.iloc[0].lsoa if not match.empty else None
    data["LSOA"] = lsoa

    # Get accident count
    acc_count = accident_counts.get(lsoa, 0)
    data["accident_count"] = int(acc_count)

    # Assign risk level based on road type
    highway = data.get("highway", "")
    if isinstance(highway, (list, tuple)):
        road_type = str(highway[0]).lower()
    else:
        road_type = str(highway).lower()

    if road_type in {"cycleway", "footway", "path"}:
        risk = 0.5
    elif road_type in {"residential", "service", "living_street"}:
        risk = 1.0
    elif road_type in {"primary", "secondary", "tertiary", "trunk", "motorway"}:
        risk = 3.0
    else:
        risk = 2.0

    data["risk"] = float(risk)

    # Compute weighted cost
    length = data.get("length", 1.0)
    ALPHA, BETA, GAMMA = 1.0, 100.0, 5.0
    weight = ALPHA * length + BETA * risk + GAMMA * acc_count
    data["weight"] = float(weight)

    count += 1
    if count % 5000 == 0:
        print(f"  - Processed {count} edges...")

# -------------------- Save enriched graph --------------------
print("Saving enriched graph to:", ENRICHED_GRAPH_FILE)
ox.save_graphml(G, ENRICHED_GRAPH_FILE)
print("Processing complete.")

