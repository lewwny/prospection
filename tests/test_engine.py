"""Tests du moteur (hors ligne : aucune requête réseau)."""

import unittest
from datetime import date

from engine import contacts, geo, phones, score, text, websites
from engine.hunts import diversify
from engine.sectors import BY_KEY, NAF_JOB, sector_for_naf


class Phones(unittest.TestCase):
    def test_mobile(self):
        p = phones.parse_one("06 12 34 56 78")
        self.assertEqual(p.e164, "+33612345678")
        self.assertTrue(p.is_mobile)

    def test_landline_and_international(self):
        self.assertFalse(phones.parse_one("01.23.45.67.89").is_mobile)
        self.assertEqual(phones.parse_one("+33 7 12 34 56 78").e164, "+33712345678")

    def test_invalid(self):
        self.assertIsNone(phones.parse_one("12 34"))
        self.assertIsNone(phones.parse_one(""))


class Text(unittest.TestCase):
    def test_smart_title(self):
        self.assertEqual(text.smart_title("SAINT-ANDRE-DE-CUBZAC"), "Saint-Andre-de-Cubzac")
        self.assertEqual(text.smart_title("l'atelier du bois"), "L'Atelier du Bois")

    def test_similarity(self):
        self.assertGreaterEqual(text.similarity("SARL Dupont Toitures", "Dupont Toiture"), 0.85)
        self.assertLess(text.similarity("Dupont Toitures", "Martin Plomberie"), 0.5)


class Contacts(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(contacts.classify_url("https://www.facebook.com/dupont"), "social")
        self.assertEqual(contacts.classify_url("https://www.pagesjaunes.fr/pros/123"), "directory")
        self.assertEqual(contacts.classify_url("https://dupont.wixsite.com/toiture"), "free")
        self.assertEqual(contacts.classify_url("https://dupont-toitures.fr"), "site")

    def test_email_problem(self):
        self.assertTrue(contacts.email_problem("jean@gmial.com", check_dns=False))
        self.assertTrue(contacts.email_problem("pas-un-email", check_dns=False))
        self.assertEqual(contacts.email_problem("jean.dupont@gmail.com", check_dns=False), "")

    def test_generic(self):
        self.assertTrue(contacts.is_generic("jean@orange.fr"))
        self.assertFalse(contacts.is_generic("contact@dupont-toitures.fr"))


class Geo(unittest.TestCase):
    def test_dept(self):
        self.assertEqual(geo.dept_from_cp("33000"), "33")
        self.assertEqual(geo.dept_from_cp("20000"), "2A")
        self.assertEqual(geo.dept_from_cp("20600"), "2B")
        self.assertEqual(geo.dept_from_cp("97400"), "974")
        self.assertEqual(geo.dept_from_cp("abc"), "")

    def test_km(self):
        self.assertAlmostEqual(geo.km(48.8566, 2.3522, 45.764, 4.8357), 392, delta=5)
        self.assertIsNone(geo.km(None, 2, 3, 4))


class Sectors(unittest.TestCase):
    def test_naf(self):
        self.assertEqual(NAF_JOB["43.21A"], ("electricien", "Électricien"))
        self.assertEqual(sector_for_naf("43.22A").key, "plombier")
        self.assertIsNone(sector_for_naf("43.22A", "fidelino"))
        self.assertIn("coach", BY_KEY)


class Scoring(unittest.TestCase):
    TODAY = date(2026, 12, 17)

    def base(self, **kw):
        p = {"webKind": "none", "tel": "06 12 34 56 78", "mob": True, "email": "a@gmail.com",
             "created": "2025-06-01", "rge": ["Pompe à chaleur : chauffage"], "sec": "plombier", "staffCode": "01",
             "staff": "1 à 2 salariés"}
        p.update(kw)
        return p

    def test_ideal_prospect_is_a(self):
        s, g, why, warn = score.score_site(self.base(), self.TODAY)
        self.assertEqual(g, "A")
        self.assertIn("Aucun site internet", why)
        self.assertEqual(warn, [])

    def test_existing_site_or_network_is_not_a(self):
        self.assertNotEqual(score.score_site(self.base(webKind="site", web="https://x.fr"), self.TODAY)[1], "A")
        self.assertEqual(score.score_site(self.base(network="Réseau X"), self.TODAY)[1], "C")

    def test_unreachable_is_penalised(self):
        good = score.score_site(self.base(), self.TODAY)[0]
        bad = score.score_site(self.base(tel="", mob=False, email=""), self.TODAY)[0]
        self.assertGreater(good - bad, 20)

    def test_maybe_site_warns(self):
        s, g, why, warn = score.score_site(self.base(maybeSite="dupont.fr"), self.TODAY)
        self.assertTrue(any("dupont.fr" in w for w in warn))


class Websites(unittest.TestCase):
    def test_candidates(self):
        c = dict(websites.candidates("Les Toits en Provence"))
        self.assertIn("lestoitsenprovence.fr", c)
        self.assertTrue(c["lestoitsenprovence.fr"])

    def test_generic_name_gives_nothing(self):
        self.assertEqual(websites.candidates("Plomberie"), [])

    def test_person_name(self):
        self.assertTrue(websites.is_person_name("Anthony Richard", "Anthony RICHARD"))
        self.assertFalse(websites.is_person_name("Charpentes Dubois", "Marc Dubois"))

    def test_check_skips_known_site(self):
        self.assertEqual(websites.check({"webKind": "site", "name": "X"}, http_verify=False), "")


class Diversify(unittest.TestCase):
    def test_share_cap(self):
        recs = [{"sec": "couvreur"}] * 10 + [{"sec": "plombier"}] * 10
        out = diversify(recs, 10, 0.3)
        self.assertEqual(len(out), 10)
        self.assertLessEqual(sum(r["sec"] == "couvreur" for r in out[:6]), 3)


class SireneIndex(unittest.TestCase):
    """L'index SIRENE de la chasse RGE ne garde que la raison d'exclusion et les champs utiles."""

    def test_index_precomputes_exclusion_and_fields(self):
        from unittest import mock

        from engine.hunts import _add_sirene
        from engine.sources import sirene

        siege = {"siret": "11111111100011", "etat_administratif": "A", "activite_principale": "43.22A",
                 "adresse": "1 RUE DES LILAS 91000 EVRY", "code_postal": "91000", "libelle_commune": "EVRY"}
        ok = {"siren": "111111111", "nom_complet": "DUPONT PLOMBERIE", "nom_raison_sociale": "DUPONT PLOMBERIE",
              "etat_administratif": "A", "statut_diffusion": "O", "tranche_effectif_salarie": "01",
              "nombre_etablissements_ouverts": 1, "nature_juridique": "5499", "date_creation": "2015-03-01",
              "activite_principale": "43.22A", "siege": siege, "matching_etablissements": [],
              "dirigeants": [{"type_dirigeant": "personne physique", "nom": "DUPONT", "prenoms": "JEAN",
                              "qualite": "Gérant"}], "complements": {"est_rge": True}}
        refuses = dict(ok, siren="222222222", opposition_diffusion_commerciale=True,
                       siege=dict(siege, siret="22222222200022"))
        with mock.patch.object(sirene, "_pages", lambda *a, **k: iter([ok, refuses])):
            index = sirene.rge_index(["91"], 1)

        why, fields = index["11111111100011"]
        self.assertEqual(why, "")
        self.assertEqual(fields["staff"], "1 à 2 salariés")
        self.assertEqual(fields["naf"], "43.22A")
        self.assertIn("Dupont", fields["boss"])
        self.assertEqual(index["22222222200022"][1], {})
        self.assertIn("oppose", index["22222222200022"][0])

        rec = {"siret": "11111111100011", "src": ["rge"]}
        _add_sirene(rec, fields)
        self.assertIn("Dupont", rec["boss"])
        self.assertEqual(rec["src"], ["rge", "sirene"])


class Cache(unittest.TestCase):
    """Cache disque du moteur : compressé, compatible avec l'ancien format, purgé quand il vieillit."""

    def test_roundtrip_legacy_and_purge(self):
        import json
        import os
        import tempfile
        import time
        from pathlib import Path
        from unittest import mock

        from engine import config, http

        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "CACHE", Path(d)):
            http._cache_put("https://exemple.fr/a", {"n": 1, "nom": "Électricien"})
            self.assertEqual(http._cache_get("https://exemple.fr/a", 1), {"n": 1, "nom": "Électricien"})
            self.assertTrue(http._cache_path("https://exemple.fr/a").name.endswith(".json.gz"))

            legacy = http._cache_path("https://exemple.fr/b").with_suffix("")
            legacy.parent.mkdir(parents=True, exist_ok=True)
            legacy.write_text(json.dumps({"ancien": True}), "utf-8")
            self.assertEqual(http._cache_get("https://exemple.fr/b", 1), {"ancien": True})

            old = time.time() - 10 * 86400
            os.utime(legacy, (old, old))
            self.assertIsNone(http._cache_get("https://exemple.fr/b", 72))  # périmé
            self.assertEqual(http.purge_cache(8), 1)
            self.assertFalse(legacy.exists())
            self.assertIsNotNone(http._cache_get("https://exemple.fr/a", 1))  # le récent reste
