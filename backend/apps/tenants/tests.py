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
