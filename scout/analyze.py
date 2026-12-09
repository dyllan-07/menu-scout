"""Reading a menu into data. One model call per restaurant records what is written (every dish, what's in it, and
facts about the restaurant from its menu and homepage) plus up to 3 dishes a few swaps would make vegan. Everything
counted, compared or ranked is computed afterwards in code (profile()), never by the model."""
import base64
import copy
import json
import threading
import re
import statistics

import anthropic

PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00)}
DEFAULT_MODEL = "claude-haiku-5-5"
COURSES = ["starter", "main", "side", "dessert", "sharing", "breakfast", "kids", "other"]
ANIMAL = ["beef", "pork", "poultry", "lamb", "fish", "shellfish", "other_meat", "dairy", "egg", "honey"]
PLANT_PROTEIN = ["tofu", "tempeh", "seitan", "beans_lentils", "chickpeas", "mock_meat", "mushroom_main", "jackfruit", "none"]
FORMATS = ["pizza", "burger", "sandwich_wrap", "taco_burrito", "bowl", "curry", "noodles", "pasta", "rice_dish", "salad",
           "soup", "sushi", "dumplings", "grill_bbq", "fried", "breakfast_plate", "small_plate", "dessert", "other"]

SCHEMA = {
    "type": "object",
    "properties": {
        "dishes": {"type": "array", "items": {"type": "object", "properties": {
            "section": {"type": "string"},
            "name": {"type": "string"},
            "price": {"type": "string", "description": "As written, e.g. '$14' or '12.50'; empty if none."},
            "course": {"type": "string", "enum": COURSES},
            "diet": {"type": "string", "enum": ["vegan", "vegetarian", "neither", "unknown"]},
            "diet_basis": {"type": "string", "enum": ["labelled", "inferred", "unknown"]},
            "animal": {"type": "array", "items": {"type": "string", "enum": ANIMAL}},
            "plant_protein": {"type": "string", "enum": PLANT_PROTEIN},
            "format": {"type": "string", "enum": FORMATS},
            "choose_protein": {"type": "boolean", "description": "The diner picks the protein (chicken, beef or tofu...)."},
        }, "required": ["section", "name", "price", "course", "diet", "diet_basis", "animal", "plant_protein", "format", "choose_protein"]}},
        "restaurant": {"type": "object", "properties": {
            "is_this_restaurant": {"type": "boolean", "description": "The homepage and menu text belong to this restaurant (not a blog, a parked or resold domain, a directory, or a different business)."},
            "cuisine": {"type": "string", "description": "Short, e.g. 'Thai', 'Neapolitan pizza', 'American diner'."},
            "cuisine_family": {"type": "string", "enum": ["american", "italian", "mexican_latin", "chinese", "japanese", "korean",
                               "thai", "vietnamese", "other_asian", "indian_south_asian", "middle_eastern", "mediterranean_greek",
                               "french", "spanish", "african", "caribbean", "british_irish", "seafood", "steakhouse_grill",
                               "pizza", "burgers", "bbq", "breakfast_brunch", "cafe_bakery", "pub_bar", "fusion", "vegetarian_vegan", "mixed_other"]},
            "ownership": {"type": "string", "enum": ["independent", "chain", "unknown"]},
            "ownership_evidence": {"type": "string"},
            "scratch_kitchen": {"type": "string", "enum": ["yes", "no", "unknown"]},
            "scratch_evidence": {"type": "string", "description": "A short quote or fact, empty if unknown."},
            "menu_changes": {"type": "array", "items": {"type": "string", "enum": ["seasonal", "daily_specials", "dated_menu", "rotating", "chef_tasting"]}},
            "service_style": {"type": "string", "enum": ["fine_dining", "casual_table", "fast_casual", "counter_takeout", "bar_pub", "cafe", "food_hall_truck", "unknown"]},
            "meal_periods": {"type": "array", "items": {"type": "string", "enum": ["breakfast", "brunch", "lunch", "dinner", "late_night"]}},
            "diet_labels": {"type": "string", "description": "Dietary labels the menu uses, as written (e.g. 'V, VG, GF'); empty if none."},
            "veg_section": {"type": "boolean", "description": "A separate vegan / vegetarian menu or section."},
            "vegan_on_request": {"type": "boolean", "description": "The menu says dishes can be made vegan / vegetarian on request."},
            "allergen_info": {"type": "boolean"},
            "kids_menu": {"type": "boolean"},
            "catering_or_events": {"type": "boolean"},
            "local_sourcing": {"type": "array", "items": {"type": "string"}, "description": "Short quotes naming local farms or sourcing claims."},
            "welfare_claims": {"type": "array", "items": {"type": "string"}, "description": "Short quotes: free-range, cage-free, pasture-raised, organic, grass-fed, humane..."},
            "sustainability_claims": {"type": "array", "items": {"type": "string"}},
            "people": {"type": "array", "items": {"type": "object", "properties": {
                "name": {"type": "string"}, "role": {"type": "string", "description": "owner, chef, co-founder, manager..."}},
                "required": ["name", "role"]}, "description": "Named owners, chefs or managers, only if written."},
            "about": {"type": "string", "description": "One sentence: how the restaurant describes itself. Empty if nothing."},
        }, "required": ["is_this_restaurant", "cuisine", "cuisine_family", "ownership", "ownership_evidence", "scratch_kitchen", "scratch_evidence",
                        "menu_changes", "service_style", "meal_periods", "diet_labels", "veg_section", "vegan_on_request",
                        "allergen_info", "kids_menu", "catering_or_events", "local_sourcing", "welfare_claims",
                        "sustainability_claims", "people", "about"]},
        "swaps": {"type": "array", "items": {"type": "object", "properties": {
            "dish": {"type": "string", "description": "The dish name exactly as in `dishes`."},
            "changes": {"type": "array", "items": {"type": "object", "properties": {
                "change": {"type": "string", "description": "e.g. 'chicken stock → veg stock', 'feta → vegan feta'"},
                "kind": {"type": "string", "enum": ["hidden_switch", "substitute"]}}, "required": ["change", "kind"]}},
            "makes": {"type": "string", "enum": ["vegan", "vegetarian"]}}, "required": ["dish", "changes", "makes"]}},
    },
    "required": ["dishes", "restaurant", "swaps"],
}

PROMPT = """You are recording what is on a restaurant's menu, for people researching plant-based options at restaurants.

Restaurant: {name} ({category}), {area}.

Record only what is written. "Not found" (empty, false, unknown) is always allowed; never guess.

DISHES — every food item in the menu text (skip drinks). A line that only describes a section, the restaurant or
a dish is not a dish.
- section, name, price as written (name without price or description).
- course: starter (starters, appetizers, small plates, soups as a first course), main (entrées, burgers, pizzas,
  curries, pasta, bowls, sandwiches), side (sides, sauces, breads, add-ons), dessert, sharing (platters, set menus,
  tapas menus with no starter/main split), breakfast (breakfast and brunch dishes), kids, other.
- diet: vegan (no animal products), vegetarian (no meat or fish, but dairy / egg / honey), neither (meat, poultry,
  fish or seafood), unknown (can't tell). A dish where the diner picks the protein is unknown unless each choice is
  its own dish (set choose_protein). Check every listed ingredient: egg, dairy, honey, fish sauce, shrimp rule out vegan.
- diet_basis: labelled if the menu marks it (V, VG, VE, PB, 'vegan', a key), inferred if you decided from the
  ingredients, unknown with diet unknown. A plain 'V' is a vegetarian label.
- animal: the animal products that are listed or are clearly part of the dish (cheese → dairy, mayo → egg).
- plant_protein: the main plant protein if there is one, else none.
- format: the dish's format.

RESTAURANT — from the menu and the homepage text.
- is_this_restaurant: false if the pages are not this restaurant's own (a blog, a parked or resold domain, a directory,
  another business); then return no dishes and no swaps.
- ownership: chain if the same brand runs several locations (locations page, several addresses, franchise wording);
  independent if the site clearly presents one restaurant (or one small family of venues); else unknown.
- scratch_kitchen: yes with clear signs dishes are made on site (house-made pasta, dough, sauces, desserts;
  seasonal or dated menus; daily specials; cooking from scratch); no with signs of bought-in or reheated food;
  else unknown. "Freshly prepared" alone isn't a sign.
- menu_changes: only signs that are written (a season or date on the menu, 'daily specials', 'rotating').
- people: names only if written with a role.

SWAPS — up to 3 dishes (starters, mains, desserts, sharing or breakfast; not sides) that 1–3 simple ingredient
changes would make vegan, using things the kitchen likely has (best if they appear elsewhere on the menu).
hidden_switch = an ingredient the diner can't see, changed by default (stock, butter → oil, fish sauce, honey, egg
pasta, gelatine); substitute = a visible component replaced with a plant one (chicken → tofu, feta → vegan feta).
Leaving something off is not a change. Don't replace what the dish is named after unless a plant version of that
format is familiar (burger patty, chicken in a curry or burrito, mince in a ragù). If fewer than 3 can become vegan,
you may add ones that become vegetarian. Return fewer, or none, rather than stretching.

HOMEPAGE (text and link labels):
{homepage}

ABOUT PAGE (if found):
{about}

MENU TEXT:
{menu}
"""

OCR_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
PICK_SCHEMA = {"type": "object", "properties": {"menu_urls": {"type": "array", "items": {"type": "string"}}}, "required": ["menu_urls"]}


def _closed(schema):
    schema = copy.deepcopy(schema)

    def walk(n):
        if isinstance(n, dict):
            if n.get("type") == "object":
                n.setdefault("additionalProperties", False)
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(schema)
    return schema


class Model:
    """The user's Anthropic key and model; every call's cost is added to self.spent (USD)."""

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.spent = 0.0
        # Dec 9: runs read 6 restaurants at once on one Model, so "spent after - spent before" for one restaurant also
        # counted the others' calls (Brooklyn's per-restaurant costs summed to several times the real bill).
        # Each thread now keeps its own running cost.
        self._local, self._lock = threading.local(), threading.Lock()

    def thread_cost(self) -> float:
        """Cost of the calls made by the current thread so far."""
        return getattr(self._local, "cost", 0.0)

    def call(self, prompt: str, schema: dict, images=None, max_tokens=32000) -> tuple[dict, float]:
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(p).decode()}}
                   for p in images or []]
        content.append({"type": "text", "text": prompt})
        with self.client.messages.stream(model=self.model, max_tokens=max_tokens, messages=[{"role": "user", "content": content}],
                                         output_config={"format": {"type": "json_schema", "schema": _closed(schema)}}) as s:
            msg = s.get_final_message()
        u = msg.usage
        tin = (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
        pin, pout = PRICES.get(self.model, PRICES[DEFAULT_MODEL])
        cost = (tin * pin + (u.output_tokens or 0) * pout) / 1e6
        with self._lock:
            self.spent += cost
        self._local.cost = self.thread_cost() + cost
        if msg.stop_reason in ("refusal", "max_tokens"):
            raise RuntimeError(f"model stopped: {msg.stop_reason}")
        text = next((b.text for b in msg.content if b.type == "text"), "{}")
        return json.loads(text), cost

    def ocr(self, pngs):
        out, _ = self.call("Transcribe every food item on these menu pages, one per line: 'Section | Name | Description | Price'. "
                           "Transcribe, don't summarise.", OCR_SCHEMA, images=pngs)
        return out.get("text", "")

    def pick_links(self, name, links):
        out, _ = self.call(f"Restaurant: {name}. Links from its homepage are below. Pick up to 3 URLs of the CURRENT FOOD "
                           "menu (not drinks, events or delivery apps), best first. Return the homepage URL if it holds the menu. "
                           "Empty if none.\n\n" + json.dumps(links, ensure_ascii=False), PICK_SCHEMA, max_tokens=4000)
        return [u for u in out.get("menu_urls") or [] if u.startswith("http")][:3]

    def read_menu(self, name, category, area, homepage, about, menu):
        prompt = PROMPT.format(name=name, category=(category or "restaurant").replace("_", " "), area=area,
                               homepage=homepage[:6000], about=about[:3000] or "(none)", menu=menu)
        out, cost = self.call(prompt, SCHEMA)
        return out, cost


# ---------- computed in code ----------
EGG = re.compile(r"\b(eggs?|yolks?|omelett?es?|frittatas?|quiches?|shakshuka|benedict|carbonara|tamago|custards?|meringues?|"
                 r"hollandaise|b[eé]arnaise|mayo|mayonnaise|aioli|huevos?|scotch egg)\b", re.I)
NOT_EGG = re.compile(r"\b(egg[- ]?free|eggless|no eggs?|vegan (?:egg|mayo|mayonnaise|aioli|custard)s?|eggplants?)\b", re.I)
EGG_WELFARE = re.compile(r"\b(free[- ]range|cage[- ]free|pasture[- ]raised|pastured|organic|barn[- ]laid|certified humane|"
                         r"rspca assured|british lion)[\s,-]+(?:[a-z]+\s+)?(eggs?|yolks?)\b|\b(eggs?|yolks?)[\s,(-]+(free[- ]range|"
                         r"cage[- ]free|pasture[- ]raised|organic)\b|\b(vital farms|pete (?:and|&) gerry'?s|nellie'?s|happy eggs?|"
                         r"clarence court|burford browns?|cotswold legbars?)\b", re.I)
ALLERGEN = re.compile(r"\b(allergens?|allerg(?:y|ies)|may contain|traces? of|intoleran(?:ce|t))\b", re.I)
PRICE = re.compile(r"(\d{1,3}(?:[.,]\d{1,2})?)")


def egg_lines(text: str):
    lines, welfare = [], []
    for line in (l.strip() for l in text.splitlines()):
        if not line or len(line) > 300 or ALLERGEN.search(line):
            continue
        if EGG_WELFARE.search(line):
            welfare.append(line)
        if EGG.search(NOT_EGG.sub(" ", line)):
            lines.append(line)
    return list(dict.fromkeys(lines)), list(dict.fromkeys(welfare))


def price_num(p: str):
    m = PRICE.search((p or "").replace(",", "."))
    try:
        v = float(m.group(1)) if m else None
    except ValueError:
        return None
    return v if v and 0.5 <= v <= 500 else None


def profile(raw: dict, menu_text: str, targets: dict) -> dict:
    """Facts computed from the model's record: counts per course and diet, prices, gaps, swaps checked against dishes."""
    dishes = [d for d in raw.get("dishes") or [] if (d.get("name") or "").strip()]
    seen, uniq = set(), []
    for d in dishes:  # the same dish on two menus counts once
        k = (re.sub(r"[^a-z0-9]", "", d["name"].lower()), d["course"])
        if k not in seen:
            seen.add(k)
            uniq.append(d)
    dishes = uniq
    counts = {c: {"vegan": 0, "vegetarian": 0, "neither": 0, "unknown": 0, "total": 0} for c in COURSES}
    for d in dishes:
        c = counts[d["course"] if d["course"] in counts else "other"]
        c[d["diet"]] = c.get(d["diet"], 0) + 1
        c["total"] += 1
    core = [d for d in dishes if d["course"] in ("starter", "main", "dessert", "sharing", "breakfast")]
    n_core = len(core) or 1
    animal = {a: sum(1 for d in core if a in (d.get("animal") or [])) for a in ANIMAL}
    prices = [p for p in (price_num(d.get("price")) for d in dishes if d["course"] == "main") if p]
    gap = {c: max(0, targets.get(c, 0) - counts[c]["vegan"]) for c in ("starter", "main", "dessert")}
    by_name = {d["name"].strip().lower(): d for d in dishes}
    swaps = []
    for s in raw.get("swaps") or []:
        d = by_name.get((s.get("dish") or "").strip().lower())
        ch = [c for c in s.get("changes") or [] if (c.get("change") or "").strip()]
        if not d or not 1 <= len(ch) <= 3 or d["course"] == "side" or (s["makes"] == "vegetarian" and d["diet"] == "vegetarian"):
            continue
        swaps.append({"dish": d["name"], "course": d["course"], "diet": d["diet"], "changes": ch, "n_changes": len(ch),
                      "makes": s["makes"], "hidden_only": all(c["kind"] == "hidden_switch" for c in ch)})
    swaps.sort(key=lambda s: (s["makes"] != "vegan", s["n_changes"], not s["hidden_only"]))
    eggs, egg_welfare = egg_lines(menu_text)
    r = raw.get("restaurant") or {}
    plant_proteins = sorted({d["plant_protein"] for d in dishes if d.get("plant_protein") not in (None, "none")})
    formats = {}
    for d in core:
        formats[d["format"]] = formats.get(d["format"], 0) + 1
    vegan_core = sum(1 for d in core if d["diet"] == "vegan")
    veg_core = sum(1 for d in core if d["diet"] in ("vegan", "vegetarian"))
    return {
        "restaurant": r, "dishes": dishes, "counts": counts, "swaps": swaps[:3],
        "n_dishes": len(dishes), "n_core": len(core),
        "vegan_core": vegan_core, "veg_core": veg_core,
        "vegan_share": round(vegan_core / n_core, 3), "veg_share": round(veg_core / n_core, 3),
        "labelled_vegan": sum(1 for d in dishes if d["diet"] == "vegan" and d["diet_basis"] == "labelled"),
        "gap": gap, "gap_total": sum(gap.values()),
        "animal_share": {a: round(n / n_core, 3) for a, n in animal.items()},
        "meat_share": round(sum(1 for d in core if set(d.get("animal") or []) & {"beef", "pork", "poultry", "lamb", "other_meat"}) / n_core, 3),
        "fish_share": round(sum(1 for d in core if set(d.get("animal") or []) & {"fish", "shellfish"}) / n_core, 3),
        "plant_proteins": plant_proteins, "formats": formats,
        "choose_protein": sum(1 for d in dishes if d.get("choose_protein")),
        "main_price_median": round(statistics.median(prices), 2) if prices else None,
        "egg_lines": eggs[:20], "n_egg_lines": len(eggs), "egg_welfare": egg_welfare[:10],
        "menu_chars": len(menu_text),
    }
