"""Experiment: record Facebook's internal GraphQL traffic on a logged-out Marketplace search.

  uv run poc/experiments/graphql/capture.py [--scrolls 4] [--headed]

Writes data/experiments/graphql/capture-<ts>/: one req-NN.json (form fields) and
resp-NN.txt (raw body) per /api/graphql/ call, index.json, page.html, screenshots.
Fresh non-persistent context, plain Playwright + installed Chrome, logged out.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "data" / "experiments" / "graphql"
URL = "https://www.facebook.com/marketplace/nyc/search/?query=couch"

COUNT_JS = """() => ({
  cards: new Set([...document.querySelectorAll('a[href*="/marketplace/item/"]')].map(a => (a.href.match(/item\\/(\\d+)/)||[])[1])).size,
  dialog: !!document.querySelector('div[role="dialog"]'),
  dialogText: (document.querySelector('div[role="dialog"]')||{innerText:''}).innerText.slice(0,200),
  scrollY: window.scrollY, height: document.documentElement.scrollHeight,
  overflow: getComputedStyle(document.body).overflow,
})"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scrolls", type=int, default=4)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--url", default=URL)
    args = ap.parse_args()

    out = OUT / ("capture-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True)
    index: list[dict] = []
    other: list[dict] = []
    phase = {"name": "load"}

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=not args.headed)
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()

        def on_response(resp):
            req = resp.request
            url = req.url
            if "/api/graphql" in url:
                n = len(index)
                fields = dict(parse_qsl(req.post_data or "", keep_blank_values=True))
                try:
                    body = resp.text()
                except Exception as e:  # noqa: BLE001
                    body = f"<<unreadable: {e}>>"
                (out / f"req-{n:02d}.json").write_text(json.dumps(
                    {"url": url, "method": req.method, "headers": req.headers, "fields": fields}, indent=2))
                (out / f"resp-{n:02d}.txt").write_text(body)
                index.append({
                    "n": n, "phase": phase["name"], "status": resp.status,
                    "friendly_name": fields.get("fb_api_req_friendly_name"),
                    "doc_id": fields.get("doc_id"),
                    "variables": fields.get("variables"),
                    "resp_bytes": len(body),
                    "has_marketplace_listing": "marketplace_listing_title" in body or "MarketplaceListing" in body,
                })
            elif req.resource_type in ("xhr", "fetch") and "facebook.com" in url:
                other.append({"phase": phase["name"], "status": resp.status, "method": req.method,
                              "url": url[:200], "type": req.resource_type})

        page.on("response", on_response)
        resp = page.goto(args.url, wait_until="domcontentloaded")
        print("status", resp.status if resp else None, "final", page.url)
        page.wait_for_timeout(5000)
        (out / "page.html").write_text(page.content())
        states = [dict(page.evaluate(COUNT_JS), step="load")]
        print(states[-1])
        page.screenshot(path=str(out / "shot-00.png"))
        for i in range(1, args.scrolls + 1):
            phase["name"] = f"scroll{i}"
            page.mouse.wheel(0, 1800)
            time.sleep(4)
            states.append(dict(page.evaluate(COUNT_JS), step=f"scroll{i}"))
            print(states[-1])
            page.screenshot(path=str(out / f"shot-{i:02d}.png"))
        cookies = [{"name": c["name"], "domain": c["domain"]} for c in context.cookies()]
        final_url = page.url
        browser.close()

    (out / "index.json").write_text(json.dumps(
        {"url": args.url, "final_url": final_url, "states": states, "cookies": cookies,
         "graphql": index, "other_xhr": other}, indent=2))
    for r in index:
        print(r["n"], r["phase"], r["status"], r["friendly_name"], r["doc_id"], r["resp_bytes"], r["has_marketplace_listing"])
    print("other xhr:", len(other))
    print("out:", out)


if __name__ == "__main__":
    main()
