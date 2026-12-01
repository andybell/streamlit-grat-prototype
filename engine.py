"""Runs scenarios through GRAT and compares them with a baseline.

Runs go through grat's public seams only: `start_analysis` drives the years and
`report_picker` builds the `annual_summary_recharge` report in memory, so the
numbers here are the same ones GRAT's own report would hold.

Every (scenario, climate) result is cached on disk under `.cache/`, keyed by the
scenario's levers, so a scenario is only ever run once.
"""

import hashlib
import json
import logging
import os
import pickle
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from grat.model.bottlenecks import bottleneck_capacity_logger
from grat.model.engine import start_analysis
from grat.reports.selector import report_picker

from scenarios import CLIMATES, Scenario, build_model_inputs, climate_inputs

CACHE_DIR = Path(__file__).parent / ".cache"
CACHE_VERSION = 2  # bump when the levers or the metrics change meaning
MAX_WORKERS = int(os.environ.get("GRAT_MAX_WORKERS", 2))
GRAT_VERSION = version("grat")

RECHARGE_COLUMNS = {
    "Total Recharge (AF) Canals": "Canals",
    "Total Recharge (AF) Basins": "Basins",
    "Total Recharge (AF) In-Lieu": "In-lieu",
    "Total Recharge (AF) On Farm": "On-farm",
}

logging.getLogger("grat").setLevel(logging.ERROR)


def _cache_path(scn: Scenario, climate: str):
    key = json.dumps({"v": CACHE_VERSION, "grat": GRAT_VERSION, "climate": climate, "levers": scn.model_key()}, sort_keys=True)
    return CACHE_DIR / f"{hashlib.sha1(key.encode()).hexdigest()[:16]}.pkl"


def site_recharge(year, sites):
    """Recharge (AF) for each field and basin in one water year. Canals are skipped."""
    rows = []
    for site in sites:
        if site.recharge_type == "Canal":
            continue
        if site.recharge_type == "Basin":
            rows.append((year, site.grat_id, 0.0, 0.0, float(site.daily_recharge_volumes.sum())))
        else:
            ofr = float(site.ofr_daily_recharge_volumes.sum())
            il = float(site.in_lieu_daily_recharge_volumes.sum())
            rows.append((year, site.grat_id, ofr, il, 0.0))
    return rows


def run_one(scn: Scenario, climate: str, use_cache=True):
    """Runs one scenario under one climate, every water year.

    Returns:
        dict with
        - "annual": one row per water year: recharge by type, unused and total WAFR
        - "bottleneck_days": one row per water year, one column per bottleneck name,
          counting days the bottleneck's capacity was fully used
        - "enrolment": acreage taking part (see `scenarios.apply_scenario`)
        - "sites": one row per (water year, field or basin): recharge in AF by type,
          summed from the same per-site arrays GRAT's own reports use
    """
    path = _cache_path(scn, climate)
    if use_cache and path.exists():
        return pickle.loads(path.read_bytes())

    inputs = build_model_inputs(scn, climate)
    enrolment = inputs.pop("enrolment")
    names = {b.bottleneck_id: b.name for b in inputs["raw_bottlenecks"]}
    annual, bottleneck_days, site_rows = [], [], []

    def on_year(year, sites, raw_wafr, wafr, bottlenecks, transfer_limits):
        built = report_picker(["annual_summary_recharge"], None, year, sites, raw_wafr, wafr, bottlenecks)
        annual.append(built["annual_summary_recharge"])
        counts = dict.fromkeys(names.values(), 0)
        for day in bottleneck_capacity_logger(bottlenecks):
            for bid in set(day):
                counts[names[bid]] += 1
        bottleneck_days.append({"Year": year, **counts})
        site_rows.extend(site_recharge(year, sites))

    start_analysis(on_year=on_year, rma_sort=True, **inputs)

    df = pd.concat(annual, ignore_index=True).rename(columns=RECHARGE_COLUMNS)
    df = df.rename(columns={"Total Unused WAFR (AF)": "Unused WAFR", "Total WAFR (AF)": "Total WAFR"})
    df["Total recharge"] = df[list(RECHARGE_COLUMNS.values())].sum(axis=1)
    df["Direct recharge"] = df["Total recharge"] - df["In-lieu"]
    keep = ["Year", *RECHARGE_COLUMNS.values(), "Direct recharge", "Total recharge", "Unused WAFR", "Total WAFR"]
    result = {
        "annual": df[keep],
        "bottleneck_days": pd.DataFrame(bottleneck_days),
        "enrolment": enrolment,
        "sites": pd.DataFrame(site_rows, columns=["Year", "grat_id", "On-farm", "In-lieu", "Basin"]),
    }
    CACHE_DIR.mkdir(exist_ok=True)
    path.write_bytes(pickle.dumps(result))
    return result


def _run_in_subprocess(scn: Scenario, climate: str):
    """Runs one job in a fresh Python process, which writes the result to the cache.

    A plain subprocess rather than multiprocessing: under Streamlit, multiprocessing
    workers re-import the app script on start-up (spawn/forkserver) and break.
    """
    subprocess.run(
        [sys.executable, str(Path(__file__)), json.dumps(scn.to_dict()), climate],
        cwd=Path(__file__).parent,
        check=True,
        capture_output=True,
        text=True,
    )


def run_many(scenarios, climates=CLIMATES, max_workers=None):
    """Runs every scenario under every climate, in parallel processes.

    Returns:
        {(scenario name, climate): result}
    """
    jobs = [(s, c) for s in scenarios for c in climates]
    todo = [(s, c) for s, c in jobs if not _cache_path(s, c).exists()]
    if len(todo) == 1:
        run_one(*todo[0])
    elif todo:
        # capped: hosted containers can report many CPUs but have little memory
        workers = max_workers or max(1, min(len(todo), (os.cpu_count() or 2) - 1, MAX_WORKERS))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(lambda job: _run_in_subprocess(*job), todo))
    return {(s.name, c): run_one(s, c) for s, c in jobs}


@lru_cache(maxsize=4)
def dry_years(climate, quantile=0.25):
    """Water years in the driest quartile by total WAFR. A prototype definition."""
    wafr, _ = climate_inputs(climate)
    totals = pd.Series({y: float(sum(sum(v) for v in src.values())) for y, src in wafr.items()})
    return set(totals[totals <= totals.quantile(quantile)].index)


def summarise(results, baseline_name):
    """One row per (scenario, climate) with headline metrics and change vs baseline."""
    rows = []
    for (name, climate), r in results.items():
        a = r["annual"]
        dry = a[a["Year"].isin(dry_years(climate))]
        rows.append(
            {
                "Scenario": name,
                "Climate": climate,
                "Avg recharge (AF/yr)": a["Total recharge"].mean(),
                "Avg direct recharge (AF/yr)": a["Direct recharge"].mean(),
                "Avg in-lieu (AF/yr)": a["In-lieu"].mean(),
                "Dry-year avg recharge (AF/yr)": dry["Total recharge"].mean(),
                "Avg unused WAFR (AF/yr)": a["Unused WAFR"].mean(),
                "Bottleneck-full days/yr": r["bottleneck_days"].drop(columns="Year").sum(axis=1).mean(),
                **r["enrolment"],
            }
        )
    df = pd.DataFrame(rows)
    base = df[df["Scenario"] == baseline_name].set_index("Climate")
    for col in ["Avg recharge (AF/yr)", "Dry-year avg recharge (AF/yr)", "Avg unused WAFR (AF/yr)"]:
        df[f"Δ {col}"] = df[col] - df["Climate"].map(base[col])
    df["Δ recharge %"] = 100 * df["Δ Avg recharge (AF/yr)"] / df["Climate"].map(base["Avg recharge (AF/yr)"])
    return df


if __name__ == "__main__":
    # worker entry point used by run_many: python engine.py '<scenario json>' <climate>
    run_one(Scenario.from_dict(json.loads(sys.argv[1])), sys.argv[2])
