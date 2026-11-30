"""Send payment reminders (e-mail + WhatsApp). Run twice a day (see SETUP_REMINDER_SCHEDULER.bat).

Schedule per instalment: 5, 4, 3 and 2 days before the due date, on the due date, then twice daily while overdue.
Safe to run repeatedly: a reminder slot is never sent twice.
"""
from django.core.management.base import BaseCommand

from erp.workflow import run_reminders


class Command(BaseCommand):
    help = "Send due payment reminders by e-mail and WhatsApp."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would be sent without sending.")

    def handle(self, *args, **opts):
        r = run_reminders(dry_run=opts["dry_run"])
        for line in r["details"]:
            self.stdout.write("  " + line)
        self.stdout.write(self.style.SUCCESS(
            f"Checked {r['checked']} open instalment(s): {r['sent']} sent, {r['skipped']} skipped, {r['failed']} failed."))
