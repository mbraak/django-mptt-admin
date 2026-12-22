from typing import Any, ClassVar, Literal

from django.db.models import Model, QuerySet
from django.db.models.base import ModelBase
from mptt.fields import TreeForeignKey as TreeForeignKey
from mptt.managers import TreeManager as TreeManager
from typing_extensions import Self

class MPTTOptions:
    order_insertion_by: list[str]
    left_attr: str
    right_attr: str
    tree_id_attr: str
    level_attr: str
    parent_attr: str
    def __init__(self, opts: Any = None, **kwargs: Any) -> None: ...

class MPTTModelBase(ModelBase): ...

class MPTTModel(Model, metaclass=MPTTModelBase):
    objects: ClassVar[TreeManager[Self]]
    _mptt_meta: ClassVar[MPTTOptions]

    # The metaclass adds these fields. A model can rename them in MPTTMeta; these are the default names.
    lft: int
    rght: int
    tree_id: int
    level: int

    def get_descendants(self, include_self: bool = False) -> QuerySet[Self]: ...
    def is_leaf_node(self) -> bool: ...
    # The node becomes a root node if target is None
    def move_to(
        self,
        target: Self | None,
        position: Literal["first-child", "last-child", "left", "right"] = "first-child",
    ) -> None: ...
