"""Starts demonstration scenarios. Mounted only in demo mode; runs are kept in this process's memory."""

import threading
from collections import OrderedDict
from typing import Annotated

from fastapi import APIRouter, Depends

from aitp import scenarios
from aitp.platform.errors import Conflict, NotFound
from aitp.platform.security import STAFF, Principal, Role, allow

router = APIRouter(prefix="/api/v1/demo", tags=["demonstration"])
Viewer = Annotated[Principal, Depends(allow(*STAFF, Role.ADMIN))]
runs: OrderedDict[str, scenarios.Run] = OrderedDict()


@router.get("/scenarios", summary="The six demonstration scenarios")
def list_scenarios(_: Viewer) -> dict:
    return {
        "scenarios": [{"number": n, "title": t, "summary": s} for n, (t, s) in scenarios.TITLES.items()],
        "runs": [r.view() for r in reversed(runs.values())],
    }


@router.post("/scenarios/{number}/runs", status_code=202, summary="Start a scenario")
def start(number: int, _: Viewer) -> dict:
    if number not in scenarios.STORIES:
        raise NotFound("No such scenario")
    if sum(r.status == "RUNNING" for r in runs.values()) >= 3:
        raise Conflict("Wait for a running scenario to finish")
    run = scenarios.Run(number)
    runs[run.id] = run
    while len(runs) > 30:
        runs.popitem(last=False)
    threading.Thread(target=scenarios.play, args=(run,), daemon=True).start()
    return run.view()


@router.get("/runs/{run_id}", summary="Progress of a scenario")
def get_run(run_id: str, _: Viewer) -> dict:
    if run_id not in runs:
        raise NotFound("No such run")
    return runs[run_id].view()
