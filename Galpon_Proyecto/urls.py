from django.urls import path
from . import views

urlpatterns = [
    # Consumo (Jhon)
    path('consumo/', views.registrar_consumo, name='registrar_consumo'),

    # Producción (Johan)
    path('produccion/', views.registrar_produccion, name='registrar_produccion'),
    path('produccion/editar/<int:pk>/', views.editar_produccion, name='editar_produccion'),
    path('produccion/eliminar/<int:pk>/', views.eliminar_produccion, name='eliminar_produccion'),
    path('precios/', views.precios_cubeta, name='precios_cubeta'),

    # descargar reporte (JOHAN)
    path('reporte-excel/', views.descargar_reporte_excel, name='descargar_reporte_excel'),

    # JOHAN CLIENTESS
    path('clientes/', views.registrar_cliente, name='registrar_cliente'),
    path('clientes/rapido/', views.crear_cliente_rapido, name='crear_cliente_rapido'),
    path('clientes/<int:pk>/', views.detalle_cliente, name='detalle_cliente'),
    path('abonos/eliminar/<int:pk>/', views.eliminar_abono, name='eliminar_abono'),
    
    # Mortalidad (Jeffry)
    path('mortalidad/', views.mortalidad_lista, name='mortalidad_lista'),
    path('mortalidad/registrar/', views.mortalidad_registrar, name='mortalidad_registrar'),
    path('mortalidad/editar/<int:pk>/', views.mortalidad_editar, name='mortalidad_editar'), # <-- NUEVA
    path('mortalidad/eliminar/<int:pk>/', views.mortalidad_eliminar, name='mortalidad_eliminar'),
     # Ventas (Andrés)
    path('ventas/', views.registrar_venta, name='registrar_venta'),
    path('ventas/editar/<int:pk>/', views.editar_venta, name='editar_venta'),
    path('ventas/eliminar/<int:pk>/', views.eliminar_venta, name='eliminar_venta'),

    #alimento(andres)
    path('alimento/', views.registrar_alimento, name='registrar_alimento'),
    path('alimento/editar/<int:pk>/', views.editar_alimento, name='editar_alimento'),
    path('alimento/eliminar/<int:pk>/', views.eliminar_alimento, name='eliminar_alimento'),
    
    # Inventario y alertas de stock (Jhon)
    path('inventario/', views.inventario, name='inventario'),
    path('inventario/agregar/', views.agregar_bultos, name='agregar_bultos'),
    path('inventario/gallinas/registrar/', views.registrar_gallinas_etapa, name='registrar_gallinas_etapa'),
    path('inventario/gallinas/mover/', views.mover_lote_etapa, name='mover_lote_etapa'),

    # Gastos operativos (Andrés - KAN-14)
    path('gastos/', views.registrar_gasto, name='registrar_gasto'),
    path('gastos/editar/<int:pk>/', views.editar_gasto, name='editar_gasto'),
    path('gastos/eliminar/<int:pk>/', views.eliminar_gasto, name='eliminar_gasto'),

        # Vacunación (Jeffry)
    path('vacunacion/', views.vacunacion_lista, name='vacunacion_lista'),
    path('vacunacion/registrar/', views.vacunacion_registrar, name='vacunacion_registrar'),
    path('vacunacion/editar/<int:pk>/', views.vacunacion_editar, name='vacunacion_editar'),
    path('vacunacion/eliminar/<int:pk>/', views.vacunacion_eliminar, name='vacunacion_eliminar'),

        # Reportes (Jeffry)
    path('reportes/rentabilidad/', views.reporte_rentabilidad, name='reporte_rentabilidad'),
        
        #etapas de gallinas
    path('inventario/gallinas/registrar/', views.registrar_gallinas_etapa, name='registrar_gallinas_etapa'),
    path('inventario/gallinas/mover/', views.mover_lote_etapa, name='mover_lote_etapa'),
]