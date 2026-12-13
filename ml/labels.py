import json
from pathlib import Path

LABELS = [
    "postgres",
    "redis",
    "s3_bucket",
    "queue",
    "vm",
    "vpc",
    "iam_role",
    "dns_record",
    "unsupported",
    "ambiguous",
]
L2I = {label: i for i, label in enumerate(LABELS)}
DATA = Path(__file__).parent / "data"
ARTIFACTS = Path(__file__).parent / "artifacts"
REPORTS = Path(__file__).parent / "reports"
MAX_LEN = 64


def load(name: str) -> list[dict]:
    with (DATA / f"{name}.jsonl").open() as f:
        return [json.loads(line) for line in f]
