from apps.inventory.permissions import InventoryAccessPermission, InventorySetupPermission


class PurchasingAccessPermission(InventoryAccessPermission):
    message = "You do not have access to this tenant's purchasing records."


class PurchasingManagePermission(InventorySetupPermission):
    message = "An Owner, Administrator, or Accountant role is required to manage purchasing records."
