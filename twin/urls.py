from django.urls import path
from django.contrib.auth.views import LoginView,LogoutView
from django.shortcuts import redirect
from . import views as v, demo

class EntryLoginView(LoginView):
 def dispatch(self, request, *args, **kwargs):
    if demo.enabled() and not request.user.is_authenticated:
        return redirect('demo')
    return super().dispatch(request, *args, **kwargs)
urlpatterns=[
 path("demo/",demo.launch,name="demo"),
 path("login/",EntryLoginView.as_view(template_name="twin/login.html"),name="login"),
 path("register/",v.register,name="register"),path("logout/",LogoutView.as_view(),name="logout"),
 path("",v.index,name="index"),path("create/",v.create,name="create"),
 path("project/<int:pk>/open/",v.choose_project,name="choose_project"),
 path("project/<int:pk>/<str:action>/",v.project_action,name="project_action"),
 path("scenario/<int:pk>/",v.editor,name="editor"),path("scenario/<int:pk>/clone/",v.clone,name="clone"),
 path("scenario/<int:pk>/simulation/",v.simulation,name="simulation"),path("scenario/<int:pk>/latest/",v.latest,name="latest"),
 path("scenario/<int:pk>/comparison/",v.compare,name="compare"),
 path("result/<int:pk>/rerun/",v.rerun,name="rerun"),path("result/<int:pk>/",v.dashboard,name="dashboard"),path("result/<int:pk>/improve/",v.improve,name="improve"),
]
