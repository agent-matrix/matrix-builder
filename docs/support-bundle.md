# Offline support bundles

The support_bundle service has no HTTP endpoint, run initiation or publication
port. Supply the reviewed LM-024 export and independent solution and design
review to build. Install Designer from the pinned checkout and put the
Definitions tools directory on the trusted Python path. The service calls
both validators, rebuilds the source exactly and uses the existing
GitPilotRunRequest model in ask mode.

Keep the Artifact bytes and reference together in a protected review store.
The normalized manifest digest covers the approved task set. The separate ZIP
digest covers the manifest, original design, review timestamp and detached
signature reference. The reference is retained for audit. This implementation
does not authenticate signatures or issue approvals. A trusted operator must
confirm the exact reference separately before running check_handoff.

The two injected local ports receive the immutable Artifact. Each must return
its own check name (import or validation), passed=true, reference, design_id,
solution_revision, tasks and allowed_files. Missing or divergent results block
review. The report never initiates a run. Revert to the previously reviewed
reference to roll back. The normal bundle store and readers are unchanged.

Run make test for the repository suite. The paired job pins LM-023 and LM-024
and runs tests/test_lm_bundle_handoff.py with both checkouts. It uses local
doubles for the downstream consumers. The real importer check belongs to LM-041.
