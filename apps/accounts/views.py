from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def configuration(request):
    return render(
        request,
        "configuration/index.html",
        {"active_nav": "configuration", "page_title": "Configuración"},
    )
