from apps.inventory.permissions import InventoryAccessPermission, InventorySetupPermission


class TreasuryAccessPermission(InventoryAccessPermission):
    message = "You do not have access to this tenant's treasury records."


class TreasuryManagePermission(InventorySetupPermission):
    message = "An Owner, Administrator, or Accountant role is required to manage cash, receipts, and payments."
