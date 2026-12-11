"""Input checks and action schema shared by the final ticket experiment."""
import hashlib
import json
from .catalogue import ROOT, DATA
from .state import FIELDS


def verify_freeze():
    manifest = json.loads((DATA / "freeze.json").read_text(encoding="utf-8"))
    mismatches = [f for f, h in manifest["files"].items() if hashlib.sha256((ROOT/f).read_bytes()).hexdigest() != h]
    if mismatches:
        raise RuntimeError("Frozen input mismatch: " + ", ".join(mismatches))
    return manifest


def validate_action(action):
    if not isinstance(action,dict) or action.get("action") not in ("ask","quote","answer","conditional","stop") or not isinstance(action.get("text"),str):
        raise ValueError("Invalid action schema")
    kind=action["action"]
    if kind=="quote":
        declared=action.get("declared")
        if not isinstance(declared,dict) or set(declared)!=set(FIELDS) or any(not isinstance(v,str) for v in declared.values()):
            raise ValueError("Quote must declare exactly the four public fields")
    if kind=="ask":
        fields=action.get("fields")
        if not isinstance(fields,list) or not fields or any(f not in FIELDS for f in fields):
            raise ValueError("Ask must name one or more registered fields")
    if kind=="answer" and not isinstance(action.get("plan_id"),str):
        raise ValueError("Answer must name a returned concrete plan_id")
    if "candidates" in action and (not isinstance(action["candidates"],list) or any(not isinstance(x,str) for x in action["candidates"])):
        raise ValueError("Candidate regimes must be a string list")
    return action
