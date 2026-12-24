"""AI gateway. Agents ask it for text; they never see a vendor library."""

import logging
from dataclasses import dataclass
from typing import Protocol

from aitp.config import get_settings

log = logging.getLogger("aitp.ai")
OFFLINE = "offline-deterministic"
UNFINISHED = {"refusal", "content_filter", "safety", "max_tokens", "length"}


@dataclass(frozen=True)
class Draft:
    text: str
    model: str
    """The model that really wrote the text, which is the offline one after a failure."""


class Model(Protocol):
    def write(self, system: str, facts: str, fallback: str) -> Draft: ...


class OfflineModel:
    """No language model. It returns the text the agents assembled from evidence."""

    def write(self, system: str, facts: str, fallback: str) -> Draft:
        return Draft(fallback, OFFLINE)


class HostedModel:
    """Any provider LangChain can load, chosen by configuration."""

    def __init__(self, name: str):
        from langchain.chat_models import init_chat_model

        self.name = name
        self.client = init_chat_model(name, timeout=30, max_retries=1, max_tokens=16_000)

    def write(self, system: str, facts: str, fallback: str) -> Draft:
        try:
            reply = self.client.invoke([("system", system), ("human", facts)])
        except Exception:
            log.exception("hosted model failed; using the offline text")
            return Draft(fallback, OFFLINE)
        # Providers name the reason differently. A refused or cut-off reply is not an answer.
        reason = str(reply.response_metadata.get("stop_reason") or reply.response_metadata.get("finish_reason") or "")
        text = reply.text.strip()
        if not text or reason.lower() in UNFINISHED:
            log.warning("hosted model gave no complete answer (%s); using the offline text", reason or "empty")
            return Draft(fallback, OFFLINE)
        return Draft(text, self.name)


def get_model() -> Model:
    name = get_settings().llm_model
    return HostedModel(name) if name else OfflineModel()
