"""Shared navigation for existing Vault Health review queues."""

HEALTH_PATH = "/ui/movies/health"
REVIEW_LANES = (
    ("flags", "Flags", f"{HEALTH_PATH}?view=flags#review-workbench"),
    ("vault", "Vault checks", f"{HEALTH_PATH}?view=vault#review-workbench"),
    ("source", "Source comparisons", f"{HEALTH_PATH}?view=differences#review-workbench"),
    ("gore", "Gore Review", f"{HEALTH_PATH}/gore"),
)
