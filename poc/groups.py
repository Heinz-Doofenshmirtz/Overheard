"""Proof of concept: read the posts of one Facebook group, logged in.

  FB_EMAIL=... FB_PASSWORD=... uv run poc/groups.py login
      Opens Chrome with this project's profile (.profile/) and logs in. The
      email and password are read from the environment only; they are never
      written to disk. If Facebook asks for a code or a check, finish it in the
      Chrome window: the command waits until the session exists.

  uv run poc/groups.py joined
      Lists the groups this account is a member of.

  uv run poc/groups.py fetch --group <url or id> --scrolls 8
      Scrolls the group's feed slowly and writes data/<timestamp>-group/:
        posts.jsonl     one record per post, read from the rendered page
        graphql/        every raw response Facebook's own page fetched
        graphql.jsonl   posts found inside those responses
        scroll-NN.png   one screenshot per scroll

The browser is the installed Google Chrome, driven by Playwright. Nothing here
hides that it is automated.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / ".profile"
DATA = ROOT / "data"


def open_context(p, headless: bool) -> BrowserContext:
    return p.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE),
        channel="chrome",
        headless=headless,
        viewport={"width": 1280, "height": 900},
    )


def logged_in(context: BrowserContext) -> bool:
    return any(c["name"] == "c_user" for c in context.cookies("https://www.facebook.com"))


# ---------------------------------------------------------------- login

def cmd_login(args) -> int:
    email, password = os.environ.get("FB_EMAIL"), os.environ.get("FB_PASSWORD")
    with sync_playwright() as p:
        context = open_context(p, headless=False)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.facebook.com/login/", wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        if logged_in(context):
            print("already logged in")
        elif email and password:
            for label in ("Allow all cookies", "Accept all", "Only allow essential cookies"):
                b = page.get_by_role("button", name=label).first
                try:
                    if b.is_visible(timeout=500):
                        b.click()
                        break
                except Exception:
                    pass
            page.locator('input[name="email"]').first.fill(email)
            page.wait_for_timeout(random.randint(400, 900))
            page.locator('input[name="pass"]').first.fill(password)
            page.wait_for_timeout(random.randint(400, 900))
            page.locator('input[name="pass"]').first.press("Enter")
        else:
            print("no FB_EMAIL/FB_PASSWORD set: log in by hand in the Chrome window")

        deadline = time.time() + args.wait
        last = None
        while time.time() < deadline and not logged_in(context):
            if page.url != last:
                last = page.url
                print(f"waiting at: {last.split('?')[0]}", flush=True)
            page.wait_for_timeout(2000)
        ok = logged_in(context)
        page.wait_for_timeout(4000)
        print(f"final page: {page.url.split('?')[0]}")
        DATA.mkdir(exist_ok=True)
        page.screenshot(path=str(DATA / "login-result.png"))
        context.close()
    print("Logged in; session saved in .profile/" if ok else "No Facebook session; not logged in.")
    return 0 if ok else 1


# ---------------------------------------------------------------- joined

JOINED_JS = """
() => {
  const out = {};
  for (const a of document.querySelectorAll('a[href*="/groups/"]')) {
    const m = a.href.match(/\\/groups\\/([^\\/?#]+)\\/?(\\?|$)/);
    const name = a.innerText.trim().split('\\n')[0];
    if (!m || !name) continue;
    if (['feed','discover','joins','create','notifications','search'].includes(m[1])) continue;
    if (!out[m[1]] || name.length > out[m[1]].length) out[m[1]] = name;
  }
  return out;
}
"""


def cmd_joined(args) -> int:
    with sync_playwright() as p:
        context = open_context(p, headless=args.headless)
        if not logged_in(context):
            print("not logged in")
            context.close()
            return 1
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.facebook.com/groups/joins/", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        for _ in range(3):
            page.mouse.wheel(0, 1800)
            page.wait_for_timeout(1800)
        groups = page.evaluate(JOINED_JS)
        DATA.mkdir(exist_ok=True)
        page.screenshot(path=str(DATA / "joined.png"))
        context.close()
    for gid, name in groups.items():
        print(f"{gid}\t{name}")
    print(f"{len(groups)} groups")
    return 0


# ---------------------------------------------------------------- fetch

# Runs in the page: one record per post currently rendered in the feed.
POSTS_JS = """
() => {
  const feed = document.querySelector('div[role="feed"]');
  if (!feed) return [];
  const out = [];
  for (const art of feed.querySelectorAll('div[role="article"]')) {
    if (art.parentElement.closest('div[role="article"]')) continue;   // a comment
    const links = [...art.querySelectorAll('a[href]')].map(a => a.href);
    const permalink = links.find(h => /\\/groups\\/[^\\/]+\\/(posts|permalink)\\/\\d+/.test(h)) || null;
    const authorEl = art.querySelector('h2 a, h3 a, h4 a, h2 strong, h3 strong');
    const authorHref = authorEl && authorEl.closest('a') ? authorEl.closest('a').href : null;
    const msg = art.querySelector('[data-ad-comet-preview="message"], [data-ad-preview="message"]');
    const blocks = [...art.querySelectorAll('div[dir="auto"]')].map(d => d.innerText.trim()).filter(Boolean);
    out.push({
      permalink,
      author: authorEl ? authorEl.innerText.trim() : null,
      author_url: authorHref,
      text: msg ? msg.innerText.trim() : null,
      blocks: blocks.slice(0, 12),
      label: art.getAttribute('aria-labelledby') || null,
      all_text: art.innerText.slice(0, 3000),
    });
  }
  return out;
}
"""


def post_id(url: str | None) -> str | None:
    m = re.search(r"/(?:posts|permalink)/(\d+)", url or "")
    return m.group(1) if m else None


def walk_stories(node, found: dict) -> None:
    """Find post objects anywhere inside one of Facebook's own GraphQL responses."""
    if isinstance(node, dict):
        if node.get("__typename") == "Story" or ("post_id" in node and "comet_sections" in node):
            pid = node.get("post_id") or node.get("id")
            rec = found.setdefault(str(pid), {"post_id": node.get("post_id"), "id": node.get("id")})
            msg = node.get("message")
            if isinstance(msg, dict) and msg.get("text"):
                rec["text"] = msg["text"]
            actors = node.get("actors")
            if isinstance(actors, list) and actors and isinstance(actors[0], dict) and actors[0].get("name"):
                rec["author"] = actors[0].get("name")
                rec["author_id"] = actors[0].get("id")
                rec["author_url"] = actors[0].get("url")
            for k in ("url", "wwwURL", "permalink_url"):
                if isinstance(node.get(k), str) and "/groups/" in node[k]:
                    rec["url"] = node[k]
            if isinstance(node.get("creation_time"), int):
                rec["creation_time"] = node["creation_time"]
        for k, v in node.items():
            if k == "creation_time" and isinstance(v, int):
                found.setdefault("_times", []).append(v)
            walk_stories(v, found)
    elif isinstance(node, list):
        for v in node:
            walk_stories(v, found)


def cmd_fetch(args) -> int:
    g = args.group
    url = g if g.startswith("http") else f"https://www.facebook.com/groups/{g}/"
    if args.newest and "sorting_setting" not in url:
        url += ("&" if "?" in url else "?") + "sorting_setting=CHRONOLOGICAL"

    out = DATA / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-group")
    (out / "graphql").mkdir(parents=True)
    seen: dict[str, dict] = {}
    gql: dict[str, dict] = {}
    n_resp = 0

    def on_response(resp):
        nonlocal n_resp
        if "/api/graphql" not in resp.url:
            return
        try:
            body = resp.text()
        except Exception:
            return
        n_resp += 1
        name = (resp.request.headers.get("x-fb-friendly-name") or "unknown")[:60]
        (out / "graphql" / f"{n_resp:03d}-{name}.json").write_text(body)
        for line in body.split("\n"):          # a response can be several JSON documents
            try:
                walk_stories(json.loads(line), gql)
            except Exception:
                pass

    with sync_playwright() as p:
        context = open_context(p, headless=args.headless)
        signed_in = logged_in(context)
        print(f"session: {'logged in' if signed_in else 'logged out'}")
        page = context.pages[0] if context.pages else context.new_page()
        page.on("response", on_response)
        print(f"opening: {url}")
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        (out / "first.html").write_text(page.content())
        title = page.title()

        for i in range(args.scrolls + 1):
            # open truncated posts so the page holds the whole text
            for more in page.locator('div[role="feed"] div[role="button"]:text-is("See more")').all()[:6]:
                try:
                    more.click(timeout=800)
                    page.wait_for_timeout(300)
                except Exception:
                    pass
            for raw in page.evaluate(POSTS_JS):
                key = post_id(raw["permalink"]) or f"nolink:{hash((raw['author'], raw['text'] or raw['all_text'][:200]))}"
                raw["id"] = post_id(raw["permalink"])
                old = seen.get(key)
                if not old or len(raw.get("text") or "") > len(old.get("text") or ""):
                    seen[key] = raw
            page.screenshot(path=str(out / f"scroll-{i:02d}.png"))
            print(f"scroll {i}: page {len(seen)} posts, graphql {len([k for k in gql if k != '_times'])} posts, {n_resp} responses", flush=True)
            if i < args.scrolls:
                page.mouse.wheel(0, random.randint(1400, 2200))
                time.sleep(random.uniform(3.0, 6.0))

        final_url = page.url
        context.close()

    gql.pop("_times", None)
    with (out / "posts.jsonl").open("w") as f:
        for item in seen.values():
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    with (out / "graphql.jsonl").open("w") as f:
        for item in gql.values():
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    (out / "run.json").write_text(json.dumps({
        "requested_url": url, "final_url": final_url, "title": title, "logged_in": signed_in,
        "scrolls": args.scrolls, "page_posts": len(seen),
        "page_posts_with_text": sum(1 for v in seen.values() if v.get("text")),
        "graphql_posts": len(gql),
        "graphql_posts_with_text": sum(1 for v in gql.values() if v.get("text")),
        "graphql_responses": n_resp,
    }, indent=2))
    print(f"wrote {out.relative_to(ROOT)}/")
    return 0 if (seen or gql) else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    lg = sub.add_parser("login", help="log in; the session is kept in .profile/")
    lg.add_argument("--wait", type=int, default=240, help="seconds to wait for the session")
    j = sub.add_parser("joined", help="list the groups this account is in")
    j.add_argument("--headless", action="store_true")
    f = sub.add_parser("fetch", help="scroll one group's feed and save its posts")
    f.add_argument("--group", required=True, help="group URL, id or slug")
    f.add_argument("--scrolls", type=int, default=8)
    f.add_argument("--newest", action="store_true", help="sort by newest posts")
    f.add_argument("--headless", action="store_true")
    args = ap.parse_args()
    return {"login": cmd_login, "joined": cmd_joined, "fetch": cmd_fetch}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
