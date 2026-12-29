"""Proof of concept: read Facebook Marketplace listings through a real browser.

Two commands:

  uv run poc/marketplace.py login
      Opens Chrome on facebook.com with this project's own profile (.profile/).
      Log in by hand, then press Enter in the terminal. The session stays in
      .profile/, so no password ever appears in code or config.

  uv run poc/marketplace.py fetch --query "couch" --city nyc
      Opens a Marketplace search, scrolls it slowly, and writes what it sees to
      data/<timestamp>/: listings.jsonl and one screenshot per scroll.

The browser is the installed Google Chrome, driven by Playwright. Nothing here
hides that it is automated.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import BrowserContext, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / ".profile"
DATA = ROOT / "data"

# Runs in the page: one record per visible listing card.
EXTRACT_JS = """
() => [...document.querySelectorAll('a[href*="/marketplace/item/"]')].map(a => {
  const img = a.querySelector('img');
  return {
    href: a.href,
    lines: a.innerText.split('\\n').map(s => s.trim()).filter(Boolean),
    image: img ? img.src : null,
    image_alt: img ? img.alt : null,
  };
})
"""

PRICE = re.compile(r"^(free|[$€£]\s?[\d,.]+)", re.I)


def open_context(p, headless: bool) -> BrowserContext:
    return p.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE),
        channel="chrome",
        headless=headless,
        viewport={"width": 1280, "height": 900},
    )


def logged_in(context: BrowserContext) -> bool:
    return any(c["name"] == "c_user" for c in context.cookies("https://www.facebook.com"))


def parse(raw: dict) -> dict | None:
    m = re.search(r"/marketplace/item/(\d+)", raw["href"])
    if not m:
        return None
    lines = raw["lines"]
    # A card reads: [badge such as "Just listed"], price, [old price], title, location.
    first = next((i for i, s in enumerate(lines) if PRICE.match(s)), None)
    prices = [s for s in lines if PRICE.match(s)]
    rest = [s for s in (lines if first is None else lines[first:]) if not PRICE.match(s)]
    return {
        "id": m.group(1),
        "url": f"https://www.facebook.com/marketplace/item/{m.group(1)}/",
        "price": prices[0] if prices else None,
        "title": rest[0] if rest else raw.get("image_alt"),
        "location": rest[-1] if len(rest) > 1 else None,
        "image": raw["image"],
        "raw_lines": lines,
    }


def dismiss_login_wall(page: Page) -> None:
    """Logged out, Facebook covers the page with a login dialog that has a close button."""
    close = page.locator('div[role="dialog"] [aria-label="Close"]').first
    try:
        if close.is_visible(timeout=1500):
            close.click()
    except Exception:
        pass


def cmd_login(args) -> int:
    with sync_playwright() as p:
        context = open_context(p, headless=False)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.facebook.com/")
        input("Log in to Facebook in the Chrome window, then press Enter here... ")
        ok = logged_in(context)
        context.close()
    print("Logged in; session saved in .profile/" if ok else "No Facebook session found; not logged in.")
    return 0 if ok else 1


def cmd_fetch(args) -> int:
    if args.url:
        url = args.url
    elif args.query:
        url = f"https://www.facebook.com/marketplace/{args.city}/search/?query={quote(args.query)}"
    else:
        url = f"https://www.facebook.com/marketplace/{args.city}/"

    out = DATA / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    seen: dict[str, dict] = {}

    with sync_playwright() as p:
        context = open_context(p, headless=args.headless)
        page = context.pages[0] if context.pages else context.new_page()
        signed_in = logged_in(context)
        print(f"session: {'logged in' if signed_in else 'logged out'}")
        print(f"opening: {url}")
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)

        for i in range(args.scrolls + 1):
            dismiss_login_wall(page)
            for raw in page.evaluate(EXTRACT_JS):
                item = parse(raw)
                if item and item["id"] not in seen:
                    seen[item["id"]] = item
            page.screenshot(path=str(out / f"scroll-{i:02d}.png"))
            print(f"scroll {i}: {len(seen)} listings so far")
            if i < args.scrolls:
                page.mouse.wheel(0, random.randint(1400, 2200))
                time.sleep(random.uniform(2.5, 5.0))

        final_url = page.url
        context.close()

    with (out / "listings.jsonl").open("w") as f:
        for item in seen.values():
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    (out / "run.json").write_text(json.dumps({
        "requested_url": url, "final_url": final_url, "logged_in": signed_in,
        "scrolls": args.scrolls, "listings": len(seen),
    }, indent=2))
    print(f"wrote {len(seen)} listings to {out.relative_to(ROOT)}/")
    return 0 if seen else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login", help="log in by hand once; the session is kept in .profile/")
    f = sub.add_parser("fetch", help="scroll a Marketplace page and save its listings")
    f.add_argument("--query", help="search words")
    f.add_argument("--city", default="nyc", help="Marketplace city slug (default: nyc)")
    f.add_argument("--url", help="open this exact URL instead of building one")
    f.add_argument("--scrolls", type=int, default=5)
    f.add_argument("--headless", action="store_true")
    args = ap.parse_args()
    return {"login": cmd_login, "fetch": cmd_fetch}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
