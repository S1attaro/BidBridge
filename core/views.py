from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render

from .forms import SignupForm
from .limits import limit


@limit("signup", 5, 60 * 60)
def signup(request):
    if request.user.is_authenticated:
        return redirect("core:home")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        # Two ways to sign in now (password and Google), so say which one this was.
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("matches:profile")
    return render(request, "registration/signup.html", {"form": form})

def about(request):
    return render(request, "core/about.html")


def privacy(request):
    return render(request, "core/privacy.html")
