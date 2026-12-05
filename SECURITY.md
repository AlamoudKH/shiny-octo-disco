# Security policy

PanelAudit is an early-stage local data-auditing tool. Security fixes target the latest revision of the default branch; no long-term support branches or response-time commitments are currently offered.

## Reporting a vulnerability

If GitHub displays a **Report a vulnerability** button in this repository's Security tab, use that private reporting channel. Private vulnerability reporting may depend on repository settings.

If that channel is unavailable, open an issue containing only a general description and ask the maintainer to arrange a private channel. Do not include exploitable details, private datasets, access tokens, passwords, or sensitive records in a public issue. This project does not publish a dedicated security contact address.

Provide the affected revision, Python version, a minimal synthetic reproducer, the expected impact, and any proposed mitigation through the private channel when available. Please allow reasonable time for investigation before public disclosure.

## Handling data safely

Audits run locally; the package does not upload data. Reports omit raw entity identifiers and cell values, but aggregate counts, periods, and row positions may still be sensitive. Review outputs before sharing them.

Read files only from sources you trust and run the tool with ordinary user permissions. Keep private data and generated reports outside this public repository. Report output files are ordinary local files subject to your operating system's permissions.
