"""Render evidence/observability_dashboard.png from the captured evidence files."""
import json
from collections import Counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from common import ROOT

ev = ROOT / "evidence"
inv = [json.loads(l) for l in (ev / "runtime_invocations.jsonl").read_text().splitlines() if l.strip()]
logs = []
for l in (ev / "runtime_invocation_logs.jsonl").read_text().splitlines():
    msg = json.loads(l)["message"]
    try:
        body = json.loads(msg)
        body = json.loads(body["body"]) if isinstance(body.get("body"), str) and body["body"].startswith("{") else body
    except Exception:
        continue
    if body.get("event") == "invocation":
        logs.append(body)

fig, ax = plt.subplots(1, 3, figsize=(15, 4.2))
lat = [r["client_latency_ms"] / 1000 for r in inv]
ax[0].bar(range(1, len(lat) + 1), lat, color="#3b6ea5")
ax[0].set_title("End-to-end latency per invocation")
ax[0].set_xlabel("invocation #"); ax[0].set_ylabel("seconds")
tools = Counter(t.split("___")[-1] for r in inv for t in (r.get("tools_used") or []))
ax[1].barh(list(tools.keys()), list(tools.values()), color="#5a9e6f")
ax[1].set_title("Tool calls (Gateway tools + Summarizer agent)")
tok_in = [r.get("input_tokens") or 0 for r in logs]; tok_out = [r.get("output_tokens") or 0 for r in logs]
x = range(1, len(logs) + 1)
ax[2].bar(x, tok_in, label="input", color="#c9a227"); ax[2].bar(x, tok_out, bottom=tok_in, label="output", color="#a14a3b")
ax[2].set_title("Tokens per invocation (runtime log records)"); ax[2].set_xlabel("record #"); ax[2].legend()
for a in ax:
    a.spines[["top", "right"]].set_visible(False)
fig.suptitle("OpsAssist on AgentCore Runtime: observability summary (us-east-1)", fontweight="bold")
fig.tight_layout()
fig.savefig(ev / "observability_dashboard.png", dpi=120)
print("records:", len(inv), "runtime log records:", len(logs), "tools:", dict(tools))
