"""The downloaded PDF report shows the same results as the dashboard."""

from __future__ import annotations

import re
import uuid
from datetime import date
from io import BytesIO
from typing import Any

from fastapi.testclient import TestClient
from pypdf import PdfReader

from backend.app import app
from backend.pdf_report import MISSING_LETTERS, build_pdf
from tests.folder_store import Workspace
from config import TEST_DATASETS_DIR

client = TestClient(app)


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _download(content: bytes, *, decision: bool = False) -> tuple[dict[str, Any], str]:
    """Upload a file and return its dashboard report and the text of its PDF."""
    headers = {"X-Workspace-Id": str(uuid.uuid4())}
    client.post("/api/files", headers=headers, files={"file": ("my sales.csv", content)})
    if decision:
        body = {"title": "Fewer <b>discounts & offers", "goal": "profit", "changePct": 10}
        assert client.post("/api/decisions", headers=headers, json=body).status_code == 201
    response = client.get("/api/report/pdf", headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    pages = PdfReader(BytesIO(response.content)).pages
    return client.get("/api/report", headers=headers).json(), _squash(" ".join(p.extract_text() for p in pages))


def _dataset(name: str) -> bytes:
    return (TEST_DATASETS_DIR / name).read_bytes()


def test_pdf_has_the_same_results_as_the_dashboard() -> None:
    report, text = _download(_dataset("noor_threads_sales.csv"), decision=True)
    overview, problems = report["overview"], report["problems"]
    shown = [overview["headline"], overview["totals"], overview["nextStep"]["title"], problems["heading"]]
    shown += [figure["value"] for figure in overview["figures"]]
    for problem in problems["items"]:
        shown += [problem["title"], problem["summary"], problem["worth"], *problem["reasons"], *problem["steps"]]
    shown += [item["title"] for item in problems["goodNews"]]
    for table in overview["tables"]:
        for row in table["rows"]:
            shown += [row["name"], f"{row['sales']:,}", f"{row['profit']:,}"]
    assert [item for item in shown if _squash(item) not in text] == []
    assert "my sales.csv" in text
    assert "Fewer <b>discounts & offers" in text and "PKR 104,875 a month" in text
    assert MISSING_LETTERS not in text


def test_pdf_without_cost_does_not_show_profit() -> None:
    _, text = _download(_dataset("agent_missing_unit_cost.csv"))
    assert "Profit is not shown because the file has no product cost." in text
    assert "Kept from every 100" not in text and "What earns your money" not in text
    assert "Your decisions" not in text


def test_pdf_says_when_it_cannot_show_a_name() -> None:
    content = _dataset("noor_threads_sales.csv").decode("utf-8")
    _, text = _download(content.replace("Winter Jacket", "کرتا").encode())
    assert MISSING_LETTERS in text


def test_headings_stay_with_their_text_and_long_tables_continue() -> None:
    headers = {"X-Workspace-Id": str(uuid.uuid4())}
    client.post("/api/files", headers=headers, files={"file": ("a.csv", _dataset("noor_threads_sales.csv"))})
    record = Workspace(headers["X-Workspace-Id"]).current()
    assert record
    products = record["report"]["overview"]["tables"][0]["rows"]
    decision = {
        "title": "Fewer discounts", "writtenOn": "Written down on 1 Dec 2026", "goal": "profit", "before": "1",
        "after": "Waiting", "result": "Too early to tell", "tone": "neutral", "note": "",
    }
    # Every length moves the headings to another place on the page.
    for count in (*range(12, 44, 2), 300):
        products[:] = [products[0] | {"name": f"Product {n}"} for n in range(count)]
        pages = PdfReader(BytesIO(build_pdf(record, [decision], date(2026, 12, 24)))).pages
        texts = [_squash(page.extract_text()) for page in pages]
        assert f"Product {count - 1} 1,860,950" in " ".join(texts)
        assert not [t[-40:] for t in texts if t.endswith(("Your decisions", "Channels", "Categories", "About your file"))]


def test_pdf_needs_a_file_first() -> None:
    assert client.get("/api/report/pdf", headers={"X-Workspace-Id": str(uuid.uuid4())}).status_code == 404


def test_report_carries_the_product_name() -> None:
    headers = {"X-Workspace-Id": str(uuid.uuid4())}
    sales = (TEST_DATASETS_DIR / "noor_threads_sales.csv").read_bytes()
    client.post("/api/files", headers=headers, files={"file": ("sales.csv", sales)})
    response = client.get("/api/report/pdf", headers=headers)
    assert "Selnum report.pdf" in response.headers["content-disposition"]
    pdf = PdfReader(BytesIO(response.content))
    text = " ".join(page.extract_text() for page in pdf.pages)
    assert pdf.metadata.author == "Selnum"
    assert "Selnum" in text and "BusinessPulse" not in text
