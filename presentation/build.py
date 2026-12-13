"""Build the deck: src/engine + src/slides -> one readable index.html (CSS and JS inlined).

Usage (standard library only):
    python -I presentation/build.py              the whole deck -> presentation/index.html
    python -I presentation/build.py --only 05    one slide (or 05,06) -> presentation/_slide-05.html
    python -I presentation/build.py --samples    also put the sample slides (90+) into index.html
    python -I presentation/build.py --strict     warnings fail the build (exit code 1)

What it does:
    - inlines src/engine/tokens.css, stage.css, components.css (then any other engine CSS),
      assets/icons/icons-anim.css and every slide's NN-name.css, in that order;
    - inlines the icon sprite assets/icons/icons.svg at the top of <body> and rewrites
      href="assets/icons/icons.svg#ID" to href="#ID" (Chrome blocks external <use> on file://);
    - inlines a video's timing, assets/video/NAME.timing.json next to data-src="assets/video/NAME.mp4"
      (or the file named by data-timing="..."), as a data-timing attribute (fetch is blocked on file://);
    - places every src/slides/NN-name.html in NN order inside the stage; the reference samples
      (NN >= 90) stay out of index.html unless --samples is given (--only 90 builds one alone);
    - loads the vendored GSAP files from assets/vendor/ and inlines engine.js and each NN-name.js
      (one <script> per slide, so a syntax error stays inside its slide);
    - warns about: a wrong slide root, duplicate ids, missing asset files, unknown #fragment
      references, CSS selectors not scoped to [data-slide="NN"], duplicate @keyframes names and a
      Deck.register() number that does not match the file;
    - lists the files in assets/ that nothing in the build references (a report only: nothing is
      deleted, and it does not count as a warning for --strict).
The output references assets/... relatively, so it works offline from file://.
"""

from __future__ import annotations

import argparse
import html as htmllib
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
ENGINE = SRC / "engine"
SLIDES = SRC / "slides"
SPRITE = ROOT / "assets" / "icons" / "icons.svg"
ICON_CSS = ROOT / "assets" / "icons" / "icons-anim.css"
ENGINE_CSS_ORDER = ("tokens.css", "stage.css", "components.css")
VENDOR_JS = (
    "assets/vendor/gsap.min.js",
    "assets/vendor/MotionPathPlugin.min.js",
    "assets/vendor/CustomEase.min.js",
)
TITLE = "Industrial Robot Control System"
STATES = {"Stopped", "Resetting", "Idle", "Starting", "Execute", "Completing", "Complete"}
SLIDE_FILE = re.compile(r"^(\d{2}[a-z]?)-[A-Za-z0-9-]+\.html$")
SPRITE_REF = re.compile(r"(?:\.\./)*assets/icons/icons\.svg#")
REF_ATTRS = {"src", "poster", "data-src", "href", "xlink:href"}
VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.IGNORECASE)
CSS_URL = re.compile(r"url\(\s*(['\"]?)([^'\")]+)\1\s*\)")
DATA_URL = re.compile(r"url\(\s*(['\"])data:.*?\1\s*\)|url\(\s*data:[^)]*\)", re.DOTALL)
CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
KEYFRAMES = re.compile(r"@(?:-webkit-)?keyframes\s+([A-Za-z0-9_-]+)")
MAX_LISTED = 8  # unscoped selectors listed per file
REGISTER = re.compile(r"Deck\.register\(\s*['\"]?0*(\d+[a-z]?)")
SAMPLE_FROM = 90  # NN >= 90: reference samples, not part of the talk
ASSETS = ROOT / "assets"
ASSET_REF = re.compile(r"assets/[A-Za-z0-9_./-]+")
# not loaded by the deck itself: icon sources (the build inlines icons.svg), tool output ("_" files)
ASSET_SKIP_DIRS = ("icons",)
UNUSED_LISTED = 6  # file names listed per folder


# --------------------------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------------------------
@dataclass
class Slide:
    """One slide: its number, file stem and the text of its html / css / js files."""

    nn: str
    stem: str
    html: str
    css: str = ""
    js: str = ""
    css_name: str = ""
    js_name: str = ""


@dataclass
class Report:
    """Warnings collected while building."""

    warnings: list[str] = field(default_factory=list)
    unused: list[Path] = field(default_factory=list)

    def warn(self, msg: str) -> None:
        """Record one warning."""
        self.warnings.append(msg)


class Scan(HTMLParser):
    """Collect ids, asset references and the top-level elements of an HTML fragment."""

    def __init__(self) -> None:
        """Start an empty scan."""
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.top: list[tuple[str, dict[str, str]]] = []
        self.ids: list[str] = []
        self.refs: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record a start tag."""
        self._record(tag, attrs)
        if tag not in VOID:
            self.depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record a self-closing tag (SVG)."""
        self._record(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        """Close one level."""
        if tag not in VOID:
            self.depth = max(0, self.depth - 1)

    def _record(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        if self.depth == 0:
            self.top.append((tag, a))
        if a.get("id"):
            self.ids.append(a["id"])
        for k, v in a.items():
            if k in REF_ATTRS and v:
                self.refs.append((k, v))
            if k == "srcset" and v:
                self.refs.extend(("srcset", part.strip().split(" ")[0]) for part in v.split(","))
            if k == "style" and "url(" in v:
                self.refs.extend(("style", m.group(2)) for m in CSS_URL.finditer(v))


def scan(text: str) -> Scan:
    """Parse an HTML fragment and return what it contains."""
    s = Scan()
    s.feed(text)
    s.close()
    return s


# --------------------------------------------------------------------------------------------
# Reading the sources
# --------------------------------------------------------------------------------------------
def read(path: Path) -> str:
    """Read a UTF-8 text file (a BOM is dropped)."""
    return path.read_text(encoding="utf-8-sig")


def find_slides(only: set[str] | None, report: Report, *, samples: bool = False) -> list[Slide]:
    """Return the slides in NN order, with their optional css / js files.

    Without --only, the samples (NN >= 90) are left out unless samples is True.
    """
    out: list[Slide] = []
    for path in sorted(SLIDES.glob("*.html")):
        m = SLIDE_FILE.match(path.name)
        if not m:
            if not path.name.startswith("_"):
                report.warn(f"{path.name}: not a slide file name (NN-name.html); skipped")
            continue
        nn = m.group(1)
        if only is not None and nn not in only:
            continue
        if only is None and not samples and int(nn[:2]) >= SAMPLE_FROM:
            continue
        stem = path.stem
        s = Slide(nn=nn, stem=stem, html=read(path))
        css, js = path.with_suffix(".css"), path.with_suffix(".js")
        if css.is_file():
            s.css, s.css_name = read(css), css.name
        if js.is_file():
            s.js, s.js_name = read(js), js.name
        out.append(s)
    for extra in sorted([*SLIDES.glob("*.css"), *SLIDES.glob("*.js")]):
        if not extra.with_suffix(".html").is_file() and not extra.name.startswith("_"):
            report.warn(f"{extra.name}: no matching .html, not included")
    seen: dict[str, str] = {}
    for s in out:
        if s.nn in seen:
            report.warn(f"{s.stem}.html: slide number {s.nn} is also used by {seen[s.nn]}.html")
        seen[s.nn] = s.stem
    return out


def engine_css() -> list[tuple[str, str]]:
    """Return the engine CSS files in cascade order, plus the animated-icon CSS if present."""
    names = [n for n in ENGINE_CSS_ORDER if (ENGINE / n).is_file()]
    names += sorted(p.name for p in ENGINE.glob("*.css") if p.name not in ENGINE_CSS_ORDER)
    parts = [(f"engine/{n}", read(ENGINE / n)) for n in names]
    if ICON_CSS.is_file():
        parts.append(("assets/icons/icons-anim.css", read(ICON_CSS)))
    return parts


def sprite_markup() -> str:
    """Return the icon sprite as an inline, invisible <svg> (empty if the file does not exist)."""
    if not SPRITE.is_file():
        return ""
    text = read(SPRITE)
    text = re.sub(r"<\?xml[^>]*\?>\s*", "", text)
    text = re.sub(r"<!DOCTYPE[^>]*>\s*", "", text, flags=re.IGNORECASE)
    m = re.search(r"<svg\b[^>]*>", text)
    if not m:
        return ""
    # Only the root tag changes: hidden without display:none (masks / gradients keep working).
    tag = re.sub(r'\s(?:style|aria-hidden|focusable)="[^"]*"', "", m.group(0))
    hidden = 'style="position:absolute;width:0;height:0;overflow:hidden" aria-hidden="true"'
    tag = tag.replace("<svg", f"<svg {hidden}", 1)
    return (text[: m.start()] + tag + text[m.end() :]).strip()


# --------------------------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------------------------
def check_root(s: Slide, sc: Scan, report: Report) -> None:
    """The file must hold exactly one <section class="slide" data-slide="NN" data-state=...>."""
    where = f"{s.stem}.html"
    if len(sc.top) != 1:
        tags = ", ".join(t for t, _ in sc.top) or "nothing"
        report.warn(f"{where}: needs exactly one root element, found {len(sc.top)} ({tags})")
    if not sc.top:
        return
    tag, a = sc.top[0]
    if tag != "section" or "slide" not in a.get("class", "").split():
        report.warn(f'{where}: the root must be <section class="slide" ...>, found <{tag}>')
    if a.get("data-slide") != s.nn:
        report.warn(f'{where}: data-slide="{a.get("data-slide", "")}" should be "{s.nn}"')
    state = a.get("data-state", "")
    if state not in STATES:
        report.warn(f'{where}: data-state="{state}" is not one of {", ".join(sorted(STATES))}')


def check_refs(where: str, refs: list[tuple[str, str]], ids: set[str], report: Report) -> None:
    """Warn about missing asset files and #fragments that point at no id."""
    missing: list[str] = []
    for attr, raw in refs:
        ref = raw.strip()
        if not ref or EXTERNAL.match(ref) or ref.startswith(("data:", "javascript:", "/")):
            continue
        if ref.startswith("#"):
            frag = ref[1:]
            is_link = attr in {"href", "xlink:href"} and not re.fullmatch(r"\d+(\.\d+)?", frag)
            if is_link and frag and frag not in ids:
                missing.append(f"#{frag} (no such id)")
            continue
        path = ref.split("#", 1)[0].split("?", 1)[0]
        if path and not (ROOT / path).exists():
            missing.append(path)
    for item in sorted(set(missing)):
        report.warn(f"{where}: missing {item}")


def split_top(prelude: str) -> list[str]:
    """Split a selector list on the commas outside (), [] and strings."""
    parts: list[str] = []
    depth = 0
    quote = ""
    buf = ""
    for ch in prelude:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(buf.strip())
            buf = ""
            continue
        buf += ch
    parts.append(buf.strip())
    return parts


def css_selectors(css: str) -> list[str]:
    """Return the selectors of style rules (not inside @keyframes / @font-face)."""
    text = CSS_COMMENT.sub("", css)
    out: list[str] = []
    stack: list[str] = []
    buf = ""
    for ch in text:
        if ch == "{":
            prelude = buf.strip()
            buf = ""
            inside_frames = any(p.startswith(("@keyframes", "@-webkit-keyframes")) for p in stack)
            if not prelude.startswith("@") and not inside_frames:
                out.extend(sel for sel in split_top(prelude) if sel)
            stack.append(prelude)
        elif ch == "}":
            if stack:
                stack.pop()
            buf = ""
        elif ch == ";" and not stack:
            buf = ""
        else:
            buf += ch
    return out


def check_css(s: Slide, report: Report) -> None:
    """Every selector of a slide's CSS must be scoped to its own [data-slide="NN"]."""
    if not s.css:
        return
    own = re.compile(rf"\[data-slide=(['\"]?){s.nn}\1\]")
    any_slide = re.compile(r"\[data-slide=(['\"]?)(\d+[a-z]?)\1\]")
    bad = []
    for sel in css_selectors(s.css):
        others = {m.group(2) for m in any_slide.finditer(sel)} - {s.nn}
        if not own.search(sel) or others:
            bad.append(sel)
    for sel in bad[:MAX_LISTED]:
        report.warn(f'{s.css_name}: selector not scoped to [data-slide="{s.nn}"]: {sel}')
    if len(bad) > MAX_LISTED:
        report.warn(f"{s.css_name}: ... and {len(bad) - MAX_LISTED} more unscoped selectors")
    if "@font-face" in s.css:
        report.warn(f"{s.css_name}: @font-face belongs in engine/tokens.css")


def check_js(s: Slide, report: Report) -> None:
    """A slide's JS registers hooks for its own number only."""
    for m in REGISTER.finditer(s.js):
        if m.group(1) != s.nn.lstrip("0"):
            report.warn(f"{s.js_name}: Deck.register({m.group(1)}) in the file of slide {s.nn}")


def check_keyframes(sources: list[tuple[str, str]], report: Report) -> None:
    """@keyframes names are global: the same name in two files is a collision."""
    owner: dict[str, str] = {}
    for name, css in sources:
        for kf in set(KEYFRAMES.findall(CSS_COMMENT.sub("", css))):
            if kf in owner and owner[kf] != name:
                report.warn(f"@keyframes {kf} is defined in {owner[kf]} and {name} (prefix it)")
            owner.setdefault(kf, name)


def check_ids(sources: list[tuple[str, Scan]], report: Report) -> set[str]:
    """Warn about ids used more than once in the document; return all ids."""
    where: dict[str, list[str]] = {}
    for name, sc in sources:
        for i in sc.ids:
            where.setdefault(i, []).append(name)
    for i, names in sorted(where.items()):
        if len(names) > 1:
            report.warn(f'duplicate id "{i}" in {", ".join(sorted(set(names)))}')
    return set(where)


def find_unused(page: str, slide_js: str) -> list[Path]:
    """Files under assets/ that the built page never names.

    A file counts as used when its path (assets/...) appears in the page, or its bare file name
    appears in a slide script (paths built in JS). Icon sources and "_" files are skipped.
    """
    used = {m.group(0).rstrip(".") for m in ASSET_REF.finditer(page)}
    used |= {re.sub(r"\.(mp4|webm|mov)$", ".timing.json", u) for u in used}  # inlined timings
    out: list[Path] = []
    for p in sorted(ASSETS.rglob("*")):
        parts = p.relative_to(ASSETS).parts
        if not p.is_file() or parts[0] in ASSET_SKIP_DIRS or any(x[0] in "_." for x in parts):
            continue
        if p.relative_to(ROOT).as_posix() not in used and p.name not in slide_js:
            out.append(p)
    return out


def unused_summary(files: list[Path], *, full: bool) -> list[str]:
    """One line per folder: count, size and the first few names (every name with full=True)."""
    by_dir: dict[str, list[Path]] = {}
    for f in files:
        by_dir.setdefault(f.parent.relative_to(ROOT).as_posix() + "/", []).append(f)
    lines = []
    for d, fs in by_dir.items():
        mb = sum(f.stat().st_size for f in fs) / 1e6
        names = [f.name for f in fs] if full else [f.name for f in fs[:UNUSED_LISTED]]
        more = "" if full or len(fs) <= UNUSED_LISTED else f", ... (+{len(fs) - UNUSED_LISTED})"
        lines.append(f"{d} {len(fs)} file(s), {mb:.1f} MB: {', '.join(names)}{more}")
    return lines


# --------------------------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------------------------
def banner(title: str, kind: str = "css") -> str:
    """Return a section comment for the output file."""
    line = "=" * 76
    if kind == "html":
        return f"<!-- {line}\n     {title}\n     {line} -->"
    return f"/* {line}\n   {title}\n   {line} */"


VIDEO_TAG = re.compile(r"<video\b[^>]*>", re.IGNORECASE)
TAG_ATTR = re.compile(r'\s(data-src|data-timing)\s*=\s*"([^"]*)"')


def inline_timing(html: str, report: Report | None = None, where: str = "") -> str:
    """Add data-timing='{json}' to each <video> that has a NAME.timing.json beside its data-src."""

    def one(m: re.Match[str]) -> str:
        tag = m.group(0)
        attrs = dict(TAG_ATTR.findall(tag))
        given = attrs.get("data-timing", "")
        if given.lstrip().startswith("{"):
            return tag  # already inline
        src = given or re.sub(r"\.(mp4|webm|mov)$", ".timing.json", attrs.get("data-src", ""))
        path = ROOT / src if src.endswith(".json") else None
        if not path or not path.is_file():
            if given and report is not None:
                report.warn(f"{where}: missing {given}")
            return tag
        try:
            data = json.loads(read(path))
        except ValueError as err:
            if report is not None:
                report.warn(f"{where}: {src} is not valid JSON ({err})")
            return tag
        value = htmllib.escape(json.dumps(data, separators=(",", ":"), ensure_ascii=False), quote=True)
        tag = re.sub(r'\sdata-timing\s*=\s*"[^"]*"', "", tag)
        return tag[:-1].rstrip("/").rstrip() + f' data-timing="{value}">'

    return VIDEO_TAG.sub(one, html)


def slide_html(s: Slide) -> str:
    """Return the slide markup with the sprite hrefs rewritten, timings inlined and data-file added."""
    html = inline_timing(SPRITE_REF.sub("#", s.html.strip()))
    return re.sub(r"<section\b", f'<section data-file="{s.stem}"', html, count=1)


def assemble(slides: list[Slide], css_parts: list[tuple[str, str]], sprite: str) -> str:
    """Return the complete index.html text."""
    css = "\n\n".join(f"{banner(name)}\n{text.strip()}" for name, text in css_parts)
    body = "\n\n".join(
        f"{banner(f'SLIDE {s.nn} . src/slides/{s.stem}.html', 'html')}\n{slide_html(s)}"
        for s in slides
    )
    vendor = "\n".join(f'<script src="{v}"></script>' for v in VENDOR_JS if (ROOT / v).is_file())
    scripts = [
        f"<script>\n{banner('engine/engine.js')}\n{read(ENGINE / 'engine.js').strip()}\n</script>"
    ]
    scripts += [
        f"<script>\n{banner(f'SLIDE {s.nn} . src/slides/{s.js_name}')}\n"
        f"{SPRITE_REF.sub('#', s.js).strip()}\n</script>"
        for s in slides
        if s.js.strip()
    ]
    sprite_block = (
        f"{banner('ICON SPRITE . assets/icons/icons.svg', 'html')}\n{sprite}\n" if sprite else ""
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{TITLE}</title>\n"
        "<!-- Built by build.py from src/. Do not edit this file: edit src/ and rebuild. -->\n"
        f"<style>\n{css}\n</style>\n</head>\n<body>\n{sprite_block}"
        '<div class="deck-viewport">\n<main class="deck-stage" id="deckStage">\n\n'
        f"{body}\n\n</main>\n</div>\n\n{vendor}\n" + "\n".join(scripts) + "\n</body>\n</html>\n"
    )


def write_atomic(path: Path, text: str) -> None:
    """Write the file through a temporary name, so a reader never sees half a deck."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    for attempt in range(20):
        try:
            os.replace(tmp, path)
        except PermissionError:
            if attempt == 19:  # noqa: PLR2004 - last try
                raise
            time.sleep(0.1)
        else:
            return


def build(only: set[str] | None, *, samples: bool = False) -> tuple[Path, int, Report]:
    """Build the deck (or the selected slides) and return the output path, count and report."""
    report = Report()
    slides = find_slides(only, report, samples=samples)
    if not slides:
        report.warn("no slides found" + (f" for --only {','.join(sorted(only))}" if only else ""))
    css_parts = engine_css()
    css_parts += [(f"SLIDE {s.nn} . src/slides/{s.css_name}", s.css) for s in slides if s.css]
    sprite = sprite_markup()

    scans: list[tuple[str, Scan]] = [("icons.svg", scan(sprite))] if sprite else []
    for s in slides:
        sc = scan(SPRITE_REF.sub("#", s.html))
        inline_timing(s.html, report, f"{s.stem}.html")  # only to warn about a missing / broken timing
        check_root(s, sc, report)
        check_css(s, report)
        check_js(s, report)
        scans.append((f"{s.stem}.html", sc))
    ids = check_ids(scans, report)
    for name, sc in scans:
        if name != "icons.svg":
            check_refs(name, sc.refs, ids, report)
    for name, text in css_parts:
        plain = DATA_URL.sub("", CSS_COMMENT.sub("", text))
        refs = [("css", m.group(2)) for m in CSS_URL.finditer(plain)]
        check_refs(name, refs, ids, report)
    check_keyframes(css_parts, report)

    name = "index.html" if only is None else f"_slide-{'-'.join(sorted(only))}.html"
    out = ROOT / name
    page = assemble(slides, css_parts, sprite)
    write_atomic(out, page)
    if only is None:
        report.unused = find_unused(page, " ".join(s.js for s in slides))
    return out, len(slides), report


def main(argv: list[str]) -> int:
    """Command line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--only", help="comma-separated slide numbers, e.g. 05 or 05,06")
    ap.add_argument("--strict", action="store_true", help="exit with 1 when there are warnings")
    ap.add_argument("--quiet", action="store_true", help="print only the summary line")
    ap.add_argument("--samples", action="store_true", help="include the sample slides (90+)")
    ap.add_argument("--unused", action="store_true", help="list every unused asset by name")
    args = ap.parse_args(argv)
    only = {n.strip().zfill(2) for n in args.only.split(",") if n.strip()} if args.only else None
    out, count, report = build(only, samples=args.samples)
    if not args.quiet:
        for w in report.warnings:
            print(f"warning: {w}")
        for line in unused_summary(report.unused, full=args.unused):
            print(f"unused: {line}")
    rel = out.relative_to(ROOT).as_posix()
    mb = sum(f.stat().st_size for f in report.unused) / 1e6
    extra = f", {len(report.unused)} unused asset(s) ({mb:.0f} MB)" if report.unused else ""
    print(f"built {rel}: {count} slide(s), {len(report.warnings)} warning(s){extra}")
    return 1 if args.strict and report.warnings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
