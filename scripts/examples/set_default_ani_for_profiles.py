#!/usr/bin/env python3
"""Set ANI settings on selected campaign profiles.

Dry-run is the default; pass --apply to send updates. Credentials are read
from FIVE9_USERNAME, FIVE9_PASSWORD, and FIVE9_API_HOST when set, or prompted
for by the client.

Example:
    python scripts/examples/set_default_ani_for_profiles.py \
        --include-keyword Sales --include-keyword Support \
        --default-ani <E.164-ANI> --default-group 'Group A'
"""

import argparse
import logging
import os
import sys
from pathlib import Path

import requests
from tqdm import tqdm

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from five9 import Five9AdminClient
from scripts.common import setup_logging

logger = logging.getLogger(__name__)


def resolve_ani_group_ids(client, group_names: list[str]) -> dict[str, str]:
    """Resolve each requested group name, failing on missing or duplicate names."""
    groups = client.unofficial.ani_groups.list()
    group_ids = {}
    for name in dict.fromkeys(group_names):
        matches = [group for group in groups if group.get("name") == name]
        if len(matches) != 1:
            available = sorted(str(group.get("name")) for group in groups)
            raise ValueError(
                f"Expected exactly one ANI group named {name!r}, found "
                f"{len(matches)}. Groups present: {available}"
            )
        group_ids[name] = str(matches[0].id)
    return group_ids


def current_state(settings: dict) -> dict:
    outbound = settings.get("outboundCalls", {})
    transfers = settings.get("transfersAndConferences", {})
    return {
        "outbound_group": (outbound.get("aniGroup") or {}).get("aniGroupId"),
        "apply_to_manual_calls": (outbound.get("aniGroup") or {}).get(
            "applyToManualCalls"
        ),
        "default_ani": outbound.get("defaultAni"),
        "transfer_group": (transfers.get("aniGroup") or {}).get("aniGroupId"),
        "transfer_ani": transfers.get("defaultAniForTransfers"),
        "conference_ani": transfers.get("defaultAniForConferences"),
    }


def desired_state(group_id: str, ani: str) -> dict:
    return {
        "outbound_group": group_id,
        "apply_to_manual_calls": True,
        "default_ani": ani,
        "transfer_group": group_id,
        "transfer_ani": ani,
        "conference_ani": ani,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--profile-name", help="Process the profile with exactly this name."
    )
    selection.add_argument(
        "--include-keyword",
        action="append",
        dest="include_keywords",
        help="Select profiles whose names contain this keyword; repeatable.",
    )
    parser.add_argument("--default-ani", required=True, help="E.164 ANI to apply.")
    parser.add_argument(
        "--default-group", required=True, help="ANI group for standard profiles."
    )
    parser.add_argument(
        "--aged-keyword",
        help="Optional profile-name marker for selecting a separate ANI group.",
    )
    parser.add_argument(
        "--aged-group", help="ANI group to use when the aged marker matches."
    )
    parser.add_argument(
        "--apply", action="store_true", help="Send updates (default is dry-run)."
    )
    args = parser.parse_args()

    if not args.profile_name and not args.include_keywords:
        parser.error("provide --profile-name or at least one --include-keyword")
    if bool(args.aged_keyword) != bool(args.aged_group):
        parser.error("--aged-keyword and --aged-group must be provided together")
    return args


def main() -> int:
    args = parse_args()
    setup_logging("set_default_ani_for_profiles")
    client = Five9AdminClient.from_credentials(
        username=os.environ.get("FIVE9_USERNAME"),
        password=os.environ.get("FIVE9_PASSWORD"),
        api_host=os.environ.get("FIVE9_API_HOST"),
    )

    requested_groups = [args.default_group]
    if args.aged_group:
        requested_groups.append(args.aged_group)
    try:
        group_ids = resolve_ani_group_ids(client, requested_groups)
    except ValueError as exc:
        logger.error("%s", exc)
        return 1

    profiles = client.unofficial.campaign_profiles.list(sort="name")
    if args.profile_name:
        targets = [profile for profile in profiles if profile.get("name") == args.profile_name]
        if len(targets) != 1:
            logger.error(
                "Expected one profile named %r, found %d", args.profile_name, len(targets)
            )
            return 1
    else:
        targets = [
            profile
            for profile in profiles
            if any(
                keyword in (profile.get("name") or "")
                for keyword in args.include_keywords
            )
        ]

    logger.info(f"ANI groups: {group_ids}")
    logger.info(f"{len(profiles)} profiles total; {len(targets)} selected")
    logger.info("MODE: %s", "APPLY" if args.apply else "DRY-RUN")

    changed = unchanged = errors = 0
    for profile in tqdm(targets, desc="Profiles", unit="profile"):
        name = profile.get("name") or "<unnamed>"
        use_aged_group = args.aged_keyword and args.aged_keyword in name
        group_name = args.aged_group if use_aged_group else args.default_group
        group_id = group_ids[group_name]
        want = desired_state(group_id, args.default_ani)

        try:
            settings = profile.ani_settings.get()
            have = current_state(settings)
            if have == want:
                logger.info(f"OK (already set)  {name} [{group_name}]")
                unchanged += 1
                continue

            diff = {key: (have[key], want[key]) for key in want if have[key] != want[key]}
            if not args.apply:
                logger.info(f"WOULD UPDATE      {name} -> {group_name}")
                for key, (old, new) in diff.items():
                    logger.info(f"      {key}: {old} -> {new}")
                changed += 1
                continue

            profile.ani_settings.update_settings(
                ani_group_id=group_id,
                default_ani=args.default_ani,
                apply_ani_group_to_manual_calls=True,
            )
            after = current_state(profile.ani_settings.get())
            if after != want:
                logger.error(f"VERIFY FAILED     {name}: got {after}")
                errors += 1
            else:
                logger.info(f"UPDATED           {name} -> {group_name}")
                changed += 1
        except requests.HTTPError as exc:
            body = exc.response.text if exc.response is not None else ""
            logger.error(f"{name}: {exc} {body[:200]}")
            errors += 1

    verb = "Updated" if args.apply else "Would update"
    logger.info(f"\n{verb}: {changed}\nAlready set: {unchanged}\nErrors: {errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())