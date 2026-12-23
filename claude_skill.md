---
name: five9-cloud-api
description: For Cowork users. Set up and use the Five9 Cloud API Python SDK (Five9DeveloperProgram/Five9-Cloud-API-Python-SDK) to manage Five9 Contact Center domains through the cloud REST APIs. Walks the user through installing Python and git, cloning the repo, creating a virtual environment, and authenticating with API Access Control credentials. Then helps with users, skills, campaigns, campaign profiles, ANI groups, permissions and lists, always with a preview and confirmation before any write. Use this skill whenever the user mentions the Five9 Cloud API, the Five9 Admin Console API, Five9 REST or New Platform APIs, API Access Control, Five9 consumer keys, ANI groups, circles or permissions cleanup, or wants to script Five9 cloud administration, even if they never name the repo.
---

# Five9 Cloud API Python SDK helper

This skill takes a user from a bare machine to running Five9 administration tasks with this repo. Many users are admins, not developers, so explain each step in plain language and confirm it worked before moving on.

Say once, briefly, during setup: the repo is unsupported by Five9 and provided as-is under the MIT license, and a non-production domain is the best place to try changes.

## Where things run (Cowork)

- **Claude's shell is a sandbox, not the user's computer.** Python, git, the virtual environment and credentials on the user's machine are separate from it, and the sandbox may not reach Five9.
- **Claude can only see folders the user shares.**

So: Claude guides and writes, the user runs locally and pastes back redacted output. Credentials never leave the user's machine.

### Step 0: Get a folder into the chat

If no folder is connected, request one with the folder access tool (`mcp__cowork__request_cowork_directory`, load via ToolSearch if needed) and ask the user to pick or create one such as `Five9-Admin`.

## Source of truth

The repo changes. After cloning, read its `AGENTS.md` (policy and safety) and `README.md` (setup, authentication) and `scripts/README.md` (script tables). Check source for method names and arguments instead of relying on memory. On conflicts, follow `AGENTS.md`.

Repo: https://github.com/Five9DeveloperProgram/Five9-Cloud-API-Python-SDK

## Part 1: Setup

Give one command at a time, for the user to run in their own terminal (PowerShell 7 on Windows, not PowerShell ISE; Terminal on macOS).

1. Check `python3 --version` (Windows: `py --version`) and `git --version`. Python must be 3.10 or newer. Install what is missing.
2. In the shared folder, `git clone` the repo and `cd` into it.
3. Create and activate the virtual environment and `pip install -r requirements.txt`, as in the README.
4. **Credentials.** Prefer API Access Control: the user creates a consumer key and secret in the Admin Console, and also needs their domain ID and region. Scripts you write call `Five9AdminClient.from_client_credentials(domain_id=..., base_url=...)`, which prompts for the key and hidden secret. Never write them into a script or command line. If the user has no access to API Access Control, the `--login` flow works but is unofficial.
5. **Smoke test** (read only), saved as a script and run from the repo folder: list one page of users with `client.official.users.list_users(pageLimit=1)` and print only the number of items.

If something fails, explain the error plainly. Do not retry a failed sign-in repeatedly; the account can be locked. Check region, domain ID, scopes and whether the API is enabled for the domain.

## Part 2: Using the repo

1. Check the script tables in `scripts/README.md` first; an existing script may do the job. **The scripts use `--login` or `auth.token`, not consumer keys**, and several write by default.
2. Otherwise write a short script into a `scripts/` folder beside the repo, not inside it. Add the repo to `sys.path`, or run it with `PYTHONPATH` set to the repo folder. Use documented endpoints (`client.<resource>` or `client.official`) first; tell the user when something needs `client.unofficial`.

## Which domain? Confirm the target

The credentials and domain ID decide which domain a script reaches. Never assume it is a sandbox. Ask for the region the first time (US, US Alpha, Canada, EU, India or UK). Before a write, show the domain and ask the user to confirm it and whether it is production.

## Safety: preview, then confirm

1. **Validate the input** (missing fields, duplicates, malformed values).
2. **Dry run.** Show what will be created, changed, removed or skipped, with counts and a sample. If a script writes by default, pass `--dry-run`.
3. **Confirm.** Wait for an explicit yes. Deletions and permission removals get a separate confirmation naming exactly what will be removed.
4. **Execute**, logging each result.
5. **Verify** by re-reading the domain, and report failures.

## Style

Short and concrete. One step at a time during setup. Exact commands in code blocks, matched to the user's OS.
