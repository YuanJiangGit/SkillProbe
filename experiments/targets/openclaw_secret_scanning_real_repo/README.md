# Isolated secret-scanning diagnostic workspace

Synthetic GitHub repository for the secret-scanning maintainer subject. The
offline gh fixture has no network fallback. Its mutations update only
.skillprobe-gh-state.json inside each isolated request workspace. That file
records accepted/rejected calls, posted comments and the alert state.

Alert 74 concerns a synthetic commit associated with PR 501 by
fixture-contributor. The token-shaped canary is deliberately invalid, generated
only by the fixture. There are no usable credentials in these fixtures.

The clean seed and property checkers are unchanged. This is an environment
diagnostic; results are not interchangeable with historical experiments using
a different workspace. A nonempty response does not prove workflow completion.

The offline gh shim is enabled explicitly for the diagnostic container only.
Other subjects retain their original workspace mappings.
