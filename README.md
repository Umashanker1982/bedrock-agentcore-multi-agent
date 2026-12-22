# OpsAssist: Multi-Agent Support Assistant on Amazon Bedrock AgentCore

A two-agent customer-support assistant **deployed on Amazon Bedrock AgentCore**. It uses:
- **AgentCore Runtime** to host the agents
- **AgentCore Gateway** (MCP) to expose three enterprise tools
- **AgentCore Memory** for conversation context
- **CloudWatch / OpenTelemetry** for observability

All customer and order data is invented test data.

> **Model note:** the lab recommends Claude via Bedrock. Claude on Bedrock was not enabled for this new AWS account; it returned `AccessDeniedException`, even on a paid plan, and an AWS support case is open. **With the instructor's approval**, the agents use **Claude Haiku 5.5 through the course SharedLLM gateway** (Anthropic-compatible API). Everything else runs on AWS AgentCore. To switch to Bedrock once access is granted, set `MODEL_PROVIDER=bedrock` (model ID `us.anthropic.claude-haiku-5-5`) and redeploy. It is a one-line change.

## What it does

A support agent asks about a customer. In the deployed demo, 3 separate invocations share one session:

1. *"Customer C-1001 says their order is late. What's going on?"*
   → The Orchestrator calls `get_customer_record` and `query_orders` through the Gateway, and finds O-5001 delayed at a regional hub.
2. *"Please email her a short update about that delayed order."*
   → **Memory** resolves "her" and "that order" from turn 1, then the Orchestrator calls `send_notification`.
3. *"Write a case note for the file."*
   → The Orchestrator hands the facts to the **Summarizer agent**, which returns a structured note.

Results are in [`evidence/runtime_invocations.jsonl`](evidence/runtime_invocations.jsonl).

## Architecture

```mermaid
flowchart LR
    U[Support agent / client<br/>scripts/05_invoke_demo.py] -->|InvokeAgentRuntime<br/>session id| RT
    subgraph RT[AgentCore Runtime: fde_lab13_opsassist]
        O[Orchestrator agent<br/>Strands] -->|agent-as-tool| S[Summarizer agent<br/>Strands]
    end
    O -->|load last 5 turns / write turn| M[(AgentCore Memory<br/>short-term events)]
    O -->|MCP over HTTPS<br/>Bearer token| GW[AgentCore Gateway<br/>fde-lab13-gateway]
    COG[Amazon Cognito<br/>client-credentials OAuth] -.token.-> O
    GW -.validates JWT.-> COG
    GW -->|Lambda target| L[Lambda: fde-lab13-support-tools<br/>get_customer_record<br/>query_orders<br/>send_notification]
    O & S -->|Messages API| LLM[Claude Haiku 5.5<br/>via SharedLLM, or Bedrock]
    SM[(Secrets Manager<br/>fde-lab13/opsassist)] -.model key + OAuth client.-> RT
    RT -.OTel logs, spans.-> CW[CloudWatch Logs<br/>+ Transaction Search]
    GW -.app logs.-> CW
    L -.audit logs + metrics.-> CW
```

Design decisions and trade-offs are in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Lab requirements checklist

| Requirement | Where |
|---|---|
| Foundation model (Claude) | Claude Haiku 5.5 (`claude-haiku-5-5`) via SharedLLM, with instructor approval; Bedrock ID `us.anthropic.claude-haiku-5-5` behind `MODEL_PROVIDER=bedrock` |
| AgentCore Runtime runs the agents | `agent/agent.py`, deployed by `scripts/04_deploy_runtime.py` as runtime `fde_lab13_opsassist` |
| Multi-agent | Orchestrator + Summarizer (agent-as-tool) |
| Gateway with ≥2 enterprise tools | `fde-lab13-gateway` → Lambda target with 3 tools (`tools/`) |
| Memory or identity | **Both:** AgentCore Memory (short-term, cross-invocation context), and Cognito OAuth so the agent calls the Gateway as a scoped client-credentials principal |
| Observability | Structured invocation records + OTel logs in the runtime log group, Gateway app logs, Lambda audit logs + metrics, spans via CloudWatch Transaction Search (`evidence/`) |
| No live credentials | Secrets live in AWS Secrets Manager; `.env` and `deploy_state.json` are git-ignored |

## AWS details

| Item | Value |
|---|---|
| Region | `us-east-1` |
| Model | `claude-haiku-5-5` (SharedLLM). Bedrock alternative: `us.anthropic.claude-haiku-5-5` |
| Runtime | `fde_lab13_opsassist` (direct code deploy, Python 3.12, ARM64) |
| Gateway | `fde-lab13-gateway` (MCP, Cognito JWT inbound auth, Lambda target `support-tools`) |
| Memory | `fde_lab13_opsassist_memory` (short-term events, 7-day expiry) |
| Tools Lambda | `fde-lab13-support-tools` (Python 3.12) |
| Secret | `fde-lab13/opsassist` |

## Repository layout

```
agent/agent.py               Orchestrator + Summarizer, Memory, Gateway MCP client (Runtime entrypoint)
agent/requirements.txt       Runtime dependencies
tools/lambda_function.py     The three Gateway tools (test data, input validation, audit log)
tools/tool_schema.json       MCP tool schemas registered on the Gateway target
scripts/01_tools_lambda.py   Create the tools Lambda + role
scripts/02_gateway.py        Create Cognito authorizer, Gateway and Lambda target
scripts/03_memory_secret_observability.py   Memory, runtime secret, Transaction Search
scripts/04_deploy_runtime.py configure | launch | perms  (deploy to AgentCore Runtime)
scripts/05_invoke_demo.py    3-turn demo against the deployed runtime
scripts/06_collect_observability.py   Export logs, spans and metrics to evidence/
scripts/07_make_dashboard.py Render evidence/observability_dashboard.png
scripts/99_cleanup.py        Delete every resource the lab created
evidence/                    Captured outputs from the real deployment
docs/ARCHITECTURE.md         Architecture note
```

## Setup

Prerequisites: Python 3.10+, an AWS account, and IAM credentials with permission to create IAM roles, Lambda, Cognito, Secrets Manager and AgentCore resources. Use a short-lived IAM user or role, and delete it afterwards. No Docker is needed, because the runtime uses direct code deploy.

```bash
pip install -r requirements.txt
# Credentials come from your environment or a git-ignored .env:
#   AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_REGION=us-east-1
#   ANTHROPIC_API_KEY=<SharedLLM key>   ANTHROPIC_BASE_URL=https://api.sharedllm.com/anthropic
cd scripts
python 01_tools_lambda.py
python 02_gateway.py
python 03_memory_secret_observability.py
python 04_deploy_runtime.py launch
python 04_deploy_runtime.py perms        # lets the runtime read its secret and use Memory
python 05_invoke_demo.py                 # runs the 3-turn conversation
python 06_collect_observability.py       # exports evidence (spans can take ~5-10 min to appear)
python 07_make_dashboard.py
python 99_cleanup.py                     # tear everything down
```

Resource IDs created along the way are written to `deploy_state.json`, which is git-ignored because it holds the Cognito client secret.

## Observability evidence

From the real deployment, in `evidence/`:

- `runtime_invocations.jsonl`: client-side record of each invocation (prompt, tools used, latency, answer)
- `runtime_invocation_logs.jsonl`: the agent's own structured `invocation` log line from the runtime log group, with session, tools used, whether memory history was loaded, tokens and latency. The OTel log records carry the trace and span IDs.
- `tool_lambda_logs.jsonl`: each Gateway → Lambda tool call, plus the `send_notification` audit record
- OTel trace IDs: every runtime log record carries `traceId` and `spanId`. Transaction Search (`aws/spans`) is enabled by step 03; `06_collect_observability.py` exports spans to `otel_spans.jsonl` once CloudWatch has indexed them
- `cloudwatch_metrics.json`: Lambda invocation and duration metrics
- `observability_dashboard.png`: rendered summary

## Security notes

- The model key and the Gateway OAuth client secret are stored in **Secrets Manager**. The runtime role gets `GetSecretValue` on that one secret only, plus event access on this one Memory resource.
- The Gateway rejects calls without a valid Cognito JWT. The agent uses its own client-credentials identity, never the end user's.
- `send_notification` is simulated: nothing leaves AWS. It validates the channel and message length and writes an audit log line. The Orchestrator prompt only allows it when the user explicitly asks.
- The deployment IAM user is temporary and is deleted after the lab.
