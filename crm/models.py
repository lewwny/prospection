"""Base de données de Prospection.

Les doublons sont bloqués par la base elle-même : un même SIRET, un même téléphone ou un même email ne
peut exister qu'une fois (contraintes d'unicité), quelle que soit la façon dont le prospect arrive
(chasse, ajout à la main, Claude).
"""

from __future__ import annotations

import secrets
from datetime import date

from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

CAMPS = [("site", "Sites web"), ("fid", "Fidelino")]

STATUSES = [
    ("nouveau", "Nouveau"),
    ("contacte", "Contacté"),
    ("rappeler", "À rappeler"),
    ("interesse", "Intéressé"),
    ("rdv", "RDV"),
    ("devis", "Devis envoyé"),
    ("gagne", "Gagné"),
    ("perdu", "Perdu"),
    ("stop", "Ne plus contacter"),
]
STATUS_LABELS = dict(STATUSES)
# Libellés propres à la campagne Fidelino (démarchage en boutique)
STATUS_LABELS_FID = {**STATUS_LABELS, "rdv": "Démo prévue", "devis": "Essai en cours", "gagne": "Client"}
OPEN_STATUSES = ["contacte", "rappeler", "interesse", "rdv", "devis"]
CLOSED_STATUSES = ["gagne", "perdu", "stop"]
FUNNEL = ["nouveau", "contacte", "rappeler", "interesse", "rdv", "devis", "gagne"]

WEB_KINDS = [
    ("none", "Aucun site"),
    ("domain", "Nom de domaine sans site"),
    ("social", "Réseaux sociaux seulement"),
    ("directory", "Fiche annuaire seulement"),
    ("free", "Site gratuit pas pro"),
    ("probable", "Site probable (à vérifier)"),
    ("unknown", "À vérifier"),
    ("site", "A déjà un site"),
]
WEB_LABELS = dict(WEB_KINDS)

NEXT_WHAT = [
    ("appel", "Appeler"),
    ("mail", "Envoyer un mail"),
    ("relance", "Relance mail"),
    ("sms", "Envoyer un SMS"),
    ("visite", "Passer en boutique"),
    ("maquette", "Envoyer la maquette"),
    ("devis", "Envoyer le devis"),
    ("rdv", "Rendez-vous"),
    ("autre", "Autre"),
]
NEXT_LABELS = dict(NEXT_WHAT)


def new_token(n: int = 24) -> str:
    return secrets.token_urlsafe(n)


class Hunt(models.Model):
    """Une chasse : un passage du moteur qui ajoute des prospects dans la base."""

    KINDS = [
        ("rge", "Artisans RGE sans site (toute la France)"),
        ("sirene", "Praticiens et coachs récemment installés"),
        ("local", "Commerces autour de chez moi (Fidelino)"),
        ("osm", "Pros repérés sur la carte OpenStreetMap"),
        ("check", "Vérification des sites de mes prospects"),
        ("import", "Import de fichier"),
        ("claude", "Ajoutés par Claude"),
        ("manual", "Ajoutés à la main"),
    ]
    kind = models.CharField(max_length=10, choices=KINDS)
    params = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, default="queued",
                              choices=[("queued", "En attente"), ("running", "En cours"), ("done", "Terminée"),
                                       ("failed", "Échec")])
    progress = models.CharField(max_length=300, blank=True)
    log = models.TextField(blank=True)
    found = models.PositiveIntegerField(default=0)
    created = models.PositiveIntegerField(default=0)
    updated = models.PositiveIntegerField(default=0)
    skipped = models.PositiveIntegerField(default=0)
    pid = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "chasse"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} — {self.created_at:%d/%m/%Y %H:%M}"

    def add_log(self, line: str) -> None:
        self.log = (self.log + line.rstrip() + "\n")[-20000:]
        self.progress = line.strip()[:300]

    @property
    def running(self) -> bool:
        return self.status in {"queued", "running"}


class Prospect(models.Model):
    camp = models.CharField("campagne", max_length=4, choices=CAMPS, db_index=True)
    ext_id = models.CharField("identifiant source", max_length=40, blank=True, db_index=True)

    # Identité
    name = models.CharField("nom", max_length=200)
    legal_name = models.CharField("raison sociale", max_length=200, blank=True)
    siret = models.CharField(max_length=14, blank=True)
    siren = models.CharField(max_length=9, blank=True, db_index=True)
    sector = models.CharField("secteur", max_length=20, blank=True, db_index=True)
    job = models.CharField("métier", max_length=120, blank=True)
    naf = models.CharField(max_length=6, blank=True)
    boss = models.CharField("dirigeant", max_length=120, blank=True)
    boss_role = models.CharField(max_length=80, blank=True)
    created_on = models.DateField("créée le", null=True, blank=True)
    staff = models.CharField("effectif", max_length=60, blank=True)

    # Adresse
    address = models.CharField("adresse", max_length=250, blank=True)
    postcode = models.CharField("code postal", max_length=5, blank=True, db_index=True)
    city = models.CharField("ville", max_length=120, blank=True)
    dept = models.CharField("département", max_length=3, blank=True, db_index=True)
    lat = models.FloatField(null=True, blank=True)
    lon = models.FloatField(null=True, blank=True)
    dist_km = models.FloatField("distance (km)", null=True, blank=True)

    # Contacts (normalisés pour bloquer les doublons)
    phone = models.CharField("téléphone", max_length=20, blank=True)
    phone_e164 = models.CharField(max_length=16, blank=True, db_index=True)
    phone2 = models.CharField("autre téléphone", max_length=20, blank=True)
    phone2_e164 = models.CharField(max_length=16, blank=True, db_index=True)
    mobile = models.BooleanField(default=False)
    email = models.EmailField(blank=True)
    email_kind = models.CharField(max_length=10, blank=True)  # pro | perso
    website = models.URLField("site", max_length=300, blank=True)
    web_kind = models.CharField("présence web", max_length=10, choices=WEB_KINDS, default="unknown")
    web_checked = models.DateField("présence web vérifiée le", null=True, blank=True)
    facebook = models.URLField(max_length=300, blank=True)
    instagram = models.URLField(max_length=300, blank=True)
    hours = models.CharField("horaires", max_length=250, blank=True)
    rating = models.CharField("note Google", max_length=60, blank=True)

    # Qualité
    rge = models.JSONField("spécialités RGE", default=list, blank=True)
    score = models.PositiveSmallIntegerField(default=0, db_index=True)
    grade = models.CharField(max_length=1, default="C", db_index=True)
    why = models.JSONField(default=list, blank=True)
    warn = models.JSONField(default=list, blank=True)
    sources = models.JSONField(default=list, blank=True)
    extra = models.JSONField(default=dict, blank=True)  # infos du moteur utiles au score et au brief
    hunt = models.ForeignKey(Hunt, null=True, blank=True, on_delete=models.SET_NULL, related_name="prospects")

    # Suivi commercial
    status = models.CharField("statut", max_length=10, choices=STATUSES, default="nouveau", db_index=True)
    next_date = models.DateField("prochaine action le", null=True, blank=True, db_index=True)
    next_what = models.CharField("prochaine action", max_length=10, choices=NEXT_WHAT, blank=True)
    notes = models.TextField(blank=True)
    tries = models.PositiveSmallIntegerField("appels sans réponse", default=0)
    mail_step = models.SmallIntegerField("dernier mail envoyé", null=True, blank=True)  # 0 = 1er mail … 3
    mail_subject = models.CharField(max_length=200, blank=True)
    last_contact = models.DateTimeField(null=True, blank=True)
    deal_setup = models.DecimalField("création (€)", max_digits=8, decimal_places=2, null=True, blank=True)
    deal_mrr = models.DecimalField("abonnement (€/mois)", max_digits=8, decimal_places=2, null=True, blank=True)
    lost_reason = models.CharField(max_length=120, blank=True)

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score", "name"]
        constraints = [
            models.UniqueConstraint(fields=["siret"], condition=~Q(siret=""), name="uniq_prospect_siret"),
            models.UniqueConstraint(fields=["phone_e164"], condition=~Q(phone_e164=""), name="uniq_prospect_phone"),
            models.UniqueConstraint(fields=["email"], condition=~Q(email=""), name="uniq_prospect_email"),
        ]
        indexes = [
            models.Index(fields=["camp", "status", "-score"]),
            models.Index(fields=["camp", "next_date"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.city})" if self.city else self.name

    def get_absolute_url(self) -> str:
        return reverse("prospect", args=[self.pk])

    # ------------------------------------------------------------ affichage
    @property
    def status_label(self) -> str:
        return (STATUS_LABELS_FID if self.camp == "fid" else STATUS_LABELS).get(self.status, self.status)

    @property
    def web_label(self) -> str:
        return WEB_LABELS.get(self.web_kind, "")

    @property
    def next_label(self) -> str:
        return NEXT_LABELS.get(self.next_what, "")

    @property
    def is_due(self) -> bool:
        return bool(self.next_date and self.next_date <= date.today() and self.status not in CLOSED_STATUSES)

    @property
    def first_name(self) -> str:
        return self.boss.split()[0] if self.boss else ""

    @property
    def is_closed(self) -> bool:
        return self.status in CLOSED_STATUSES


class Activity(models.Model):
    """Historique : appels, mails, visites, changements de statut, notes…"""

    KINDS = [("call", "Appel"), ("mail", "Mail"), ("sms", "SMS"), ("visit", "Visite"), ("status", "Statut"),
             ("note", "Note"), ("edit", "Modification"), ("claude", "Claude")]
    prospect = models.ForeignKey(Prospect, on_delete=models.CASCADE, related_name="activities")
    at = models.DateTimeField(default=timezone.now, db_index=True)
    kind = models.CharField(max_length=10, choices=KINDS, db_index=True)
    result = models.CharField(max_length=20, blank=True)
    label = models.CharField(max_length=200, blank=True)
    text = models.TextField(blank=True)

    class Meta:
        ordering = ["-at"]
        verbose_name = "action"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} — {self.label}"


class Draft(models.Model):
    """Textes prêts à l'emploi : mails, SMS, scripts… écrits par Claude ou depuis un modèle."""

    KINDS = [("mail0", "1er mail"), ("mail1", "Relance 1"), ("mail2", "Relance 2"), ("mail3", "Dernier mail"),
             ("sms", "SMS"), ("script", "Script d'appel"), ("visit", "Préparation de visite"),
             ("brief", "Brief maquette"), ("note", "Analyse")]
    prospect = models.ForeignKey(Prospect, on_delete=models.CASCADE, related_name="drafts")
    kind = models.CharField(max_length=10, choices=KINDS)
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    author = models.CharField(max_length=10, default="claude")  # claude | modele | moi
    created_at = models.DateTimeField(default=timezone.now)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "brouillon"


class Mockup(models.Model):
    """Maquette de site générée pour un prospect : visible par un lien privé à lui envoyer."""

    prospect = models.ForeignKey(Prospect, on_delete=models.CASCADE, related_name="mockups")
    html = models.TextField()
    token = models.CharField(max_length=40, unique=True, default=new_token)
    note = models.CharField(max_length=200, blank=True)
    views = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "maquette"

    def get_absolute_url(self) -> str:
        return reverse("mockup_public", args=[self.token])


class AIRequest(models.Model):
    """Demande faite à Claude depuis l'appli (traitée via le connecteur, sans clé API)."""

    KINDS = [("mail", "Écrire le mail"), ("sms", "Écrire un SMS"), ("script", "Préparer l'appel"),
             ("visit", "Préparer la visite"), ("mockup", "Créer la maquette"), ("check", "Vérifier site et contacts"),
             ("objection", "Répondre à une objection"), ("other", "Autre")]
    prospect = models.ForeignKey(Prospect, null=True, blank=True, on_delete=models.CASCADE, related_name="requests")
    kind = models.CharField(max_length=10, choices=KINDS)
    instructions = models.TextField(blank=True)
    status = models.CharField(max_length=10, default="pending",
                              choices=[("pending", "En attente"), ("done", "Faite"), ("cancelled", "Annulée")])
    result = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "demande à Claude"


class BlacklistEntry(models.Model):
    """« Ne plus contacter » : aucune chasse ne fera revenir ces entreprises."""

    KINDS = [("siret", "SIRET"), ("siren", "SIREN"), ("phone", "Téléphone"), ("email", "Email"),
             ("domain", "Domaine")]
    kind = models.CharField(max_length=6, choices=KINDS)
    value = models.CharField(max_length=254)
    reason = models.CharField(max_length=200, blank=True)
    label = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["kind", "value"], name="uniq_blacklist")]
        verbose_name = "ne plus contacter"
        verbose_name_plural = "ne plus contacter"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.value}"


DEFAULT_SETTINGS = {
    "me": {"name": "", "brand": "", "site": "", "email": "", "phone": "", "city": "", "refs": ""},
    "offer": {"price": 350, "launch": 149, "mrr": 29, "commit": 12, "pro": 850,
              "incl": "Site sur mesure adapté au mobile, nom de domaine, hébergement, certificat de sécurité, "
                      "maintenance et 1 h de modifications par mois"},
    "fid": {"name": "Fidelino", "price": 19, "trial": 14, "site": "",
            "pitch": "Carte de fidélité dans le téléphone des clients (Apple Wallet / Google Wallet), sans appli "
                     "à télécharger. Le commerçant tamponne avec la caméra de son téléphone et peut envoyer des "
                     "messages illimités sur l'écran de verrouillage de ses clients."},
    "mail": {"start": "", "cap": 0, "sig": "",
             "optout": "Si vous ne souhaitez plus recevoir de message de ma part, répondez simplement « stop »."},
    "goals": {"calls": 20, "mails": 10, "visits": 10},
    "home": {"name": "", "lat": None, "lon": None, "radius": 15},
}


class AppSettings(models.Model):
    """Réglages de l'appli (une seule ligne) : profil, offre, Fidelino, mailing, objectifs, point de départ."""

    data = models.JSONField(default=dict, blank=True)
    mcp_token = models.CharField(max_length=64, default=new_token)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "réglages"
        verbose_name_plural = "réglages"

    @classmethod
    def get(cls) -> "AppSettings":
        obj = cls.objects.order_by("pk").first()
        if obj is None:
            obj = cls.objects.create(data={})
        return obj

    @property
    def merged(self) -> dict:
        out = {}
        for k, v in DEFAULT_SETTINGS.items():
            out[k] = {**v, **((self.data or {}).get(k) or {})}
        return out
