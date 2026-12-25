from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import TestCase

from django_mptt_admin.util import get_tree_from_queryset, get_tree_queryset

from ..models import Country

MAX_NODES = 12

# The timing of database queries varies, so don't use a deadline
no_deadline = settings(deadline=None)


@st.composite
def forests(draw):
    """
    Generate a forest as a list of parent indexes. The parent of a node is None or an earlier node.
    """
    size = draw(st.integers(min_value=0, max_value=MAX_NODES))
    return [draw(st.none() | st.integers(min_value=0, max_value=i - 1)) if i else None for i in range(size)]


@st.composite
def forests_with_subset(draw):
    """
    Generate a forest and the indexes of the nodes that are kept by a filter.
    """
    parents = draw(forests())
    kept = draw(st.lists(st.booleans(), min_size=len(parents), max_size=len(parents)))
    return parents, {i for i, is_kept in enumerate(kept) if is_kept}


def create_forest(parents):
    nodes = []

    for i, parent in enumerate(parents):
        nodes.append(Country.objects.create(name=str(i), parent=None if parent is None else nodes[parent]))

    return nodes


def expected_tree(parents, parent=None):
    # Nodes are created as the last child, so siblings are in the order of their index
    return [(str(i), expected_tree(parents, i)) for i, p in enumerate(parents) if p == parent]


def simplify_tree(tree):
    return [(node["name"], simplify_tree(node.get("children", []))) for node in tree]


def iterate_tree(tree, parent_id=None):
    """
    Iterate depth-first over the tree; yield the node info and the id of the parent.
    """
    for node in tree:
        yield node, parent_id
        yield from iterate_tree(node.get("children", []), node["id"])


class GetTreeFromQuerySetPropertiesTestCase(TestCase):
    @no_deadline
    @given(forests())
    def test_tree_has_the_same_structure_as_the_forest(self, parents):
        create_forest(parents)

        tree = get_tree_from_queryset(get_tree_queryset(Country))

        self.assertEqual(simplify_tree(tree), expected_tree(parents))

    @no_deadline
    @given(forests_with_subset())
    def test_filtered_tree(self, forest):
        parents, kept = forest
        nodes = create_forest(parents)
        queryset = get_tree_queryset(Country).filter(pk__in=[nodes[i].pk for i in kept])

        result = list(iterate_tree(get_tree_from_queryset(queryset)))

        # Every node of the queryset is in the tree once
        order = {pk: i for i, pk in enumerate(queryset.values_list("pk", flat=True))}
        self.assertCountEqual([node["id"] for node, _ in result], order)

        # A node is below its own parent, or at the top of the tree if the parent is not in the queryset
        parent_ids = {node.pk: node.parent_id for node in nodes}
        for node, parent_id in result:
            expected_parent_id = parent_ids[node["id"]]
            self.assertEqual(parent_id, expected_parent_id if expected_parent_id in order else None)

        # Siblings are in the order of the queryset
        siblings = {}
        for node, parent_id in result:
            siblings.setdefault(parent_id, []).append(order[node["id"]])
        for positions in siblings.values():
            self.assertEqual(positions, sorted(positions))

    @no_deadline
    @given(forests_with_subset(), st.integers(min_value=0, max_value=3))
    def test_load_on_demand(self, forest, max_level):
        parents, kept = forest
        nodes = create_forest(parents)
        queryset = get_tree_queryset(Country, max_level=max_level).filter(pk__in=[nodes[i].pk for i in kept])

        tree = get_tree_from_queryset(queryset, max_level=max_level)

        for node, _ in iterate_tree(tree):
            has_children = int(node["name"]) in parents
            must_load = has_children and not node.get("children")
            self.assertIs(node.get("load_on_demand", False), must_load)
