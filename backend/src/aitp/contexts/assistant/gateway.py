"""AI gateway. Agents ask it for text; they never see a vendor library."""

import logging
from typing import Protocol

from aitp.config import get_settings

log = logging.getLogger("aitp.ai")


class Model(Protocol):
    name: str

    def write(self, system: str, facts: str, fallback: str) -> str: ...


class OfflineModel:
    """No language model. It returns the text the agents assembled from evidence."""

    name = "offline-deterministic"

    def write(self, system: str, facts: str, fallback: str) -> str:
        return fallback


class HostedModel:
    """Any provider LangChain can load, chosen by configuration."""

    def __init__(self, name: str):
        from langchain.chat_models import init_chat_model

        self.name = name
        self.client = init_chat_model(name, timeout=30, max_retries=1)

    def write(self, system: str, facts: str, fallback: str) -> str:
        try:
            reply = self.client.invoke([("system", system), ("human", facts)])
            return reply.text.strip() or fallback
        except Exception:
            log.exception("hosted model failed; using the offline text")
            return fallback


def get_model() -> Model:
    name = get_settings().llm_model
    return HostedModel(name) if name else OfflineModel()
