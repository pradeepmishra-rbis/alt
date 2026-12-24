"""Imports every table so Alembic and the tests see the full schema."""

from aitp.contexts.approval import models as approval  # noqa: F401
from aitp.contexts.assistant import models as assistant  # noqa: F401
from aitp.contexts.document import models as document  # noqa: F401
from aitp.contexts.eligibility import models as eligibility  # noqa: F401
from aitp.contexts.funding import models as funding  # noqa: F401
from aitp.contexts.investor import models as investor  # noqa: F401
from aitp.contexts.ledger import models as ledger  # noqa: F401
from aitp.contexts.position import models as position  # noqa: F401
from aitp.contexts.product import models as product  # noqa: F401
from aitp.contexts.reconciliation import models as reconciliation  # noqa: F401
from aitp.contexts.settlement import models as settlement  # noqa: F401
from aitp.contexts.transaction import models as transaction  # noqa: F401
from aitp.platform import models as platform  # noqa: F401
from aitp.platform.db import Base

metadata = Base.metadata
SCHEMAS = (
    "platform",
    "investor",
    "product",
    "eligibility",
    "txn",
    "funding",
    "approval",
    "settlement",
    "ledger",
    "position",
    "recon",
    "document",
    "assistant",
)
