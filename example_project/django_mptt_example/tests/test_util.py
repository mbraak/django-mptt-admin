from uuid import UUID

from django.test import TestCase

from django_mptt_admin.util import (
    get_tree_from_queryset,
    get_tree_queryset,
    serialize_id,
)

from ..models import Country


class GetQuerySetTestCase(TestCase):
    fixtures = ["countries.json"]

    def test_default(self):
        qs = get_tree_queryset(Country)
        self.assertEqual(len(qs), 257)
        self.assertEqual(qs[0].name, "root")

    def test_subtree(self):
        qs = get_tree_queryset(Country, node_id=Country.objects.get(name="Europe").id)
        self.assertEqual(len(qs), 50)
        self.assertEqual(qs[0].name, "Åland Islands")

    def test_subtree_default_max_level(self):
        # Without max_level, only the direct children of the node are returned
        qs = get_tree_queryset(Country, node_id=Country.objects.get(name="root").id)
        self.assertEqual(len(qs), 7)
        self.assertEqual(qs[0].name, "Africa")

    def test_max_level_1(self):
        qs = get_tree_queryset(Country, max_level=1)
        self.assertEqual(len(qs), 8)
        self.assertEqual(qs[0].name, "root")

    def test_max_level_true(self):
        qs = get_tree_queryset(Country, max_level=True)
        self.assertEqual(len(qs), 8)

    def test_max_level_false(self):
        # False means no maximum level, even though False is an int
        qs = get_tree_queryset(Country, max_level=False)
        self.assertEqual(len(qs), 257)

    def test_exclude_root(self):
        qs = get_tree_queryset(Country, include_root=False)
        self.assertEqual(len(qs), 256)
        self.assertEqual(qs[0].name, "Africa")


class GetTreeFromQuerySetTestCase(TestCase):
    fixtures = ["countries.json"]

    def test_default(self):
        tree = get_tree_from_queryset(get_tree_queryset(Country))

        root = tree[0]
        self.assertEqual(root["name"], "root")

        continents = root["children"]
        self.assertEqual(len(continents), 7)
        self.assertEqual(continents[0]["name"], "Africa")

        african_countries = continents[0]["children"]
        self.assertEqual(african_countries[0]["name"], "Algeria")

        # Without max_level, load_on_demand is never set
        self.assertNotIn("load_on_demand", root)
        self.assertNotIn("load_on_demand", continents[0])
        self.assertNotIn("load_on_demand", african_countries[0])

    def test_max_level(self):
        tree = get_tree_from_queryset(get_tree_queryset(Country, max_level=1), max_level=1)

        # The root's children are loaded, so it is not loaded on demand
        [root] = tree
        self.assertIs(root["load_on_demand"], False)

        # The continents have children that are not loaded
        continents = root["children"]
        self.assertEqual(len(continents), 7)
        self.assertTrue(all(continent["load_on_demand"] is True for continent in continents))
        self.assertTrue(all("children" not in continent for continent in continents))

    def test_format_label(self):
        tree = get_tree_from_queryset(get_tree_queryset(Country), item_label_field_name="code")
        root = tree[0]
        continents = root["children"]
        african_countries = continents[0]["children"]
        self.assertEqual(african_countries[0]["name"], "DZ")

    def test_node_without_parent_in_queryset(self):
        # The continents are not in the queryset, e.g. because a filter removed them;
        # the countries are added to the top of the tree
        queryset = Country.objects.exclude(level=1).order_by("tree_id", "lft")

        tree = get_tree_from_queryset(queryset)

        self.assertEqual([node["id"] for node in tree], [country.id for country in queryset])
        self.assertEqual(tree[0]["name"], "root")
        self.assertTrue(all("children" not in node for node in tree))

    def test_nodes_without_parent_before_and_after_other_nodes(self):
        # Countries without a continent are kept, both before and after the continents in the queryset
        queryset = get_tree_queryset(Country, include_root=False).exclude(name__in=["Africa", "Europe"])

        tree = get_tree_from_queryset(queryset)

        names = [node["name"] for node in tree]
        self.assertLess(names.index("Algeria"), names.index("Asia"))
        self.assertLess(names.index("Asia"), names.index("Netherlands"))
        self.assertLess(names.index("Netherlands"), names.index("Oceania"))

        # The countries of the other continents are still below their continent
        self.assertNotIn("Japan", names)
        asia = tree[names.index("Asia")]
        self.assertIn("Japan", [node["name"] for node in asia["children"]])


class SerializeIdTestCase(TestCase):
    testcases = (
        (10, 10),
        ("10", "10"),
        (
            UUID("7b6dd6ba55fb400ca0f59cde381c987f"),
            "7b6dd6ba-55fb-400c-a0f5-9cde381c987f",
        ),
    )

    def test(self):
        for [value, expected] in self.testcases:
            self.assertEqual(serialize_id(value), expected)
