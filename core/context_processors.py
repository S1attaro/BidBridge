from saved.models import SavedContract


def saved_ids(request):
    """IDs of the contracts this user saved, so any page can show a filled Save button."""
    if not request.user.is_authenticated:
        return {"saved_ids": set()}
    return {"saved_ids": set(SavedContract.objects.filter(user=request.user).values_list("contract_id", flat=True))}


def google(request):
    """Show the Google button only when the keys are set."""
    from django.conf import settings
    return {"google_ready": settings.GOOGLE_READY}
