import unittest

from bench import match
from bench.evaluate import auc, build_negatives, build_pairs, classify, is_entity, shared_trade_names


class TestNormalize(unittest.TestCase):
    def test_suffixes_and_ampersand(self):
        self.assertEqual(match.normalize("M & N Jewelers Corp."), "M AND N JEWELERS")
        self.assertEqual(match.normalize("The Stop & Shop Supermarket Company LLC"),
                         "STOP AND SHOP SUPERMARKET")

    def test_store_numbers_removed(self):
        self.assertEqual(match.normalize("FAMILY DOLLAR #31640"), "FAMILY DOLLAR")
        self.assertEqual(match.normalize("T-MOBILE 4110"), "T MOBILE")

    def test_placeholder(self):
        self.assertTrue(match.is_placeholder("N/A"))
        self.assertFalse(match.is_placeholder("KEY FOOD"))


class TestMatchers(unittest.TestCase):
    def test_exact_vs_normalized(self):
        self.assertEqual(match.exact("Repair Wiz, Inc", "REPAIR WIZ"), 0.0)
        self.assertEqual(match.normalized_exact("Repair Wiz, Inc", "REPAIR WIZ"), 1.0)

    def test_jaro_winkler_known_value(self):
        # classic textbook pair MARTHA / MARHTA = 0.961
        self.assertAlmostEqual(match.jaro_winkler("MARTHA", "MARHTA"), 0.961, places=3)
        self.assertEqual(match.jaro_winkler("ABC", ""), 0.0)

    def test_containment(self):
        self.assertEqual(match.token_containment("SPECTRUM", "SPECTRUM NEW YORK METRO LLC"), 1.0)
        self.assertEqual(match.token_containment("CRISP CLEANERS", "AR KLEAN LLC"), 0.0)

    def test_acronym(self):
        self.assertEqual(match.acronym("CRS", "Collection Recovery Services, Inc"), 1.0)
        self.assertEqual(match.acronym("CRS", "Crisp Cleaners"), 0.0)

    def test_idf_downweights_common_words(self):
        corpus = ["A DELI CORP", "B DELI CORP", "C DELI CORP", "ZABAR DELI"]
        idf = match.IdfContainment(corpus)
        common = idf("JOES DELI", "MOES DELI")
        rare = idf("ZABAR MARKET", "ZABAR DELI")
        self.assertLess(common, rare)


class TestEvaluate(unittest.TestCase):
    rows = [
        {"business_unique_id": "1", "business_name": "AR KLEAN LLC", "dba_trade_name": "CRISP CLEANERS", "business_category": "Laundry"},
        {"business_unique_id": "2", "business_name": "X FOOD CORP", "dba_trade_name": "7-ELEVEN", "business_category": "Tobacco"},
        {"business_unique_id": "3", "business_name": "Y FOOD CORP", "dba_trade_name": "7-ELEVEN", "business_category": "Tobacco"},
        {"business_unique_id": "4", "business_name": "Y FOOD CORP", "dba_trade_name": "7-ELEVEN", "business_category": "Tobacco"},
        {"business_unique_id": "5", "business_name": "KLEAN KING INC", "dba_trade_name": "KLEAN KING", "business_category": "Laundry"},
        {"business_unique_id": "6", "business_name": "Z LLC", "dba_trade_name": "N/A", "business_category": "Laundry"},
    ]

    def test_pairs_dedupe_and_placeholders(self):
        pos = build_pairs(self.rows)
        self.assertEqual(len(pos), 4)  # duplicate Y FOOD row and N/A row dropped

    def test_shared_trade_names(self):
        pos = build_pairs(self.rows)
        self.assertEqual(shared_trade_names(pos), {"7 ELEVEN": 2})

    def test_negatives_never_pair_owner_with_own_trade_name(self):
        import random
        pos = build_pairs(self.rows)
        rand, hard = build_negatives(pos, random.Random(0))
        owners = {(p["legal"], p["dba"]) for p in pos}
        for n in rand + hard:
            self.assertNotIn((n["legal"], n["dba"]), owners)
        # X FOOD must never be negative-paired with 7-ELEVEN (it owns that trade name)
        for n in rand + hard:
            if n["legal"] == "X FOOD CORP":
                self.assertNotEqual(n["dba"], "7-ELEVEN")

    def test_classify(self):
        self.assertEqual(classify({"legal": "AR KLEAN LLC", "dba": "CRISP CLEANERS"}), "share_no_word")
        self.assertEqual(classify({"legal": "KLEAN KING INC", "dba": "KLEAN KING"}), "identical_after_normalizing")

    def test_auc(self):
        self.assertEqual(auc([1, 1], [0, 0]), 1.0)
        self.assertEqual(auc([0.5], [0.5]), 0.5)

    def test_is_entity(self):
        self.assertTrue(is_entity("AR KLEAN LLC"))
        self.assertTrue(is_entity("Collection Recovery Services, Inc"))
        self.assertFalse(is_entity("SAYYED, IQBAL"))


if __name__ == "__main__":
    unittest.main()
