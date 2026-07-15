from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import UserProfile, UserRole


class AuthenticationBaseTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="evaluador",
            password="clave-segura-pruebas",
        )

    def test_profile_is_created_for_new_user(self):
        profile = UserProfile.objects.get(user=self.user)
        self.assertEqual(profile.role, UserRole.EVALUADOR)

    def test_dashboard_requires_authentication(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('dashboard')}")

    def test_authenticated_user_can_open_dashboard(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Panel principal")
        self.assertContains(response, "<title>Panel principal | GUIOS Eval</title>", html=True)
        self.assertContains(response, "images/guios-mark.svg")

    def test_login_has_professional_title_and_favicon(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, "<title>Iniciar sesión | GUIOS Eval</title>", html=True)
        self.assertContains(response, "images/guios-mark.svg")

    def test_all_initial_sections_are_available_to_authenticated_user(self):
        self.client.force_login(self.user)
        route_names = (
            "evaluations:index",
            "catalog:index",
            "evaluations:results",
            "reports:index",
            "accounts:configuration",
        )

        for route_name in route_names:
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)

    def test_main_sections_have_complete_browser_titles(self):
        self.client.force_login(self.user)
        expected_titles = {
            "evaluations:index": "Evaluaciones | GUIOS Eval",
            "catalog:index": "Administración | GUIOS Eval",
            "evaluations:results": "Resultados | GUIOS Eval",
            "reports:index": "Reportes generados | GUIOS Eval",
            "accounts:configuration": "Configuración | GUIOS Eval",
        }
        for route_name, title in expected_titles.items():
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertContains(response, f"<title>{title}</title>", html=True)
