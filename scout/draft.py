"""Write an email draft to one restaurant (Dec 9, owner). The user's instructions (editable, default a plant-based ask)
plus what was read from the restaurant's website go to the model; the draft comes back to the page to edit and copy.
Nothing is sent from here: the user copies it, opens it in Gmail, or (only if they connected Gmail) presses Send: see mail.py."""
import json

DEFAULT_PROMPT = """Write a short, friendly email from me, someone who lives nearby, asking this restaurant to add a couple of plant-based (vegan) dishes.
- Under 120 words. Plain and personal, not a campaign or a sales pitch.
- Name one or two dishes from their menu that could have a plant-based version (use the suggested swaps if there are any, e.g. the same dish with tofu instead of chicken).
- If they already have vegan dishes, thank them and ask for one more where they have the fewest (starters, mains or desserts).
- Don't claim I've eaten there, and don't invent facts or statistics.
- Sign off as [Your name]."""

SCHEMA = {"type": "object", "properties": {"subject": {"type": "string"}, "body": {"type": "string"}}, "required": ["subject", "body"]}

FRAME = """You are drafting an email for the user of Menu Scout to send to a restaurant. The facts below were read from the
restaurant's own website by software and may be incomplete. Use only these facts and the user's instructions; if something
isn't in the facts, don't state it. Write the body as plain text with blank lines between paragraphs and no placeholder
other than ones the user's instructions ask for. Address a named person only if the facts name the owner or chef.

THE USER'S INSTRUCTIONS
{prompt}

THE RESTAURANT
{facts}"""


def facts(d: dict) -> dict:
    """What the model sees about one restaurant: from the menu read, nothing else."""
    p = d.get("profile") or {}
    r = p.get("restaurant") or {}
    dishes = p.get("dishes") or []
    counts = {c: {k: v for k, v in (p.get("counts") or {}).get(c, {}).items() if k in ("vegan", "vegetarian", "total")}
              for c in ("starter", "main", "dessert", "sharing", "breakfast") if ((p.get("counts") or {}).get(c) or {}).get("total")}
    return {
        "name": d.get("name"), "address": d.get("address"), "cuisine": r.get("cuisine") or d.get("category"),
        "ownership": r.get("ownership"), "scratch_kitchen": r.get("scratch_kitchen"),
        "people_named_on_site": [f"{x.get('name')} ({x.get('role')})" for x in r.get("people") or []],
        "dish_counts_by_course": counts,
        "vegan_dishes": [x["name"] for x in dishes if x.get("diet") == "vegan"][:30],
        "other_dishes": [f"{x['name']} ({x.get('course')}, {x.get('diet')})" for x in dishes if x.get("diet") != "vegan"][:120],
        "suggested_swaps": [f"{s['dish']}: " + "; ".join(c["change"] for c in s.get("changes") or []) + f" (makes it {s.get('makes')})"
                            for s in p.get("swaps") or []],
        "vegan_or_vegetarian_places_within_800m": [f"{v['name']} ({v['m']} m)" for v in d.get("veg_places") or []],
    }


def write(model, d: dict, prompt: str) -> tuple[dict, float]:
    text = FRAME.format(prompt=(prompt or DEFAULT_PROMPT).strip()[:4000], facts=json.dumps(facts(d), ensure_ascii=False, indent=1))
    out, cost = model.call(text, SCHEMA, max_tokens=8000)
    return {"subject": out.get("subject", "").strip(), "body": out.get("body", "").strip()}, cost
