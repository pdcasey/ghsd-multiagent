# GHSD multi-agent test on AWS Commercial FedRAMP Moderate

**Date:** 2026-11-17
**Workspace:** Databricks test workspace on AWS us-east-1 with the compliance security profile (FEDRAMP_MODERATE)
**Question:** Can a supervisor sit over a Genie Agent plus a custom agent (replacing the KA) on FRM, and what is the best practice?

## What was built

| Component | Name | Notes |
|---|---|---|
| Genie Agent | `GHSD Test Agent` | Over a small synthetic `program_results` table |
| Custom agent on Apps | `agent-ghsd-outbreak` | `app-templates/agent-openai-agents-sdk`, legacy MLflow AgentServer, `uv run start-server` (API only, no UI), Claude Sonnet 5.5, one tool returning synthetic curated outbreak notes. bundle now in `outbreak-agent/` |
| Custom agent on Model Serving | `ghsd-outbreak-ms-agent` | Same logic as an MLflow ResponsesAgent, registered as a UC model, deployed with `agents.deploy` (not included in this repo) |
| Option 1: Supervisor Agent | `GHSD Supervisor FRM Test`  | Tools: `program_metrics` (genie_space), `outbreak_briefing` (app), `outbreak_ms` (serving_endpoint) |
| Option 2: Code orchestrator | `agent-ghsd-orchestrator` | `app-templates/agent-openai-agents-sdk-multiagent`, API only, bundle now in `orchestrator/`. Subagents: Genie (managed MCP), `agent-ghsd-outbreak` (app), `ghsd-outbreak-ms-agent` (serving_endpoint) |

Harness: `query_agent.py` (Responses API, auto-approves `mcp_approval_request`). Raw outputs are not included in this repo.

## Results

| Test | Result | Time | Route |
|---|---|---|---|
| Custom agent, local | PASS | 7.2s | get_outbreak_notes x2 |
| Custom agent, deployed App (/responses, /invocations) | PASS | 3-4s | |
| Opt 1 Q1 Genie only | PASS | 29.8s | program_metrics |
| Opt 1 Q2 custom agent only | PASS | 12.6s | approval > outbreak_briefing |
| Opt 1 Q3 both | PASS | 23.8s | program_metrics + approval > outbreak_briefing, merged answer w/ source |
| Opt 1 Q4 Model Serving subagent | PARTIAL | 14.7s | routed to outbreak_ms, sub-agent failed (perm), Supervisor fell back to outbreak_briefing |
| Opt 2 local, custom agent | PASS | 12.0s | query_outbreak_app |
| Opt 2 deployed, custom agent | PASS | 9.0s | query_outbreak_app via orchestrator SP |
| Opt 2 deployed, Genie | BLOCKED | | Managed MCP Servers preview off on ws |
| Model Serving agent direct | FAIL | | `USE CATALOG on system` missing for endpoint identity |

## Findings (FRM-specific and general)

1. **Supervisor + custom agent App works on FRM**, but the App name must start with `agent-`. With any other name (first try: `ghsd-outbreak-agent`) the Supervisor treats the App as an MCP server and fails: `Failed to register tools from Databricks App MCP server '...': Session terminated`. (`mcp-` prefix = MCP app.) Not stated on the Supervisor docs page.
2. **Supervisor asks for approval before calling an App or serving-endpoint subagent** (`mcp_approval_request`), even for a custom agent. Genie calls need no approval. API clients must send `mcp_approval_response`, and it must be the last input item, right after its request, or the call fails with `Invalid message sequence. The approval response was in an unexpected position.` A custom UI has to handle this.
3. **Supervisor endpoint streams by default**, so `databricks api post` can't parse it; use curl or the SDK.
4. **CLI v1.25 cannot attach `serving_endpoint` Supervisor tools** (`unknown field: serving_endpoint`); the REST API `POST /api/2.1/supervisor-agents/{id}/tools?tool_id=...` works.
5. **Supervisor degrades gracefully:** when a subagent fails it falls back to another relevant subagent.
6. **Genie in the Supervisor works without the Managed MCP preview; Genie in a code orchestrator does not.** The orchestrator calls Genie via `/api/2.0/mcp/genie/{space_id}`, which returns `NOT_FOUND: Databricks managed MCP servers are not enabled` until an admin enables **Managed MCP Servers** (Public Preview, default off on this FRM ws).
7. **Claude 5.x breaks the OpenAI Agents SDK orchestrator template on chat completions.** `databricks-claude-sonnet-5-5` and `opus-5-5` return `content` as a list of `reasoning` blocks when calling tools; the SDK converter expects a string (`ResponseOutputText text Input should be a valid string`). The template defaults to Sonnet 5.5. Workaround used: `databricks-claude-sonnet-4-6` (returns a string). The single custom agent on Sonnet 5.5 did not hit this in testing.
8. **App-to-app CAN_USE is granted by the DAB `app` resource** (CLI v1.25). The docs say to grant it by hand after deploy; not needed here (verified orchestrator SP has CAN_USE on `agent-ghsd-outbreak`).
9. **Model Serving-hosted agent hit a Unity AI Gateway permission:** `User is missing privileges: USE CATALOG on system` when calling the foundation model. The App-hosted agent did not. Model Serving agents are also labeled legacy (`agents.deploy` prints "Databricks recommends Databricks Apps for new agent deployments").
10. Apps cold start: a request right after `bundle run` returned 502 while the server finished startup (~10s).

## Recommendation for GHSD

- Host the custom agent on **Databricks Apps, named `agent-*`**, API only (`start-server`).
- **POC:** keep the Supervisor over Genie + the `agent-*` App. Plan for the approval prompt on custom-agent calls.
- **Production / ATO:** code orchestrator on Apps (DAB). Requires the **Managed MCP Servers** preview enabled, and pin the orchestrator to a model the Agents SDK parses (Sonnet 4.6 today) or patch the converter.

## Not covered

- Screenshots: all components are API only (no UI), so results are captured as JSON in `results/`.
- End-user (non-admin) permission behavior; all tests ran as a workspace admin.
- Opt 2 Genie route and Model Serving subagent end to end (blocked on findings 6 and 9).
