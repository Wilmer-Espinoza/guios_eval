from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .forms import OrganizationForm, SoftwareForm
from .models import Dimension, Factor, ImportanceLevel, Scope, Subfactor


class CatalogModelTests(TestCase):
    def setUp(self):
        self.dimension = Dimension.objects.create(
            nombre="Tecnológica",
            codigo="TEC",
            descripcion="Dimensión tecnológica",
            orden=1,
        )
        self.factor = Factor.objects.create(
            dimension=self.dimension,
            nombre="Compatibilidad",
            importancia_experto=ImportanceLevel.IMPORTANTE,
            importancia_literatura=ImportanceLevel.IMPORTANTE,
            importancia_sugerida=ImportanceLevel.IMPORTANTE,
            alcance_predeterminado=Scope.EXTERNO,
            orden=1,
        )

    def test_dimension_and_factor_are_created(self):
        self.assertEqual(str(self.dimension), "Tecnológica (TEC)")
        self.assertEqual(self.factor.dimension, self.dimension)
        self.assertTrue(self.factor.is_active)

    def test_subfactor_is_created_for_factor(self):
        subfactor = Subfactor.objects.create(
            factor=self.factor,
            nombre="El software utiliza formatos estándar",
            orden=1,
        )
        self.assertEqual(subfactor.factor, self.factor)
        self.assertIn("Compatibilidad", str(subfactor))


class LoadGuiosCatalogCommandTests(TestCase):
    def test_command_loads_complete_catalog_and_is_idempotent(self):
        output = StringIO()
        call_command("load_guios_catalog", stdout=output)

        self.assertEqual(Dimension.objects.count(), 3)
        self.assertEqual(Factor.objects.count(), 18)
        self.assertEqual(Subfactor.objects.count(), 61)
        self.assertEqual(Factor.objects.filter(dimension__codigo="TEC").count(), 9)
        self.assertEqual(Factor.objects.filter(dimension__codigo="ORG").count(), 8)
        self.assertEqual(Factor.objects.filter(dimension__codigo="ECO").count(), 1)

        call_command("load_guios_catalog", stdout=output)
        self.assertEqual(Dimension.objects.count(), 3)
        self.assertEqual(Factor.objects.count(), 18)
        self.assertEqual(Subfactor.objects.count(), 61)


class CatalogSoftStateTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="catalog-admin",
            email="admin@example.com",
            password="safe-test-password",
        )
        self.client.force_login(self.user)
        call_command("load_guios_catalog", stdout=StringIO())
        self.factor = Factor.objects.get(nombre="Compatibilidad")
        self.subfactor = self.factor.subfactores.first()

    def test_factor_toggle_changes_logical_state_without_deleting(self):
        response = self.client.post(reverse("catalog:factor_toggle", args=(self.factor.pk,)))
        self.assertRedirects(response, reverse("catalog:index"))
        self.factor.refresh_from_db()
        self.assertFalse(self.factor.is_active)
        self.assertTrue(Factor.objects.filter(pk=self.factor.pk).exists())

    def test_subfactor_toggle_changes_logical_state_without_deleting(self):
        response = self.client.post(reverse("catalog:subfactor_toggle", args=(self.subfactor.pk,)))
        self.assertRedirects(
            response,
            reverse("catalog:factor_subfactors", args=(self.factor.pk,)),
        )
        self.subfactor.refresh_from_db()
        self.assertFalse(self.subfactor.is_active)
        self.assertTrue(Subfactor.objects.filter(pk=self.subfactor.pk).exists())

    def test_get_request_cannot_change_factor_state(self):
        response = self.client.get(reverse("catalog:factor_toggle", args=(self.factor.pk,)))
        self.assertEqual(response.status_code, 405)
        self.factor.refresh_from_db()
        self.assertTrue(self.factor.is_active)

    def test_catalog_management_pages_render(self):
        routes = (
            reverse("catalog:index"),
            reverse("catalog:factor_create"),
            reverse("catalog:factor_edit", args=(self.factor.pk,)),
            reverse("catalog:factor_subfactors", args=(self.factor.pk,)),
            reverse("catalog:subfactor_create", args=(self.factor.pk,)),
            reverse("catalog:subfactor_edit", args=(self.subfactor.pk,)),
        )
        for route in routes:
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 200)


class CatalogPermissionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="catalog-reader",
            password="safe-test-password",
        )
        call_command("load_guios_catalog", stdout=StringIO())
        self.client.force_login(self.user)

    def test_evaluator_can_read_but_cannot_modify_catalog(self):
        factor = Factor.objects.first()
        self.assertEqual(self.client.get(reverse("catalog:index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("catalog:factor_create")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("catalog:factor_toggle", args=(factor.pk,))).status_code,
            403,
        )


class CatalogFormTests(TestCase):
    @staticmethod
    def organization_data(**overrides):
        data = {
            "nombre": "Fundación Educativa Andina",
            "ruc": "0999999999001",
            "sector": "Educación",
            "direccion": "Avenida Principal 123",
            "telefono": "+593 99-999-9999",
            "correo_institucional": "contacto@example.com",
            "is_active": True,
        }
        data.update(overrides)
        return data

    @staticmethod
    def software_data(**overrides):
        data = {
            "nombre": "Suite Comunitaria",
            "version": "v2.5.1",
            "tipo": "Ofimática",
            "proveedor": "Comunidad FLOSS",
            "licencia": "GPL-3.0",
            "descripcion": "Solución FLOSS para productividad institucional.",
            "is_active": True,
        }
        data.update(overrides)
        return data

    def test_organization_form_is_ready(self):
        form = OrganizationForm(
            data={
                "nombre": "Organización de prueba",
                "ruc": "0999999999001",
                "sector": "Educación",
                "direccion": "Dirección de prueba",
                "telefono": "0999999999",
                "correo_institucional": "contacto@example.com",
                "is_active": True,
            }
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_software_form_is_ready(self):
        form = SoftwareForm(
            data={
                "nombre": "Software de prueba",
                "version": "1.0",
                "tipo": "Ofimática",
                "proveedor": "Comunidad",
                "licencia": "GPL-3.0",
                "descripcion": "Solución FLOSS de prueba.",
                "is_active": True,
            }
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_organization_only_requires_a_nonblank_name(self):
        form = OrganizationForm(data=self.organization_data(nombre="   ", sector=" ", direccion="   "))
        self.assertFalse(form.is_valid())
        self.assertIn("nombre", form.errors)
        self.assertNotIn("sector", form.errors)
        self.assertNotIn("direccion", form.errors)

    def test_organization_accepts_simple_names_without_subjective_validation(self):
        form = OrganizationForm(data=self.organization_data(nombre="qwe"))
        self.assertTrue(form.is_valid(), form.errors)

    def test_organization_accepts_optional_fields_empty(self):
        form = OrganizationForm(
            data=self.organization_data(
                ruc="",
                sector="",
                direccion="",
                telefono="",
                correo_institucional="",
            )
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_organization_validates_ruc_length_and_digits(self):
        for ruc in ("123456789", "12345678901234", "179ABC9999001"):
            with self.subTest(ruc=ruc):
                form = OrganizationForm(data=self.organization_data(ruc=ruc))
                self.assertFalse(form.is_valid())
                self.assertIn("ruc", form.errors)

    def test_organization_validates_email_and_phone(self):
        form = OrganizationForm(
            data=self.organization_data(
                telefono="teléfono inválido",
                correo_institucional="correo-sin-dominio",
            )
        )
        self.assertFalse(form.is_valid())
        self.assertIn("telefono", form.errors)
        self.assertIn("correo_institucional", form.errors)

    def test_software_only_requires_a_nonblank_name(self):
        form = SoftwareForm(
            data=self.software_data(
                version=" ",
                tipo=" ",
                proveedor=" ",
                licencia=" ",
                descripcion=" ",
            )
        )
        self.assertTrue(form.is_valid(), form.errors)

        missing_name = SoftwareForm(data=self.software_data(nombre=" "))
        self.assertFalse(missing_name.is_valid())
        self.assertIn("nombre", missing_name.errors)

    def test_software_accepts_flexible_version_and_short_description(self):
        form = SoftwareForm(
            data=self.software_data(version="versión desconocida", descripcion="Muy corta")
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_forms_expose_frontend_validation_attributes(self):
        organization_form = OrganizationForm()
        software_form = SoftwareForm()
        self.assertEqual(organization_form.fields["ruc"].widget.attrs["pattern"], "[0-9]{10,13}")
        self.assertTrue(organization_form.fields["nombre"].required)
        self.assertFalse(organization_form.fields["ruc"].required)
        self.assertTrue(software_form.fields["nombre"].required)
        self.assertFalse(software_form.fields["descripcion"].required)
