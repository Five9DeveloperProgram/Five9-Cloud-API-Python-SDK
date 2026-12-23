# Scripts

Run scripts from the repository folder with the virtual environment activated, and use `--help` for all options. They sign in with `--login` or an `auth.token` file (see the main [README](../README.md#authentication)).

They print to the terminal and also write a more detailed log, with timestamps and error tracebacks, to a new file in `logs/` on each run. Long loops show a progress bar.

**Check the "Default" column before running.** "Writes" means the script changes your domain unless you pass `--dry-run`.

## Utilities (general purpose)

Work on any domain; what they act on comes from your arguments.

| Script | Purpose | Default |
|---|---|---|
| [`export_ani_groups_csv.py`](utilities/export_ani_groups_csv.py) | Export ANI group prefix mappings to CSV | Read only |
| [`import_ani_group_csv.py`](utilities/import_ani_group_csv.py) | Create ANI groups and mappings from CSV | **Writes** |
| [`dedup_profile_fields.py`](utilities/dedup_profile_fields.py) | Remove duplicate fields from campaign profile layouts | **Writes** |
| [`update_profile_fields.py`](utilities/update_profile_fields.py) | Add or remove fields across profile layouts | **Writes** |

## Examples (specific use cases)

Each solves one particular task and encodes choices about it. Read the code and adapt it first.

| Script | Use case | Default |
|---|---|---|
| [`strip_non_circle_permissions.py`](examples/strip_non_circle_permissions.py) | Move users to circle-based permissions by removing other grants | Report only; `--apply` writes |
| [`set_default_ani_for_profiles.py`](examples/set_default_ani_for_profiles.py) | Set a default ANI and ANI group on selected campaign profiles | Dry run; `--apply` writes |
| [`update_campaign_disposition_behaviors.py`](examples/update_campaign_disposition_behaviors.py) | Make chosen dispositions do-not-dial in matching campaigns | **Writes** |
