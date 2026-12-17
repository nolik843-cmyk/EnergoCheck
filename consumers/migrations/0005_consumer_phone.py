from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("consumers", "0004_consumptionanomaly"),
    ]

    operations = [
        migrations.AddField(
            model_name="consumer",
            name="phone",
            field=models.CharField(blank=True, max_length=32),
        ),
    ]
