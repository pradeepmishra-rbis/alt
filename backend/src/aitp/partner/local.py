"""Runs the simulated sponsor inside this process, for tests and for seeding history."""

from aitp.contexts.settlement import service as settlement
from aitp.partner.sponsor import SponsorOrder
from aitp.platform import clock
from aitp.platform.db import session_scope
from aitp.sponsor_sim import SponsorBook


class LocalSponsor:
    def __init__(self) -> None:
        self.book = SponsorBook()
        self.waiting: list[dict] = []
        self.fail_next = 0

    def submit(self, order: SponsorOrder) -> None:
        if self.fail_next:
            self.fail_next -= 1
            raise ConnectionError("simulated outage")
        before = len(self.book.records)
        reply, times = self.book.accept(order)
        for record in self.book.records[before:]:
            record["value_date"] = clock.today().isoformat()
        self.waiting += [reply] * times if reply else []

    def statement(self) -> list[dict]:
        return self.book.records

    def answer(self) -> int:
        """Deliver waiting replies through the same function the API uses."""
        replies, self.waiting = self.waiting, []
        for reply in replies:
            with session_scope() as session:
                settlement.record_reply(session, settlement.SponsorReply.model_validate(reply), "API")
        return len(replies)
