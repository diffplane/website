#!/usr/bin/env python3
"""Generate the /docs section of diffplane.dev from the Diffplane repository's Markdown.

    pip install -r requirements.txt
    python build.py --source ../diffplane          # writes ./docs/

Every Markdown file matched by INCLUDE becomes docs/<slug>.html, rendered with
templates/page.html, and docs/index.html lists them grouped by SECTIONS. A new file
in the source repository's docs/ folder is picked up automatically; it lands in the
section whose patterns match it, or in "More" otherwise.

Links are rewritten so the site works on its own:
  * a link to another rendered Markdown file points at its generated page (anchors kept);
  * an image is copied into docs/assets/ and linked there;
  * a link to any other file in the repository (code, YAML, LICENSE...) points at GitHub.

docs/ is owned by this script: it is deleted and rebuilt on every run. The
hand-written pages (index.html, examples.html, plugins.html) are never touched.
"""
import argparse
import fnmatch
import html
import os
import posixpath
import re
import shutil
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- configuration

# Markdown files to publish, as globs relative to the source repository root.
INCLUDE = [
    "docs/*.md",
    "plugins/*/README.md",
    "examples/*.md",
    "examples/*/README.md",
    "deploy/helm/*/README.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
]
# Never published, even if INCLUDE matches.
EXCLUDE = [
    "docs/history/**",
]

# Index sections, in order. A file goes to the first section with a matching glob;
# inside a section, files follow the order of the globs, then alphabetically by title.
# Shorter labels for the sidebar only; the pages keep their own titles.
NAV_LABELS = {
    "docs/product_manual_and_dev_guide.md": "Quick Start",
    "docs/project_architecture_and_feature_matrix.md": "Architecture & Feature Matrix",
    "deploy/helm/diffplane/README.md": "Helm Chart",
}

SECTIONS = [
    ("Getting started", [
        "docs/FEATURE_COMPARISON.md",
        "docs/product_manual_and_dev_guide.md",
        "docs/project_architecture_and_feature_matrix.md",
        "deploy/helm/*/README.md",
    ]),
    ("Usage", [
        "docs/HELP.md",
        "docs/HELP_DEVELOPMENT_MODE.md",
        "docs/HELP_APPROVALS.md",
        "docs/HELP_DEPLOYING.md",
        "docs/HELP_GITLAB_CI_DEPLOY.md",
        "docs/HELP_AUDIT_INTEGRITY.md",
        "docs/HELP_SECRET_ROTATION.md",
        "docs/HELP_RECEPTOR_NODES.md",
        "docs/HELP_INSTALL_HELM.md",
        "docs/HELP_*.md",
        "docs/UI_WALKTHROUGHS.md",
    ]),
    ("Governance & compliance", [
        "docs/COMPLIANCE_FRAMEWORKS.md",
        "docs/COMPLIANCE_AND_POLICIES.md",
        "docs/OPA_INTEGRATION.md",
        "docs/AUDIT_LOG.md",
        "docs/TAMPER_EVIDENT_LEDGER.md",
        "docs/ROLES_AND_PERMISSIONS.md",
        "docs/GOVERNED_RUNNERS.md",
        "docs/WEBHOOK_REPLAY_PROTECTION.md",
        "docs/RELEASE_NOTES_SIGNING.md",
        "docs/SECURITY_SCAN.md",
    ]),
    ("Integrations", [
        "docs/GITLAB_CICD_INTEGRATION.md",
        "docs/CICD_*.md",
        "docs/RECEPTOR_INTEGRATION.md",
        "docs/ANSIBLE_FACTS.md",
        "docs/argocd_*.md",
        "docs/SECRETS_*.md",
        "docs/VAULT_INTEGRATION.md",
        "docs/NOTIFICATIONS.md",
        "docs/keycloak-*.md",
    ]),
    ("Extending", [
        "docs/PLUGIN_ARCHITECTURE.md",
        "docs/PLUGIN_DEVELOPMENT_GUIDE.md",
        "docs/PLUGIN_APIS.md",
        "docs/integration_smoke_tests_design.md",
    ]),
    ("Plugins", [
        "docs/TOFU_COST_ESTIMATION.md",
        "docs/DRIFT_CHECK.md",
        "docs/TFSTATE_BACKEND.md",
        "plugins/*/README.md",
    ]),
    ("Examples", ["examples/*", "examples/*/README.md"]),
    ("Project", ["SECURITY.md", "CONTRIBUTING.md"]),
]
FALLBACK_SECTION = "More"
# Sections whose heading is a link to an overview page; that page is not listed again below it.
SECTION_PAGES = {"Usage": "docs/HELP.md"}

OUT_DIR = "docs"

# ---------------------------------------------------------------- helpers


def github_slug(text: str) -> str:
    """Heading anchor the way GitHub makes it, so #links written for GitHub still work."""
    text = unicodedata.normalize("NFKC", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def page_slug(rel: str) -> str:
    """docs/AUDIT_LOG.md -> audit-log; plugins/fluxcd/README.md -> plugin-fluxcd."""
    parts = rel[:-3].split("/")                      # drop ".md"
    if parts[-1].lower() == "readme" and len(parts) > 1:
        parts = parts[:-1]
    if parts[0] == "docs":
        parts = parts[1:]
    elif parts[0] in ("plugins", "examples"):
        parts[0] = parts[0][:-1]                     # plugin-..., example-...
    elif parts[:2] == ["deploy", "helm"]:
        parts = ["helm-chart"] if len(parts) == 3 else ["helm"] + parts[2:]
    slug = "-".join(parts).lower().replace("_", "-")
    return re.sub(r"[^a-z0-9\-]+", "-", slug).strip("-") or "page"


def matches(rel: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return rel.startswith(pattern[:-3] + "/")
    return fnmatch.fnmatchcase(rel, pattern) and rel.count("/") == pattern.count("/")


def collect(source: Path) -> list:
    found = set()
    for pattern in INCLUDE:
        for p in source.glob(pattern):
            if p.is_file():
                found.add(p.relative_to(source).as_posix())
    return sorted(r for r in found if not any(matches(r, x) for x in EXCLUDE))


def first_heading(text: str):
    in_code = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_code = not in_code
        elif not in_code and re.match(r"#\s+\S", line):
            return re.sub(r"[*_`]", "", line.lstrip("#").strip())
    return None


def plain_text(html_fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", html_fragment))


def make_parser() -> MarkdownIt:
    md = (
        MarkdownIt("commonmark", {"html": True, "linkify": True, "typographer": False})
        .enable(["table", "strikethrough", "linkify"])
        .use(anchors_plugin, min_level=1, max_level=4, slug_func=github_slug, permalink=False)
        .use(tasklists_plugin)
        .use(footnote_plugin)
    )
    return md


# ---------------------------------------------------------------- build


class Site:
    def __init__(self, source: Path, out: Path, repo_url: str, ref: str):
        self.source, self.out = source, out
        self.repo_url, self.ref = repo_url.rstrip("/"), ref
        self.files = collect(source)
        self.slugs = {}
        for rel in self.files:
            slug, n = page_slug(rel), 2
            while slug in self.slugs.values():           # keep slugs unique
                slug, n = f"{page_slug(rel)}-{n}", n + 1
            self.slugs[rel] = slug
        self.assets = set()
        self.warnings = []
        self.anchor_refs = []   # (page, target, fragment, original url), checked after rendering
        self.ids = {}           # rendered page -> its element ids
        self.md = make_parser()
        self.template = (HERE / "templates" / "page.html").read_text()

    def github_url(self, rel: str) -> str:
        kind = "tree" if (self.source / rel).is_dir() else "blob"
        return f"{self.repo_url}/{kind}/{self.ref}/{rel}"

    def rewrite(self, url: str, page_rel: str, is_image: bool) -> str:
        """Point a link written for the repository at the right place on the site."""
        parts = urlsplit(url)
        if parts.scheme or parts.netloc or url.startswith(("#", "mailto:")) or not parts.path:
            return url
        base = posixpath.dirname(page_rel)
        target = posixpath.normpath(posixpath.join(base, parts.path)) if not parts.path.startswith("/") \
            else parts.path.lstrip("/")
        frag = f"#{parts.fragment}" if parts.fragment else ""
        if target.startswith("../"):
            self.warnings.append(f"{page_rel}: link outside the repository: {url}")
            return url
        if not (self.source / target).exists():
            self.warnings.append(f"{page_rel}: broken link: {url}")
        if target in self.slugs:
            if parts.fragment:
                self.anchor_refs.append((page_rel, target, parts.fragment, url))
            return f"{self.slugs[target]}.html{frag}"
        if is_image and (self.source / target).is_file():
            self.assets.add(target)
            return f"assets/{target}"
        return self.github_url(target) + frag

    def render(self, rel: str):
        text = (self.source / rel).read_text(encoding="utf-8")
        tokens = self.md.parse(text)

        def walk(tokens):
            for t in tokens:
                if t.type == "link_open" and t.attrGet("href"):
                    t.attrSet("href", self.rewrite(t.attrGet("href"), rel, is_image=False))
                elif t.type == "image" and t.attrGet("src"):
                    t.attrSet("src", self.rewrite(t.attrGet("src"), rel, is_image=True))
                    t.attrSet("loading", "lazy")
                elif t.type in ("html_block", "html_inline"):
                    t.content = re.sub(
                        r'(\b(?:src|href)=")([^"]+)(")',
                        lambda m: m[1] + self.rewrite(m[2], rel, is_image=m[1].startswith("src")) + m[3],
                        t.content,
                    )
                if t.children:
                    walk(t.children)

        walk(tokens)
        body = self.md.renderer.render(tokens, self.md.options, {})
        # Wide tables scroll instead of breaking the layout.
        # Tables with many columns (the feature comparison) get the full width beside the
        # sidebar, compact cells and a height cap so the horizontal scrollbar stays on screen.
        def wrap_table(m):
            first_row = re.search(r"<tr>(.*?)</tr>", m[0], re.S)
            cols = len(re.findall(r"<t[hd][ >]", first_row[1])) if first_row else 0
            cls = "table-wrap wide" if cols >= 7 else "table-wrap"
            return f'<div class="{cls}">{m[0]}</div>'
        body = re.sub(r"<table>.*?</table>", wrap_table, body, flags=re.S)

        title = first_heading(text) or Path(rel).stem.replace("_", " ")
        first_p = re.search(r"<p>(.*?)</p>", body, re.S)
        description = plain_text(first_p[1]).strip() if first_p else title
        description = re.sub(r"\s+", " ", description)[:180]
        return title, description, body

    def sidebar(self, current) -> str:
        """The left menu on every docs page, laid out like the web interface's sidebar:
        a small capitalised heading per section, then its pages."""
        parts = ['<nav class="doc-sidebar" aria-label="Documentation">',
                 f'<a class="side-item{" active" if current is None else ""}" href="./">All documentation</a>']
        for name, entries in self.groups:
            head = SECTION_PAGES.get(name)
            if head in [rel for rel, _ in entries]:
                active = ' active" aria-current="page' if head == current else ""
                parts.append(f'<a class="side-section side-section-link{active}" href="{self.slugs[head]}.html">{html.escape(name)}</a>')
                entries = [e for e in entries if e[0] != head]
            else:
                parts.append(f'<p class="side-section">{html.escape(name)}</p>')
            for rel, title in entries:
                title = NAV_LABELS.get(rel, title)
                active = ' active" aria-current="page' if rel == current else ""
                parts.append(f'<a class="side-item{active}" href="{self.slugs[rel]}.html">{html.escape(title)}</a>')
        parts.append("</nav>")
        return "\n".join(parts)

    def page(self, *, title, description, content, source_path, source_url, crumb="", root="../", current=None):
        values = {
            "sidebar": self.sidebar(current),
            "title": html.escape(title),
            "description": html.escape(description, quote=True),
            "root": root,
            "content": content,
            "crumb": crumb,
            "source_path": html.escape(source_path),
            "source_url": html.escape(source_url, quote=True),
        }
        return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m[1]], self.template)

    def section_of(self, rel: str):
        for i, (name, patterns) in enumerate(SECTIONS):
            for j, pattern in enumerate(patterns):
                if matches(rel, pattern):
                    return i, j
        return len(SECTIONS), 0

    def build(self):
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)

        titles, rendered = {}, {}
        for rel in self.files:
            rendered[rel] = self.render(rel)
            titles[rel] = rendered[rel][0]
        # Pages grouped by SECTIONS, in order: the index lists them, every page's sidebar too.
        groups = {}
        for rel in self.files:
            i, j = self.section_of(rel)
            groups.setdefault(i, []).append((j, titles[rel].lower(), rel))
        self.groups = [(SECTIONS[i][0] if i < len(SECTIONS) else FALLBACK_SECTION,
                        [(rel, titles[rel]) for _, _, rel in sorted(groups[i])]) for i in sorted(groups)]

        for rel in self.files:
            title, description, body = rendered[rel]
            self.ids[rel] = set(re.findall(r'\bid="([^"]+)"', body))
            crumb = f" / {html.escape(title)}"
            (self.out / f"{self.slugs[rel]}.html").write_text(self.page(
                title=title, description=description, content=body, crumb=crumb,
                source_path=rel, source_url=self.github_url(rel), current=rel), encoding="utf-8")

        for rel in sorted(self.assets):
            dest = self.out / "assets" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.source / rel, dest)

        for page_rel, target, fragment, url in self.anchor_refs:
            if fragment not in self.ids.get(target, set()):
                self.warnings.append(f"{page_rel}: no heading for anchor: {url}")
        # Same-page anchors.
        for rel in self.files:
            text = (self.out / f"{self.slugs[rel]}.html").read_text(encoding="utf-8")
            for frag in re.findall(r'href="#([^"]+)"', text):
                if html.unescape(frag) not in self.ids[rel] and not frag.startswith("fn"):
                    self.warnings.append(f"{rel}: no heading for anchor: #{frag}")

        # index.html
        parts = ['<h1>Documentation</h1>',
                 '<p class="lead"><strong>Open-source change management for regulated infrastructure:</strong> '
                 'approvals from your GitLab merge requests recorded against the exact commit, OPA policy as code, '
                 'self-hosted runners, drift detection, '
                 'cost estimation and a signed deployment ledger as SOC 2, ISO 27001, PCI DSS and DORA change '
                 'evidence. OpenTofu, Terraform, Ansible, Argo CD, Flux.</p>',
                 '<p><a class="btn" href="feature-comparison.html">Feature comparison with paid products</a></p>',
                 '<p class="lead">Everything in the Diffplane repository\'s documentation, generated from its Markdown. '
                 'New to Diffplane? Start with the <a href="../#quick-start">quick start</a>, the '
                 '<a href="../examples.html">examples</a> and the <a href="../plugins.html">plugin guide</a>.</p>']
        for name, entries in self.groups:
            parts.append(f"<h2>{html.escape(name)}</h2>\n<ul class=\"doc-list\">")
            for rel, _ in entries:
                parts.append(f'  <li><a href="{self.slugs[rel]}.html">{html.escape(titles[rel])}</a> '
                             f'<span class="muted">{html.escape(rel)}</span></li>')
            parts.append("</ul>")
        (self.out / "index.html").write_text(self.page(
            title="Documentation", description="Diffplane documentation. Open-source change management for regulated infrastructure: approvals from your GitLab merge requests recorded against the exact commit, OPA policy as code, self-hosted runners and a signed deployment ledger.",
            content="\n".join(parts), source_path="docs/", source_url=self.github_url("docs")), encoding="utf-8")

        return len(self.files)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", default=os.environ.get("DIFFPLANE_SRC", str(HERE.parent / "diffplane")),
                    help="checkout of github.com/diffplane/diffplane (default: ../diffplane or $DIFFPLANE_SRC)")
    ap.add_argument("--out", default=str(HERE / OUT_DIR), help="output directory (default: ./docs)")
    ap.add_argument("--repo-url", default="https://github.com/diffplane/diffplane",
                    help="where links to non-Markdown files point")
    ap.add_argument("--ref", default="main", help="branch or tag used in those links")
    ap.add_argument("--strict", action="store_true", help="fail on broken links")
    args = ap.parse_args()

    source = Path(args.source).resolve()
    if not (source / "docs").is_dir():
        sys.exit(f"error: {source} does not look like a Diffplane checkout (no docs/ folder)")
    out = Path(args.out).resolve()
    # The output folder is wiped on every run, so it must be a subfolder of the site.
    if HERE not in out.parents:
        sys.exit(f"error: refusing to write outside the website folder: {out}")

    site = Site(source, out, args.repo_url, args.ref)
    n = site.build()
    for w in site.warnings:
        print(f"warning: {w}", file=sys.stderr)
    print(f"Built {n} pages and {len(site.assets)} assets into {out.relative_to(HERE)}/")
    if args.strict and site.warnings:
        sys.exit(1)


if __name__ == "__main__":
    main()
