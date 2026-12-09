"""
Multi-agent orchestrator template.

!! CONFIGURATION REQUIRED !!
This template is NOT ready to run out of the box. You must configure the
placeholder values below before running. Search for "TODO:" to find all
values that need to be set.

This agent demonstrates querying multiple backends from a single orchestrator:
  1. Another agent deployed as a Databricks App  (via DatabricksOpenAI Responses API)
  2. A Genie space                                (via built-in Databricks MCP server)
  3. A knowledge-assistant serving endpoint        (via DatabricksOpenAI Responses API)
  4. A model on a serving endpoint                 (via DatabricksOpenAI Responses API)

NOTE: The serving endpoint tools use the Responses API exclusively. Your
endpoints must be Responses API-compatible — these appear as "Agent
(Responses)" in the Task column on the Serving UI in Databricks. Endpoints
that only support the Chat Completions API ("LLM" task type) will NOT work
with this template as-is.
"""

import logging
import os
from datetime import date
from contextlib import AsyncExitStack
from typing import AsyncGenerator

import mlflow
from agents import Agent, Runner, function_tool, set_default_openai_api, set_default_openai_client
from agents.tracing import set_trace_processors
from databricks_openai import AsyncDatabricksOpenAI
from openai import AsyncOpenAI
from databricks_openai.agents import McpServer
from mlflow.genai.agent_server import invoke, stream
from mlflow.types.responses import (
    ResponsesAgentRequest,
    ResponsesAgentResponse,
    ResponsesAgentStreamEvent,
)

from agent_server.history import normalize_history_items
from agent_server.utils import (
    build_mcp_url,
    get_session_id,
    get_user_workspace_client,
    process_agent_stream_events,
)

# ---------------------------------------------------------------------------
# TODO: Configure the subagents for your environment.
#   - Uncomment and configure entries in SUBAGENTS to add backends the
#     orchestrator can call.  Each entry becomes a separate tool.
#   - "type" determines how the backend is called:
#       "app"              → Responses API via apps/<endpoint>
#       "serving_endpoint" → Responses API via <endpoint> (must be task type
#                            agent/v1/responses, shown as "Agent (Responses)"
#                            on the Serving UI)
#       "genie"            → Databricks MCP server for a Genie space
#                            (requires "space_id" instead of "endpoint")
# ---------------------------------------------------------------------------

SUBAGENTS = [
    {
        "name": "genie",
        "type": "genie",
        "space_id": os.environ["GENIE_SPACE_ID"],
        "description": (
            "GHSD PEPFAR program results Genie agent: MER indicator results and targets "
            "(HIV testing, treatment, viral suppression, PrEP, OVC, VMMC) by country, fiscal year, quarter, sex and age."
        ),
    },
    {
        "name": "outbreak_app",
        "type": "app",
        "endpoint": os.getenv("OUTBREAK_APP_NAME", "agent-ghsd-outbreak"),
        "description": (
            "Custom GHSD outbreak briefing agent hosted on Databricks Apps. Current outbreak and "
            "disease-surveillance notes for Kenya, Uganda, Zambia, with sources. No program metrics."
        ),
    },
]

assert SUBAGENTS, (
    "Configure at least one subagent in SUBAGENTS above. "
    "Uncomment an entry and replace placeholder values. See README.md."
)

# ---------------------------------------------------------------------------
# Client setup
# ---------------------------------------------------------------------------

# NOTE: this will work for all databricks models OTHER than GPT-OSS, which uses a slightly different API
set_default_openai_client(AsyncDatabricksOpenAI())
set_default_openai_api("chat_completions")
set_trace_processors([])  # only use mlflow for trace processing
mlflow.openai.autolog()
logging.getLogger("mlflow.utils.autologging_utils").setLevel(logging.ERROR)
logger = logging.getLogger(__name__)

# Async client used inside tool functions to query other agents / endpoints
_tool_client = AsyncDatabricksOpenAI()

# ---------------------------------------------------------------------------
# Subagent tools — one tool per non-genie SUBAGENTS entry
# ---------------------------------------------------------------------------


def _make_subagent_tool(subagent: dict):
    """Create a function_tool for a single subagent definition."""
    endpoint = subagent["endpoint"]
    model = f"apps/{endpoint}" if subagent["type"] == "app" else endpoint

    async def _call(question: str) -> str:
        # Calls a Databricks endpoint/app, not the OpenAI platform, so OpenAI-only
        # abuse-monitoring params like safety_identifier don't apply.
        response = await _tool_client.responses.create(  # nosemgrep: openai-missing-safety-identifier-python
            model=model,
            input=[{"role": "user", "content": question}],
        )
        return response.output_text

    # Give the function a unique name and docstring so the orchestrator
    # sees it as a distinct, well-described tool.
    _call.__name__ = f"query_{subagent['name']}"
    _call.__doc__ = subagent["description"]
    return function_tool(_call)


subagent_tools = [_make_subagent_tool(sa) for sa in SUBAGENTS if sa["type"] != "genie"]

# ---------------------------------------------------------------------------
# Web-grounding subagent (stand-in for AWS Bedrock Mantle)
#
# Any OpenAI-compatible Responses API endpoint with a web_search tool works here.
#   Default (stand-in): Databricks FMAPI GPT-5.4, auth = app service principal.
#   Mantle: set WEB_GROUNDING_BASE_URL to the Bedrock Mantle endpoint
#           (e.g. https://bedrock-mantle.us-east-1.api.aws/v1), WEB_GROUNDING_MODEL
#           to the Mantle model ID, WEB_GROUNDING_API_KEY from a secret resource, and
#           WEB_GROUNDING_EXTERNAL_ACCESS=false to keep search inside the AWS index.
# ---------------------------------------------------------------------------

WEB_MODEL = os.getenv("WEB_GROUNDING_MODEL", "databricks-gpt-5-4")
WEB_BASE_URL = os.getenv("WEB_GROUNDING_BASE_URL")
WEB_EXTERNAL_ACCESS = os.getenv("WEB_GROUNDING_EXTERNAL_ACCESS")  # "true"/"false"/unset


def _web_client():
    if WEB_BASE_URL:
        return AsyncOpenAI(base_url=WEB_BASE_URL, api_key=os.environ["WEB_GROUNDING_API_KEY"])
    return _tool_client


@function_tool
async def query_web_grounding(question: str) -> str:
    """Live public web search for recent outbreak or global-health news, with cited URLs.
    Use when the user asks for the latest public reporting, or for a country or disease
    the curated outbreak notes don't cover. Results come from the open web, so they are
    unverified and must be labeled as such."""
    tool = {"type": "web_search"}
    if WEB_EXTERNAL_ACCESS is not None:
        tool["external_web_access"] = WEB_EXTERNAL_ACCESS.lower() == "true"
    response = await _web_client().responses.create(  # nosemgrep: openai-missing-safety-identifier-python
        model=WEB_MODEL,
        tools=[tool],
        input=(
            f"Today is {date.today().isoformat()}. Answer briefly for a global health analyst. "
            "Search for the most recent reporting first (last 90 days) and give the date of each "
            "source. If nothing recent exists, say so before giving older context. Prefer WHO, CDC, "
            "Africa CDC and ministry of health sources. Include source URLs.\n\n" + question
        ),
    )
    return response.output_text


subagent_tools.append(query_web_grounding)


# ---------------------------------------------------------------------------
# MCP server + orchestrator agent
# ---------------------------------------------------------------------------


def build_mcp_servers() -> list[McpServer]:
    """Build a Genie MCP server for each genie subagent configured (usually 0 or 1)."""
    return [
        McpServer(url=build_mcp_url(f"/api/2.0/mcp/genie/{sa['space_id']}"), name="Genie")
        for sa in SUBAGENTS
        if sa["type"] == "genie"
    ]


async def connect_healthy_mcp_servers(
    stack: AsyncExitStack, servers: list[McpServer]
) -> tuple[list[McpServer], list[str]]:
    """Connect each MCP server and verify it can actually list its tools.

    The Agents SDK lists each server's tools lazily inside ``Runner.run``, so a server that
    connects but fails at list time (e.g. an unauthorized Genie space) would otherwise crash
    the whole request — including the unrelated subagent tools. We list tools here, per
    server: healthy servers are kept; any that fails to connect OR to list is dropped and its
    name returned, so the orchestrator runs with whatever is available instead of erroring out.

    Returns (healthy_servers, unavailable_names).
    """
    healthy: list[McpServer] = []
    unavailable: list[str] = []
    for server in servers:
        name = getattr(server, "name", "MCP server")
        try:
            connected = await stack.enter_async_context(server)
            await connected.list_tools()  # forces the connectivity + authorization check now
            healthy.append(connected)
        except Exception:
            logger.warning("MCP server %r unavailable; continuing without it.", name, exc_info=True)
            unavailable.append(name)
    return healthy, unavailable


def create_orchestrator_agent(
    mcp_servers: list[McpServer], unavailable_tools: list[str] | None = None
) -> Agent:
    """Build the orchestrator agent with all tools and MCP servers."""
    # TODO: Update these instructions to match the tools you keep or add.
    # The more specific the instructions, the more accurately the agent will
    # route requests to the right tool.
    instructions = (
        "You are the GHSD orchestrator. Route the user's request:\n"
        "- Use the Genie MCP tools for PEPFAR program results, targets and achievement by country and fiscal year.\n"
        "- Use query_outbreak_app for current outbreak or disease-surveillance questions.\n"
        "- Use query_web_grounding only for the latest public reporting, or when the curated outbreak notes "
        "don't cover the country or disease. Label web results as unverified public sources and keep their URLs.\n"
        "Prefer curated sources (Genie, query_outbreak_app) over the web. "
        "If a question needs several sources, call them and combine, citing each source."
    )
    if unavailable_tools:
        names = ", ".join(sorted(set(unavailable_tools)))
        instructions += (
            f"\n\nThese data sources are currently UNAVAILABLE (not authorized or unreachable "
            f"right now): {names}. If answering requires one of them, briefly tell the user it "
            "isn't available right now instead of guessing, and use whatever else you have."
        )
    return Agent(
        name="Orchestrator",
        instructions=instructions,
        model="databricks-claude-sonnet-4-6",  # TODO: change model if desired
        mcp_servers=mcp_servers,
        tools=subagent_tools,
    )


# ---------------------------------------------------------------------------
# MLflow Responses API handlers
# ---------------------------------------------------------------------------


@invoke()
async def invoke_handler(request: ResponsesAgentRequest) -> ResponsesAgentResponse:
    if session_id := get_session_id(request):
        mlflow.update_current_trace(metadata={"mlflow.trace.session": session_id})
    # Optionally use the user's workspace client for on-behalf-of authentication
    # user_workspace_client = get_user_workspace_client()
    async with AsyncExitStack() as stack:
        servers, unavailable = await connect_healthy_mcp_servers(stack, build_mcp_servers())
        agent = create_orchestrator_agent(servers, unavailable)
        messages = normalize_history_items([i.model_dump() for i in request.input])
        result = await Runner.run(agent, messages)
        return ResponsesAgentResponse(output=[item.to_input_item() for item in result.new_items])


@stream()
async def stream_handler(request: ResponsesAgentRequest) -> AsyncGenerator[ResponsesAgentStreamEvent, None]:
    if session_id := get_session_id(request):
        mlflow.update_current_trace(metadata={"mlflow.trace.session": session_id})
    # Optionally use the user's workspace client for on-behalf-of authentication
    # user_workspace_client = get_user_workspace_client()
    async with AsyncExitStack() as stack:
        servers, unavailable = await connect_healthy_mcp_servers(stack, build_mcp_servers())
        agent = create_orchestrator_agent(servers, unavailable)
        messages = normalize_history_items([i.model_dump() for i in request.input])
        result = Runner.run_streamed(agent, input=messages)

        async for event in process_agent_stream_events(result.stream_events()):
            yield event
