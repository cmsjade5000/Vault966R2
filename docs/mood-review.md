# Mood Review

Vault Health shows the count of distinct titles pending across Cozy, Untagged
and Family. Cozy and Untagged changes are explicit admin actions with staleness
checks and Undo; reading the queue never changes a tag. Family is read-only:
a saved Family genre or mood without both a Family genre and a G/PG certificate
warrants a look, not a tag deletion or a content-safety conclusion. No
installation-specific exceptions are included. Matching in Library and Ask
Flic, and automatic mood assignment, are unchanged.

The public Alembic revision is `202612180001`, following `202612090002`.
It creates only the mood-review ledger and its index. It does not backfill
data. This migration belongs to the public history; it is not an instruction
to migrate an installation on a different Alembic lineage. Downgrading drops
review history but does not revert movie tags or modifications already made
through review.
