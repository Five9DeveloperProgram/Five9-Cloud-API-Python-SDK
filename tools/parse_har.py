#!/usr/bin/env python3
"""
Parse HAR (HTTP Archive) files exported from browser dev tools to discover
Five9 Admin Console API endpoints.

Usage:
    python tools/parse_har.py <har_file> [--json] [--diff]

Features:
    - Extracts all Five9 API calls (method, path, query params)
    - Normalizes paths (replaces numeric IDs with placeholders)
    - Scans response bodies for embedded `uri` fields to discover sub-resources
    - Infers likely CRUD endpoints from list responses
    - Groups endpoints by service prefix
    - Optionally diffs against currently documented/implemented endpoints to highlight new endpoints

Options:
    --json      Output structured JSON instead of human-readable summary
    --diff      Compare discovered endpoints against currently implemented endpoints and show only new ones
    --verbose   Show request/response body shapes and headers
    --observed-only  Show only actually observed endpoints (no inferred)
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse, parse_qs


# Patterns to match Five9 API hosts
FIVE9_HOST_PATTERN = re.compile(r"five9\.(net|com)", re.IGNORECASE)

# Pattern to detect numeric IDs in URL path segments
NUMERIC_ID_PATTERN = re.compile(r"^-?\d+$")

# Pattern to detect UUIDs
UUID_PATTERN = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

# Pattern to detect Five9 user UIDs (base32-like uppercase alphanumeric, 24+ chars)
USER_UID_PATTERN = re.compile(r"^[A-Z2-7]{24,}$")

# Pattern to detect phone numbers (E.164 format)
PHONE_PATTERN = re.compile(r"^\+\d{7,15}$")


def is_id_segment(segment: str) -> bool:
    """Check if a URL path segment looks like a dynamic ID."""
    return bool(
        NUMERIC_ID_PATTERN.match(segment)
        or UUID_PATTERN.match(segment)
        or USER_UID_PATTERN.match(segment)
        or PHONE_PATTERN.match(segment)
    )


def normalize_path(path: str) -> str:
    """Replace dynamic IDs in a URL path with placeholders.

    e.g. /campaigns/v1/domains/123456/campaign-profiles/144139
      -> /campaigns/v1/domains/{domain_id}/campaign-profiles/{id}
    """
    segments = path.strip("/").split("/")
    result = []
    for i, seg in enumerate(segments):
        if is_id_segment(seg):
            # Determine placeholder name from preceding segment
            prev = segments[i - 1] if i > 0 else ""
            if prev == "domains":
                result.append("{domain_id}")
            elif prev == "users":
                result.append("{user_uid}")
            elif PHONE_PATTERN.match(seg):
                result.append("{number}")
            else:
                # Use singular form of previous segment as placeholder
                name = prev.rstrip("s") if prev.endswith("s") else prev
                result.append("{" + name.replace("-", "_") + "_id}")
        else:
            result.append(seg)
    return "/" + "/".join(result)


def extract_body_shape(body: dict | list, max_depth: int = 2, _depth: int = 0) -> dict | list | str:
    """Recursively extract the 'shape' of a JSON body (keys + types, not values)."""
    if _depth >= max_depth:
        return "..."

    if isinstance(body, dict):
        shape = {}
        for k, v in body.items():
            if isinstance(v, dict):
                shape[k] = extract_body_shape(v, max_depth, _depth + 1)
            elif isinstance(v, list):
                if v and isinstance(v[0], dict):
                    shape[k] = [extract_body_shape(v[0], max_depth, _depth + 1)]
                elif v:
                    shape[k] = [type(v[0]).__name__]
                else:
                    shape[k] = []
            else:
                shape[k] = type(v).__name__ if v is not None else "null"
        return shape
    elif isinstance(body, list):
        if body and isinstance(body[0], dict):
            return [extract_body_shape(body[0], max_depth, _depth + 1)]
        return [type(body[0]).__name__] if body else []
    return type(body).__name__


def find_uri_fields(obj, found: set | None = None) -> set:
    """Recursively find all 'uri' field values in a JSON object."""
    if found is None:
        found = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "uri" and isinstance(v, str) and v.startswith("/"):
                found.add(v)
            else:
                find_uri_fields(v, found)
    elif isinstance(obj, list):
        for item in obj:
            find_uri_fields(item, found)
    return found


def parse_har(har_path: str) -> dict:
    """Parse a HAR file and extract Five9 API endpoint information."""
    with open(har_path, "r", encoding="utf-8") as f:
        har = json.load(f)

    entries = har.get("log", {}).get("entries", [])

    # Collected data
    endpoints = {}  # normalized_path -> endpoint info
    uri_fields = set()  # URIs found in response bodies
    all_entries = []  # raw entry details for verbose output

    for entry in entries:
        req = entry.get("request", {})
        resp = entry.get("response", {})

        url = req.get("url", "")
        parsed = urlparse(url)

        # Filter to Five9 API calls only
        if not FIVE9_HOST_PATTERN.search(parsed.hostname or ""):
            continue

        method = req.get("method", "").upper()
        path = parsed.path
        query_params = parse_qs(parsed.query)
        status = resp.get("status", 0)

        # Skip non-API paths (static assets, etc.)
        if any(path.endswith(ext) for ext in (".js", ".css", ".png", ".svg", ".ico", ".woff", ".woff2", ".map")):
            continue

        # Normalize the path
        norm_path = normalize_path(path)

        # Parse response body if JSON
        resp_body = None
        resp_content = resp.get("content", {})
        resp_text = resp_content.get("text", "")
        resp_mime = resp_content.get("mimeType", "")
        if resp_text and "json" in resp_mime:
            try:
                resp_body = json.loads(resp_text)
            except (json.JSONDecodeError, TypeError):
                pass

        # Parse request body if present
        req_body = None
        post_data = req.get("postData", {})
        if post_data:
            req_text = post_data.get("text", "")
            req_mime = post_data.get("mimeType", "")
            if req_text and "json" in req_mime:
                try:
                    req_body = json.loads(req_text)
                except (json.JSONDecodeError, TypeError):
                    pass

        # Scan response for uri fields
        if resp_body:
            uris = find_uri_fields(resp_body)
            uri_fields.update(uris)

        # Build endpoint key
        key = f"{method} {norm_path}"

        if key not in endpoints:
            endpoints[key] = {
                "method": method,
                "normalized_path": norm_path,
                "raw_paths": [],
                "query_params": {},
                "status_codes": set(),
                "request_body_shape": None,
                "response_body_shape": None,
                "host": parsed.hostname,
                "has_list_response": False,
            }

        ep = endpoints[key]
        ep["raw_paths"].append(path)
        ep["status_codes"].add(status)

        # Merge query params (track all observed values)
        for k, vals in query_params.items():
            if k not in ep["query_params"]:
                ep["query_params"][k] = set()
            ep["query_params"][k].update(vals)

        # Extract shapes
        if req_body and not ep["request_body_shape"]:
            ep["request_body_shape"] = extract_body_shape(req_body)
        if resp_body and not ep["response_body_shape"]:
            ep["response_body_shape"] = extract_body_shape(resp_body)
            # Check if this is a list response
            if isinstance(resp_body, dict) and "items" in resp_body:
                ep["has_list_response"] = True

        all_entries.append({
            "method": method,
            "url": url,
            "path": path,
            "normalized_path": norm_path,
            "status": status,
            "query_params": {k: list(v) for k, v in query_params.items()},
        })

    # Infer additional endpoints from uri fields
    # Only infer from URIs that look like proper REST resource paths:
    # - Must contain /domains/ (domain-scoped resource)
    # - Last segment must be a numeric or UUID ID (actual resource instance)
    # This filters out ACL permission strings, ANI prefixes, etc.
    inferred = {}
    for uri in uri_fields:
        parts = uri.strip("/").split("/")
        # Must have a numeric/UUID final segment to be a resource instance
        if not parts or not is_id_segment(parts[-1]):
            continue
        # Must be domain-scoped
        if "domains" not in parts:
            continue
        norm = normalize_path(uri)
        # If we saw a list but not the detail GET, infer GET/PUT/DELETE
        for inferred_method in ("GET", "PUT", "DELETE"):
            inferred_key = f"{inferred_method} {norm}"
            if inferred_key not in endpoints:
                inferred[inferred_key] = {
                    "method": inferred_method,
                    "normalized_path": norm,
                    "raw_paths": [uri],
                    "query_params": {},
                    "status_codes": set(),
                    "request_body_shape": None,
                    "response_body_shape": None,
                    "host": None,
                    "has_list_response": False,
                    "inferred": True,
                    "inferred_from": "uri field in response body",
                }

    return {
        "observed": endpoints,
        "inferred": inferred,
        "uri_fields": sorted(uri_fields),
        "all_entries": all_entries,
    }


def get_existing_endpoints(repo_root: str) -> set:
    """Parse design_docs/five9_api_services.md for implemented endpoint paths."""
    ref_file = Path(repo_root) / "design_docs" / "five9_api_services.md"
    if not ref_file.exists():
        return set()

    existing = set()
    content = ref_file.read_text(encoding="utf-8")

    # Match markdown table rows like:
    # | GET | /campaigns/v1/domains/{domain_id}/campaigns | ... | ✅ |
    pattern = re.compile(
        r"\|\s*(GET|POST|PUT|DELETE|PATCH)\s*\|\s*(`?)(/[^|`\s]+)\2\s*\|[^\n]*\|\s*✅\s*\|"
    )
    for match in pattern.finditer(content):
        method = match.group(1)
        path = match.group(3)
        # Normalize placeholders to align with normalize_path output.
        path = path.replace("{domain}", "{domain_id}")
        existing.add(f"{method} {path}")

    return existing


def group_by_service(endpoints: dict) -> dict:
    """Group endpoints by their service prefix (e.g. campaigns/v1)."""
    groups = defaultdict(list)
    for key, ep in sorted(endpoints.items()):
        path = ep["normalized_path"]
        # Extract service prefix: /service/version/...
        parts = path.strip("/").split("/")
        if len(parts) >= 2:
            prefix = f"{parts[0]}/{parts[1]}"
        else:
            prefix = parts[0] if parts else "unknown"
        groups[prefix].append(ep)
    return dict(groups)


def print_summary(result: dict, verbose: bool = False, diff_existing: set | None = None):
    """Print a human-readable summary of discovered endpoints."""
    observed = result["observed"]
    inferred = result.get("inferred", {})

    all_endpoints = {}
    all_endpoints.update(observed)
    if not result.get("observed_only"):
        all_endpoints.update(inferred)

    if diff_existing:
        # Filter to only new endpoints
        new_endpoints = {}
        for key, ep in all_endpoints.items():
            if key not in diff_existing:
                new_endpoints[key] = ep
        if not new_endpoints:
            print("\n✓ No new endpoints discovered — implemented endpoint reference is up to date.")
            return
        print(f"\n{'='*70}")
        print(f" NEW ENDPOINTS (not in implemented endpoint reference)")
        print(f"{'='*70}")
        all_endpoints = new_endpoints

    grouped = group_by_service(all_endpoints)

    print(f"\n{'='*70}")
    print(f" Five9 API Endpoint Discovery Report")
    print(f" Observed: {len(observed)} | Inferred: {len(inferred)}")
    print(f"{'='*70}")

    for service, eps in sorted(grouped.items()):
        print(f"\n── {service} {'─'*(55 - len(service))}")
        for ep in eps:
            method = ep["method"]
            path = ep["normalized_path"]
            is_inferred = ep.get("inferred", False)
            tag = " [INFERRED]" if is_inferred else ""
            statuses = sorted(ep["status_codes"]) if ep["status_codes"] else []
            status_str = f" → {', '.join(str(s) for s in statuses)}" if statuses else ""

            print(f"  {method:6s} {path}{status_str}{tag}")

            if ep["query_params"]:
                params = ", ".join(
                    f"{k}={sorted(v)}" if len(v) > 1 else f"{k}={next(iter(v))}"
                    for k, v in sorted(ep["query_params"].items())
                )
                print(f"         params: {params}")

            if verbose:
                if ep["request_body_shape"]:
                    print(f"         request shape: {json.dumps(ep['request_body_shape'], indent=None)}")
                if ep["response_body_shape"]:
                    print(f"         response shape: {json.dumps(ep['response_body_shape'], indent=None)}")

            if ep["has_list_response"]:
                print(f"         (list response with items/paging)")

    # Show discovered URI fields (deduplicated by normalized path)
    if result["uri_fields"]:
        seen_norms = {}
        for uri in result["uri_fields"]:
            norm = normalize_path(uri)
            if norm not in seen_norms:
                seen_norms[norm] = uri
        print(f"\n── Unique resource URIs found in responses ({len(seen_norms)} unique) {'─'*10}")
        for norm, example_uri in sorted(seen_norms.items()):
            print(f"  {norm}")
            print(f"    e.g. {example_uri}")


def output_json(result: dict):
    """Output structured JSON for programmatic consumption."""
    # Convert sets to lists for JSON serialization
    output = {
        "observed": {},
        "inferred": {},
        "uri_fields": result["uri_fields"],
    }
    for key, ep in result["observed"].items():
        ep_copy = dict(ep)
        ep_copy["status_codes"] = sorted(ep_copy["status_codes"])
        ep_copy["query_params"] = {k: sorted(v) for k, v in ep_copy["query_params"].items()}
        ep_copy["raw_paths"] = sorted(set(ep_copy["raw_paths"]))
        output["observed"][key] = ep_copy
    for key, ep in result["inferred"].items():
        ep_copy = dict(ep)
        ep_copy["status_codes"] = sorted(ep_copy["status_codes"])
        ep_copy["query_params"] = {k: sorted(v) for k, v in ep_copy["query_params"].items()}
        output["inferred"][key] = ep_copy

    print(json.dumps(output, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Parse HAR files to discover Five9 Admin Console API endpoints."
    )
    parser.add_argument("har_file", help="Path to HAR file exported from browser dev tools")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    parser.add_argument("--diff", action="store_true", help="Show only endpoints not in the implemented endpoint reference")
    parser.add_argument("--verbose", action="store_true", help="Show request/response body shapes")
    parser.add_argument("--observed-only", action="store_true", help="Show only actually observed endpoints")
    args = parser.parse_args()

    result = parse_har(args.har_file)
    if args.observed_only:
        result["observed_only"] = True

    if args.json:
        output_json(result)
    else:
        diff_existing = None
        if args.diff:
            repo_root = Path(__file__).resolve().parent.parent
            diff_existing = get_existing_endpoints(str(repo_root))
        print_summary(result, verbose=args.verbose, diff_existing=diff_existing)


if __name__ == "__main__":
    main()
