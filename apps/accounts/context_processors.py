from .models import UserProfile


def user_profile(request):
    if not request.user.is_authenticated:
        return {"guios_profile": None}

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return {"guios_profile": profile}
