#!/usr/bin/env python3
"""One-shot Jenkins ECS Fargate smoke deployment using the EC2 instance role.

Runs on the already-provisioned EC2 host via SSH. Requires only Python 3 and AWS CLI.
The task is stopped in a finally block, including when health validation fails.
"""

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

if len(sys.argv) != 7:
    sys.exit("Usage: python3 aws_ecs_deploy.py IMAGE_URI REGION CLUSTER FAMILY SUBNET SECURITY_GROUP")

image_uri, region, cluster, family, subnet, security_group = sys.argv[1:]
if not re.fullmatch(r"[0-9]{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/[\w./-]+:[\w.-]+", image_uri):
    sys.exit("Invalid ECR image URI")


def aws(*args):
    command = ["aws", "ecs", *args, "--region", region, "--output", "json",
               "--cli-connect-timeout", "10", "--cli-read-timeout", "30"]
    completed = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90
    )
    if completed.returncode != 0:
        raise RuntimeError("AWS ECS command failed: " + completed.stderr.strip())
    return json.loads(completed.stdout)


def on_signal(signum, _frame):
    raise RuntimeError("Deployment interrupted by signal " + str(signum))


signal.signal(signal.SIGTERM, on_signal)
signal.signal(signal.SIGINT, on_signal)

# Clone the existing working Fargate configuration, replacing only the image and
# explicitly enabling an ECS-reported container health check.
old = aws("describe-task-definition", "--task-definition", family)["taskDefinition"]
allowed = (
    "family", "taskRoleArn", "executionRoleArn", "networkMode", "containerDefinitions",
    "volumes", "placementConstraints", "requiresCompatibilities", "cpu", "memory",
    "runtimePlatform", "ephemeralStorage", "pidMode", "ipcMode", "proxyConfiguration",
)
new_definition = {key: old[key] for key in allowed if key in old}
containers = new_definition["containerDefinitions"]
matching = [container for container in containers if container.get("name") == "ai-job-hunter-app"]
if len(matching) != 1:
    sys.exit("Expected exactly one ai-job-hunter-app container")

matching[0]["image"] = image_uri
matching[0]["healthCheck"] = {
    "command": [
        "CMD", "python", "-c",
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)",
    ],
    "interval": 15,
    "timeout": 5,
    "retries": 3,
    "startPeriod": 60,
}

with tempfile.NamedTemporaryFile(mode="w", suffix=".json", prefix="ecs-task-", delete=False) as output:
    json.dump(new_definition, output)
    definition_path = output.name

try:
    registered = aws("register-task-definition", "--cli-input-json", "file://" + definition_path)
finally:
    os.unlink(definition_path)

revision_arn = registered["taskDefinition"]["taskDefinitionArn"]
print("Registered task definition:", revision_arn, flush=True)

network = {
    "awsvpcConfiguration": {
        "subnets": [subnet],
        "securityGroups": [security_group],
        "assignPublicIp": "ENABLED",
    }
}

task_arn = None
try:
    launched = aws(
        "run-task", "--cluster", cluster, "--task-definition", revision_arn,
        "--launch-type", "FARGATE", "--count", "1",
        "--network-configuration", json.dumps(network),
    )
    tasks = launched.get("tasks", [])
    if tasks:
        task_arn = tasks[0]["taskArn"]
        print("Started Fargate task:", task_arn, flush=True)
    if launched.get("failures"):
        raise RuntimeError("Fargate launch failures: " + json.dumps(launched["failures"]))
    if task_arn is None:
        raise RuntimeError("ECS did not return a task ARN")

    deadline = time.monotonic() + 480
    while time.monotonic() < deadline:
        described = aws("describe-tasks", "--cluster", cluster, "--tasks", task_arn)
        if described.get("failures") or not described.get("tasks"):
            raise RuntimeError("Cannot describe Fargate task: " + json.dumps(described.get("failures")))
        task = described["tasks"][0]
        status = task.get("lastStatus", "UNKNOWN")
        health = task.get("healthStatus", "UNKNOWN")
        print("ECS status:", status, "| Container health:", health, flush=True)
        if status == "STOPPED":
            raise RuntimeError("Task stopped unexpectedly: " + task.get("stoppedReason", "unknown reason"))
        if health == "UNHEALTHY":
            raise RuntimeError("Container reported UNHEALTHY")
        if status == "RUNNING" and health == "HEALTHY":
            print("SMOKE TEST PASSED: application HTTP health check is HEALTHY", flush=True)
            break
        time.sleep(15)
    else:
        raise TimeoutError("Fargate health check did not become HEALTHY within 8 minutes")
finally:
    if task_arn:
        print("Cleaning up task:", task_arn, flush=True)
        cleanup_error = None
        try:
            state = aws("describe-tasks", "--cluster", cluster, "--tasks", task_arn)
            current = state["tasks"][0].get("lastStatus") if state.get("tasks") else None
            if current != "STOPPED":
                aws("stop-task", "--cluster", cluster, "--task", task_arn,
                    "--reason", "Jenkins temporary deployment smoke test finished")
            for _ in range(12):
                latest = aws("describe-tasks", "--cluster", cluster, "--tasks", task_arn)
                if latest.get("tasks") and latest["tasks"][0].get("lastStatus") == "STOPPED":
                    print("CLEANUP VERIFIED: Fargate task is STOPPED", flush=True)
                    break
                time.sleep(10)
            else:
                raise TimeoutError("Task stop not confirmed within 2 minutes")
        except Exception as error:
            cleanup_error = error
        if cleanup_error is not None:
            print("CLEANUP FAILED; stop the task manually in ECS:", task_arn, file=sys.stderr, flush=True)
            raise cleanup_error
