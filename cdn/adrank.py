"""Smart ad decisioning (rotation "smart"): hard filters first, then a context score.

Runs every time a schedule is built (title start, FAST tune), so it is plain Python with no model in
the loop. Every decision can be explained: `explain()` returns each ad's filters and score parts, which
the admin page shows in the "Why this ad?" preview.

Ad fields (all optional; an ad without them behaves as before):
  category        e.g. "drinks", "food", "auto", "tech", "education", "sweets"
  tone            "upbeat" | "energetic" | "premium" | "calm" | "nostalgic"
  targetGenres    genres the ad fits best (boost)
  excludeGenres   never next to these genres (brand safety)
  minRating       lowest audience rating it may appear with, e.g. "PG-16" for alcohol
  competitorGroup ads in the same group never share a pod (e.g. two burger chains)
  startDate / endDate  "YYYY-MM-DD" campaign flight
  goalImpressions total impressions wanted; the ad gets a pacing boost while behind
  freqCap         most impressions per viewer per day (0 = no cap)
  skipAfter       seconds before the viewer may skip (0 = not skippable)

Audience rating for the filter = the stricter of the title's rating and the viewer's parental limit,
so a kids profile never sees an alcohol ad even on an adult title.

Score = weight x (1 + context + pacing - repetition) x learned, then a weighted random draw, so the best
fits win most often but every eligible ad still gets airtime.

Skip-aware learning (phase 2). Every skip or complete of a skippable ad is a reward between 0 (skipped right
at the skip point) and 1 (watched to the end). Rewards are kept per ad, overall ("*") and per title genre,
so the picker learns e.g. that a car ad is watched through next to Sci-Fi but skipped next to Comedy.
Selection is Thompson sampling: each draw samples a watch-through rate from the ad's Beta posterior for
this context (genre counts, with the ad's overall rate as the prior), so ads with a proven rate win more
often while ads with few plays still get tried. Old evidence fades slowly (DECAY per new result), so the
picker follows changing tastes. Learning is aggregate per ad and genre, never per viewer, so it also holds
for Kids profiles. Non-skippable ads have no skip signal and keep a neutral factor of 1.
"""
import datetime
import random

import mcp_recs

RATINGS = mcp_recs.RATING_LEVELS
TONES = {                                         # which title genres each ad tone sits well next to
    "upbeat": {"Comedy", "Family", "Animation", "Adventure", "Romance"},
    "energetic": {"Action", "Adventure", "Sci-Fi", "Thriller"},
    "premium": {"Drama", "Thriller", "Crime", "Mystery", "Sci-Fi", "History"},
    "calm": {"Drama", "Romance", "Family", "Documentary"},
    "nostalgic": {"Drama", "Comedy", "Family", "Romance", "Adventure", "History"},
}
CATEGORIES = ["drinks", "alcohol", "food", "sweets", "auto", "tech", "education", "travel", "other"]
FIELDS = ("category", "tone", "targetGenres", "excludeGenres", "minRating", "competitorGroup",
          "startDate", "endDate", "goalImpressions", "freqCap", "skipAfter")


def today():
    return datetime.date.today().isoformat()


def _rank(r, default):
    return RATINGS.index(r) if r in RATINGS else default


def audience_rank(ctx):
    """Strictest of the title rating and the viewer's parental limit (index into RATINGS)."""
    ranks = []
    if ctx.get("rating") in RATINGS:
        ranks.append(RATINGS.index(ctx["rating"]))
    if ctx.get("parental") in RATINGS:
        ranks.append(RATINGS.index(ctx["parental"]))
    return min(ranks) if ranks else None


def seen_today(stats, viewer, aid):
    if not viewer:
        return 0
    return int(((stats.get("daily") or {}).get(today()) or {}).get(f"{viewer}|{aid}", 0))


def count_daily(stats, viewer, aid):
    """Record one impression for the frequency cap (keeps today and yesterday only)."""
    if not viewer or not aid:
        return
    daily = stats.setdefault("daily", {})
    d = today()
    for k in [k for k in daily if k < (datetime.date.today() - datetime.timedelta(days=1)).isoformat()]:
        del daily[k]
    day = daily.setdefault(d, {})
    key = f"{viewer}|{aid}"
    day[key] = day.get(key, 0) + 1


# ---- skip-aware learning
PRIOR_MEAN = 0.5      # watch-through rate assumed for an ad nobody has seen yet
PRIOR_N = 4           # how many results that assumption is worth (also the pull towards the ad's overall rate)
DECAY = 0.99          # each new result shrinks a bucket's older evidence by 1 %
FLOOR, SPAN = 0.25, 1.5   # learned factor = FLOOR + SPAN x rate: 0.25 (always skipped) .. 1.0 (prior) .. 1.75


def record_outcome(stats, aid, genres, reward):
    """One skip/complete of a skippable ad: add the reward to the ad's overall and genre buckets."""
    if not aid:
        return
    reward = max(0.0, min(1.0, float(reward)))
    ad = stats.setdefault("learned", {}).setdefault(aid, {})
    if "*" not in ad:                                   # first result: carry over phase-1 engagement totals
        e = (stats.get("engagement") or {}).get(aid)
        ad["*"] = [float(e[0]), float(e[1])] if e and e[1] else [0.0, 0.0]   # (called before engagement adds this one)
    for key in ["*"] + sorted({g for g in (genres or []) if g}):
        b = ad.setdefault(key, [0.0, 0.0])
        b[0] = round(max(0.0, b[0] * DECAY) + reward, 4)
        b[1] = round(max(0.0, b[1] * DECAY) + 1, 4)


def posterior(a, ctx, stats):
    """(alpha, beta, evidence, basis) of the ad's watch-through rate in this context."""
    learned = (stats.get("learned") or {}).get(a["id"]) or {}
    over = learned.get("*")
    if not over:
        e = (stats.get("engagement") or {}).get(a["id"])
        over = [float(e[0]), float(e[1])] if e and e[1] else [0.0, 0.0]
    m = (PRIOR_MEAN * PRIOR_N + over[0]) / (PRIOR_N + over[1])       # the ad's overall rate, shrunk
    genres = [g for g in (ctx.get("genres") or []) if g in learned]
    if genres:                                                        # this context's evidence
        s = sum(learned[g][0] for g in genres) / len(genres)
        n = sum(learned[g][1] for g in genres) / len(genres)
        basis = ", ".join(genres)
    else:
        s, n, basis = over[0], over[1], "all titles"
        m = PRIOR_MEAN
    alpha, beta = m * PRIOR_N + s, (1 - m) * PRIOR_N + max(0.0, n - s)
    return alpha, beta, n, basis


def learned_factor(a, ctx, stats, sample=False):
    """(factor, parts) for the score. sample=True draws from the posterior (Thompson sampling)."""
    if not int(a.get("skipAfter") or 0):
        return 1.0, {"learned": 1.0, "watchRate": None, "evidence": 0, "basis": "not skippable"}
    alpha, beta, n, basis = posterior(a, ctx, stats)
    rate = random.betavariate(alpha, beta) if sample else alpha / (alpha + beta)
    f = FLOOR + SPAN * rate
    return f, {"learned": round(f, 2), "watchRate": round(alpha / (alpha + beta), 3), "evidence": round(n, 1),
               "basis": basis}


def evaluate(a, ctx, stats, taken_groups=(), sample=False):
    """(eligible, score, parts) for one ad in this context. parts explains the decision."""
    parts = {"blocked": []}
    genres = set(ctx.get("genres") or [])
    d = today()
    if a.get("startDate") and d < a["startDate"]:
        parts["blocked"].append(f"campaign starts {a['startDate']}")
    if a.get("endDate") and d > a["endDate"]:
        parts["blocked"].append(f"campaign ended {a['endDate']}")
    aud = audience_rank(ctx)
    need = _rank(a.get("minRating"), 0)
    if need > 0 and (aud is None or aud < need):
        parts["blocked"].append(f"needs {a['minRating']}+ audience")
    bad = genres & set(a.get("excludeGenres") or [])
    if bad:
        parts["blocked"].append("not next to " + ", ".join(sorted(bad)))
    seen = seen_today(stats, ctx.get("viewer"), a["id"])
    cap = int(a.get("freqCap") or 0)
    if cap and seen >= cap:
        parts["blocked"].append(f"frequency cap {cap}/day reached")
    grp = (a.get("competitorGroup") or "").strip().lower()
    if grp and grp in taken_groups:
        parts["blocked"].append(f"competitor already in this break ({grp})")

    # ---- score
    target = set(a.get("targetGenres") or [])
    if target and genres:
        ctx_fit = 1.5 * len(target & genres) / len(target)
    else:
        ctx_fit = 0.4                                   # neutral when either side has no genres
    tone = TONES.get(a.get("tone") or "")
    tone_fit = (0.5 if genres & tone else -0.2) if tone and genres else 0.0
    goal = int(a.get("goalImpressions") or 0)
    pacing = 0.0
    if goal:
        done = int((stats.get("impressions") or {}).get(a["id"], 0))
        pacing = max(0.0, min(1.0, 1 - done / goal))   # up to +1 while far behind its goal
    repetition = 0.35 * seen
    weight = max(1, int(a.get("weight", 1) or 1))
    learn, lparts = learned_factor(a, ctx, stats, sample)
    score = max(0.05, weight * (1 + ctx_fit + tone_fit + pacing - repetition) * learn)
    parts.update(lparts)
    parts.update({"context": round(ctx_fit, 2), "tone": round(tone_fit, 2), "pacing": round(pacing, 2),
                  "repetition": round(-repetition, 2), "weight": weight, "seenToday": seen})
    return not parts["blocked"], round(score, 3), parts


def pick(pool, n, ctx, stats, exclude=()):
    """Choose up to n ads for one pod. If the filters leave fewer eligible ads, the pod is shorter (or
    empty): an ad that breaks a safety rule or a cap is never used to fill it."""
    chosen, groups = [], set()
    for _ in range(n):
        cands = []
        for a in pool:
            if a in chosen or a["id"] in exclude:
                continue
            ok, score, _ = evaluate(a, ctx, stats, groups, sample=True)
            if ok:
                cands.append((a, score))
        if not cands:
            break
        a = random.choices([c[0] for c in cands], weights=[c[1] for c in cands], k=1)[0]
        chosen.append(a)
        g = (a.get("competitorGroup") or "").strip().lower()
        if g:
            groups.add(g)
    return chosen


def explain(pool, ctx, stats):
    """Every ad with its eligibility, score and share of the draw, best first. Uses the posterior mean
    rate, so the shares are the expected chances (each real draw samples around them)."""
    rows = []
    for a in pool:
        ok, score, parts = evaluate(a, ctx, stats)
        rows.append({"id": a["id"], "name": a.get("name", ""), "eligible": ok, "score": score if ok else 0, **parts})
    total = sum(r["score"] for r in rows) or 1
    for r in rows:
        r["share"] = round(100 * r["score"] / total, 1)
    rows.sort(key=lambda r: (-r["eligible"], -r["score"]))
    return rows


def clean(body):
    """Normalise the targeting fields an admin form sends."""
    out = {}
    for k in ("category", "tone", "minRating", "competitorGroup", "startDate", "endDate"):
        if k in body:
            out[k] = str(body.get(k) or "").strip()
    for k in ("targetGenres", "excludeGenres"):
        if k in body:
            v = body.get(k) or []
            if isinstance(v, str):
                v = v.split(",")
            out[k] = [g.strip() for g in v if str(g).strip()]
    for k in ("goalImpressions", "freqCap"):
        if k in body:
            out[k] = max(0, int(float(body.get(k) or 0)))
    if "kidsSafe" in body:
        out["kidsSafe"] = bool(body.get("kidsSafe"))
    if "skipAfter" in body:
        out["skipAfter"] = max(0, min(60, int(float(body.get("skipAfter") or 0))))
    return out
