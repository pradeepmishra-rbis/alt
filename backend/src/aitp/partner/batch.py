"""Batch channel: a folder that stands in for an SFTP drop.

Each data file comes with <name>.manifest.json giving its SHA-256, record count and amount total.
"""

import csv
import hashlib
import io
import json
import logging
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import ValidationError

from aitp.config import get_settings
from aitp.contexts.reconciliation import service as reconciliation
from aitp.contexts.reconciliation.service import StatementRecord
from aitp.platform import audit
from aitp.platform.db import session_scope

log = logging.getLogger("aitp.batch")


def write_file(folder: Path, name: str, records: list[dict]) -> Path:
    """Produce a file and its manifest the way a sponsor would."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    if name.endswith(".json"):
        body = json.dumps(records, default=str)
    else:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(StatementRecord.model_fields))
        writer.writeheader()
        writer.writerows(records)
        body = buffer.getvalue()
    manifest = {
        "sha256": hashlib.sha256(body.encode()).hexdigest(),
        "record_count": len(records),
        "amount_total": str(sum((Decimal(str(r["amount"])) for r in records), Decimal(0))),
    }
    path.write_text(body, newline="")
    (folder / f"{name}.manifest.json").write_text(json.dumps(manifest))
    return path


def process(filename: str, body: bytes, manifest: dict) -> dict:
    """Load one file. Wrong checksum, count or total rejects the whole file; bad rows are reported and skipped."""
    digest = hashlib.sha256(body).hexdigest()
    with session_scope() as session:

        def finish(status: str, problems: list, count=0, loaded=0, total=Decimal(0)) -> dict:
            row = reconciliation.register_file(
                session,
                filename=filename[:200],
                sha256=digest,
                status=status,
                record_count=count,
                loaded_count=loaded,
                control_total=total,
                problems=problems,
            )
            audit.record(
                session,
                f"file:{row.id}",
                "batch",
                "service",
                f"file.{status.lower()}",
                filename=filename,
                problems=len(problems),
            )
            return {
                "id": row.id,
                "filename": filename,
                "status": status,
                "records": count,
                "loaded": loaded,
                "problems": problems,
            }

        if reconciliation.file_already_loaded(session, digest):
            return finish("DUPLICATE", ["This exact file was already loaded."])
        if digest != manifest.get("sha256"):
            return finish("REJECTED", ["Checksum does not match the manifest."])
        try:
            rows = _parse(filename, body)
            total = sum((Decimal(str(r.get("amount", ""))) for r in rows), Decimal(0))
            promised = Decimal(str(manifest.get("amount_total")))
        except (ValueError, InvalidOperation, UnicodeDecodeError) as error:
            return finish("REJECTED", [f"File cannot be read: {type(error).__name__}"])
        if len(rows) != manifest.get("record_count"):
            return finish("REJECTED", [f"Manifest promises {manifest.get('record_count')} records; found {len(rows)}."])
        if total != promised:
            return finish("REJECTED", [f"Manifest total {promised}; file total {total}."], len(rows), 0, total)
        good, problems = [], []
        for number, row in enumerate(rows, start=1):
            try:
                good.append(StatementRecord.model_validate(row))
            except ValidationError as error:
                fields = ", ".join(str(e["loc"][0]) for e in error.errors() if e["loc"])
                problems.append(f"Row {number}: check {fields or 'values'}")
        result = finish("PARTIAL" if problems else "LOADED", problems, len(rows), len(good), total)
        reconciliation.ingest(session, good, "FILE", result["id"])
        return result


def _parse(filename: str, body: bytes) -> list[dict]:
    content = body.decode("utf-8")
    if filename.endswith(".json"):
        rows = json.loads(content)
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError("expected a list of records")
        return rows
    if filename.endswith(".csv"):
        return list(csv.DictReader(io.StringIO(content)))
    raise ValueError("unsupported file type")


def sweep() -> list[dict]:
    """Pick up complete drops, load them, and move them to the processed folder."""
    folder = Path(get_settings().inbound_dir)
    done = folder.parent / "processed"
    results: list[dict] = []
    if not folder.exists():
        return results
    done.mkdir(parents=True, exist_ok=True)
    for manifest in sorted(folder.glob("*.manifest.json")):
        data = folder / manifest.name.removesuffix(".manifest.json")
        if not data.is_file():
            continue
        try:
            promised = json.loads(manifest.read_text())
        except ValueError:
            promised = {}
        result = process(data.name, data.read_bytes(), promised if isinstance(promised, dict) else {})
        results.append(result)
        for f in (data, manifest):
            f.replace(done / f"{result['id']}-{f.name}")
        log.info("file processed", extra={"fields": result})
    return results
