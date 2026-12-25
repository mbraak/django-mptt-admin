from django.contrib import admin
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import TestCase
from mptt.exceptions import InvalidMove

from ..admin import CountryAdmin
from ..models import Country
from .test_util_properties import create_forest, forests

MAX_MOVES = 8


@st.composite
def forests_with_moves(draw):
    """
    Generate a forest and a list of moves: (index of node, index of target, position).
    """
    parents = draw(forests().filter(bool))
    indexes = st.integers(min_value=0, max_value=len(parents) - 1)
    positions = st.sampled_from(["before", "after", "inside"])
    return parents, draw(st.lists(st.tuples(indexes, indexes, positions), max_size=MAX_MOVES))


class ForestModel:
    """
    Simple model of a forest that is used to check the tree in the database.
    """

    def __init__(self, parents):
        self.parents = dict(enumerate(parents))

        # Key is the index of the parent, or None for the root nodes; value is the ordered list of children
        self.children = {i: [] for i in [None, *self.parents]}
        for i, parent in self.parents.items():
            self.children[parent].append(i)

    def can_move(self, node, target):
        # A node can't be moved to itself or to one of its descendants
        while target is not None:
            if target == node:
                return False
            target = self.parents[target]

        return True

    def move(self, node, target, position):
        self.children[self.parents[node]].remove(node)

        if position == "inside":
            # The node becomes the first child
            parent, child_index = target, 0
        else:
            parent = self.parents[target]
            child_index = self.children[parent].index(target) + (1 if position == "after" else 0)

        self.children[parent].insert(child_index, node)
        self.parents[node] = parent

    def get_rows(self):
        """
        Return (name, name of parent, level, lft, rght) for each node, in the order of the tree.
        """
        rows = []

        def add_node(node, level, left):
            row_index = len(rows)
            rows.append(None)

            right = left + 1
            for child in self.children[node]:
                right = add_node(child, level + 1, right) + 1

            parent = self.parents[node]
            rows[row_index] = (str(node), None if parent is None else str(parent), level, left, right)
            return right

        for root in self.children[None]:
            add_node(root, 0, 1)

        return rows


def get_rows_from_database():
    return list(Country.objects.order_by("tree_id", "lft").values_list("name", "parent__name", "level", "lft", "rght"))


class MovePropertiesTestCase(TestCase):
    # The timing of database queries varies, so don't use a deadline
    @settings(deadline=None)
    @given(forests_with_moves(), st.booleans())
    def test_moves(self, forest_with_moves, trigger_save_after_move):
        parents, moves = forest_with_moves
        ids = [node.pk for node in create_forest(parents)]
        model = ForestModel(parents)

        model_admin = CountryAdmin(Country, admin.site)
        model_admin.trigger_save_after_move = trigger_save_after_move

        for node, target, position in moves:
            instance = Country.objects.get(pk=ids[node])
            target_instance = Country.objects.get(pk=ids[target])

            if model.can_move(node, target):
                model_admin.do_move(instance, position, target_instance)
                model.move(node, target, position)
            else:
                with self.assertRaises(InvalidMove):
                    model_admin.do_move(instance, position, target_instance)

            self.assertEqual(get_rows_from_database(), model.get_rows())

        # Every tree has its own tree id
        root_count = len(model.children[None])
        self.assertEqual(Country.objects.values("tree_id").distinct().count(), root_count)
