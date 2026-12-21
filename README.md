# Capehome

Finds houses for sale in Chambéry, merges duplicates across portals, and ranks them on location,
garden, total project cost (price + notary + works) and looks.

```bash
uv run capehome serve                                  # dashboard on http://localhost:8473
uv run capehome refresh                                # read all agency sites
uv run capehome import-leboncoin data/leboncoin.json   # private sellers, see below
uv run capehome review                                 # photo sheets of houses not rated yet
uv run capehome style 12 7.5 "why"                     # save a look rating (or "skip")
uv run capehome report --hours 26                      # new houses, price drops, broken sources
uv run pytest
```

- **config.yaml**: budget, works cost per m², weights, towns, and the list of portals to read (turn one off with `enabled: false`). **taste.md**: what "looks nice" means.
- **Sources** (see `portals` in config.yaml): Notaires de France, Bien'ici and Figaro Immobilier (aggregators that also
  carry networks which block scripts, such as Capifrance), Castel, LeSiteImmo, Laforêt, Square Habitat, FNAIM,
  Espaces Atypiques, Barnes, Orpi. config.yaml also lists the portals that were checked and left out, and why.
  Houses with identical energy-certificate figures are merged even when agencies disagree on the room count.
  One request per second; detail pages are read once. Foncia, Zimo, Capifrance, Optimhome and
  EtreProprio refuse automated access, so they are left alone.
- **History**: every refresh adds one row per ad seen to the `sightings` table of `data/capehome.db` (price changes are
  also in `prices`). Each house's page charts the price of every ad over time, with time on sale and €/m².
- **Real locations**: agencies file houses from other towns under "Chambéry", so the label is ignored. Each ad's energy figures
  are matched to the public ADEME certificate register, which has addresses (`capehome/register.py`). Houses are then
  "In Chambéry", "Not in Chambéry" or "Location to check". Unmatched ones are retried every 3 days.
- **leboncoin** covers private sellers (no agency fees). It needs a real browser: open the search below, run
  `scripts/leboncoin.js`, save the result as `data/leboncoin.json`, import. If a captcha shows, a person solves it.
  https://www.leboncoin.fr/recherche?category=9&locations=Chamb%C3%A9ry_73000&real_estate_type=1&owner_type=private
- Works costs are rough guesses from the ad's wording and energy rating, not quotes.
- Data lives in `data/capehome.db`.
