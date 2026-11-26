import hashlib
import json


def plan_version(plan) -> str:
    payload = [{"day": day.day_number, "activities": day.activities} for day in plan.days]
    blob = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:12]
