#!/usr/bin/env python3
"""Regenerate the Claude full-audit extension from the Codex one.

  python3 tools/sync_claude_from_codex.py            write the Claude files
  python3 tools/sync_claude_from_codex.py --check    exit 1 if any file is out of date

The Codex extension (.codex/, AGENTS.md) is the source of truth. This tool
produces the Claude counterpart (.claude/pagespeed/, .claude/agents/,
CLAUDE.md) with explicit, minimal adaptations:

  * scripts are copied byte for byte;
  * references are copied, with the few Codex-specific sentences replaced;
  * each subagent .md reuses the instructions of its .toml;
  * CLAUDE.md is AGENTS.md with Codex names and paths swapped.

Every replacement must match exactly once. If Codex text changes so that a
replacement no longer matches, the tool stops with an error naming it, so the
adaptation is reviewed instead of silently dropped. The output must also be
free of any remaining "codex" mention.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODEX = ROOT / ".codex"
CLAUDE = ROOT / ".claude"

SCRIPTS = ("psi.py", "render_report_pdf.py")
VERBATIM_REFS = ("report", "follow-up")

# Claude Code subagent descriptions (used to decide when to delegate).
AGENT_DESCRIPTIONS = {
    "psi-field": "Interpret CrUX field data from supplied PageSpeed Insights evidence: p75 LCP, INP and CLS by device and scope. Use as part of a pagespeed-audit, after the coordinator has collected PSI evidence.",
    "psi-lab": "Diagnose Lighthouse lab results from supplied PageSpeed Insights evidence, tying causes to audits, resources or selectors. Use as part of a pagespeed-audit, after the coordinator has collected PSI evidence.",
    "psi-implementation": "Translate PageSpeed Insights findings into up to three safe, reversible changes for the confirmed stack, with verification and rollback. Use as part of a pagespeed-audit after field and lab findings are reconciled.",
    "psi-review": "Verify a draft PageSpeed report against its PSI evidence and flag unsupported claims, missing caveats, overlapping savings and invalid comparisons. Use as the last step of a pagespeed-audit.",
    "psi-scope": "Plan representative public URLs and device strategies for a site-wide PageSpeed audit from the supplied scope. Use before collecting PSI evidence when the request covers several templates or a whole site.",
    "psi-cms": "Map PageSpeed findings to the confirmed CMS or commerce stack (theme, component, app, plugin, editor or CDN layer). Use when the platform is confirmed, such as Shopify, WordPress, Drupal, Joomla, Wix, Squarespace, Webflow or a headless CMS.",
    "psi-third-party": "Diagnose third-party performance costs (scripts, embeds, tags) from PageSpeed evidence and attribute them to the owning integration. Use when PSI flags external scripts, long main-thread tasks or late embeds.",
    "psi-regression": "Assess performance changes after a deployment by comparing matching pages, devices and Lighthouse settings. Use for before-and-after verification requests.",
}


def sub(text, old, new, where):
    if text.count(old) != 1:
        raise SystemExit(
            f"sync: expected exactly one match in {where}:\n  {old[:90]!r}\n"
            "The Codex source changed; update the adaptation in tools/sync_claude_from_codex.py."
        )
    return text.replace(old, new)


def no_codex(text, where):
    if re.search(r"codex", text, re.I):
        line = next(l for l in text.splitlines() if re.search(r"codex", l, re.I))
        raise SystemExit(f"sync: a Codex mention remains in {where}:\n  {line[:120]!r}\nAdd an adaptation for it.")
    return text


def read(path):
    return path.read_text(encoding="utf-8")


def expected():
    """Return {path: text} for every generated Claude file."""
    out = {}
    refs = CODEX / "pagespeed/references"
    dest = CLAUDE / "pagespeed/references"

    for name in SCRIPTS:
        out[CLAUDE / "pagespeed/scripts" / name] = no_codex(read(CODEX / "pagespeed/scripts" / name), name)

    for name in VERBATIM_REFS:
        out[dest / f"{name}.md"] = no_codex(read(refs / f"{name}.md"), f"{name}.md")

    t = read(refs / "roles.md")
    t = sub(t, "Use installed Codex project agents when supported. Run the roles in sequence yourself when delegation is unavailable.",
            "Use installed Claude Code project agents (`.claude/agents/psi-*.md`) when supported. Subagents cannot spawn other subagents, so the coordinator runs every step. Run the roles in sequence yourself when delegation is unavailable, as in Claude.ai.",
            "roles.md")
    out[dest / "roles.md"] = no_codex(t, "roles.md")

    t = read(refs / "measurement.md")
    t = sub(t, "- Tooling: `scripts/psi.py` implements the rules above.",
            "- Tooling: `.claude/pagespeed/scripts/psi.py` implements the rules above. When this audit is packaged for Claude.ai, the same script is `scripts/psi_full.py`.",
            "measurement.md")
    t = t.rstrip("\n") + "\n- Without a shell or network access (for example a chat-only surface), ask for the PSI link, an exported JSON or screenshots, say which categories and diagnoses they cannot support and record the rest as coverage gaps. Do not guess API URLs.\n"
    out[dest / "measurement.md"] = no_codex(t, "measurement.md")

    t = read(refs / "diagnostics.md")
    t = sub(t, "- WordPress or other CMS: map the issue to the actual theme, builder, image pipeline, plugin, host or CDN.",
            "- WordPress or other CMS: for WordPress and WooCommerce also read the \"WordPress and WooCommerce specifics\" section of the shared skill's `references/diagnostics.md`. Map the issue to the actual theme, builder, image pipeline, plugin, host or CDN.",
            "diagnostics.md")
    out[dest / "diagnostics.md"] = no_codex(t, "diagnostics.md")

    t = read(refs / "pdf-delivery.md")
    t = sub(t, "(for example, “Auditoría elaborada con OpenAI Codex” in a Codex session)",
            "(for example, “Auditoría elaborada con Claude Code” in a Claude Code session, or “Auditoría elaborada con Claude” in Claude.ai)",
            "pdf-delivery.md")
    t = sub(t, "`python3 .codex/pagespeed/scripts/render_report_pdf.py report.json report.pdf`",
            "`python3 .claude/pagespeed/scripts/render_report_pdf.py report.json report.pdf`",
            "pdf-delivery.md")
    out[dest / "pdf-delivery.md"] = no_codex(t, "pdf-delivery.md")

    for role, description in AGENT_DESCRIPTIONS.items():
        toml = read(CODEX / "agents" / f"{role}.toml")
        m = re.search(r'developer_instructions = """\n(.*?)\n"""', toml, re.S)
        if not m:
            raise SystemExit(f"sync: cannot read instructions from .codex/agents/{role}.toml")
        body = no_codex(m.group(1), f"{role}.toml")
        out[CLAUDE / "agents" / f"{role}.md"] = (
            f"---\nname: {role}\ndescription: {description}\ntools: Read, Grep, Glob\n---\n\n{body}\n"
        )
    extra = {p.stem for p in (CODEX / "agents").glob("psi-*.toml")} - set(AGENT_DESCRIPTIONS)
    if extra:
        raise SystemExit(f"sync: new Codex agent(s) without a Claude description: {sorted(extra)}")

    t = read(ROOT / "AGENTS.md")
    t = sub(t, "# PageSpeed Audit for Codex", "# PageSpeed Audit for Claude Code", "AGENTS.md")
    t = sub(t, "In Codex, use", "In Claude Code, use", "AGENTS.md")
    t = sub(t, "[Codex role workflow]", "[Claude Code role workflow]", "AGENTS.md")
    t = t.replace(".codex/pagespeed", ".claude/pagespeed")
    out[ROOT / "CLAUDE.md"] = no_codex(t, "AGENTS.md")
    return out


def stale():
    """Return the generated paths whose content on disk differs."""
    return [p for p, text in expected().items() if not p.is_file() or read(p) != text]


def main(argv):
    check = "--check" in argv
    files = expected()
    changed = []
    for path, text in files.items():
        if path.is_file() and read(path) == text:
            continue
        changed.append(path)
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    names = [str(p.relative_to(ROOT)) for p in changed]
    if check:
        if names:
            print("Claude extension is out of date with Codex:\n  " + "\n  ".join(names)
                  + "\nRun: python3 tools/sync_claude_from_codex.py")
            return 1
        print("Claude extension is in sync with Codex.")
        return 0
    print("updated:\n  " + "\n  ".join(names) if names else "already in sync")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
