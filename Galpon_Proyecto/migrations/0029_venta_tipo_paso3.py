from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Paso 3: ahora toda venta tiene tipo (ya no puede quedar vacío)."""

    dependencies = [
        ('Galpon_Proyecto', '0028_venta_tipo_datos'),
    ]

    operations = [
        migrations.AlterField(
            model_name='venta',
            name='tipo',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='ventas',
                to='Galpon_Proyecto.tipocubeta',
            ),
        ),
    ]