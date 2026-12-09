# GHSD multi-agent orchestrator

A code orchestrator on Databricks Apps that routes questions across three sub-agents for DoS GHSD (global health). Built as the recommended alternative to the Agent Bricks Supervisor Agent, which the docs now label legacy.

```
User (chat UI or Responses API)
   │
   ▼
agent-ghsd-orchestrator      Databricks App, OpenAI Agents SDK, Claude Sonnet 4.6 (FMAPI)
   ├── Genie agent           managed MCP, SQL over PEPFAR MER tables in Unity Catalog
   ├── agent-ghsd-outbreak   second App, curated outbreak notes (synthetic)
   └── query_web_grounding   Responses API + web_search; GPT-5.4 on FMAPI today, AWS Bedrock Mantle later
```

The orchestrator prefers curated sources (Genie, outbreak agent) and only uses the web when they don't cover the question. Web results are labeled as unverified public sources.

Diagrams (editable in draw.io, importable to Lucidchart): [architecture](docs/diagrams/architecture.drawio) ([png](docs/diagrams/architecture.png)) and [file structure](docs/diagrams/file-structure.drawio) ([png](docs/diagrams/file-structure.png)). Regenerate with `python3 docs/diagrams/make_diagrams.py`.

## Layout

| Path | What it is |
|---|---|
| `orchestrator/` | Orchestrator App bundle (`databricks.yml`, `agent_server/agent.py`) |
| `outbreak-agent/` | Custom outbreak agent App bundle (API only) |
| `genie/space.json` | Serialized Genie agent definition (tables + instructions); replace `__CATALOG__` with your catalog |
| `scripts/query_agent.py` | Test harness for any Responses API agent URL |
| `TESTING.md` | Test results on a Databricks commercial AWS workspace |
| `docs/TESTING-frm.md` | FedRAMP Moderate (CSP) test, including Supervisor Agent findings |

Both bundles started from `agent-openai-agents-sdk` and `agent-openai-agents-sdk-multiagent` in [databricks/app-templates](https://github.com/databricks/app-templates).

## Deploy

Requires Databricks CLI 1.25+ and a CLI profile for the target workspace. Targets are `dev` (default) and `prod`; the workspace comes from `--profile`.

1. Create the Genie agent (set your catalog first):
   `sed 's/__CATALOG__/<catalog>/' genie/space.json > /tmp/space.json && databricks genie create-space <warehouse_id> "$(cat /tmp/space.json)" --title "GHSD Program Results" --profile <profile>`
2. Deploy the outbreak agent first (the orchestrator depends on it):
   `cd outbreak-agent && databricks bundle deploy --var experiment_id=<id> --profile <profile> && databricks bundle run ghsd_outbreak_agent --var experiment_id=<id> --profile <profile>`
3. Deploy the orchestrator:
   `cd orchestrator && databricks bundle deploy --var genie_space_id=<id> --var warehouse_id=<id> --var experiment_id=<id> --profile <profile>`, then `databricks bundle run ghsd_orchestrator` with the same flags.
4. Grant the orchestrator's service principal UC access to the Genie tables (bundles don't manage UC grants):
   `GRANT USE CATALOG`, `USE SCHEMA`, and `SELECT` on each table in `genie/space.json`.
5. Test: `DATABRICKS_CONFIG_PROFILE=<profile> python scripts/query_agent.py q1 https://<app-url>/responses "Top 5 countries by TX_NEW in FY2025"` (writes `results/q1.json`).

For local runs, copy `.env.example` to `.env` in each bundle and fill in the profile, experiment ID and (orchestrator) `GENIE_SPACE_ID`.

## Switching web grounding to Bedrock Mantle

No code change. In `orchestrator/databricks.yml`, uncomment the Mantle block: `WEB_GROUNDING_BASE_URL`, `WEB_GROUNDING_MODEL`, `WEB_GROUNDING_EXTERNAL_ACCESS=false` (keeps search inside the AWS index), and `WEB_GROUNDING_API_KEY` from a secret scope resource. Not yet tested against real Mantle.

## Gotchas

- Genie through the orchestrator runs as the app service principal, so the SP needs UC `SELECT` and warehouse `CAN_USE`. Use on-behalf-of-user auth if per-user data access matters (PII/PHI).
- Genie calls need the **Managed MCP Servers** preview enabled (workspace Previews page; default off on FedRAMP Moderate).
- On FedRAMP Moderate (CSP) workspaces GPT-5.x models aren't available, so the default web-grounding model won't exist there; use the Mantle settings above or remove the tool.
- Keep the orchestrator on Claude Sonnet 4.6. Claude 5.x returns tool-call content the Agents SDK can't parse.
- Don't ship a locally generated `uv.lock`; it can pin a private package index the Apps build can't reach. It's excluded via `.gitignore` and `sync.exclude`.
- Apps don't scale to zero. Stop them when idle: `databricks apps stop <app-name>`.
- The `start-app` command clones and builds the chat UI on startup, so the first request after a restart can return 502 for about 30s.
