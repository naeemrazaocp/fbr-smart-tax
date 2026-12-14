import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounting", "0002_initial"),
        ("inventory", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="InventoryAccountMapping",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("adjustment_gain_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inventory_gain_mappings", to="accounting.account")),
                ("adjustment_loss_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inventory_loss_mappings", to="accounting.account")),
                ("cost_of_goods_sold_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inventory_cogs_mappings", to="accounting.account")),
                ("goods_received_clearing_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inventory_grni_mappings", to="accounting.account")),
                ("inventory_asset_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inventory_asset_mappings", to="accounting.account")),
                ("tenant", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="inventory_account_mapping", to="tenants.tenant")),
            ],
        ),
        migrations.AddField(
            model_name="stockmovement",
            name="journal_entry",
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="source_stock_movement", to="accounting.journalentry"),
        ),
    ]
