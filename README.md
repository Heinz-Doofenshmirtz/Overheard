# overheard

Finds people complaining about a competitor's product in online groups and
turns each complaint into a lead.

## How it works

One product is deployed per customer. The customer is a software company (the
seller) with a named competitor whose users gather in online groups.

```
   SOURCES                         where a competitor's customers talk
   ├─ Facebook Marketplace         [built: proof of concept only]
   ├─ Facebook groups              [planned: needs login + membership]
   └─ Reddit · X · review sites    [planned: no login needed]
            │
            ▼
   1 READER ── a real Chrome with its own profile (.profile/)
            │   scrolls slowly, saves text + one screenshot per scroll
            ▼
   2 STORE ─── every post and comment once, by id (SQLite)
            │
            ▼
   3 SCORER ── a cheap model labels each post:
            │   competitor named? missing feature? reason to switch? score 0-10
            ▼
   4 ENRICHER ─ poster's name -> business, site, email, phone
            │
            ├──────────────────────────┐
            ▼                          ▼
   5 DEMO BUILDER                6 MESSAGE DRAFTER
     an agent builds the asked-    cites the post, links the demo
     for feature on the seller's   (or goes without one)
     own code, records a video
            └────────────┬─────────────┘
                         ▼
   7 REVIEW QUEUE ── a person approves, edits or drops each message
                         │
                         ▼
   8 SENDER ── email first; Facebook and LinkedIn messages sent by hand
                         │
                         ▼
   9 LEDGER ── replies, booked calls, leads delivered, what is owed
```

## Features

| # | Feature | What it does | Needs | Status |
|---|---|---|---|---|
| 1a | Marketplace reader | Reads listing cards from a search | Chrome | Built, logged out only |
| 1b | Login session | Log in by hand once, session kept on disk | a Facebook account | Built; this profile has no session yet |
| 1c | Group reader | Reads posts and comments in a group | 1b, group membership | `poc/groups.py` written, not yet run; method proven by hand (below) |
| 1d | Screenshot reader | A vision model reads the screenshot when the page layout changes | 1a or 1c | Not built |
| 1e | Other sources | Reddit, X, review sites | none | Not built |
| 2 | Store | Keeps each post once, with when it was seen | 1 | Not built (files only) |
| 3 | Scorer | Labels and scores posts | 2 | Not built |
| 4 | Enricher | Finds the poster's business and contact details | 3, an enrichment service | Not built |
| 5 | Demo builder | Builds the requested feature and a video of it | 3, the seller's code base | Not built |
| 6 | Message drafter | Writes the outreach message | 3, 4 (5 optional) | Not built |
| 7 | Review queue | A person approves each message | 6 | Not built |
| 8 | Sender | Sends approved email | 7 | Not built |
| 9 | Ledger | Tracks replies and leads delivered, for per-lead billing | 8 | Not built |
| 10 | Always-on runner | Keeps the reader going on a spare machine | 1, 2 | Not built |

### What depends on what

```
 1a Marketplace reader ─┐
 1b Login ── 1c Group reader ─┼─► 2 Store ─► 3 Scorer ─┬─► 4 Enricher ─┐
 1e Other sources ────────────┘        ▲                │               ├─► 6 Drafter ─► 7 Review ─► 8 Sender ─► 9 Ledger
 1d Screenshot reader (fallback for 1a, 1c)             └─► 5 Demo ─────┘
 10 Runner (keeps 1 and 2 going)
```

The shortest path to something a customer can use is 1e or 1c, then 2, 3, 6
and 7: scored complaints with a drafted message, sent by hand. The enricher,
the demo builder and the ledger each add value on top and none of them blocks
that first version.

## Limits

What the proof of concept showed:

- Logged out, a Marketplace search stops at about 44 listings; a login wall
  with no close button covers the page after two scrolls.
- Marketplace listings are things for sale, not complaints. The proof of
  concept shows the reading method works; it does not produce a single lead.
- The reader finds listings by the page's link pattern. When Facebook changes
  its pages, it breaks until fixed. That is what the screenshot reader is for.

What is known before building:

- Facebook's terms forbid automated collection, logged in or out. The account
  used can be disabled, and accounts sharing a machine can be disabled
  together. Use an account nobody depends on.
- A group can only be read by a member. Private groups need an admin to let
  the account in, and many competitor groups are run by the competitor.
- Most groups ban soliciting. A message that cites someone's post in a private
  group can read as surveillance; this is why a person reviews every message.
- Automated Facebook messages are the fastest way to lose the account, so the
  sender covers email only.
- The demo builder needs the seller's code base and design system. It is
  set-up work per customer, not something that ships once.
- Enrichment starts from a Facebook display name. How often that resolves to
  the right business is unknown.
- The reader needs a machine that stays awake with Chrome open.
- Cold email falls under CAN-SPAM (real sender, postal address, opt-out), and
  contact details of people are personal data.

Not measured yet: complaints per group per week, how many score as real leads,
match rate of the enricher, reply rate, and what a seller will pay per lead.

## First group read, 2026-12-30

One seller's case, by hand: competitors ServiceTitan, Housecall Pro and Jobber.
Read through a logged-in Chrome, from the rendered page, without joining
anything and without sending anything.

- Searching the three names finds their user groups. The large ones are all
  private (11K to 36K members); the public ones are small (under 1K).
- One public Housecall Pro group, six scrolls: 21 posts with their visible
  comments. Scored by hand: 9 complaints or signs of switching, 8 how-to
  questions, 4 vendors. Three of the nine ask for a feature that could be
  built as a demo.
- Other vendors already reply in those comments.

Not shown yet: `poc/groups.py` running in its own profile, a model doing the
scoring, enrichment, and any private group.

## Running the proof of concept

The reader, on Facebook Marketplace: `poc/marketplace.py`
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
