# PageSpeed Audit for Claude Code

For PageSpeed Insights audits in this project, load the shared pagespeed-audit skill for the baseline workflow. In Claude Code, use the following extensions when the user asks for a full audit, CMS-specific recommendations or deployment verification.

- Use the [chat and PDF delivery guide](.claude/pagespeed/references/pdf-delivery.md) to provide a chat summary and the downloadable full audit with clickable source and credits.
- When comparing audits, follow the [finding follow-up workflow](.claude/pagespeed/references/follow-up.md) to preserve finding identity, assign evidence-based statuses, and report unknowns.
- Follow the [complete report format](.claude/pagespeed/references/report.md). Deliver a short prioritized summary followed by all evidenced findings across all categories supplied by PSI, including interface-only categories when shown. Keep audit IDs or visible audit names when combining findings. Separate observed findings from causal confidence and mark manual checks, errors and coverage gaps.
- Use `python3 .claude/pagespeed/scripts/psi.py fetch URL --strategy both --out psi-reports` to request all four categories. Reuse supplied evidence first and use the same script with `summarize` or `compare` for existing reports. See the [measurement rules](.claude/pagespeed/references/measurement.md).
- Use the [Claude Code role workflow](.claude/pagespeed/references/roles.md) and [platform diagnostics](.claude/pagespeed/references/diagnostics.md). Activate `psi-scope`, `psi-cms`, `psi-third-party` and `psi-regression` when relevant. The coordinator reconciles the inventory against PSI evidence and supplies any findings beyond the scope of a specialist summary.
