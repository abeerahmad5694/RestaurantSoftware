# sale/urls.py
from django.urls import path
from . import views, deals, touch_pos
from apps.sale.api.invoice_crud import save_bill ,get_bill ,delete_sale_bill
from apps.sale.api.cart import add_cart , speed_test
app_name = "sale"

urlpatterns = [
    path('', views.sale_page, name='main_sale'),

    path('speed-test/', speed_test, name='speed_test'),
    path("Pos_features/", views.get_features, name="Pos_features"),


]
# apis
urlpatterns +=[
    path('api/add_cart/', add_cart, name='add_cart'),
    path("api/save_bills/", save_bill, name="save_bill"),
    path('api/get_bill/<str:bill_no>/',get_bill,name="get_bill"),

    path("api/delete_sale_bill/<str:pur_inv>/<int:bill_no>/",delete_sale_bill,name="delete_sale_bill"),
]

# ── Touch POS (restaurant) ───────────────────────────────────────────────────
urlpatterns += [
    path('touch/', touch_pos.touch_pos_page, name='touch_pos'),

    path('touch/api/tables/', touch_pos.api_tables, name='touch_tables'),
    path('touch/api/order/<int:bill_no>/', touch_pos.api_order, name='touch_order'),
    path('touch/api/save-order/', touch_pos.api_save_order, name='touch_save_order'),
    path('touch/api/close-order/', touch_pos.api_close_order, name='touch_close_order'),
    path('touch/api/release-table/', touch_pos.api_release_table, name='touch_release_table'),
    path('touch/api/heal/', touch_pos.api_heal_settled, name='touch_heal'),
]

# ── Deals ────────────────────────────────────────────────────────────────────
urlpatterns += [
    path('deals/', deals.deals_page, name='deals'),
    path('deals/new/', deals.deal_form, name='deal_new'),
    path('deals/<int:inv_id>/', deals.deal_form, name='deal_edit'),
    path('deals/save/', deals.deal_save, name='deal_save'),
    path('deals/toggle/', deals.deal_toggle, name='deal_toggle'),
    path('deals/delete/', deals.deal_delete, name='deal_delete'),
    path('deals/api/items/', deals.api_items, name='deal_api_items'),
    path('deals/api/list/', deals.api_deals, name='deal_api_list'),
]
