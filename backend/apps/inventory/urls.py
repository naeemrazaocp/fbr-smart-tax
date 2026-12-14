from django.urls import path
from .views import (
    InventoryAccountMappingView,
    ProductCategoryListCreateView,
    ProductListCreateView,
    StockMovementListCreateView,
    StockMovementPostView,
    StockOnHandView,
    WarehouseListCreateView,
)

urlpatterns = [
    path("account-mapping/", InventoryAccountMappingView.as_view(), name="inventory-account-mapping"),
    path("categories/", ProductCategoryListCreateView.as_view(), name="inventory-categories"),
    path("products/", ProductListCreateView.as_view(), name="inventory-products"),
    path("warehouses/", WarehouseListCreateView.as_view(), name="inventory-warehouses"),
    path("movements/", StockMovementListCreateView.as_view(), name="stock-movements"),
    path("movements/<int:movement_id>/post/", StockMovementPostView.as_view(), name="stock-movement-post"),
    path("stock-on-hand/", StockOnHandView.as_view(), name="stock-on-hand"),
]
