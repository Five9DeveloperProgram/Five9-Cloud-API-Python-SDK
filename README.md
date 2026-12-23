# Five9 Cloud API Python SDK

A Python client and working scripts for the Five9 Cloud (admin) REST APIs: users, skills, campaigns, campaign profiles, lists, routing, access control and more.

# DISCLAIMER

This repository contains sample code which is **not an official Five9 resource**. It is intended solely for educational and illustrative purposes to demonstrate possible ways to interact with Five9 APIs.

Under the MIT License:

- This is **not** officially endorsed or supported software by Five9.
- Any customizations, modifications, or deployments made with this code are done at your **own risk** and **sole responsibility**.
- The code may not account for all use cases or meet specific requirements without further development.
- Five9 assumes **no liability** and provides **no support** for issues arising from the use of this code.

For production-ready tailored implementations, we strongly recommend working with Five9’s Professional Services and Technical Account Management teams.

Looking for the SOAP Configuration Webservices API instead? See [Five9-Configuration-Webservices-API-Samples](https://github.com/Five9DeveloperProgram/Five9-Configuration-Webservices-API-Samples).

# Obtaining the repository

Install [git](https://git-scm.com/downloads), then:

    git clone https://github.com/Five9DeveloperProgram/Five9-Cloud-API-Python-SDK.git
    cd Five9-Cloud-API-Python-SDK

Python 3.10 or newer is required.

#### Windows (PowerShell 7)
    py -m venv venvs\main
    .\venvs\main\Scripts\Activate.ps1
    pip install -r requirements.txt

#### Mac/Linux
    python3 -m venv venvs/main
    source venvs/main/bin/activate
    pip install -r requirements.txt

Run scripts and examples from the repository folder, with the virtual environment activated.

# Authentication

## API Access Control credentials (recommended)

This is the authorization method Five9 supports for API access. In the Admin Console, open **API Access Control** (currently Controlled Availability), create a consumer key and secret, and assign scopes. The APIs you need must also be enabled for your domain.

```python
from five9 import Five9AdminClient

client = Five9AdminClient.from_client_credentials(domain_id="YOUR_DOMAIN_ID", base_url="us")
```

The key and secret are read from `FIVE9_CONSUMER_KEY` and `FIVE9_CONSUMER_SECRET`, or prompted for. `FIVE9_DOMAIN_ID` and `FIVE9_API_URL` can replace the two arguments. Tokens are cached and refreshed automatically.

| `base_url` | API host |
|---|---|
| `us` (default) | https://api.prod.us.five9.net |
| `us-alpha` | https://api.alpha.us.five9.net |
| `ca` | https://api.prod.ca.five9.net |
| `eu` | https://api.prod.eu.five9.net |
| `in` | https://api.prod.in.five9.net |
| `uk` | https://api.prod.uk.five9.net |

## Username and password (unofficial)

The included scripts do **not** use API Access Control credentials yet. They sign in the way the Admin Console does, using endpoints Five9 does not document for API use:

- `--login` prompts for API host (a full URL from the table above), username and password, or
- without `--login`, the script reads an `Authorization` header value from an `auth.token` file in the repository folder (git-ignored) and needs your domain ID.

Never put passwords, keys or tokens in scripts or commit them.

# Using the client

| Use | What it covers |
|---|---|
| `client.campaigns`, `client.users`, ... | Resource-style objects over documented endpoints, with automatic paging |
| `client.official.<service>.<operation>()` | Every operation in [`official_documentation/`](official_documentation/), one method each. List calls return one page. |
| `client.unofficial.*` | Endpoints inferred from browser captures. Unsupported, can change without notice, and may not accept API Access Control tokens. |

```python
# Resource style
for campaign in client.campaigns.list(sort="name"):
    print(campaign["name"])

user = client.users.list(page_limit=50)[0]
print(user.skills.list())

# Direct operation
page = client.official.agent_groups.list_groups(pageLimit=10)

# Unofficial
ani_groups = client.unofficial.ani_groups.list()
```

API errors raise `Five9APIError`, which includes the Five9 `traceId`. Requests are spaced at least 0.3 seconds apart.

# Scripts

[`scripts/utilities/`](scripts/utilities/) holds general-purpose tools; [`scripts/examples/`](scripts/examples/) holds use-case samples to adapt. See [`scripts/README.md`](scripts/README.md) before running any of them: **several make changes unless you pass `--dry-run`.**

    python scripts/utilities/export_ani_groups_csv.py ani_groups.csv --login

Repo maintenance: [`tools/parse_har.py`](tools/parse_har.py) lists the API calls in a browser HAR capture, and [`tools/generate_official_api.py`](tools/generate_official_api.py) regenerates `five9/official/` after a spec changes.

# Using an AI assistant

[`AGENTS.md`](AGENTS.md) holds the project conventions and safety rules for AI assistants. [`CLAUDE.md`](CLAUDE.md) and [`.github/copilot-instructions.md`](.github/copilot-instructions.md) point to it. [`claude_skill.md`](claude_skill.md) is a skill that walks a Claude user through setup and tasks.

# Testing

    pip install pytest
    python -m pytest

The tests are offline; they never call Five9.

# License

[MIT](LICENSE)
