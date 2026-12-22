from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("taxation", "0001_initial"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="taxaccountmapping",
            constraint=models.UniqueConstraint(
                fields=("account",),
                name="uq_tax_mapping_account",
            ),
        ),
    ]
