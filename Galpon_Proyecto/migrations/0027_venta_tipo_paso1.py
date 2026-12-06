from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Paso 1: la venta recibe el campo tipo, por ahora puede quedar vacío."""

    dependencies = [
        ('Galpon_Proyecto', '0026_produccion_vieja_sin_clasificar'),
    ]

    operations = [
        migrations.AddField(
            model_name='venta',
            name='tipo',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='ventas',
                to='Galpon_Proyecto.tipocubeta',
            ),
        ),
    ]