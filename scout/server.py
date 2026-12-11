"""The local app: a small web server on 127.0.0.1 serving the page and a JSON API. Only this computer can reach it."""
import csv
import io
import json
import mimetypes
import re
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import anthropic

from . import analyze, draft, example, jobs, mail, places, store

STATIC = Path(__file__).resolve().parent.parent / "static"


def j(v):
    try:
        return json.loads(v) if v else None
    except ValueError:
        return None


def row(p, s, n):
    """One restaurant, flattened for the list and its filters."""
    prof, con = j(s.get("profile")) or {}, j(s.get("contacts")) or {}
    r = prof.get("restaurant") or {}
    counts = prof.get("counts") or {}
    swaps = prof.get("swaps") or []
    out = {
        "id": p["id"], "name": p["name"], "category": (p["category"] or "").replace("_", " "), "kind": p["kind"],
        "lat": p["lat"], "lon": p["lon"], "address": p["address"], "website": p["website"],
        "same_name_count": p["same_name_count"], "veg_nearby": p["veg_nearby"], "veg_place": bool(p["veg_place"]),
        "status": s.get("status") or ("no_website" if not p["website"] else "not_scanned"), "error": s.get("error"),
        "starred": bool(n.get("starred")), "stage": n.get("stage") or "", "note": n.get("note") or "",
        "contacted_at": n.get("contacted_at"),
    }
    if prof:
        out.update({
            "cuisine": r.get("cuisine"), "cuisine_family": r.get("cuisine_family"), "ownership": r.get("ownership"),
            "scratch": r.get("scratch_kitchen"), "service_style": r.get("service_style"),
            "meal_periods": r.get("meal_periods") or [], "menu_changes": r.get("menu_changes") or [],
            "veg_section": r.get("veg_section"), "vegan_on_request": r.get("vegan_on_request"),
            "diet_labels": bool((r.get("diet_labels") or "").strip()), "allergen_info": r.get("allergen_info"),
            "kids_menu": r.get("kids_menu"), "catering": r.get("catering_or_events"),
            "local_sourcing": len(r.get("local_sourcing") or []), "welfare_claims": len(r.get("welfare_claims") or []),
            "people": [f"{x['name']} ({x['role']})" for x in r.get("people") or []],
            "counts": {c: counts.get(c) for c in ("starter", "main", "dessert", "side", "sharing", "breakfast")},
            "n_dishes": prof.get("n_dishes"), "n_core": prof.get("n_core"), "vegan_core": prof.get("vegan_core"),
            "veg_core": prof.get("veg_core"), "vegan_share": prof.get("vegan_share"), "veg_share": prof.get("veg_share"),
            "labelled_vegan": prof.get("labelled_vegan"), "meat_share": prof.get("meat_share"), "fish_share": prof.get("fish_share"),
            "dairy_share": (prof.get("animal_share") or {}).get("dairy"), "egg_share": (prof.get("animal_share") or {}).get("egg"),
            "plant_proteins": prof.get("plant_proteins") or [], "formats": sorted((prof.get("formats") or {}), key=lambda k: -prof["formats"][k])[:4],
            "main_price": prof.get("main_price_median"), "n_egg_lines": prof.get("n_egg_lines"),
            "n_egg_dishes": sum(1 for d in prof.get("dishes") or [] if "egg" in (d.get("animal") or [])), "egg_welfare": bool(prof.get("egg_welfare")),
            "n_swaps": len(swaps), "n_vegan_swaps": sum(1 for x in swaps if x["makes"] == "vegan"),
            "best_swap": (f"{swaps[0]['dish']}: " + "; ".join(c["change"] for c in swaps[0]["changes"])) if swaps else None,
        })
    if con:
        out.update({"has_email": bool(con.get("emails")), "has_form": bool(con.get("form")),
                    "has_instagram": "instagram" in (con.get("socials") or {}), "has_phone": bool(con.get("phones") or p["phone"])})
    return out


def area_rows(aid):
    ps = store.query("SELECT * FROM places WHERE area_id=?", (aid,))
    ss = {s["place_id"]: s for s in store.query("SELECT place_id, status, error, profile, contacts FROM scans WHERE area_id=?", (aid,))}
    ns = {n["place_id"]: n for n in store.query("SELECT * FROM notes WHERE area_id=?", (aid,))}
    em = {x["place_id"]: x["at"] for x in store.query("SELECT place_id, max(sent_at) AS at FROM sent WHERE area_id=? GROUP BY place_id", (aid,))}
    return [{**row(p, ss.get(p["id"], {}), ns.get(p["id"], {})), "emailed_at": em.get(p["id"])} for p in ps
            if not ns.get(p["id"], {}).get("removed")]


def detail(aid, pid):
    p = store.query("SELECT * FROM places WHERE area_id=? AND id=?", (aid, pid))
    if not p:
        return None
    s = (store.query("SELECT * FROM scans WHERE area_id=? AND place_id=?", (aid, pid)) or [{}])[0]
    n = (store.query("SELECT * FROM notes WHERE area_id=? AND place_id=?", (aid, pid)) or [{}])[0]
    out = row(p[0], s, n)
    out.update({"profile": j(s.get("profile")), "contacts": j(s.get("contacts")), "menu_urls": j(s.get("menu_urls")) or [],
                "phone": p[0]["phone"], "scanned_at": s.get("scanned_at"), "cost_usd": s.get("cost_usd")})
    out["emailed_at"] = store.query("SELECT max(sent_at) AS at FROM sent WHERE area_id=? AND place_id=?", (aid, pid))[0]["at"]
    lat, lon = p[0]["lat"], p[0]["lon"]
    veg = store.query("SELECT name, category, lat, lon, website FROM places WHERE area_id=? AND veg_place=1 AND id != ? "
                      "AND abs(lat-?) < 0.01 AND abs(lon-?) < 0.015", (aid, pid, lat, lon))
    out["veg_places"] = sorted(({**v, "m": round(places.metres(lat, lon, v["lat"], v["lon"]))} for v in veg), key=lambda v: v["m"])
    out["veg_places"] = [v for v in out["veg_places"] if v["m"] <= 800][:8]
    return out


def state():
    s = store.settings()
    areas = store.query("SELECT a.*, (SELECT count(*) FROM scans s WHERE area_id=a.id AND status='done' AND NOT EXISTS "
                        "(SELECT 1 FROM notes n WHERE n.area_id=s.area_id AND n.place_id=s.place_id AND n.removed=1)) AS n_menus, "
                        "(SELECT count(*) FROM scans WHERE area_id=a.id) AS n_scanned, "
                        "(SELECT count(*) FROM places WHERE area_id=a.id AND website IS NOT NULL) AS n_websites, "
                        "(SELECT coalesce(sum(cost_usd),0) FROM scans WHERE area_id=a.id) AS spent FROM areas a ORDER BY (key = ?) , id DESC", (example.KEY,))
    for a in areas:
        a["bbox"] = j(a["bbox"])
        a.pop("shape", None)
        a["example"] = a["key"] == example.KEY
    return {"has_key": bool(s.get("api_key")), "key_hint": ("…" + s["api_key"][-4:]) if s.get("api_key") else "",
            "model": s.get("model") or analyze.DEFAULT_MODEL, "models": list(analyze.PRICES),
            "targets": s.get("targets") or jobs.DEFAULT_TARGETS, "areas": areas, "gmail": mail.account(),
            "email_prompt": s.get("email_prompt") or draft.DEFAULT_PROMPT, "email_prompt_default": draft.DEFAULT_PROMPT,
            "jobs": [{k: v for k, v in jb.items() if k != "stop"} for jb in jobs.JOBS.values() if jb["state"] == "running"]}


def export_csv(aid):
    rows = [r for r in area_rows(aid) if r["status"] == "done" or r["starred"]]
    cols = ["name", "cuisine", "ownership", "scratch", "address", "website", "vegan_core", "veg_core", "n_core", "vegan_share",
            "n_vegan_swaps", "best_swap", "n_egg_lines", "egg_welfare", "veg_nearby", "has_email", "has_form", "has_instagram",
            "main_price", "starred", "stage", "note", "contacted_at", "emailed_at"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body) if ctype == "application/json" else body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text", "application/json")) else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        """Only this app's own page may use the API: refuses other websites (Origin) and DNS tricks (Host)."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (not origin or origin in {"http://" + h for h in hosts})

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):
        if not self.local():
            return self.send(403, {"error": "not allowed"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = u.path
        try:
            if path in ("/", "/index.html"):
                return self.send(200, (STATIC / "index.html").read_bytes(), "text/html")
            if path.startswith("/static/"):
                f = (STATIC / path[8:]).resolve()
                if STATIC in f.parents and f.is_file():
                    return self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
                return self.send(404, {"error": "not found"})
            if path == "/api/state":
                return self.send(200, state())
            if path == "/api/search":
                return self.send(200, places.search(q.get("q", "")))
            if path == "/api/near":
                return self.send(200, places.near(float(q["lat"]), float(q["lon"])))
            if m := re.fullmatch(r"/api/areas/(\d+)/restaurants", path):
                return self.send(200, area_rows(int(m[1])))
            if m := re.fullmatch(r"/api/areas/(\d+)/restaurants/(\w+)", path):
                d = detail(int(m[1]), m[2])
                return self.send(200 if d else 404, d or {"error": "not found"})
            if m := re.fullmatch(r"/api/areas/(\d+)/export.csv", path):
                return self.send(200, export_csv(int(m[1])), "text/csv")
            if m := re.fullmatch(r"/api/jobs/(\w+)", path):
                jb = jobs.JOBS.get(m[1])
                return self.send(200 if jb else 404, {k: v for k, v in (jb or {}).items() if k != "stop"} or {"error": "no such job"})
            return self.send(404, {"error": "not found"})
        except Exception as e:
            return self.send(500, {"error": str(e)[:300]})

    def do_POST(self):
        if not self.local():
            return self.send(403, {"error": "not allowed"})
        path = urlparse(self.path).path
        try:
            b = self.body()
            if path == "/api/settings":
                s = store.settings()
                if b.get("api_key"):
                    key = b["api_key"].strip()
                    try:  # free check that the key works (lists models; no tokens used)
                        anthropic.Anthropic(api_key=key).models.list(limit=1)
                    except anthropic.AuthenticationError:
                        return self.send(400, {"error": "That key wasn't accepted by Anthropic. Check it and try again."})
                    s["api_key"] = key
                if b.get("model") in analyze.PRICES:
                    s["model"] = b["model"]
                if isinstance(b.get("targets"), dict):
                    s["targets"] = {k: int(v) for k, v in b["targets"].items() if k in ("starter", "main", "dessert")}
                if isinstance(b.get("email_prompt"), str):  # "" = back to the default
                    s["email_prompt"] = b["email_prompt"].strip()[:4000]
                    if s["email_prompt"] == draft.DEFAULT_PROMPT.strip():
                        s["email_prompt"] = ""
                if b.get("forget_key"):
                    s.pop("api_key", None)
                store.save_settings(s)
                return self.send(200, state())
            if path == "/api/areas":
                return self.send(200, jobs.add_area(b))
            if m := re.fullmatch(r"/api/areas/(\d+)/scan", path):
                jb = jobs.start_scan(int(m[1]), int(b.get("n", 25)), float(b.get("cost_cap", 1.0)),
                                     b.get("kinds") or ["restaurant"], bool(b.get("skip_chains", True)), b.get("only_ids"))
                return self.send(200, {k: v for k, v in jb.items() if k != "stop"})
            if m := re.fullmatch(r"/api/jobs/(\w+)/(stop|pause|resume)", path):
                if m[1] in jobs.JOBS:
                    jb = jobs.JOBS[m[1]]
                    if m[2] == "stop":
                        jb["stop"], jb["paused"] = True, False
                    else:
                        jb["paused"] = m[2] == "pause"
                return self.send(200, {"ok": True})
            if m := re.fullmatch(r"/api/areas/(\d+)/restaurants/(\w+)/email", path):
                s = store.settings()
                if not s.get("api_key"):
                    raise ValueError("Writing an email needs your own Anthropic API key. Pick an area, then add your key in step 2.")
                d = detail(int(m[1]), m[2])
                if not d or not d.get("profile"):
                    raise ValueError("This restaurant's menu hasn't been read, so there's nothing to write from.")
                prompt = (b.get("prompt") or "").strip() or draft.DEFAULT_PROMPT
                s["email_prompt"] = "" if prompt == draft.DEFAULT_PROMPT.strip() else prompt[:4000]  # remembered for next time
                store.save_settings(s)
                model = analyze.Model(s["api_key"], s.get("model") or analyze.DEFAULT_MODEL)
                out, cost = draft.write(model, d, prompt)
                # counted in the area's spend, like the menu read
                store.write("UPDATE scans SET cost_usd = coalesce(cost_usd, 0) + ? WHERE area_id=? AND place_id=?", (round(cost, 5), int(m[1]), m[2]))
                name = (mail.account() or {}).get("name")
                if name:
                    out["body"] = re.sub(r"\[your name\]", lambda _: name, out["body"], flags=re.I)
                return self.send(200, {**out, "cost": round(cost, 4), "to": None if example.is_example(int(m[1])) else ((d.get("contacts") or {}).get("emails") or [None])[0]})
            if m := re.fullmatch(r"/api/areas/(\d+)/restaurants/(\w+)/send", path):
                d = detail(int(m[1]), m[2])
                if not d:
                    return self.send(404, {"error": "not found"})
                if example.is_example(int(m[1])):
                    raise ValueError("This restaurant came preloaded, so it can't be emailed from here. Pick an area of your own first.")
                return self.send(200, mail.send(int(m[1]), m[2], (d.get("contacts") or {}).get("emails") or [], b.get("to") or "",
                                                b.get("subject") or "", b.get("body") or "", b.get("again") is True))
            if path == "/api/gmail/connect":
                mail.connect(b.get("email") or "", b.get("name") or "", b.get("password") or "")
                return self.send(200, {"gmail": mail.account()})
            if path == "/api/gmail/disconnect":
                mail.disconnect()
                return self.send(200, {"gmail": None})
            if m := re.fullmatch(r"/api/areas/(\d+)/notes/(\w+)", path):
                cur = (store.query("SELECT * FROM notes WHERE area_id=? AND place_id=?", (int(m[1]), m[2])) or [{}])[0]
                vals = {k: b.get(k, cur.get(k)) for k in ("starred", "stage", "note", "removed")}
                at = cur.get("contacted_at")
                if "contacted" in b:
                    at = (at or store.now()) if b["contacted"] else None
                store.write("INSERT OR REPLACE INTO notes (place_id, area_id, starred, stage, note, removed, contacted_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                            (m[2], int(m[1]), int(bool(vals["starred"])), vals["stage"] or "", vals["note"] or "", int(bool(vals["removed"])), at, store.now()))
                return self.send(200, {"ok": True, "contacted_at": at})
            return self.send(404, {"error": "not found"})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except Exception as e:
            return self.send(500, {"error": str(e)[:300]})


def run(port=8765, open_browser=True):
    example.seed()
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://127.0.0.1:{port}/"
    print(f"Menu Scout is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
