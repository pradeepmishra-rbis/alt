import json
import threading
from datetime import timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel
from standin import Script, says

from aitp.config import get_settings
from aitp.contexts.assistant import service as assistant
from aitp.contexts.assistant.client import DirectTools
from aitp.contexts.assistant.gateway import (
    DEAREST,
    OFFLINE,
    PRICES,
    Draft,
    HostedModel,
    LimitReached,
    ModelUnavailable,
    OfflineModel,
    cost_of,
    get_model,
    price_of,
    tokens_of,
)
from aitp.contexts.assistant.graph import Question
from aitp.platform import clock
from aitp.seed import as_persona

SONNET = "anthropic:claude-sonnet-5-6"
TOOL = {
    "type": "function",
    "function": {
        "name": "look",
        "description": "Look.",
        "parameters": {"type": "object", "properties": {"at": {"type": "string"}}, "required": ["at"]},
    },
}


class Colour(BaseModel):
    colour: str


@pytest.mark.parametrize(
    ("reply", "text", "writer"),
    [
        (says("Short answer."), "Short answer.", "hosted"),
        (says("Half an ans", stop="max_tokens"), "offline text", OFFLINE),
        (says("", stop="refusal"), "offline text", OFFLINE),
        (says(""), "offline text", OFFLINE),
        (TimeoutError("no answer"), "offline text", OFFLINE),
    ],
)
def test_a_hosted_model_is_credited_only_for_a_complete_answer(reply, text, writer):
    assert HostedModel("hosted", Script(reply)).write("system", "facts", "offline text") == Draft(text, writer)


def test_cost_counts_cached_tokens_at_their_own_price():
    usage = {
        "input_tokens": 10_000,
        "output_tokens": 1_000,
        "total_tokens": 11_000,
        "input_token_details": {"cache_read": 6_000, "cache_creation": 0, "ephemeral_5m_input_tokens": 3_000},
    }
    tokens = tokens_of(says("x", usage=usage))
    assert tokens == {"input": 1_000, "cache_write": 3_000, "cache_read": 6_000, "output": 1_000}
    # 1,000 at $2, 3,000 at $2.50, 6,000 at $0.10 and 1,000 at $10 for a million
    assert cost_of(tokens, PRICES["claude-sonnet-5-6"]) == Decimal("0.0201")


def test_an_unknown_model_is_assumed_to_be_dear(monkeypatch):
    assert price_of("someone:new-model") == DEAREST
    monkeypatch.setattr(get_settings(), "llm_price", "1,1,0.5,4")
    assert price_of("someone:new-model").output == 4


def test_a_call_that_could_pass_the_money_limit_is_not_made(monkeypatch):
    big = {"input_tokens": 200_000, "output_tokens": 2_000, "total_tokens": 202_000}  # $0.42 on Sonnet
    script = Script(says("one", usage=big), says("two"))
    model = HostedModel(SONNET, script)
    model.next_step([HumanMessage("go")], [])
    assert model.cost == Decimal("0.42")
    with pytest.raises(LimitReached, match=r"\$0.50"):
        model.next_step([HumanMessage("go")], [])
    assert len(script.seen) == 1


def test_no_call_starts_after_the_time_limit():
    model = HostedModel(SONNET, Script(says("late")))
    model.started -= 91
    with pytest.raises(LimitReached, match="90 seconds"):
        model.next_step([HumanMessage("go")], [])


def test_reading_returns_the_agreed_form_or_fails():
    assert HostedModel("m", Script(read=lambda text: {"colour": "red"})).read("s", "t", Colour).colour == "red"
    for bad in (says("{", stop="schema_enforcement_failed"), says("not json"), TimeoutError()):
        with pytest.raises(ModelUnavailable):
            HostedModel("m", Script(read=lambda text, bad=bad: bad)).read("s", "t", Colour)


def test_the_run_records_its_cost_and_the_daily_limit_switches_the_model_off(flow, monkeypatch):
    settings, who = get_settings(), as_persona("marcus")
    monkeypatch.setattr(settings, "llm_model", SONNET)
    monkeypatch.setattr(
        assistant, "get_model", lambda spent: HostedModel(SONNET, Script(says("Two people must approve.")))
    )
    before = assistant.spent_today()
    run = assistant.ask(who, Question(question="How many approvals are needed?"), DirectTools(who))
    assert run["model"] == SONNET and run["cost_usd"] == Decimal("0.003")
    assert [c["kind"] for c in run["model_calls"]] == ["write"]
    assert assistant.spent_today() == before + Decimal("0.003")
    with clock.shifted(timedelta(days=1)):
        assert assistant.spent_today() == 0
    assert isinstance(get_model(settings.llm_daily_limit_usd), OfflineModel)


@pytest.fixture
def provider(monkeypatch):
    """A local web server that answers like the Claude API and keeps the requests it received."""
    pytest.importorskip("langchain_anthropic")
    received: list[dict] = []

    class Api(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            received.append(body)
            shaped = "format" in body.get("output_config", {})
            content = (
                [{"type": "text", "text": '{"colour": "blue"}'}]
                if shaped
                else [
                    {"type": "thinking", "thinking": "", "signature": "sig"},
                    {"type": "tool_use", "id": "toolu_1", "name": "look", "input": {"at": "sky"}},
                ]
            )
            usage = {"input_tokens": 50, "output_tokens": 20, "cache_creation_input_tokens": 1000}
            usage["cache_creation"] = {"ephemeral_5m_input_tokens": 1000, "ephemeral_1h_input_tokens": 0}
            reply = {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": content}
            reply |= {"stop_reason": "end_turn" if shaped else "tool_use", "stop_sequence": None, "usage": usage}
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")
    monkeypatch.setenv("ANTHROPIC_API_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield received
    server.shutdown()


def test_the_requests_have_the_form_that_claude_accepts(provider):
    """Current Claude models refuse a forced tool, a sampling setting or a thinking budget."""
    model = HostedModel(SONNET)
    history = [SystemMessage("Investigate."), HumanMessage("What colour is the sky?")]
    reply = model.next_step(history, [TOOL])
    assert reply.tool_calls[0]["args"] == {"at": "sky"}
    model.next_step([*history, reply, HumanMessage("Go on.")], [TOOL])
    assert model.read("Read this.", "The sky is blue.", Colour).colour == "blue"
    first, second, read = provider
    for sent in provider:
        assert sent["model"] == "claude-sonnet-5-6" and sent["max_tokens"] == 8000
        assert sent["output_config"]["effort"] == "medium"
        assert not {"temperature", "top_p", "top_k", "tool_choice"} & set(sent)
        assert sent.get("thinking", {"type": "adaptive"})["type"] == "adaptive"
    assert first["cache_control"] == {"type": "ephemeral"}
    assert first["tools"][0]["name"] == "look"
    # The model's own turn goes back unchanged, with its thinking.
    assert [b["type"] for b in second["messages"][1]["content"]] == ["thinking", "tool_use"]
    assert read["output_config"]["format"]["type"] == "json_schema" and "tools" not in read
    assert model.calls[0]["cache_write"] == 1000 and model.calls[0]["input"] == 50
