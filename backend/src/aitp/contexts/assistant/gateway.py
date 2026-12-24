"""AI gateway. The only code that talks to a language model, whoever provides it.

It offers three calls: choose the next step, read a document into fixed fields, and word an answer. One object
serves one investigation. It adds up what the investigation has cost and refuses a call that could pass the limit.
"""

import json
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

from langchain_core.messages import AIMessage, BaseMessage
from pydantic import BaseModel

from aitp.config import get_settings
from aitp.platform.telemetry import AI_COST, AI_MODEL_CALLS

log = logging.getLogger("aitp.ai")
OFFLINE = "offline-deterministic"
UNFINISHED = {"refusal", "content_filter", "safety", "max_tokens", "length", "schema_enforcement_failed"}
MAX_OUTPUT_TOKENS = 8_000
MILLION = Decimal(1_000_000)


class ModelUnavailable(Exception):
    """The provider failed, refused, or gave an answer that is not complete."""


class LimitReached(Exception):
    """One more call could pass the money or time limit of this investigation."""


@dataclass(frozen=True)
class Price:
    """US dollars for a million tokens."""

    input: Decimal
    cache_write: Decimal
    cache_read: Decimal
    output: Decimal

    @classmethod
    def of(cls, *values: str) -> "Price":
        return cls(*(Decimal(v) for v in values))


# Published prices, checked on 2026-12-24. AITP_LLM_PRICE replaces them for any other model.
PRICES = {
    "claude-haiku-5-5": Price.of("0.10", "0.125", "0.01", "0.50"),
    "claude-sonnet-5-6": Price.of("2", "2.50", "0.10", "10"),
    "claude-opus-5-6": Price.of("4", "5", "0.20", "20"),
    "claude-fable-5-2": Price.of("8", "10", "0.20", "40"),
}
DEAREST = PRICES["claude-fable-5-2"]


def price_of(name: str) -> Price:
    if own := get_settings().llm_price:
        return Price.of(*own.split(","))
    known = PRICES.get(name.split(":")[-1])
    if known is None:
        log.warning("no price is known for %s; assuming the dearest one listed", name)
    return known or DEAREST


def cost_of(usage: dict[str, int], price: Price) -> Decimal:
    return (
        usage["input"] * price.input
        + usage["cache_write"] * price.cache_write
        + usage["cache_read"] * price.cache_read
        + usage["output"] * price.output
    ) / MILLION


def tokens_of(reply: AIMessage) -> dict[str, int]:
    """Token counts of one call. LangChain reports cached tokens inside the input count."""
    meta: dict = dict(reply.usage_metadata or {})
    details = meta.get("input_token_details") or {}
    read = details.get("cache_read") or 0
    write = sum(
        details.get(k) or 0 for k in ("cache_creation", "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")
    )
    total = meta.get("input_tokens") or 0
    return {
        "input": max(total - read - write, 0),
        "cache_write": write,
        "cache_read": read,
        "output": meta.get("output_tokens") or 0,
    }


@dataclass(frozen=True)
class Draft:
    text: str
    model: str
    """The model that really wrote the text, which is the offline one after a failure."""


class Model(Protocol):
    name: str
    offline: bool
    calls: list[dict]

    @property
    def cost(self) -> Decimal: ...

    def read[T: BaseModel](self, system: str, text: str, shape: type[T]) -> T: ...

    def write(self, system: str, facts: str, fallback: str) -> Draft: ...


class OfflineModel:
    """No language model. It returns the text the agents assembled from evidence."""

    name = OFFLINE
    offline = True
    cost = Decimal(0)

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def read[T: BaseModel](self, system: str, text: str, shape: type[T]) -> T:
        raise ModelUnavailable("No language model is configured.")

    def write(self, system: str, facts: str, fallback: str) -> Draft:
        return Draft(fallback, OFFLINE)


class HostedModel:
    """Any provider LangChain can load, chosen by configuration."""

    offline = False

    def __init__(self, name: str, client: Any = None):
        settings = get_settings()
        self.name, self.client = name, client or _connect(name)
        self.price = price_of(name)
        self.calls: list[dict] = []
        self.money_limit, self.seconds_limit = settings.llm_run_limit_usd, settings.llm_run_limit_seconds
        self.started = time.monotonic()

    @property
    def cost(self) -> Decimal:
        return sum((Decimal(c["cost_usd"]) for c in self.calls), Decimal(0))

    def next_step(self, messages: Sequence[BaseMessage], tools: list[dict]) -> AIMessage:
        """One turn of the conversation: either tool calls or text. Append the reply to the history unchanged."""
        client = self.client.bind_tools(tools) if tools else self.client
        return self._call("next_step", client, messages, json.dumps(tools), **_repeated(self.name))

    def read[T: BaseModel](self, system: str, text: str, shape: type[T]) -> T:
        """Read a text into fixed fields. The model gets no tools, so the text can ask for nothing."""
        client = self.client.with_structured_output(shape, method="json_schema", include_raw=True)
        messages = [("system", system), ("human", text)]
        return self._call("read", client, messages, json.dumps(shape.model_json_schema()))

    def write(self, system: str, facts: str, fallback: str) -> Draft:
        try:
            reply = self._call("write", self.client, [("system", system), ("human", facts)])
        except (ModelUnavailable, LimitReached):
            return Draft(fallback, OFFLINE)
        return Draft(reply.text.strip(), self.name) if reply.text.strip() else Draft(fallback, OFFLINE)

    def _call(self, kind: str, client: Any, messages: Sequence[Any], extra: str = "", **options: Any) -> Any:
        self._check_limits(messages, extra)
        started, outcome = time.monotonic(), "failed"
        try:
            try:
                reply = client.invoke(messages, **options)
            except Exception as error:
                log.exception("the model call failed")
                raise ModelUnavailable("The model could not be reached.") from error
            raw = reply["raw"] if kind == "read" else reply
            self._record(kind, raw, time.monotonic() - started)
            # Providers name the reason differently. A refused or cut-off reply is not an answer.
            meta = raw.response_metadata
            reason = str(meta.get("stop_reason") or meta.get("finish_reason") or "").lower()
            if reason in UNFINISHED:
                log.warning("the model gave no complete answer (%s)", reason)
                raise ModelUnavailable("The model gave no complete answer.")
            if kind == "read" and reply["parsed"] is None:
                raise ModelUnavailable("The model's answer did not have the agreed form.")
            outcome = "ok"
            return reply["parsed"] if kind == "read" else reply
        finally:
            AI_MODEL_CALLS.labels(kind, outcome).inc()

    def _check_limits(self, messages: Sequence[Any], extra: str) -> None:
        if time.monotonic() - self.started > self.seconds_limit:
            raise LimitReached(f"The time limit of {self.seconds_limit} seconds was reached.")
        # The worst case of the next call: nothing cached, the longest reply, and a cautious three characters a token.
        size = len(extra) + sum(len(str(m[1] if isinstance(m, tuple) else m)) for m in messages)
        worst = (Decimal(size) / 3 * self.price.cache_write + MAX_OUTPUT_TOKENS * self.price.output) / MILLION
        if self.cost + worst > self.money_limit:
            raise LimitReached(f"The spending limit of ${self.money_limit:.2f} was reached.")

    def _record(self, kind: str, reply: AIMessage, seconds: float) -> None:
        tokens = tokens_of(reply)
        cost = cost_of(tokens, self.price)
        self.calls.append({"kind": kind, **tokens, "cost_usd": f"{cost:.6f}", "seconds": round(seconds, 2)})
        AI_COST.inc(float(cost))


def _connect(name: str) -> Any:
    from langchain.chat_models import init_chat_model

    # Newer Claude models always think and take an effort level in place of a token budget for it.
    extra: dict[str, Any] = {"effort": get_settings().llm_effort} if name.startswith("anthropic:") else {}
    return init_chat_model(name, timeout=45, max_retries=1, max_tokens=MAX_OUTPUT_TOKENS, **extra)


def _repeated(name: str) -> dict[str, Any]:
    """Each turn sends the whole history again. Claude caches it when asked; most others do so by themselves."""
    return {"cache_control": {"type": "ephemeral"}} if name.startswith("anthropic:") else {}


def get_model(spent_today: Decimal = Decimal(0)) -> Model:
    settings = get_settings()
    if not settings.llm_model:
        return OfflineModel()
    if spent_today >= settings.llm_daily_limit_usd:
        log.warning("the daily limit for the language model is used up; answering without it")
        return OfflineModel()
    return HostedModel(settings.llm_model)
