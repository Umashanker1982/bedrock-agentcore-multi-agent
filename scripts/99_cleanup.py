"""Delete every AWS resource this lab created (runtime, gateway+Cognito, memory, Lambda, secret, roles)."""
import json

import boto3
from bedrock_agentcore.memory import MemoryClient
from bedrock_agentcore_starter_toolkit.operations.gateway.client import GatewayClient
from common import REGION, load_env, state

load_env()
s = state()
ctl = boto3.client("bedrock-agentcore-control", region_name=REGION)


def attempt(label, fn):
    try:
        fn()
        print("deleted:", label)
    except Exception as e:
        print("skip:", label, "-", str(e)[:120])


if "agent_id" in s:
    attempt("runtime", lambda: ctl.delete_agent_runtime(agentRuntimeId=s["agent_id"]))
if "gateway_id" in s:
    attempt("gateway + cognito", lambda: GatewayClient(region_name=REGION).cleanup_gateway(s["gateway_id"], s.get("cognito")))
if "memory_id" in s:
    attempt("memory", lambda: MemoryClient(region_name=REGION).delete_memory(s["memory_id"]))
if "lambda_name" in s:
    attempt("lambda", lambda: boto3.client("lambda", region_name=REGION).delete_function(FunctionName=s["lambda_name"]))
if "secret_id" in s:
    attempt("secret", lambda: boto3.client("secretsmanager", region_name=REGION).delete_secret(
        SecretId=s["secret_id"], ForceDeleteWithoutRecovery=True))
iam = boto3.client("iam")
for role in [s.get("lambda_role"), s.get("runtime_role")]:
    if not role:
        continue
    def drop(role=role):
        for p in iam.list_role_policies(RoleName=role)["PolicyNames"]:
            iam.delete_role_policy(RoleName=role, PolicyName=p)
        for p in iam.list_attached_role_policies(RoleName=role)["AttachedPolicies"]:
            iam.detach_role_policy(RoleName=role, PolicyArn=p["PolicyArn"])
        iam.delete_role(RoleName=role)
    attempt(f"role {role}", drop)
print("Remaining manual step: delete the ECR/S3 build artefacts if any, then the IAM user fde-lab.")
