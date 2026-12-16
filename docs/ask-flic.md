# Ask Flic preview

Ask Flic is an optional, local search surface for Discover. It is off by default.
For a configured Vault with an identified owner, set `VAULT_ASK_FLIC_ENABLED=true`
in the server environment and restart the app. Only the signed-in owner with the
admin role sees this preview; other accounts keep classic Discover. The
**Classic Discover** link always returns the owner to the existing page.
Remove the setting (or set it to `false`) and restart to turn the preview off.

Flic matches a bounded vocabulary against the local trusted catalog. It does
not call an AI or metadata provider. It does not treat missing data as proof of
a hard limit. Where it can separate an unsupported ending preference, it can
offer a new search without that preference; it never retries automatically.
Optional artwork uses only the existing local poster cache.

The browser sends searches in a POST body. The app does not save searches;
it keeps short-lived result cards in process memory, scoped to the signed-in
session, so the results can be restored after viewing a detail page.
