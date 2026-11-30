# Source-files cleanup handoff from Task5b

Task5b self-review established a concrete gap: a source directory path, st_dev,
or filesystem type does not prove that another host cannot access its files.
The legacy shared-storage filename/exists probe has a NotImplemented-to-False
manager fallback and a documented cached-false-absence risk in its migration
variant. Do not persist these outcomes as proof of safe deletion.

The bounded5b consumer keeps directory-bearing cleanup held with an explicit
reason until protected source evidence can justify deletion. Its positive
inactive-domain/original-CI cleanup does not establish full file cleanup.
Consume the final accepted5b report for exact APIs; current source is still
under implementation/review.

Tasks5e/f/g/h must complete the actual producer-to-consumer integration and
positive safe cleanup where required. Bind retained original file resources to
the exact operation, host/generation and retirement/handoff evidence before any
owner/path rewrite. A cleanup must not remove files used by the destination or
other live users. Any storage qualification must state its actual assumption
and evidence source; observation alone is not physical isolation. Do not add a
new global storage detector or an arbitrary trusted boolean.

Task5e supplies the common lifecycle/delete integration;5f/g/h supply their
actual transfer/capture producers and positive end-to-end cases. A permanent
blanket refusal for every nonempty source directory is not completion of the
accepted lifecycle/migration scope. Missing or ambiguous evidence holds files
and must not mark migration or cleanup complete. Full-feature acceptance waits
for these implementations, independently of5b source-scope acceptance.

Cleanup semantics must distinguish deletion of retired source-private files from explicit retention/transfer of shared files still owned by the destination. Safe cleanup does not require deleting destination-owned files. Any retained/transfer outcome must be justified by the actual protected producer and target binding, recorded as a typed result, and must not turn unknown locality into success or complete migration implicitly. This is an extension for later actual producers, not an exception to the current5b directory hold.
