"""Back up all application data to a compressed JSON file.

    python manage.py backup                 # writes to BACKUP_DIR (default: ./backups)
    python manage.py backup --dir D:\\ems    # somewhere else
    python manage.py loaddata backups\\ems-YYYYmmdd-HHMMSS.json.gz   # restore

Works the same on SQLite and PostgreSQL, and a backup from one can be restored
into the other. Old backups beyond BACKUP_KEEP (default 14) are deleted.
Schedule it daily with Windows Task Scheduler or cron.
"""
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

# Data Django rebuilds by itself, or that is not worth restoring.
EXCLUDED = [
    "contenttypes",
    "auth.permission",
    "sessions",
    "admin.logentry",
    "axes",
]


class Command(BaseCommand):
    help = "Write a compressed backup of the database to BACKUP_DIR and prune old backups."

    def add_arguments(self, parser):
        parser.add_argument("--dir", help="Folder to write the backup to (default: settings.BACKUP_DIR).")
        parser.add_argument(
            "--keep", type=int, help="How many backups to keep (default: settings.BACKUP_KEEP)."
        )

    def handle(self, *args, **options):
        backup_dir = Path(options["dir"] or settings.BACKUP_DIR)
        keep = options["keep"] if options["keep"] is not None else settings.BACKUP_KEEP
        backup_dir.mkdir(parents=True, exist_ok=True)

        stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
        path = backup_dir / f"ems-{stamp}.json.gz"
        call_command(
            "dumpdata",
            natural_foreign=True,
            natural_primary=True,
            exclude=EXCLUDED,
            indent=1,
            output=str(path),
            verbosity=0,
        )
        self.stdout.write(self.style.SUCCESS(f"Backup written: {path}"))

        if keep > 0:
            backups = sorted(backup_dir.glob("ems-*.json.gz"), reverse=True)
            for old in backups[keep:]:
                old.unlink()
                self.stdout.write(f"Deleted old backup: {old.name}")
