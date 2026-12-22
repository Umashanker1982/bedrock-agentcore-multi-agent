"""Pull end-to-end observability evidence into evidence/:
runtime logs (structured invocation records), OTel spans (aws/spans via Transaction Search),
tool-Lambda audit logs, and CloudWatch metrics for the runtime and Lambda."""
import json
import time
from datetime import datetime, timedelta, timezone

import boto3
from common import REGION, ROOT, load_env, state

load_env()
s = state()
logs = boto3.client("logs", region_name=REGION)
cw = boto3.client("cloudwatch", region_name=REGION)
ev = ROOT / "evidence"
start = int((time.time() - 3 * 3600) * 1000)


def pull(group, pattern, fname, limit=200):
    try:
        r = logs.filter_log_events(logGroupName=group, startTime=start, filterPattern=pattern, limit=limit)
    except logs.exceptions.ResourceNotFoundException:
        return 0
    rows = [{"ts": datetime.fromtimestamp(e["timestamp"] / 1000, timezone.utc).isoformat(),
             "stream": e["logStreamName"], "message": e["message"].strip()} for e in r["events"]]
    (ev / fname).write_text("\n".join(json.dumps(x) for x in rows) + ("\n" if rows else ""))
    return len(rows)


groups = [g["logGroupName"] for g in logs.describe_log_groups(
    logGroupNamePrefix=f"/aws/bedrock-agentcore/runtimes/{s['agent_id']}")["logGroups"]]
n_rt = sum(pull(g, '"invocation"', "runtime_invocation_logs.jsonl") for g in groups[:1])
n_tool = pull(f"/aws/lambda/{s['lambda_name']}", '?"tool_call" ?"audit"', "tool_lambda_logs.jsonl")
n_span = pull("aws/spans", f'"{s["agent_id"]}"', "otel_spans.jsonl", limit=500)
print("runtime log groups:", groups)
print({"runtime_invocation_records": n_rt, "tool_lambda_records": n_tool, "otel_spans": n_span})

# metrics
end = datetime.now(timezone.utc)
q = [{"Id": "inv", "MetricStat": {"Metric": {"Namespace": "AWS/Lambda", "MetricName": "Invocations",
      "Dimensions": [{"Name": "FunctionName", "Value": s["lambda_name"]}]}, "Period": 300, "Stat": "Sum"}},
     {"Id": "dur", "MetricStat": {"Metric": {"Namespace": "AWS/Lambda", "MetricName": "Duration",
      "Dimensions": [{"Name": "FunctionName", "Value": s["lambda_name"]}]}, "Period": 300, "Stat": "Average"}}]
m = cw.get_metric_data(MetricDataQueries=q, StartTime=end - timedelta(hours=3), EndTime=end)
metrics = {r["Id"]: list(zip([t.isoformat() for t in r["Timestamps"]], r["Values"])) for r in m["MetricDataResults"]}
ac = cw.list_metrics(Namespace="Bedrock-AgentCore")["Metrics"]
metrics["agentcore_metric_names"] = sorted({x["MetricName"] for x in ac})
(ev / "cloudwatch_metrics.json").write_text(json.dumps(metrics, indent=2))
print("metrics:", {k: (len(v) if isinstance(v, list) else v) for k, v in metrics.items()})
