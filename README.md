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
uv run streamlit run app.py
```

Then open <http://localhost:8501>. Press **Load example scenarios** for a starter set,
or build your own in the sidebar.

grat is installed in editable mode from `../earth-genome-grat`.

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
