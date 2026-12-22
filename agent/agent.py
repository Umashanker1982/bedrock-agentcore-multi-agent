"""OpsAssist - multi-agent customer-support assistant on Amazon Bedrock AgentCore Runtime.

Agents
  * Orchestrator  - talks to the user, plans, and calls enterprise tools through
                    AgentCore Gateway (MCP): get_customer_record, query_orders,
                    send_notification.
  * Summarizer    - a second agent, exposed to the Orchestrator as a tool, that turns
                    the gathered facts into a structured case note for a human agent.

Memory   AgentCore Memory (short-term): the last turns of a session are loaded before
         each request and the new turn is written back, so follow-up questions work
         across separate invocations.
Model    Claude Haiku 5.5. Claude on Bedrock was not enabled for this new AWS account,
         so - with the instructor's approval - the model is reached through the course
         SharedLLM Anthropic-compatible gateway. Set MODEL_PROVIDER=bedrock to use
         Bedrock (us.anthropic.claude-haiku-5-5) once access is granted.
Secrets  Read at start-up from AWS Secrets Manager (SECRET_ID); nothing is baked into
         the image or committed.
"""
import json
import logging
import os
import time

import boto3
import requests
from bedrock_agentcore.memory import MemoryClient
from bedrock_agentcore.runtime import BedrockAgentCoreApp
from strands import Agent, tool
from strands.tools.mcp import MCPClient

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("opsassist")

REGION = os.environ.get("AWS_REGION", "us-east-1")
SECRET_ID = os.environ.get("SECRET_ID", "fde-lab13/opsassist")
MODEL_PROVIDER = os.environ.get("MODEL_PROVIDER", "sharedllm")
MODEL_ID = os.environ.get("MODEL_ID", "claude-haiku-5-5")
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-5-5")

app = BedrockAgentCoreApp()
_cfg = None
_token = {"value": None, "exp": 0}


def cfg():
    global _cfg
    if _cfg is None:
        sm = boto3.client("secretsmanager", region_name=REGION)
        _cfg = json.loads(sm.get_secret_value(SecretId=SECRET_ID)["SecretString"])
    return _cfg


def gateway_token():
    """OAuth client-credentials token from Cognito, cached until close to expiry."""
    if _token["value"] and time.time() < _token["exp"] - 60:
        return _token["value"]
    c = cfg()["cognito"]
    r = requests.post(c["token_endpoint"], timeout=15,
                      data={"grant_type": "client_credentials", "client_id": c["client_id"],
                            "client_secret": c["client_secret"], "scope": c["scope"]},
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    r.raise_for_status()
    j = r.json()
    _token.update(value=j["access_token"], exp=time.time() + j.get("expires_in", 3600))
    return _token["value"]


def make_model(max_tokens=1500):
    if MODEL_PROVIDER == "bedrock":
        from strands.models.bedrock import BedrockModel
        return BedrockModel(model_id=BEDROCK_MODEL_ID, region_name=REGION, max_tokens=max_tokens)
    from strands.models.anthropic import AnthropicModel
    c = cfg()
    return AnthropicModel(
        client_args={"api_key": c["sharedllm_api_key"], "base_url": c["sharedllm_base_url"],
                     "default_headers": {"accept-encoding": "identity"}},
        model_id=MODEL_ID, max_tokens=max_tokens)


SUMMARIZER_PROMPT = (
    "You are the Summarizer agent. Turn the facts you are given into a case note for a "
    "human support agent. Use exactly these headings: Customer, Issue, Facts found, "
    "Action taken, Recommended next step. Use only the facts given; never invent order "
    "numbers, dates or amounts. Keep it under 120 words.")


@tool
def summarize_case(facts: str) -> str:
    """Ask the Summarizer agent to write a structured case note from the facts gathered so far.

    Args:
        facts: Everything relevant found so far (customer, orders, actions taken).
    """
    summarizer = Agent(name="summarizer", model=make_model(800),
                       system_prompt=SUMMARIZER_PROMPT, callback_handler=None)
    return str(summarizer(facts))


ORCHESTRATOR_PROMPT = (
    "You are OpsAssist, the Orchestrator agent for a retail support team. Use the tools to "
    "look up facts; never guess customer or order data. Steps: 1) look up the customer "
    "record, 2) query their orders, 3) answer the question in plain language. "
    "Only call send_notification when the user explicitly asks you to notify the customer. "
    "When the user asks for a case note or summary, call summarize_case with the facts. "
    "Use the conversation history provided to resolve follow-ups like 'him' or 'that order'.")


def load_history(mem, memory_id, actor, session):
    try:
        turns = mem.get_last_k_turns(memory_id=memory_id, actor_id=actor, session_id=session, k=5)
    except Exception as e:  # first turn of a session
        log.info(json.dumps({"memory": "no_history", "detail": str(e)[:120]}))
        return ""
    lines = []
    for turn in turns:
        for m in turn:
            lines.append(f"{m['role'].lower()}: {m['content']['text']}")
    return "\n".join(lines)


@app.entrypoint
def invoke(payload, context=None):
    t0 = time.time()
    prompt = payload.get("prompt", "").strip()
    actor = payload.get("actor_id", "support-agent-1")
    session = getattr(context, "session_id", None) or payload.get("session_id", "local-session")
    c = cfg()
    mem = MemoryClient(region_name=REGION)
    history = load_history(mem, c["memory_id"], actor, session)

    mcp = MCPClient(url=c["gateway_url"], headers={"Authorization": f"Bearer {gateway_token()}"})
    with mcp:
        gw_tools = mcp.list_tools_sync()
        orchestrator = Agent(name="orchestrator", model=make_model(),
                             system_prompt=ORCHESTRATOR_PROMPT,
                             tools=list(gw_tools) + [summarize_case], callback_handler=None)
        full_prompt = (f"Conversation so far:\n{history}\n\nNew request: {prompt}"
                       if history else prompt)
        result = orchestrator(full_prompt)
    answer = str(result).strip()

    mem.create_event(memory_id=c["memory_id"], actor_id=actor, session_id=session,
                     messages=[(prompt, "USER"), (answer, "ASSISTANT")])

    tools_used = []
    try:
        tools_used = sorted(result.metrics.tool_metrics.keys())
    except Exception:
        pass
    usage = {}
    try:
        u = result.metrics.accumulated_usage
        usage = {"input_tokens": u.get("inputTokens"), "output_tokens": u.get("outputTokens")}
    except Exception:
        pass
    record = {"event": "invocation", "session_id": session, "actor_id": actor,
              "model": MODEL_ID if MODEL_PROVIDER != "bedrock" else BEDROCK_MODEL_ID,
              "provider": MODEL_PROVIDER, "tools_used": tools_used, "history_loaded": bool(history),
              "latency_ms": int((time.time() - t0) * 1000), **usage}
    log.info(json.dumps(record))
    return {"answer": answer, "tools_used": tools_used, "session_id": session,
            "latency_ms": record["latency_ms"]}


if __name__ == "__main__":
    app.run()
