from django.db import migrations
from django.db.models import Sum


def dar_por_pagadas(apps, schema_editor):
    Cliente = apps.get_model('Galpon_Proyecto', 'Cliente')
    Venta = apps.get_model('Galpon_Proyecto', 'Venta')
    Abono = apps.get_model('Galpon_Proyecto', 'Abono')

    for cliente in Cliente.objects.all():
        total = Venta.objects.filter(cliente=cliente).aggregate(t=Sum('total'))['t']
        if total:
            Abono.objects.create(
                cliente=cliente,
                monto=total,
                nota='Saldo inicial: ventas anteriores dadas por pagadas',
            )


def revertir(apps, schema_editor):
    Abono = apps.get_model('Galpon_Proyecto', 'Abono')
    Abono.objects.filter(nota__startswith='Saldo inicial').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('Galpon_Proyecto', '0021_abono'),
    ]

    operations = [
        migrations.RunPython(dar_por_pagadas, revertir),
    ]