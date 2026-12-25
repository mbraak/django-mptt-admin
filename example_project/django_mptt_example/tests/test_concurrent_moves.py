from threading import Event, Thread
from time import sleep
from unittest import mock

from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, TransactionTestCase, skipUnlessDBFeature

from ..admin import CountryAdmin
from ..models import Country


# Use TransactionTestCase, because the requests must run in separate transactions
@skipUnlessDBFeature("has_select_for_update")
class ConcurrentMovesTestCase(TransactionTestCase):
    fixtures = ["countries.json"]

    def test_second_move_waits_for_the_first(self):
        user = User.objects.create_superuser("admin", "admin@admin.com", "password")
        africa = Country.objects.get(name="Africa")
        oceania = Country.objects.get(name="Oceania")
        netherlands = Country.objects.get(code="NL")
        japan = Country.objects.get(code="JP")

        first_has_moved = Event()
        second_starts_move = Event()
        status_codes = {}

        original_do_move = CountryAdmin.do_move

        def do_move(model_admin, instance, position, target_instance):
            if instance == japan:
                second_starts_move.set()

            original_do_move(model_admin, instance, position, target_instance)

            if instance == netherlands:
                # The first move is not committed yet. Without the lock, the second move now reads the old positions.
                # With the lock, the second move can't start, so this times out.
                first_has_moved.set()

                if second_starts_move.wait(timeout=1):
                    sleep(0.2)

        def move(client, instance, target):
            try:
                response = client.post(
                    f"/django_mptt_example/country/{instance.pk}/move/",
                    {"target_id": target.pk, "position": "inside"},
                )
                status_codes[instance.code] = response.status_code
            finally:
                connection.close()

        clients = [Client(), Client()]
        for client in clients:
            client.force_login(user)

        with mock.patch.object(CountryAdmin, "do_move", do_move):
            # The first move changes the position of Japan in the tree
            first = Thread(target=move, args=(clients[0], netherlands, africa))
            second = Thread(target=move, args=(clients[1], japan, oceania))

            first.start()
            self.assertTrue(first_has_moved.wait(timeout=10))
            second.start()

            first.join()
            second.join()

        self.assertEqual(status_codes, {"NL": 200, "JP": 200})

        self.assertEqual(Country.objects.get(code="NL").parent, africa)
        self.assertEqual(Country.objects.get(code="JP").parent, oceania)

        # The positions in the tree must match the parents
        for continent in Country.objects.filter(level=1):
            with self.subTest(continent=continent.name):
                self.assertCountEqual(continent.get_descendants(), Country.objects.filter(parent=continent))
