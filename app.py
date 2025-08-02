
from flask import Flask, request, render_template_string
import networkx as nx
import requests, math, folium
import numpy as np

app = Flask(__name__)

# Load the enriched London road graph
G = nx.read_graphml('london_bike_enriched.graphml')
is_multigraph = G.is_multigraph()

# Ensure edge attributes are valid floats
for u, v, k, data in G.edges(keys=True, data=True):
    try:
        data['length'] = float(data.get('length', 0.0))
    except:
        data['length'] = 0.0
    try:
        data['risk'] = float(data.get('risk', 0.0))
    except:
        data['risk'] = 0.0
    try:
        data['accident_count'] = float(data.get('accident_count', 0.0))
    except:
        data['accident_count'] = 0.0


def balanced_weight(u, v, data):
    dist = float(data.get('length', 0))
    risk = float(data.get('risk', 0))
    acc = float(data.get('accident_count', 0))
    return 0.4 * (dist / 1000.0) + 0.3 * risk + 0.3 * (acc / 100.0)



def print_route_stats(G, path, label):
    total_dist = 0
    total_risk = 0
    total_acc = 0
    for u, v in zip(path[:-1], path[1:]):
        edge_data = G.get_edge_data(u, v)
        if edge_data:
            data = list(edge_data.values())[0]
            total_dist += data.get('length', 0)
            total_risk += data.get('risk', 0)
            total_acc += data.get('accident_count', 0)
    print(f"--- {label} Route ---")
    print(f"Total Distance (m): {total_dist:.2f}")
    print(f"Total Risk Score: {total_risk:.2f}")
    print(f"Total Accident Count: {total_acc:.2f}")


bikepoints_data = None
def get_bikepoints():
    global bikepoints_data
    if bikepoints_data is None:
        try:
            resp = requests.get("https://api.tfl.gov.uk/BikePoint")
            bikepoints_data = resp.json() if resp.status_code == 200 else []
        except:
            bikepoints_data = []
    return bikepoints_data

def parse_location(loc_str):
    loc_str = loc_str.strip()
    try:
        parts = [p.strip() for p in loc_str.replace(',', ' ').split()]
        if len(parts) == 2:
            lat = float(parts[0]); lon = float(parts[1])
            return lat, lon
    except:
        pass
    try:
        url = "https://nominatim.openstreetmap.org/search"
        params = {"q": loc_str, "format": "json", "limit": 1}
        headers = {"User-Agent": "LondonRoutePlanner/1.0"}
        res = requests.get(url, params=params, headers=headers, timeout=5)
        if res.status_code == 200:
            data = res.json()
            if data:
                return float(data[0]['lat']), float(data[0]['lon'])
    except:
        pass
    return None, None

def haversine(lat1, lon1, lat2, lon2):
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(d_lambda/2)**2
    c = 2 * math.asin(math.sqrt(a))
    return R * c

@app.route('/', methods=['GET', 'POST'])
def index():
    error = None
    start_input = request.form.get('start', '').strip() if request.method == 'POST' else ''
    end_input = request.form.get('end', '').strip() if request.method == 'POST' else ''
    start_lat = start_lon = end_lat = end_lon = None
    route_info = []
    nearest_start_station = nearest_end_station = ("", None)
    near_start_markers = []
    near_end_markers = []

    if start_input and end_input:
        start_lat, start_lon = parse_location(start_input)
        end_lat, end_lon = parse_location(end_input)
        if start_lat is None or end_lat is None:
            error = "Location not found. Please enter valid coordinates or address."
        else:
            nearest_start_node = nearest_end_node = None
            min_start_dist = min_end_dist = float('inf')
            for node, data in G.nodes(data=True):
                try:
                    node_lat = float(data.get('y') or data.get('lat'))
                    node_lon = float(data.get('x') or data.get('lon'))
                    d_start = haversine(start_lat, start_lon, node_lat, node_lon)
                    d_end = haversine(end_lat, end_lon, node_lat, node_lon)
                    if d_start < min_start_dist:
                        min_start_dist = d_start
                        nearest_start_node = node
                    if d_end < min_end_dist:
                        min_end_dist = d_end
                        nearest_end_node = node
                except:
                    continue
            if nearest_start_node is None or nearest_end_node is None:
                error = "Could not find nearby roads for the given points."
            else:
                try:
                    path_shortest = nx.shortest_path(G, nearest_start_node, nearest_end_node, weight='length')
                    path_safest = nx.shortest_path(G, nearest_start_node, nearest_end_node, weight='risk')
                    path_balanced = nx.shortest_path(G, nearest_start_node, nearest_end_node, weight=balanced_weight)
                    def score_route(G, path):
                        total_length = 0
                        total_risk = 0
                        total_accidents = 0
                        for u, v in zip(path[:-1], path[1:]):
                            edge_data = G.get_edge_data(u, v)
                            if edge_data:
                                data = list(edge_data.values())[0]  # 取第一条边的数据
                                total_length += float(data.get('length', 0))
                                total_risk += float(data.get('risk', 0))
                                total_accidents += float(data.get('accident_count', 0))
                        distance_score = total_length / 1000.0
                        normalized_score = 100 - (0.4 * total_risk + 0.3 * total_accidents + 0.3 * distance_score)
                        return normalized_score

                    scored_routes = [
                                ("Shortest", path_shortest, score_route(G, path_shortest)),
                                ("Safest", path_safest, score_route(G, path_safest)),
                                ("Balanced", path_balanced, score_route(G, path_balanced))
                    ]
                    
                    routes = [("Shortest", path_shortest, "blue"),
                              ("Safest", path_safest, "green"),
                              ("Balanced", path_balanced, "orange"),
                              ]
                except nx.NetworkXNoPath:
                    error = "No route found between selected points."
                else:
                    for (name, path, color) in routes:
                        total_distance = total_risk = total_acc = 0.0
                        coords = []
                        for i in range(len(path) - 1):
                            u, v = path[i], path[i+1]
                            if is_multigraph:
                                edges = G.get_edge_data(u, v)
                                if not edges: continue
                                if name == "Shortest":
                                    data = min(edges.values(), key=lambda d: float(d.get('length', 0)))
                                elif name == "Safest":
                                    data = min(edges.values(), key=lambda d: float(d.get('risk', 0)))
                                elif name == "Balanced":
                                    data = min(edges.values(), key=lambda d: balanced_weight(u, v, d))
                            else:
                                data = G.get_edge_data(u, v)
                            if not data: continue
                            total_distance += float(data.get('length', 0))
                            total_risk += float(data.get('risk', 0))
                            total_acc += float(data.get('accident_count', 0))
                            node_u = G.nodes[u]
                            coords.append((float(node_u.get('y') or node_u.get('lat')), float(node_u.get('x') or node_u.get('lon'))))
                        node_v = G.nodes[path[-1]]
                        coords.append((float(node_v.get('y') or node_v.get('lat')), float(node_v.get('x') or node_v.get('lon'))))
                        route_info.append({
                            "name": name, "color": color,
                            "distance_km": total_distance / 1000.0,
                            "risk": total_risk,
                            "accidents": int(total_acc),
                            "turns": len(path) - 1,
                            "coords": coords
                        })
                    if route_info:
                        max_risk = max(r["risk"] for r in route_info)
                        min_risk = min(r["risk"] for r in route_info)
                        max_acc = max(r["accidents"] for r in route_info)
                        min_acc = min(r["accidents"] for r in route_info)
                        max_dist = max(r["distance_km"] for r in route_info)
                        min_dist = min(r["distance_km"] for r in route_info)
                        for r in route_info:
                            risk_score = 1 if max_risk == min_risk else 1 - (r["risk"] - min_risk) / (max_risk - min_risk)
                            acc_score = 1 if max_acc == min_acc else 1 - (r["accidents"] - min_acc) / (max_acc - min_acc)
                            dist_score = 1 if max_dist == min_dist else 1 - (r["distance_km"] - min_dist) / (max_dist - min_dist)
                            composite = (risk_score * 0.4 + acc_score * 0.3 + dist_score * 0.3) * 100
                            r["score"] = round(composite, 1)

                    recommended_route = max(route_info[:3], key=lambda r: r['score'])  # Shortest, Safest, Balanced
                    route_info.append({
                    "name": "Recommended",
                    "color": "purple",
                    "distance_km": recommended_route["distance_km"],
                    "risk": recommended_route["risk"],
                    "accidents": recommended_route["accidents"],
                    "turns": recommended_route["turns"],
                    "coords": recommended_route["coords"],
                    "score": recommended_route["score"]
                    })
                    stations = get_bikepoints()
                    ns_dist = ne_dist = float('inf')
                    ns_name = ne_name = ""
                    for s in stations:
                        try:
                            slat = float(s.get('lat', 0)); slon = float(s.get('lon', 0))
                            d_start = haversine(start_lat, start_lon, slat, slon)
                            d_end = haversine(end_lat, end_lon, slat, slon)
                            if d_start < ns_dist: ns_dist, ns_name = d_start, s.get('commonName', '')
                            if d_end < ne_dist: ne_dist, ne_name = d_end, s.get('commonName', '')
                            if d_start <= 1000:
                                near_start_markers.append((slat, slon, s.get('commonName', '')))
                            if d_end <= 1000:
                                near_end_markers.append((slat, slon, s.get('commonName', '')))
                        except:
                            continue
                    nearest_start_station = (ns_name, ns_dist)
                    nearest_end_station = (ne_name, ne_dist)

    if start_lat and end_lat:
        center_lat = (start_lat + end_lat) / 2.0
        center_lon = (start_lon + end_lon) / 2.0
    else:
        center_lat = 51.5074
        center_lon = -0.1278
    folium_map = folium.Map(location=[center_lat, center_lon], zoom_start=13)
    folium_map._id = "routeMap"

    if route_info:
        for r in route_info:
            folium.PolyLine(r["coords"], color=r["color"], weight=5, opacity=0.8, tooltip=r["name"]).add_to(folium_map)
        folium.Marker([start_lat, start_lon], tooltip="Start", icon=folium.Icon(color='red')).add_to(folium_map)
        folium.Marker([end_lat, end_lon], tooltip="End", icon=folium.Icon(color='green')).add_to(folium_map)
        for lat, lon, name in near_start_markers:
            folium.CircleMarker([lat, lon], radius=5, color='blue', fill=True, fill_color='blue', popup=name).add_to(folium_map)
        for lat, lon, name in near_end_markers:
            folium.CircleMarker([lat, lon], radius=5, color='purple', fill=True, fill_color='purple', popup=name).add_to(folium_map)

    map_html = folium_map._repr_html_()
    table_html = ""
    if route_info:
        table_html += "<table><tr><th>Route</th><th>Distance (km)</th><th>Risk</th><th>Accidents</th><th>Turns</th><th>Score</th></tr>"
        for r in route_info:
            table_html += f"<tr><td>{r['name']}</td><td>{r['distance_km']:.2f}</td><td>{r['risk']:.1f}</td><td>{r['accidents']}</td><td>{r['turns']}</td><td>{r['score']}</td></tr>"
        def fmt_dist(d): return f"{d/1000:.2f} km" if d >= 1000 else f"{int(d)} m"
        table_html += f"<tr><td>Nearest to Start</td><td colspan='5'>{nearest_start_station[0]} ({fmt_dist(nearest_start_station[1])})</td></tr>"
        table_html += f"<tr><td>Nearest to End</td><td colspan='5'>{nearest_end_station[0]} ({fmt_dist(nearest_end_station[1])})</td></tr>"
        table_html += "</table>"

    return render_template_string("""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>London Cycling Route Planner</title>
  <style>
    body { font-family: Arial; margin: 20px; }
    .error { color: red; margin: 10px 0; }
    #map_routeMap { width: 100%; height: 500px; margin-bottom: 15px; }
    table { border-collapse: collapse; width: 100%; max-width: 800px; margin-top: 10px; }
    th, td { border: 1px solid #ccc; padding: 6px; text-align: center; }
    th { background: #eee; }
    td[colspan="5"] { text-align: left; }
  </style>
</head>
<body>
  <h2>London Cycling Route Planner</h2>
  <form method="POST">
    Start: <input type="text" name="start" id="start" placeholder="lat,lon or address" value="{{ start_val }}" />
    End: <input type="text" name="end" id="end" placeholder="lat,lon or address" value="{{ end_val }}" />
    <input type="submit" value="Plan Routes" />
  </form>
  {% if error_msg %}<div class="error">{{ error_msg }}</div>{% endif %}
  {{ folium_map|safe }}
  {% if table_html %}<h3>Route Comparison</h3>{{ table_html|safe }}{% endif %}
  <script>
    var startInput = document.getElementById('start');
    var endInput = document.getElementById('end');
    function onMapClick(e) {
      var lat = e.latlng.lat.toFixed(6);
      var lon = e.latlng.lng.toFixed(6);
      if (!startInput.value) {
        startInput.value = lat + "," + lon;
        L.marker([lat, lon]).addTo(map_routeMap).bindPopup("Start").openPopup();
      } else if (!endInput.value) {
        endInput.value = lat + "," + lon;
        L.marker([lat, lon]).addTo(map_routeMap).bindPopup("End").openPopup();
      } else {
        alert("Start and end already set.");
      }
    }
    if (typeof map_routeMap !== 'undefined') {
      map_routeMap.on('click', onMapClick);
    }
  </script>
</body>
</html>
""", start_val=start_input, end_val=end_input, folium_map=map_html, table_html=table_html, error_msg=error)

if __name__ == "__main__":
    app.run(debug=True)
