#!/usr/bin/env python3
"""Export ANI groups with all prefix/ANI mappings to CSV.

This script is intended to confirm whether ANI mapping collections can be
retrieved beyond the UI's visible page size. It follows API paging links
(`paging.next` / `pagination.next`) for:
1) ANI groups
2) Prefixes within each ANI group

ANI values are read from each prefix record; paging links nested inside a
record are not followed.

Usage examples:
    python scripts/utilities/export_ani_groups_csv.py output.csv --login
    python scripts/utilities/export_ani_groups_csv.py output.csv --domain-id 123456
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from pathlib import Path
import requests
from tqdm import tqdm

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from five9.client import Five9AdminClient
from scripts.common import setup_logging

logger = logging.getLogger(__name__)


def _next_link(payload: dict) -> str | None:
    paging = payload.get("paging") or payload.get("pagination") or {}
    if not isinstance(paging, dict):
        return None
    return paging.get("next")


def _extract_items(payload) -> list:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        items = payload.get("items", [])
        return items if isinstance(items, list) else []
    return []


def paged_get_all(
    client: Five9AdminClient,
    path: str,
    page_limit: int | None = None,
    limit_param: str = "pageLimit",
) -> list:
    """Fetch all items from an endpoint by following paging.next links."""
    url = client._url(path)
    params = {}
    if page_limit:
        params[limit_param] = page_limit

    all_items = []
    while True:
        resp = client.session.get(url, params=params or None)
        resp.raise_for_status()
        data = resp.json()
        all_items.extend(_extract_items(data))

        if not isinstance(data, dict):
            break

        nxt = _next_link(data)
        if not nxt:
            break

        if nxt.startswith("http://") or nxt.startswith("https://"):
            url = nxt
        else:
            url = client._url(nxt)
        params = None

    return all_items


def _ani_group_name(group) -> str:
    if hasattr(group, "get"):
        name = group.get("name")
        if name:
            return str(name)
    return ""


def _ani_group_id(group) -> str:
    def _coerce_id(value) -> str | None:
        if isinstance(value, (str, int)):
            return str(value)
        if isinstance(value, dict):
            for nested_key in ("aniGroupId", "id", "groupId", "uri"):
                nested_value = value.get(nested_key)
                if isinstance(nested_value, (str, int)):
                    if nested_key == "uri":
                        return str(nested_value).rstrip("/").split("/")[-1]
                    return str(nested_value)
        return None

    if hasattr(group, "id"):
        try:
            value = _coerce_id(group.id)
            if value:
                return value
        except Exception:
            pass

    if hasattr(group, "get"):
        for key in ("aniGroupId", "id", "groupId", "aniGroup"):
            value = _coerce_id(group.get(key))
            if value is not None:
                return value

    raise KeyError("Could not determine ANI group id")


def _prefix_value(item) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("prefix", "name", "id", "value"):
            value = item.get(key)
            if isinstance(value, (str, int)):
                return str(value)
    return str(item)


def _ani_value(item) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("ani", "phoneNumber", "name", "id", "value"):
            value = item.get(key)
            if isinstance(value, (str, int)):
                return str(value)
    return str(item)


def _extract_anis_from_prefix_item(prefix_item) -> list[str]:
    """Extract ANI values from a prefix payload item.

    The routes API payload shape can vary by tenant/version, so we probe a set
    of likely keys that may contain ANI collections.
    """
    if not isinstance(prefix_item, dict):
        return []

    ani_list_keys = (
        "anis",
        "associatedAnis",
        "aniNumbers",
        "aniList",
        "phoneNumbers",
        "numbers",
        "items",
    )
    for key in ani_list_keys:
        value = prefix_item.get(key)
        if isinstance(value, list):
            return [_ani_value(item) for item in value]

    # Some payloads may include a single ANI field instead of a list.
    for key in ("associatedAni", "ani", "phoneNumber", "number"):
        value = prefix_item.get(key)
        if isinstance(value, (str, int)):
            return [str(value)]

    return []


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export all ANI group prefix/ANI mappings to CSV (with paging)."
    )
    parser.add_argument("output_csv", type=Path, help="Output CSV path")
    parser.add_argument("--domain-id", help="Domain ID for token-file auth")
    parser.add_argument("--login", action="store_true", help="Use interactive username/password login")
    parser.add_argument("--api-host", help="API host override for --login")
    parser.add_argument(
        "--page-limit",
        type=int,
        default=100,
        help="Requested pageLimit for list calls (mirrors browser inspector usage)",
    )
    parser.add_argument(
        "--include-empty-prefixes",
        action="store_true",
        help="Include a row for prefixes that currently have no ANI mappings",
    )
    parser.add_argument(
        "--min-request-interval",
        type=float,
        default=0.3,
        help="Minimum delay between API requests in seconds (default: 0.3)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    setup_logging("export_ani_groups_csv")

    if args.login:
        client = Five9AdminClient.from_credentials(
            api_host=args.api_host,
            min_request_interval=args.min_request_interval,
        )
    else:
        if not args.domain_id:
            logger.error("--domain-id is required when not using --login")
            return 2
        client = Five9AdminClient(
            domain_id=args.domain_id,
            min_request_interval=args.min_request_interval,
        )

    try:
        groups = paged_get_all(
            client,
            f"/routes/v1/domains/{client.domain_id}/ani-groups",
            page_limit=args.page_limit,
            limit_param="pageLimit",
        )
    except requests.HTTPError as exc:
        logger.error("Failed to list ANI groups: %s", exc)
        if exc.response is not None and exc.response.text:
            logger.error(exc.response.text)
        return 1

    out_path = args.output_csv.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    rows_written = 0
    groups_seen = 0
    prefixes_seen = 0
    anis_seen = 0
    prefixes_with_no_ani_field = 0

    logger.info(
        "Starting export: "
        f"groups={len(groups)} page_limit={args.page_limit} "
        f"min_request_interval={args.min_request_interval}s"
    )

    with out_path.open("w", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["ani_group_id", "ani_group_name", "prefix", "ani"],
        )
        writer.writeheader()

        for group in tqdm(groups, desc="ANI groups", unit="group"):
            groups_seen += 1
            group_id = _ani_group_id(group)
            group_name = _ani_group_name(group)
            display_name = group_name or "<unnamed>"

            prefixes_path = f"/routes/v1/domains/{client.domain_id}/ani-groups/{group_id}/prefixes"
            prefixes = paged_get_all(
                client,
                prefixes_path,
                page_limit=args.page_limit,
                limit_param="pageLimit",
            )
            logger.debug(
                "group_id=%s name=%r prefixes=%d", group_id, display_name, len(prefixes)
            )

            for prefix_item in prefixes:
                prefixes_seen += 1
                prefix = _prefix_value(prefix_item)
                anis = _extract_anis_from_prefix_item(prefix_item)

                if not anis:
                    prefixes_with_no_ani_field += 1

                if not anis and args.include_empty_prefixes:
                    writer.writerow(
                        {
                            "ani_group_id": group_id,
                            "ani_group_name": group_name,
                            "prefix": prefix,
                            "ani": "",
                        }
                    )
                    rows_written += 1

                for ani_item in anis:
                    ani = _ani_value(ani_item)
                    writer.writerow(
                        {
                            "ani_group_id": group_id,
                            "ani_group_name": group_name,
                            "prefix": prefix,
                            "ani": ani,
                        }
                    )
                    rows_written += 1
                    anis_seen += 1


    logger.info("Export complete: %s", out_path)
    logger.info("ANI groups processed: %d", groups_seen)
    logger.info("Prefixes processed: %d", prefixes_seen)
    logger.info("ANI mappings exported: %d", anis_seen)
    logger.info("CSV rows written: %d", rows_written)
    if prefixes_with_no_ani_field:
        logger.info(
            "Note: %d prefixes did not include an ANI list field in the prefixes payload.",
            prefixes_with_no_ani_field,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())