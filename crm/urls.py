from django.contrib.auth import views as auth_views
from django.urls import path

from . import mcp, views

urlpatterns = [
    path("", views.today, name="today"),
    path("connexion/", auth_views.LoginView.as_view(template_name="crm/login.html", redirect_authenticated_user=True),
         name="login"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("campagne/<str:camp>/", views.switch_camp, name="camp"),
    # Prospects
    path("prospects/", views.prospects, name="prospects"),
    path("prospects/ajouter/", views.add, name="add"),
    path("prospects/export.csv", views.export_csv, name="export"),
    path("p/<int:pk>/", views.prospect, name="prospect"),
    path("p/<int:pk>/statut/", views.set_status, name="set_status"),
    path("p/<int:pk>/resultat/", views.record_result, name="result"),
    path("p/<int:pk>/suite/", views.set_next, name="set_next"),
    path("p/<int:pk>/notes/", views.save_notes, name="notes"),
    path("p/<int:pk>/montants/", views.save_deal, name="deal"),
    path("p/<int:pk>/web/", views.quick_web, name="quick_web"),
    path("p/<int:pk>/modifier/", views.edit_prospect, name="edit"),
    path("p/<int:pk>/mail/", views.mail, name="mail"),
    path("p/<int:pk>/sms/", views.sms, name="sms"),
    path("p/<int:pk>/script/", views.script, name="script"),
    path("p/<int:pk>/maquette/", views.mockup, name="mockup"),
    path("p/<int:pk>/claude/", views.ask_claude, name="ask_claude"),
    path("p/<int:pk>/stop/", views.stop, name="stop"),
    path("maquettes/<int:pk>/supprimer/", views.mockup_delete, name="mockup_delete"),
    path("m/<str:token>/", views.mockup_public, name="mockup_public"),
    # Vues d'ensemble
    path("pipeline/", views.pipeline, name="pipeline"),
    path("chasses/", views.hunts, name="hunts"),
    path("chasses/<int:pk>/", views.hunt, name="hunt"),
    path("claude/", views.claude, name="claude"),
    path("claude/nouveau-lien/", views.new_token, name="new_token"),
    path("reglages/", views.settings_view, name="settings"),
    path("reglages/liste/<int:pk>/retirer/", views.blacklist_remove, name="blacklist_remove"),
    # Connecteur Claude (MCP)
    path("mcp/<str:token>/", mcp.endpoint, name="mcp_token"),
    path("mcp/", mcp.endpoint, name="mcp"),
    # Technique
    path("reglages/sauvegarde/", views.backup_download, name="backup_download"),
    path("healthz", views.healthz, name="healthz"),
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="sw"),
]
