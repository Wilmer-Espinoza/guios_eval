from django.shortcuts import get_object_or_404

from apps.accounts.models import UserRole

from .models import Evaluation


def is_administrator(user):
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return getattr(getattr(user, "profile", None), "role", None) == UserRole.ADMINISTRADOR


def visible_evaluations(user):
    queryset = Evaluation.objects.select_related("organization", "software", "responsible_user")
    if is_administrator(user):
        return queryset
    return queryset.filter(responsible_user=user)


def get_visible_evaluation(user, evaluation_id):
    return get_object_or_404(visible_evaluations(user), pk=evaluation_id)
