# Library and Ask Flic matching

The Library Audience control uses the same recorded evidence as an Ask Flic
request for a family-friendly movie: the Family genre and a saved G or PG
certificate. The Family genre remains an independent catalog filter. The
existing Library query parameter `moods=Family` is retained for saved links.
Unknown certificates are not assumed safe.

Light requires the saved Light mood. Cozy is separate. Explicit Spooky requires
a saved Scary mood; the Horror genre alone does not qualify. Flic keeps its
broader, separate interpretations of eerie and creepy. Runtime, genre, and gore
conditions still apply independently. Neither Spooky nor Family-friendly
promises an absence of jump scares.

Library and Flic share eligibility rules, not ranking or overall visibility:
Flic retains its existing source-evidence checks and result limit. No tag
backfill, private catalog exceptions, or changes to public movie API filters
are included.
