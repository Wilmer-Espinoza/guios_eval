from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog.catalog_data import DIMENSIONS, FACTORS, SUBFACTORS
from apps.catalog.models import Dimension, Factor, Subfactor
from apps.literature.models import LiteratureMetric


class Command(BaseCommand):
    help = "Carga o actualiza el catálogo académico base del método GUIOS."

    @transaction.atomic
    def handle(self, *args, **options):
        if len(DIMENSIONS) != 3 or len(FACTORS) != 18 or sum(map(len, SUBFACTORS.values())) != 61:
            raise CommandError("El catálogo base no contiene la estructura GUIOS completa.")
        dimensions = {}
        created_dimensions = 0
        created_factors = 0
        created_subfactors = 0

        for order, (code, name, description) in enumerate(DIMENSIONS, start=1):
            dimension, created = Dimension.objects.get_or_create(
                codigo=code,
                defaults={
                    "nombre": name,
                    "descripcion": description,
                    "orden": order,
                    "is_active": True,
                },
            )
            if not created:
                dimension.nombre = name
                dimension.descripcion = description
                dimension.orden = order
                dimension.save(update_fields=("nombre", "descripcion", "orden"))
            dimensions[code] = dimension
            created_dimensions += int(created)

        factors = {}
        for order, factor_data in enumerate(FACTORS, start=1):
            code, name, expert, literature, suggested, scope = factor_data
            factor, created = Factor.objects.get_or_create(
                dimension=dimensions[code],
                nombre=name,
                defaults={
                    "descripcion": f"Factor GUIOS: {name}.",
                    "importancia_experto": expert,
                    "importancia_literatura": literature,
                    "importancia_sugerida": suggested,
                    "alcance_predeterminado": scope,
                    "orden": order,
                    "is_active": True,
                },
            )
            if not created:
                factor.importancia_experto = expert
                # Una recarga del catálogo no debe destruir una actualización
                # bibliográfica ya calculada. Sin métrica se restaura la base
                # académica reproducible incluida en catalog_data.py.
                has_literature_metric = LiteratureMetric.objects.filter(factor=factor).exists()
                if not has_literature_metric:
                    factor.importancia_literatura = literature
                    factor.importancia_sugerida = suggested
                factor.alcance_predeterminado = scope
                factor.orden = order
                update_fields = ["importancia_experto", "alcance_predeterminado", "orden"]
                if not has_literature_metric:
                    update_fields.extend(("importancia_literatura", "importancia_sugerida"))
                factor.save(update_fields=update_fields)
            factors[name] = factor
            created_factors += int(created)

        for factor_name, names in SUBFACTORS.items():
            factor = factors[factor_name]
            for order, name in enumerate(names, start=1):
                subfactor, created = Subfactor.objects.get_or_create(
                    factor=factor,
                    nombre=name,
                    defaults={"orden": order, "is_active": True},
                )
                if not created and subfactor.orden != order:
                    subfactor.orden = order
                    subfactor.save(update_fields=("orden",))
                created_subfactors += int(created)

        self.stdout.write(
            self.style.SUCCESS(
                "Catálogo GUIOS listo: "
                f"{Dimension.objects.count()} dimensiones, "
                f"{Factor.objects.count()} factores y "
                f"{Subfactor.objects.count()} subfactores. "
                f"Nuevos: {created_dimensions}/{created_factors}/{created_subfactors}."
            )
        )
