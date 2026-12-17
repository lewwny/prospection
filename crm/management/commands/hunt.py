from django.core.management.base import BaseCommand, CommandError

from crm import hunting


class Command(BaseCommand):
    help = "Lance une chasse et attend la fin : rge | sirene | local | osm"

    def add_arguments(self, parser):
        parser.add_argument("kind", choices=["rge", "sirene", "local", "osm"])
        parser.add_argument("--limit", type=int, default=300)
        parser.add_argument("--depts", default="", help="ex. 59,62,75")
        parser.add_argument("--sectors", default="", help="ex. therapeute,coach")
        parser.add_argument("--months", type=int, default=18)
        parser.add_argument("--radius", type=float, default=0)
        parser.add_argument("--no-osm", action="store_true")

    def handle(self, *args, **o):
        params = {"limit": o["limit"], "depts": [d for d in o["depts"].split(",") if d.strip()],
                  "sectors": [s for s in o["sectors"].split(",") if s.strip()], "months": o["months"],
                  "osm": not o["no_osm"]}
        if o["radius"]:
            params["radius"] = o["radius"]
        h = hunting.start(o["kind"], params, run_now=True)
        self.stdout.write(h.log)
        if h.status != "done":
            raise CommandError(h.progress)
