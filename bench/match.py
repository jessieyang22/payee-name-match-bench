"""Business name normalization and five name matchers.

Every matcher takes two raw names and returns a score in [0, 1], the same
scale as an account-intelligence `name_match_score`.
"""
import math
import re
from collections import Counter
from difflib import SequenceMatcher

# Legal-form words. Removing them is the first thing any business matcher does.
ENTITY_WORDS = {
    "LLC", "L L C", "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY",
    "LTD", "LIMITED", "LP", "LLP", "PLLC", "PC", "PA", "NA", "DBA", "THE",
}
SYNONYMS = {"&": " AND ", "+": " AND "}
ABBREV = {
    "ST": "STREET", "AVE": "AVENUE", "INTL": "INTERNATIONAL", "SVC": "SERVICE",
    "SVCS": "SERVICES", "MGMT": "MANAGEMENT", "BROS": "BROTHERS", "CTR": "CENTER",
    "NY": "NEW YORK", "NYC": "NEW YORK CITY", "GROC": "GROCERY", "MKT": "MARKET",
}


def normalize(name: str) -> str:
    s = (name or "").upper()
    for k, v in SYNONYMS.items():
        s = s.replace(k, v)
    s = s.replace("L.L.C", "LLC").replace("'", "")
    s = re.sub(r"#\s*\d+", " ", s)          # store numbers: "FAMILY DOLLAR #31640"
    s = re.sub(r"\b\d{3,}\b", " ", s)        # long numbers: "T-MOBILE 4110"
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    toks = []
    for t in s.split():
        t = ABBREV.get(t, t)
        toks.extend(t.split())
    toks = [t for t in toks if t not in ENTITY_WORDS]
    return " ".join(toks)


PLACEHOLDERS = {"", "NA", "N A", "NONE", "SAME", "NOT APPLICABLE", "N/A"}


def is_placeholder(name: str) -> bool:
    return normalize(name) in PLACEHOLDERS


def tokens(name: str) -> list:
    return normalize(name).split()


def exact(a, b):
    return 1.0 if (a or "").strip().upper() == (b or "").strip().upper() else 0.0


def normalized_exact(a, b):
    na, nb = normalize(a), normalize(b)
    return 1.0 if na and na == nb else 0.0


def jaro_winkler(a, b, p=0.1):
    s1, s2 = normalize(a), normalize(b)
    if not s1 or not s2:
        return 0.0
    if s1 == s2:
        return 1.0
    window = max(len(s1), len(s2)) // 2 - 1
    m1, m2 = [False] * len(s1), [False] * len(s2)
    matches = 0
    for i, c in enumerate(s1):
        lo, hi = max(0, i - window), min(len(s2), i + window + 1)
        for j in range(lo, hi):
            if not m2[j] and s2[j] == c:
                m1[i] = m2[j] = True
                matches += 1
                break
    if matches == 0:
        return 0.0
    t, k = 0, 0
    for i in range(len(s1)):
        if m1[i]:
            while not m2[k]:
                k += 1
            if s1[i] != s2[k]:
                t += 1
            k += 1
    t /= 2
    jaro = (matches / len(s1) + matches / len(s2) + (matches - t) / matches) / 3
    prefix = 0
    for x, y in zip(s1[:4], s2[:4]):
        if x != y:
            break
        prefix += 1
    return jaro + prefix * p * (1 - jaro)


def token_sort(a, b):
    x, y = " ".join(sorted(tokens(a))), " ".join(sorted(tokens(b)))
    if not x or not y:
        return 0.0
    return SequenceMatcher(None, x, y).ratio()


def token_containment(a, b):
    """Share of the shorter name's words that appear in the longer name.
    Catches 'SPECTRUM' vs 'SPECTRUM NEW YORK METRO LLC'."""
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


class IdfContainment:
    """Containment where each word is weighted by how rare it is across all
    names. Sharing 'DELI' or 'GROCERY' counts for little; sharing 'ZABARS'
    counts for a lot."""

    def __init__(self, corpus):
        df = Counter()
        for n in corpus:
            df.update(set(tokens(n)))
        self.n = max(1, len(corpus))
        self.df = df

    def w(self, t):
        return math.log((self.n + 1) / (self.df.get(t, 0) + 1)) + 1.0

    def __call__(self, a, b):
        ta, tb = set(tokens(a)), set(tokens(b))
        if not ta or not tb:
            return 0.0
        shared = sum(self.w(t) for t in ta & tb)
        smaller = min(sum(self.w(t) for t in ta), sum(self.w(t) for t in tb))
        return shared / smaller


def acronym(a, b):
    """1.0 when one name is a short all-letters word equal to the initials of
    the other ('ICR' vs 'INNOVATIVE CONSTRUCTION RESOURCES LLC')."""
    ta, tb = tokens(a), tokens(b)
    for x, y in ((ta, tb), (tb, ta)):
        if len(x) == 1 and 2 <= len(x[0]) <= 6 and x[0].isalpha() and len(y) >= 2:
            if "".join(t[0] for t in y) == x[0]:
                return 1.0
    return 0.0


class Combined:
    """max(IDF containment, acronym). The best simple stack in this bench."""

    def __init__(self, corpus):
        self.idf = IdfContainment(corpus)

    def __call__(self, a, b):
        return max(self.idf(a, b), acronym(a, b))
