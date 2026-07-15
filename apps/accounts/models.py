from django.conf import settings
from django.db import models


class UserRole(models.TextChoices):
    ADMINISTRADOR = "ADMINISTRADOR", "Administrador"
    EVALUADOR = "EVALUADOR", "Evaluador"


class UserProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(
        "rol",
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.EVALUADOR,
    )

    class Meta:
        verbose_name = "perfil de usuario"
        verbose_name_plural = "perfiles de usuario"

    def __str__(self):
        return f"{self.user.get_username()} - {self.get_role_display()}"
