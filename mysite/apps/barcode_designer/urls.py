from django.urls import path
from . import views

app_name = 'barcode_designer'

urlpatterns = [
    path('', views.barcode_studio, name='index'),
    path('api/load-bill/', views.load_bill_items, name='load_bill'),
    path('api/item/<int:inv_id>/', views.get_item_detail, name='item_detail'),
    path('api/save-template/', views.save_template, name='save_template'),
]
