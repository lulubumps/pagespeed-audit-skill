import importlib.util
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


psi = _load("claude_psi", ".claude/pagespeed/scripts/psi.py")
builder = _load("build_claude_zip", "tools/build_claude_zip.py")
sync = _load("sync_claude_from_codex", "tools/sync_claude_from_codex.py")

try:
    import reportlab  # noqa: F401
    render = _load("claude_render", ".claude/pagespeed/scripts/render_report_pdf.py")
except ImportError:  # ReportLab is optional; only the PDF tests need it
    render = None

try:
    import pypdf
except ImportError:
    pypdf = None

NEW_ROLES = ("psi-scope", "psi-cms", "psi-third-party", "psi-regression")
ALL_ROLES = ("psi-field", "psi-lab", "psi-implementation", "psi-review") + NEW_ROLES


def load(name):
    return json.loads((ROOT / "tests/fixtures" / name).read_text())


def norm(text):
    return re.sub(r"\s+", " ", text).strip()


class ClaudeFullAudit(unittest.TestCase):
    def test_findings_cover_later_audits_and_report_pending_checks(self):
        data = load("psi-sample-mobile-before.json")
        lighthouse = data["lighthouseResult"]
        issues = [f"contrast-{index}" for index in range(12)]
        lighthouse["audits"].update({k: {"title": k, "scoreDisplayMode": "numeric", "score": 0.95} for k in issues})
        lighthouse["audits"]["manual-check"] = {"scoreDisplayMode": "manual"}
        lighthouse["audits"]["audit-error"] = {"scoreDisplayMode": "error"}
        lighthouse["categories"]["accessibility"] = {
            "score": 0.95, "auditRefs": [{"id": k} for k in issues + ["manual-check", "audit-error"]]
        }
        summary = psi.summarize(data)
        rows = {item["id"]: item for item in summary["findings"]}
        for key in issues:
            self.assertEqual(rows[key]["categories"], ["accessibility"])
            self.assertIn(key, psi.to_markdown(summary))
        self.assertNotIn("manual-check", rows)
        self.assertNotIn("audit-error", rows)
        self.assertEqual({x["status"] for x in summary["pending_checks"]}, {"manual", "error"})
        self.assertEqual(summary["missing_categories"], ["best-practices", "seo"])

    def test_script_requests_all_four_categories(self):
        self.assertEqual(psi.PSI_CATEGORIES, ("performance", "accessibility", "best-practices", "seo"))


    def test_compare_refuses_invalid_pairs(self):
        before = load("psi-sample-mobile-before.json")
        after = load("psi-sample-mobile-after.json")
        after["lighthouseResult"]["configSettings"]["formFactor"] = "desktop"
        res = psi.compare(psi.summarize(before), psi.summarize(after))
        self.assertEqual(res["rows"], [])
        self.assertTrue(any("device differs" in c for c in res["caveats"]))
        blocked = psi.summarize(load("psi-sample-mobile-blocked.json"))
        res = psi.compare(psi.summarize(before), blocked)
        self.assertEqual(res["rows"], [])
        self.assertIn("No comparable lab metrics", psi.compare_markdown(res, psi.summarize(before), blocked))


class ClaudeInSyncWithCodex(unittest.TestCase):
    def test_generated_files_match_the_codex_source(self):
        out_of_date = [str(p.relative_to(ROOT)) for p in sync.stale()]
        self.assertEqual(out_of_date, [], "Run: python3 tools/sync_claude_from_codex.py")

    def test_no_codex_wording_leaks_into_claude_files(self):
        for path in list((ROOT / ".claude/pagespeed").rglob("*")) + list((ROOT / ".claude/agents").glob("*.md")) + [ROOT / "CLAUDE.md"]:
            if path.is_file() and "__pycache__" not in path.parts:
                self.assertIsNone(re.search(r"codex", path.read_text(encoding="utf-8"), re.I), str(path))

    def test_credit_example_names_claude_not_codex(self):
        text = (ROOT / ".claude/pagespeed/references/pdf-delivery.md").read_text()
        self.assertIn("Auditoría elaborada con Claude Code", text)
        self.assertIn("Skill desarrollada por Lulubumps", text)


@unittest.skipIf(render is None, "ReportLab is not installed")
class ClaudePdfDelivery(unittest.TestCase):
    REPORT_URL = "https://pagespeed.web.dev/analysis/https-example-com/abc123"
    REPO = "https://github.com/lulubumps/pagespeed-audit-skill"

    def _report(self, paragraphs=70):
        text = "Hallazgo con evidencia, dispositivo, ID de auditoría y verificación. " * 6
        return {
            "title": "Auditoría PageSpeed de example.com",
            "ai_credit": "Auditoría elaborada con Claude Code",
            "runs": [
                {"page": "https://example.com/", "strategy": "mobile",
                 "captured_at": "2026-11-20 12:00 -03", "report_url": self.REPORT_URL},
                {"page": "https://example.com/", "strategy": "desktop", "captured_at": None, "report_url": None},
            ],
            "sections": [{"heading": "Resultados", "paragraphs": [f"{i}. {text}" for i in range(paragraphs)]}],
        }

    def _build(self, report):
        tmp = tempfile.mkdtemp()
        out = Path(tmp) / "audit.pdf"
        render.build(report, out)
        return out

    def test_pdf_is_valid_and_footer_with_links_is_on_every_page(self):
        out = self._build(self._report())
        data = out.read_bytes()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertIn(self.REPO.encode(), data)
        self.assertIn(self.REPORT_URL.encode(), data)
        if pypdf is None:
            self.skipTest("pypdf is not installed; checked raw bytes only")
        reader = pypdf.PdfReader(str(out))
        self.assertGreaterEqual(len(reader.pages), 2)
        for number, page in enumerate(reader.pages, 1):
            text = page.extract_text()
            self.assertIn("Skill desarrollada por Lulubumps", text, f"page {number}")
            self.assertIn("Auditoría elaborada con Claude Code", text, f"page {number}")
            uris = {a.get_object()["/A"]["/URI"] for a in page.get("/Annots", [])}
            self.assertIn(self.REPO, uris, f"page {number}")
            self.assertIn(self.REPORT_URL, uris, f"page {number}")

    def test_missing_timestamp_and_link_are_labeled_not_invented(self):
        out = self._build(self._report(paragraphs=2))
        if pypdf is None:
            self.skipTest("pypdf is not installed")
        text = pypdf.PdfReader(str(out)).pages[0].extract_text()
        self.assertIn("fecha y hora no disponibles", text)
        self.assertIn("enlace no disponible", text)

    def test_only_verified_report_urls_are_accepted(self):
        self.assertIsNone(render.report_url(None))
        self.assertEqual(render.report_url(self.REPORT_URL), self.REPORT_URL)
        for bad in ("https://evil.example/analysis/x", "http://pagespeed.web.dev/analysis/x",
                    "https://pagespeed.web.dev/other/x"):
            with self.assertRaises(ValueError, msg=bad):
                render.report_url(bad)

    def test_ai_credit_is_required(self):
        report = self._report(paragraphs=1)
        report["ai_credit"] = "  "
        with self.assertRaises(ValueError):
            self._build(report)


class ClaudeAgents(unittest.TestCase):
    def test_all_eight_agents_are_read_only_claude_subagents(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                md = (ROOT / ".claude/agents" / f"{role}.md").read_text()
                self.assertIn(f"name: {role}\n", md)
                self.assertIn("tools: Read, Grep, Glob", md)
                self.assertNotIn("Bash", md.split("---")[1])
                self.assertIn("description: ", md)

    def test_new_agents_match_codex_instructions(self):
        for role in NEW_ROLES:
            with self.subTest(role=role):
                md = (ROOT / ".claude/agents" / f"{role}.md").read_text()
                toml = (ROOT / ".codex/agents" / f"{role}.toml").read_text()
                body = norm(md.split("---\n", 2)[2])
                m = re.search(r'developer_instructions = """\n(.*?)\n"""', toml, re.S)
                self.assertIsNotNone(m)
                self.assertEqual(norm(m.group(1)), body)


class ClaudeMemoryFile(unittest.TestCase):
    def test_claude_md_links_resolve(self):
        text = (ROOT / "CLAUDE.md").read_text()
        links = re.findall(r"\]\((\.claude/[^)]+)\)", text)
        self.assertGreaterEqual(len(links), 5)
        for link in links:
            self.assertTrue((ROOT / link).is_file(), link)
        for role in NEW_ROLES:
            self.assertIn(role, text)


class FullZip(unittest.TestCase):
    def _names_and_text(self, full):
        with tempfile.TemporaryDirectory() as tmp:
            out = builder.build(full, Path(tmp) / "x.zip")
            with zipfile.ZipFile(out) as z:
                return set(z.namelist()), {n: z.read(n).decode("utf-8", "ignore") for n in z.namelist()}

    def test_default_zip_is_unchanged_baseline(self):
        names, _ = self._names_and_text(False)
        self.assertEqual(names, {
            "pagespeed-audit/SKILL.md", "pagespeed-audit/scripts/psi.py",
            *{f"pagespeed-audit/references/{n}.md" for n in ("diagnostics", "measurement", "report", "roles", "thresholds")},
        })

    def test_full_zip_bundles_extension_with_package_paths(self):
        names, text = self._names_and_text(True)
        for n in ("report", "measurement", "roles", "diagnostics"):
            self.assertIn(f"pagespeed-audit/references/full-audit/{n}.md", names)
        self.assertIn("pagespeed-audit/scripts/psi_full.py", names)
        self.assertIn("Full audit mode", text["pagespeed-audit/SKILL.md"])
        added = [p for p in text if "/full-audit/" in p or p.endswith(("psi_full.py", "render_report_pdf.py"))]
        self.assertEqual(len(added), 8)  # 6 references + psi_full.py + render_report_pdf.py
        for name in ("follow-up", "pdf-delivery"):
            self.assertIn(f"pagespeed-audit/references/full-audit/{name}.md", names)
        self.assertIn("pagespeed-audit/scripts/render_report_pdf.py", names)
        for path in added:
            self.assertNotIn(".claude/", text[path], path)
        self.assertNotIn(".claude/", text["pagespeed-audit/SKILL.md"].split("## Full audit mode")[1])
        # every relative link in the packaged SKILL.md must exist in the package
        for link in re.findall(r"\]\((references/[^)]+)\)", text["pagespeed-audit/SKILL.md"]):
            self.assertIn(f"pagespeed-audit/{link}", names, link)
        self.assertIn("scripts/psi_full.py", text["pagespeed-audit/references/full-audit/measurement.md"])


if __name__ == "__main__":
    unittest.main()
