"""Draws the README's buttons and its big picture. Usage: python build/pictures.py (only when one changes)

Needs Playwright, which the project itself doesn't use: uv run --with playwright python build/pictures.py
"""

import base64

from playwright.sync_api import sync_playwright

from build import BUTTONS, DOCS

FONT = (
    "@import url('https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@600;800&display=block');"
    "body{margin:0;background:transparent;font-family:'Hanken Grotesk'}"
)
PILL = (
    "b{display:inline-flex;align-items:center;height:40px;box-sizing:border-box;padding:0 18px;"
    "border-radius:20px;background:#101a16;border:1.5px solid #8ff0bd;color:#fff;font-weight:600;"
    "font-size:16px;white-space:nowrap}"
)
HERO = (
    "main{width:1920px;height:960px;box-sizing:border-box;padding:0 100px;display:flex;flex-direction:column;"
    "justify-content:center;align-items:flex-start;background-size:cover;background-position:center 38%}"
    "h1{margin:0;color:#fff;font-weight:800;font-size:146px;line-height:1.13;letter-spacing:-.02em}"
    "em{display:block;font-style:normal;color:#8ff0bd}"
    "span{margin-top:58px;display:flex;align-items:center;gap:32px;height:132px;padding:0 52px;"
    "border-radius:70px;background:#8ff0bd;box-shadow:0 0 0 10px #8ff0bd33;color:#0e1a13;font-weight:800;"
    "font-size:58px}i{border:solid transparent;border-width:22px 0 22px 36px;border-left-color:#0e1a13}"
)


def main():
    photo = base64.b64encode((DOCS / "thumbs" / "start.jpg").read_bytes()).decode()
    look = f"linear-gradient(90deg,#050706e6 25%,#05070600 62%),url(data:image/jpeg;base64,{photo})"
    (DOCS / "buttons").mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(device_scale_factor=3)
        pills = "".join(f'<p><b id="{k}">{v}</b></p>' for k, v in BUTTONS.items())
        page.set_content(f"<style>{FONT}{PILL}</style>{pills}", wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        for k in BUTTONS:
            page.locator(f'[id="{k}"]').screenshot(path=DOCS / "buttons" / f"{k}.png", omit_background=True)
        page = browser.new_page(viewport={"width": 1920, "height": 960})
        page.set_content(
            f'<style>{FONT}{HERO}</style><main style="background-image:{look}">'
            "<h1>It asks for<br>access.<em>Who says no?</em></h1><span><i></i>Watch The Lab</span></main>",
            wait_until="networkidle",
        )
        page.evaluate("document.fonts.ready")
        page.screenshot(path=DOCS / "player.jpg", type="jpeg", quality=88)
        browser.close()


if __name__ == "__main__":
    main()
