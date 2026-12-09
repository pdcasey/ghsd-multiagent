"""Query a Responses-API agent (serving endpoint or app URL), auto-approving tool approval requests.
Usage: DATABRICKS_CONFIG_PROFILE=<profile> query_agent.py <label> <url> "<question>"
Writes results/<label>.json.
"""
import json, os, subprocess, sys, time, requests

label, url, question = sys.argv[1], sys.argv[2], sys.argv[3]
tok = json.loads(subprocess.check_output(
    ["databricks", "auth", "token", "--profile", os.getenv("DATABRICKS_CONFIG_PROFILE", "DEFAULT"), "-o", "json"]))["access_token"]
hdr = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
history = [{"role": "user", "content": question}]
t0 = time.time(); trace = []; approvals = 0
for turn in range(6):
    r = requests.post(url, headers=hdr, json={"input": history}, timeout=600)
    body = r.text
    try:
        data = r.json()
    except Exception:
        print(f"[{label}] HTTP {r.status_code} non-JSON: {body[:600]}"); sys.exit(1)
    out = data.get("output") or []
    if r.status_code != 200 or data.get("error"):
        print(f"[{label}] HTTP {r.status_code} error: {json.dumps(data)[:800]}"); sys.exit(1)
    pending = [o for o in out if o.get("type") == "mcp_approval_request"]
    for o in out:
        trace.append(o.get("type") + (":" + o["name"] if o.get("name") else ""))
    if not pending:
        history += out
        break
    # Approval requests must be the last items, each followed directly by its response.
    history += [o for o in out if o.get("type") != "mcp_approval_request"]
    for p in pending:
        approvals += 1
        history += [p, {"type": "mcp_approval_response", "approval_request_id": p["id"], "approve": True}]
elapsed = time.time() - t0
final = [o for o in out if o.get("type") == "message"]
text = "\n".join(c.get("text", "") for c in final[-1]["content"]) if final else "(no final message)"
json.dump({"label": label, "question": question, "elapsed_s": round(elapsed, 1), "approvals": approvals,
           "trace": trace, "answer": text, "raw_last": data}, open(f"results/{label}.json", "w"), indent=2)
print(f"=== [{label}] {elapsed:.1f}s, approvals={approvals}\nQ: {question}\nroute: {', '.join(trace)}\n---\n{text}\n")
