# Five9 Admin Console API — Service Area Reference

> **Historical reference.** Written from HAR captures before the official specs
> were added. Many services below are now officially documented: see
> [`official_documentation/`](../official_documentation/), which takes precedence.

> **Source**: Reverse-engineered from browser network traffic (HAR export). These APIs are **undocumented** — they power the Five9 Admin Console web UI. Discovered April 2026.

## How This API Works

### Base URL & Service Discovery

All requests go to a Five9 API host. The default is `https://api.prod.us.five9.net` (used for login, whoami, domain lookup). After authentication, the actual **service API URL** is resolved dynamically:

1. `POST /cloudauthsvcs/v1/admin/login` → get auth token
2. `GET /users/v1/users/whoami` → get `domainId`
3. `GET /domains/v1/domains/{domain_id}` → find `endpoints[].name == "service.api"` → that URL becomes the base for all subsequent calls

### Common Patterns

- **Domain-scoped paths**: Nearly all endpoints include `/domains/{domain_id}/` in the path.
- **Versioning is per-service**, not global (e.g. `campaigns/v1`, `interactions/v1`, `skills/v1`).
- **List responses** return `{ "items": [...], "paging": { "pageLimit": int, "next": str|null } }`.
- **Pagination** uses cursor-based paging: pass `pageCursor` from `paging.next` to get the next page.
- **Updates are full-object PUTs**, not patches — always GET the current object, modify, then PUT the whole thing back.
- **Embedded `uri` fields**: Response objects typically include a `uri` field containing the resource's own API path — useful for constructing detail/update/delete URLs.
- **IDs are not stable across domains** — always resolve resources by name when working across environments.

### Dynamic Path Segments

| Placeholder     | Format                           | Example                                  |
|-----------------|----------------------------------|------------------------------------------|
| `{domain_id}`   | Numeric                          | `123456`                                 |
| `{user_uid}`    | Base32 uppercase, 24+ chars      | `EXAMPLEUSERUID000000000000000001`       |
| `{campaign_id}` | Numeric                          | `1000001`                                |
| `{skill_id}`    | Numeric                          | `200001`                                 |
| `{number}`      | E.164 phone number               | `+1XXXXXXXXXX`                           |
| `{role_id}`     | Numeric                          | `12345`                                  |
| Various `*_id`  | Numeric (resource-specific)      | disposition, script, variable, group IDs |

---

## Service Areas

### `cloudauthsvcs/v1` — Authentication

Login and token management. Used before any other calls.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| POST | `/cloudauthsvcs/v1/admin/login` | Authenticate with username/password. Returns `access_token`, `refresh_token`, `token_type`. | ✅ |
| POST | `/cloudauthsvcs/v1/token` | Refresh an access token. | ❌ |

---

### `domains/v1` — Domain Configuration

Domain metadata, service endpoint discovery, localization.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/domains/v1/domains/{domain_id}` | Domain info: name, status, endpoints list (used to resolve `service.api` URL). | ✅ |
| GET | `/domains/v1/domains/{domain_id}/locales` | List available locales for the domain. | ✅ |
| GET | `/domains/v1/domains/{domain_id}/timezones` | List available timezones. | ✅ |

**Response shape** (domain):
```json
{
  "domainId": "str",
  "name": "str",
  "status": "str",
  "endpoints": [{ "name": "str", "url": "str" }]
}
```

---

### `users/v1` — User Management

User profiles, numbers, speed dials, security, identity provider policies.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/users/v1/users/whoami` | Current authenticated user info (domainId, userId, username, etc). | ✅ |
| GET | `/users/v1/domains/{domain_id}/users` | List all users in the domain. | ✅ |
| GET | `/users/v1/domains/{domain_id}/users/{user_uid}` | Get a single user's details. | ✅ |
| GET | `/users/v1/domains/{domain_id}/users/{user_uid}/numbers` | User's assigned phone numbers. | ✅ |
| GET | `/users/v1/domains/{domain_id}/users/{user_uid}/tags` | User's tags. | ✅ |
| GET | `/users/v1/domains/{domain_id}/speed-dials` | List speed dial entries. | ✅ |
| POST | `/users/v1/domains/{domain_id}/speed-dials` | Create a speed dial entry. | ✅ |
| DELETE | `/users/v1/domains/{domain_id}/speed-dials/{speed_dial_id}` | Delete a speed dial entry. | ✅ |
| GET | `/users/v1/domains/{domain_id}/idp-policies` | Identity provider policies (SSO config). | ✅ |
| GET | `/users/v1/domains/{domain_id}/security-events` | Recent security events. | ✅ |
| GET | `/users/v1/domains/{domain_id}/mfa/policy` | MFA policy (may 404 if not configured). | ❌ |

**Response shape** (user):
```json
{
  "userUID": "str", "firstName": "str", "lastName": "str",
  "email": "str", "username": "str", "status": "str",
  "domainId": "str", "timezone": "str", "locale": "str"
}
```

---

### `campaigns/v1` — Campaign Management

Campaigns, campaign profiles, scripts, skill/number assignments.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/campaigns/v1/domains/{domain_id}/campaigns` | List all campaigns. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}` | Get campaign details. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaign-profiles` | List campaign profiles. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaign-profiles/{profile_id}` | Campaign profile detail (via campaigns service). | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/skills` | Skills assigned to a campaign. | ✅ |
| POST | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/skills/{skill_id}` | Add a skill to a campaign. | ✅ |
| DELETE | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/skills/{skill_id}` | Remove a skill from a campaign. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/numbers` | Phone numbers assigned to a campaign. | ✅ |
| POST | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/numbers/{number}` | Add a number to a campaign. | ✅ |
| DELETE | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/numbers/{number}` | Remove a number from a campaign. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/connectors` | Campaign connectors (CRM integrations). | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/tags` | Campaign tags. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/agent-script` | Agent script assigned to a campaign. | ✅ |
| PUT | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/agent-script` | Update the agent script assignment. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/campaigns/{campaign_id}/visual-ivr-info` | Visual IVR settings. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/scripts/{script_id}` | Get a script definition. | ✅ |
| GET | `/campaigns/v1/domains/{domain_id}/scripts/{script_id}/parameters` | Script parameters. | ✅ |

**Note**: Campaign profile **detail/update** uses `contacts/v1` (not `campaigns/v1`):

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/contacts/v1/domains/{domain_id}/campaign-profiles/{id}` | Full campaign profile with layout. | ✅ |
| PUT | `/contacts/v1/domains/{domain_id}/campaign-profiles/{id}` | Update a campaign profile (full PUT). | ✅ |

**Response shape** (campaign list item):
```json
{
  "campaignId": "str", "name": "str", "description": "str",
  "type": "str", "state": "str", "uri": "str"
}
```

---

### `interactions/v1` — Dispositions & Variables

Call variables, variable groups, dispositions (domain-level and campaign-level).

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/interactions/v1/domains/{domain_id}/variable-groups` | List variable groups (e.g. "Call", "Agent"). | ✅ |
| GET | `/interactions/v1/domains/{domain_id}/variables` | List all variables (or filter by group). | ✅ |
| GET | `/interactions/v1/domains/{domain_id}/dispositions` | List domain-level dispositions. | ✅ |
| GET | `/interactions/v1/domains/{domain_id}/dispositions/{disposition_id}` | Get a single disposition. | ✅ |
| GET | `/interactions/v1/domains/{domain_id}/campaigns/{campaign_id}/dispositions` | List dispositions for a campaign. | ✅ |
| GET | `…/campaigns/{campaign_id}/dispositions/{disposition_id}` | Campaign-specific disposition detail. | ✅ |
| GET | `…/dispositions/{disposition_id}/disposition-type` | Disposition type config. | ✅ |
| PUT | `…/dispositions/{disposition_id}/disposition-type` | Update disposition type. | ✅ |
| GET | `…/dispositions/{disposition_id}/answering-machine` | Answering machine detection settings. | ✅ |
| GET | `…/dispositions/{disposition_id}/email-notifications` | Email notification rules. | ✅ |
| GET | `…/dispositions/{disposition_id}/user-notifications` | User notification rules. | ✅ |
| GET | `…/dispositions/{disposition_id}/reporting/variables` | Reporting variables for disposition. | ✅ |
| GET | `…/campaigns/inbound-campaign/{campaign_id}/disposition-settings` | Inbound campaign disposition settings. | ✅ |

**Filtering variables**: Use `?filter=variableGroup.variableGroupId=={id}` to filter by group.

**Key gotcha**: Variable group IDs are **not stable across domains** — always resolve by name (e.g. "Call").

**Response shape** (variable):
```json
{
  "variableId": "str", "variableTypeId": "str",
  "variableTypeSystemId": "str", "name": "str",
  "fullName": "str", "variableGroup": { "variableGroupId": "str", "name": "str" }
}
```

---

### `skills/v1` — Skills & Media Types

Skill definitions, media types, user skill assignments with levels.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/skills/v1/domains/{domain_id}/skills` | List all skills. | ✅ |
| GET | `/skills/v1/domains/{domain_id}/skills/{skill_id}` | Get a single skill. | ✅ |
| GET | `/skills/v1/domains/{domain_id}/media-types` | List media types (Voice, Chat, Email, etc). | ✅ |
| GET | `/skills/v1/domains/{domain_id}/users/{user_uid}/skills` | List skills assigned to a user. | ✅ |
| POST | `/skills/v1/domains/{domain_id}/users/{user_uid}/skills/{skill_id}` | Add a skill to a user. | ✅ |
| PUT | `/skills/v1/domains/{domain_id}/users/{user_uid}/skills/{skill_id}` | Update a user's skill level. | ✅ |
| DELETE | `/skills/v1/domains/{domain_id}/users/{user_uid}/skills/{skill_id}` | Remove a skill from a user. | ✅ |
| GET | `/skills/v1/domains/{domain_id}/users/{user_uid}/media-types` | Media types configured for a user. | ✅ |

**Response shape** (skill):
```json
{
  "skillId": "str", "name": "str", "description": "str",
  "mediaType": "str", "uri": "str"
}
```

---

### `acl/v1` — Access Control (Roles, Permissions, Applications)

Role-based access control: applications, permissions, roles, custom roles, user role/app assignments.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/acl/v1/domains/{domain_id}/applications` | List available applications (admin-console, java-agent, etc). | ✅ |
| GET | `/acl/v1/domains/{domain_id}/my-applications` | Applications assigned to current user. | ✅ |
| GET | `/acl/v1/domains/{domain_id}/my-ui-permissions` | UI permissions for current user. | ✅ |
| GET | `/acl/v1/domains/{domain_id}/permissions` | List all permissions (paginated, use `pageCursor`). | ✅ |
| GET | `/acl/v1/domains/{domain_id}/roles/{role_id}` | Get a custom role with its permissions. | ✅ |
| GET | `/acl/v1/domains/{domain_id}/system-roles/{role_name}` | Get a system role (Agent, DomainAdmin, Reporting, etc). | ✅ |
| GET | `/acl/v1/domains/{domain_id}/tags` | List all ACL tags. | ✅ |
| GET | `/acl/v1/domains/{domain_id}/users` | List ACL user entries (filter by `?userUID=`). | ✅ |
| GET | `…/users/{user_uid}/permissions-roles` | User's permissions with originating roles. | ✅ |
| POST | `…/users/{user_uid}/applications/{app_id}` | Grant an application to a user. | ✅ |
| DELETE | `…/users/{user_uid}/applications/{app_id}` | Revoke an application from a user. | ✅ |

**System role names observed**: `Agent`, `CrmManager`, `DomainAdmin`, `DomainSupervisor`, `Reporting`, `system.adminAgentAssist`, `system.adminAiModelManager`, `system.defaultAgentAssistAccess`, `system.defaultAuthMigrationAccess`, `system.defaultAuthorizationProfilesConfiguration`, `system.defaultCertificatesConfiguration`, `system.defaultConnectorsConfiguration`, `system.defaultConversationArchitect`, `system.defaultEnvironmentConfigurationAccess`, `system.defaultSupervisorRecordingAccess`, `system.defaultUserManagementAccess`, `system.defaultVoiceInsightsAccess`

**Response shape** (role):
```json
{
  "role": "str", "name": "str", "description": "str",
  "status": "str", "uri": "str",
  "permissions": [{ "permission": "str", "name": "str", "uri": "str" }],
  "hasUsers": "bool", "scopes": [],
  "createdOn": "str", "lastModifiedOn": "str"
}
```

---

### `agent-groups/v1` — Agent Group Membership

Agent groups and user-to-group assignments.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/agent-groups/v1/domains/{domain_id}/agent-groups` | List all agent groups. | ✅ |
| GET | `/agent-groups/v1/domains/{domain_id}/users/{user_uid}/agent-groups` | List groups a user belongs to. | ✅ |
| POST | `…/agent-groups/{agent_group_id}/users/{user_uid}` | Add a user to an agent group. | ✅ |
| DELETE | `…/agent-groups/{agent_group_id}/users/{user_uid}` | Remove a user from an agent group. | ✅ |

---

### `agent-sessions/v1` — Agent Session Settings

Domain-level agent session settings and reason codes.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/agent-sessions/v1/domains/{domain_id}/domain-settings` | Domain agent session settings. | ✅ |
| GET | `…/reason-codes/domain-status` | Reason codes domain status/config. | ✅ |
| GET | `…/users/{user_uid}/reason-codes` | Reason codes assigned to a user. | ✅ |

---

### `routes/v1` — ANI Routing

ANI groups, prefix routing rules, ANI-to-prefix mappings.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/routes/v1/domains/{domain_id}/ani-groups` | List all ANI groups. | ✅ |
| POST | `/routes/v1/domains/{domain_id}/ani-groups` | Create an ANI group. | ✅ |
| DELETE | `/routes/v1/domains/{domain_id}/ani-groups/{ani_group_id}` | Delete an ANI group. | ✅ |
| GET | `…/ani-groups/{ani_group_id}/prefixes` | List prefixes in an ANI group. | ✅ |
| GET | `…/ani-groups/{ani_group_id}/campaign-profiles` | Campaign profiles linked to ANI group. | ✅ |
| GET | `/routes/v1/domains/{domain_id}/ani-settings` | Domain ANI routing settings. | ✅ |
| POST | `…/ani-groups/{ani_group_id}/prefixes/{prefix}/anis/{ani}` | Map an ANI to a prefix. | ✅ |
| DELETE | `…/ani-groups/{ani_group_id}/prefixes/{prefix}/anis/{ani}` | Remove an ANI from a prefix. | ✅ |

---

### `numbers-svc/v1` — Phone Numbers

Phone number inventory for the domain.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/numbers-svc/v1/domains/{domain_id}/phone-numbers` | List all phone numbers in the domain. | ✅ |

---

### `calls/v1` — Call Settings

Per-user call recording settings.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/calls/v1/domains/{domain_id}/users/{user_uid}/recording-settings` | User recording settings. | ✅ |

---

### `recordings/v1` — Campaign Recording

Campaign-level recording configuration.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/recordings/v1/domains/{domain_id}/campaigns/{campaign_id}/recording-settings` | Campaign recording settings. | ✅ |

---

### `prompts/v1` — Audio Prompts

Campaign prompts and user voicemail greetings.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/prompts/v1/domains/{domain_id}/campaigns/{campaign_id}/connected` | Campaign connected prompt. | ✅ |
| GET | `/prompts/v1/domains/{domain_id}/campaigns/{campaign_id}/hold` | Campaign hold prompt. | ✅ |
| GET | `…/users/{user_uid}/voicemail-greeting` | User voicemail greeting (may 404). | ❌ |

---

### `config-audit/v1` — Audit Logs

Configuration change and security audit logs.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/config-audit/v1/domains/{domain_id}/security-logs` | List security/audit log entries. | ✅ |

---

### `voicemails/v1` — Voicemail Settings

User voicemail notification preferences.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `…/users/{user_uid}/voicemail-notification-settings/email` | User voicemail email notification settings. | ✅ |

---

### `tasks/v1` — Task Management

User task queue.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `/tasks/v1/domains/{domain_id}/my-tasks` | Current user's tasks. | ✅ |

---

### `report-ui/v1` — Reporting UI

Canned reports accessible by user.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `…/users/{user_uid}/canned-reports` | User's available canned reports. | ❌ |

---

### `digital-config-svc/v1` — Digital Channels

Digital/omnichannel campaign configuration (may require separate enablement).

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `…/campaigns/{campaign_id}/skills` | Digital skills for a campaign. | ❌ |
| GET | `…/campaigns/{campaign_id}/workflows` | Digital workflows (may 404). | ❌ |
| GET | `…/dispositions-migration` | Dispositions migration status (may 404). | ❌ |
| GET | `…/migration` | Digital migration status (may 404). | ❌ |

---

### `file-svc/v1` — File / Policy Management

File policies (e.g. business rules engine).

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `…/file-policies/DROOLS_BUSINESS_RULES/default` | Default Drools business rules policy. | ❌ |

---

### `multi-domain-access/v1` — Multi-Domain

Support domain access and cross-domain management.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `…/support-domains` | List support domains (may fail/timeout). | ❌ |

---

### `wfo-verint-config/v1` — Workforce Optimization

Verint WFO package configuration.

| Method | Path | Description | Implemented |
|--------|------|-------------|:-----------:|
| GET | `…/verint-packages` | List Verint WFO packages. | ❌ |

---

## Implementation Status Summary

| Service | Observed | Implemented | Coverage |
|---------|:--------:|:-----------:|:--------:|
| cloudauthsvcs/v1 | 2 | 1 | 50% |
| domains/v1 | 3 | 3 | 100% |
| users/v1 | 12 | 11 | 92% |
| campaigns/v1 | 17 | 17 | 100% |
| contacts/v1 | 2 | 2 | 100% |
| interactions/v1 | 13 | 13 | 100% |
| skills/v1 | 8 | 8 | 100% |
| acl/v1 | 29 | 11 | 38% |
| agent-groups/v1 | 4 | 4 | 100% |
| agent-sessions/v1 | 3 | 3 | 100% |
| routes/v1 | 9 | 8 | 89% |
| numbers-svc/v1 | 1 | 1 | 100% |
| calls/v1 | 1 | 1 | 100% |
| recordings/v1 | 1 | 1 | 100% |
| prompts/v1 | 3 | 2 | 67% |
| config-audit/v1 | 1 | 1 | 100% |
| voicemails/v1 | 1 | 1 | 100% |
| tasks/v1 | 1 | 1 | 100% |
| report-ui/v1 | 1 | 0 | 0% |
| digital-config-svc/v1 | 4 | 0 | 0% |
| file-svc/v1 | 1 | 0 | 0% |
| multi-domain-access/v1 | 1 | 0 | 0% |
| wfo-verint-config/v1 | 1 | 0 | 0% |

## Discovering New Endpoints

Export a HAR file from the browser while using the admin console, then run:

```bash
# All observed endpoints with response shapes:
python tools/parse_har.py <file>.har --observed-only --verbose

# Only endpoints not yet in the implemented endpoint reference:
python tools/parse_har.py <file>.har --diff

# Machine-readable JSON:
python tools/parse_har.py <file>.har --json
```
