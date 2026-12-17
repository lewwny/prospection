"""Middleware de l'appli."""


class HealthCheck:
    """Répond à /healthz avant la vérification du nom de domaine (ALLOWED_HOSTS).

    Les sondes des hébergeurs (Render, Docker) appellent l'appli par son adresse interne,
    inconnue d'ALLOWED_HOSTS : sans ce raccourci, elles recevraient une erreur 400 et
    l'hébergeur croirait l'appli en panne.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/healthz":
            from .views import healthz

            return healthz(request)
        return self.get_response(request)
