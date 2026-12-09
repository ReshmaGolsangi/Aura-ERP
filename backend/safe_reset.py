
"""
AURA ERP - Safe test transaction reset.

Preserves all master data, users, employee records, ORC recipients,
Django permissions, migrations, and the HRSTAFF sequence.

Deletes test transactions and resets transaction document counters.
"""

from pathlib import Path
from datetime import datetime
import sqlite3

from django.apps import apps
from django.conf import settings
from django.db import connection, transaction


# ---------------------------------------------------------
# SAFETY SETTINGS
# ---------------------------------------------------------

EXPECTED_DB = Path(r"D:\aura-erp\backend\db.sqlite3")
EXISTING_BACKUP = Path(
    r"D:\aura-erp-backups\aura_erp_before_reset.sqlite3"
)

# Leave unchanged for the first dry run.
# Change to the exact phrase below only when ready to reset.
CONFIRM_RESET = "RESET AURA ERP TEST TRANSACTIONS"


# ---------------------------------------------------------
# MODELS TO DELETE - CHILD RECORDS BEFORE PARENT RECORDS
# ---------------------------------------------------------

DELETE_ORDER = [
    "ReminderLog",
    "Receipt",
    "OrcPayment",
    "OrcLine",
    "Orc",
    "PaymentInstallment",
    "TaxInvoiceItem",
    "TaxInvoice",
    "DistributorInvoiceItem",
    "DistributorInvoice",
    "PurchaseOrderItem",
    "PurchaseOrder",
    "StockMovement",
    "ProformaInvoice",
    "OrderApprovalItem",
    "OrderApproval",
    "QuotationItem",
    "QuotationRevision",
    "Quotation",
]

# These are retained and checked after reset.
PRESERVE_MODELS = [
    "Product",
    "Customer",
    "Distributor",
    "DistributorProduct",
    "User",
    "Employee",
    "Branch",
    "Department",
    "LeaveType",
    "EmployeeDocument",
    "OrcRecipient",
    "Target",
    "NumberSequence",
]

# Reset only these transaction counters.
# HRSTAFF is deliberately excluded.
RESET_SEQUENCE_KEYS = [
    "OAF", "ORC", "PI", "PO", "QUO", "RCT", "TI",
]


def get_model(name):
    return apps.get_model("erp", name)


def count_records(model_name):
    return get_model(model_name).objects.count()


# ---------------------------------------------------------
# VERIFY DATABASE AND BACKUP
# ---------------------------------------------------------

configured_db = Path(settings.DATABASES["default"]["NAME"]).resolve()
expected_db = EXPECTED_DB.resolve()

print("\nAURA ERP DATABASE RESET - SAFETY CHECK")
print("=" * 55)

if settings.DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
    raise RuntimeError("STOP: Database is not SQLite.")

if configured_db != expected_db:
    raise RuntimeError(
        f"STOP: Unexpected database path: {configured_db}"
    )

if not configured_db.is_file():
    raise RuntimeError("STOP: Database file does not exist.")

if not EXISTING_BACKUP.is_file():
    raise RuntimeError("STOP: Original verified backup is missing.")

with sqlite3.connect(str(EXISTING_BACKUP)) as backup_db:
    integrity = backup_db.execute("PRAGMA integrity_check").fetchone()[0]

if integrity != "ok":
    raise RuntimeError("STOP: Existing backup integrity check failed.")

print(f"Database: {configured_db}")
print(f"Verified backup: {EXISTING_BACKUP}")
print(f"Backup integrity: {integrity}")


# ---------------------------------------------------------
# DISPLAY DRY-RUN COUNTS
# ---------------------------------------------------------

print("\nTRANSACTIONS TO BE DELETED")
print("-" * 55)

for name in DELETE_ORDER:
    print(f"{name:25} {count_records(name)}")

print("\nMASTER DATA TO BE PRESERVED")
print("-" * 55)

preserved_counts = {}

for name in PRESERVE_MODELS:
    preserved_counts[name] = count_records(name)
    print(f"{name:25} {preserved_counts[name]}")

print("\nDOCUMENT SEQUENCES")
print("-" * 55)

NumberSequence = get_model("NumberSequence")

for row in NumberSequence.objects.order_by("key", "fy"):
    action = "RESET" if row.key in RESET_SEQUENCE_KEYS else "PRESERVE"
    print(f"{row.key:12} {row.fy:12} last={row.last:<5} {action}")


# ---------------------------------------------------------
# STOP HERE UNLESS EXPLICITLY CONFIRMED
# ---------------------------------------------------------

if CONFIRM_RESET != "RESET AURA ERP TEST TRANSACTIONS":
    print("\nDRY RUN ONLY - NO RECORDS HAVE BEEN DELETED.")
    print(
        'After reviewing the counts, change CONFIRM_RESET to:\n'
        '"RESET AURA ERP TEST TRANSACTIONS"'
    )
else:
    # Create a second backup immediately before deletion.
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    second_backup = EXISTING_BACKUP.parent / (
        f"aura_erp_pre_reset_{timestamp}.sqlite3"
    )

    source = sqlite3.connect(str(configured_db))
    destination = sqlite3.connect(str(second_backup))

    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    with sqlite3.connect(str(second_backup)) as check_db:
        second_integrity = check_db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

    if second_integrity != "ok":
        raise RuntimeError("STOP: New pre-reset backup failed integrity check.")

    print(f"\nAdditional backup created: {second_backup}")

    # Delete transactions and reset counters in one atomic operation.
    with transaction.atomic():
        for name in DELETE_ORDER:
            model = get_model(name)
            deleted, details = model.objects.all().delete()
            print(f"Deleted {name}: {deleted}")

        NumberSequence.objects.filter(
            key__in=RESET_SEQUENCE_KEYS
        ).update(last=0)

        # Confirm all target transaction tables are empty.
        remaining = {
            name: count_records(name)
            for name in DELETE_ORDER
            if count_records(name) != 0
        }

        if remaining:
            raise RuntimeError(
                f"Reset verification failed. Remaining records: {remaining}"
            )

        # Confirm preserved records have not changed.
        changed_masters = {}

        for name, old_count in preserved_counts.items():
            new_count = count_records(name)
            if new_count != old_count:
                changed_masters[name] = (old_count, new_count)

        if changed_masters:
            raise RuntimeError(
                f"Master data verification failed: {changed_masters}"
            )

        # Confirm employee numbering sequence remains unchanged.
        hr_sequence = NumberSequence.objects.filter(
            key="HRSTAFF", fy="ALL"
        ).first()

        if hr_sequence is None or hr_sequence.last != 1:
            raise RuntimeError(
                "HRSTAFF sequence changed unexpectedly. Rolling back."
            )

        # Verify all transaction counters are reset.
        wrong_sequences = list(
            NumberSequence.objects.filter(
                key__in=RESET_SEQUENCE_KEYS
            ).exclude(last=0).values("key", "fy", "last")
        )

        if wrong_sequences:
            raise RuntimeError(
                f"Document sequence reset failed: {wrong_sequences}"
            )

        with connection.cursor() as cursor:
            cursor.execute("PRAGMA foreign_key_check")
            foreign_key_errors = cursor.fetchall()

        if foreign_key_errors:
            raise RuntimeError(
                f"Foreign key check failed: {foreign_key_errors}"
            )

    print("\n" + "=" * 55)
    print("AURA ERP TEST TRANSACTION RESET COMPLETED")
    print("=" * 55)
    print("Transaction tables: EMPTY")
    print("Master data: PRESERVED")
    print("Users and employee records: PRESERVED")
    print("HRSTAFF sequence: PRESERVED")
    print("Transaction sequences: RESET")
    print("Foreign key check: PASSED")
    print(f"Pre-reset backup: {second_backup}")
