#!/usr/bin/env python3
"""
Remove duplicate field entries from campaign profile field layouts.

Some profiles become corrupted with duplicate field entries, which prevents
them from saving. This script detects and removes duplicates, keeping the
first occurrence of each field.

Duplicates are identified by the field's (type, fieldDetail.id, fieldDetail.name)
tuple. Fields without a fieldDetail (e.g. system fields with only a "type") are
keyed by (type, title) instead.

Usage:
  # Dry-run all profiles (login flow):
    python scripts/utilities/dedup_profile_fields.py --login --dry-run

  # Fix a specific profile by ID:
    python scripts/utilities/dedup_profile_fields.py --login --profile-id 12345 --dry-run

  # Fix all profiles using token auth:
    python scripts/utilities/dedup_profile_fields.py 123456 --dry-run
"""

import argparse
import logging
import sys
import time
from pathlib import Path

from tqdm import tqdm

# Ensure the repo root is on sys.path so `five9` package can be imported
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from five9 import Five9AdminClient
from scripts.common import setup_logging

logger = logging.getLogger(__name__)


def field_key(field: dict) -> tuple:
    """Return a hashable key that uniquely identifies a field entry."""
    detail = field.get("fieldDetail")
    if detail:
        return (field.get("type"), detail.get("id"), detail.get("name"))
    # System/built-in fields without fieldDetail
    return (field.get("type"), field.get("title"))


def dedup_fields(fields: list[dict]) -> tuple[list[dict], int]:
    """Remove duplicate fields, keeping the first occurrence.

    Returns (deduped_fields, count_removed).
    """
    seen = set()
    result = []
    for f in fields:
        key = field_key(f)
        if key in seen:
            continue
        seen.add(key)
        result.append(f)
    return result, len(fields) - len(result)


def process_profile(client, profile, *, dry_run: bool) -> str:
    """Process a single profile. Returns a status string."""
    pid = profile.get("campaignProfileId") or profile["id"]
    name = profile.get("name", pid)

    fields = profile.get("fields", [])
    deduped, removed_count = dedup_fields(fields)

    if removed_count == 0:
        return "no_dupes"

    # Show which fields had duplicates
    seen = set()
    dupe_names = []
    for f in fields:
        key = field_key(f)
        if key in seen:
            detail = f.get("fieldDetail")
            label = detail.get("name") if detail else f.get("title", "???")
            dupe_names.append(label)
        else:
            seen.add(key)

    if dry_run:
        logger.info(f"{name} ({pid}): {removed_count} duplicate(s) — {', '.join(dupe_names)} — DRY-RUN would update")
        return "would_update"

    profile["fields"] = deduped
    # Get the resource object and update it
    profile_obj = client.unofficial.campaign_profiles.get(pid)
    profile_obj["fields"] = deduped
    profile_obj.update()
    logger.info(f"{name} ({pid}): {removed_count} duplicate(s) — {', '.join(dupe_names)} — UPDATED")
    time.sleep(0.25)
    return "updated"


def main():
    parser = argparse.ArgumentParser(
        description="Remove duplicate field entries from campaign profile layouts."
    )
    parser.add_argument(
        "domain_id",
        nargs="?",
        default=None,
        help="Five9 domain ID (e.g. 123456). Optional with --login (auto-detected).",
    )
    parser.add_argument(
        "--profile-id",
        default=None,
        help="Target a specific campaign profile by ID. If omitted, all profiles are checked.",
    )
    parser.add_argument(
        "--profile-name",
        default=None,
        help="Target a specific campaign profile by name.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be changed without making updates.",
    )
    parser.add_argument(
        "--trial-run",
        action="store_true",
        help="Perform a real update on only the first eligible profile.",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="Authenticate with username/password instead of auth.token file.",
    )
    parser.add_argument(
        "--api-host",
        default=None,
        help="API host URL (e.g. https://api.prod.us.five9.net). Prompted if omitted with --login.",
    )
    args = parser.parse_args()

    setup_logging("dedup_profile_fields")

    if args.login:
        client = Five9AdminClient.from_credentials(api_host=args.api_host)
    else:
        if not args.domain_id:
            parser.error("domain_id is required when not using --login")
        client = Five9AdminClient(domain_id=args.domain_id)

    updated = 0
    skipped_default = 0
    skipped_no_dupes = 0
    errors = 0

    target_profile_id = args.profile_id

    # Resolve --profile-name to an ID
    if args.profile_name:
        logger.info(f"Looking up profile by name: '{args.profile_name}'...")
        profiles = client.unofficial.campaign_profiles.list()
        match = [p for p in profiles if p["name"] == args.profile_name]
        if not match:
            logger.error(f"No campaign profile found with name '{args.profile_name}'")
            sys.exit(1)
        if len(match) > 1:
            logger.warning(f"{len(match)} profiles match that name, using first.")
        target_profile_id = match[0]["campaignProfileId"]
        logger.info(f"Resolved to profile ID: {target_profile_id}")

    if target_profile_id:
        # ── Single profile mode ──────────────────────────────────────
        logger.info(f"Fetching campaign profile {target_profile_id}...")
        try:
            profile = client.unofficial.campaign_profiles.get(target_profile_id)
        except Exception as e:
            logger.error(f"fetching profile {target_profile_id}: {e}")
            sys.exit(1)

        name = profile.get("name", args.profile_id)
        logger.info(f"Profile: {name}")
        logger.info(f"fieldViewMode: {profile.get('fieldViewMode')}")
        logger.info(f"Field count: {len(profile.get('fields', []))}")

        try:
            status = process_profile(client, profile, dry_run=args.dry_run)
        except Exception as e:
            logger.error(f"updating profile: {e}")
            sys.exit(1)

        if status == "no_dupes":
            logger.info("No duplicate fields found.")
        elif status in ("updated", "would_update"):
            updated = 1

    else:
        # ── All profiles mode ────────────────────────────────────────
        logger.info("Fetching campaign profiles...")
        profiles = client.unofficial.campaign_profiles.list()
        logger.info(f"Found {len(profiles)} campaign profiles.")

        for profile_summary in tqdm(profiles, desc="Profiles", unit="profile"):
            pid = profile_summary["campaignProfileId"]
            name = profile_summary["name"]

            try:
                profile = client.unofficial.campaign_profiles.get(pid)
            except Exception as e:
                logger.error(f"Error fetching '{name}' ({pid}): {e}")
                errors += 1
                continue

            if profile.get("fieldViewMode") != "APPLY_CUSTOM_CAMPAIGN_SETTINGS":
                skipped_default += 1
                continue

            try:
                status = process_profile(client, profile, dry_run=args.dry_run)
            except Exception as e:
                logger.error(f"Error updating '{name}' ({pid}): {e}")
                errors += 1
                continue

            if status == "no_dupes":
                skipped_no_dupes += 1
            elif status in ("updated", "would_update"):
                updated += 1
                if args.trial_run and status == "updated":
                    logger.info("TRIAL-RUN: stopping after first update.")
                    break

        # ── Summary ──────────────────────────────────────────────────
        action = "Would update" if args.dry_run else "Updated"
        summary = (
            f"\n── Summary ──\n"
            f"  {action}: {updated}\n"
            f"  Skipped (default layout): {skipped_default}\n"
            f"  Skipped (no duplicates): {skipped_no_dupes}\n"
            f"  Errors: {errors}"
        )
        logger.info(summary)


if __name__ == "__main__":
    main()
