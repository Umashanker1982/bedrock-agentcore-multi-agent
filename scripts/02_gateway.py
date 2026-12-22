"""Create the AgentCore Gateway (MCP) with Cognito OAuth inbound auth and a Lambda target."""
import json
import logging

import boto3
from bedrock_agentcore_starter_toolkit.operations.gateway.client import GatewayClient
from common import PREFIX, REGION, ROOT, load_env, save, state

logging.basicConfig(level=logging.WARNING)
load_env()
s = state()
gc = GatewayClient(region_name=REGION)

if "gateway_id" not in s:
    cognito = gc.create_oauth_authorizer_with_cognito(f"{PREFIX}-gateway")
    gw = gc.create_mcp_gateway(name=f"{PREFIX}-gateway", authorizer_config=cognito["authorizer_config"],
                               enable_semantic_search=False, enable_observability=True)
    s = save(gateway_id=gw["gatewayId"], gateway_url=gw["gatewayUrl"], gateway_role_arn=gw["roleArn"],
             cognito=cognito["client_info"])
    print("gateway:", gw["gatewayUrl"])

# allow the gateway role to invoke the tools Lambda (identity-based policy; same account)
iam = boto3.client("iam")
iam.put_role_policy(RoleName=s["gateway_role_arn"].split("/")[-1], PolicyName="invoke-support-tools",
                    PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [
                        {"Effect": "Allow", "Action": "lambda:InvokeFunction", "Resource": s["lambda_arn"]}]}))

if "target_id" not in s:
    schema = json.loads((ROOT / "tools" / "tool_schema.json").read_text())
    gw = boto3.client("bedrock-agentcore-control", region_name=REGION).get_gateway(gatewayIdentifier=s["gateway_id"])
    target = gc.create_mcp_gateway_target(gateway=gw, name="support-tools", target_type="lambda",
                                          target_payload={"lambdaArn": s["lambda_arn"],
                                                          "toolSchema": {"inlinePayload": schema}})
    save(target_id=target["targetId"])
    print("target:", target["targetId"])
print("done")
