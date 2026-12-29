"""Load one Facebook URL logged out in a fresh (non-persistent) Chrome context and save:
  <out>.response.html  raw bytes of the main document response (what the server sent)
  <out>.content.html   page.content() after load (serialised DOM)
  <out>.dom.json       DOM-card extraction (same JS as poc/marketplace.py) + page text
  <out>.meta.json      status, final url, sizes
Usage: uv run poc/experiments/html/browser_fetch.py <url> <name>
"""
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "data" / "experiments" / "html"

EXTRACT_JS = """
() => [...document.querySelectorAll('a[href*="/marketplace/item/"]')].map(a => {
  const img = a.querySelector('img');
  return {href: a.href,
    lines: a.innerText.split('\\n').map(s => s.trim()).filter(Boolean),
    image: img ? img.src : null, image_alt: img ? img.alt : null};
})
"""

def main(url, name):
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        resp = page.goto(url, wait_until="domcontentloaded")
        status = resp.status if resp else None
        try:
            body = resp.body()
        except Exception as e:
            body = b""
            print("body error", e)
        page.wait_for_timeout(4000)
        content = page.content()
        cards = page.evaluate(EXTRACT_JS)
        text = page.evaluate("() => document.body.innerText")
        dialogs = page.evaluate("() => [...document.querySelectorAll('div[role=dialog]')].map(d => d.innerText.slice(0,300))")
        meta = {"requested_url": url, "final_url": page.url, "status": status,
                "response_bytes": len(body), "content_chars": len(content),
                "dom_cards": len(cards), "title": page.title(), "dialogs": dialogs,
                "cookies": [c["name"] for c in ctx.cookies()],
                "user_agent": page.evaluate("() => navigator.userAgent")}
        page.screenshot(path=str(OUT / f"{name}.png"))
        browser.close()
    (OUT / f"{name}.response.html").write_bytes(body)
    (OUT / f"{name}.content.html").write_text(content)
    (OUT / f"{name}.dom.json").write_text(json.dumps({"cards": cards, "text": text}, ensure_ascii=False, indent=1))
    (OUT / f"{name}.meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
