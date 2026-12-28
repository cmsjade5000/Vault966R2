# Movie input validation

New create, edit, and manual-add requests validate metadata before persistence.
Lengths for title (300), certificate (30), artwork URLs (500), and provider
provenance (128) follow the model's existing column limits. Text and list bounds
are intentionally generous for movie summaries and provider metadata; runtime
accepts 0 (unknown) through one week, years 1888–2100, and scores their natural
ranges. TMDb identifiers must be positive integers; IMDb identifiers are
normalized to lowercase `tt` followed by 5–12 ASCII digits. An empty IMDb
field on edit still clears the value. Existing validation messages for numeric
ranges on the edit endpoint remain supported.

These limits are write-boundary rules, not a new database schema. Historical
library values remain readable and the legacy importer and metadata normalization
retain their existing permissive parsing. An unrelated edit does not require
repairing every historical field. Provider-enriched manual adds and confirmed
match repairs are checked before persistence; rejected metadata needs review
rather than silent guesswork. No automated catalog repair is part of this policy.
