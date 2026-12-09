"""Background work: downloading an area's places, and scanning restaurants (website → menu → contacts → menu read).
Jobs run in threads inside the app; progress is polled by the page. A scan stops at its spend cap, checked in code
before each restaurant starts."""
import json
import random
import re
import threading
import time
import traceback
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import analyze, contact, places, store, web

JOBS: dict[str, dict] = {}
DEFAULT_TARGETS = {"starter": 2, "main": 2, "dessert": 1}
MIN_DISHES = 5  # fewer dishes than this on the menu pages is almost always a misread page, not a menu (Dec 8, owner)
EST_COST = 0.01  # USD per restaurant before any real costs are known (Haiku); replaced by the running average


def new_job(kind, area_id, total=0):
    jid = uuid.uuid4().hex[:10]
    JOBS[jid] = {"id": jid, "kind": kind, "area_id": area_id, "state": "running", "total": total, "done": 0, "menus": 0,
                 "no_menu": 0, "failed": 0, "spent": 0.0, "message": "", "started": time.time(), "stop": False, "log": []}
    return JOBS[jid]


def area_key(a):
    return re.sub(r"[^a-z0-9]+", "-", f"{a['name']}-{a['country_code']}-{a['bbox'][0]:.3f}-{a['bbox'][1]:.3f}".lower()).strip("-")


def add_area(a: dict) -> dict:
    key = area_key(a)
    existing = store.query("SELECT * FROM areas WHERE key=?", (key,))
    if existing:
        return {"area_id": existing[0]["id"], "job": None}
    aid = store.write("INSERT INTO areas (key, name, display_name, country_code, bbox, lat, lon, created_at, places_status, shape) "
                      "VALUES (?,?,?,?,?,?,?,?, 'loading', ?)",
                      (key, a["name"], a["display_name"], a["country_code"], json.dumps(a["bbox"]), a["lat"], a["lon"], store.now(),
                       json.dumps(a.get("shape")) if a.get("shape") else None))
    job = new_job("places", aid)
    threading.Thread(target=_load_places, args=(job, aid, key, a), daemon=True).start()
    return {"area_id": aid, "job": job["id"]}


def _load_places(job, aid, key, a):
    try:
        raw = places.download(key, a["bbox"], store.DATA, progress=lambda m: job.update(message=m))
        job["message"] = "Finding restaurants…"
        allrows = places.to_rows(raw)
        near = places.nearby_veg(allrows)  # vegan places just over the border still count as nearby
        rows = [r for r in allrows if places.in_shape(r["lon"], r["lat"], a.get("shape"))]  # inside the area's outline
        store.write_many("INSERT OR REPLACE INTO places (id, area_id, overture_id, name, category, kind, website, address, locality,"
                         " lat, lon, phone, same_name_count, veg_place, veg_nearby) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         [(r["id"], aid, r["overture_id"], r["name"], r["category"], r["kind"], r["website"], r["address"],
                           r["locality"], r["lat"], r["lon"], r["phone"], r["same_name_count"], int(r["veg_place"]), near[r["id"]])
                          for r in rows])
        store.write("UPDATE areas SET n_places=?, places_status='ready' WHERE id=?", (len(rows), aid))
        job.update(state="done", total=len(rows), done=len(rows), message=f"{len(rows):,} food places found")
    except Exception as e:
        store.write("UPDATE areas SET places_status='error', error=? WHERE id=?", (str(e)[:500], aid))
        job.update(state="error", message=f"Couldn't load map data: {e}"[:300])


def start_scan(area_id: int, n: int, cost_cap: float, kinds: list[str], skip_chains: bool, only_ids=None) -> dict:
    """Read menus until n of them are usable (Dec 8, owner: a restaurant with no menu online, or a 'menu' of fewer than
    MIN_DISHES dishes, doesn't count towards n). Restaurants are tried in a fixed random order until n usable menus are
    in, the area runs out, the spend cap is reached, or the user stops. The user can pause and resume."""
    s = store.settings()
    if not s.get("api_key"):
        raise ValueError("Add your Anthropic API key first.")
    area = store.query("SELECT * FROM areas WHERE id=?", (area_id,))[0]
    cands = store.query("""SELECT p.* FROM places p LEFT JOIN scans s ON s.place_id = p.id AND s.area_id = p.area_id
                           WHERE p.area_id=? AND p.website IS NOT NULL AND s.place_id IS NULL""", (area_id,))
    if only_ids:
        cands = [c for c in cands if c["id"] in set(only_ids)]
    else:
        cands = [c for c in cands if c["kind"] in kinds and not (skip_chains and c["same_name_count"] >= places.CHAIN_MIN)]
        random.Random(area_id).shuffle(cands)  # a fair sample of the area, same order on every run
    target = min(n, len(cands))
    job = new_job("scan", area_id, total=target)
    job.update(cost_cap=cost_cap, tried=0, paused=False, available=len(cands))
    model = analyze.Model(s["api_key"], s.get("model") or analyze.DEFAULT_MODEL)
    threading.Thread(target=_scan, args=(job, area, cands, model, cost_cap, target), daemon=True).start()
    return job


def _scan(job, area, cands, model, cost_cap, target):
    """job['done'] = usable menus so far (what the progress bar shows); job['tried'] = restaurants attempted."""
    targets = store.settings().get("targets") or DEFAULT_TARGETS
    lock = threading.Lock()
    area_label = area["display_name"].split(",")[0] + (", " + area["country_code"].upper() if area["country_code"] else "")
    in_flight = [0]
    queue = iter(cands)

    def may_start():
        with lock:
            if job["stop"] or job["menus"] + in_flight[0] >= target:
                return False
            avg = max(EST_COST / 2, model.spent / max(1, job["tried"])) if job["tried"] else EST_COST
            if model.spent + avg * (in_flight[0] + 1) > cost_cap:  # count the restaurants already being read
                job["stop"] = True
                job["message"] = f"Stopped at the spend cap (${cost_cap:.2f})."
                return False
            in_flight[0] += 1
            return True

    def one(p):
        try:
            scan_one(p, area, area_label, model, targets)
            st = store.query("SELECT status FROM scans WHERE place_id=? AND area_id=?", (p["id"], area["id"]))
            with lock:
                job["menus" if st and st[0]["status"] == "done" else "no_menu"] += 1
        except Exception as e:
            with lock:
                job["failed"] += 1
                job["log"].append(f"{p['name']}: {e}"[:200])
            store.write("INSERT OR REPLACE INTO scans (place_id, area_id, status, error, scanned_at) VALUES (?,?,?,?,?)",
                        (p["id"], area["id"], "failed", str(e)[:300], store.now()))
        finally:
            with lock:
                in_flight[0] -= 1
                job["tried"] += 1
                job["done"] = job["menus"]
            job["spent"] = round(model.spent, 4)

    running, ran_out = set(), False
    with ThreadPoolExecutor(6) as ex:
        while True:
            while not job["paused"] and not ran_out and len(running) < 6 and may_start():
                p = next(queue, None)
                if p is None:
                    with lock:
                        in_flight[0] -= 1
                    ran_out = True
                    break
                running.add(ex.submit(one, p))
            if running:
                finished, running = wait(running, timeout=1, return_when=FIRST_COMPLETED)
                running = set(running)
            elif job["paused"] and not job["stop"]:
                time.sleep(0.5)  # paused with nothing in flight: wait for resume or stop
            else:
                break
    job["spent"] = round(model.spent, 4)
    if job["state"] == "running":
        job["state"] = "stopped" if job["stop"] else "done"
        short = job["menus"] < target and ran_out
        job["message"] = job["message"] or (f"Read {job['menus']} menus" + (f"; no more restaurants with a website to try" if short else "") +
                                            f" ({job['tried']} tried). Spent ${model.spent:.2f}.")


def scan_one(p, area, area_label, model, targets):
    before = model.thread_cost()  # this restaurant's own calls only (other threads share the model)
    site = web.read_site(p["website"], pick_links=lambda links: model.pick_links(p["name"], links), ocr=model.ocr)
    contacts = contact.find_contacts(site["home_url"], site["home_html"], area["country_code"]) if site["home_url"] else {}
    raw, prof, status = None, None, "no_menu"
    if site["menu_text"]:
        raw, _ = model.read_menu(p["name"], p["category"], area_label, site["homepage"], contacts.get("about_text", ""), site["menu_text"])
        if not (raw.get("restaurant") or {}).get("is_this_restaurant", True):
            site["error"] = "the website no longer looks like this restaurant's own (the domain may have changed hands)"
            contacts = {}
        elif len([d for d in raw.get("dishes") or [] if (d.get("name") or "").strip()]) < MIN_DISHES:
            site["error"] = f"fewer than {MIN_DISHES} dishes found on the menu pages"
        else:
            prof = analyze.profile(raw, site["menu_text"], targets)
            status = "done"
    store.write("""INSERT OR REPLACE INTO scans (place_id, area_id, status, error, menu_urls, menu_text, homepage, contacts, raw,
                   profile, model, cost_usd, scanned_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (p["id"], area["id"], status, site["error"], json.dumps(site["menu_urls"]), site["menu_text"], site["homepage"],
                 json.dumps({k: v for k, v in contacts.items() if k != "about_text"}), json.dumps(raw) if raw else None,
                 json.dumps(prof) if prof else None, model.model, round(model.thread_cost() - before, 5), store.now()))
