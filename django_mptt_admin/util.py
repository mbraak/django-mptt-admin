from collections.abc import Callable
from typing import Any, TypedDict, TypeVar, cast

from django.db.models import ForeignKey, Model, QuerySet
from mptt.models import MPTTModel

_MPTTModelT = TypeVar("_MPTTModelT", bound=MPTTModel)


class _RequiredNodeInfo(TypedDict):
    name: str
    id: int | str


class NodeInfo(_RequiredNodeInfo, total=False):
    """
    Data of a tree node in the format of jqTree.

    The optional keys are in a separate class, because `NotRequired` needs Python 3.11.
    """

    url: str
    move_url: str
    load_on_demand: bool
    children: list["NodeInfo"]


def serialize_id(pk: Any) -> int | str:
    if isinstance(pk, (int, str)):
        return pk
    else:
        # NB. special case for UUID field
        return str(pk)


def get_tree_from_queryset(
    queryset: QuerySet[_MPTTModelT],
    on_create_node: Callable[[_MPTTModelT, NodeInfo], None] | None = None,
    max_level: bool | int | None = None,
    item_label_field_name: str | None = None,
) -> list[NodeInfo]:
    """
    Return tree data that is suitable for jqTree.
    The queryset must be sorted by 'tree_id' and 'left' fields.
    """
    pk_attname = queryset.model._meta.pk.attname

    # Result tree
    tree: list[NodeInfo] = []

    # Dict of all nodes; used for building the tree
    # - key is node ID
    # - value is node info (label, ID)
    node_dict: dict[Any, NodeInfo] = {}

    # The lowest level of the tree; used for building the tree
    # - Initial value is None; set later
    # - For the whole tree this is 0, for a subtree this is higher
    min_level = None

    for instance in queryset:
        if min_level is None or instance.level < min_level:
            min_level = instance.level

        pk = getattr(instance, pk_attname)

        if item_label_field_name:
            label = getattr(instance, item_label_field_name)
        else:
            label = str(instance)

        node_info: NodeInfo = {"name": label, "id": serialize_id(pk)}
        if on_create_node:
            on_create_node(instance, node_info)

        if max_level is not None and not instance.is_leaf_node():
            # If there is a maximum level and this node has children, then initially
            # set property 'load_on_demand' to true.
            node_info["load_on_demand"] = True

        if instance.level == min_level:
            # This is the lowest level. Skip finding a parent.
            # Add node to the tree
            tree.append(node_info)
        else:
            # NB: use instance's local value for parent attribute - consistent values
            # for UUID
            parent_field = cast("ForeignKey[Any, Any]", instance._meta.get_field(instance._mptt_meta.parent_attr))
            parent_attname = parent_field.get_attname()
            parent_id = getattr(instance, parent_attname)

            # Get parent from node dict
            parent_info = node_dict.get(parent_id)

            # Check for corner case: parent is deleted.
            if parent_info:
                if "children" not in parent_info:
                    parent_info["children"] = []

                # Add node to the tree
                parent_info["children"].append(node_info)

                # If there is a maximum level, then reset property 'load_on_demand'
                # for parent
                if max_level is not None:
                    parent_info["load_on_demand"] = False

        # Update node dict
        node_dict[pk] = node_info

    return tree


def get_tree_queryset(
    model: type[_MPTTModelT],
    node_id: Any = None,
    max_level: bool | int | None = None,
    include_root: bool = True,
) -> QuerySet[_MPTTModelT]:
    if node_id:
        node = model.objects.get(pk=node_id)

        if max_level is None:
            max_level = node.level + 1

        qs = node.get_descendants().filter(level__lte=max_level)
    else:
        # The type checker loses the specific model class here
        qs = cast(QuerySet[_MPTTModelT], model._default_manager.all())

        if max_level is True:
            max_level = 1

        if isinstance(max_level, int) and max_level is not False:
            qs = qs.filter(level__lte=max_level)

        if not include_root:
            qs = qs.exclude(level=0)

    return qs.order_by("tree_id", "lft")


def get_model_name(model: type[Model]) -> str:
    """
    Get the name of a Django model

    >>> get_model_name(Country)
    country
    """
    # The type of model_name includes None, but it is always set for a model class
    return cast(str, model._meta.model_name)
