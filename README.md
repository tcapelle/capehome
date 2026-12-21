# Capehome

I got tired of house ads that wouldn't say where the house really is, or how long it had been on sale. Almost half the
"Chambéry" ads are in another town, and the same house shows up on several portals at different prices. So I built Capehome
with [Claude](https://claude.com/claude-code): a scraper and dashboard to study the housing market in my town.

It reads the agency and notary portals every week and keeps every price it sees, so each house has a history. It
works out the real address from the public register of energy certificates and merges the same house across portals.
Then it ranks houses on location, garden, total project cost (price + notary + works) and looks.

![The Capehome dashboard: houses really in Chambéry, with price, size, garden, project cost and a match score](docs/dashboard.jpg)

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

- **Tabs**: In Chambéry, Shortlist, To visit, Location to check, Not in Chambéry, Rejected, Off the market.
- **Filters**: within budget, no agency fees, under 1.5 km from the centre. Neighbourhood chips switch areas such as Bissy on and off.
- **Views**: cards, a sortable table, or a map.
- **A house's page** has surface, land and DPE at the top, then the project cost, a price chart for every ad over
  time, time on sale, €/m², the address and how sure we are of it, and links to Google Maps and Street View.

## Commands

```bash
uv run capehome serve                                  # dashboard on http://localhost:8473
uv run capehome refresh                                # read every portal in config.yaml
uv run capehome refresh --only "Bien'ici"              # read one portal
uv run capehome import-leboncoin data/leboncoin.json   # private sellers, see below
uv run capehome review                                 # photo sheets of houses not rated yet
uv run capehome style 12 7.5 "why"                     # save a look rating (or "skip")
uv run capehome report --hours 26                      # new houses, price drops, broken sources
uv run pytest
```

## How it works

- **Sources**, in the `portals` list of config.yaml:
  - Notaires de France.
  - Bien'ici and Figaro Immobilier. These aggregators also carry networks that block scripts, such as Capifrance.
  - Castel, LeSiteImmo, Laforêt, Square Habitat, FNAIM, Espaces Atypiques, Barnes, Orpi.
  - config.yaml also lists the portals that were checked and left out, and why. Sites that refuse automated access
    (Foncia, SeLoger, PAP…) are left alone.
  - Each site gets its own pause between requests, and detail pages are read once.
- **Plain web requests, no browser.** Every portal except leboncoin is read with plain web requests.
- **Real locations**: agencies file houses from other towns under "Chambéry", so the ad's town is ignored.
  - Each ad's energy figures are matched against the public ADEME register of energy certificates, which has
    addresses (`capehome/register.py`).
  - Houses are then sorted into "In Chambéry", "Not in Chambéry" or "Location to check".
  - Unmatched houses are retried every 3 days.
  - Neighbourhoods are the official INSEE districts (`capehome/quartiers.json`).
- **Duplicates**: ads with the same energy-certificate figures count as one house, even when agencies disagree on the room count.
- **History**: every refresh records each ad's price in `data/capehome.db`, so each house's page can chart prices over time.
- **leboncoin** covers private sellers (no agency fees). It needs a real browser:
  1. Open the `leboncoin.search_url` from config.yaml.
  2. Run `scripts/leboncoin.js`.
  3. Save the result as `data/leboncoin.json`.
  4. Import it.

  If a captcha shows, a person solves it.
- **Looks**: `taste.md` says what "looks nice" means. Ratings are saved with `capehome style`.
- **Works costs** are rough guesses from the ad's wording and energy rating, not quotes.

## Using config.yaml for another town

All settings live in `config.yaml`, read again on every refresh and page load.

### 1. The search

```yaml
search:
  communes: [annecy]          # real towns to accept, lower case, no accents, dashes for spaces
  min_surface: 80
  min_price: 150000
  max_price: 1100000
centre: {lat: 45.8992, lng: 6.1294}   # distances are measured from here
budget: {total: 1000000, notary_rate: 0.08}
```

`communes` decides which houses land in "In <town>". Add neighbouring towns you'd accept, e.g.
`[chambery, jacob-bellecombette]`.

### 2. The portals

Each entry names a **reader**, the function in `capehome/sources.py` that understands that site, plus its options:

```yaml
portals:
  - name: Notaires de France
    reader: notaires
    delay: 10                          # seconds between two requests; follow the site's robots.txt
    options: {departements: ["74"]}    # the département number
  - name: Bien'ici
    reader: bienici
    delay: 2
    options: {zone: "-<id>"}           # see below
  - name: Figaro Immobilier
    reader: figaro
    delay: 5
    options: {path: immobilier-vente-maison-annecy+74000}
  - {name: Castel, reader: castel, enabled: false}   # skip a portal without deleting it
```

Finding the options for a new town:

| Reader | Option | Where to find it |
|---|---|---|
| `notaires` | `departements` | The département number, e.g. `"74"` for Haute-Savoie. The town filter comes from `communes`. |
| `bienici` | `zone` | Open `https://res.bienici.com/suggest.json?q=annecy` and take the `zoneIds` of the entry whose `type` is `city`, e.g. `-6791758` for Annecy. |
| `figaro` | `path` | Search houses for sale in the town on immobilier.lefigaro.fr and copy the last part of the address, e.g. `immobilier-vente-maison-annecy+74000`. |

These three portals cover most agencies in any French town. The other readers (Castel, LeSiteImmo, Laforêt, Square
Habitat, FNAIM, Espaces Atypiques, Barnes, Orpi) are still written for Chambéry. Set `enabled: false` on them, or
write a reader for the new town (see below).

Also change `leboncoin.search_url` to the same search in your town.

### 3. What still says Chambéry in the code

- **Neighbourhoods**: `capehome/quartiers.json` holds Chambéry's INSEE districts. Without new districts the
  neighbourhood chips stay empty, but everything else works.
- **Town names**: `DISTRICTS` and `TOWNS` in `capehome/score.py` are the place names that ads mention. They let
  Capehome guess a town before the register confirms it.
- **The register**: when a certificate has no map position, `capehome/register.py` searches by postcode starting with `73`.
- **Labels**: the dashboard title and tab names in `web/index.html`.

### Adding a portal

1. Write a function in `capehome/sources.py` with the signature `reader(web, known, communes, **options)`.
   - It should yield one dict per house, with `source_id`, `url`, `city`, `price`, `surface` and any other fields it
     can read: land, rooms, DPE, energy figures, photos, description.
   - Use `web.get(url)`: it sends Capehome's honest user agent and waits `delay` seconds between requests.
   - `known` holds the ids already saved, so skip their detail pages.
2. Add it to `SOURCES` in that file.
3. Add an entry to `portals` in config.yaml.
4. Run `uv run capehome refresh --only "<name>"`.

A portal that blocks scripts, asks for a captcha or forbids it in robots.txt goes in `refused`, not in `portals`.

## Data

Everything is stored in `data/capehome.db`, which is not committed. Delete it to start over: the next `serve` reads
all the portals again.
