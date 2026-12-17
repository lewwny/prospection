"""Tests de l'appli : doublons, liste « ne plus contacter », suivi, écrans et connecteur Claude."""

import json
import os
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from crm import services, writing
from crm.models import Activity, AIRequest, AppSettings, BlacklistEntry, Draft, Hunt, Mockup, Prospect


def rec(**kw):
    """Un enregistrement tel que le moteur le produit."""
    r = {"camp": "site", "name": "Dupont Toitures", "legal": "SARL DUPONT TOITURES", "siret": "12345678900011",
         "sec": "couvreur", "job": "Couvreur", "city": "Libourne", "cp": "33500", "dept": "33",
         "tel": "06 12 34 56 78", "email": "dupont.toitures@gmail.com", "emailKind": "perso", "webKind": "none",
         "rge": ["Isolation des combles perdus"], "score": 90, "grade": "A", "why": ["Aucun site internet"],
         "src": ["rge"], "created": "2025-03-01", "boss": "Jean Dupont", "staff": "1 à 2 salariés",
         "staffCode": "01"}
    r.update(kw)
    return r


class Duplicates(TestCase):
    def test_database_refuses_same_phone_siret_email(self):
        Prospect.objects.create(camp="site", name="A", phone_e164="+33612345678", siret="1", email="a@x.fr")
        for kw in ({"phone_e164": "+33612345678"}, {"siret": "1"}, {"email": "a@x.fr"}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Prospect.objects.create(camp="site", name="B", **kw)

    def test_empty_values_are_not_duplicates(self):
        Prospect.objects.create(camp="site", name="A")
        Prospect.objects.create(camp="site", name="B")
        self.assertEqual(Prospect.objects.count(), 2)

    def test_upsert(self):
        p, status = services.upsert_record(rec())
        self.assertEqual(status, "created")
        self.assertEqual(p.phone_e164, "+33612345678")
        self.assertEqual(p.extra.get("staffCode"), "01")
        # même SIRET
        self.assertEqual(services.upsert_record(rec())[1], "duplicate")
        # même téléphone, autre SIRET
        self.assertEqual(services.upsert_record(rec(siret="99999999900011", email=""))[0], p)
        # même nom dans le même code postal
        same = services.upsert_record(rec(siret="", tel="", email="", name="Dupont Toiture"))
        self.assertEqual(same[0], p)
        self.assertEqual(Prospect.objects.count(), 1)

    def test_merge_completes_without_overwriting_edits(self):
        p, _ = services.upsert_record(rec(email=""))
        p.boss = "Corrigé à la main"
        p.extra = {**p.extra, "edited": ["boss"]}
        p.save()
        q, status = services.upsert_record(rec(email="nouveau@gmail.com", boss="Autre Nom"))
        self.assertEqual(status, "merged")
        q.refresh_from_db()
        self.assertEqual(q.email, "nouveau@gmail.com")
        self.assertEqual(q.boss, "Corrigé à la main")


class Blacklist(TestCase):
    def test_stop_blocks_future_hunts(self):
        p, _ = services.upsert_record(rec())
        services.blacklist_prospect(p, "a dit stop")
        p.refresh_from_db()
        self.assertEqual(p.status, "stop")
        kinds = set(BlacklistEntry.objects.values_list("kind", flat=True))
        self.assertTrue({"siret", "siren", "phone", "email"} <= kinds)
        p.delete()
        self.assertEqual(services.upsert_record(rec(name="Autre nom"))[1], "blocked")
        self.assertEqual(services.upsert_record(rec(siret="12345678900099", tel="", email=""))[1], "blocked")


class FollowUp(TestCase):
    def setUp(self):
        self.p, _ = services.upsert_record(rec())
        self.today = timezone.localdate()

    def test_no_answer_three_times_suggests_mail(self):
        for _ in range(3):
            services.record_result(self.p, "call", "nr")
        self.assertEqual(self.p.tries, 3)
        self.assertEqual(self.p.status, "contacte")
        self.assertEqual(self.p.next_what, "mail")

    def test_results(self):
        services.record_result(self.p, "call", "rdv", self.today + timedelta(days=2))
        self.assertEqual((self.p.status, self.p.next_date), ("rdv", self.today + timedelta(days=2)))
        services.record_result(self.p, "call", "nr")
        self.assertEqual(self.p.status, "rdv")  # le statut ne recule jamais
        services.record_result(self.p, "call", "non", reason="Trop cher")
        self.assertEqual((self.p.status, self.p.lost_reason, self.p.next_date), ("perdu", "Trop cher", None))
        with self.assertRaises(ValueError):
            services.record_result(self.p, "call", "inconnu")

    def test_mail_sequence(self):
        services.mail_sent(self.p, 0, "Objet", "Corps")
        self.assertEqual((self.p.mail_step, self.p.next_what), (0, "relance"))
        self.assertEqual(self.p.next_date, self.today + timedelta(days=3))
        services.mail_sent(self.p, 3)
        self.assertIsNone(self.p.next_date)
        self.assertEqual(Activity.objects.filter(prospect=self.p, kind="mail").count(), 2)

    def test_mail_cap_warms_up(self):
        cfg = AppSettings.get().merged
        cfg["mail"]["start"] = (self.today - timedelta(days=15)).isoformat()
        self.assertEqual(services.mail_cap(cfg)[0], 20)
        cfg["mail"]["cap"] = 12
        self.assertEqual(services.mail_cap(cfg)[0], 12)

    def test_verified_site_absence_raises_confidence(self):
        before = self.p.score
        self.p.web_checked = self.today
        self.p.save()
        services.rescore(self.p)
        self.assertIn("Absence de site vérifiée", self.p.why)
        self.assertGreaterEqual(self.p.score, before)


class Writing(TestCase):
    def test_texts_use_real_facts_only(self):
        p, _ = services.upsert_record(rec())
        cfg = AppSettings.get().merged
        subject, body = writing.mail_template(p, 0, cfg)
        self.assertIn("Dupont Toitures", subject)
        self.assertIn("RGE", body)
        self.assertIn(cfg["mail"]["optout"], body)
        self.assertIn("Libourne", writing.brief(p, cfg))
        self.assertIn("non contractuelle", writing.prompt_mockup(p, cfg))
        for step in range(4):
            self.assertTrue(writing.mail_template(p, step, cfg)[1].startswith("Bonjour Jean Dupont,"))


class Screens(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("moi", password="un-mot-de-passe-solide")
        self.client.force_login(self.user)
        self.p, _ = services.upsert_record(rec())

    def test_login_required(self):
        self.client.logout()
        r = self.client.get(reverse("today"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])

    def test_pages(self):
        pk = self.p.pk
        for name, args in [("today", []), ("prospects", []), ("pipeline", []), ("hunts", []), ("claude", []),
                           ("settings", []), ("add", []), ("prospect", [pk]), ("mail", [pk]), ("sms", [pk]),
                           ("script", [pk]), ("mockup", [pk]), ("edit", [pk]), ("stop", [pk])]:
            r = self.client.get(reverse(name, args=args))
            self.assertEqual(r.status_code, 200, name)
        self.client.get(reverse("camp", args=["fid"]))
        self.assertEqual(self.client.get(reverse("today")).status_code, 200)

    def test_search(self):
        r = self.client.get(reverse("prospects"), {"q": "dupont"})
        self.assertContains(r, "Dupont Toitures")
        r = self.client.get(reverse("prospects"), {"q": "0612345678"})
        self.assertContains(r, "Dupont Toitures")

    def test_call_result_with_htmx(self):
        r = self.client.post(reverse("result", args=[self.p.pk]), {"kind": "call", "result": "nr"},
                             HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        self.assertIn("toast", r["HX-Trigger"])
        self.assertContains(r, 'hx-swap-oob="true"')
        self.p.refresh_from_db()
        self.assertEqual(self.p.tries, 1)

    def test_quick_web_site_removes_prospect(self):
        self.client.post(reverse("quick_web", args=[self.p.pk]), {"web_kind": "site", "website": "dupont.fr"})
        self.p.refresh_from_db()
        self.assertEqual((self.p.web_kind, self.p.status, self.p.website), ("site", "perdu", "https://dupont.fr"))

    def test_add_refuses_duplicate(self):
        r = self.client.post(reverse("add"), {"name": "Autre", "phone": "06 12 34 56 78", "camp": "site"})
        self.assertContains(r, "Déjà dans ta base")
        self.assertEqual(Prospect.objects.count(), 1)

    def test_mail_sent(self):
        r = self.client.post(reverse("mail", args=[self.p.pk]), {"step": 0, "subject": "S", "body": "B"})
        self.assertEqual(r.status_code, 302)
        self.p.refresh_from_db()
        self.assertEqual(self.p.mail_step, 0)

    def test_settings_saved(self):
        r = self.client.post(reverse("settings"), {"me.name": "Prénom Test", "offer.launch": "199", "home.name": ""})
        self.assertEqual(r.status_code, 302)
        cfg = AppSettings.get().merged
        self.assertEqual((cfg["me"]["name"], cfg["offer"]["launch"]), ("Prénom Test", 199))

    def test_mockup_public_page(self):
        m = Mockup.objects.create(prospect=self.p, html="<!DOCTYPE html><p>Maquette</p>")
        self.client.logout()
        r = self.client.get(m.get_absolute_url())
        self.assertEqual(r.status_code, 200)
        self.assertIn("default-src 'none'", r["Content-Security-Policy"])
        self.assertIn("noindex", r["X-Robots-Tag"])
        m.refresh_from_db()
        self.p.refresh_from_db()
        self.assertEqual(m.views, 1)
        self.assertEqual((self.p.next_what, self.p.next_date), ("appel", timezone.localdate()))

    def test_export_csv(self):
        r = self.client.get(reverse("export"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("Dupont Toitures", r.content.decode("utf-8"))

    def test_stop(self):
        self.client.post(reverse("stop", args=[self.p.pk]), {"reason": "Pas une cible"})
        self.p.refresh_from_db()
        self.assertEqual(self.p.status, "stop")


class Backups(TransactionTestCase):
    """Sans transaction autour du test : la copie de la base ne peut pas se faire au milieu d'une transaction."""

    def setUp(self):
        self.client.force_login(User.objects.create_user("moi", password="un-mot-de-passe-solide"))
        services.upsert_record(rec())

    def test_daily_backup_and_download(self):
        import gzip
        import sqlite3
        import tempfile
        from pathlib import Path

        from django.db import connection
        from django.test import override_settings

        from crm import backups

        sqlite = connection.vendor == "sqlite"
        with tempfile.TemporaryDirectory() as d, override_settings(DATA_DIR=d):
            self.client.get(reverse("today"))  # premier passage du jour : une copie (SQLite)
            self.client.get(reverse("today"))  # pas deux le même jour
            files = list(backups.folder().glob("prospection-*.sqlite3.gz"))
            self.assertEqual(len(files), 1 if sqlite else 0)  # PostgreSQL : c'est l'hébergeur qui sauvegarde
            if sqlite:
                copy = Path(d) / "copie.sqlite3"
                copy.write_bytes(gzip.decompress(files[0].read_bytes()))
                db = sqlite3.connect(copy)
                tables = {t for (t,) in db.execute("select name from sqlite_master where type = 'table'")}
                db.close()
                self.assertIn("crm_prospect", tables)
                self.assertContains(self.client.get(reverse("settings")), "dernière copie le")

        r = self.client.get(reverse("backup_download"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])
        body = b"".join(r.streaming_content)
        r.close()
        if sqlite:
            self.assertTrue(body.startswith(b"SQLite format 3\x00"))
        else:
            models = {o["model"] for o in json.loads(body)}
            self.assertTrue({"crm.prospect", "auth.user"} <= models)

    def test_json_export_reloads(self):
        """L'export JSON (celui des bases PostgreSQL) se recharge tel quel dans une base vide."""
        from django.core.management import call_command

        from crm import backups

        with mock.patch.object(backups, "is_sqlite", return_value=False):
            path = backups.snapshot()
        try:
            self.assertEqual(path.suffix, ".json")
            Prospect.objects.all().delete()
            User.objects.all().delete()
            call_command("loaddata", str(path), verbosity=0)
        finally:
            path.unlink()
        self.assertEqual(Prospect.objects.get().name, "Dupont Toitures")
        self.assertTrue(User.objects.filter(username="moi").exists())


class FreeHosting(TestCase):
    """Garde-fous de l'offre gratuite de Render."""

    def setUp(self):
        self.client.force_login(User.objects.create_user("moi", password="un-mot-de-passe-solide"))

    def test_warns_when_database_is_temporary(self):
        from django.db import connection

        with mock.patch.dict(os.environ, {"RENDER": "true"}):
            r = self.client.get(reverse("today"))
        if connection.vendor == "sqlite":  # SQLite hors d'un disque permanent : effacée au redémarrage
            self.assertContains(r, "base de données est temporaire")
        else:
            self.assertNotContains(r, "base de données est temporaire")
        self.assertNotContains(self.client.get(reverse("today")), "base de données est temporaire")

    def test_keeps_awake_during_hunt(self):
        import threading

        from crm import hunting

        stop = threading.Event()
        calls = []

        def visit(url, timeout):
            calls.append(url)
            stop.set()
            return mock.MagicMock()

        with (mock.patch.dict(os.environ, {"RENDER_EXTERNAL_URL": "https://prospection-test.onrender.com"}),
              mock.patch.object(hunting, "KEEP_AWAKE_SECONDS", 0.01),
              mock.patch("crm.hunting.urllib.request.urlopen", side_effect=visit)):
            hunting._keep_awake(stop)
        self.assertEqual(calls, ["https://prospection-test.onrender.com/healthz"])
        with mock.patch.dict(os.environ, {"RENDER_EXTERNAL_URL": ""}):
            hunting._keep_awake(threading.Event())  # hors de Render : ne fait rien et rend la main


class Hosting(TestCase):
    def test_healthz_answers_internal_probes(self):
        """Les sondes de l'hébergeur passent par une adresse interne : /healthz répond quand même."""
        r = self.client.get("/healthz", HTTP_HOST="10.0.0.5:10000")
        self.assertEqual((r.status_code, r.json()), (200, {"ok": True}))
        with self.assertLogs("django.security.DisallowedHost", level="ERROR"):
            self.assertEqual(self.client.get("/", HTTP_HOST="10.0.0.5:10000").status_code, 400)

    def test_database_url_keeps_sslmode(self):
        from config.settings import _database

        db = _database("postgresql://moi:secret@db.example.com:5432/prospection?sslmode=require")
        self.assertEqual((db["HOST"], db["PORT"], db["NAME"], db["USER"], db["OPTIONS"]["sslmode"]),
                         ("db.example.com", "5432", "prospection", "moi", "require"))


class Connector(TestCase):
    def setUp(self):
        self.p, _ = services.upsert_record(rec())
        self.url = reverse("mcp_token", args=[AppSettings.get().mcp_token])

    def call(self, method, params=None, url=None, **headers):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        return self.client.post(url or self.url, json.dumps(body), content_type="application/json", **headers)

    def tool(self, name, **args):
        r = self.call("tools/call", {"name": name, "arguments": args})
        self.assertEqual(r.status_code, 200)
        res = r.json()["result"]
        return res, (json.loads(res["content"][0]["text"]) if not res["isError"] else res["content"][0]["text"])

    def test_handshake(self):
        r = self.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "test", "version": "1"}})
        self.assertEqual(r.json()["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", r.json()["result"]["capabilities"])
        notif = self.client.post(self.url, json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                                 content_type="application/json")
        self.assertEqual(notif.status_code, 202)
        tools = {t["name"] for t in self.call("tools/list").json()["result"]["tools"]}
        self.assertTrue({"get_today", "get_prospect", "save_mockup", "add_prospects"} <= tools)

    def test_auth(self):
        self.assertEqual(self.call("ping", url=reverse("mcp_token", args=["mauvais"])).status_code, 404)
        self.assertEqual(self.call("ping", url=reverse("mcp")).status_code, 401)
        ok = self.call("ping", url=reverse("mcp"), HTTP_AUTHORIZATION="Bearer " + AppSettings.get().mcp_token)
        self.assertEqual(ok.status_code, 200)

    def test_tools(self):
        _, today = self.tool("get_today")
        self.assertEqual(today["best_to_call"][0]["id"], self.p.pk)
        _, found = self.tool("search_prospects", q="Libourne")
        self.assertEqual(found["total"], 1)
        _, fiche = self.tool("get_prospect", id=self.p.pk, with_prompts=True)
        self.assertIn("prompt_mockup", fiche)
        self.assertIn("Couvreur", fiche["facts"][1])

    def test_requests_are_completed(self):
        r1 = AIRequest.objects.create(prospect=self.p, kind="mail")
        r2 = AIRequest.objects.create(prospect=self.p, kind="check")
        r3 = AIRequest.objects.create(prospect=self.p, kind="mockup")
        _, pending = self.tool("list_requests")
        self.assertEqual(pending["pending"], 3)
        self.tool("save_draft", id=self.p.pk, kind="mail0", body="Objet : Test\nBonjour,\n\nTexte")
        d = Draft.objects.get(prospect=self.p)
        self.assertEqual((d.subject, d.body), ("Test", "Bonjour,\n\nTexte"))
        self.tool("update_prospect", id=self.p.pk, web_kind="social", facebook="facebook.com/dupont",
                  rating="4,8/5 (20 avis)")
        res, out = self.tool("save_mockup", id=self.p.pk, html="<!DOCTYPE html>" + "<p>x</p>" * 40)
        self.assertIn("/m/", out["url"])
        for r in (r1, r2, r3):
            r.refresh_from_db()
            self.assertEqual(r.status, "done")
        self.p.refresh_from_db()
        self.assertEqual((self.p.web_kind, self.p.facebook), ("social", "https://facebook.com/dupont"))
        self.assertIsNotNone(self.p.web_checked)

    def test_update_refuses_duplicate_phone(self):
        other, _ = services.upsert_record(rec(name="Martin Plomberie", siret="98765432100011", tel="07 11 22 33 44",
                                              email="martin@gmail.com", cp="69001"))
        res, msg = self.tool("update_prospect", id=other.pk, phone="06 12 34 56 78")
        self.assertTrue(res["isError"])
        self.assertIn("déjà", msg)

    def test_add_prospects_dedupes(self):
        _, out = self.tool("add_prospects", prospects=[
            {"name": "Nouvelle Entreprise", "city": "Pau", "postcode": "64000", "phone": "06 99 88 77 66"},
            {"name": "Doublon", "phone": "06 12 34 56 78"},
        ])
        self.assertEqual(out["counts"]["created"], 1)
        self.assertEqual(out["counts"]["duplicate"] + out["counts"]["merged"], 1)
        self.assertTrue(Hunt.objects.filter(kind="claude").exists())
        self.assertEqual(Prospect.objects.get(name="Nouvelle Entreprise").dept, "64")

    def test_site_check_hunt(self):
        """Claude peut lancer la re-vérification des sites ; les prospects vérifiés récemment sont sautés."""
        from unittest import mock

        services.upsert_record(rec(name="Martin Plomberie", legal="MARTIN PLOMBERIE", boss="Paul Martin",
                                   siret="98765432100019", tel="06 11 22 33 44", email="martin.plomberie@gmail.com",
                                   siteCheck=timezone.localdate().isoformat()))

        def found_site(r, http):
            r["web"] = "https://dupont-toitures.fr"
            return "site"

        with (mock.patch.dict("os.environ", {"HUNT_SYNC": "1"}),
              mock.patch("crm.hunting.websites.check", side_effect=found_site) as check):
            _, out = self.tool("start_hunt", kind="check")
        self.assertEqual(out["status"], "done")
        self.assertEqual(check.call_count, 1, Hunt.objects.get(pk=out["hunt_id"]).log)
        self.p.refresh_from_db()
        self.assertEqual((self.p.status, self.p.website), ("perdu", "https://dupont-toitures.fr"))
        self.assertEqual(Prospect.objects.get(name="Martin Plomberie").status, "nouveau")

    def test_unknown_tool(self):
        r = self.call("tools/call", {"name": "nope", "arguments": {}})
        self.assertIn("error", r.json())
