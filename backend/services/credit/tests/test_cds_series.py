"""SPFI quarterly contracts, configurable benchmarks and compatibility with stored CDS curves."""
from datetime import date, datetime, timezone
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pydantic import ValidationError

from cds_common.auth import Principal, Role
from cds_common.errors import Forbidden
from credit_service.cds.api import CdsSettingsIn
from credit_service.cds.application import CdsApp, series_result
from credit_service.cds.calendar import BusinessCalendar, WEEKDAYS_ONLY
from credit_service.cds.curve import CurveInputs, build, series_dates
from credit_service.cds.export_xlsx import build_curve
from credit_service.cds.isda import SPFI, DiscountCurve, HazardCurve, anchor_cds_date, standard_maturity
from credit_service.cds.trades import TradeApp
from credit_service.models import CdsEntity, CdsHistory
from credit_service.public_api import CdsCurveOut, curve_out

T = date(2026, 12, 23)
TENORS = ["6M", "1Y", "2Y", "3Y", "4Y", "5Y"]


def snapshot(roll="semiannual", tenors=TENORS, max_tenor="5Y"):
    bond = HazardCurve(T, [1., 7.], [.014, .024])
    dc = DiscountCurve.flat(T, .14, years=8)
    result = build(CurveInputs(T, bond, dc, .4, .4, tenors, .01, [.01, .05], {"1Y": 4.}, SPFI, WEEKDAYS_ONLY,
                               roll=roll, exchange_code="FEES", max_tenor=max_tenor))
    inputs = {
        "conventions": {"name": "SPFI_STD", "calendar": "SPFI", "day_count": "ACT/ACT.ISDA"},
        "calendar_days": {}, "standard_coupon_bp": 100, "max_tenor": max_tenor, "exchange_code": "FEES",
        "discount": {"code": "RUB", "as_of_date": str(T),
                     "nodes": [{"date": str(d), "df": dc.df(d)} for d in dc.dates]},
        "credit_curve": {"code": "GRID", "as_of_date": str(T),
                         "nodes": [{"date": str(T), "hazard": 1.4}, {"date": "2027-12-23", "hazard": 2.4},
                                   {"date": "2033-12-21", "hazard": 2.4}]},
    }
    entity = CdsEntity(code="GRID", name="Россети", exchange_code="FEES", standard_coupon_bp=500, max_tenor="5Y")
    snap = CdsHistory(as_of_date=T, inputs=inputs, result=result, version=2, created_at=datetime.now(timezone.utc))
    return entity, snap


@pytest.mark.parametrize("effective,semi,quarter", [
    ("2026-03-19", "2025-12-20", "2026-03-20"),
    ("2026-03-20", "2026-06-20", "2026-06-20"),
    ("2026-06-20", "2026-06-20", "2026-09-20"),
    ("2026-09-19", "2026-06-20", "2026-09-20"),
    ("2026-09-20", "2026-12-20", "2026-12-20"),
    ("2026-12-20", "2026-12-20", "2027-03-20"),
])
def test_roll_boundaries(effective, semi, quarter):
    d = date.fromisoformat(effective)
    assert str(anchor_cds_date(d)) == semi
    assert str(anchor_cds_date(d, "quarterly")) == quarter


def test_first_series_respects_third_workday_and_unadjusted_termination():
    t = date(2027, 9, 15)
    eff = date(2027, 9, 16)
    assert min(series_dates(t, eff, WEEKDAYS_ONLY, "GAZP", "5Y")) == date(2027, 9, 20)
    cal = BusinessCalendar("SPFI", {date(2027, 9, 17): False})
    assert min(series_dates(t, eff, cal, "GAZP", "5Y")) == date(2027, 12, 20)
    # 20 March 2027 is a Saturday. Only the payment moves to Monday.
    _, snap = snapshot()
    first = snap.result["series"][0]
    assert first["maturity"] == "2027-03-20" and first["schedule"][-1]["pay_date"] == "2027-03-22"


@pytest.mark.parametrize("roll", ["semiannual", "quarterly"])
def test_exchange_strip_bootstrap_and_calculator_agree(roll):
    entity, snap = snapshot(roll)
    rows = snap.result["series"]
    exchange = [r for r in rows if not r["model_only"]]
    assert [r["ticker"] for r in exchange] == [f"CDS FEES{m}{y}" for y in range(27, 32) for m in "HMUZ"]
    assert [r["tenor"] for r in rows if r["on_the_run"]] == TENORS
    assert len(snap.result["hazard"]) == len(TENORS)
    assert len(rows) == (21 if roll == "quarterly" else 20)
    if roll == "quarterly":
        assert rows[-1]["model_only"] and rows[-1]["ticker"] is None and rows[-1]["maturity"] == "2032-03-20"
    app = CdsApp(None, None)
    app.get_history = lambda code, day, version: (entity, snap)
    request = {"entity_code": entity.code, "as_of_date": T, "version": 2}
    assert [r["ticker"] for r in app.calculator_series(request)] == [r["ticker"] for r in exchange]
    for r in rows:
        if r["on_the_run"]:
            node = next(n for n in snap.result["table"] if n["tenor"] == r["tenor"])
            assert node["puf"] == r["puf"] and node["qs"] == r["qs"]
            terms = {"tenor": r["tenor"]}
        else:
            assert r["basis_bp"] is None and r["lambda"] is None
            terms = {"maturity": date.fromisoformat(r["maturity"])}
        calc = app.calculate_contract({**request, **terms})
        assert calc["maturity"] == r["maturity"] and calc["coupon_bp"] == 100
        assert calc["puf_model"] == pytest.approx(r["puf"]["100"])
        assert calc["qs_bp"] == pytest.approx(r["qs_bp"])
        assert calc["par_spread_bp"] == pytest.approx(r["par_spread_bp"])


def test_short_grid_and_sparse_calibration():
    _, snap = snapshot(tenors=["1Y"], max_tenor="2Y")
    assert len(snap.result["series"]) == 8
    assert [r["ticker"] for r in snap.result["series"] if r["on_the_run"]] == ["CDS FEESZ27"]


def test_old_snapshot_is_read_only_and_public_api_opt_in():
    entity, snap = snapshot()
    original = snap.result.pop("series")
    snap.result.pop("roll")
    result = series_result(None, entity, snap)
    assert "series" not in snap.result
    assert [r["puf"] for r in result["series"]] == [r["puf"] for r in original]
    legacy = CdsCurveOut(**curve_out(entity, snap, "GRID", T)).model_dump(exclude_unset=True)
    assert "roll" not in legacy and "ticker" not in legacy["quotes"][0]
    assert len(legacy["quotes"]) == 6 and legacy["standard_coupon_bp"] == 100
    full = CdsCurveOut(**curve_out(entity, snap, "GRID", T, result))
    assert len(full.quotes) == 20 and full.quotes[0].tenor is None
    otr = CdsCurveOut(**curve_out(entity, snap, "GRID", T, result, True))
    assert len(otr.quotes) == 6 and otr.quotes[0].ticker == "CDS FEESM27"


def test_model_only_in_excel_and_public_api():
    entity, snap = snapshot("quarterly")
    data = CdsCurveOut(**curve_out(entity, snap, "GRID", T, snap.result, True))
    assert data.quotes[-1].ticker is None and data.quotes[-1].model_only
    book = load_workbook(BytesIO(build_curve({"entity_code": entity.code, "kind": "history", "result": snap.result, "inputs": snap.inputs})))
    sheet = book["Серии СПФИ"]
    assert sheet["A4"].value == "CDS FEESH27" and sheet["A24"].value == "Только модель"
    assert sheet["C24"].value == "5Y" and sheet["D24"].font.bold and sheet["A24"].fill.patternType == "solid"
    assert sheet["D24"].value == pytest.approx(snap.result["series"][-1]["puf"]["100"] * 100)


def test_roll_is_admin_only_and_validated():
    with pytest.raises(Forbidden):
        CdsApp(None, None).update_settings({"roll": "quarterly"}, Principal("id", "op", roles=frozenset({Role.OPERATOR})))
    with pytest.raises(ValidationError):
        CdsSettingsIn(roll="monthly")


def test_trade_shortcuts_use_configured_roll_but_custom_dates_do_not():
    app = TradeApp(None, None)
    app.cds.config = lambda: {"roll": "quarterly", "spfi_calendar": "SPFI"}
    app.cds.calendar = lambda code: WEEKDAYS_ONLY
    def five_year(mode):
        info = app.standard_maturities(T, None, True, None, mode)
        return next(r["maturity"] for r in info["tenors"] if r["tenor"] == "5Y")
    assert five_year("standard") == standard_maturity(date(2026, 12, 24), "5Y", "quarterly")
    assert five_year("custom") == date(2031, 12, 24)
