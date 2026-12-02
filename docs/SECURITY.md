# Security policy

## Reporting a vulnerability

Report it privately through GitHub: open the repository's **Security** tab and
choose **Report a vulnerability**, or write to saif@radarhound.com. Please do
not open a public issue for it.

You can expect a first reply within 7 days. Radarhound is maintained by one
person, so a fix may take longer than that; you will be told what is planned.

## What counts

Radarhound runs coding-agent CLIs against your source code, so these are
treated as vulnerabilities:

- An engine that can write to the working tree, or run a shell command, after
  passing its canary.
- Content in a reviewed repository (code, comments, documents) that makes
  Radarhound run a command, write outside `.radarhound/`, or send data
  anywhere other than the configured engine.
- A slash command or config value that lets typed arguments run as shell code.

A finding that is wrong, or a defect the reviewer missed, is a normal issue,
not a security report.

## Supported versions

Only the latest release gets security fixes.
