#!/usr/bin/env python3
"""Apply do-not-dial behavior to named dispositions in filtered campaigns.

Examples:
    python scripts/examples/update_campaign_disposition_behaviors.py \
        --login --campaign-filter 'name==^Sales*' \
        --disposition 'Not Interested' --limit 5 --dry-run

    python scripts/examples/update_campaign_disposition_behaviors.py 123456 \
        --campaign-filter 'name==^Sales*' --disposition 'Not Interested'
"""

import argparse
import copy
import logging
import sys
from pathlib import Path

import requests
from tqdm import tqdm

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from five9 import Five9AdminClient
from scripts.common import setup_logging


logger = logging.getLogger(__name__)


def build_do_not_dial_payload(current: dict) -> dict:
    """Transform a disposition-type response into the HAR-observed desired payload."""
    payload = copy.deepcopy(current)
    payload["type"] = "DO_NOT_DIAL_DISPOSITION"
    payload["doNotDialDisposition"] = {
        "applyToAllNumbersInContactRecord": True,
    }
    payload.pop("doNotCallDisposition", None)
    payload.pop("redialDisposition", None)
    payload.pop("finalDisposition", None)
    return payload


def has_desired_behavior(current: dict) -> bool:
    """Return whether the behavior already matches the desired effective state."""
    settings = current.get("doNotDialDisposition") or {}
    return (
        current.get("type") == "DO_NOT_DIAL_DISPOSITION"
        and settings.get("applyToAllNumbersInContactRecord") is True
        and settings.get("numberReactivationTimer") is None
    )


def positive_int(value: str) -> int:
    """Parse a strictly positive integer for batch limits."""
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def is_unauthorized(exc: requests.HTTPError) -> bool:
    """Return whether an HTTP error is an authentication failure."""
    return exc.response is not None and exc.response.status_code == 401


def select_campaigns(campaigns: list, start_at: str | None, limit: int | None) -> list:
    """Slice a name-sorted campaign list for resume and batch operation."""
    selected = campaigns
    if start_at is not None:
        try:
            start_index = next(
                index
                for index, campaign in enumerate(campaigns)
                if campaign.get("name") == start_at
            )
        except StopIteration as exc:
            raise ValueError(f"campaign not found: {start_at}") from exc
        selected = campaigns[start_index:]
    if limit is not None:
        selected = selected[:limit]
    return selected


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Apply do-not-dial behavior with no reactivation timer to selected "
            "dispositions in campaigns matching a Five9 API filter."
        )
    )
    parser.add_argument(
        "domain_id",
        nargs="?",
        help="Five9 domain ID. Optional with --login (auto-detected).",
    )
    parser.add_argument(
        "--campaign-filter",
        required=True,
        help="Raw Five9 campaign filter, for example 'name==^Sales*'.",
    )
    parser.add_argument(
        "--disposition",
        action="append",
        dest="dispositions",
        required=True,
        help="Disposition name to update. Repeatable.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect and report changes without sending PUT requests.",
    )
    parser.add_argument(
        "--limit",
        type=positive_int,
        help="Process at most this many campaigns from the filtered, name-sorted list.",
    )
    parser.add_argument(
        "--start-at",
        metavar="CAMPAIGN_NAME",
        help="Resume at this exact campaign name in the filtered, name-sorted list.",
    )
    parser.add_argument(
        "--trial-run",
        action="store_true",
        help="Stop after the first real disposition update.",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="Authenticate with username/password instead of auth.token.",
    )
    parser.add_argument(
        "--api-host",
        help="API host override; prompted if omitted with --login.",
    )
    args = parser.parse_args()
    if not args.login and not args.domain_id:
        parser.error("domain_id is required when not using --login")
    return args


def main() -> int:
    args = parse_args()
    setup_logging("update_campaign_disposition_behaviors")

    if args.login:
        client = Five9AdminClient.from_credentials(api_host=args.api_host)
    else:
        client = Five9AdminClient(domain_id=args.domain_id)

    target_names = set(args.dispositions)
    campaigns = client.campaigns.list(
        sort="name", filter=args.campaign_filter, pageLimit=100
    )
    matched_count = len(campaigns)
    try:
        campaigns = select_campaigns(campaigns, args.start_at, args.limit)
    except ValueError as exc:
        logger.error(f"{exc}")
        sys.exit(1)
    logger.info(f"Matched {matched_count} campaign(s); processing {len(campaigns)}")

    updated = 0
    unchanged = 0
    missing = 0
    errors = 0
    authentication_failed = False

    for campaign in tqdm(campaigns, desc="Campaigns", unit="campaign"):
        campaign_name = campaign.get("name", campaign.id)
        try:
            matches = campaign.dispositions.find_by_names(target_names)
        except requests.HTTPError as exc:
            logger.exception(
                "Failed to resolve dispositions for %s: %s", campaign_name, exc
            )
            errors += 1
            if is_unauthorized(exc):
                logger.error("Authentication failed after retry; stopping the batch")
                authentication_failed = True
                break
            continue

        found_names = {disposition.get("name") for disposition in matches}
        for name in sorted(target_names - found_names):
            logger.warning("%s: disposition not assigned: %s", campaign_name, name)
            missing += 1

        for disposition in matches:
            disposition_name = disposition.get("name", disposition.id)
            try:
                behavior = client.unofficial.campaigns.disposition_behavior(disposition)
                current = behavior.get()
                if has_desired_behavior(current):
                    logger.info(
                        "%s / %s: already configured",
                        campaign_name,
                        disposition_name,
                    )
                    unchanged += 1
                    continue

                if args.dry_run:
                    logger.info("WOULD UPDATE %s: %s", campaign_name, disposition_name)
                else:
                    payload = build_do_not_dial_payload(current)
                    behavior.update(payload)
                    logger.info(
                        "%s / %s: updated successfully",
                        campaign_name,
                        disposition_name,
                    )
                updated += 1
            except requests.HTTPError as exc:
                logger.exception(
                    "Failed to update %s / %s: %s",
                    campaign_name,
                    disposition_name,
                    exc,
                )
                errors += 1
                if is_unauthorized(exc):
                    logger.error("Authentication failed after retry; stopping the batch")
                    authentication_failed = True
                    break

            if args.trial_run and not args.dry_run and updated:
                break

        if authentication_failed or (
            args.trial_run and not args.dry_run and updated
        ):
            break

    action = "Would update" if args.dry_run else "Updated"
    logger.info(
        f"\n{action}: {updated}\n"
        f"Already configured: {unchanged}\n"
        f"Missing assignments: {missing}\n"
        f"Errors: {errors}"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())