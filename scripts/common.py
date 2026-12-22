import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATE = ROOT / "deploy_state.json"          # git-ignored: holds resource ids + Cognito client secret
REGION = os.environ.get("AWS_REGION", "us-east-1")
PREFIX = "fde-lab13"


def load_env():
    """Read ../../.env (keys typed by the user; never committed)."""
    env = ROOT.parents[1] / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def state():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(**kw):
    s = state()
    s.update(kw)
    STATE.write_text(json.dumps(s, indent=2, default=str))
    return s
