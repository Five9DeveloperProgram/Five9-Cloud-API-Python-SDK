# Five9 Cloud API Python SDK — AI Agent Guide

> **Canonical guidance doc.** This is the tool- and model-agnostic source of truth
> for AI assistants working in this repo. `CLAUDE.md` imports it for Claude Code;
> `.github/copilot-instructions.md` points to it for Copilot. Keep shared rules
> here and tool-specific instructions in their respective entry points.

## Who this is for

Five9 Developer Program members: partner and customer developers, and contact-center
administrators who can run Python scripts but are often not software engineers.
Prefer clear step-by-step explanations, briefly explain unfamiliar terms, and favor
copy-pasteable examples that follow existing patterns.

## Project overview

A Python client and scripts for the Five9 Cloud REST APIs. This is sample
code, **not officially supported by Five9**. Setup and usage are in `README.md`.

## Architecture

- `official_documentation/` — OpenAPI specs; the definition of "official".
- `five9/official/` — **generated** from the specs: `client.official.<service>.<operation>()`.
  Never edit by hand (except `base.py`); run `tools/generate_official_api.py`.
  List operations return a single page.
- `five9/resources.py`, `five9/models/` — resource layer (`client.campaigns`, ...)
  with paging and ETag handling. Documented endpoints only.
- `five9/unofficial/` — endpoints inferred from HAR captures, and paths the specs
  list without operations: `client.unofficial.*`.
- `five9/auth.py` — OAuth 2.0 client credentials (API Access Control).
- `five9/client.py` — `Five9AdminClient`.
- `scripts/utilities/` — general-purpose scripts that work on any domain.
- `scripts/examples/` — samples for one specific use case, meant to be adapted.
- `tools/` — repo maintenance (spec generator, HAR parser). `design_docs/` — historical notes.
- `tests/` — offline tests.

## Rules for changing code

- An endpoint belongs in `five9/unofficial/` unless a spec documents it.
- New official endpoint: add or update the spec, regenerate, then add resource-layer
  conveniences only if useful.
- Scripts should be dry-run by default and require `--apply` to write. Several
  existing scripts write by default; check before running (table in `scripts/README.md`).
- In scripts, report through `logging` (call `setup_logging` from `scripts/common.py`), not
  `print`, and wrap long loops in `tqdm`.
- Run `python -m pytest` after changes. `tests/test_official_api.py` fails if
  generated code is stale or the resource layer calls something undocumented.

## Five9 API notes

- Updates are full-object PUTs: GET, modify, PUT. Send the `ETag` back as `If-Match`
  (official resource objects do this; `client.official` returns it as `.etag`). Some
  unofficial updates, including campaign profile detail, send none.
- IDs differ between domains; resolve by name.
- List responses are `{"items": [...], "paging": {"next": ...}}`.

## Authentication

Prefer `Five9AdminClient.from_client_credentials()`. Username/password login
(`from_credentials()`, `--login`) and the `auth.token` file are used by the current
scripts and rely on unofficial endpoints. Five9 can temporarily lock an account after
repeated failed authentication: do not retry a failing login in a loop.

## Safety guardrails for AI agents

These apply to any AI tool. This repo talks to **real Five9 contact-center domains**;
mistakes can affect live agents, campaigns, and customer data.

1. **Secrets.** Never ask the user to paste a password, consumer secret or token into
   chat. Never print, log or commit `auth.token`, secrets, or `Authorization` headers.
   HAR captures contain live tokens and customer data: never commit or quote them.
2. **Treat every domain as production.** Get the user's explicit approval before any
   live call, including reads. Offline tests need none.
3. **Before any write or delete**, state the domain, the exact targets and the effect,
   run a dry run where the script has one, and get explicit confirmation. Prefer a
   small subset first (`--trial-run`, `--limit`, a single user).
4. **Permissions changes** (`strip_non_circle_permissions.py`, ACL calls) can lock
   users out. Never remove the grants of the account you are signed in with.
5. **Don't bypass the request throttle** (0.3 s between requests).
6. **Output.** Redact customer data before sharing. `logs/` can contain user and
   permission data and is git-ignored.
7. **Production deployments.** If a request implies production use of this sample
   code, say it is unsupported and suggest Five9 Professional Services or the
   customer's Technical Account Manager.
8. When in doubt, ask before acting.
