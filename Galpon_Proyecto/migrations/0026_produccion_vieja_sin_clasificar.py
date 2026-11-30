from django.db import migrations


def viejos_a_sin_clasificar(apps, schema_editor):
    """Cada registro de producción que ya existía se marca como 'Sin clasificar'."""
    RegistroProduccion = apps.get_model('Galpon_Proyecto', 'RegistroProduccion')
    ProduccionTipo = apps.get_model('Galpon_Proyecto', 'ProduccionTipo')
    TipoCubeta = apps.get_model('Galpon_Proyecto', 'TipoCubeta')

    sin_clasificar, _ = TipoCubeta.objects.get_or_create(
        nombre='Sin clasificar',
        defaults={'precio': 0, 'orden': 99, 'activo': False},
    )
    for registro in RegistroProduccion.objects.filter(detalles__isnull=True):
        ProduccionTipo.objects.create(
            registro=registro,
            tipo=sin_clasificar,
            huevos=registro.cantidad_huevos,
            cubetas=registro.cantidad_cubetas,
            sobrantes=0,
        )


def deshacer(apps, schema_editor):
    ProduccionTipo = apps.get_model('Galpon_Proyecto', 'ProduccionTipo')
    ProduccionTipo.objects.filter(tipo__nombre='Sin clasificar').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('Galpon_Proyecto', '0025_producciontipo'),
    ]

    operations = [
        migrations.RunPython(viejos_a_sin_clasificar, deshacer),
    ]