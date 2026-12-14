"""Benchmark business name matchers on real NYC legal name / trade name pairs.

Scenario: a business bank account is opened in the legal name
("AR KLEAN LLC"). A payer or AP team only knows the trade name on the
invoice ("CRISP CLEANERS") and sends that as the account holder name. Does a
name matcher say yes? And how often does it also say yes to the wrong
business?

Usage: python3 -m bench.evaluate data/dcwp_premises.csv results/
"""
import csv
import json
import os
import random
import sys
from collections import Counter, defaultdict

from bench import match

THRESHOLDS = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
ENTITY_RE = (" LLC", " INC", " CORP", " CORPORATION", " LTD", " CO.", " L.L.C", " INC.")
SEED = 7


def load(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def is_entity(name):
    """True when the legal name carries a legal-form suffix, i.e. it is a
    company rather than a sole proprietor's personal name."""
    u = " " + name.upper().replace(",", " ")
    return any(u.rstrip().endswith(s.strip()) or (s + " ") in (u + " ") for s in ENTITY_RE)


def build_pairs(rows):
    pos, seen = [], set()
    for r in rows:
        legal, dba = r["business_name"], r["dba_trade_name"]
        if not legal or not dba or match.is_placeholder(dba):
            continue
        key = (match.normalize(legal), dba.strip().upper())
        if key in seen:  # same business licensed at several sites
            continue
        seen.add(key)
        pos.append({"legal": legal, "dba": dba, "cat": r["business_category"],
                    "entity": match.normalize(legal)})
    return pos


def shared_trade_names(pos):
    """Trade names used by two or more different legal entities."""
    by_dba = defaultdict(set)
    for p in pos:
        nd = match.normalize(p["dba"])
        if nd:
            by_dba[nd].add(p["entity"])
    return {d: len(e) for d, e in by_dba.items() if len(e) >= 2}


def build_negatives(pos, rng):
    """Two negative sets, each pairing a legal name with another business's
    trade name. Pairs whose trade name is also used by the true owner's
    entity are excluded so no negative is secretly a positive.
      random: any other business.
      hard:   another business in the same category whose trade name shares
              at least one word with this legal name."""
    owners = defaultdict(set)
    for p in pos:
        owners[match.normalize(p["dba"])].add(p["entity"])
    by_cat = defaultdict(list)
    for p in pos:
        by_cat[p["cat"]].append(p)
    word_index = defaultdict(list)
    for i, p in enumerate(pos):
        for t in set(match.tokens(p["dba"])):
            word_index[t].append(i)

    def ok(legal_p, other):
        return legal_p["entity"] not in owners[match.normalize(other["dba"])]

    rand, hard = [], []
    for p in pos:
        for _ in range(20):
            o = pos[rng.randrange(len(pos))]
            if ok(p, o):
                rand.append({"legal": p["legal"], "dba": o["dba"], "cat": p["cat"]})
                break
        cands = set()
        for t in set(match.tokens(p["legal"])):
            if len(word_index[t]) < 2000:  # skip words in nearly every name
                cands.update(word_index[t])
        cands = [pos[i] for i in cands if pos[i]["cat"] == p["cat"] and ok(p, pos[i])]
        if cands:
            o = rng.choice(cands)
            hard.append({"legal": p["legal"], "dba": o["dba"], "cat": p["cat"]})
    return rand, hard


def auc(pos_scores, neg_scores):
    """Probability a random positive outscores a random negative (ties = 0.5)."""
    allv = sorted([(s, 1) for s in pos_scores] + [(s, 0) for s in neg_scores])
    rank_sum, i, n = 0.0, 0, len(allv)
    while i < n:
        j = i
        while j < n and allv[j][0] == allv[i][0]:
            j += 1
        avg = (i + j + 1) / 2
        rank_sum += avg * sum(1 for k in range(i, j) if allv[k][1] == 1)
        i = j
    P, N = len(pos_scores), len(neg_scores)
    return (rank_sum - P * (P + 1) / 2) / (P * N)


def classify(p):
    a, b = p["legal"].strip().upper(), p["dba"].strip().upper()
    if a == b:
        return "identical_raw"
    if match.normalize(a) == match.normalize(b):
        return "identical_after_normalizing"
    ta, tb = set(match.tokens(a)), set(match.tokens(b))
    if ta & tb:
        return "share_a_word"
    return "share_no_word"


def main(src, outdir):
    rng = random.Random(SEED)
    rows = load(src)
    pos = build_pairs(rows)
    rand_neg, hard_neg = build_negatives(pos, rng)
    acr_rescued = sum(1 for p in pos if match.acronym(p["dba"], p["legal"]) == 1.0)
    corpus = [r["business_name"] for r in rows if r["business_name"]] + \
             [r["dba_trade_name"] for r in rows if r["dba_trade_name"]]
    matchers = {
        "exact": match.exact,
        "normalized_exact": match.normalized_exact,
        "jaro_winkler": match.jaro_winkler,
        "token_sort": match.token_sort,
        "token_containment": match.token_containment,
        "idf_containment": match.IdfContainment(corpus),
        "acronym": match.acronym,
        "combined_idf_plus_acronym": match.Combined(corpus),
    }

    classes = Counter(classify(p) for p in pos)
    shared = shared_trade_names(pos)
    pos_on_shared = sum(1 for p in pos if match.normalize(p["dba"]) in shared)
    ent_pos = [p for p in pos if is_entity(p["legal"])]

    summary = {
        "source": "NYC DCWP Legally Operating Businesses (w7w3-xahh), premises licenses",
        "rows_pulled": len(rows),
        "positive_pairs": len(pos),
        "positive_pairs_entity_suffix": len(ent_pos),
        "random_negatives": len(rand_neg),
        "hard_negatives": len(hard_neg),
        "pair_classes": {k: [v, round(100 * v / len(pos), 1)] for k, v in classes.most_common()},
        "pairs_rescued_by_acronym_rule": [acr_rescued, round(100 * acr_rescued / len(pos), 1)],
        "trade_names_used_by_2plus_entities": len(shared),
        "positive_pairs_whose_trade_name_is_shared": [pos_on_shared, round(100 * pos_on_shared / len(pos), 1)],
        "top_shared_trade_names": sorted(shared.items(), key=lambda x: -x[1])[:15],
        "matchers": {},
    }

    curve_rows = []
    for name, fn in matchers.items():
        ps = [fn(p["dba"], p["legal"]) for p in pos]
        rs = [fn(p["dba"], p["legal"]) for p in rand_neg]
        hs = [fn(p["dba"], p["legal"]) for p in hard_neg]
        # AUC is reported against random negatives only. Hard negatives are
        # chosen to share a word with the legal name, so an AUC against them
        # would mostly measure how they were built.
        m = {"auc_vs_random": round(auc(ps, rs), 3), "by_threshold": {}}
        for t in THRESHOLDS:
            tp = sum(s >= t for s in ps) / len(ps)
            fr = sum(s >= t for s in rs) / len(rs)
            fh = sum(s >= t for s in hs) / len(hs)
            m["by_threshold"][str(t)] = {"true_pair_pass_pct": round(100 * tp, 1),
                                         "random_wrong_pass_pct": round(100 * fr, 2),
                                         "hard_wrong_pass_pct": round(100 * fh, 2)}
            curve_rows.append([name, t, round(100 * tp, 1), round(100 * fr, 2), round(100 * fh, 2)])
        summary["matchers"][name] = m

    # Category view at the 0.80 line, using the combined matcher.
    best = "combined_idf_plus_acronym"
    fn = matchers[best]
    cat_n, cat_pass, cat_noword = Counter(), Counter(), Counter()
    for p in pos:
        cat_n[p["cat"]] += 1
        cat_pass[p["cat"]] += fn(p["dba"], p["legal"]) >= 0.8
        cat_noword[p["cat"]] += classify(p) == "share_no_word"
    cats = []
    for c, n in cat_n.most_common():
        if n >= 100:
            cats.append([c, n, round(100 * cat_pass[c] / n, 1), round(100 * cat_noword[c] / n, 1)])
    summary["category_matcher"] = best
    summary["categories_100plus"] = cats

    # A few illustrative pairs, companies only (no sole-proprietor personal names).
    ex = defaultdict(list)
    rng2 = random.Random(SEED)
    for p in rng2.sample(ent_pos, len(ent_pos)):
        c = classify(p)
        if len(ex[c]) < 5:
            ex[c].append([p["legal"], p["dba"], p["cat"], round(fn(p["dba"], p["legal"]), 2)])
    summary["examples_company_pairs"] = ex

    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    with open(os.path.join(outdir, "threshold_curves.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["matcher", "threshold", "true_pair_pass_pct", "random_wrong_pass_pct", "hard_wrong_pass_pct"])
        w.writerows(curve_rows)
    with open(os.path.join(outdir, "categories.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["category", "pairs", f"{best}_pass_pct_at_0.80", "share_no_word_pct"])
        w.writerows(cats)
    return summary


if __name__ == "__main__":
    s = main(sys.argv[1] if len(sys.argv) > 1 else "data/dcwp_premises.csv",
             sys.argv[2] if len(sys.argv) > 2 else "results")
    print(json.dumps({k: v for k, v in s.items() if k not in ("examples_company_pairs",)}, indent=1))
