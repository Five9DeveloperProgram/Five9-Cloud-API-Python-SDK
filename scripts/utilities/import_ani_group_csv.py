#!/usr/bin/env python3
"""
Import ANI groups and ANI-to-prefix mappings from a CSV file.

Supported CSV formats:

Headered, with one mapping per row:
    ANI Group Name,ANI,AreaCode
    Example Group,<10-digit-ANI>,<area-code>

Legacy (no header):
    STATE,PHONE_NUMBER,"AREACODE1,AREACODE2,..."

- For legacy files, the ANI group name is taken from the filename.
- Phone numbers and area codes are expected without country code; +1 is prepended.
- Existing ANI groups are reused; missing groups are created.
- Each area code becomes a prefix; the phone number is mapped to every prefix.

Usage:
    python scripts/utilities/import_ani_group_csv.py path/to/file.csv --login --dry-run
    python scripts/utilities/import_ani_group_csv.py path/to/file.csv --login --api-host https://api.alpha.us.five9.net
    python scripts/utilities/import_ani_group_csv.py path/to/file.csv --domain-id <DOMAIN_ID> --dry-run
"""

import argparse
import csv
import logging
import re
import sys
from pathlib import Path

import requests
from tqdm import tqdm

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from five9.client import Five9AdminClient
from scripts.common import setup_logging

logger = logging.getLogger(__name__)


def e164(number: str) -> str:
    """Prepend +1 to a bare US number or area code if not already E.164."""
    number = number.strip()
    if not number.startswith("+"):
        number = "+1" + number
    return number


_STATE_RE = re.compile(r"^[A-Za-z]{2}$")
_PHONE10_RE = re.compile(r"^\d{10}$")
_AREACODE_RE = re.compile(r"^\d{3}$")


def _is_state(val: str) -> bool:
    return bool(_STATE_RE.match(val.strip()))


def _is_phone10(val: str) -> bool:
    return bool(_PHONE10_RE.match(val.strip()))


def _is_prefixes(val: str) -> bool:
    """True if the cell looks like one or more comma-separated 3-digit area codes."""
    parts = [p.strip() for p in val.split(",") if p.strip()]
    return bool(parts) and all(_AREACODE_RE.match(p) for p in parts)


def detect_columns(sample_row: list[str]) -> dict[str, int]:
    """Infer which column index holds state, ani, and prefixes.

    Returns a dict with keys 'state', 'ani', 'prefixes' mapped to column indices.
    Falls back to (0, 1, 2) if detection is ambiguous.
    """
    cols = {"state": None, "ani": None, "prefixes": None}
    for i, cell in enumerate(sample_row):
        cell = cell.strip()
        if cols["state"] is None and _is_state(cell):
            cols["state"] = i
        elif cols["prefixes"] is None and _is_prefixes(cell):
            cols["prefixes"] = i
        elif cols["ani"] is None and _is_phone10(cell):
            cols["ani"] = i

    # Fall back gracefully
    if any(v is None for v in cols.values()):
        logger.warning(
            "Column auto-detection incomplete for row %s; falling back to order (state=0, ani=1, prefixes=2)",
            sample_row,
        )
        cols = {"state": 0, "ani": 1, "prefixes": 2}
    else:
        logger.info("Detected columns: state=%d, ani=%d, prefixes=%d", cols["state"], cols["ani"], cols["prefixes"])
    return cols


def parse_csv(path: Path) -> list[dict]:
    """Parse headered multi-group or legacy single-group CSV data."""
    rows = []
    cols = None
    group_name = path.stem
    with path.open(newline="") as fh:
        reader = csv.reader(fh)
        for line_number, row in enumerate(reader, start=1):
            if not row or all(cell.strip() == "" for cell in row):
                continue
            if len(row) < 3:
                logger.warning("Skipping short row: %s", row)
                continue
            if cols is None:
                headers = {cell.strip().lower(): index for index, cell in enumerate(row)}
                required_headers = {"ani group name", "ani", "areacode"}
                if required_headers.issubset(headers):
                    cols = {
                        "group": headers["ani group name"],
                        "ani": headers["ani"],
                        "prefixes": headers["areacode"],
                    }
                    logger.info("Column mapping: group=ANI Group Name, ani=ANI, prefixes=AreaCode")
                    continue

                cols = detect_columns(row)

            row_group_name = row[cols["group"]].strip() if "group" in cols else group_name
            ani_value = row[cols["ani"]].strip()
            prefix_values = [p.strip() for p in row[cols["prefixes"]].split(",") if p.strip()]
            if not row_group_name or not _is_phone10(ani_value) or not all(_AREACODE_RE.match(p) for p in prefix_values):
                raise ValueError(f"Invalid ANI mapping at line {line_number}: {row}")

            rows.append(
                {
                    "group_name": row_group_name,
                    "ani": e164(ani_value),
                    "prefixes": [e164(prefix) for prefix in prefix_values],
                }
            )
    return rows


def find_group_by_name(groups, name: str):
    for g in groups:
        group_name = g.get("name")
        if isinstance(group_name, str) and group_name.casefold() == name.casefold():
            return g
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Import ANI group from CSV")
    parser.add_argument("csv_file", type=Path, help="Path to input CSV file")
    parser.add_argument("--domain-id", help="Domain ID for token-file auth")
    parser.add_argument("--login", action="store_true", help="Interactive username/password login")
    parser.add_argument("--api-host", help="API host override (e.g. https://api.alpha.us.five9.net)")
    parser.add_argument("--dry-run", action="store_true", help="Print actions without making any changes")
    parser.add_argument(
        "--min-request-interval",
        type=float,
        default=0.3,
        help="Minimum seconds between API request starts (default: 0.3)",
    )
    parser.add_argument(
        "--group",
        action="append",
        dest="selected_groups",
        help="Import only this ANI group (repeat for multiple groups)",
    )
    args = parser.parse_args()

    setup_logging("import_ani_group_csv")

    csv_path = args.csv_file.resolve()
    if not csv_path.exists():
        logger.error("CSV file not found: %s", csv_path)
        return 1

    try:
        rows = parse_csv(csv_path)
    except ValueError as exc:
        logger.error("%s", exc)
        return 1
    if not rows:
        logger.info("No rows found in CSV; nothing to do.")
        return 0

    rows_by_group = {}
    for row in rows:
        rows_by_group.setdefault(row["group_name"], []).append(row)
    if args.selected_groups:
        unknown_groups = sorted(set(args.selected_groups) - set(rows_by_group))
        if unknown_groups:
            parser.error(f"ANI group(s) not found in CSV: {', '.join(unknown_groups)}")
        rows_by_group = {
            name: group_rows
            for name, group_rows in rows_by_group.items()
            if name in args.selected_groups
        }
        rows = [row for group_rows in rows_by_group.values() for row in group_rows]
    logger.info(f"Parsed {len(rows)} row(s) for {len(rows_by_group)} ANI group(s)")

    if args.dry_run:
        for group_name, group_rows in rows_by_group.items():
            mapping_count = sum(len(row["prefixes"]) for row in group_rows)
            logger.info(f"[dry-run] Would ensure ANI group {group_name!r} exists ({mapping_count} mappings)")
            for row in group_rows:
                for prefix in row["prefixes"]:
                    logger.info(f"[dry-run]   map {row['ani']} → prefix {prefix}")
        return 0

    # --- Authenticate ---
    logger.info(f"Minimum API request interval: {args.min_request_interval}s")
    if args.login:
        client = Five9AdminClient.from_credentials(
            api_host=args.api_host,
            min_request_interval=args.min_request_interval,
        )
    else:
        if not args.domain_id:
            parser.error("--domain-id is required when not using --login")
        client = Five9AdminClient(
            domain_id=args.domain_id,
            min_request_interval=args.min_request_interval,
        )

    # --- Resolve or create ANI groups ---
    logger.info("Fetching existing ANI groups...")
    try:
        groups = client.unofficial.ani_groups.list()
    except requests.HTTPError as exc:
        logger.error("Error fetching ANI groups: %s", exc)
        return 1

    errors = []
    total = sum(len(row["prefixes"]) for row in rows)
    with tqdm(total=total, unit="mapping") as bar:
        for group_name, group_rows in rows_by_group.items():
            group = find_group_by_name(groups, group_name)
            if group is None:
                logger.info("Creating ANI group %r", group_name)
                try:
                    group = client.unofficial.ani_groups.create({"name": group_name, "description": ""})
                    groups.append(group)
                except requests.HTTPError as exc:
                    logger.error("Error creating ANI group %r: %s", group_name, exc)
                    if exc.response is not None:
                        logger.error(exc.response.text)
                    return 1
            else:
                logger.info("ANI group %r already exists; reusing it", group_name)

            if not hasattr(group, "add_ani"):
                group_id = group.id if hasattr(group, "id") else group.get("aniGroupId")
                group = client.unofficial.ani_groups.get(group_id)

            logger.info("Using ANI group %r id=%s", group_name, group.id)

            for row in group_rows:
                ani = row["ani"]
                for prefix in row["prefixes"]:
                    bar.set_description(f"{group_name}: {ani} → {prefix}")
                    try:
                        group.add_ani(prefix, ani)
                        logger.debug("[%s] Mapped %s → %s", group_name, ani, prefix)
                    except requests.HTTPError as exc:
                        body = exc.response.text if exc.response is not None else ""
                        status = exc.response.status_code if exc.response is not None else exc
                        msg = f"[{group_name}] Failed to map {ani} → {prefix}: {status} {body}"
                        logger.warning(msg)
                        errors.append(msg)
                    finally:
                        bar.update(1)

    if errors:
        logger.error("%d of %d mapping(s) failed; see the warnings above.", len(errors), total)
        return 1

    logger.info("All %d ANI mapping(s) applied successfully.", total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
