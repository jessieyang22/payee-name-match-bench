"""Score one name pair with every matcher.

Usage: python3 -m bench.check "AR KLEAN LLC" "CRISP CLEANERS"
The IDF matchers need a corpus; if data/dcwp_premises.csv exists it is used,
otherwise they fall back to equal word weights.
"""
import csv
import os
import sys

from bench import match


def main(a, b, corpus_path="data/dcwp_premises.csv"):
    corpus = []
    if os.path.exists(corpus_path):
        with open(corpus_path, newline="") as f:
            for r in csv.DictReader(f):
                corpus += [r["business_name"], r["dba_trade_name"]]
    print(f"normalized: {match.normalize(a)!r} vs {match.normalize(b)!r}")
    fns = {
        "exact": match.exact, "normalized_exact": match.normalized_exact,
        "jaro_winkler": match.jaro_winkler, "token_sort": match.token_sort,
        "token_containment": match.token_containment,
        "idf_containment": match.IdfContainment(corpus), "acronym": match.acronym,
        "combined_idf_plus_acronym": match.Combined(corpus),
    }
    for k, fn in fns.items():
        print(f"{k:28s} {fn(a, b):.2f}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
