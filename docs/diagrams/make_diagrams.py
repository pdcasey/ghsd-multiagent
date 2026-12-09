"""Generate the draw.io diagrams for this repo.

Usage: python3 docs/diagrams/make_diagrams.py
Needs DrawioBuilder (generate_drawio.py) on DRAWIO_BUILDER_PATH.
"""
import os
import sys

sys.path.insert(0, os.path.expanduser(os.getenv(
    "DRAWIO_BUILDER_PATH",
    "~/.vibe/marketplace/plugins/fe-specialized-agents/skills/drawio-diagram/scripts")))
from generate_drawio import DrawioBuilder, load_icons  # noqa: E402

OUT = os.path.dirname(os.path.abspath(__file__))
icons = load_icons()


def sub(label, text):
    return f"<b>{label}</b><br><font style='font-size:9px'>{text}</font>"


# ---------------------------------------------------------------------------
# 1. Architecture
# ---------------------------------------------------------------------------
def architecture():
    b = DrawioBuilder(width=1260, height=760, icons_cache=icons)
    b.add_title(30, 10, 1100, "GHSD multi-agent orchestrator",
                subtitle="Reference design on Databricks Apps. The orchestrator routes each question "
                         "to one or more sub-agents and merges the answers.")

    # Column 1: users
    c_user = b.add_container(30, 90, 180, 300, "Users", "sources")
    user = b.add_node(15, 50, 150, 80, sub("GHSD analyst", "chat UI in the browser"),
                      "purple", icon_name="users", parent=c_user)
    api = b.add_node(15, 180, 150, 80, sub("Other apps", "Responses API<br>apps/agent-ghsd-orchestrator"),
                     "purple", icon_name="computer", parent=c_user)

    # Column 2: orchestrator
    c_orch = b.add_container(250, 90, 230, 300, "Orchestrator (Databricks App)", "compute")
    orch = b.add_node(20, 50, 190, 90, sub("agent-ghsd-orchestrator", "OpenAI Agents SDK<br>picks sub-agents, merges answers"),
                      "compute_green", icon_name="apps_services", parent=c_orch)
    llm = b.add_node(20, 165, 190, 50, sub("Claude Sonnet 4.6", "Databricks FMAPI"),
                     "orange", parent=c_orch, fallback_icon=False)
    b.add_node(20, 230, 190, 50, sub("MLflow traces", "experiment per app"),
               "white", parent=c_orch, fallback_icon=False)

    # Column 3: sub-agents
    c_sub = b.add_container(530, 90, 250, 500, "Sub-agents (tools)", "aiml")
    genie = b.add_node(20, 50, 210, 85, sub("Genie agent", "GHSD Program Results<br>called via managed MCP"),
                       "orange", icon_name="ai", parent=c_sub)
    outb = b.add_node(20, 165, 210, 85, sub("agent-ghsd-outbreak", "second Databricks App, Claude Sonnet 5.5<br>curated outbreak notes"),
                      "orange", icon_name="apps_services", parent=c_sub)
    web = b.add_node(20, 280, 210, 85, sub("query_web_grounding", "Responses API + web_search<br>default model: GPT-5.4 on FMAPI"),
                     "orange", icon_name="openai", parent=c_sub)

    # Column 4: data
    c_data = b.add_container(830, 90, 250, 500, "Data and sources", "medallion")
    uc = b.add_node(20, 50, 210, 85, sub("PEPFAR MER tables", "gold schema in Unity Catalog<br>SQL warehouse"),
                    "gold", icon_name="unity_catalog", parent=c_data)
    notes = b.add_node(20, 165, 210, 85, sub("Curated outbreak notes", "curated outbreak data in UC<br>(synthetic in the test build)"),
                       "gold", icon_name="delta_table", parent=c_data)
    www = b.add_node(20, 280, 210, 85, sub("Public web", "WHO, CDC, Africa CDC<br>labeled unverified"),
                     "white", icon_name="share", parent=c_data)
    mantle = b.add_aspirational_card(20, 390, 210, 85, "AWS Bedrock Mantle",
                                     sub="config-only swap, not yet tested<br>needed on FedRAMP Moderate", icon_name="aws", parent=c_data)

    # Edges
    b.add_edge(user, orch, "ask", exit_x=1, exit_y=0.5, entry_x=0, entry_y=0.3, stroke_width=2.5, font_style=1)
    b.add_edge(api, orch, "", exit_x=1, exit_y=0.5, entry_x=0, entry_y=0.7)
    b.add_edge(orch, llm, "", exit_x=0.5, exit_y=1, entry_x=0.5, entry_y=0)
    b.add_edge(orch, genie, "metrics", exit_x=1, exit_y=0.25, entry_x=0, entry_y=0.5, stroke_width=2.5, font_style=1, edge_style="straight")
    b.add_edge(orch, outb, "outbreaks", exit_x=1, exit_y=0.6, entry_x=0, entry_y=0.5, stroke_width=2.5, font_style=1, edge_style="straight")
    b.add_edge(orch, web, "latest news", exit_x=1, exit_y=0.95, entry_x=0, entry_y=0.5, stroke_width=2.5, font_style=1, edge_style="straight")
    b.add_edge(genie, uc, "SQL", exit_x=1, exit_y=0.5, entry_x=0, entry_y=0.5)
    b.add_edge(outb, notes, "", exit_x=1, exit_y=0.5, entry_x=0, entry_y=0.5)
    b.add_edge(web, www, "search", exit_x=1, exit_y=0.5, entry_x=0, entry_y=0.5)
    b.add_edge(web, mantle, "swap", exit_x=1, exit_y=0.85, entry_x=0, entry_y=0.5, dashed=True)

    # Governance banner
    c_gov = b.add_container(30, 620, 1080, 100, "Governance and deployment", "governance", dashed=True)
    b.add_node(20, 45, 260, 45, sub("Unity Catalog", "app service principal needs SELECT + warehouse CAN_USE"),
               "gov", parent=c_gov, fallback_icon=False)
    b.add_node(300, 45, 260, 45, sub("Declarative Automation Bundles", "two bundles, dev/prod targets, IDs as variables"),
               "indigo", parent=c_gov, fallback_icon=False)
    b.add_node(580, 45, 260, 45, sub("Routing rule", "curated sources first, web only for gaps"),
               "slate", parent=c_gov, fallback_icon=False)
    b.add_node(860, 45, 200, 45, sub("Prerequisite", "Managed MCP Servers preview on"),
               "slate", parent=c_gov, fallback_icon=False)

    b.add_note(1120, 380, 130, 150, "<b>Key</b><br>Solid = built and tested in a Databricks test workspace"
                                    "<br>Dashed = planned, not tested")
    path = os.path.join(OUT, "architecture.drawio")
    b.print_validation()
    b.save(path)
    return path


# ---------------------------------------------------------------------------
# 2. File structure
# ---------------------------------------------------------------------------
def file_structure():
    b = DrawioBuilder(width=1000, height=900, icons_cache=icons)
    b.add_title(30, 10, 950, "ghsd-multiagent repo layout",
                subtitle="Two Databricks App bundles plus a Genie agent definition and a test script")

    root = b.add_node(250, 80, 480, 55, sub("ghsd-multiagent/", "README.md  ·  TESTING.md  ·  .gitignore"),
                      "slate", fallback_icon=False)

    def folder(x, y, w, title, layer, files, color):
        h = 45 + len(files) * 62 + 5
        c = b.add_container(x, y, w, h, title, layer)
        for i, (name, desc) in enumerate(files):
            b.add_node(12, 42 + i * 62, w - 24, 52, sub(name, desc), color, parent=c, fallback_icon=False)
        return c, h

    top = 190
    c_orch, h1 = folder(30, top, 300, "orchestrator/  (App bundle)", "compute", [
        ("databricks.yml", "app resource, permissions, variables, dev/prod targets"),
        ("agent_server/agent.py", "sub-agents, web grounding tool, routing prompt"),
        ("agent_server/start_server.py", "MLflow AgentServer (Responses API)"),
        ("scripts/start_app.py", "runs backend + chat UI (start-app)"),
        ("pyproject.toml", "Python deps (uv)"),
    ], "compute_green")
    c_outb, _ = folder(30, top + h1 + 25, 300, "outbreak-agent/  (App bundle)", "aiml", [
        ("databricks.yml", "app resource, experiment variable"),
        ("agent_server/agent.py", "custom agent + get_outbreak_notes tool"),
    ], "orange")

    c_genie, h3 = folder(355, top, 290, "genie/", "medallion", [
        ("space.json", "Genie agent tables + instructions"),
    ], "gold")
    c_scripts, _ = folder(355, top + h3 + 25, 290, "scripts/", "cicd", [
        ("query_agent.py", "test harness for any agent URL"),
    ], "indigo")

    c_docs, h6 = folder(670, top, 300, "docs/", "consumption", [
        ("TESTING-frm.md", "FedRAMP Moderate test + Supervisor findings"),
        ("ghsd_multiagent.png / .svg / .d2", "Supervisor vs code orchestrator options"),
        ("diagrams/", "architecture + repo layout (.drawio, .png)"),
    ], "purple")

    for c in (c_orch, c_genie, c_docs):
        b.add_edge(root, c, "", exit_x=0.5, exit_y=1, entry_x=0.5, entry_y=0)
    b.add_edge(c_orch, c_outb, "", exit_x=0.5, exit_y=1, entry_x=0.5, entry_y=0, dashed=True, end_arrow="none")
    b.add_edge(c_genie, c_scripts, "", exit_x=0.5, exit_y=1, entry_x=0.5, entry_y=0, dashed=True, end_arrow="none")

    b.add_note(670, top + h6 + 25, 300, 110,
               "<b>Not in git</b><br>.env, uv.lock (a local lock file can pin a private package index "
               "and break the Apps build), .venv, .databricks, e2e-chatbot-app-next (cloned at app start).")
    b.add_note(670, top + h6 + 155, 300, 120,
               "<b>Deploy order</b><br>1. Create Genie agent from genie/space.json<br>2. outbreak-agent bundle<br>"
               "3. orchestrator bundle<br>4. UC grants for the orchestrator SP")
    path = os.path.join(OUT, "file-structure.drawio")
    b.print_validation()
    b.save(path)
    return path


if __name__ == "__main__":
    print(architecture())
    print(file_structure())
