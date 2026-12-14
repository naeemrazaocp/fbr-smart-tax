from apps.inventory.permissions import InventoryAccessPermission, InventorySetupPermission


class SalesAccessPermission(InventoryAccessPermission):
    message = "You do not have access to this tenant's sales records."


class SalesManagePermission(InventorySetupPermission):
    message = "An Owner, Administrator, or Accountant role is required to manage sales records."
