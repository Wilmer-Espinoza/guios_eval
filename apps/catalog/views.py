from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import FactorForm, SubfactorForm
from .models import Dimension, Factor, Scope, Subfactor
from .permissions import can_manage_catalog, catalog_admin_required


@login_required
def index(request):
    factors = (
        Factor.objects.select_related("dimension", "literature_metric")
        .annotate(
            total_subfactores=Count("subfactores", distinct=True),
            subfactores_activos=Count(
                "subfactores",
                filter=Q(subfactores__is_active=True),
                distinct=True,
            ),
        )
        .order_by("dimension__orden", "orden", "nombre")
    )

    search = request.GET.get("q", "").strip()
    dimension = request.GET.get("dimension", "").strip()
    scope = request.GET.get("alcance", "").strip()
    status = request.GET.get("estado", "").strip()

    if search:
        factors = factors.filter(Q(nombre__icontains=search) | Q(descripcion__icontains=search))
    if dimension:
        factors = factors.filter(dimension__codigo=dimension)
    if scope in Scope.values:
        factors = factors.filter(alcance_predeterminado=scope)
    if status == "activo":
        factors = factors.filter(is_active=True)
    elif status == "inactivo":
        factors = factors.filter(is_active=False)

    paginator = Paginator(factors, 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "active_nav": "catalog",
        "page_title": "Administración",
        "page_obj": page_obj,
        "dimensions": Dimension.objects.order_by("orden", "nombre"),
        "scope_choices": Scope.choices,
        "can_manage_catalog": can_manage_catalog(request.user),
        "filters": {
            "q": search,
            "dimension": dimension,
            "alcance": scope,
            "estado": status,
        },
        "summary": {
            "total": Factor.objects.count(),
            "active": Factor.objects.filter(is_active=True).count(),
            "inactive": Factor.objects.filter(is_active=False).count(),
            "subfactors": Subfactor.objects.filter(is_active=True).count(),
        },
    }
    return render(request, "catalog/index.html", context)


@login_required
@catalog_admin_required
def factor_create(request):
    form = FactorForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        factor = form.save()
        messages.success(request, f"Factor '{factor.nombre}' creado correctamente.")
        return redirect("catalog:index")
    return render(
        request,
        "catalog/factor_form.html",
        {"form": form, "factor": None, "active_nav": "catalog", "page_title": "Nuevo factor"},
    )


@login_required
@catalog_admin_required
def factor_edit(request, factor_id):
    factor = get_object_or_404(Factor, pk=factor_id)
    form = FactorForm(request.POST or None, instance=factor)
    if request.method == "POST" and form.is_valid():
        factor = form.save()
        messages.success(request, f"Factor '{factor.nombre}' actualizado correctamente.")
        return redirect("catalog:index")
    return render(
        request,
        "catalog/factor_form.html",
        {"form": form, "factor": factor, "active_nav": "catalog", "page_title": "Editar factor"},
    )


@login_required
@catalog_admin_required
@require_POST
def factor_toggle(request, factor_id):
    factor = get_object_or_404(Factor, pk=factor_id)
    factor.is_active = not factor.is_active
    factor.save(update_fields=("is_active", "updated_at"))
    state = "activado" if factor.is_active else "desactivado"
    messages.success(request, f"Factor '{factor.nombre}' {state}.")
    return redirect(request.POST.get("next") or "catalog:index")


@login_required
def factor_subfactors(request, factor_id):
    factor = get_object_or_404(Factor.objects.select_related("dimension"), pk=factor_id)
    status = request.GET.get("estado", "").strip()
    subfactors = factor.subfactores.all()
    if status == "activo":
        subfactors = subfactors.filter(is_active=True)
    elif status == "inactivo":
        subfactors = subfactors.filter(is_active=False)

    return render(
        request,
        "catalog/subfactor_list.html",
        {
            "factor": factor,
            "subfactors": subfactors,
            "status": status,
            "can_manage_catalog": can_manage_catalog(request.user),
            "active_nav": "catalog",
            "page_title": f"Subfactores de {factor.nombre}",
        },
    )


@login_required
@catalog_admin_required
def subfactor_create(request, factor_id):
    factor = get_object_or_404(Factor, pk=factor_id)
    form = SubfactorForm(request.POST or None, initial={"factor": factor})
    if request.method == "POST" and form.is_valid():
        subfactor = form.save()
        messages.success(request, "Subfactor creado correctamente.")
        return redirect("catalog:factor_subfactors", factor_id=subfactor.factor_id)
    return render(
        request,
        "catalog/subfactor_form.html",
        {
            "form": form,
            "subfactor": None,
            "parent_factor": factor,
            "active_nav": "catalog",
            "page_title": "Nuevo subfactor",
        },
    )


@login_required
@catalog_admin_required
def subfactor_edit(request, subfactor_id):
    subfactor = get_object_or_404(Subfactor.objects.select_related("factor"), pk=subfactor_id)
    original_factor_id = subfactor.factor_id
    form = SubfactorForm(request.POST or None, instance=subfactor)
    if request.method == "POST" and form.is_valid():
        subfactor = form.save()
        messages.success(request, "Subfactor actualizado correctamente.")
        return redirect("catalog:factor_subfactors", factor_id=subfactor.factor_id)
    return render(
        request,
        "catalog/subfactor_form.html",
        {
            "form": form,
            "subfactor": subfactor,
            "parent_factor": subfactor.factor,
            "cancel_factor_id": original_factor_id,
            "active_nav": "catalog",
            "page_title": "Editar subfactor",
        },
    )


@login_required
@catalog_admin_required
@require_POST
def subfactor_toggle(request, subfactor_id):
    subfactor = get_object_or_404(Subfactor, pk=subfactor_id)
    subfactor.is_active = not subfactor.is_active
    subfactor.save(update_fields=("is_active", "updated_at"))
    state = "activado" if subfactor.is_active else "desactivado"
    messages.success(request, f"Subfactor {state}.")
    return redirect("catalog:factor_subfactors", factor_id=subfactor.factor_id)
