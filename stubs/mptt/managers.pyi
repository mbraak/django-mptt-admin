from typing import TypeVar

from django.db.models import Manager, Model

_ModelT = TypeVar("_ModelT", bound=Model, covariant=True)

class TreeManager(Manager[_ModelT]): ...
