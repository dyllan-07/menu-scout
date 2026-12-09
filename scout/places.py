"""Finding an area and its restaurants: a place-name search (OpenStreetMap's Nominatim) gives the area's box, and
Overture Maps (open data, no key) gives every place in that box. Both are free. Downloaded once per area."""
import hashlib
import math
import os
import re
import threading
import time
from pathlib import Path

import requests

from .web import own_site

OVERTURE_RELEASE = os.environ.get("OVERTURE_RELEASE", "2026-10-21.0")  # releases: docs.overturemaps.org/release
NOMINATIM = "https://nominatim.openstreetmap.org/search"
UA = "MenuScout/0.1 (restaurant menu research tool)"
_geo_lock = threading.Lock()
_geo_last = [0.0]

RESTAURANT_TYPES = {"restaurant", "diner", "bistro", "steakhouse", "steak_house", "gastropub", "bar_and_grill",
                    "noodle_shop", "sushi_bar", "tapas_bar", "brewpub", "pizza_restaurant", "burger_restaurant"}
CAFE_TYPES = {"cafe", "coffee_shop", "bakery", "brunch_restaurant", "breakfast_and_brunch_restaurant", "tea_room", "juice_bar"}
BAR_TYPES = {"pub", "bar", "wine_bar", "cocktail_bar", "beer_bar", "sports_bar"}
VEG_TYPES = {"vegan_restaurant", "vegetarian_restaurant"}
MAX_AREA_KM2 = 2500  # a bigger box takes a long time to download; ask for a smaller area (a borough, a district)
CHAIN_MIN = 3        # the same cleaned name 3+ times in the area
CHAIN_NOISE = re.compile(r"\b(ltd|limited|llc|inc|plc|restaurants?|the|and|bar|grill|kitchen|cafe)\b")


def _nominatim(path: str, params: dict):
    with _geo_lock:  # Nominatim's policy: at most one request a second, with a named user agent
        wait = 1.1 - (time.time() - _geo_last[0])
        if wait > 0:
            time.sleep(wait)
        _geo_last[0] = time.time()
        r = requests.get(NOMINATIM.replace("/search", path), params={"format": "jsonv2", "addressdetails": 1, "polygon_geojson": 1,
                                                                      "polygon_threshold": 0.0005, **params},
                         headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    return r.json()


def _area(p: dict) -> dict:
    s, n, w, e = (float(x) for x in p["boundingbox"])
    return {"name": p.get("name") or p["display_name"].split(",")[0], "display_name": p["display_name"],
            "country_code": (p.get("address") or {}).get("country_code", ""), "bbox": [w, s, e, n],
            "lat": float(p["lat"]), "lon": float(p["lon"]), "km2": round(box_km2([w, s, e, n])),
            "shape": p.get("geojson") if (p.get("geojson") or {}).get("type") in ("Polygon", "MultiPolygon") else None}


def search(q: str) -> list[dict]:
    """Up to 6 matching areas: {name, display_name, country_code, bbox [w,s,e,n], lat, lon, km2}."""
    out = []
    for p in _nominatim("/search", {"q": q, "limit": 6}):
        if p.get("class") not in ("boundary", "place") and p.get("type") not in ("administrative", "city", "town", "suburb", "village", "borough", "neighbourhood", "quarter"):
            continue
        out.append(_area(p))
    return out


def near(lat: float, lon: float) -> list[dict]:
    """The areas around a point, smallest first (neighbourhood → district → city), for "use my location" (Dec 8).
    Nominatim's reverse lookup at a few zoom levels; only areas with an outline, and nothing bigger than a city."""
    out, seen = [], set()
    for zoom in (14, 12, 10):
        try:
            p = _nominatim("/reverse", {"lat": lat, "lon": lon, "zoom": zoom})
        except requests.RequestException:
            continue
        if not p or "error" in p or p.get("osm_id") in seen or (p.get("geojson") or {}).get("type") not in ("Polygon", "MultiPolygon"):
            continue
        seen.add(p.get("osm_id"))
        out.append(_area(p))
    return sorted(out, key=lambda a: a["km2"])


def box_km2(b) -> float:
    w, s, e, n = b
    return abs(e - w) * 111.32 * math.cos(math.radians((s + n) / 2)) * abs(n - s) * 110.57


def metres(lat1, lon1, lat2, lon2) -> float:
    return 6371000 * math.hypot(math.radians(lat2 - lat1), math.radians(lon2 - lon1) * math.cos(math.radians(lat1)))


def place_id(overture_id: str) -> str:
    return hashlib.sha1(overture_id.encode()).hexdigest()[:16]


def chain_key(name: str) -> str:
    return " ".join(CHAIN_NOISE.sub(" ", re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())).split())


def download(area_key: str, bbox, data_dir: Path, progress=None) -> list[dict]:
    """Every Overture place in the box (cached as parquet), as dicts."""
    import duckdb
    path = data_dir / "overture" / f"{area_key}-{OVERTURE_RELEASE}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    if not path.exists():
        if progress:
            progress("Downloading map data for this area (one-off, usually 1–5 minutes)…")
        con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
        w, s, e, n = bbox
        tmp = path.with_suffix(".tmp")
        con.execute(f"""COPY (
            SELECT id, names.primary AS name, taxonomy.primary AS type, websites, phones, operating_status,
                   addresses[1].freeform AS address, addresses[1].locality AS locality, addresses[1].postcode AS postcode,
                   (bbox.xmin + bbox.xmax) / 2 AS lon, (bbox.ymin + bbox.ymax) / 2 AS lat
            FROM read_parquet('s3://overturemaps-us-west-2/release/{OVERTURE_RELEASE}/theme=places/type=place/*', hive_partitioning=1)
            WHERE bbox.xmin BETWEEN {w} AND {e} AND bbox.ymin BETWEEN {s} AND {n}
        ) TO '{tmp}' (FORMAT parquet)""")
        tmp.rename(path)
    cur = con.execute(f"SELECT * FROM '{path}'")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def kind_of(t: str | None) -> str | None:
    if not t:
        return None
    if t in VEG_TYPES:
        return "restaurant"
    if t in RESTAURANT_TYPES or t.endswith("_restaurant"):
        return "restaurant"
    if t in CAFE_TYPES:
        return "cafe"
    if t in BAR_TYPES:
        return "bar"
    return None


def to_rows(places: list[dict]) -> list[dict]:
    """Food places only, closed ones dropped, with chain counts and vegan-place flags computed here."""
    keep = [p for p in places if p["name"] and kind_of(p["type"])
            and p["operating_status"] not in ("permanently_closed", "temporarily_closed") and p["lat"] is not None]
    counts = {}
    for p in keep:
        k = chain_key(p["name"])
        counts[k] = counts.get(k, 0) + 1
    rows = []
    for p in keep:
        website = own_site(p["websites"])
        rows.append({"id": place_id(p["id"]), "overture_id": p["id"], "name": p["name"], "category": p["type"],
                     "kind": kind_of(p["type"]), "website": website, "address": p["address"], "locality": p["locality"],
                     "lat": p["lat"], "lon": p["lon"], "phone": (p["phones"] or [None])[0],
                     "same_name_count": counts.get(chain_key(p["name"]), 1),
                     "veg_place": p["type"] in VEG_TYPES or bool(re.search(r"\bvegan\b|plant[- ]based", p["name"], re.I))})
    return rows


def nearby_veg(rows: list[dict], radius_m: int = 800) -> dict[str, int]:
    """For each place, how many vegan / vegetarian places are within radius_m (counted in code, on a grid)."""
    cell = 0.01
    grid = {}
    veg = [r for r in rows if r["veg_place"]]
    for v in veg:
        grid.setdefault((int(v["lat"] // cell), int(v["lon"] // cell)), []).append(v)
    out = {}
    for r in rows:
        i, j = int(r["lat"] // cell), int(r["lon"] // cell)
        out[r["id"]] = sum(1 for di in (-1, 0, 1) for dj in (-2, -1, 0, 1, 2) for v in grid.get((i + di, j + dj), [])
                           if v["id"] != r["id"] and metres(r["lat"], r["lon"], v["lat"], v["lon"]) <= radius_m)
    return out


def _in_ring(lon, lat, ring) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def in_shape(lon, lat, shape) -> bool:
    """Point in the area's outline (GeoJSON Polygon / MultiPolygon, holes respected). No outline = everything in the box."""
    if not shape:
        return True
    polys = [shape["coordinates"]] if shape["type"] == "Polygon" else shape["coordinates"]
    for poly in polys:
        if poly and _in_ring(lon, lat, [tuple(c[:2]) for c in poly[0]]) and not any(_in_ring(lon, lat, [tuple(c[:2]) for c in h]) for h in poly[1:]):
            return True
    return False
