from django.db import migrations


def ventas_a_sin_clasificar(apps, schema_editor):
    """Las ventas que ya existían se marcan como 'Sin clasificar'."""
    Venta = apps.get_model('Galpon_Proyecto', 'Venta')
    TipoCubeta = apps.get_model('Galpon_Proyecto', 'TipoCubeta')
    sin_clasificar, _ = TipoCubeta.objects.get_or_create(
        nombre='Sin clasificar',
        defaults={'precio': 0, 'orden': 99, 'activo': False},
    )
    Venta.objects.filter(tipo__isnull=True).update(tipo=sin_clasificar)


def deshacer(apps, schema_editor):
    Venta = apps.get_model('Galpon_Proyecto', 'Venta')
    Venta.objects.filter(tipo__nombre='Sin clasificar').update(tipo=None)


class Migration(migrations.Migration):
    """Paso 2: copia 'Sin clasificar' en las ventas viejas."""

    dependencies = [
        ('Galpon_Proyecto', '0027_venta_tipo_paso1'),
    ]

    operations = [
        migrations.RunPython(ventas_a_sin_clasificar, deshacer),
    ]