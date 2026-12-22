"""Invoke the deployed OpsAssist runtime: a 3-turn conversation in one session (memory)."""
import json
import sys
import time
import uuid

import boto3
from common import REGION, ROOT, load_env, state

load_env()
s = state()
client = boto3.client("bedrock-agentcore", region_name=REGION)
session = sys.argv[1] if len(sys.argv) > 1 else f"demo-{uuid.uuid4().hex}"   # >=33 chars
turns = sys.argv[2:] or [
    "Customer C-1001 says their order is late. What's going on?",
    "Please email her a short update about that delayed order.",
    "Write a case note for the file.",
]
out = ROOT / "evidence" / "runtime_invocations.jsonl"
for prompt in turns:
    t0 = time.time()
    resp = client.invoke_agent_runtime(agentRuntimeArn=s["agent_arn"], runtimeSessionId=session,
                                       payload=json.dumps({"prompt": prompt, "actor_id": "support-agent-1"}))
    body = json.loads(resp["response"].read())
    rec = {"session_id": session, "prompt": prompt, "tools_used": body.get("tools_used"),
           "agent_latency_ms": body.get("latency_ms"), "client_latency_ms": int((time.time() - t0) * 1000),
           "trace_id": resp.get("traceId"), "answer": body.get("answer")}
    with out.open("a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps({k: rec[k] for k in ("prompt", "tools_used", "client_latency_ms", "trace_id")}))
    print("  ->", (rec["answer"] or "")[:300].replace("\n", " "))
