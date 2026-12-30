"""The AI agent of the Ask page, with a stand-in for Gemini. Nothing here calls the live API."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.genai import errors, types

from backend import ai_agent, answers, app as backend_app
from backend.ai_tools import run_tool
from tests.folder_store import Workspace
from config import TEST_DATASETS_DIR

client = TestClient(backend_app.app)


class FakeGemini:
    """Returns the prepared model turns one by one and keeps what it was sent."""

    def __init__(self, *turns: types.Part | Exception) -> None:
        self.turns, self.sent = list(turns), []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, **request: Any) -> types.GenerateContentResponse:
        self.sent.append(list(request["contents"]))
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        content = types.Content(role="model", parts=[turn])
        return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])


def call(name: str, **args: Any) -> types.Part:
    return types.Part(function_call=types.FunctionCall(id="1", name=name, args=args))


def say(text: str) -> types.Part:
    return types.Part(text=text)


@pytest.fixture(scope="module")
def noor() -> tuple[dict[str, str], dict[str, Any]]:
    workspace_id = str(uuid.uuid4())
    headers = {"X-Workspace-Id": workspace_id}
    content = (TEST_DATASETS_DIR / "noor_threads_sales.csv").read_bytes()
    assert client.post("/api/files", headers=headers, files={"file": ("noor.csv", content)}).status_code == 200
    return headers, Workspace(workspace_id).current()


def test_agent_calls_a_tool_and_answers_with_its_figures(noor: tuple) -> None:
    record = noor[1]
    last = record["report"]["overview"]["months"]["items"][-1]
    text = f"{last['name']} sales: PKR {last['sales']:,}."
    model = FakeGemini(call("get_months"), say(text))
    assert ai_agent.answer("last month sales", [], record, client=model) == text
    reply = model.sent[1][-1].parts[0].function_response
    assert reply.name == "get_months" and reply.response["items"][-1] == last


def test_invented_number_is_refused(noor: tuple) -> None:
    model = FakeGemini(call("get_months"), say("Sales were PKR 123,456,789."))
    assert ai_agent.answer("last month sales", [], noor[1], client=model) is None


def test_api_error_and_endless_tool_calls_give_no_answer(noor: tuple) -> None:
    assert ai_agent.answer("hi", [], noor[1], client=FakeGemini(TimeoutError("timed out"))) is None
    loop = FakeGemini(*[call("get_months")] * ai_agent.MAX_ROUNDS)
    assert ai_agent.answer("hi", [], noor[1], client=loop) is None


def test_one_server_error_is_tried_again(noor: tuple) -> None:
    busy = errors.ServerError(503, {"error": {"message": "busy"}})
    assert ai_agent.answer("hi", [], noor[1], client=FakeGemini(busy, say("Hello."))) == "Hello."


def test_earlier_questions_go_to_the_model(noor: tuple) -> None:
    model = FakeGemini(say("Because costs rose."))
    history = [{"question": "Did profit fall?", "answer": "Yes."}]
    ai_agent.answer("and why?", history, noor[1], client=model)
    assert [c.parts[0].text for c in model.sent[0]] == ["Did profit fall?", "Yes.", "and why?"]


def test_tools_use_the_report_and_keep_limits(noor: tuple) -> None:
    record = noor[1]
    assert run_tool("get_breakdown", {"kind": "Products"}, record)["rows"]
    changed = run_tool("run_what_if", {"price": 5}, record)
    assert changed["difference"] > 0
    assert "between" in run_tool("run_what_if", {"price": 90}, record)["error"]
    assert "no orders" in run_tool("run_what_if", {"price": 5, "product": "Nothing"}, record)["error"]
    assert "error" in run_tool("delete_everything", {}, record)


def test_route_uses_ai_then_falls_back_and_has_a_limit(noor: tuple, monkeypatch: pytest.MonkeyPatch) -> None:
    headers = noor[0]
    monkeypatch.setattr(ai_agent, "is_on", lambda: True)
    monkeypatch.setattr(ai_agent, "answer", lambda *args, **kwargs: "From the AI.")
    monkeypatch.setattr(backend_app, "AI_QUESTIONS_PER_HOUR", 1)
    ask = lambda: client.post("/api/ask", headers=headers, json={"question": "Why is my store struggling?"}).json()
    assert ask() == {"answer": "From the AI.", "source": "ai"}
    assert ask()["source"] == "built-in"


def test_loss_question_answers_only_that(noor: tuple) -> None:
    reply = client.post("/api/ask", headers=noor[0], json={"question": "kn sa product loss meiin gaya"}).json()
    assert reply["source"] == "direct"
    assert reply["answer"].startswith("No product made a loss.") and "Best product" not in reply["answer"]


def test_simple_questions_use_no_tokens(noor: tuple, monkeypatch: pytest.MonkeyPatch) -> None:
    headers, record = noor
    monkeypatch.setattr(ai_agent, "is_on", lambda: True)
    monkeypatch.setattr(ai_agent, "answer", lambda *args, **kwargs: "From the AI.")
    monkeypatch.setattr(backend_app, "_ai_asked", {})

    def source(question: str) -> str:
        return client.post("/api/ask", headers=headers, json={"question": question}).json()["source"]

    simple = ["last month sales", "last month sales kitni hoi hn?", "first month ki sales kaya hn",
              "How much profit did I make?", "Which product earns the most?"]
    for question in simple + answers.suggestions(record["report"]):
        assert source(question) == "direct", question
    others = ["and why?", "mera paisa kahan ja raha hai?", "sab sy kam profit kis product sy hoa",
              "last month Instagram sales", "Winter Jacket sales", "What will I sell next year?"]
    for question in others:
        assert source(question) == "ai", question


def test_best_product_question_names_only_the_best(noor: tuple) -> None:
    text = answers.answer("Which product earns the most?", noor[1]["report"])
    assert text.startswith("Best product:") and "Weakest" not in text


def test_sales_question_is_ranked_by_sales_not_profit(noor: tuple) -> None:
    report = noor[1]["report"]
    rows = next(t["rows"] for t in report["overview"]["tables"] if t["title"] == "Products")
    # Make the best seller differ from the best earner.
    low = min(rows, key=lambda r: r["profit"])
    changed = json.loads(json.dumps(report))
    for row in next(t["rows"] for t in changed["overview"]["tables"] if t["title"] == "Products"):
        if row["name"] == low["name"]:
            row["sales"] = 99_000_000
    for question in ("which product sales most?", "kis product ki sales sab sy zada hn"):
        assert answers.sure(question, changed).startswith(f"Top product by sales: {low['name']}, PKR 99,000,000.")
    assert answers.sure("which product earns the most?", changed).startswith("Best product:")


def test_tokens_of_every_call_are_added_up(noor: tuple) -> None:
    model = FakeGemini(call("get_months"), say("Done."))
    plain = model._generate

    def with_usage(**request: Any) -> types.GenerateContentResponse:
        reply = plain(**request)
        reply.usage_metadata = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100, candidates_token_count=20, thoughts_token_count=5
        )
        return reply

    model.models.generate_content = with_usage
    used: dict[str, int] = {}
    assert ai_agent.answer("hi", [], noor[1], client=model, usage=used) == "Done."
    assert used == {"input": 200, "output": 50}
