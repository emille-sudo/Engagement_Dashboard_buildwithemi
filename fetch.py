#!/usr/bin/env python3
"""
Fetch Instagram reel data for the Reel Performance dashboard.

Usage:
    python3 fetch.py            # pull live data using the token in .env
    python3 fetch.py --check    # only test the token and show which metrics work
    python3 fetch.py --sample   # write made-up sample data (no token needed)

Writes data/data.js, which dashboard.html reads. Uses only the Python
standard library, so there is nothing to install.

Your token is read from .env and is never printed.
"""

import json
import os
import random
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
CACHE_FILE = os.path.join(DATA_DIR, "cache.json")
OUT_FILE = os.path.join(DATA_DIR, "data.js")

# Metrics we try to read for each reel. Meta renames these now and then; any
# the API refuses are skipped automatically and remembered in the cache.
WANTED_METRICS = [
    "views", "likes", "comments", "shares", "saved", "follows",
    "reach", "total_interactions", "ig_reels_avg_watch_time",
]

# How often to re-read insights for a reel, by its age.
FRESH_DAYS = 30          # reels newer than this: refresh every run
STALE_REFRESH_DAYS = 7   # older reels: refresh at most once a week


# ---------------------------------------------------------------- config ---

def load_env():
    env = {}
    path = os.path.join(HERE, ".env")
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("IG_ACCESS_TOKEN", "IG_USER_ID", "GRAPH_VERSION"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


class GraphError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class Graph:
    def __init__(self, token, version):
        self.token = token
        self.version = version
        self.host = "graph.facebook.com"
        self.calls = 0

    def get(self, path, params=None, host=None, full_url=None):
        if full_url:
            # Pagination links already contain the token; keep them as given.
            url = full_url
        else:
            q = dict(params or {})
            q["access_token"] = self.token
            url = f"https://{host or self.host}/{self.version}/{path.lstrip('/')}?{urllib.parse.urlencode(q)}"
        self.calls += 1
        req = urllib.request.Request(url, headers={"User-Agent": "reel-dashboard/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                err = json.load(e).get("error", {})
            except Exception:
                err = {}
            raise GraphError(err.get("message") or f"HTTP {e.code}", err.get("code")) from None
        except urllib.error.URLError as e:
            raise GraphError(f"Network problem: {e.reason}") from None


# ------------------------------------------------------------- account ---

def find_account(g, env):
    """Work out which host and Instagram user id this token works with."""
    user_id = env.get("IG_USER_ID", "").strip()
    fields = "id,username,followers_count,media_count"
    tried = []

    if user_id:
        for host in ("graph.facebook.com", "graph.instagram.com"):
            try:
                acct = g.get(user_id, {"fields": fields}, host=host)
                g.host = host
                return acct
            except GraphError as e:
                tried.append(f"{host}: {e}")
    else:
        # Token from "Instagram login": /me is the Instagram account itself.
        try:
            me = g.get("me", {"fields": "user_id,username"}, host="graph.instagram.com")
            g.host = "graph.instagram.com"
            return g.get(me.get("user_id") or me["id"], {"fields": fields})
        except GraphError as e:
            tried.append(f"graph.instagram.com/me: {e}")
        # Token from Facebook/business login: find the linked Instagram account.
        try:
            pages = g.get("me/accounts", {"fields": "instagram_business_account{id,username}"},
                          host="graph.facebook.com")
            for p in pages.get("data", []):
                iba = p.get("instagram_business_account")
                if iba:
                    g.host = "graph.facebook.com"
                    return g.get(iba["id"], {"fields": fields})
            tried.append("graph.facebook.com/me/accounts: no linked Instagram account found")
        except GraphError as e:
            tried.append(f"graph.facebook.com/me/accounts: {e}")

    msg = "Could not reach your Instagram account with this token.\n  " + "\n  ".join(tried)
    if not user_id:
        msg += ("\n\nTip: add your Instagram account ID to .env as IG_USER_ID=... "
                "(it's the long number shown under your username on the "
                "'Generate access tokens' screen).")
    raise GraphError(msg)


# --------------------------------------------------------------- media ---

def list_reels(g, user_id):
    fields = ("id,caption,media_type,media_product_type,timestamp,permalink,"
              "like_count,comments_count,media_url,thumbnail_url")
    out = []
    page = g.get(f"{user_id}/media", {"fields": fields, "limit": 50})
    while True:
        out.extend(page.get("data", []))
        nxt = page.get("paging", {}).get("next")
        if not nxt or len(out) >= 1000:
            break
        page = g.get(None, full_url=nxt)
    reels = [m for m in out if m.get("media_product_type") == "REELS"]
    if not reels:  # older accounts may not tag product type
        reels = [m for m in out if m.get("media_type") == "VIDEO"]
    return reels


def fetch_insights(g, media_id, cache):
    """Return {metric: value}. Learns which metrics the API refuses."""
    unsupported = set(cache.setdefault("unsupported_metrics", []))
    metrics = [m for m in WANTED_METRICS if m not in unsupported]
    if not metrics:
        return {}

    def parse(resp):
        vals = {}
        for item in resp.get("data", []):
            v = item.get("values", [{}])[0].get("value")
            if v is None:
                v = item.get("total_value", {}).get("value")
            if isinstance(v, (int, float)):
                vals[item["name"]] = v
        return vals

    try:
        return parse(g.get(f"{media_id}/insights", {"metric": ",".join(metrics)}))
    except GraphError as e:
        if e.code in (4, 17, 32, 613):  # rate limited
            raise
    # Something in the list was refused: try one at a time to find out what.
    vals = {}
    for m in metrics:
        try:
            vals.update(parse(g.get(f"{media_id}/insights", {"metric": m})))
        except GraphError as e:
            if e.code in (4, 17, 32, 613):
                raise
            msg = str(e).lower()
            if "permission" in msg or "authoriz" in msg:
                cache.setdefault("permission_errors", {})[m] = str(e)
            unsupported.add(m)
    cache["unsupported_metrics"] = sorted(unsupported)
    return vals


# ------------------------------------------------------------ duration ---

def _find_mvhd(buf):
    """Walk MP4 boxes looking for moov/mvhd; return duration in seconds."""
    def walk(start, end):
        i = start
        while i + 8 <= end:
            size, kind = struct.unpack(">I4s", buf[i:i + 8])
            header = 8
            if size == 1:
                if i + 16 > end:
                    return None
                size = struct.unpack(">Q", buf[i + 8:i + 16])[0]
                header = 16
            elif size == 0:
                size = end - i
            if size < header:
                return None
            if kind == b"moov":
                return walk(i + header, min(i + size, end))
            if kind == b"mvhd":
                body = buf[i + header:i + size]
                if len(body) < 20:
                    return None
                if body[0] == 1:
                    timescale, duration = struct.unpack(">IQ", body[20:32])
                else:
                    timescale, duration = struct.unpack(">II", body[12:20])
                return duration / timescale if timescale else None
            i += size
        return None
    return walk(0, len(buf))


def video_duration(url):
    """Read a reel's length from its video file header."""
    if not url:
        return None
    headers = {"User-Agent": "reel-dashboard/1.0"}
    try:
        # Most reels keep the header at the front, so the first 1 MB is enough.
        req = urllib.request.Request(url, headers={**headers, "Range": "bytes=0-1048575"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = _find_mvhd(r.read())
        if d:
            return round(d, 1)
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
            d = _find_mvhd(r.read())
        return round(d, 1) if d else None
    except Exception:
        return None


# ---------------------------------------------------------------- main ---

def load_cache():
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE) as f:
            return json.load(f)
    return {"posts": {}}


def save(cache, payload):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=1)
    tmp = OUT_FILE + ".tmp"
    with open(tmp, "w") as f:
        f.write("// Generated by fetch.py - do not edit.\n")
        f.write("window.IG_DATA = " + json.dumps(payload) + ";\n")
    os.replace(tmp, OUT_FILE)


def parse_ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")


def run(check_only=False):
    env = load_env()
    token = env.get("IG_ACCESS_TOKEN", "")
    if not token or token == "paste-your-token-here":
        sys.exit("No token found. Put IG_ACCESS_TOKEN=... in the .env file (see SETUP.md).")

    g = Graph(token, env.get("GRAPH_VERSION", "v24.0"))
    cache = load_cache()
    # Re-test every metric each run, so ones that start working (e.g. after a
    # permission is added) are picked up. Only the first reel pays for the test.
    cache["unsupported_metrics"] = []
    cache["permission_errors"] = {}

    try:
        acct = find_account(g, env)
    except GraphError as e:
        sys.exit(f"✗ {e}")
    print(f"✓ Connected to @{acct.get('username')} via {g.host} "
          f"({acct.get('followers_count', '?')} followers, {acct.get('media_count', '?')} posts)")

    try:
        reels = list_reels(g, acct["id"])
    except GraphError as e:
        sys.exit(f"✗ Could not list your posts: {e}")
    print(f"✓ Found {len(reels)} reels")

    if check_only:
        if reels:
            cache["unsupported_metrics"] = []
            vals = fetch_insights(g, reels[0]["id"], cache)
            print(f"✓ Insights on your latest reel: {', '.join(sorted(vals)) or 'none'}")
            missing = cache.get("unsupported_metrics", [])
            if missing:
                print(f"  Not available: {', '.join(missing)}")
            for m, err in cache.get("permission_errors", {}).items():
                print(f"  ! {m}: {err}")
        return

    now = datetime.now(timezone.utc)
    posts = cache.setdefault("posts", {})
    rate_limited = False

    for i, m in enumerate(reels, 1):
        p = posts.setdefault(m["id"], {})
        p.update({
            "id": m["id"],
            "timestamp": m["timestamp"],
            "caption": m.get("caption") or "",
            "permalink": m.get("permalink"),
            "thumbnail": m.get("thumbnail_url"),
            "likes_basic": m.get("like_count"),
            "comments_basic": m.get("comments_count"),
        })

        age = now - parse_ts(m["timestamp"])
        last = p.get("insights_at")
        due = (not last or age < timedelta(days=FRESH_DAYS) or
               now - datetime.fromisoformat(last) > timedelta(days=STALE_REFRESH_DAYS))
        if due and not rate_limited:
            try:
                p["insights"] = fetch_insights(g, m["id"], cache)
                p["insights_at"] = now.isoformat()
            except GraphError as e:
                print(f"! Rate limit reached after {g.calls} calls; keeping older numbers for the rest. ({e})")
                rate_limited = True

        if p.get("duration") is None and not p.get("duration_failed"):
            d = video_duration(m.get("media_url"))
            if d:
                p["duration"] = d
            else:
                p["duration_failed"] = True

        print(f"\r  processed {i}/{len(reels)}", end="", flush=True)
    print()

    current = {m["id"] for m in reels}
    rows = []
    for pid in sorted(current, key=lambda k: posts[k]["timestamp"]):
        p = posts[pid]
        ins = p.get("insights", {})
        rows.append({
            "id": pid,
            "timestamp": p["timestamp"],
            "permalink": p.get("permalink"),
            "caption_words": len(p["caption"].split()),
            "caption_preview": p["caption"][:80],
            "duration": p.get("duration"),
            "views": ins.get("views"),
            "likes": ins.get("likes", p.get("likes_basic")),
            "comments": ins.get("comments", p.get("comments_basic")),
            "shares": ins.get("shares"),
            "saves": ins.get("saved"),
            "follows": ins.get("follows"),
            "reach": ins.get("reach"),
        })

    payload = {
        "sample": False,
        "username": acct.get("username"),
        "followers": acct.get("followers_count"),
        "updated": now.isoformat(),
        "unavailable_metrics": cache.get("unsupported_metrics", []),
        "reels": rows,
    }
    save(cache, payload)
    with_dur = sum(1 for r in rows if r["duration"])
    print(f"✓ Saved {len(rows)} reels ({with_dur} with duration) using {g.calls} API calls")
    if cache.get("unsupported_metrics"):
        print(f"  Metrics Instagram didn't provide: {', '.join(cache['unsupported_metrics'])}")


def sample():
    random.seed(7)
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    rows = []
    for i in range(68):
        ts = now - timedelta(days=random.uniform(0, 48), hours=random.randint(0, 23))
        local_hour = ts.astimezone().hour
        dur = round(random.choice([random.uniform(4, 20), random.uniform(4, 20), random.uniform(20, 55)]), 1)
        words = int(random.lognormvariate(2.7, 0.55))
        boost = 1 + 0.5 * (local_hour >= 18) - 0.4 * (6 <= local_hour <= 9)
        boost *= 1.3 if 9 <= dur <= 22 else 0.8
        views = int(random.lognormvariate(7.4, 0.6) * boost)
        if i in (11, 40):
            views *= 12  # a couple of viral outliers
        rows.append({
            "id": f"sample{i}",
            "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%S+0000"),
            "permalink": None,
            "caption_words": max(1, words),
            "caption_preview": "Sample caption",
            "duration": dur,
            "views": views,
            "likes": int(views * random.uniform(0.03, 0.08)),
            "comments": int(views * random.uniform(0.002, 0.01)),
            "shares": int(views * random.uniform(0.002, 0.015)),
            "saves": int(views * random.uniform(0.003, 0.02)),
            "follows": int(views * random.uniform(0, 0.0012)),
            "reach": int(views * 0.8),
        })
    rows.sort(key=lambda r: r["timestamp"])
    payload = {"sample": True, "username": "your_account", "followers": None,
               "updated": now.isoformat(), "unavailable_metrics": [], "reels": rows}
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(OUT_FILE, "w") as f:
        f.write("// SAMPLE DATA generated by fetch.py --sample\n")
        f.write("window.IG_DATA = " + json.dumps(payload) + ";\n")
    print(f"✓ Wrote sample data for {len(rows)} made-up reels to data/data.js")


if __name__ == "__main__":
    if "--sample" in sys.argv:
        sample()
    else:
        run(check_only="--check" in sys.argv)
