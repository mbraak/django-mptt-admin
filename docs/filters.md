# Filters

If you want to use filters, then you can set the `list_filter` option. See the [Django docs](https://docs.djangoproject.com/en/1.10/ref/contrib/admin/#django.contrib.admin.ModelAdmin.list_filter).

```python
from django_mptt_admin.admin import DjangoMpttAdmin

class CountryAdmin(DjangoMpttAdmin):
    list_filter = ('continent',)
```

Also see the example project for a complete continent filter.

## Custom filters

If you write a custom filter, then always narrow the queryset that you get as a parameter. Do not return a new queryset. A new queryset ignores the restrictions of the `get_queryset` method of the model admin, so the filter can show nodes that the user is not allowed to see.

```python
class ContinentFilter(admin.SimpleListFilter):
    title = 'continent'
    parameter_name = 'continent'

    def lookups(self, request, model_admin):
        continents = model_admin.get_queryset(request).filter(level=1)
        return [(c.name, c.name) for c in continents]

    def queryset(self, request, queryset):
        if not self.value():
            return queryset

        continent = Country.objects.get(name=self.value(), level=1)

        descendants = continent.get_descendants(include_self=True)

        # Wrong: return descendants
        return queryset.filter(pk__in=descendants)
```
