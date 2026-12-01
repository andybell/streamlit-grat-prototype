"""Scenario levers for GRAT, applied to the Oak Valley sample inputs.

A scenario is a plain description of what changes against the status quo. It never
touches the grat package: every lever edits copies of the *inputs* (site attribute
rows and bottleneck rows) before they are handed to grat's own loaders and model.

Levers
------
Infrastructure (projects DWR could sponsor):
    - `projects`: build the conveyance projects already tagged in the data
      (`PROJECTS` field: "Yolo Creek Extension", "Lateral M").
    - `bottleneck_increase_pct`: widen a canal or lateral, by bottleneck name.
    - `basin_scale`: scale the capacity and percolation rate of existing basins.
    - `new_basins`: add a recharge basin served by an existing conveyance.

Farmer behaviour (programs DWR could fund):
    - `ofr_participation_pct`: share of OFR-capable acreage taking on-farm recharge.
    - `ofr_program_pct` + `ofr_program_crops` / `ofr_program_soils`: an extra,
      targeted enrolment drive among fields not already taking part.
    - `in_lieu_extra_pct`: share of not-yet-enrolled, in-lieu-capable acreage that
      starts taking surface water in lieu of pumping.
    - `crop_switches`: move a share of one crop's acreage to another crop or to
      fallow. Switched fields are assumed to take on-farm recharge.

Which fields join first: every lever that picks fields picks the highest recharge
suitability index (RSI) first, then larger fields. This is a prototype assumption
(the best candidates are the first to sign up), not observed behaviour.
"""

import copy
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

import pandas as pd

from grat.loaders.get_bottlenecks import unpack_bottlenecks
from grat.loaders.get_canals import load_canals
from grat.loaders.get_ccc import (
    ccc_valid_crops,
    ccc_valid_soil_types,
    get_crop_calendar,
    get_il_crop_calendar,
)
from grat.loaders.get_precip import get_precip
from grat.loaders.get_sites import build_sites, drop_invalid_sites, is_in_lieu_eligible, load_sites
from grat.loaders.get_wafr import load_wafr
from grat.model.sorters import sort_sites

OAK_VALLEY = Path(str(files("grat.datasets") / "OakValley"))

CLIMATES = ("optimistic", "pessimistic")

# Same renaming as the grat walkthrough notebook, plus CONVEYANCE so new basins can
# be attached to a named canal. Extra keys are ignored by the site classes.
ATTRIBUTE_RENAMER = {
    "GRATID": "grat_id",
    "R_TYPE": "recharge_type",
    "ACRES": "acres",
    "CROP_OFR": "crop",
    "CROP_IL": "in_lieu_crop",
    "IN_LIEU": "in_lieu",
    "WAFRSOURCE": "wafr_sources_primary",
    "WAFRSOUR_1": "wafr_sources_secondary",
    "BOTTLENECK": "bottleneck_ids",
    "SAGBI_CLAS": "soil_type",
    "PRECIP_IDX": "precip_grid",
    "BASIN_CAP": "max_capacity",
    "BASIN_PERC": "perc_rate",
    "CFS_LIMIT": "cfs_limit",
    "RSI": "rsi",
    "RMA": "rma",
    "ET_Region": "region_number",
    "DISTRICT": "district",
    "SUBBASIN": "subbasin",
    "WATERSHED": "watershed",
    "AGENCY": "agency",
    "PROJECTS": "projects",
    "CONVEYAN_1": "conveyance",
}

FALLOW = "Fallow"


@dataclass
class NewBasin:
    """A recharge basin that does not exist yet."""

    name: str
    conveyance: str
    capacity_af: float = 100.0
    perc_af_per_day: float = 5.0
    acres: float = 20.0


@dataclass
class CropSwitch:
    """Move `pct` percent of `from_crop` acreage to `to_crop`."""

    from_crop: str
    to_crop: str = FALLOW
    pct: float = 10.0


@dataclass
class Scenario:
    """Everything that differs from the raw Oak Valley inputs.

    The defaults are the prototype's *status quo*. `ofr_participation_pct` = 20 is a
    placeholder: GRAT itself assumes every field in the layer takes part, which is
    a ceiling, not today's uptake.
    """

    name: str = "Status quo"
    # infrastructure
    projects: list[str] = field(default_factory=list)
    bottleneck_increase_pct: dict[str, float] = field(default_factory=dict)
    basin_scale: float = 1.0
    new_basins: list[NewBasin] = field(default_factory=list)
    # farmer behaviour
    ofr_participation_pct: float = 20.0
    ofr_program_pct: float = 0.0
    ofr_program_crops: list[str] = field(default_factory=list)
    ofr_program_soils: list[str] = field(default_factory=list)
    in_lieu_extra_pct: float = 0.0
    crop_switches: list[CropSwitch] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        d["new_basins"] = [NewBasin(**b) for b in d.get("new_basins", [])]
        d["crop_switches"] = [CropSwitch(**c) for c in d.get("crop_switches", [])]
        return cls(**d)

    def model_key(self):
        """The scenario minus its name: two scenarios with the same levers share a run."""
        d = self.to_dict()
        d.pop("name")
        return d


# --------------------------------------------------------------------------- inputs


@lru_cache(maxsize=1)
def base_site_rows():
    return tuple(load_sites(OAK_VALLEY / "oakvalley.shp", attribute_renamer=ATTRIBUTE_RENAMER))


@lru_cache(maxsize=1)
def base_bottleneck_rows():
    return tuple(pd.read_csv(OAK_VALLEY / "bottlenecks.csv").to_dict("records"))


@lru_cache(maxsize=1)
def crop_calendars():
    return get_crop_calendar(OAK_VALLEY / "CCC_ofr.csv"), get_il_crop_calendar(OAK_VALLEY / "CCC_inlieu.csv")


@lru_cache(maxsize=2)
def climate_inputs(climate):
    if climate not in CLIMATES:
        raise ValueError(f"unknown climate {climate!r}")
    return load_wafr(OAK_VALLEY / f"WAFR_{climate}.csv"), get_precip(OAK_VALLEY / f"Precip_{climate}.csv")


def options():
    """Choices the app offers, read from the data."""
    rows = base_site_rows()
    farms = [r for r in rows if r["recharge_type"] == "OFR"]
    ccc, _ = crop_calendars()
    return {
        "projects": sorted({r["projects"] for r in rows if r["projects"]}),
        "bottlenecks": [b["name"] for b in base_bottleneck_rows()],
        "conveyances": sorted({r["conveyance"] for r in farms if r["conveyance"]}),
        "field_crops": sorted({r["crop"] for r in farms if r["crop"]}),
        "ofr_crops": sorted(c for c in ccc if not c.startswith("Shorebird")),
        "soils": ["Very Poor", "Poor", "Moderately Poor", "Moderately Good", "Good", "Excellent"],
    }


# --------------------------------------------------------------------------- levers


def _best_first(rows):
    return sorted(rows, key=lambda r: (-(r["rsi"] or 0), -(r["acres"] or 0), r["grat_id"]))


def _take_acreage(rows, pct):
    """The best-first rows that make up `pct` percent of the rows' total acreage."""
    target = sum(r["acres"] or 0 for r in rows) * pct / 100
    picked = []
    for r in _best_first(rows):
        if target <= 0:
            break
        picked.append(r)
        target -= r["acres"] or 0
    return picked


def _il_valid(crop, region):
    _, ccc_il = crop_calendars()
    return crop in ccc_il and str(region) in ccc_il[crop]


def _bottleneck_for(conveyance, rows):
    """Bottleneck ids, sources and precip grid most fields on a conveyance use."""
    on_it = [r for r in rows if r.get("conveyance") == conveyance and r["recharge_type"] == "OFR"]
    if not on_it:
        raise ValueError(f"no fields on conveyance {conveyance!r}")
    df = pd.DataFrame(on_it).fillna("")
    keys = ["bottleneck_ids", "wafr_sources_primary", "wafr_sources_secondary", "precip_grid", "region_number"]
    top = df.groupby(keys).size().idxmax()
    return {k: (v if v != "" else None) for k, v in zip(keys, top, strict=True)}


def apply_scenario(scn: Scenario):
    """Site and bottleneck rows for a scenario. The base inputs are not modified.

    Returns:
        (site_rows, bottleneck_rows, enrolment) where enrolment summarises acreage
        taking part, for display.
    """
    rows = [dict(r) for r in base_site_rows()]

    # 1. conveyance projects: fields on an unbuilt project are left out
    rows = [r for r in rows if r["projects"] is None or r["projects"] in scn.projects]

    farms = [r for r in rows if r["recharge_type"] == "OFR"]
    ofr_capable = [r for r in farms if r["crop"] is not None]

    # 2. crop switching (switched fields are enrolled in OFR below)
    switched_ids = set()
    for cs in scn.crop_switches:
        pool = [r for r in ofr_capable if r["crop"] == cs.from_crop and r["grat_id"] not in switched_ids]
        for r in _take_acreage(pool, cs.pct):
            r["crop"] = cs.to_crop
            if cs.to_crop == FALLOW or not _il_valid(cs.to_crop, r["region_number"]):
                r["in_lieu_crop"] = None
                r["in_lieu"] = None
            else:
                r["in_lieu_crop"] = cs.to_crop
            switched_ids.add(r["grat_id"])

    # 3. on-farm recharge participation: status quo share, then a targeted drive
    enrolled = {r["grat_id"] for r in _take_acreage(ofr_capable, scn.ofr_participation_pct)} | switched_ids
    if scn.ofr_program_pct > 0:
        target = [
            r
            for r in ofr_capable
            if r["grat_id"] not in enrolled
            and (not scn.ofr_program_crops or r["crop"] in scn.ofr_program_crops)
            and (not scn.ofr_program_soils or r["soil_type"] in scn.ofr_program_soils)
        ]
        enrolled |= {r["grat_id"] for r in _take_acreage(target, scn.ofr_program_pct)}
    for r in ofr_capable:
        if r["grat_id"] not in enrolled:
            r["crop"] = None  # stays in the model only if it does in-lieu

    # 4. in-lieu: enrol a share of the capable fields not already flagged
    il_capable = [
        r
        for r in farms
        if r["in_lieu_crop"] and not is_in_lieu_eligible(r["in_lieu"]) and _il_valid(r["in_lieu_crop"], r["region_number"])
    ]
    for r in _take_acreage(il_capable, scn.in_lieu_extra_pct):
        r["in_lieu"] = "Y"

    # 5. basins
    for r in rows:
        if r["recharge_type"] == "Basin":
            r["max_capacity"] = (r["max_capacity"] or 0) * scn.basin_scale
            r["perc_rate"] = (r["perc_rate"] or 0) * scn.basin_scale
    top_rsi = max((r["rsi"] or 0) for r in rows)
    for i, nb in enumerate(scn.new_basins):
        link = _bottleneck_for(nb.conveyance, rows)
        template = next(r for r in rows if r["recharge_type"] == "OFR")
        rows.append(
            {
                **{k: template[k] for k in ("district", "subbasin", "watershed", "agency")},
                **link,
                "grat_id": f"new_basin_{i}",
                "recharge_type": "Basin",
                "crop": nb.name,
                "in_lieu_crop": None,
                "in_lieu": None,
                "acres": nb.acres,
                "max_capacity": nb.capacity_af,
                "perc_rate": nb.perc_af_per_day,
                "rsi": top_rsi,  # a sponsored basin is assumed to get priority
                "rma": 1,
                "projects": None,
                "conveyance": nb.conveyance,
                "soil_type": None,
                "cfs_limit": None,
            }
        )

    # 6. bottlenecks
    bottlenecks = [dict(b) for b in base_bottleneck_rows()]
    for b in bottlenecks:
        pct = scn.bottleneck_increase_pct.get(b["name"], 0)
        b["capacity_cfs"] *= 1 + pct / 100
        b["capacity_irr_cfs"] *= 1 + pct / 100

    enrolment = {
        "OFR acres": sum(r["acres"] for r in ofr_capable if r["grat_id"] in enrolled),
        "In-lieu acres": sum(
            r["acres"] for r in farms if r["in_lieu_crop"] and is_in_lieu_eligible(r["in_lieu"])
        ),
        "Switched acres": sum(r["acres"] for r in ofr_capable if r["grat_id"] in switched_ids),
        "Basin capacity (AF)": sum(r["max_capacity"] or 0 for r in rows if r["recharge_type"] == "Basin"),
    }
    return rows, bottlenecks, enrolment


def build_model_inputs(scn: Scenario, climate: str):
    """Everything `grat.model.engine.start_analysis` needs, built with grat's own loaders."""
    rows, bottleneck_rows, enrolment = apply_scenario(scn)
    ccc, ccc_il = crop_calendars()
    ccc = copy.deepcopy(ccc)
    wafr, precip = climate_inputs(climate)

    sites = drop_invalid_sites(
        build_sites(rows),
        valid_crop_list=ccc_valid_crops(ccc),
        valid_il_crop_list=ccc_valid_crops(ccc_il),
        valid_soil_types=ccc_valid_soil_types(ccc),
    )
    canals = load_canals(OAK_VALLEY / "canals.csv")
    sites = sort_sites(canals + sites, sort_rule="RMA")
    return {
        "raw_sites": sites,
        "raw_wafr": wafr,
        "raw_bottlenecks": unpack_bottlenecks(bottleneck_rows),
        "crop_calendar": ccc,
        "precip": precip,
        "crop_calendar_in_lieu": ccc_il,
        "enrolment": enrolment,
    }


# --------------------------------------------------------------------------- examples


def example_scenarios():
    """A starter set, one lever at a time plus a combined package."""
    sq = Scenario()
    return [
        sq,
        Scenario(name="Build Yolo Creek Extension", projects=["Yolo Creek Extension"]),
        Scenario(name="Build Lateral M (incl. Basins A & B)", projects=["Lateral M"]),
        Scenario(name="Widen Main Canal +25%", bottleneck_increase_pct={"Main Canal": 25}),
        Scenario(
            name="New 300 AF basin on Canal 3",
            new_basins=[NewBasin(name="New Basin C3", conveyance="Canal 3", capacity_af=300, perc_af_per_day=10, acres=40)],
        ),
        Scenario(name="OFR uptake 20% -> 40%", ofr_participation_pct=40),
        Scenario(
            name="OFR drive: almonds on Good/Excellent soil (50%)",
            ofr_program_pct=50,
            ofr_program_crops=["Almonds"],
            ofr_program_soils=["Good", "Excellent"],
        ),
        Scenario(name="In-lieu +25% of capable acreage", in_lieu_extra_pct=25),
        Scenario(name="Fallow 10% of almonds", crop_switches=[CropSwitch("Almonds", FALLOW, 10)]),
    ]
