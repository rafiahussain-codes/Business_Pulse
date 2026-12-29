"""The AI agent of the Ask page, with a stand-in for Gemini. Nothing here calls the live API."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.genai import errors, types

from backend import ai_agent, app as backend_app
from backend.ai_tools import run_tool
from backend.storage import Workspace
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
    monkeypatch.setattr(ai_agent, "answer", lambda *args: "From the AI.")
    monkeypatch.setattr(backend_app, "AI_QUESTIONS_PER_HOUR", 1)
    ask = lambda: client.post("/api/ask", headers=headers, json={"question": "What should I do first?"}).json()
    assert ask() == {"answer": "From the AI.", "source": "ai"}
    assert ask()["source"] == "built-in"


def test_loss_question_answers_only_that(noor: tuple) -> None:
    reply = client.post("/api/ask", headers=noor[0], json={"question": "kn sa product loss meiin gaya"}).json()
    assert reply["source"] == "built-in"
    assert reply["answer"].startswith("No product made a loss.") and "Best product" not in reply["answer"]
