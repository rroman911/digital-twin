from django.db import models
from django.conf import settings

class Production(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    updated = models.DateTimeField(auto_now=True)

class Scenario(models.Model):
    project = models.ForeignKey(Production,on_delete=models.CASCADE,related_name="scenarios")
    name = models.CharField(max_length=100)
    config = models.JSONField()
    revision = models.PositiveIntegerField(default=1)

class Run(models.Model):
    scenario = models.ForeignKey(Scenario,on_delete=models.CASCADE,related_name="runs")
    revision = models.PositiveIntegerField()
    snapshot = models.JSONField()
    horizon = models.PositiveIntegerField()
    target = models.PositiveIntegerField()
    result = models.JSONField()
    created = models.DateTimeField(auto_now_add=True)
