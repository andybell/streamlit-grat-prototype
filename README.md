# GRAT scenario planning (prototype)

This is a proof of concept for how GRAT could help DWR compare two kinds of options:

- **Projects to sponsor:** conveyance projects, wider canals, new or bigger basins.
- **Farmer programs to fund:** on-farm recharge uptake, in-lieu enrolment, crop switching and fallowing.

It runs on the **synthetic Oak Valley** sample data that ships with grat. None of the
numbers describe a real place.

The grat package is used as-is. Each scenario edits copies of the model *inputs* (site
attributes and bottleneck capacities), runs the unchanged model through `start_analysis`,
and is compared with a baseline under both the optimistic and the pessimistic
WAFR/precipitation inputs.

## Run

```powershell
uv sync
uv run streamlit run app.py --server.address localhost
```

Then open <http://localhost:8501>. Press **Load example scenarios** for a starter set,
or build your own in the sidebar.

grat is installed from PyPI, pinned in `pyproject.toml`, `uv.lock` and `requirements.txt`
(keep the three in step). To try a local grat checkout instead, run
`uv pip install -e ../earth-genome-grat`.

## Deploy to Streamlit Community Cloud

Point the app at this repository with `app.py` as the main file. Dependencies install from
`uv.lock`, and grat comes from PyPI, so no other repository is needed.

- Parallel runs are capped at 2 processes. To change that, set the `GRAT_MAX_WORKERS`
  environment variable, for example in the app's secrets or settings.
- `saved_scenarios.json` and `.cache/` live on the container's disk. They are shared by
  everyone using the app and are lost when the container restarts. That is fine for a
  demo; real use would need a proper store.

## Files

| File | What it does |
| --- | --- |
| `scenarios.py` | The `Scenario` definition and the levers that turn it into GRAT inputs |
| `engine.py` | Runs scenarios in parallel, caches results in `.cache/`, builds the comparison |
| `geo.py` | Joins field-level results back to the Oak Valley shapefile (on `GRATID`) for the map |
| `app.py` | Streamlit front end |
| `tests/` | Checks that each lever changes the inputs it should |

Saved scenarios are written to `saved_scenarios.json`. Cached runs go in `.cache/`; delete
that folder after changing a lever's logic, or bump `CACHE_VERSION` in `engine.py`.

## Field map

The **Field map** tab draws every site polygon from the Oak Valley shapefile, coloured by its
modelled recharge. You can show recharge per acre, total recharge, or the change against the
baseline. Values are averaged over all years or the dry years, or shown for a single water year.
Hover over a field for its crop, soil, how it takes part and its recharge.

Field-level recharge is summed from the same per-site arrays GRAT's own reports use, and the
fields add up exactly to the annual totals. The joined layer can be downloaded as GeoJSON
(WGS84, with every original attribute) or as CSV.

Basins added by a scenario have no polygon, so they are not drawn on the map.

## Assumptions to confirm

The **Assumptions** tab in the app lists all of them. The ones that matter most:

- Status quo on-farm recharge uptake is a **20% placeholder**. GRAT on its own treats every
  field as taking part.
- Fields join a program **highest RSI first**.
- In-lieu is counted as recharge, but it is also reported separately.
- There are no costs, so ranking is by recharge only.
