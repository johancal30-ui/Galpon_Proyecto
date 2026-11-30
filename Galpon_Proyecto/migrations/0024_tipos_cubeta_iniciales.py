from django.db import migrations

# Precios de ejemplo: el dueño los cambia desde la pantalla "Precios de cubetas"
TIPOS_INICIALES = [
    ('A', 12000, 1, True),
    ('AA', 13000, 2, True),
    ('AAA', 14000, 3, True),
    ('Jumbo', 15000, 4, True),
    # Para los registros viejos que no tienen tipo. No aparece al crear registros nuevos.
    ('Sin clasificar', 0, 99, False),
]


def crear_tipos(apps, schema_editor):
    TipoCubeta = apps.get_model('Galpon_Proyecto', 'TipoCubeta')
    for nombre, precio, orden, activo in TIPOS_INICIALES:
        TipoCubeta.objects.get_or_create(
            nombre=nombre,
            defaults={'precio': precio, 'orden': orden, 'activo': activo},
        )


def borrar_tipos(apps, schema_editor):
    TipoCubeta = apps.get_model('Galpon_Proyecto', 'TipoCubeta')
    TipoCubeta.objects.filter(nombre__in=[t[0] for t in TIPOS_INICIALES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('Galpon_Proyecto', '0023_tipocubeta'),
    ]

    operations = [
        migrations.RunPython(crear_tipos, borrar_tipos),
    ]