from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from .models import Membership, Tenant
from .permissions import IsTenantAdmin

User = get_user_model()


class TenantAccessTests(APITestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username="user-a", email="a@example.test", password="Strong-test-pass-123")
        self.user_b = User.objects.create_user(username="user-b", email="b@example.test", password="Strong-test-pass-456")
        self.tenant_a = Tenant.objects.create(name="Company A", slug="company-a")
        self.tenant_b = Tenant.objects.create(name="Company B", slug="company-b")
        Membership.objects.create(tenant=self.tenant_a, user=self.user_a, role=Membership.Role.OWNER)
        Membership.objects.create(tenant=self.tenant_b, user=self.user_b, role=Membership.Role.OWNER)

    def test_member_can_read_own_tenant(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.get(reverse("tenant-detail", kwargs={"tenant_id": self.tenant_a.id}))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_user_cannot_read_another_tenant(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.get(reverse("tenant-detail", kwargs={"tenant_id": self.tenant_b.id}))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_deactivated_member_cannot_read_tenant(self):
        membership = Membership.objects.get(tenant=self.tenant_a, user=self.user_a)
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        self.client.force_authenticate(self.user_a)
        response = self.client.get(reverse("tenant-detail", kwargs={"tenant_id": self.tenant_a.id}))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_member_cannot_read_inactive_tenant(self):
        self.tenant_a.status = Tenant.Status.SUSPENDED
        self.tenant_a.save(update_fields=["status"])
        self.client.force_authenticate(self.user_a)
        response = self.client.get(reverse("tenant-detail", kwargs={"tenant_id": self.tenant_a.id}))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_membership_list_excludes_deactivated_memberships(self):
        membership = Membership.objects.get(tenant=self.tenant_a, user=self.user_a)
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        self.client.force_authenticate(self.user_a)
        response = self.client.get(reverse("my-tenants"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])

    def test_tenant_creation_assigns_owner_membership(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.post(reverse("tenant-register"), {"name": "New Company", "slug": "new-company"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Membership.objects.filter(tenant_id=response.data["id"], user=self.user_a, role=Membership.Role.OWNER).exists())

    def test_membership_list_only_returns_current_users_tenants(self):
        self.client.force_authenticate(self.user_a)
        response = self.client.get(reverse("my-tenants"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(str(response.data[0]["tenant"]["id"]), str(self.tenant_a.id))


class TenantRolePermissionTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", email="owner@example.test", password="Strong-test-pass-123")
        self.accountant = User.objects.create_user(username="accountant", email="accountant@example.test", password="Strong-test-pass-456")
        self.tenant = Tenant.objects.create(name="Role Test Co", slug="role-test-co")
        Membership.objects.create(tenant=self.tenant, user=self.owner, role=Membership.Role.OWNER)
        Membership.objects.create(tenant=self.tenant, user=self.accountant, role=Membership.Role.ACCOUNTANT)

    def test_owner_passes_admin_permission(self):
        from types import SimpleNamespace
        permission = IsTenantAdmin()
        request = SimpleNamespace(user=self.owner)
        view = SimpleNamespace(kwargs={"tenant_id": self.tenant.id})
        self.assertTrue(permission.has_permission(request, view))

    def test_accountant_does_not_pass_admin_permission(self):
        from types import SimpleNamespace
        permission = IsTenantAdmin()
        request = SimpleNamespace(user=self.accountant)
        view = SimpleNamespace(kwargs={"tenant_id": self.tenant.id})
        self.assertFalse(permission.has_permission(request, view))


class TenantMemberManagementTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", email="owner@example.test", password="Strong-test-pass-123")
        self.admin = User.objects.create_user(username="admin", email="admin@example.test", password="Strong-test-pass-456")
        self.accountant = User.objects.create_user(username="accountant", email="accountant@example.test", password="Strong-test-pass-789")
        self.new_user = User.objects.create_user(username="new-user", email="new@example.test", password="Strong-test-pass-000")
        self.other_owner = User.objects.create_user(username="other-owner", email="other@example.test", password="Strong-test-pass-111")
        self.tenant = Tenant.objects.create(name="Members Co", slug="members-co")
        Membership.objects.create(tenant=self.tenant, user=self.owner, role=Membership.Role.OWNER)
        self.admin_membership = Membership.objects.create(tenant=self.tenant, user=self.admin, role=Membership.Role.ADMIN)
        self.accountant_membership = Membership.objects.create(tenant=self.tenant, user=self.accountant, role=Membership.Role.ACCOUNTANT)
        Membership.objects.create(tenant=self.tenant, user=self.other_owner, role=Membership.Role.OWNER)
        self.list_url = reverse("tenant-members", kwargs={"tenant_id": self.tenant.id})

    def test_owner_can_list_members(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 4)

    def test_owner_can_add_existing_user_as_staff(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.list_url, {"email": "NEW@example.test", "role": "staff"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Membership.objects.filter(tenant=self.tenant, user=self.new_user, role="staff").exists())

    def test_owner_can_grant_admin_role(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.list_url, {"email": self.new_user.email, "role": "admin"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_admin_cannot_grant_admin_role(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(self.list_url, {"email": self.new_user.email, "role": "admin"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_accountant_cannot_list_members(self):
        self.client.force_authenticate(self.accountant)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_cross_tenant_member_management_is_forbidden(self):
        foreign_tenant = Tenant.objects.create(name="Foreign Co", slug="foreign-co")
        Membership.objects.create(tenant=foreign_tenant, user=self.other_owner, role=Membership.Role.OWNER)
        self.client.force_authenticate(self.owner)
        response = self.client.get(reverse("tenant-members", kwargs={"tenant_id": foreign_tenant.id}))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_cannot_modify_another_admin(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch(
            reverse("tenant-member-detail", kwargs={"tenant_id": self.tenant.id, "membership_id": self.admin_membership.id}),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_cannot_be_deactivated_through_member_api(self):
        owner_membership = Membership.objects.get(tenant=self.tenant, user=self.owner)
        self.client.force_authenticate(self.other_owner)
        response = self.client.patch(
            reverse("tenant-member-detail", kwargs={"tenant_id": self.tenant.id, "membership_id": owner_membership.id}),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_can_deactivate_staff_and_reactivate(self):
        self.client.force_authenticate(self.owner)
        url = reverse("tenant-member-detail", kwargs={"tenant_id": self.tenant.id, "membership_id": self.accountant_membership.id})
        response = self.client.patch(url, {"is_active": False}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["is_active"])
        response = self.client.patch(url, {"is_active": True}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["is_active"])

    def test_duplicate_membership_is_rejected(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.list_url, {"email": self.admin.email, "role": "staff"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)


from datetime import timedelta
from urllib.parse import urlsplit, parse_qs
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from .models import TenantInvitation


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class TenantInvitationTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="invite-owner", email="invite-owner@example.test", password="Strong-test-pass-123")
        self.admin = User.objects.create_user(username="invite-admin", email="invite-admin@example.test", password="Strong-test-pass-456")
        self.recipient = User.objects.create_user(username="invite-recipient", email="recipient@example.test", password="Strong-test-pass-789")
        self.other = User.objects.create_user(username="invite-other", email="other-recipient@example.test", password="Strong-test-pass-000")
        self.tenant = Tenant.objects.create(name="Invitation Co", slug="invitation-co")
        Membership.objects.create(tenant=self.tenant, user=self.owner, role=Membership.Role.OWNER)
        Membership.objects.create(tenant=self.tenant, user=self.admin, role=Membership.Role.ADMIN)
        self.invite_url = reverse("tenant-invitations", kwargs={"tenant_id": self.tenant.id})
        self.accept_url = reverse("tenant-invitation-accept")

    def create_invitation(self, role="staff"):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.invite_url, {"email": self.recipient.email, "role": role}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        token = parse_qs(urlsplit(mail.outbox[-1].body.split("open this link to accept: ", 1)[1].splitlines()[0]).query)["token"][0]
        return response, token

    def test_owner_can_invite_and_email_is_sent(self):
        response, token = self.create_invitation()
        self.assertTrue(token)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.recipient.email])
        self.assertEqual(response.data["role"], "staff")
        self.assertFalse(TenantInvitation.objects.get().token_digest == token)

    def test_invited_user_can_accept(self):
        _, token = self.create_invitation("accountant")
        self.client.force_authenticate(self.recipient)
        response = self.client.post(self.accept_url, {"token": token}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["role"], "accountant")
        self.assertTrue(TenantInvitation.objects.get().accepted_at)

    def test_wrong_account_cannot_accept_invitation(self):
        _, token = self.create_invitation()
        self.client.force_authenticate(self.other)
        response = self.client.post(self.accept_url, {"token": token}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_invitation_cannot_be_reused(self):
        _, token = self.create_invitation()
        self.client.force_authenticate(self.recipient)
        first = self.client.post(self.accept_url, {"token": token}, format="json")
        second = self.client.post(self.accept_url, {"token": token}, format="json")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)

    def test_expired_invitation_is_rejected(self):
        _, token = self.create_invitation()
        invitation = TenantInvitation.objects.get()
        invitation.expires_at = timezone.now() - timedelta(minutes=1)
        invitation.save(update_fields=["expires_at"])
        self.client.force_authenticate(self.recipient)
        response = self.client.post(self.accept_url, {"token": token}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_cannot_invite_another_admin(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(self.invite_url, {"email": self.recipient.email, "role": "admin"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_new_invitation_revokes_previous_pending_invitation(self):
        self.create_invitation()
        old_invitation = TenantInvitation.objects.get()
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.invite_url, {"email": self.recipient.email, "role": "viewer"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        old_invitation.refresh_from_db()
        self.assertIsNotNone(old_invitation.revoked_at)


class TenantCreationThrottleTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="tenant-throttle-user",
            email="tenant-throttle@example.test",
            password="Strong-test-pass-123",
        )
        self.client.force_authenticate(self.user)

    def test_tenant_creation_is_rate_limited(self):
        from django.core.cache import cache

        cache.clear()
        responses = []
        for index in range(6):
            responses.append(
                self.client.post(
                    reverse("tenant-register"),
                    {"name": f"Throttle Company {index}", "slug": f"throttle-company-{index}"},
                    format="json",
                )
            )

        self.assertEqual(
            [response.status_code for response in responses[:5]],
            [status.HTTP_201_CREATED] * 5,
        )
        self.assertEqual(responses[5].status_code, status.HTTP_429_TOO_MANY_REQUESTS)



class CrossAppRolePermissionMatrixTests(APITestCase):
    """Keep role policy consistent across tenant-scoped business modules."""

    def setUp(self):
        self.tenant = Tenant.objects.create(name="Permission Matrix Co", slug="permission-matrix-co")
        self.users = {}
        for role in Membership.Role.values:
            user = User.objects.create_user(
                username=f"matrix-{role}",
                email=f"matrix-{role}@example.test",
                password="Strong-test-pass-123",
            )
            Membership.objects.create(tenant=self.tenant, user=user, role=role)
            self.users[role] = user

    def permission_request(self, role, method):
        from types import SimpleNamespace
        return (
            SimpleNamespace(user=self.users[role], method=method),
            SimpleNamespace(kwargs={"tenant_id": self.tenant.id}),
        )

    def test_staff_can_read_but_cannot_manage_finance_and_master_data(self):
        from apps.accounting.permissions import CanManageAccountingOrReadOnly
        from apps.inventory.permissions import InventoryAccessPermission, InventorySetupPermission
        from apps.sales.permissions import SalesManagePermission
        from apps.purchasing.permissions import PurchasingManagePermission
        from apps.treasury.permissions import TreasuryManagePermission

        request, view = self.permission_request(Membership.Role.STAFF, "GET")
        for permission_class in (
            CanManageAccountingOrReadOnly,
            InventoryAccessPermission,
            InventorySetupPermission,
            SalesManagePermission,
            PurchasingManagePermission,
            TreasuryManagePermission,
        ):
            with self.subTest(permission=permission_class.__name__, method="GET"):
                self.assertTrue(permission_class().has_permission(request, view))

        request, view = self.permission_request(Membership.Role.STAFF, "POST")
        for permission_class in (
            CanManageAccountingOrReadOnly,
            InventorySetupPermission,
            SalesManagePermission,
            PurchasingManagePermission,
            TreasuryManagePermission,
        ):
            with self.subTest(permission=permission_class.__name__, method="POST"):
                self.assertFalse(permission_class().has_permission(request, view))

        # Staff may prepare a draft stock movement; posting uses InventorySetupPermission.
        self.assertTrue(InventoryAccessPermission().has_permission(request, view))

    def test_viewer_is_read_only_across_tenant_modules(self):
        from apps.accounting.permissions import CanManageAccountingOrReadOnly
        from apps.inventory.permissions import InventoryAccessPermission, InventorySetupPermission
        from apps.sales.permissions import SalesManagePermission
        from apps.purchasing.permissions import PurchasingManagePermission
        from apps.treasury.permissions import TreasuryManagePermission

        request, view = self.permission_request(Membership.Role.VIEWER, "GET")
        for permission_class in (
            CanManageAccountingOrReadOnly,
            InventoryAccessPermission,
            InventorySetupPermission,
            SalesManagePermission,
            PurchasingManagePermission,
            TreasuryManagePermission,
        ):
            with self.subTest(permission=permission_class.__name__, method="GET"):
                self.assertTrue(permission_class().has_permission(request, view))

        request, view = self.permission_request(Membership.Role.VIEWER, "POST")
        for permission_class in (
            CanManageAccountingOrReadOnly,
            InventoryAccessPermission,
            InventorySetupPermission,
            SalesManagePermission,
            PurchasingManagePermission,
            TreasuryManagePermission,
        ):
            with self.subTest(permission=permission_class.__name__, method="POST"):
                self.assertFalse(permission_class().has_permission(request, view))

    def test_accountant_can_manage_finance_and_inventory_setup(self):
        from apps.accounting.permissions import CanManageAccountingOrReadOnly
        from apps.inventory.permissions import InventorySetupPermission
        from apps.sales.permissions import SalesManagePermission
        from apps.purchasing.permissions import PurchasingManagePermission
        from apps.treasury.permissions import TreasuryManagePermission

        request, view = self.permission_request(Membership.Role.ACCOUNTANT, "POST")
        for permission_class in (
            CanManageAccountingOrReadOnly,
            InventorySetupPermission,
            SalesManagePermission,
            PurchasingManagePermission,
            TreasuryManagePermission,
        ):
            with self.subTest(permission=permission_class.__name__, method="POST"):
                self.assertTrue(permission_class().has_permission(request, view))

    def test_inactive_membership_is_denied_by_each_module_permission(self):
        from apps.accounting.permissions import CanManageAccountingOrReadOnly
        from apps.inventory.permissions import InventoryAccessPermission, InventorySetupPermission
        from apps.sales.permissions import SalesManagePermission
        from apps.purchasing.permissions import PurchasingManagePermission
        from apps.treasury.permissions import TreasuryManagePermission

        membership = Membership.objects.get(
            tenant=self.tenant, user=self.users[Membership.Role.ACCOUNTANT]
        )
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        request, view = self.permission_request(Membership.Role.ACCOUNTANT, "GET")
        for permission_class in (
            CanManageAccountingOrReadOnly,
            InventoryAccessPermission,
            InventorySetupPermission,
            SalesManagePermission,
            PurchasingManagePermission,
            TreasuryManagePermission,
        ):
            with self.subTest(permission=permission_class.__name__):
                self.assertFalse(permission_class().has_permission(request, view))
