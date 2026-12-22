"""AgentCore Memory, the runtime secret, and CloudWatch Transaction Search (for traces)."""
import json
import os

import boto3
from bedrock_agentcore.memory import MemoryClient
from common import PREFIX, REGION, load_env, save, state

load_env()
s = state()

# 1) AgentCore Memory - short-term (raw conversation events), 7-day expiry
if "memory_id" not in s:
    mem = MemoryClient(region_name=REGION).create_memory_and_wait(
        name="fde_lab13_opsassist_memory", strategies=[], event_expiry_days=7,
        description="OpsAssist short-term conversation memory (course lab)")
    s = save(memory_id=mem["id"])
print("memory:", s["memory_id"])

# 2) Runtime secret: model key + gateway OAuth client. Lives only in Secrets Manager.
secret = {"sharedllm_api_key": os.environ["ANTHROPIC_API_KEY"],
          "sharedllm_base_url": os.environ.get("ANTHROPIC_BASE_URL", "https://api.sharedllm.com/anthropic"),
          "cognito": s["cognito"], "gateway_url": s["gateway_url"], "memory_id": s["memory_id"]}
sm = boto3.client("secretsmanager", region_name=REGION)
name = f"{PREFIX}/opsassist"
try:
    arn = sm.create_secret(Name=name, SecretString=json.dumps(secret),
                           Description="OpsAssist runtime config (course lab)")["ARN"]
except sm.exceptions.ResourceExistsException:
    arn = sm.put_secret_value(SecretId=name, SecretString=json.dumps(secret))["ARN"]
save(secret_id=name, secret_arn=arn)
print("secret:", name)

# 3) CloudWatch Transaction Search so AgentCore/OTel spans become searchable traces
logs = boto3.client("logs", region_name=REGION)
acct = boto3.client("sts").get_caller_identity()["Account"]
logs.put_resource_policy(policyName="TransactionSearchXRayAccess", policyDocument=json.dumps({
    "Version": "2012-10-17", "Statement": [{"Sid": "TransactionSearchXRayAccess", "Effect": "Allow",
        "Principal": {"Service": "xray.amazonaws.com"}, "Action": "logs:PutLogEvents",
        "Resource": [f"arn:aws:logs:{REGION}:{acct}:log-group:aws/spans:*",
                     f"arn:aws:logs:{REGION}:{acct}:log-group:/aws/application-signals/data:*"],
        "Condition": {"ArnLike": {"aws:SourceArn": f"arn:aws:xray:{REGION}:{acct}:*"},
                      "StringEquals": {"aws:SourceAccount": acct}}}]}))
xray = boto3.client("xray", region_name=REGION)
try:
    xray.update_trace_segment_destination(Destination="CloudWatchLogs")
except Exception as e:
    print("trace destination:", str(e)[:150])
print("trace destination:", xray.get_trace_segment_destination().get("Destination"))
