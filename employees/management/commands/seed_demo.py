"""Rebuild the public demo data.

    python manage.py seed_demo

Refuses to run unless DJANGO_DEMO_MODE=True, because it DELETES every account
that is not a superuser (and all leave and attendance) before creating the demo.
"""
from django.core.management.base import BaseCommand, CommandError

from employees.demo import DEMO_ACCOUNTS, DEMO_PASSWORD, build_demo, demo_mode_on


class Command(BaseCommand):
    help = "Delete all non-superuser data and create the public demo company (demo mode only)."

    def handle(self, *args, **options):
        if not demo_mode_on():
            raise CommandError(
                "Demo mode is off. This command deletes all non-superuser data, so it only runs "
                "when DJANGO_DEMO_MODE=True. Never enable that on a site with real data."
            )
        counts = build_demo()
        self.stdout.write(self.style.SUCCESS(
            "Demo ready: {employees} employees, {managers} managers, {leave_requests} leave requests, "
            "{attendance} attendance records.".format(**counts)
        ))
        for account in DEMO_ACCOUNTS:
            self.stdout.write(f"  {account['role']:<9} {account['username']:<14} password: {DEMO_PASSWORD}")
