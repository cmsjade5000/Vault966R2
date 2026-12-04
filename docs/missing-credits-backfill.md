# Backfill missing cast or directors

This optional SQLite maintenance tool fills an empty cast or director category
for explicitly selected titles. It does not change movie identity, edit existing
people or credits, or apply schema migrations. It puts identity conflicts and
titles already in a review queue on hold.

1. Run `python scripts/backfill_missing_credits.py prepare --help`. Supply an
   existing database, explicit Vault IDs, and a new plan path. Preparation opens
   the database read-only and uses configured TMDb access to check identities.
2. Review the resulting private plan and retain its printed SHA-256. Plans can
   contain collection details and should not be committed.
3. Run `python scripts/backfill_missing_credits.py apply --help`. Use the reviewed
   plan, its SHA-256, a dedicated backup directory, and a new receipt path.
   This command backs up the database and rolls back by default, even though the
   subcommand is called `apply`.
4. Only add `--commit` after approving the dry run and reviewing the backup and
   affected titles. Use a new receipt path. Stop and review any failure before
   retrying. Keep database backups and receipts private.
