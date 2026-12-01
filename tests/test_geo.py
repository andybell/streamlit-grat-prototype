import json

import geo
from engine import run_one
from scenarios import Scenario


def test_field_recharge_adds_up_to_annual_totals():
    r = run_one(Scenario(), "pessimistic")
    by_year = r["sites"].groupby("Year")[["On-farm", "In-lieu", "Basin"]].sum()
    annual = r["annual"].set_index("Year")
    assert (by_year["On-farm"] - annual["On-farm"]).abs().max() < 1e-6
    assert (by_year["In-lieu"] - annual["In-lieu"]).abs().max() < 1e-6
    assert (by_year["Basin"] - annual["Basins"]).abs().max() < 1e-6


def test_every_shapefile_site_gets_a_status():
    status = geo.field_status(Scenario())
    assert len(status) == len(geo.fields())
    assert (status["Status"] == "Not built (Lateral M)").sum() == 24


def test_join_keeps_every_polygon_and_maps_cleanly():
    sites = run_one(Scenario(), "pessimistic")["sites"]
    g = geo.joined(Scenario(), sites, sites)
    assert len(g) == len(geo.fields())
    assert g["Change"].abs().max() == 0
    g["fill"], _ = geo.colour(g, "Total")
    g["tt_total"] = g["tt_acre"] = g["tt_change"] = ""
    json.dumps(geo.polygons(g).to_dict("records"), allow_nan=False)
