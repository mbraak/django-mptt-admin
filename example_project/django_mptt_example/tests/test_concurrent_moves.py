from threading import Event, Thread
from unittest import mock

from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, TransactionTestCase, skipUnlessDBFeature

from ..admin import CountryAdmin
from ..models import Country

BASE_URL = "/django_mptt_example/country/"


# Change the tree while a move is not committed yet.
# Use TransactionTestCase, because the requests must run in separate transactions.
@skipUnlessDBFeature("has_select_for_update")
class ConcurrentMovesTestCase(TransactionTestCase):
    fixtures = ["countries.json"]

    def setUp(self):
        super().setUp()

        self.user = User.objects.create_superuser("admin", "admin@admin.com", "password")
        self.asia = Country.objects.get(name="Asia")
        self.europe = Country.objects.get(name="Europe")
        self.oceania = Country.objects.get(name="Oceania")
        self.kenya = Country.objects.get(code="KE")
        self.japan = Country.objects.get(code="JP")

    def post_during_move(self, path, data):
        """Move Kenya to Europe, which changes the position of Asia. Do the request during this move."""
        has_moved = Event()
        request_is_done = Event()
        status_codes = {}

        original_do_move = CountryAdmin.do_move

        def do_move(model_admin, instance, position, target_instance):
            original_do_move(model_admin, instance, position, target_instance)

            if instance == self.kenya:
                # The move is not committed yet. Without the lock, the other request now reads the old positions.
                has_moved.set()
                request_is_done.wait(timeout=0.5)

        def post(name, client, path, data):
            try:
                status_codes[name] = client.post(BASE_URL + path, data).status_code
            finally:
                connection.close()

        def create_thread(name, path, data):
            client = Client()
            client.force_login(self.user)
            return Thread(target=post, args=(name, client, path, data))

        move_thread = create_thread(
            "move", f"{self.kenya.pk}/move/", {"target_id": self.europe.pk, "position": "inside"}
        )
        request_thread = create_thread("request", path, data)

        with mock.patch.object(CountryAdmin, "do_move", do_move):
            move_thread.start()
            self.assertTrue(has_moved.wait(timeout=10))
            request_thread.start()

            request_thread.join()
            request_is_done.set()
            move_thread.join()

        self.assertEqual(status_codes["move"], 200)
        self.assertEqual(Country.objects.get(code="KE").parent, self.europe)
        self.assert_valid_tree()

        return status_codes["request"]

    def assert_valid_tree(self):
        countries = Country.objects.all()

        positions = [position for country in countries for position in (country.lft, country.rght)]
        self.assertEqual(len(positions), len(set(positions)), "The positions are not unique")

        for continent in countries.filter(level=1):
            with self.subTest(continent=continent.name):
                self.assertCountEqual(continent.get_descendants(), countries.filter(parent=continent))

    def test_move(self):
        status_code = self.post_during_move(
            f"{self.japan.pk}/move/", {"target_id": self.oceania.pk, "position": "inside"}
        )

        self.assertEqual(status_code, 200)
        self.assertEqual(Country.objects.get(code="JP").parent, self.oceania)

    def test_add(self):
        status_code = self.post_during_move("add/", {"name": "Atlantis", "parent": self.asia.pk})

        self.assertEqual(status_code, 302)
        self.assertEqual(Country.objects.get(name="Atlantis").parent, self.asia)

    def test_change_parent(self):
        status_code = self.post_during_move(
            f"{self.japan.pk}/change/", {"code": "JP", "name": "Japan", "parent": self.oceania.pk}
        )

        self.assertEqual(status_code, 302)
        self.assertEqual(Country.objects.get(code="JP").parent, self.oceania)

    def test_delete(self):
        status_code = self.post_during_move(f"{self.japan.pk}/delete/", {"post": "yes"})

        self.assertEqual(status_code, 302)
        self.assertFalse(Country.objects.filter(code="JP").exists())

    def test_delete_selected(self):
        # This action only corrupts the tree with very specific timing. So, check that it waits for the move.
        parents_of_kenya = []
        original_delete = Country.delete

        def delete(country, *args, **kwargs):
            parents_of_kenya.append(Country.objects.get(code="KE").parent)
            return original_delete(country, *args, **kwargs)

        with mock.patch.object(Country, "delete", delete):
            status_code = self.post_during_move(
                "grid/", {"action": "delete_selected", "_selected_action": [self.japan.pk], "post": "yes"}
            )

        self.assertEqual(status_code, 302)
        self.assertFalse(Country.objects.filter(code="JP").exists())
        self.assertEqual(parents_of_kenya, [self.europe])
