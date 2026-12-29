# overheard

Finds people complaining about a competitor's product in online groups and
turns each complaint into a lead.

## Pipeline

1. **Listen**: read posts and comments in the groups where a competitor's
   customers talk.
2. **Score**: label each post, and keep the ones that name a missing feature or
   a reason to switch.
3. **Enrich**: find the poster's business, email and phone.
4. **Build**: make a demo of the requested feature on the seller's own product.
5. **Reach out**: send a message that cites the post and links the demo.

## Status

Proof of concept for step 1, on Facebook Marketplace: `poc/marketplace.py`
drives the installed Google Chrome through Playwright and saves the listings it
sees.

```sh
uv sync
uv run poc/marketplace.py fetch --query couch --city nyc --headless
uv run poc/marketplace.py login     # log in by hand once; session kept in .profile/
uv run poc/marketplace.py fetch --query couch --scrolls 10
```

Each run writes `data/<timestamp>/`: `listings.jsonl` (id, url, price, title,
location, image), `run.json`, and a screenshot per scroll.

Result on 2026-12-29, logged out: 44 listings for "couch" in New York, then a
login wall that cannot be closed stops further scrolling. Going past it, and
reading groups at all, needs a logged-in session.

`.profile/` holds the Facebook session and `data/` holds what was collected.
Both are ignored by git. Facebook's terms forbid automated collection, so the
account used can be disabled.
