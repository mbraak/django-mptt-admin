from collections.abc import Sequence
from typing import Any

from django.contrib.admin.options import ModelAdmin
from django.contrib.admin.views.main import ChangeList
from django.db.models import QuerySet
from django.http import HttpRequest
from mptt.models import MPTTModel

from . import util


class TreeChangeList(ChangeList):
    model: type[MPTTModel]

    TREE_IGNORED_PARAMS = ("_", "node", "selected_node")

    def __init__(
        self,
        request: HttpRequest,
        model: type[MPTTModel],
        model_admin: "ModelAdmin[Any]",
        list_filter: Sequence[Any],
        node_id: str | None,
        max_level: bool | int | None,
    ) -> None:
        self.node_id = node_id
        self.max_level = max_level

        super().__init__(
            request=request,
            model=model,
            list_display=(),
            list_display_links=(),
            list_filter=list_filter,
            date_hierarchy=None,
            search_fields=(),
            list_select_related=(),
            list_per_page=100,
            list_max_show_all=200,
            list_editable=(),
            model_admin=model_admin,
            search_help_text="",
            sortable_by=[],
        )

    def get_filters_params(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        # This returns a copy, so the parameters can be removed safely
        lookup_params = super().get_filters_params(params)

        for ignored in self.TREE_IGNORED_PARAMS:
            if ignored in lookup_params:
                del lookup_params[ignored]

        return lookup_params

    def get_queryset(self, request: HttpRequest, exclude_parameters: list[str | None] | None = None) -> QuerySet[Any]:
        (
            self.filter_specs,
            self.has_filters,
            remaining_lookup_params,
            filters_may_have_duplicates,
            self.has_active_filters,
        ) = self.get_filters(request)

        qs = util.get_tree_queryset(
            model=self.model,
            node_id=self.node_id,
            max_level=self.max_level,
            # The queryset of ModelAdmin.get_queryset; it can restrict the nodes that the user can see
            queryset=self.root_queryset,
        )

        for filter_spec in self.filter_specs:
            new_qs = filter_spec.queryset(request, qs)
            if new_qs is not None:
                qs = new_qs

        self.clear_all_filters_qs = self.get_query_string(
            new_params=remaining_lookup_params,
            remove=self.get_filters_params(),
        )

        return qs
