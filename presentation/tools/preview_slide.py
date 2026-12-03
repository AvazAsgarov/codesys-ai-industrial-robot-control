"""Preview one slide before the real engine exists (or with it, once it does).

Usage (from the repository root):
    python -I presentation/tools/preview_slide.py NN [STEP ...]

It writes presentation/_preview/NN.html (the slide inside a minimal stage with the design tokens and the engine
CSS/JS when present, else a small stub), and one screenshot per step: presentation/_preview/NN-sK.png, using
headless Chrome in static mode (final animation states). Add --live to screenshot after 2.5 s of real animation
instead of static mode. Standard library only.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
OUT = ROOT / "_preview"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

STUB_CSS = """
:root{--stage-bg:#DEDCD4;--slide-bg:#ECEBE4;--paper:#FAF9F5;--ink:#0C0C0D;--ink-2:#2B2B2D;--muted:#5F5E59;
--line:rgba(12,12,13,.14);--lime:#D9FF5C;--lime-2:#C8F03A;--run:#1F9D57;--warn:#E3A008;--alarm:#D2263B;
--f-display:'Bricolage Grotesque',sans-serif;--f-text:'Instrument Sans',sans-serif;--f-mono:'Geist Mono',monospace;
--r-xl:44px;--r-lg:30px;--r-md:18px;--ease-out:cubic-bezier(.16,1,.3,1);--ease-snap:cubic-bezier(.8,0,.2,1.22)}
html,body{margin:0;height:100%;background:var(--stage-bg);overflow:hidden}
.stage{position:absolute;left:0;top:0;width:1920px;height:1080px;transform-origin:0 0;background:var(--slide-bg);
font-family:var(--f-text);color:var(--ink)}
.slide{position:absolute;inset:0}
[data-step]{opacity:0;transform:translateY(16px);transition:opacity .5s var(--ease-out),transform .5s var(--ease-out)}
[data-step].is-on,[data-step][data-step-mode="highlight"]{opacity:1;transform:none}
html.static *{animation-duration:0s!important;animation-delay:0s!important;transition:none!important}
.panel{background:var(--paper);border-radius:var(--r-xl)}.panel--ink{background:var(--ink);color:var(--paper)}
.panel--lime{background:var(--lime)}
.h-display{font-family:var(--f-display);font-weight:800;letter-spacing:-.035em;line-height:.92;margin:0}
.h-xl{font-size:168px}.h-l{font-size:120px}.h-m{font-size:88px}
.hl{background:var(--lime);border-radius:14px;padding:0 .12em}
.label{font-family:var(--f-mono);font-size:18px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted)}
.lead{font-size:36px;color:var(--ink-2)}
.chip{display:inline-flex;align-items:center;gap:10px;font-family:var(--f-mono);font-size:18px;background:var(--paper);
border:1px solid var(--line);border-radius:999px;padding:6px 8px 6px 14px}
.chip__dot{width:10px;height:10px;border-radius:50%;background:var(--run)}.chip.is-warn .chip__dot{background:var(--warn)}
.chip.is-alarm .chip__dot{background:var(--alarm)}.chip__val{background:var(--ink);color:var(--lime);border-radius:999px;padding:2px 10px}
.sources{position:absolute;left:96px;bottom:92px;font-family:var(--f-mono);font-size:15px;color:var(--muted)}
.ic{width:48px;height:48px;color:var(--ink)}
.rail-stub{position:absolute;left:0;right:0;bottom:0;height:84px;border-top:1px dashed rgba(0,0,0,.2);
font:16px var(--f-mono);color:#999;display:flex;align-items:center;padding-left:96px}
"""

STUB_JS = """
window.Deck={_h:{},register(n,h){this._h[n]=h}};
window.addEventListener('load',()=>{
 const q=new URLSearchParams(location.search);const step=+(q.get('step')||0);
 if(q.get('static'))document.documentElement.classList.add('static');
 const st=document.querySelector('.stage');const s=innerWidth/1920; // headless: the window width is the stage width
 st.style.transform=`scale(${s})`;
 const sl=document.querySelector('.slide');sl.classList.add('is-active');
 sl.querySelectorAll('[data-step]').forEach(e=>{if(+e.dataset.step<=step)e.classList.add('is-on')});
 const n=+sl.dataset.slide;const h=Deck._h[n];if(h){h.enter&&h.enter(sl);for(let k=1;k<=step;k++)h.step&&h.step(k,1,sl)}
});
"""


def build(nn: str) -> Path:
    """Write the preview page for slide nn and return its path."""
    html = next(SRC.glob(f"slides/{nn}-*.html"), None)
    if html is None:
        sys.exit(f"no src/slides/{nn}-*.html")
    css = "".join(p.read_text(encoding="utf-8") for p in sorted(SRC.glob(f"slides/{nn}-*.css")))
    js = "".join(p.read_text(encoding="utf-8") for p in sorted(SRC.glob(f"slides/{nn}-*.js")))
    eng = SRC / "engine"
    eng_css = "".join(
        (eng / f).read_text(encoding="utf-8")
        for f in ("tokens.css", "components.css")
        if (eng / f).is_file()
    )
    anim = ROOT / "assets" / "icons" / "icons-anim.css"
    if anim.is_file():
        eng_css += anim.read_text(encoding="utf-8")
    fonts = (
        '<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wdth,wght@12..96,75..100,'
        '200..800&family=Instrument+Sans:wght@400;500;600;700&family=Geist+Mono:wght@400;500&display=swap" '
        'rel="stylesheet">'
    )
    sprite = ROOT / "assets" / "icons" / "icons.svg"
    sprite_svg = ""
    if (
        sprite.is_file()
    ):  # file:// pages cannot <use> an external sprite: inline it, point hrefs at it
        raw = sprite.read_text(encoding="utf-8")
        raw = raw[raw.find("<svg") :]
        sprite_svg = raw.replace(
            "<svg", "<svg style='position:absolute;width:0;height:0' aria-hidden='true'", 1
        )
    body = html.read_text(encoding="utf-8").replace("assets/icons/icons.svg#", "#")
    page = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<base href='{ROOT.as_uri()}/'>{fonts}"
        f"<style>{STUB_CSS}{eng_css}{css}</style><script>{STUB_JS}</script></head><body>"
        f"{sprite_svg}<div class='stage'>{body}<div class='rail-stub'>PACKML RAIL (engine)</div></div>"
        f"<script>{js}</script></body></html>"
    )
    OUT.mkdir(exist_ok=True)
    out = OUT / f"{nn}.html"
    out.write_text(page, encoding="utf-8")
    return out


def shoot(page: Path, nn: str, step: int, live: bool) -> Path:
    """Screenshot the preview page at a step with headless Chrome."""
    png = OUT / f"{nn}-s{step}.png"
    url = f"{page.as_uri()}?step={step}" + ("" if live else "&static=1")
    budget = "3500" if live else "6000"
    subprocess.run(
        [
            CHROME,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--window-size=1920,1080",
            "--allow-file-access-from-files",
            f"--virtual-time-budget={budget}",
            f"--screenshot={png}",
            url,
        ],
        check=False,
        capture_output=True,
    )
    return png


def main(argv: list[str]) -> None:
    """Build the preview and shoot the requested steps."""
    live = "--live" in argv
    args = [a for a in argv if a != "--live"]
    if not args:
        sys.exit(__doc__)
    nn = args[0].zfill(2)
    steps = [int(s) for s in args[1:]] or [0]
    page = build(nn)
    for k in steps:
        print(shoot(page, nn, k, live))


if __name__ == "__main__":
    main(sys.argv[1:])
