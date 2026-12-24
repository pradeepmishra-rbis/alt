"""Every message consumer in one list. The worker runs them on Kafka; tests drain them in process."""

from aitp.contexts.approval.service import consumer as approval
from aitp.contexts.eligibility.service import consumer as eligibility
from aitp.contexts.funding.service import consumer as funding
from aitp.contexts.ledger.service import consumer as ledger
from aitp.contexts.position.service import consumer as position
from aitp.contexts.settlement.service import consumer as settlement
from aitp.contexts.transaction.service import consumer as transaction

CONSUMERS = [transaction, eligibility, funding, ledger, approval, settlement, position]
