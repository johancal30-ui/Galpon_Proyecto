from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('Galpon_Proyecto', '0021_merge_clasificacion_y_cliente'),
    ]

    operations = [
        # El valor anterior era un default de Python, sin default en la base.
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterField(
                    model_name='registroconsumo',
                    name='poblacion_gallinas',
                    field=models.PositiveIntegerField(),
                ),
            ],
        ),
    ]
