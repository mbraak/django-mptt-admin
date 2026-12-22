from contextlib import AbstractContextManager
from typing import Any, TypeVar

from django.db.models import Manager, Model

_ModelT = TypeVar("_ModelT", bound=Model, covariant=True)

class TreeManager(Manager[_ModelT]):
    def disable_mptt_updates(self) -> AbstractContextManager[None]: ...
    # The filters are lookups on the tree fields, for example tree_id=1
    def rebuild(self, batch_size: int = 1000, **filters: Any) -> None: ...
