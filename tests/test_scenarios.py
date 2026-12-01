from scenarios import FALLOW, CropSwitch, NewBasin, Scenario, apply_scenario, base_site_rows


def ids(rows):
    return {r["grat_id"] for r in rows}


def test_status_quo_leaves_out_unbuilt_projects():
    rows, _, _ = apply_scenario(Scenario())
    assert all(r["projects"] is None for r in rows)


def test_building_a_project_adds_its_fields():
    base, _, _ = apply_scenario(Scenario())
    built, _, _ = apply_scenario(Scenario(projects=["Lateral M"]))
    added = [r for r in built if r["grat_id"] not in ids(base)]
    assert added and all(r["projects"] == "Lateral M" for r in added)


def test_more_ofr_uptake_enrols_more_acres():
    _, _, low = apply_scenario(Scenario(ofr_participation_pct=20))
    _, _, high = apply_scenario(Scenario(ofr_participation_pct=40))
    assert high["OFR acres"] > low["OFR acres"]


def test_bottleneck_increase_only_touches_named_bottleneck():
    _, base, _ = apply_scenario(Scenario())
    _, wider, _ = apply_scenario(Scenario(bottleneck_increase_pct={"Canal 4": 50}))
    for b0, b1 in zip(base, wider, strict=True):
        expected = b0["capacity_cfs"] * (1.5 if b0["name"] == "Canal 4" else 1)
        assert b1["capacity_cfs"] == expected


def test_new_basin_is_added_on_its_canal():
    rows, _, _ = apply_scenario(Scenario(new_basins=[NewBasin("B", "Canal 3", capacity_af=300)]))
    basin = next(r for r in rows if r["grat_id"] == "new_basin_0")
    assert basin["recharge_type"] == "Basin"
    assert basin["max_capacity"] == 300
    assert basin["bottleneck_ids"] == "0,3"


def test_fallowed_fields_leave_in_lieu():
    rows, _, enrolment = apply_scenario(Scenario(crop_switches=[CropSwitch("Almonds", FALLOW, 100)]))
    fallowed = [r for r in rows if r["crop"] == FALLOW and r["grat_id"] in {
        b["grat_id"] for b in base_site_rows() if b["crop"] == "Almonds"
    }]
    assert fallowed and all(r["in_lieu_crop"] is None for r in fallowed)
    assert enrolment["Switched acres"] > 0


def test_base_inputs_are_not_modified():
    before = [dict(r) for r in base_site_rows()]
    apply_scenario(Scenario(ofr_participation_pct=100, crop_switches=[CropSwitch("Almonds", FALLOW, 50)]))
    assert [dict(r) for r in base_site_rows()] == before
