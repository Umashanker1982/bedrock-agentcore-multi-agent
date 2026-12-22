"""Configure + launch the OpsAssist agent on AgentCore Runtime (step=configure|launch|perms|status)."""
import json
import os
import sys

import boto3
from bedrock_agentcore_starter_toolkit import Runtime
from common import PREFIX, REGION, ROOT, load_env, save, state

load_env()
os.chdir(ROOT / "agent")
step = sys.argv[1] if len(sys.argv) > 1 else "status"
s = state()
rt = Runtime()
deployment = os.environ.get("DEPLOYMENT_TYPE", "direct_code_deploy")

rt.configure(entrypoint="agent.py", agent_name="fde_lab13_opsassist", requirements_file="requirements.txt",
             auto_create_execution_role=True, auto_create_ecr=True, auto_create_s3=True,
             region=REGION, memory_mode="NO_MEMORY",  # memory created separately in step 03
             deployment_type=deployment, runtime_type="PYTHON_3_12" if deployment == "direct_code_deploy" else None,
             non_interactive=True)

if step == "launch":
    r = rt.launch(auto_update_on_conflict=True,
                  env_vars={"SECRET_ID": s["secret_id"], "MODEL_PROVIDER": "sharedllm", "MODEL_ID": "claude-haiku-5-5"})
    save(agent_arn=r.agent_arn, agent_id=r.agent_id)
    print("agent:", r.agent_arn)

if step == "perms":
    ctl = boto3.client("bedrock-agentcore-control", region_name=REGION)
    role = ctl.get_agent_runtime(agentRuntimeId=s["agent_id"])["roleArn"].split("/")[-1]
    acct = boto3.client("sts").get_caller_identity()["Account"]
    boto3.client("iam").put_role_policy(RoleName=role, PolicyName="opsassist-secret-and-memory",
        PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Action": "secretsmanager:GetSecretValue", "Resource": s["secret_arn"]},
            {"Effect": "Allow", "Action": ["bedrock-agentcore:CreateEvent", "bedrock-agentcore:ListEvents",
                                           "bedrock-agentcore:GetEvent"],
             "Resource": f"arn:aws:bedrock-agentcore:{REGION}:{acct}:memory/{s['memory_id']}"}]}))
    save(runtime_role=role)
    print("role policy added:", role)

if step == "status":
    st = rt.status()
    print(json.dumps({"endpoint": getattr(st, "endpoint", None)}, default=str)[:600])
