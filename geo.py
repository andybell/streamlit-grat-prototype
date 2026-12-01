"""Field-level results joined back to the Oak Valley sites shapefile, for mapping.

The join key is `GRATID` in the shapefile = `grat_id` in the model. Geometry is
read once and reprojected to WGS84 (EPSG:4326) for the web map.
"""

from functools import lru_cache

import geopandas as gpd
import numpy as np
import pandas as pd

from grat.loaders.get_sites import is_in_lieu_eligible

from scenarios import OAK_VALLEY, Scenario, apply_scenario, base_site_rows

TYPES = ("On-farm", "In-lieu", "Basin")

# Sequential blue ramp (reference palette, steps 100 -> 700) for magnitude.
SEQ = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
# Diverging: red (less recharge) <- gray -> blue (more recharge).
DIV = ["#9e2222", "#e34948", "#f4b3b2", "#f0efec", "#9ec5f4", "#3987e5", "#184f95"]
NOT_TAKING_PART = "#e1e0d9"
NOT_BUILT = "#898781"


@lru_cache(maxsize=1)
def fields():
    """Every site polygon in WGS84 with its input attributes, keyed by GRATID."""
    g = gpd.read_file(OAK_VALLEY / "oakvalley.shp").to_crs(4326)
    g["GRATID"] = g["GRATID"].astype("int64")
    return g


def field_status(scn: Scenario):
    """How each shapefile site takes part in a scenario.

    Returns:
        dataframe of GRATID, Status, Crop (after any crop switching)
    """
    rows = {r["grat_id"]: r for r in apply_scenario(scn)[0]}
    out = []
    for base in base_site_rows():
        gid = base["grat_id"]
        r = rows.get(gid)
        if r is None:
            status, crop = f"Not built ({base['projects']})", base["crop"]
        elif r["recharge_type"] == "Basin":
            status, crop = "Basin", r["crop"]
        else:
            ofr = r["crop"] is not None
            il = bool(r["in_lieu_crop"]) and is_in_lieu_eligible(r["in_lieu"])
            status = {
                (True, True): "On-farm + in-lieu",
                (True, False): "On-farm",
                (False, True): "In-lieu",
                (False, False): "Not taking part",
            }[(ofr, il)]
            crop = r["crop"] or base["crop"]
        out.append((int(gid), status, crop))
    return pd.DataFrame(out, columns=["GRATID", "Status", "Crop"])


def summarise_sites(sites: pd.DataFrame, years=None):
    """Average annual recharge per site over `years` (all years when None).

    A site that took no water in a year has a 0 row, so averages are over every year.
    """
    if years is not None:
        sites = sites[sites["Year"].isin(years)]
    out = sites.groupby("grat_id")[list(TYPES)].mean()
    out["Total"] = out.sum(axis=1)
    out.index = out.index.astype("int64")
    return out.rename_axis("GRATID").reset_index()


def joined(scn: Scenario, sites: pd.DataFrame, base_sites: pd.DataFrame | None = None, years=None):
    """The shapefile with this scenario's field-level results joined on.

    Columns added: Status, Crop, On-farm, In-lieu, Basin, Total (AF/yr averages over
    `years`), AF per acre, and, when `base_sites` is given, Change and Change per acre
    against that baseline. Sites the scenario does not model get 0 recharge.
    """
    g = fields().merge(field_status(scn), on="GRATID", how="left")
    g = g.merge(summarise_sites(sites, years), on="GRATID", how="left")
    for c in [*TYPES, "Total"]:
        g[c] = g[c].fillna(0.0)
    g["AF per acre"] = g["Total"] / g["ACRES"].where(g["ACRES"] > 0)
    if base_sites is not None:
        b = summarise_sites(base_sites, years)[["GRATID", "Total"]].rename(columns={"Total": "Baseline total"})
        g = g.merge(b, on="GRATID", how="left")
        g["Baseline total"] = g["Baseline total"].fillna(0.0)
        g["Change"] = g["Total"] - g["Baseline total"]
        g["Change per acre"] = g["Change"] / g["ACRES"].where(g["ACRES"] > 0)
    return g


def _hex_to_rgb(h):
    h = h.lstrip("#")
    return [int(h[i : i + 2], 16) for i in (0, 2, 4)]


def _interp(ramp, t):
    """Colour at position t (0..1) along a ramp, as [r, g, b]."""
    t = float(np.clip(t, 0, 1)) * (len(ramp) - 1)
    i = min(int(t), len(ramp) - 2)
    a, b = np.array(_hex_to_rgb(ramp[i])), np.array(_hex_to_rgb(ramp[i + 1]))
    return [int(v) for v in a + (b - a) * (t - i)]


def colour(g, column, diverging=False):
    """Fill colour [r, g, b, a] per row, and the value range the legend should show.

    Scales stop at the 95th percentile so one large basin does not wash out the fields.
    """
    takes_part = ~g["Status"].str.startswith(("Not taking part", "Not built"))
    vals = g.loc[takes_part, column].dropna()
    if diverging:
        hi = float(vals.abs().quantile(0.95)) if len(vals) else 0.0
        hi = hi or 1.0
        lo = -hi
    else:
        lo, hi = 0.0, float(vals.quantile(0.95)) if len(vals) else 0.0
        hi = hi or 1.0

    def one(row):
        if row["Status"].startswith("Not built"):
            return [*_hex_to_rgb(NOT_BUILT), 60]
        if row["Status"] == "Not taking part" and not (diverging and row[column]):
            return [*_hex_to_rgb(NOT_TAKING_PART), 170]
        v = row[column]
        if pd.isna(v):
            return [*_hex_to_rgb(NOT_TAKING_PART), 170]
        return [*_interp(DIV if diverging else SEQ, (v - lo) / (hi - lo)), 220]

    return g.apply(one, axis=1), (lo, hi)


TOOLTIP_COLUMNS = ["GRATID", "PARCEL", "Status", "Crop", "SAGBI_CLAS", "ACRES", "tt_total", "tt_acre", "tt_change", "fill"]


def polygons(g, columns=TOOLTIP_COLUMNS):
    """One row per polygon ring, with lon/lat coordinate lists, for a pydeck PolygonLayer.

    Only `columns` are kept, as strings or numbers with no NaN, so the payload sent to
    the browser stays small and valid JSON.
    """
    g = g[[*columns, "geometry"]].explode(index_parts=False)
    df = pd.DataFrame(g.drop(columns="geometry"))
    df["coordinates"] = [[list(c[:2]) for c in p.exterior.coords] for p in g.geometry]
    df["ACRES"] = df["ACRES"].round(2)
    for c in ("PARCEL", "Crop", "SAGBI_CLAS", "Status"):
        df[c] = df[c].fillna("–").astype(str)
    return df
