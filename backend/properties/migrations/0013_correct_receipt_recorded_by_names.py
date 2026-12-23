from django.db import migrations


def correct_recorded_by_names(apps, schema_editor):
    Receipt = apps.get_model("properties", "Receipt")
    db_alias = schema_editor.connection.alias
    pending = []
    receipts = Receipt.objects.using(db_alias).select_related("recorded_by").iterator()
    for receipt in receipts:
        username = receipt.recorded_by.username
        if receipt.recorded_by_name != username:
            receipt.recorded_by_name = username
            pending.append(receipt)
        if len(pending) >= 1000:
            Receipt.objects.using(db_alias).bulk_update(pending, ["recorded_by_name"])
            pending = []
    if pending:
        Receipt.objects.using(db_alias).bulk_update(pending, ["recorded_by_name"])


class Migration(migrations.Migration):
    dependencies = [
        ("properties", "0012_backfill_rent_invoices_receipts"),
    ]

    operations = [
        migrations.RunPython(correct_recorded_by_names, migrations.RunPython.noop),
    ]
