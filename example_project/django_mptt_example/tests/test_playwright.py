from django.contrib.auth.models import Permission, User
from django.test import override_settings

from ..models import Country
from .base_playwright_testcase import BasePlaywrightTestCase


# Tests for the CountryAdmin; split into several classes so they can run in parallel
@override_settings(DJANGO_TESTING=True)
class BasePlaywrightCountryTestCase(BasePlaywrightTestCase):
    fixtures = ["countries.json"]

    def setUp(self):
        User.objects.create_superuser("admin", "admin@admin.com", "password")
        super().setUp()
        self.page.visit_countries_page()


class PlaywrightTreeTestCase(BasePlaywrightCountryTestCase):
    def test_display_tree(self):
        page = self.page

        page.find_title_element("Oceania")

        self.assertEqual(
            page.node_titles(),
            [
                "root",
                "Africa",
                "Antarctica",
                "Asia",
                "Europe",
                "North America",
                "Oceania",
                "South America",
            ],
        )

        self.assertEqual(self.page.page.get_by_text("(add)").count(), 8)

    def test_select_node(self):
        page = self.page

        page.select_node("Asia")
        self.assertEqual(page.selected_node().text_content(), "Asia")
        self.assertEqual(page.find_edit_link("Asia", "(edit)").get_attribute("tabindex"), "0")

        page.select_node("Europe")
        self.assertEqual(page.selected_node().text_content(), "Europe")
        self.assertEqual(page.find_edit_link("Asia", "(edit)").get_attribute("tabindex"), "-1")

    def test_open_node(self):
        page = self.page

        page.open_node("Oceania")
        page.find_title_element("Tuvalu")

    def test_load_error(self):
        page = self.page
        page.abort_requests()

        page.toggle_node("Asia")
        page.wait_for_text("Error while loading the data from the server")


class PlaywrightGridViewTestCase(BasePlaywrightCountryTestCase):
    def test_grid_view(self):
        page = self.page

        page.grid_view()
        page.tree_view()

    def test_save_state(self):
        page = self.page

        page.open_node("Oceania")
        page.select_node("Tuvalu")

        page.grid_view()
        page.tree_view()

        page.wait_for_node("Tuvalu")
        self.assertEqual(page.selected_node().text_content(), "Tuvalu")


class PlaywrightEditTestCase(BasePlaywrightCountryTestCase):
    def test_edit(self):
        page = self.page

        page.edit_node("Oceania")
        name_input = page.find_input("name")
        self.assertEqual(name_input.get_attribute("value"), "Oceania")

        name_input.fill("**Oceania**")
        page.save_form()

        page.wait_for_node("**Oceania**")
        page.find_node_element("**Oceania**")

    def test_add(self):
        page = self.page

        page.add_node("Oceania")

        page.find_input("code").fill("TST")
        page.find_input("name").fill("**Test**")
        page.save_form()

        page.wait_for_node("Oceania")
        page.open_node("Oceania")

        page.wait_for_node("**Test**")
        page.find_node_element("**Test**")


class PlaywrightMoveTestCase(BasePlaywrightCountryTestCase):
    def test_move_node(self):
        page = self.page

        page.open_node("Asia")
        page.close_node("Asia")

        with page.page.expect_response("**/move/"):
            page.drag_and_drop("Africa", "Asia")

        self.assertEqual(
            page.node_titles()[:5],
            [
                "root",
                "Antarctica",
                "Asia",
                "Africa",
                "Afghanistan",
            ],
        )

    def test_move_node_error(self):
        page = self.page

        page.open_node("Asia")
        page.close_node("Asia")

        page.abort_requests()

        page.drag_and_drop("Africa", "Asia")
        page.wait_for_text("move failed")


# A node name with HTML must be displayed as text
class PlaywrightEscapeTestCase(BasePlaywrightCountryTestCase):
    node_name = '<img src=x onerror="window.xss=true">'

    def setUp(self):
        Country.objects.filter(name="Asia").update(name=self.node_name)
        super().setUp()

    def assert_no_html(self):
        page = self.page.page

        self.assertEqual(page.locator('img[src="x"]').count(), 0)
        self.assertIsNone(page.evaluate("window.xss ?? null"))

    def test_tree(self):
        self.assertIn(self.node_name, self.page.node_titles())
        self.assertEqual(self.page.page.get_by_label(f"Edit {self.node_name}", exact=True).count(), 1)
        self.assertEqual(self.page.page.get_by_label(f"Add child to {self.node_name}", exact=True).count(), 1)
        self.assert_no_html()

    def test_escaped_label_with_html(self):
        # This admin sets autoescape to False and escapes the name with format_html
        self.page.visit_country_codes_and_names_page()

        self.assertIn(self.node_name, self.page.node_titles())
        self.assert_no_html()

    def test_drag(self):
        # The name is also displayed next to the mouse pointer
        mouse = self.page.page.mouse
        title = self.page.page.locator("#tree .jqtree-title", has_text=self.node_name)
        rect = title.bounding_box()

        mouse.move(rect["x"] + 10, rect["y"] + 5)
        mouse.down()
        mouse.move(rect["x"] + 20, rect["y"] + 40, steps=5)

        self.assertEqual(self.page.page.locator(".jqtree-dragging").text_content(), self.node_name)
        self.assert_no_html()


# Log in using the login form instead of a session cookie
@override_settings(DJANGO_TESTING=True)
class PlaywrightLoginTestCase(BasePlaywrightTestCase):
    fixtures = ["countries.json"]

    def setUp(self):
        User.objects.create_superuser("admin", "admin@admin.com", "password")
        super().setUp()

    def setup_page(self):
        self.page.login("admin", "password")

    def test_login(self):
        self.page.visit_countries_page()
        self.page.find_title_element("Oceania")


# Test the CountryCodeAdmin
# * Test the item_label_field_name feature
@override_settings(DJANGO_TESTING=True)
class PlaywrightCountryCodeAdminTestCase(BasePlaywrightTestCase):
    fixtures = ["countries.json"]

    def setUp(self):
        User.objects.create_superuser("admin", "admin@admin.com", "password")
        super().setUp()
        self.page.visit_country_codes_page()

    def test_display_tree(self):
        page = self.page

        page.find_title_element("Oceania")
        page.open_node("Oceania")

        page.find_title_element("AU")


# Test the CountryCodeAdmin
# * Test the item_label_field_name feature with HTML
@override_settings(DJANGO_TESTING=True)
class PlaywrightCountryCodeAndNameAdminTestCase(BasePlaywrightTestCase):
    fixtures = ["countries.json"]

    def setUp(self):
        User.objects.create_superuser("admin", "admin@admin.com", "password")
        super().setUp()
        self.page.visit_country_codes_and_names_page()

    def test_display_tree(self):
        page = self.page

        page.find_title_element("Oceania")
        page.open_node("Oceania")

        element = self.page.page.query_selector('css=strong >> text="AU"')
        assert element


@override_settings(DJANGO_TESTING=True)
class PlaywrightReadonlyTestCase(BasePlaywrightTestCase):
    fixtures = ["countries.json"]

    def setUp(self):
        user = User.objects.create_user("admin", "admin@admin.com", "password", is_staff=True)

        user.user_permissions.add(Permission.objects.get(codename="view_country"))
        user.save()

        super().setUp()
        self.page.visit_countries_page(expected_text="Select country to view")

    def test_display_tree(self):
        page = self.page

        page.find_edit_link("Asia", "(view)")
        self.assertEqual(self.page.page.get_by_text("(add)").count(), 0)
