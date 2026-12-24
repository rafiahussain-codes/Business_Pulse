"""Automated UI & integration tests for the Streamlit frontend (app.py)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import app as streamlit_app
from config import TEST_DATASETS_DIR


def test_1_initial_boot_and_empty_gate() -> None:
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert len(at.info) >= 1

    # Navigating to KPI Overview before upload must safely block Agent 2.
    at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[1]).run()
    assert not at.exception
    assert len(at.info) >= 1


def test_2_invalid_csv_upload_blocks_agent2() -> None:
    invalid_csv = TEST_DATASETS_DIR / "agent_missing_columns.csv"
    with tempfile.TemporaryDirectory() as tmp:
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30)
        at.run()
        at.session_state["decisions_store_path"] = str(Path(tmp) / "decisions.json")

        at.file_uploader[0].upload(
            invalid_csv.name,
            invalid_csv.read_bytes(),
            "text/csv",
        ).run()

        assert not at.exception
        assert at.session_state["agent1_report"]["analysis_readiness"] == "blocked"
        assert at.session_state["kpi_result"] is None
        assert at.session_state["detection_report"] is None
        assert at.session_state["recommendation_report"] is None
        assert len(at.error) >= 1

        # Verify Agent 2 sections remain blocked.
        at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[1]).run()
        assert not at.exception
        assert len(at.error) >= 1


def test_3_valid_non_noor_csv_works_across_all_sections() -> None:
    # Proves dashboard works dynamically with any valid CSV, not only noor_threads_sales.csv
    valid_csv = TEST_DATASETS_DIR / "agent_perfect_valid.csv"
    with tempfile.TemporaryDirectory() as tmp:
        dec_store = Path(tmp) / "decisions.json"
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60)
        at.run()
        at.session_state["decisions_store_path"] = str(dec_store)

        at.file_uploader[0].upload(
            valid_csv.name,
            valid_csv.read_bytes(),
            "text/csv",
        ).run()

        assert not at.exception
        assert at.session_state["agent1_report"]["analysis_readiness"] == "ready"
        assert at.session_state["kpi_result"]["status"] == "success"

        for section in streamlit_app.NAV_SECTIONS:
            at.sidebar.radio[0].set_value(section).run()
            assert not at.exception, f"Exception on section {section}: {at.exception}"

        # Test interactive What-If form submission in Section 5
        at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[4]).run()
        at.button[0].click().run()  # "Run Simulation"
        assert not at.exception
        assert at.session_state["last_simulation"]["status"] == "success"

        # Test interactive Decision approval in Section 6
        at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[5]).run()
        at.button[0].click().run()  # "Approve & Save Decision"
        assert not at.exception
        assert dec_store.exists()

        # Test interactive Q&A in Section 7
        at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[6]).run()
        at.text_input[0].set_value("How much revenue did we make?").run()
        at.button[1].click().run()  # "Ask Question"
        assert not at.exception
        assert at.session_state["qa_result"]["status"] == "success"


def test_4_noor_threads_real_upload_flow() -> None:
    noor_csv = TEST_DATASETS_DIR / "noor_threads_sales.csv"
    if not noor_csv.exists():
        return

    with tempfile.TemporaryDirectory() as tmp:
        dec_store = Path(tmp) / "decisions.json"
        at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=90)
        at.run()
        at.session_state["decisions_store_path"] = str(dec_store)

        at.file_uploader[0].upload(
            noor_csv.name,
            noor_csv.read_bytes(),
            "text/csv",
        ).run()

        assert not at.exception
        assert at.session_state["agent1_report"]["analysis_readiness"] == "ready"
        assert at.session_state["kpi_result"]["overall_kpis"]["net_revenue"] == 9447835.0
        assert at.session_state["kpi_result"]["overall_kpis"]["gross_profit"] == 3814055.0

        for section in streamlit_app.NAV_SECTIONS[1:]:
            at.sidebar.radio[0].set_value(section).run()
            assert not at.exception, f"Exception on {section}: {at.exception}"


def test_5_sitara_wear_real_upload_and_missing_cost() -> None:
    sitara_csv = TEST_DATASETS_DIR / "sitara_wear_sales.csv"
    if sitara_csv.exists():
        with tempfile.TemporaryDirectory() as tmp:
            at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=90)
            at.run()
            at.session_state["decisions_store_path"] = str(Path(tmp) / "decisions.json")
            at.file_uploader[0].upload(
                sitara_csv.name,
                sitara_csv.read_bytes(),
                "text/csv",
            ).run()
            assert not at.exception
            ov = at.session_state["kpi_result"]["overall_kpis"]
            assert ov["net_revenue"] == 8585033.0
            assert ov["gross_profit"] == 3555323.0
            assert ov["total_orders"] == 2045
            at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[1]).run()
            assert not at.exception
            at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[2]).run()
            assert not at.exception
            assert any("Good news" in sub.value for sub in at.subheader)

    # Missing unit_cost -> partial readiness allows revenue KPIs and displays 'Not available' for cost/profit
    partial_csv = TEST_DATASETS_DIR / "agent_missing_unit_cost.csv"
    if partial_csv.exists():
        with tempfile.TemporaryDirectory() as tmp:
            at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60)
            at.run()
            at.session_state["decisions_store_path"] = str(Path(tmp) / "decisions.json")
            at.file_uploader[0].upload(
                partial_csv.name,
                partial_csv.read_bytes(),
                "text/csv",
            ).run()
            assert not at.exception
            assert at.session_state["kpi_result"]["overall_kpis"]["gross_profit"] is None
            at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[1]).run()
            assert not at.exception
            metric_values = [m.value for m in at.metric]
            assert "Not available" in metric_values
            at.sidebar.radio[0].set_value(streamlit_app.NAV_SECTIONS[2]).run()
            assert not at.exception


def _upload(raw: bytes, tmp: str) -> AppTest:
    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    at.session_state["decisions_store_path"] = str(Path(tmp) / "decisions.json")
    at.file_uploader[0].upload("sales.csv", raw, "text/csv").run()
    assert not at.exception
    return at


def _noor_rows() -> list[str]:
    return (TEST_DATASETS_DIR / "noor_threads_sales.csv").read_text(encoding="utf-8").splitlines()


def test_6_faulty_rows_can_be_left_out_with_one_click() -> None:
    rows = _noor_rows()
    cells = rows[5].split(",")
    cells[10] = "abc"  # quantity
    rows[5] = ",".join(cells)
    with tempfile.TemporaryDirectory() as tmp:
        at = _upload("\n".join(rows).encode(), tmp)
        assert at.session_state["kpi_result"] is None
        at.button[0].click().run()
        assert not at.exception
        assert at.session_state["agent1_report"]["excluded_row_count"] == 1
        assert at.session_state["kpi_result"]["status"] == "success"


def test_7_every_screen_works_without_costs() -> None:
    header = _noor_rows()[0].replace("unit_cost", "my_notes").replace(",cost,profit", ",a,b")
    with tempfile.TemporaryDirectory() as tmp:
        at = _upload("\n".join([header, *_noor_rows()[1:]]).encode(), tmp)
        assert at.session_state["kpi_result"]["overall_kpis"]["gross_profit"] is None
        for section in streamlit_app.NAV_SECTIONS:
            at.sidebar.radio[0].set_value(section).run()
            assert not at.exception, section
            assert not at.error, section


def test_8_no_delivered_orders_is_explained() -> None:
    raw = "\n".join(_noor_rows()).replace("Delivered", "Paid").encode()
    with tempfile.TemporaryDirectory() as tmp:
        at = _upload(raw, tmp)
        assert "No delivered orders" in at.error[0].value and "Paid" in at.error[0].value
