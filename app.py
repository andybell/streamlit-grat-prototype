"""GRAT scenario planning — prototype.

Run with:  uv run streamlit run app.py
"""

import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from engine import run_many, summarise
from scenarios import CLIMATES, FALLOW, CropSwitch, NewBasin, Scenario, example_scenarios, options

SAVED = Path(__file__).parent / "saved_scenarios.json"

# Categorical slots from the reference palette (fixed order, validated).
CLIMATE_COLORS = {"optimistic": "#2a78d6", "pessimistic": "#eb6834"}
TYPE_COLORS = {"Canals": "#2a78d6", "Basins": "#eb6834", "In-lieu": "#1baf7a", "On-farm": "#eda100"}
SCENARIO_VS_BASE = {"Baseline": "#2a78d6", "Scenario": "#eb6834"}

st.set_page_config(page_title="GRAT Scenario Planning", layout="wide")
st.markdown(
    "<style>html, body, [class*='css'] {font-family: Aptos, 'Segoe UI', sans-serif;}</style>",
    unsafe_allow_html=True,
)

OPTS = options()


# --------------------------------------------------------------------------- state


def load_saved():
    if SAVED.exists():
        return [Scenario.from_dict(d) for d in json.loads(SAVED.read_text())]
    return [Scenario()]


def save(scenarios):
    SAVED.write_text(json.dumps([s.to_dict() for s in scenarios], indent=2))


if "scenarios" not in st.session_state:
    st.session_state.scenarios = load_saved()


def upsert(scn):
    lst = [s for s in st.session_state.scenarios if s.name != scn.name]
    lst.append(scn)
    st.session_state.scenarios = lst
    save(lst)


DEFAULTS = {
    "b_name": "My scenario",
    "b_projects": [],
    "b_bn_names": [],
    "b_bn_pct": 25,
    "b_basin_scale": 1.0,
    "b_new_basin": False,
    "b_nb_conv": OPTS["conveyances"][0],
    "b_nb_cap": 200.0,
    "b_nb_perc": 8.0,
    "b_nb_acres": 30.0,
    "b_ofr_pct": 20,
    "b_prog_pct": 0,
    "b_prog_crops": [],
    "b_prog_soils": [],
    "b_il_pct": 0,
    "b_switch": False,
    "b_sw_from": "Almonds",
    "b_sw_to": FALLOW,
    "b_sw_pct": 10,
}


def load_into_builder(scn: Scenario):
    """Prefill the builder widgets from a saved scenario."""
    ss = st.session_state
    ss.b_name = scn.name + " (copy)"
    ss.b_projects = list(scn.projects)
    ss.b_bn_names = list(scn.bottleneck_increase_pct)
    ss.b_bn_pct = int(next(iter(scn.bottleneck_increase_pct.values()), 25))
    ss.b_basin_scale = float(scn.basin_scale)
    ss.b_new_basin = bool(scn.new_basins)
    if scn.new_basins:
        nb = scn.new_basins[0]
        ss.b_nb_conv, ss.b_nb_cap, ss.b_nb_perc, ss.b_nb_acres = nb.conveyance, nb.capacity_af, nb.perc_af_per_day, nb.acres
    ss.b_ofr_pct = int(scn.ofr_participation_pct)
    ss.b_prog_pct = int(scn.ofr_program_pct)
    ss.b_prog_crops = list(scn.ofr_program_crops)
    ss.b_prog_soils = list(scn.ofr_program_soils)
    ss.b_il_pct = int(scn.in_lieu_extra_pct)
    ss.b_switch = bool(scn.crop_switches)
    if scn.crop_switches:
        cs = scn.crop_switches[0]
        ss.b_sw_from, ss.b_sw_to, ss.b_sw_pct = cs.from_crop, cs.to_crop, int(cs.pct)


for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)


# --------------------------------------------------------------------------- sidebar: builder

with st.sidebar:
    st.header("Build a scenario")
    st.caption("Every lever changes the model inputs only. GRAT itself is unchanged.")
    st.text_input("Scenario name", key="b_name")

    st.subheader("Infrastructure DWR could sponsor")
    st.multiselect("Build conveyance projects", OPTS["projects"], key="b_projects",
                   help="Adds the fields (and, for Lateral M, Basins A & B) tagged with this project.")
    st.multiselect("Widen canals / laterals", OPTS["bottlenecks"], key="b_bn_names")
    st.slider("Capacity increase for those (%)", 0, 200, key="b_bn_pct", step=5)
    st.slider("Scale existing basins (capacity and percolation)", 0.5, 3.0, key="b_basin_scale", step=0.1)
    st.checkbox("Add a new recharge basin", key="b_new_basin")
    if st.session_state.b_new_basin:
        st.selectbox("Served by", OPTS["conveyances"], key="b_nb_conv")
        c1, c2, c3 = st.columns(3)
        c1.number_input("Capacity (AF)", 10.0, 5000.0, key="b_nb_cap", step=10.0)
        c2.number_input("Perc (AF/day)", 0.5, 200.0, key="b_nb_perc", step=0.5)
        c3.number_input("Acres", 1.0, 1000.0, key="b_nb_acres", step=1.0)

    st.subheader("Farmer programs DWR could fund")
    st.slider("On-farm recharge uptake (% of OFR-capable acres)", 0, 100, key="b_ofr_pct", step=5,
              help="Status quo placeholder is 20%. Highest-RSI fields join first.")
    st.slider("Targeted OFR drive (% of remaining target acres)", 0, 100, key="b_prog_pct", step=5)
    if st.session_state.b_prog_pct:
        st.multiselect("Target crops (blank = all)", OPTS["field_crops"], key="b_prog_crops")
        st.multiselect("Target soils (blank = all)", OPTS["soils"], key="b_prog_soils")
    st.slider("New in-lieu enrolment (% of capable acres not yet enrolled)", 0, 100, key="b_il_pct", step=5)
    st.checkbox("Crop switching / fallowing", key="b_switch")
    if st.session_state.b_switch:
        c1, c2 = st.columns(2)
        c1.selectbox("From", OPTS["field_crops"], key="b_sw_from")
        c2.selectbox("To", OPTS["ofr_crops"], key="b_sw_to")
        st.slider("% of that crop's acreage", 0, 100, key="b_sw_pct", step=5)

    if st.button("Run and add scenario", type="primary", use_container_width=True):
        ss = st.session_state
        scn = Scenario(
            name=ss.b_name.strip() or "Unnamed",
            projects=list(ss.b_projects),
            bottleneck_increase_pct={n: float(ss.b_bn_pct) for n in ss.b_bn_names},
            basin_scale=float(ss.b_basin_scale),
            new_basins=[NewBasin(f"New basin ({ss.b_nb_conv})", ss.b_nb_conv, ss.b_nb_cap, ss.b_nb_perc, ss.b_nb_acres)]
            if ss.b_new_basin
            else [],
            ofr_participation_pct=float(ss.b_ofr_pct),
            ofr_program_pct=float(ss.b_prog_pct),
            ofr_program_crops=list(ss.b_prog_crops) if ss.b_prog_pct else [],
            ofr_program_soils=list(ss.b_prog_soils) if ss.b_prog_pct else [],
            in_lieu_extra_pct=float(ss.b_il_pct),
            crop_switches=[CropSwitch(ss.b_sw_from, ss.b_sw_to, float(ss.b_sw_pct))] if ss.b_switch else [],
        )
        with st.spinner(f"Running {scn.name} under both climates…"):
            run_many([scn])
        upsert(scn)
        st.success(f"Added {scn.name}")


# --------------------------------------------------------------------------- main

st.title("GRAT scenario planning")
st.caption(
    "Prototype on the **synthetic Oak Valley** sample data. Not real hydrology, crops or parcels. "
    "Recharge only; no costs. Each scenario runs every water year 1969–2018 under the optimistic and "
    "pessimistic WAFR/precipitation inputs and is compared with the baseline."
)

scenarios = st.session_state.scenarios
names = [s.name for s in scenarios]

c1, c2, c3 = st.columns([2, 1, 1])
baseline = c1.selectbox("Baseline", names, index=names.index("Status quo") if "Status quo" in names else 0)
if c2.button("Load example scenarios", use_container_width=True):
    with st.spinner("Running the example scenarios (about 20 s the first time)…"):
        run_many(example_scenarios())
    for s in example_scenarios():
        upsert(s)
    st.rerun()
if c3.button("Reset to status quo only", use_container_width=True):
    st.session_state.scenarios = [Scenario()]
    save(st.session_state.scenarios)
    st.rerun()

with st.spinner("Running scenarios not yet cached…"):
    results = run_many(scenarios)
summary = summarise(results, baseline)

tab_compare, tab_detail, tab_notes = st.tabs(["Compare scenarios", "Scenario detail", "Assumptions"])

# --------------------------------------------------------------------------- compare

with tab_compare:
    if len(scenarios) < 2:
        st.info("Only the baseline is loaded. Build a scenario in the sidebar or press **Load example scenarios**.")
    order = (
        summary[summary.Climate == "optimistic"].sort_values("Δ Avg recharge (AF/yr)", ascending=False)["Scenario"].tolist()
    )

    def delta_bar(col, title):
        data = summary[summary.Scenario != baseline]
        return (
            alt.Chart(data, title=title)
            .mark_bar(cornerRadiusEnd=4, height={"band": 0.8})
            .encode(
                y=alt.Y("Scenario:N", sort=order, title=None, axis=alt.Axis(labelLimit=320)),
                yOffset=alt.YOffset("Climate:N", sort=list(CLIMATES)),
                x=alt.X(f"{col}:Q", title="AF per year vs baseline"),
                color=alt.Color(
                    "Climate:N",
                    scale=alt.Scale(domain=list(CLIMATE_COLORS), range=list(CLIMATE_COLORS.values())),
                    legend=alt.Legend(orient="top", title=None),
                ),
                tooltip=["Scenario", "Climate", alt.Tooltip(f"{col}:Q", format=",.0f"),
                         alt.Tooltip("Δ recharge %:Q", format="+.1f", title="Δ %")],
            )
            .properties(height=alt.Step(14))
        )

    st.subheader("Added recharge vs baseline")
    st.altair_chart(delta_bar("Δ Avg recharge (AF/yr)", "Average annual recharge, change vs baseline"),
                    use_container_width=True)
    st.caption("Bar chart: change in average annual recharge (AF/yr) for each scenario, one bar per climate. "
               "The same numbers are in the table below.")
    st.altair_chart(delta_bar("Δ Dry-year avg recharge (AF/yr)", "Dry years only (driest quarter of years by WAFR)"),
                    use_container_width=True)
    st.caption("Bar chart: change in dry-year average recharge. Most levers add little in dry years because "
               "there is little water available for recharge to move.")

    st.subheader("Table")
    climate_pick = st.radio("Climate", ["both", *CLIMATES], horizontal=True, key="tbl_climate")
    tbl = summary if climate_pick == "both" else summary[summary.Climate == climate_pick]
    cols = [
        "Scenario", "Climate", "Avg recharge (AF/yr)", "Δ Avg recharge (AF/yr)", "Δ recharge %",
        "Dry-year avg recharge (AF/yr)", "Δ Dry-year avg recharge (AF/yr)", "Avg direct recharge (AF/yr)",
        "Avg in-lieu (AF/yr)", "Avg unused WAFR (AF/yr)", "Bottleneck-full days/yr",
        "OFR acres", "In-lieu acres", "Switched acres", "Basin capacity (AF)",
    ]
    st.dataframe(
        tbl[cols].sort_values(["Climate", "Δ Avg recharge (AF/yr)"], ascending=[True, False]),
        hide_index=True,
        use_container_width=True,
        column_config={c: st.column_config.NumberColumn(format="%.0f") for c in cols[2:] if c != "Δ recharge %"}
        | {"Δ recharge %": st.column_config.NumberColumn(format="%+.1f%%")},
    )
    st.download_button("Download table (CSV)", tbl[cols].to_csv(index=False), "grat_scenarios.csv", "text/csv")

# --------------------------------------------------------------------------- detail

with tab_detail:
    c1, c2 = st.columns([2, 1])
    pick = c1.selectbox("Scenario", [n for n in names if n != baseline] or names)
    climate = c2.radio("Climate", CLIMATES, horizontal=True, key="detail_climate")
    scn = next(s for s in scenarios if s.name == pick)
    if st.button("Load this scenario into the builder"):
        load_into_builder(scn)
        st.rerun()

    a_s = results[(pick, climate)]["annual"].assign(Run="Scenario")
    a_b = results[(baseline, climate)]["annual"].assign(Run="Baseline")
    both = pd.concat([a_b, a_s])

    line = (
        alt.Chart(both, title=f"Annual recharge, {climate} climate")
        .mark_line(strokeWidth=2)
        .encode(
            x=alt.X("Year:O", axis=alt.Axis(labelAngle=0, values=list(range(1970, 2019, 5)))),
            y=alt.Y("Total recharge:Q", title="AF"),
            color=alt.Color("Run:N", scale=alt.Scale(domain=list(SCENARIO_VS_BASE), range=list(SCENARIO_VS_BASE.values())),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=["Year", "Run", alt.Tooltip("Total recharge:Q", format=",.0f")],
        )
    )
    st.altair_chart(line, use_container_width=True)
    st.caption("Line chart: total recharge per water year for the scenario and the baseline.")

    left, right = st.columns(2)
    types = ["Canals", "Basins", "In-lieu", "On-farm"]
    by_type = both.groupby("Run")[types].mean().reset_index().melt("Run", var_name="Type", value_name="AF/yr")
    left.altair_chart(
        alt.Chart(by_type, title="Average recharge by type")
        .mark_bar()
        .encode(
            x=alt.X("Run:N", title=None, sort=["Baseline", "Scenario"], axis=alt.Axis(labelAngle=0)),
            y=alt.Y("AF/yr:Q", stack=True),
            color=alt.Color("Type:N", scale=alt.Scale(domain=types, range=[TYPE_COLORS[t] for t in types]),
                            legend=alt.Legend(orient="top", title=None)),
            order=alt.Order("Type:N"),
            tooltip=["Run", "Type", alt.Tooltip("AF/yr:Q", format=",.0f")],
        ),
        use_container_width=True,
    )

    bd = pd.concat(
        [
            results[(baseline, climate)]["bottleneck_days"].drop(columns="Year").mean().rename("Baseline"),
            results[(pick, climate)]["bottleneck_days"].drop(columns="Year").mean().rename("Scenario"),
        ],
        axis=1,
    ).reset_index(names="Bottleneck").melt("Bottleneck", var_name="Run", value_name="Days/yr")
    right.altair_chart(
        alt.Chart(bd, title="Days per year a canal ran at full capacity")
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            y=alt.Y("Bottleneck:N", sort=OPTS["bottlenecks"], title=None),
            yOffset=alt.YOffset("Run:N", sort=["Baseline", "Scenario"]),
            x=alt.X("Days/yr:Q"),
            color=alt.Color("Run:N", scale=alt.Scale(domain=list(SCENARIO_VS_BASE), range=list(SCENARIO_VS_BASE.values())),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=["Bottleneck", "Run", alt.Tooltip("Days/yr:Q", format=".1f")],
        ),
        use_container_width=True,
    )
    st.caption("Left: average recharge by type, baseline and scenario. Right: average days per year each "
               "canal or lateral had no capacity left. Canals that are often full are the candidates to widen.")

    with st.expander("Scenario levers"):
        st.json(scn.to_dict())
    with st.expander("Annual results (table)"):
        st.dataframe(a_s.drop(columns="Run"), hide_index=True, use_container_width=True)

# --------------------------------------------------------------------------- notes

with tab_notes:
    st.markdown(
        """
### How a scenario is built
Every lever edits **copies of the inputs** (site attributes and bottleneck capacities) and then
runs the unchanged GRAT model through `start_analysis`. Annual figures come from GRAT's own
`annual_summary_recharge` report.

### Prototype assumptions (to confirm with DWR)
- **Status quo on-farm recharge uptake is 20%** of OFR-capable acreage. This is a placeholder.
  GRAT on its own treats every field in the layer as taking part, which is a ceiling.
- **Which fields join first:** the highest recharge suitability index (RSI) first, then larger fields.
- **In-lieu:** the 104 fields flagged `IN_LIEU = Y` are enrolled in the status quo. New enrolment
  draws on fields whose in-lieu crop is in the in-lieu calendar for their ET region.
- **Crop switching:** switched fields take on-farm recharge under the new crop's calendar.
  Switching to Fallow removes the field from in-lieu.
- **Projects:** fields tagged in `PROJECTS` are left out unless that project is built.
  Lateral M includes Basins A and B.
- **New basins:** they take the bottlenecks, WAFR sources and precipitation grid most common
  among fields on the chosen canal. They get top priority (highest RSI, RMA 1).
- **Dry years:** the driest quarter of water years by total WAFR under each climate.
- **In-lieu counts as recharge.** It is reported separately as well, because it is avoided
  pumping rather than water reaching the aquifer.
- **No costs.** Ranking is by recharge only.
"""
    )
