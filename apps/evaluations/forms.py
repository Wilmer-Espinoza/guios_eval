from django import forms

from apps.catalog.forms import (
    CHECKBOX_CLASS,
    INPUT_CLASS,
    OrganizationValidationMixin,
    SoftwareValidationMixin,
)
from apps.catalog.models import ImportanceLevel, Organization, Software

from .models import ComplianceLevel, Evaluation


class StyledFormMixin:
    def apply_styles(self):
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = CHECKBOX_CLASS
            else:
                field.widget.attrs["class"] = INPUT_CLASS


class OrganizationDataForm(OrganizationValidationMixin, StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Organization
        fields = ("nombre", "ruc", "sector", "direccion", "telefono", "correo_institucional")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_styles()
        self.configure_organization_fields()


class SoftwareDataForm(SoftwareValidationMixin, StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Software
        fields = ("nombre", "version", "tipo", "proveedor", "licencia", "descripcion")
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_styles()
        self.configure_software_fields()


class EvaluationGeneralForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Evaluation
        fields = ("observations",)
        widgets = {"observations": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_styles()


class FactorDecisionForm(forms.Form):
    def __init__(self, *args, evaluation_factors, **kwargs):
        super().__init__(*args, **kwargs)
        for evaluation_factor in evaluation_factors:
            self.fields[f"factor_{evaluation_factor.pk}"] = forms.TypedChoiceField(
                label=f"Importancia de {evaluation_factor.factor_name_snapshot}",
                choices=(("", "Seleccione"), *ImportanceLevel.choices),
                coerce=int,
                empty_value=None,
                required=False,
                initial=evaluation_factor.importancia_decisor,
                widget=forms.Select(attrs={"class": "factor-importance-select form-input py-2"}),
            )


class SubfactorComplianceForm(forms.Form):
    def __init__(self, *args, evaluation_subfactors, **kwargs):
        super().__init__(*args, **kwargs)
        for subfactor in evaluation_subfactors:
            self.fields[f"subfactor_{subfactor.pk}"] = forms.TypedChoiceField(
                label=subfactor.subfactor_name_snapshot,
                choices=(("", "Pendiente"), *ComplianceLevel.choices),
                coerce=int,
                empty_value=None,
                required=False,
                initial=subfactor.nivel_cumplimiento,
                widget=forms.Select(attrs={"class": "subfactor-level-select form-input py-2"}),
            )
