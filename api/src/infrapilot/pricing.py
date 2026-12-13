"""Static monthly price table. The LLM never produces a cost (CLAUDE.md section 4).

Numbers are rough public AWS on-demand list prices for us-east-1, single-AZ, 730
hours/month, rounded. They ignore data transfer, backups, taxes and regional
differences. They are for "is this 15 or 200 dollars?", not for invoices.
"""

from typing import Any

# postgres: instance + allocated storage, matching the size map in infra/modules/postgres.
#   small  db.t3.micro   ~$12.4 + 20 GB  gp2 ~$2.3
#   medium db.t3.medium  ~$49.6 + 50 GB  gp2 ~$5.8
#   large  db.r6g.large  ~$189.8 + 200 GB gp2 ~$23.0
MONTHLY_USD: dict[str, dict[str, float]] = {
    "postgres": {"small": 15.0, "medium": 55.0, "large": 213.0},
}

# Priced by usage (storage and requests), so an empty bucket is $0 at creation.
USAGE_ONLY = {"s3_bucket"}


def monthly_cost_usd(resource_type: str, resource: dict[str, Any]) -> float | None:
    """Estimated monthly USD at creation, or None if this type/size isn't in the table."""
    if resource_type in USAGE_ONLY:
        return 0.0
    return MONTHLY_USD.get(resource_type, {}).get(str(resource.get("size")))
