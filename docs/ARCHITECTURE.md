# Architecture Note: OpsAssist on Amazon Bedrock AgentCore

## Problem

Retail support agents spend several minutes per ticket switching between the CRM, the orders database and the notification tool before they can answer "where is my order?". OpsAssist gathers those facts through governed tools, answers in plain language, sends updates on request, and writes the case note.

## Components

| Layer | Choice | Why |
|---|---|---|
| Agent hosting | **AgentCore Runtime**, direct code deploy | Managed, session-isolated microVMs per session. No container build to maintain. Built-in OTel. |
| Agents | **Orchestrator** + **Summarizer** (Strands, agent-as-tool) | The Orchestrator owns tool use and dialogue. The Summarizer has a narrow, tool-less job: turn facts into a fixed-format note. Separating them keeps the summary grounded and the prompt small. |
| Tools | **AgentCore Gateway** → Lambda target, MCP | One governed entry point for tools. Schemas are registered centrally, and the agent discovers them with `tools/list`. Adding a tool needs no agent redeploy. |
| Identity | **Cognito** client-credentials JWT on the Gateway | The agent acts under a scoped machine principal. Unauthenticated calls are rejected at the Gateway. |
| Memory | **AgentCore Memory**, short-term events | Runtime sessions are stateless between invocations. Memory stores each turn, keyed by actor and session, so "email *her* about *that* order" resolves correctly. |
| Model | Claude Haiku 5.5 | Fast and cheap enough for tool-heavy support turns. Reached via the course SharedLLM gateway because Bedrock Claude access is pending on the account (instructor-approved). Bedrock is a config switch. |
| Secrets | **Secrets Manager** | The model key and OAuth client are never in code, the image or git. |
| Observability | Runtime OTel logs, CloudWatch Transaction Search spans, Gateway app logs, Lambda logs and metrics | One trace or log trail per invocation: request → tool calls → answer. |

## Request flow

1. The client calls `InvokeAgentRuntime` with a session ID (33+ characters).
2. The Runtime starts or reuses that session's microVM and runs `invoke()`.
3. The agent reads its config from Secrets Manager (cached) and loads the last 5 turns from Memory.
4. The agent gets a Cognito token (cached until near expiry) and opens an MCP session to the Gateway.
5. The Orchestrator plans, then calls tools. The Gateway validates the JWT and invokes the Lambda with the tool name in the client context.
6. If a case note is requested, the Orchestrator calls the Summarizer agent.
7. The answer is returned. The turn is written to Memory, and a structured `invocation` record is logged.

## Failure handling

| Failure | Behaviour |
|---|---|
| Unknown customer or order | The tool returns `found: false` or an error object. The agent says so and does not invent data. |
| Invalid notification (channel or length) | The Lambda rejects it with a reason. Nothing is "sent". |
| Expired Gateway token | A new token is fetched automatically 60 s before expiry. |
| Memory unavailable on first turn | Logged as `no_history`. The agent continues without history. |
| Model or gateway error | The Runtime returns an error to the caller. Logs and spans in CloudWatch show where it failed. |

## Cost (this lab, approximate)

Each demo turn uses about 2.5–3.5k input and 0.4–0.8k output tokens on Haiku 5.5, so well under 1 cent per turn. The Lambda, Gateway, Memory and Runtime charges for a few dozen test invocations are cents. All resources are removed by `scripts/99_cleanup.py`.

## What would change for production

- Move to Bedrock Claude, inside the account boundary, once access is granted. Add a guardrail.
- Long-term Memory strategies (summaries, user preferences). Per-customer actor IDs taken from the authenticated caller.
- Inbound JWT auth on the Runtime itself, so only the support console can invoke it.
- Real CRM, orders and notification back-ends behind the same Gateway tool contracts.
- Alarms on error rate and p95 latency, and a dashboard on the `invocation` log metrics.
