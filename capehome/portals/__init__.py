"""One file per website. A file called `castel.py` holds the reader `castel`, which config.yaml refers to by that name.

A reader is `name(web, known, town, **options)`. "town" is the town section of the config. It yields one plain dict per ad;
a detail page is only fetched for ads not in `known`. Dropping a new file here is enough to add a reader.
"""
from importlib import import_module
from pkgutil import iter_modules

NOT_READERS = {"base", "leboncoin"}  # leboncoin is read in the browser (scripts/leboncoin.js), then imported
READERS = {m.name: getattr(import_module(f"{__name__}.{m.name}"), m.name) for m in iter_modules(__path__) if m.name not in NOT_READERS}
