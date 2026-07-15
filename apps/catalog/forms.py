from django import forms
from django.core.exceptions import ValidationError

from .models import Factor, Organization, Software, Subfactor


INPUT_CLASS = (
    "w-full rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm "
    "text-guios-text outline-none transition focus:border-guios-blue focus:ring-4 focus:ring-blue-100"
)
CHECKBOX_CLASS = "h-4 w-4 rounded border-slate-300 text-guios-blue focus:ring-guios-blue"

def _clean_required_name(value, message):
    value = (value or "").strip()
    if not value:
        raise ValidationError(message)
    return value


class OrganizationValidationMixin:
    """Validaciones compartidas por evaluación y administración."""

    def configure_organization_fields(self):
        field_attrs = {
            "nombre": {"required": True, "maxlength": 180, "autocomplete": "organization"},
            "ruc": {"maxlength": 13, "pattern": "[0-9]{10,13}", "inputmode": "numeric", "autocomplete": "off"},
            "sector": {"maxlength": 120},
            "direccion": {"maxlength": 255, "autocomplete": "street-address"},
            "telefono": {"maxlength": 24, "pattern": "[0-9+\\- ]+", "inputmode": "tel", "autocomplete": "tel"},
            "correo_institucional": {"maxlength": 254, "autocomplete": "email"},
        }
        optional_fields = {"ruc", "sector", "direccion", "telefono", "correo_institucional"}
        for name, attrs in field_attrs.items():
            self.fields[name].required = name not in optional_fields
            self.fields[name].widget.attrs.pop("required", None)
            self.fields[name].widget.attrs.update(attrs)
        self.fields["nombre"].error_messages["required"] = "Ingrese el nombre de la organización."
        self.fields["correo_institucional"].error_messages["invalid"] = "Ingrese un correo válido."
        self.fields["ruc"].help_text = "Opcional. Si lo ingresa, use entre 10 y 13 dígitos."
        self.fields["telefono"].help_text = "Opcional. Puede incluir números, espacios, + o guiones."
        self.fields["correo_institucional"].help_text = "Opcional. Si lo ingresa, use un correo válido."

    def clean_nombre(self):
        return _clean_required_name(
            self.cleaned_data.get("nombre"),
            "Ingrese el nombre de la organización.",
        )

    def clean_ruc(self):
        value = (self.cleaned_data.get("ruc") or "").strip()
        if not value:
            return None
        if not value.isdigit():
            raise ValidationError("El RUC debe contener solo números.")
        if not 10 <= len(value) <= 13:
            raise ValidationError("El RUC debe tener entre 10 y 13 dígitos.")
        return value

    def clean_sector(self):
        return (self.cleaned_data.get("sector") or "").strip()

    def clean_direccion(self):
        return (self.cleaned_data.get("direccion") or "").strip()

    def clean_telefono(self):
        value = (self.cleaned_data.get("telefono") or "").strip()
        if not value:
            return ""
        if any(not (character.isdigit() or character in " +-" ) for character in value):
            raise ValidationError("El teléfono contiene caracteres no permitidos.")
        return value

    def clean_correo_institucional(self):
        value = (self.cleaned_data.get("correo_institucional") or "").strip()
        return value


class SoftwareValidationMixin:
    """Reglas de calidad mínimas para el software evaluado."""

    def configure_software_fields(self):
        field_attrs = {
            "nombre": {"required": True, "maxlength": 180},
            "version": {"maxlength": 80, "placeholder": "Ej.: 1.0 o versión académica"},
            "tipo": {"maxlength": 120, "placeholder": "Ej.: ERP, CRM u Ofimática"},
            "proveedor": {"maxlength": 180},
            "licencia": {"maxlength": 120, "placeholder": "Ej.: GPL, MIT o Apache-2.0"},
            "descripcion": {"maxlength": 2000},
        }
        optional_fields = {"version", "tipo", "proveedor", "licencia", "descripcion"}
        for name, attrs in field_attrs.items():
            self.fields[name].required = name not in optional_fields
            self.fields[name].widget.attrs.pop("required", None)
            self.fields[name].widget.attrs.update(attrs)
        self.fields["nombre"].error_messages["required"] = "Ingrese el nombre del software."
        self.fields["version"].help_text = "Opcional. Puede usar cualquier identificación de versión."
        self.fields["descripcion"].help_text = "Opcional. Puede añadir una breve descripción de la solución."

    def clean_nombre(self):
        return _clean_required_name(
            self.cleaned_data.get("nombre"),
            "Ingrese el nombre del software.",
        )

    def clean_version(self):
        return (self.cleaned_data.get("version") or "").strip()

    def clean_tipo(self):
        return (self.cleaned_data.get("tipo") or "").strip()

    def clean_proveedor(self):
        return (self.cleaned_data.get("proveedor") or "").strip()

    def clean_licencia(self):
        return (self.cleaned_data.get("licencia") or "").strip()

    def clean_descripcion(self):
        return (self.cleaned_data.get("descripcion") or "").strip()


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = CHECKBOX_CLASS
            else:
                field.widget.attrs["class"] = INPUT_CLASS


class OrganizationForm(OrganizationValidationMixin, StyledModelForm):
    class Meta:
        model = Organization
        fields = (
            "nombre",
            "ruc",
            "sector",
            "direccion",
            "telefono",
            "correo_institucional",
            "is_active",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.configure_organization_fields()


class SoftwareForm(SoftwareValidationMixin, StyledModelForm):
    class Meta:
        model = Software
        fields = (
            "nombre",
            "version",
            "tipo",
            "proveedor",
            "licencia",
            "descripcion",
            "is_active",
        )
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.configure_software_fields()


class FactorForm(StyledModelForm):
    class Meta:
        model = Factor
        fields = (
            "nombre",
            "descripcion",
            "dimension",
            "importancia_experto",
            "importancia_literatura",
            "importancia_sugerida",
            "alcance_predeterminado",
            "orden",
            "is_active",
        )
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in ("importancia_literatura", "importancia_sugerida"):
            self.fields[field_name].disabled = True
            self.fields[field_name].help_text = "Se actualiza mediante el servicio bibliográfico."


class SubfactorForm(StyledModelForm):
    class Meta:
        model = Subfactor
        fields = ("factor", "nombre", "descripcion", "orden", "is_active")
        widgets = {
            "nombre": forms.Textarea(attrs={"rows": 3}),
            "descripcion": forms.Textarea(attrs={"rows": 4}),
        }
