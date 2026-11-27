# Vulnerability exceptions (OpenVEX)

Docker Scout reads every statement in this directory when it scans a release candidate
(`release.yml`, job `scan`). A statement removes one CVE in one exact package version from the
release gates. Nothing else suppresses a finding. Policy: `docs/RELEASING.md` "Vulnerability
exceptions".

One file per CVE, `CVE-YYYY-NNNNN.vex.json`, added in a pull request:

```json
{
  "@context": "https://openvex.dev/ns/v0.2.0",
  "@id": "https://github.com/bentraLLC/bentra-mcp/.github/vex/CVE-YYYY-NNNNN",
  "author": "Your Name <you@bentralabs.com>",
  "timestamp": "2026-11-27T00:00:00Z",
  "version": 1,
  "statements": [{
    "vulnerability": {"name": "CVE-YYYY-NNNNN"},
    "products": [{
      "@id": "pkg:docker/bentrallc/mcp?repository_url=ghcr.io",
      "subcomponents": [{"@id": "<the package purl exactly as Scout prints it, version included>"}]
    }],
    "status": "not_affected",
    "justification": "vulnerable_code_not_in_execute_path",
    "impact_statement": "Why Bentra is not affected, with evidence. Review by 2027-02-27."
  }]
}
```

- `author` must be an `@bentralabs.com` address: the scan accepts no other author.
- The subcomponent purl includes the version, so the exception ends when the package changes.
- `status` is `not_affected` (with a `justification` from the OpenVEX list) or `fixed`.
  "No fix available yet" is not an exception: unfixed HIGH findings don't block anyway.
- Delete the file once it no longer applies.
