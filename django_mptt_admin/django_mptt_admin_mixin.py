from collections.abc import Sequence
from functools import update_wrapper
from typing import TYPE_CHECKING, Any, ClassVar

from django.conf import settings
from django.contrib.admin.options import IS_POPUP_VAR, ModelAdmin, csrf_protect_m
from django.contrib.admin.templatetags.admin_urls import add_preserved_filters
from django.contrib.admin.utils import quote, unquote
from django.core.exceptions import BadRequest, PermissionDenied, SuspiciousOperation
from django.db import router, transaction
from django.db.models import QuerySet
from django.forms import Media
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.template.response import TemplateResponse
from django.urls import URLPattern, re_path, reverse
from django.utils.http import urlencode
from django.views.i18n import JavaScriptCatalog
from mptt.exceptions import InvalidMove
from mptt.models import MPTTModel

from . import util
from .tree_change_list import TreeChangeList

if TYPE_CHECKING:
    # The mixin is used together with a ModelAdmin; tell the type checker about it
    _ModelAdminBase = ModelAdmin[Any]
else:
    _ModelAdminBase = object


class DjangoMpttAdminMixin(_ModelAdminBase):
    tree_animation_speed: int | None = None
    tree_auto_open: bool | int = 1
    tree_load_on_demand: bool | int = 1
    tree_mouse_delay: int | None = None
    trigger_save_after_move: bool = False

    # Autoescape the tree data; default is True
    autoescape: bool = True

    # useContextMenu option for the tree; default is False
    use_context_menu: bool = False

    change_list_template = "django_mptt_admin/grid_view.html"
    change_tree_template: str = "django_mptt_admin/change_list.html"

    # define which field of the model should be the label for tree items
    item_label_field_name: str | None = None

    # list and tree filter
    list_filter: ClassVar[list[Any] | tuple[Any, ...]] = ()

    change_list_tree_class: type[TreeChangeList] = TreeChangeList

    @csrf_protect_m
    def changelist_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> HttpResponse:
        request.current_app = self.admin_site.name
        is_popup = IS_POPUP_VAR in request.GET
        if is_popup:
            return super().changelist_view(request, extra_context=extra_context)

        if not self.has_view_or_change_permission(request):
            raise PermissionDenied()

        change_list = self.get_change_list_for_tree(request)

        preserved_filters = self.get_preserved_filters(request)

        def get_admin_url_with_filters(name):
            admin_url = self.get_admin_url(name)

            if change_list.params:
                return admin_url + change_list.get_query_string()
            else:
                return admin_url

        def get_admin_url_with_preserved_filters(name):
            return add_preserved_filters(
                {"preserved_filters": preserved_filters, "opts": self.opts},
                self.get_admin_url(name),
            )

        def get_csrf_cookie_name():
            if settings.CSRF_USE_SESSIONS:
                return ""
            else:
                return settings.CSRF_COOKIE_NAME

        grid_url = get_admin_url_with_filters("grid")
        tree_json_url = get_admin_url_with_filters("tree_json")
        insert_at_url = get_admin_url_with_preserved_filters("add")

        tree_options = {
            "app_label": self.opts.app_label,
            "autoescape": self.autoescape,
            "csrf_cookie_name": get_csrf_cookie_name(),
            "drag_and_drop": self.is_drag_and_drop_enabled(),
            "grid_url": grid_url,
            "has_add_permission": self.has_add_permission(request),
            "has_change_permission": self.has_change_permission(request),
            "insert_at_url": insert_at_url,
            "model_name": util.get_model_name(self.model),
            "tree_animation_speed": self.tree_animation_speed,
            "tree_auto_open": self.tree_auto_open,
            "tree_json_url": tree_json_url,
            "tree_mouse_delay": self.get_tree_mouse_delay(),
            "use_context_menu": self.use_context_menu,
        }

        context = {
            **self.admin_site.each_context(request),
            "module_name": str(self.opts.verbose_name_plural),
            "title": change_list.title,
            "subtitle": None,
            "is_popup": change_list.is_popup,
            "to_field": change_list.to_field,
            "cl": change_list,
            "media": self.get_tree_media(),
            "opts": change_list.opts,
            "preserved_filters": self.get_preserved_filters(request),
            **tree_options,
            **(extra_context or {}),
        }

        request.current_app = self.admin_site.name

        return TemplateResponse(request, self.change_tree_template, context)

    def get_urls(self) -> list[URLPattern]:
        def wrap(view, cacheable=False):
            def wrapper(*args, **kwargs):
                return self.admin_site.admin_view(view, cacheable)(*args, **kwargs)

            return update_wrapper(wrapper, view)

        def create_url(regex, url_name, view, kwargs=None, cacheable=False):
            return re_path(
                regex,
                wrap(view, cacheable),
                kwargs=kwargs,
                name=(f"{self.opts.app_label}_{util.get_model_name(self.model)}_{url_name}"),
            )

        def create_js_catalog_url():
            packages = ["django_mptt_admin"]
            url_pattern = r"^jsi18n/$"

            return create_url(
                url_pattern,
                "jsi18n",
                JavaScriptCatalog.as_view(packages=packages),
                cacheable=True,
            )

        # prepend new URLs to existing URLs
        return [
            create_url(r"^(.+)/move/$", "move", self.move_view),
            create_url(r"^tree_json/$", "tree_json", self.tree_json_view),
            create_url(r"^grid/$", "grid", self.grid_view),
            create_js_catalog_url(),
        ] + super().get_urls()

    def get_tree_media(self) -> Media:
        django_mptt_admin_js = (
            "django_mptt_admin.coverage.js"
            if getattr(settings, "DJANGO_MPTT_ADMIN_COVERAGE_JS", False)
            else "django_mptt_admin.js"
        )

        js = [
            self.get_admin_url("jsi18n"),
            f"django_mptt_admin/{django_mptt_admin_js}",
        ]
        css: dict[str, Sequence[str]] = {"all": ("django_mptt_admin/django_mptt_admin.css",)}

        tree_media = Media(js=js, css=css)

        return self.media + tree_media

    @csrf_protect_m
    def move_view(self, request: HttpRequest, object_id: str) -> JsonResponse:
        # Use the database of the model; this is needed for locking the tree
        with transaction.atomic(using=router.db_for_write(self.model)):
            return self._move_view(request, object_id)

    def _move_view(self, request: HttpRequest, object_id: str) -> JsonResponse:
        request.current_app = self.admin_site.name

        if request.method == "POST":
            # Do this before reading the nodes
            self._lock_tree()

        instance = self.get_object(request, unquote(object_id))

        if not self.has_change_permission(request, instance):
            raise PermissionDenied()

        if request.method != "POST":
            raise SuspiciousOperation()

        if instance is None:
            raise Http404("The node to move doesn't exist")

        target_id = request.POST.get("target_id")
        position = request.POST.get("position")

        if not target_id:
            raise BadRequest("Missing target_id")

        if position not in ("before", "after", "inside"):
            raise BadRequest("Unknown position")

        target_instance = self.get_object(request, target_id)

        if target_instance is None:
            raise Http404("The target node doesn't exist")

        if not self.has_move_permission(request, instance, position, target_instance):
            raise PermissionDenied()

        try:
            self.do_move(instance, position, target_instance)
        except InvalidMove as e:
            # For example: the target is a descendant of the node
            raise BadRequest(str(e)) from e

        return JsonResponse({"success": True})

    @csrf_protect_m
    def changeform_view(
        self,
        request: HttpRequest,
        object_id: str | None = None,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        # This is used for both the add page and the change page
        if request.method != "POST":
            return super().changeform_view(request, object_id, form_url, extra_context)

        with transaction.atomic(using=router.db_for_write(self.model)):
            self._lock_tree()
            return super().changeform_view(request, object_id, form_url, extra_context)

    @csrf_protect_m
    def delete_view(
        self, request: HttpRequest, object_id: str, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        if request.method != "POST":
            return super().delete_view(request, object_id, extra_context)

        with transaction.atomic(using=router.db_for_write(self.model)):
            self._lock_tree()
            return super().delete_view(request, object_id, extra_context)

    def delete_selected_tree(
        self, modeladmin: "ModelAdmin[Any]", request: HttpRequest, queryset: QuerySet[Any]
    ) -> HttpResponse | None:
        """
        Override the 'delete selected' action of MPTTModelAdmin to lock the tree.
        """
        # Without 'post' this displays the confirmation page
        if not request.POST.get("post"):
            return super().delete_selected_tree(modeladmin, request, queryset)  # type: ignore[misc]

        with transaction.atomic(using=router.db_for_write(self.model)):
            self._lock_tree()
            return super().delete_selected_tree(modeladmin, request, queryset)  # type: ignore[misc]

    def _lock_tree(self) -> None:
        """
        Lock the root nodes until the end of the transaction, so changes to the tree are done one by one.

        A change first reads the positions of the nodes and then updates them. Without the lock, two changes at the
        same time can corrupt the tree. This does nothing for databases without row locks, such as SQLite.
        """
        # Models that inherit from the same tree model share the tree
        tree_model = self.model._tree_manager.tree_model
        parent_attr = tree_model._mptt_meta.parent_attr

        root_nodes = tree_model._base_manager.filter(**{f"{parent_attr}__isnull": True})

        # Evaluate the queryset to get the locks; the fixed order prevents deadlocks
        list(root_nodes.select_for_update().order_by("pk").values_list("pk"))

    def has_move_permission(
        self, request: HttpRequest, instance: MPTTModel, position: str, target_instance: MPTTModel
    ) -> bool:
        """
        Return True if the user can move the node to this position. The permission to change the node itself is
        already checked.

        By default, the user must also have permission to change the new parent. This is not needed if the parent
        stays the same, or if the node becomes a root node.
        """
        parent_attr = instance._mptt_meta.parent_attr

        new_parent = target_instance if position == "inside" else getattr(target_instance, parent_attr)

        if new_parent is None or new_parent == getattr(instance, parent_attr):
            return True
        else:
            return self.has_change_permission(request, new_parent)

    def do_move(self, instance: MPTTModel, position: str, target_instance: MPTTModel) -> None:
        if position == "before":
            instance.move_to(target_instance, "left")
        elif position == "after":
            instance.move_to(target_instance, "right")
        elif position == "inside":
            instance.move_to(target_instance)
        else:
            raise Exception("Unknown position")

        if self.trigger_save_after_move:
            instance.save()

    def get_change_list_for_tree(
        self,
        request: HttpRequest,
        node_id: str | None = None,
        max_level: bool | int | None = None,
    ) -> TreeChangeList:
        request.current_app = self.admin_site.name

        return self.change_list_tree_class(
            request=request,
            model=self.model,
            model_admin=self,
            list_filter=self.get_list_filter(request),
            node_id=node_id,
            max_level=max_level,
        )

    def get_admin_url(self, name: str, args: Sequence[Any] | None = None) -> str:
        opts = self.opts
        model_name = util.get_model_name(self.model)
        url_name = f"admin:{opts.app_label}_{model_name}_{name}"
        return reverse(url_name, args=args, current_app=self.admin_site.name)

    def get_tree_data(
        self, qs: QuerySet[Any], max_level: bool | int | None, filters_params: dict[str, Any]
    ) -> list[util.NodeInfo]:
        pk_attname = self.opts.pk.attname

        # The values of filters_params are lists, so use doseq
        preserved_filters = urlencode({"_changelist_filters": urlencode(filters_params, doseq=True)})

        def add_preserved_filters_to_url(url):
            return add_preserved_filters({"preserved_filters": preserved_filters, "opts": self.opts}, url)

        def handle_create_node(instance: MPTTModel, node_info: util.NodeInfo) -> None:
            pk = getattr(instance, pk_attname)

            node_url = add_preserved_filters_to_url(self.get_admin_url("change", (quote(pk),)))

            node_info["url"] = node_url
            node_info["move_url"] = self.get_admin_url("move", (quote(pk),))

        return util.get_tree_from_queryset(qs, handle_create_node, max_level, self.item_label_field_name)

    def tree_json_view(self, request: HttpRequest) -> JsonResponse:
        request.current_app = self.admin_site.name

        if not self.has_view_or_change_permission(request):
            raise PermissionDenied()

        node_id = request.GET.get("node")

        def get_max_level():
            if node_id:
                node = self.get_object(request, node_id)

                if node is None:
                    raise Http404("The node doesn't exist")

                return node.level + 1
            else:
                return self.tree_load_on_demand

        max_level = get_max_level()

        change_list = self.get_change_list_for_tree(request, node_id, max_level)

        qs = change_list.get_queryset(request)
        qs = self.filter_tree_queryset(qs, request)

        tree_data = self.get_tree_data(qs, max_level, change_list.get_filters_params())

        # Set safe to False because the data is a list instead of a dict
        return JsonResponse(tree_data, safe=False)

    def grid_view(self, request: HttpRequest, extra_context: dict[str, Any] | None = None) -> HttpResponse:
        request.current_app = self.admin_site.name

        preserved_filters = self.get_preserved_filters(request)

        tree_url = add_preserved_filters(
            {"preserved_filters": preserved_filters, "opts": self.opts},
            self.get_admin_url("changelist"),
        )

        context = {"tree_url": tree_url}

        if extra_context:
            context.update(extra_context)
        return super().changelist_view(request, context)

    def get_preserved_filters(self, request: HttpRequest) -> str:
        """
        Override `get_preserved_filters` to make sure that it returns the current
        filters for the grid view.
        """

        def must_return_current_filters():
            match = request.resolver_match

            if not self.preserve_filters or not match:
                return False
            else:
                opts = self.opts
                current_url = f"{match.app_name}:{match.url_name}"
                grid_url = f"admin:{opts.app_label}_{opts.model_name}_grid"

                return current_url == grid_url

        if must_return_current_filters():
            # for the grid view return the current filters
            preserved_filters = request.GET.urlencode()
            return urlencode({"_changelist_filters": preserved_filters})
        else:
            return super().get_preserved_filters(request)

    def filter_tree_queryset(self, queryset: QuerySet[Any], request: HttpRequest) -> QuerySet[Any]:
        """
        Override 'filter_tree_queryset' to filter the queryset for the tree.
        """
        return queryset

    def get_changeform_initial_data(self, request: HttpRequest) -> dict[str, str | list[str]]:
        initial_data = super().get_changeform_initial_data(request=request)

        if "insert_at" in request.GET:
            initial_data[self.get_insert_at_field()] = request.GET["insert_at"]

        return initial_data

    def get_insert_at_field(self) -> str:
        return "parent"

    def is_drag_and_drop_enabled(self) -> bool:
        # Override this method to disable drag-and-drop
        return True

    def get_tree_mouse_delay(self) -> int | None:
        return self.tree_mouse_delay
