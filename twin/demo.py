"""Opt-in conference demo. Sessions have isolated, disposable models."""
import os
from copy import deepcopy
from uuid import uuid4

from django.contrib.auth import get_user_model, login
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .domain import run_model
from .fixtures import PRESETS
from .models import Production, Run, Scenario

PREFIX = "demo_guest_"
LIFETIME = 6 * 3600


def enabled():
    return os.getenv("DJANGO_DEMO", "0") == "1"


def is_guest(user):
    return user.is_authenticated and user.get_username().startswith(PREFIX) and not user.has_usable_password()


def limit_message(detail):
    return HttpResponse(detail, status=429, content_type="text/plain; charset=utf-8")


def bounded_workspace(user, kind, add=1):
    if not is_guest(user):
        return None
    if kind == "models":
        n=Production.objects.filter(owner=user).count()
        maximum=6
    elif kind == "scenarios":
        n=Scenario.objects.filter(project__owner=user).count()
        maximum=15
    else:
        n=Run.objects.filter(scenario__project__owner=user).count()
        maximum=30
    if n+add>maximum:
        return limit_message("Достигнут лимит временной демо-сессии. Удалите ненужную модель в разделе «Мои модели» и попробуйте снова.")
    return None


@never_cache
@require_http_methods(["GET","POST"])
def launch(request):
    if not enabled():
        raise Http404
    if request.method=="GET":
        return render(request,"twin/demo.html",{"active":""})
    if request.user.is_authenticated and not is_guest(request.user):
        return redirect("index")
    existing = Run.objects.filter(pk=request.session.get("demo_run"),
                                  scenario__project__owner=request.user.pk).first() if is_guest(request.user) else None
    if existing is not None:
        return redirect("dashboard",existing.pk)
    if is_guest(request.user):
        for kind in ("models","scenarios","runs"):
            if (response:=bounded_workspace(request.user,kind)) is not None:
                return response
    Users=get_user_model()
    if not request.user.is_authenticated and Users.objects.filter(username__startswith=PREFIX,password__startswith="!").count()>=100:
        return limit_message("Демо достигло лимита временных сессий. Повторите попытку позже.")
    preset=PRESETS["venio"]
    cfg={**preset[1](),"default_horizon":preset[2],"default_target":preset[3]}
    result=run_model(cfg,preset[2],preset[3])
    with transaction.atomic():
        guest=request.user if is_guest(request.user) else Users.objects.create_user(username=PREFIX+uuid4().hex)
        project=Production.objects.create(owner=guest,name="VENIO-C · учебная модель")
        scenario=project.scenarios.create(name="Базовый сценарий",config=cfg)
        run=scenario.runs.create(revision=scenario.revision,snapshot=deepcopy(cfg),
                                 horizon=preset[2],target=preset[3],result=result)
    if not request.user.is_authenticated:
        login(request,guest)
    request.session.set_expiry(LIFETIME)
    request.session["demo_run"]=run.pk
    return redirect("dashboard",run.pk)
