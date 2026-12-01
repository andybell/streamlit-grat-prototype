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
| `app.py` | Streamlit front end |
| `tests/` | Checks that each lever changes the inputs it should |

Saved scenarios are written to `saved_scenarios.json`. Cached runs go in `.cache/`; delete
that folder after changing a lever's logic, or bump `CACHE_VERSION` in `engine.py`.

## Assumptions to confirm

The **Assumptions** tab in the app lists all of them. The ones that matter most:

- Status quo on-farm recharge uptake is a **20% placeholder**. GRAT on its own treats every
  field as taking part.
- Fields join a program **highest RSI first**.
- In-lieu is counted as recharge, but it is also reported separately.
- There are no costs, so ranking is by recharge only.
