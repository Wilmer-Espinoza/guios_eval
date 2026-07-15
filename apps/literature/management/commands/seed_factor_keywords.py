from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog.models import Factor
from apps.literature.constants import FACTOR_KEYWORDS
from apps.literature.models import FactorKeyword, LiteratureSource


class Command(BaseCommand):
    help = "Carga palabras clave bibliográficas para los 18 factores GUIOS."

    @transaction.atomic
    def handle(self, *args, **options):
        LiteratureSource.objects.update_or_create(
            codigo="OPENALEX",
            defaults={
                "nombre": "OpenAlex",
                "descripcion": "Índice bibliográfico abierto usado como fuente principal.",
                "is_active": True,
            },
        )
        LiteratureSource.objects.update_or_create(
            codigo="SCOPUS",
            defaults={
                "nombre": "Scopus",
                "descripcion": "Fuente bibliográfica opcional que requiere una clave de API.",
                "is_active": True,
            },
        )

        created = 0
        existing = 0
        processed = 0
        missing = []
        for factor_name, keywords in FACTOR_KEYWORDS.items():
            factor = Factor.objects.filter(nombre=factor_name).first()
            if factor is None:
                missing.append(factor_name)
                continue
            processed += 1
            for keyword in keywords:
                _, was_created = FactorKeyword.objects.get_or_create(
                    factor=factor,
                    keyword=keyword,
                    defaults={"is_active": True},
                )
                created += int(was_created)
                existing += int(not was_created)

        if missing:
            self.stdout.write(self.style.WARNING("Factores no encontrados: " + ", ".join(missing)))
        self.stdout.write(
            self.style.SUCCESS(
                f"Factores procesados: {processed}; palabras clave nuevas: {created}; "
                f"ya existentes: {existing}; errores: {len(missing)}."
            )
        )
