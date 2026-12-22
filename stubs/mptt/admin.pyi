from typing import TypeVar

from django.contrib.admin import ModelAdmin
from django.db.models import Model

_ModelT = TypeVar("_ModelT", bound=Model)

class MPTTModelAdmin(ModelAdmin[_ModelT]): ...
