# Capehome

I got tired of house ads that wouldn't say where the house really is, or how long it had been on sale. Almost half the
"Chambéry" ads are in another town, and the same house shows up on several portals at different prices. So I built Capehome
with [Claude](https://claude.com/claude-code): a scraper and dashboard to study the housing market in my town.

It reads the agency and notary portals every week and keeps every price it sees, so each house has a history. It
works out the real address from the public register of energy certificates and merges the same house across portals.
Then it ranks houses on location, garden, total project cost (price + notary + works) and looks.

![The Capehome dashboard: houses really in Chambéry, with price, size, garden, project cost and a match score](docs/dashboard.jpg)

*The houses in this picture are invented.*

## Get started

You need [uv](https://docs.astral.sh/uv/). Then:

```bash
git clone git@github.com:tcapelle/capehome.git && cd capehome && uv run capehome serve
```

Open http://localhost:8473. The first time, the database is empty, so Capehome reads every portal on its own. That takes
a few minutes, and the page fills in as each portal finishes. After that, press **Check agencies now** or run
`uv run capehome refresh` whenever you want fresh ads.

On a Mac you can also double-click `Capehome.command`: it starts the dashboard and opens it in your browser.

## What you see

- **Lists**: In Chambéry, To check (location not proven), Shortlist and To visit. Not in Chambéry, Rejected and Off the market are under More.
- **Filters**: within budget, no agency fees, under 1.5 km from the centre, and each neighbourhood on or off.
- **Views**: cards, a sortable table, or a map.
- **New**: a red badge on houses Capehome had never seen before. It stays for a week, until the next weekly check.
- **A house's page** starts with the photos, then price, project cost, size, garden, DPE, €/m² and time on sale. Below: the map
  with Google Maps and Street View, a price chart for every ad, the description, your notes and the cost breakdown.
- **Photos**: "All photos" opens one gallery with the pictures of every ad for that house. Copies posted by several agencies are
  shown once, in the largest version. Click one to enlarge it, use the arrow keys to browse, or pick a single source.

## Commands

```bash
uv run capehome serve                                  # dashboard on http://localhost:8473
uv run capehome refresh                                # read every portal
uv run capehome --town annecy serve --port 8474        # same thing for another town
uv run capehome refresh --only "Bien'ici"              # read one portal
uv run capehome import-leboncoin data/leboncoin.json   # private sellers, see below
uv run capehome review                                 # photo sheets of houses not rated yet
uv run capehome style 12 7.5 "why"                     # save a look rating (or "skip")
uv run capehome report --hours 26                      # new houses, price drops, broken sources
uv run pytest
```

## How it works

- **Sources**, in the `portals` list of config.yaml, plus local agencies in `towns/chambery/town.yaml`:
  - Notaires de France.
  - Bien'ici, an aggregator that carries many networks and local agencies.
  - Castel, LeSiteImmo, Laforêt, Square Habitat, FNAIM, Espaces Atypiques, Barnes, Orpi.
  - config.yaml also lists the portals that were checked and left out, and why. Sites that refuse automated access
    (Foncia, SeLoger, PAP, Figaro Immobilier…) are left alone.
  - Each site gets its own pause between requests, and detail pages are read once.
- **Plain web requests, no browser.** Every portal except leboncoin is read with plain web requests.
- **Real locations**: agencies file houses from other towns under "Chambéry", so the ad's town is ignored.
  - Each ad's energy figures are matched against the public ADEME register of energy certificates, which has
    addresses (`capehome/register.py`).
  - When the figures leave a doubt, other clues settle it: the exact plot size in the land registry, the approximate pin
    of the ad, the construction year, or a street named in the text. A doubtful match is shown as "probable".
  - If nothing matches, the house's page lists the few plots in town with exactly that size, when there are any.
  - Houses are then sorted into "In Chambéry", "Not in Chambéry" or "Location to check".
  - Unmatched houses are retried after 3 days, or at once when an ad gives a new clue.
  - Neighbourhoods are the official INSEE districts (`towns/chambery/quartiers.json`).
- **Duplicates**: ads with the same energy-certificate figures count as one house, even when agencies disagree on the room count.
- **Photo copies**: a picture found on several ads is recognised by a small fingerprint (`capehome/photos.py`). Only the
  fingerprint is stored; the pictures themselves stay on the agencies' sites.
- **Old ads**: when no portal has confirmed a house for a while, its page says when the ad was last seen, and after two weeks
  its card does too: it may be sold.
- **History**: every refresh records each ad's price in `data/capehome.db`, so each house's page can chart prices over time.
- **leboncoin** covers private sellers (no agency fees). It needs a real browser:
  1. Open the `leboncoin.search_url` from `towns/chambery/town.yaml`.
  2. Run `scripts/leboncoin.js`.
  3. Save the result as `data/leboncoin.json`.
  4. Import it.

  If a captcha shows, a person solves it.
- **Looks**: `taste.md` says what "looks nice" means. Ratings are saved with `capehome style`.
- **Works costs** are rough guesses from the ad's wording and energy rating, not quotes.

## Settings

There are two places:

- **`config.yaml`** says what you want: the town, sizes, prices, budget, works costs, weights, and the national portals.
- **`towns/<town>/`** says everything about the place. Chambéry is the default.

Nothing in the code names a town, so moving to another one means adding a folder.

### Adding a town

1. Copy `towns/annecy/town.yaml`, a small working example, to `towns/<town>/town.yaml` and change it:

   | Setting | What it is |
   |---|---|
   | `name`, `postcode`, `insee`, `department`, `region` | Used to work out each portal's address. `https://geo.api.gouv.fr/communes?nom=annecy` gives the codes. |
   | `centre` | The point distances are measured from. |
   | `communes` | The real towns to accept. Add neighbours you'd live in, e.g. `[chambery, jacob-bellecombette]`. |
   | `portal_options: bienici: zone` | Open `https://res.bienici.com/suggest.json?q=annecy` and take the `zoneIds` of the entry whose `type` is `city`. |
   | `nearby` | Other towns that ads mention, so a house there isn't taken for one in yours. |
   | `leboncoin: search_url` | Optional. The address of your private-seller search. |
   | `districts` | Optional. Neighbourhoods as ads name them, with a position. |
   | `portals` | Optional. Local agencies, such as Castel for Chambéry. |
   | `skip_portals` | Optional. Readers that have nothing for this town, e.g. `[espaces_atypiques]`. |

2. Optional: add `quartiers.json` with the neighbourhood boundaries, as in `towns/chambery/`. Without it, the
   neighbourhood buttons are hidden.
3. Try it: `uv run capehome --town <town> serve --port 8474`. To make it the default, set `town` in config.yaml.

Each town has its own database, so two towns never mix.

### Adding a portal

1. Add a file to `capehome/portals/`, e.g. `mysite.py`, with a function of the same name: `mysite(web, known, town, **options)`.
   `castel.py` is a good example, and `base.py` has helpers for prices, plots and energy figures.
   - It should yield one dict per house, with `source_id`, `url`, `city`, `price`, `surface` and any other fields it
     can read: land, rooms, DPE, energy figures, photos, description.
   - Use `web.get(url)`: it sends Capehome's honest user agent and waits `delay` seconds between requests.
   - `town` holds the town's name, `slug`, `postcode`, `insee` code, `department`, `region` and `communes`. Build the
     address from it.
   - `known` holds the ids already saved, so skip their detail pages.
2. Add an entry to `portals` in config.yaml, or in the town's `town.yaml` for a local agency, with `reader: mysite`.
3. Run `uv run capehome refresh --only "<name>"`.

A portal that blocks scripts, asks for a captcha or forbids it in robots.txt goes in `refused`, not in `portals`.

## Data

Everything is stored in `data/capehome.db`, which is not committed. Your shortlist and notes are in their own table (`choices`); the rest
is market data. Deleting the file starts over, and also deletes your shortlist, notes and price history.
