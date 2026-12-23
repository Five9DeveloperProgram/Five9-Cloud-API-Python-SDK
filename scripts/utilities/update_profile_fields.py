#!/usr/bin/env python3
"""
Add and/or remove fields from all campaign profiles with custom field layouts.

All additions and removals are applied in a single PUT per profile.

Usage:
  # Remove Call.old_field and add Custom.example_field (labeled "Example Label"):
  python scripts/utilities/update_profile_fields.py --login \
    --remove Call.old_field \
    --add "Custom.example_field=Example Label" \
    --dry-run

  # Add a field (label defaults to the variable's fullName):
  python scripts/utilities/update_profile_fields.py --login --add Custom.some_field

  # Remove a field using token auth:
  python scripts/utilities/update_profile_fields.py 123456 --remove Call.old_field

    # Apply the layout from profile named "Default" to profiles without custom layouts:
    python scripts/utilities/update_profile_fields.py --login --default-layout-profile Default --dry-run
"""

import argparse
import copy
import logging
import sys
import time
from pathlib import Path

from tqdm import tqdm

# Ensure the repo root is on sys.path so `five9` package can be imported
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from five9 import Five9AdminClient
from scripts.common import setup_logging
from dedup_profile_fields import field_key, dedup_fields

logger = logging.getLogger(__name__)


def template_layout(template: dict) -> list:
    """The template's fields, refusing one that would blank other profiles."""
    fields = template.get("fields")
    if template.get("fieldViewMode") != "APPLY_CUSTOM_CAMPAIGN_SETTINGS" or not fields:
        raise ValueError("the template profile has no custom field layout to copy")
    return copy.deepcopy(fields)


def parse_add_spec(spec: str) -> tuple[str, str]:
    """Parse an --add spec like 'Custom.example_field=Example Label'.

    Returns (full_name, label). Label defaults to full_name if '=' is omitted.
    """
    if "=" in spec:
        full_name, label = spec.split("=", 1)
        return full_name.strip(), label.strip()
    return spec.strip(), spec.strip()


def resolve_variable(client: Five9AdminClient, full_name: str) -> dict:
    """Look up a variable by its full name (e.g. 'Custom.example_field').

    Resolves the variable group from the prefix before the first dot.
    """
    group_name = full_name.split(".")[0]

    # Fetch all variable groups and find by name
    all_groups = client.variable_groups.list()
    group = None
    for g in all_groups:
        if g["name"] == group_name:
            group = g
            break

    if not group:
        logger.error(f"Could not find '{group_name}' variable group.")
        sys.exit(1)

    # Fetch variables in that group
    group_id = group["variableGroupId"]
    all_variables = client.variables.list()
    variable = None
    for var in all_variables:
        if (var.get("variableGroup", {}).get("variableGroupId") == group_id 
            and var.get("fullName") == full_name):
            variable = var
            break

    if not variable:
        logger.error(f"Could not find '{full_name}' variable.")
        sys.exit(1)

    return variable


def build_field_entry(variable: dict, domain_id: str, label: str) -> dict:
    """Build a field layout entry from variable metadata."""
    var_id = variable["variableTypeId"]
    uri = f"/interactions/v1/domains/{domain_id}/variables/{var_id}"

    return {
        "title": label,
        "type": "CAV",
        "width": 100,
        "editable": True,
        "fieldDetail": {
            "id": var_id,
            "name": variable["fullName"],
            "uri": uri,
        },
    }


def main():
    parser = argparse.ArgumentParser(
        description="Add and/or remove fields from all custom campaign profile layouts."
    )
    parser.add_argument(
        "domain_id",
        nargs="?",
        default=None,
        help="Five9 domain ID (e.g. 123456). Optional with --login (auto-detected).",
    )
    parser.add_argument(
        "--add",
        action="append",
        default=[],
        metavar="VAR=LABEL",
        help="Field to add (e.g. 'Custom.example_field=Example Label'). Repeatable.",
    )
    parser.add_argument(
        "--remove",
        action="append",
        default=[],
        metavar="VAR",
        help="Field to remove by variable name (e.g. 'Call.old_field'). Repeatable.",
    )
    parser.add_argument(
        "--default-layout-profile",
        default=None,
        metavar="NAME",
        help="Profile name to copy layout from for profiles not using custom layouts.",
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
        "--dedup",
        action="store_true",
        help="Automatically remove duplicate fields from each profile before applying changes.",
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

    if not args.add and not args.remove and not args.default_layout_profile:
        parser.error(
            "At least one --add, --remove, or --default-layout-profile is required."
        )

    setup_logging("update_profile_fields")

    if args.login:
        client = Five9AdminClient.from_credentials(api_host=args.api_host)
    else:
        if not args.domain_id:
            parser.error("domain_id is required when not using --login")
        client = Five9AdminClient(domain_id=args.domain_id)

    domain_id = client.domain_id

    # ── Resolve variables for fields to add ──────────────────────────
    fields_to_add = []
    for spec in args.add:
        full_name, label = parse_add_spec(spec)
        logger.info(f"Resolving variable '{full_name}'...")
        variable = resolve_variable(client, full_name)
        logger.info(f"  Found id={variable['variableTypeId']}")
        field_entry = build_field_entry(variable, domain_id, label)
        fields_to_add.append((full_name, field_entry))

    remove_names = set(args.remove)

    # ── Iterate through campaign profiles ────────────────────────────
    logger.info("Fetching campaign profiles...")
    profiles = client.unofficial.campaign_profiles.list()
    logger.info(f"Found {len(profiles)} campaign profiles.")

    template_profile_id = None
    template_fields = None
    if args.default_layout_profile:
        matches = [p for p in profiles if p.get("name") == args.default_layout_profile]
        if not matches:
            logger.error(f"No campaign profile found with name '{args.default_layout_profile}'.")
            sys.exit(1)
        if len(matches) > 1:
            logger.warning(
                f"Found {len(matches)} profiles named '{args.default_layout_profile}'; using first."
            )

        template_profile_id = matches[0]["campaignProfileId"]
        template = client.unofficial.campaign_profiles.get(template_profile_id)
        try:
            template_fields = template_layout(template)
        except ValueError as exc:
            logger.error(f"{args.default_layout_profile}: {exc}")
            sys.exit(1)
        logger.info(
            f"Using layout template '{args.default_layout_profile}' "
            f"({template_profile_id}) with {len(template_fields)} fields."
        )

    updated = 0
    applied_template = 0
    skipped_user_profile_layout = 0
    skipped_no_changes = 0
    deduped = 0
    errors = 0

    for profile_summary in tqdm(profiles, desc="Profiles", unit="profile"):
        pid = profile_summary["campaignProfileId"]
        name = profile_summary["name"]

        try:
            profile = client.unofficial.campaign_profiles.get(pid)
        except Exception as e:
            logger.exception(f"Error fetching '{name}' ({pid}): {e}")
            errors += 1
            continue

        changed = False
        field_view_mode = profile.get("fieldViewMode")
        had_custom_layout = field_view_mode == "APPLY_CUSTOM_CAMPAIGN_SETTINGS"

        if not had_custom_layout:
            if template_fields is None:
                skipped_user_profile_layout += 1
                continue

            profile["fieldViewMode"] = "APPLY_CUSTOM_CAMPAIGN_SETTINGS"
            profile["fields"] = copy.deepcopy(template_fields)
            changed = True
            applied_template += 1
            logger.info(
                f"{name}: converted from {field_view_mode!r} to "
                f"'APPLY_CUSTOM_CAMPAIGN_SETTINGS' using "
                f"'{args.default_layout_profile}' layout"
            )

        fields = profile.get("fields", [])

        # Deduplicate fields
        if args.dedup:
            fields, dupe_count = dedup_fields(fields)
            if dupe_count:
                changed = True
                deduped += 1
                logger.info(f"{name}: removed {dupe_count} duplicate(s)")

        # Remove fields
        if remove_names:
            original_len = len(fields)
            fields = [
                f for f in fields
                if f.get("fieldDetail", {}).get("name") not in remove_names
            ]
            removed_count = original_len - len(fields)
            if removed_count:
                changed = True
                logger.info(f"{name}: removing {removed_count} field(s)")

        # Add fields
        existing_names = {f.get("fieldDetail", {}).get("name") for f in fields}
        for full_name, field_entry in fields_to_add:
            if full_name not in existing_names:
                fields.append(field_entry)
                changed = True
                logger.info(f"{name}: adding {full_name}")

        if not changed:
            skipped_no_changes += 1
            continue

        profile["fields"] = fields

        if args.dry_run:
            logger.info(f"DRY-RUN would update: {name} ({pid})")
            updated += 1
            continue

        try:
            profile.update()
            logger.info(f"UPDATED: {name} ({pid})")
            updated += 1
            time.sleep(0.25)
        except Exception as e:
            logger.exception(f"Error updating '{name}' ({pid}): {e}")
            errors += 1

        if args.trial_run and updated >= 1:
            logger.info("TRIAL-RUN: stopping after first update.")
            break

    # ── Summary ──────────────────────────────────────────────────────
    action = "Would update" if args.dry_run else "Updated"
    summary = (
        f"\n── Summary ──\n"
        f"  {action}: {updated}\n"
        + (
            f"  Applied layout template: {applied_template}\n"
            if args.default_layout_profile
            else ""
        )
        + (f"  Deduplicated: {deduped}\n" if args.dedup else "")
        + (
            f"  Skipped (user profile layout): {skipped_user_profile_layout}\n"
            if not args.default_layout_profile
            else ""
        )
        + f"  Skipped (no changes needed): {skipped_no_changes}\n"
        f"  Errors: {errors}"
    )
    logger.info(summary)


if __name__ == "__main__":
    main()
