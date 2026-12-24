"""Drops sample sponsor files in the inbound folder to show the batch controls. The worker picks them up.

Run with: docker compose exec worker python -m aitp.partner.sample_files
"""

import json
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from aitp.config import get_settings
from aitp.partner.batch import write_file
from aitp.partner.sponsor import get_sponsor


def main() -> None:
    inbound = Path(get_settings().inbound_dir)
    folder = Path(tempfile.mkdtemp())  # prepared out of sight, so the worker never sees half a file
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    records = get_sponsor().statement()[-5:]
    if not records:
        raise SystemExit("The sponsor has no statement lines yet. Run scenario 1 first.")

    good = write_file(folder, f"{stamp}-1-good.csv", records)
    write_file(folder, f"{stamp}-2-json.json", [{**r, "description": "Same records as JSON"} for r in records])

    bad_row = [*records[:-1], {**records[-1], "value_date": "not a date"}]
    write_file(folder, f"{stamp}-3-one-bad-row.csv", bad_row)

    altered = write_file(folder, f"{stamp}-4-altered.csv", records)
    altered.write_text(altered.read_text() + "\n")  # changed after the manifest was made

    total = write_file(folder, f"{stamp}-5-wrong-total.csv", records[:-1])
    manifest = folder / f"{total.name}.manifest.json"
    manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "amount_total": "1.00"}))

    again = folder / f"{stamp}-6-sent-twice.csv"
    again.write_bytes(good.read_bytes())
    (folder / f"{again.name}.manifest.json").write_bytes((folder / f"{good.name}.manifest.json").read_bytes())
    for path in sorted(folder.iterdir(), key=lambda p: p.name.endswith(".manifest.json")):
        shutil.copyfile(path, inbound / path.name)  # manifests last: a file counts only once its manifest is there
    print(f"Wrote six files to {inbound}. See Reconciliation, Files.")


if __name__ == "__main__":
    main()
