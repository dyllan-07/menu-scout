# Menu Scout

Find restaurants worth building a relationship with, from their menus.

**[Watch the demo video](https://www.youtube.com/watch?v=V0nCb2kwiwQ)** (under 2 minutes).

Three steps: **① pick an area** (its food places come from free map data), **② choose how many menus to read**
(with your own Anthropic API key), **③ see the data**: a table of every restaurant read, with vegan, vegetarian and
total dishes per course, independent or chain, scratch kitchen, and contact details. Click a restaurant for its full menu, or download everything as a CSV.

It runs on your own computer. Nothing is sent anywhere except the requests it needs to make: restaurant
websites, the free map data, the place search (OpenStreetMap; if you use "Use my current location", your
location goes there too, to find the area you're in), your own model calls, and, only if you connect
your Gmail, the emails you press Send on.

## Start

**Mac:** double-click `Start Menu Scout.command`. (The first time, macOS may ask you to confirm: right-click → Open.)
**Windows:** double-click `Start Menu Scout.bat`.

You need [Python 3](https://www.python.org/downloads/). The first start sets everything up, which takes a few
minutes. After that it opens in your browser in a few seconds.

Or from a terminal:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install playwright && playwright install chromium   # optional: reads sites built with JavaScript
python menu_scout.py                                     # opens http://127.0.0.1:8765
```

## What it costs

- **Map data and place search:** free (Overture Maps and OpenStreetMap).
- **Reading menus:** about 1–2¢ per usable menu with the default model (Claude Haiku), billed to your
  Anthropic key. That includes the restaurants tried that turn out to have no menu online.
  50 menus is roughly $0.50–1. The app shows what you've spent so far in each area; press Stop at any time.
- **Writing an email:** a cent or two per draft.

Get a key at [console.anthropic.com](https://console.anthropic.com/settings/keys). It's saved in
`data/settings.json` on your computer only.

## How it works

1. **Area:** the place search (OpenStreetMap's Nominatim) gives the area's outline. Every food place inside
   it comes from [Overture Maps](https://overturemaps.org), open map data, downloaded once per area.
2. **Website:** for each restaurant picked (at random, so it's a fair sample), it reads the restaurant's own
   site: one request at a time per site, a second apart, with a named user agent. It follows the menu links
   (HTML or PDF), and opens JavaScript-built sites in a browser if Playwright is installed. It never gets
   around bot checks, never crawls delivery apps (DoorDash, Uber Eats, Grubhub…), and records social links
   without visiting them.
3. **Menu:** one model call per restaurant records each dish (course, diet, price, animal products, plant
   protein, format), facts about the restaurant from its menu and homepage, and up to 3 dishes that 1–3
   ingredient swaps would make vegan. It only records what is written; "not found" is always allowed.
4. **Emails:** in a restaurant's panel, "Write an email" sends your instructions (a plant-based ask to start
   with; edit them as you like) and what was read about that restaurant to the model, and shows a draft to edit,
   copy or open in Gmail or your own email app.
   **Optional:** connect your Gmail with a Google app password to get a Send button. It sends one email at a time,
   only when you press it, and only to an address found on that restaurant's website. It warns you before
   emailing the same place twice. The password is kept in your computer's password store (Keychain on a Mac),
   not in a file. If you don't connect Gmail, Menu Scout can't send anything.
5. **Numbers:** counts, shares, gaps against your target, prices and distances are computed in code, not by
   the model.

## Know the limits

- Roughly half of the restaurants in the map data have a readable menu online. The rest have dead or
  changed websites, sites that refuse automated visits, or menus only inside ordering apps or on Instagram.
- Diets the menu doesn't label are read from the listed ingredients and can be wrong (hidden butter, fish
  sauce, chicken stock). Dishes marked ✓ are labelled by the restaurant. Check the menu before you rely on one.
- "Chain", "scratch kitchen" and "menu changes" are the model's reading of what's written, with its evidence
  shown. Treat them as leads.
- Prices are as written on the menu, in the local currency.

## Your data

Everything is in the `data/` folder: `scout.db` (SQLite) and `settings.json`. Delete the folder to start over.
