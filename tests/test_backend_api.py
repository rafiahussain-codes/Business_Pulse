"""The dashboard API: uploads, the report, What if, Ask and saved decisions."""

from __future__ import annotations

import json
import re
import uuid
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import decisions
from backend.analysis import load_rows
from backend.app import MAX_UPLOAD_BYTES, app
from tests.folder_store import Workspace
from config import TEST_DATASETS_DIR

client = TestClient(app)


class Browser:
    """One browser with its own workspace."""

    def __init__(self) -> None:
        self.headers = {"X-Workspace-Id": str(uuid.uuid4())}

    def get(self, path: str) -> Any:
        return client.get(f"/api/{path}", headers=self.headers)

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return client.post(f"/api/{path}", headers=self.headers, json=body)

    def send(self, content: bytes, name: str = "sales.csv", **fields: Any) -> Any:
        return client.post("/api/files", headers=self.headers, files={"file": (name, content)}, data=fields)

    def upload(self, name: str, **fields: Any) -> dict[str, Any]:
        response = self.send((TEST_DATASETS_DIR / name).read_bytes(), name, **fields)
        assert response.status_code == 200, response.text
        return response.json()

    def report(self) -> dict[str, Any]:
        response = self.get("report")
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture(scope="module")
def noor() -> Browser:
    browser = Browser()
    browser.upload("noor_threads_sales.csv")
    return browser


@pytest.fixture(scope="module")
def sitara() -> Browser:
    browser = Browser()
    browser.upload("sitara_wear_sales.csv")
    return browser


def test_report_needs_a_file_first() -> None:
    assert Browser().get("report").status_code == 404


def test_overview_matches_the_agents(noor: Browser) -> None:
    overview = noor.report()["overview"]
    figures = {f["label"]: f for f in overview["figures"]}
    assert overview["headline"] == "You are selling a little less, and keeping much less of each sale"
    assert figures["Sales a month"]["value"] == "PKR 315,451"
    assert figures["Profit a month"]["value"] == "PKR 95,341"
    assert figures["Profit a month"]["note"] == "33.2% lower"
    assert figures["Kept from every 100"]["value"] == "30.2"
    assert overview["productNotes"][0] == "Best product: Printed Lawn Suit, PKR 760,850 of profit."
    assert len(overview["months"]["items"]) == 24
    assert [t["title"] for t in overview["tables"]] == ["Products", "Channels", "Categories"]


def test_problems_are_joined_to_their_worth(noor: Browser) -> None:
    problems = noor.report()["problems"]
    assert problems["heading"] == "Four problems need your attention. Two are urgent."
    assert [(p["title"], p["worth"]) for p in problems["items"]] == [
        ("Discounts have doubled", "PKR 31,532"),
        ("Products cost you 11.1% more", "PKR 22,008"),
        ("You earn too little on Winter Jacket", "PKR 2,503"),
        ("You earn too little on Denim Jeans", "PKR 1,806"),
    ]
    assert problems["items"][2]["tryIt"] == {"productId": "P13", "changes": {"price": 5}}


def test_problem_without_an_estimate_has_no_amount(sitara: Browser) -> None:
    returns = next(p for p in sitara.report()["problems"]["items"] if "returns" in p["title"])
    assert returns["worth"] is None and returns["reasons"] == ["Your sales file does not show why."]


@pytest.mark.parametrize("name", ["noor_threads_sales.csv", "sitara_wear_sales.csv", "agent_perfect_valid.csv"])
def test_report_text_is_plain(name: str) -> None:
    browser = Browser()
    browser.upload(name)
    text = json.dumps({k: v for k, v in browser.report().items() if k != "focusMonths"})
    assert not re.search(r"retention|gross_profit|unit econom|simulation|SKU|\d{4}-\d{2} ->|\bNone\b|\bNaN\b", text)


def test_what_if_agrees_with_problems(noor: Browser) -> None:
    discounts = noor.post("what-if", {"discount": -54}).json()
    assert discounts["today"]["profit"] == 95341
    assert discounts["difference"] == 31532
    assert discounts["sentence"] == "PKR 31,532 more than today"
    assert noor.post("what-if", {"productId": "P13", "price": 5}).json()["difference"] == 2503
    assert noor.post("what-if", {"price": 500}).status_code == 422


def test_growing_store_is_not_told_that_profit_fell(sitara: Browser) -> None:
    report = sitara.report()
    assert report["overview"]["headline"] == "You are selling a lot more, but keeping a little less of each sale"
    assert "Why did my profit fall?" not in report["questions"]
    answer = sitara.post("ask", {"question": "Why did my profit fall?"}).json()["answer"]
    assert answer.startswith("Your profit did not fall. It is PKR 545,662 a month, 16.4% higher")


def test_ask_uses_the_file_or_says_it_cannot(noor: Browser) -> None:
    def ask(question: str) -> str:
        return noor.post("ask", {"question": question}).json()["answer"]

    assert "33.2% lower" in ask("Why did my profit fall?")
    assert "Instagram 9.3%" in ask("Where do returns come from?")
    assert "PKR 852,698" in ask("How is Winter Jacket doing?")
    assert "does not answer that" in ask("Will it rain tomorrow?")
    assert all("does not answer" not in ask(q) for q in noor.report()["questions"])


def test_sales_only_file_never_shows_profit() -> None:
    browser = Browser()
    assert browser.upload("agent_missing_unit_cost.csv")["check"]["status"] == "sales_only"
    report = browser.report()
    assert report["whatIf"] is None and report["overview"]["reasons"] is None
    assert [f["label"] for f in report["overview"]["figures"]] == ["Sales", "Delivered orders"]
    assert all(r["profit"] is None for t in report["overview"]["tables"] for r in t["rows"])
    assert browser.post("what-if", {"price": 5}).status_code == 409
    assert browser.post("decisions", {"title": "x", "goal": "profit", "changePct": 10}).status_code == 422


def test_tiny_file_still_gives_results() -> None:
    browser = Browser()
    browser.upload("agent_perfect_valid.csv")
    report = browser.report()
    assert report["overview"]["headline"] == "You made PKR 269 of profit from PKR 484 of sales"
    assert browser.post("what-if", {}).json()["today"]["profit"] == 45


def test_blocked_file_says_what_to_fix_and_keeps_old_results() -> None:
    browser = Browser()
    browser.upload("noor_threads_sales.csv")
    check = browser.upload("agent_missing_columns.csv")["check"]
    assert check["status"] == "blocked"
    assert check["fixes"][0] == "Add the column order_date: the day of each order."
    assert browser.report()["file"]["name"] == "noor_threads_sales.csv"


def test_faulty_rows_can_be_left_out() -> None:
    lines = (TEST_DATASETS_DIR / "noor_threads_sales.csv").read_text(encoding="utf-8").splitlines()
    lines[5] = lines[5].replace(lines[5].split(",")[1], "not-a-date", 1)
    content = "\n".join(lines).encode()
    browser = Browser()
    uploaded = browser.send(content).json()
    first = uploaded["check"]
    assert first["status"] == "blocked" and first["skippable"] == {"count": 1, "total": 2937}
    second = browser.post(f"files/{uploaded['id']}/skip-rows").json()["check"]
    assert second["status"] == "ready" and second["notes"][0] == "2,937 rows read, 1 left out."
    assert browser.report()["overview"]["figures"][0]["value"] == "PKR 315,451"


def test_unusable_uploads_are_refused_politely() -> None:
    browser = Browser()
    assert browser.send(b"hello", "photo.png").status_code == 400
    assert browser.send(b"x" * (MAX_UPLOAD_BYTES + 1)).status_code == 413
    assert browser.send(b"").json()["check"]["status"] == "blocked"


def test_file_without_delivered_orders_is_explained() -> None:
    text = (TEST_DATASETS_DIR / "agent_perfect_valid.csv").read_text(encoding="utf-8").lower()
    content = text.replace("delivered", "cancelled").replace("completed", "cancelled").encode()
    check = Browser().send(content).json()["check"]
    assert check["heading"] == "No delivered orders were found"


def test_owner_can_switch_files_and_currency() -> None:
    browser = Browser()
    noor_id = browser.upload("noor_threads_sales.csv")["id"]
    browser.upload("sitara_wear_sales.csv")
    assert browser.report()["file"]["name"] == "sitara_wear_sales.csv"
    assert browser.post(f"files/{noor_id}/use").status_code == 200
    changed = client.put("/api/currency", headers=browser.headers, json={"currency": "USD"})
    assert changed.status_code == 200
    report = browser.report()
    assert report["file"]["name"] == "noor_threads_sales.csv"
    assert report["overview"]["figures"][0]["value"] == "USD 315,451"
    assert "PKR" not in json.dumps(report)
    assert browser.post("files/unknown/use").status_code == 404


def test_other_browsers_cannot_see_a_file(noor: Browser) -> None:
    assert Browser().get("files").json() == []
    assert len(noor.get("files").json()) == 1


def test_decision_is_saved_then_checked_with_a_newer_file() -> None:
    browser = Browser()
    lines = (TEST_DATASETS_DIR / "noor_threads_sales.csv").read_text(encoding="utf-8").splitlines()
    until_august = [lines[0], *(line for line in lines[1:] if line.split(",")[1] <= "2026-08-31")]
    browser.send("\n".join(until_august).encode())
    before = {f["label"]: f["value"] for f in browser.report()["overview"]["figures"]}

    workspace = Workspace(browser.headers["X-Workspace-Id"])
    record = workspace.current()
    assert record
    rows, metadata = load_rows(record)
    for goal, change in (("sales", 1), ("kept", 10)):
        decisions.save(
            rows, metadata, record["report"]["focusMonths"], workspace.decisions_path,
            title=f"Improve {goal}", goal=goal, change_pct=change, today=date(2026, 8, 31),
        )
    kept, sales = browser.get("decisions").json()
    assert (sales["result"], sales["after"]) == ("Too early to tell", "Waiting")
    assert sales["before"] == before["Sales a month"]
    assert kept["before"] == before["Kept from every 100"]

    browser.upload("noor_threads_sales.csv")
    kept, sales = browser.get("decisions").json()
    assert (kept["after"], kept["result"]) == ("30.2", "Goal not reached")
    # 946,352 in the 91 days since, for an average month of the 92 days before.
    assert (sales["after"], sales["result"]) == ("PKR 318,917", "Goal reached")
    assert sales["before"] == before["Sales a month"]


def test_decision_through_the_api(noor: Browser) -> None:
    saved = noor.post("decisions", {"title": " Fewer discounts ", "goal": "profit", "changePct": 10})
    assert saved.status_code == 201
    decision = saved.json()[0]
    assert (decision["title"], decision["before"]) == ("Fewer discounts", "PKR 95,341")
    assert decision["goal"] == "profit of PKR 104,875 a month"
    assert noor.post("decisions", {"title": "  ", "goal": "profit", "changePct": 10}).status_code == 422


def test_blocked_file_always_says_what_to_do(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file that passes the check but cannot be calculated must not show an empty list."""
    monkeypatch.setattr("backend.analysis.calculate_kpis", lambda *_: {"status": "error", "errors": ["boom"]})
    check = Browser().upload("noor_threads_sales.csv")["check"]
    assert check["status"] == "blocked"
    assert check["fixes"] and "boom" not in " ".join(check["fixes"])


@pytest.mark.parametrize("store", ["noor", "sitara"])
def test_try_it_shows_the_same_gain_as_the_problem(store: str, request: pytest.FixtureRequest) -> None:
    browser: Browser = request.getfixturevalue(store)
    problems = [p for p in browser.report()["problems"]["items"] if p["tryIt"] and p["worth"]]
    assert problems
    for problem in problems:
        body = {**problem["tryIt"]["changes"], "productId": problem["tryIt"]["productId"]}
        result = browser.post("what-if", body).json()
        assert problem["worth"].split()[-1] == f"{result['difference']:,}", problem["title"]


def test_ask_answers_the_month_that_was_asked(noor: Browser) -> None:
    """Month questions used to get the monthly average, the strongest month, or advice."""
    report = noor.report()
    months = report["overview"]["months"]["items"]
    complete = [month for month in months if month["complete"]]

    def ask(question: str) -> str:
        return noor.post("ask", {"question": question}).json()["answer"]

    def sales(month: dict[str, Any]) -> str:
        return f"{month['name']}: sales {report['currency']} {month['sales']:,}"

    for question in ("last month sales kitni hoi hn?", "what is the sales of last months"):
        assert ask(question).startswith(sales(complete[-1]))
    assert ask("first month ki sales kaya hn").startswith(sales(months[0]))
    best = max(complete, key=lambda month: month["profit"])
    assert ask("sab sy zada profit kis month mein hoa").startswith(f"Month with the most profit: {sales(best)}")
    marches = [month for month in months if month["name"].startswith("Mar ")]
    answer = ask("How much did I sell in March?")
    assert marches and all(sales(month) in answer for month in marches)
    assert "no orders for Mar 2019" in ask("sales in March 2019")
    assert ask("Winter Jacket sales last month").startswith("Month figures are for the whole store")


def test_ask_month_words_do_not_take_over_other_questions(noor: Browser) -> None:
    def ask(question: str) -> str:
        return noor.post("ask", {"question": question}).json()["answer"]

    assert ask("Which months are strong or weak?").startswith("Strongest month:")
    assert ask("What should I do first this month?") == ask("What should I do first?")
    assert "33.2% lower" in ask("Why did my profit fall last month?")
    assert "does not answer that" in ask("What will I sell next month?")
    assert "Month" not in ask("How may I improve sales?")


def test_what_if_with_nothing_moved_is_exactly_today(noor: Browser) -> None:
    """The file's own revenue differs from quantity x price by a few rupees."""
    found = noor.post("what-if", {}).json()
    assert found["after"] == found["today"] and found["difference"] == 0
