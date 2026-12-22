"""Create the Lambda that backs the three Gateway tools."""
import io
import json
import time
import zipfile

import boto3
from common import PREFIX, REGION, ROOT, load_env, save, state

load_env()
iam = boto3.client("iam")
lam = boto3.client("lambda", region_name=REGION)
name = f"{PREFIX}-support-tools"
role_name = f"{PREFIX}-tools-lambda-role"

try:
    role_arn = iam.get_role(RoleName=role_name)["Role"]["Arn"]
except iam.exceptions.NoSuchEntityException:
    role_arn = iam.create_role(RoleName=role_name, AssumeRolePolicyDocument=json.dumps({
        "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                                "Principal": {"Service": "lambda.amazonaws.com"}}]}))["Role"]["Arn"]
    iam.attach_role_policy(RoleName=role_name,
                           PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")
    time.sleep(12)  # IAM propagation

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.write(ROOT / "tools" / "lambda_function.py", "lambda_function.py")
code = buf.getvalue()
try:
    fn = lam.create_function(FunctionName=name, Runtime="python3.12", Role=role_arn,
                             Handler="lambda_function.lambda_handler", Code={"ZipFile": code},
                             Timeout=15, MemorySize=128, Description="OpsAssist gateway tools (test data)")
except lam.exceptions.ResourceConflictException:
    fn = lam.update_function_code(FunctionName=name, ZipFile=code)
lam.get_waiter("function_active_v2").wait(FunctionName=name)
arn = lam.get_function(FunctionName=name)["Configuration"]["FunctionArn"]

out = lam.invoke(FunctionName=name, Payload=json.dumps({"_tool": "get_customer_record", "customer_id": "C-1001"}))
print("test invoke:", out["Payload"].read().decode()[:200])
save(lambda_arn=arn, lambda_name=name, lambda_role=role_name)
print("lambda:", arn)
