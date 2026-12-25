from unittest import mock

from django.contrib import admin
from django.contrib.auth.models import Permission, User
from django.test import TestCase

from django_mptt_admin.django_mptt_admin_mixin import DjangoMpttAdminMixin

from ..admin import CountryAdmin
from ..models import Country

BASE_URL = "/django_mptt_example/country/"


class PermissionsTestCase(TestCase):
    fixtures = ["countries.json"]

    def setUp(self):
        super().setUp()

        # The example admin only gives superusers the change permission; use the default Django permissions
        patcher = mock.patch.object(CountryAdmin, "has_change_permission", admin.ModelAdmin.has_change_permission)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.europe = Country.objects.get(name="Europe")
        self.oceania = Country.objects.get(name="Oceania")
        self.netherlands = Country.objects.get(code="NL")

    def login(self, *codenames, **user_params):
        user = User.objects.create_user("user", **{"is_staff": True, **user_params})
        user.user_permissions.set(
            Permission.objects.filter(
                content_type__app_label="django_mptt_example", content_type__model="country", codename__in=codenames
            )
        )
        self.client.force_login(user)

    def move(self, instance, target, position="inside"):
        return self.client.post(f"{BASE_URL}{instance.pk}/move/", {"target_id": target.pk, "position": position})

    def assert_parent(self, instance, parent):
        self.assertEqual(Country.objects.get(pk=instance.pk).parent, parent)


class ViewPermissionsTestCase(PermissionsTestCase):
    def assert_statuses(self, *, read, move):
        for path in ("", "?_popup=1", "grid/", "tree_json/", f"tree_json/?node={self.europe.pk}"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(BASE_URL + path).status_code, read)

        with self.subTest(path="move"):
            self.assertEqual(self.move(self.netherlands, self.oceania).status_code, move)
            self.assert_parent(self.netherlands, self.oceania if move == 200 else self.europe)

    def test_all_urls_are_tested(self):
        # If this fails for a new URL, then also add the URL to the permission tests
        names = {url.name for url in DjangoMpttAdminMixin.get_urls(admin.site.get_model_admin(Country))}
        default_names = {url.name for url in admin.ModelAdmin.get_urls(admin.site.get_model_admin(Country))}

        self.assertEqual(
            names - default_names,
            {
                "django_mptt_example_country_grid",
                # Only contains translations; doesn't need a model permission
                "django_mptt_example_country_jsi18n",
                "django_mptt_example_country_move",
                "django_mptt_example_country_tree_json",
            },
        )

    def test_anonymous(self):
        self.assert_statuses(read=302, move=302)

    def test_no_staff(self):
        self.login("view_country", "change_country", is_staff=False)
        self.assert_statuses(read=302, move=302)

    def test_staff_without_permissions(self):
        self.login()
        self.assert_statuses(read=403, move=403)

    def test_add_and_delete_permission(self):
        self.login("add_country", "delete_country")
        self.assert_statuses(read=403, move=403)

    def test_view_permission(self):
        self.login("view_country")
        self.assert_statuses(read=200, move=403)

    def test_change_permission(self):
        self.login("change_country")
        self.assert_statuses(read=200, move=200)

    def test_superuser(self):
        self.login(is_superuser=True)
        self.assert_statuses(read=200, move=200)

    def test_move_without_csrf_token(self):
        self.login("change_country")
        self.client.handler.enforce_csrf_checks = True

        self.assertEqual(self.move(self.netherlands, self.oceania).status_code, 403)
        self.assert_parent(self.netherlands, self.europe)


class QuerysetTestCase(PermissionsTestCase):
    """The model admin hides Oceania and the Netherlands"""

    def setUp(self):
        super().setUp()

        def get_queryset(model_admin, request):
            return super(CountryAdmin, model_admin).get_queryset(request).exclude(name__in=["Oceania", "Netherlands"])

        patcher = mock.patch.object(CountryAdmin, "get_queryset", get_queryset, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.login("change_country")

    def test_tree(self):
        [root] = self.client.get(f"{BASE_URL}tree_json/").json()

        self.assertEqual(
            [node["name"] for node in root["children"]],
            ["Africa", "Antarctica", "Asia", "Europe", "North America", "South America"],
        )

    def test_load_node(self):
        nodes = self.client.get(f"{BASE_URL}tree_json/?node={self.europe.pk}").json()

        self.assertEqual(len(nodes), 49)
        self.assertNotIn("Netherlands", [node["name"] for node in nodes])

    def test_filter_does_not_show_hidden_nodes(self):
        [europe] = self.client.get(f"{BASE_URL}tree_json/?continent=Europe").json()
        self.assertEqual(europe["name"], "Europe")

        nodes = self.client.get(f"{BASE_URL}tree_json/?continent=Europe&node={self.europe.pk}").json()
        self.assertEqual(len(nodes), 49)
        self.assertNotIn("Netherlands", [node["name"] for node in nodes])

    def test_filter_on_hidden_node(self):
        self.assertEqual(self.client.get(f"{BASE_URL}tree_json/?continent=Oceania").json(), [])

    def test_filter_choices(self):
        response = self.client.get(BASE_URL)

        self.assertContains(response, "?continent=Europe")
        self.assertNotContains(response, "Oceania")

    def test_load_hidden_node(self):
        response = self.client.get(f"{BASE_URL}tree_json/?node={self.oceania.pk}")

        self.assertEqual(response.status_code, 404)

    def test_move_hidden_node(self):
        self.assertEqual(self.move(self.netherlands, Country.objects.get(name="Asia")).status_code, 404)
        self.assert_parent(self.netherlands, self.europe)

    def test_move_to_hidden_target(self):
        belgium = Country.objects.get(code="BE")

        self.assertEqual(self.move(belgium, self.oceania).status_code, 404)
        self.assert_parent(belgium, self.europe)


class MoveObjectPermissionTestCase(PermissionsTestCase):
    """The user can change all nodes except Oceania"""

    def setUp(self):
        super().setUp()

        patcher = mock.patch.object(
            CountryAdmin, "has_change_permission", lambda model_admin, request, obj=None: obj != self.oceania
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        self.login()

    def test_new_parent_without_permission(self):
        fiji = Country.objects.get(code="FJ")
        self.assertEqual(fiji.parent, self.oceania)

        for target, position in ((self.oceania, "inside"), (fiji, "before"), (fiji, "after")):
            with self.subTest(target=target.name, position=position):
                self.assertEqual(self.move(self.netherlands, target, position).status_code, 403)
                self.assert_parent(self.netherlands, self.europe)

    def test_move_next_to_node_without_permission(self):
        # The new parent is the root node, not Oceania
        self.assertEqual(self.move(self.netherlands, self.oceania, "after").status_code, 200)
        self.assert_parent(self.netherlands, Country.objects.get(name="root"))

    def test_move_with_same_parent(self):
        # Changing the order doesn't need permission for the parent
        fiji = Country.objects.get(code="FJ")
        samoa = Country.objects.get(code="WS")

        self.assertEqual(self.move(samoa, fiji, "before").status_code, 200)
        self.assert_parent(samoa, self.oceania)

    def test_move_to_root(self):
        root = Country.objects.get(name="root")

        self.assertEqual(self.move(self.netherlands, root, "after").status_code, 200)
        self.assert_parent(self.netherlands, None)
