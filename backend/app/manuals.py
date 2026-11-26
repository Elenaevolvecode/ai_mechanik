"""Реестр руководств: файл, обозначение документа (поле references[].manual) и двигатели."""
from dataclasses import dataclass

from .config import settings


@dataclass(frozen=True)
class Manual:
    id: str                  # короткий id для URL и ссылок
    file: str                # имя файла в manuals/
    designation: str         # обозначение для заявки (раздел 3 ТЗ)
    kind: str                # РЭ / РК
    engines: tuple[str, ...]  # значения engine_model из vehicles.json


MANUALS: list[Manual] = [
    Manual("yamz236_re", "ЯМЗ_236_руководство по эксплуатации.pdf", "236-3902150-Б РЭ",
           "руководство по эксплуатации", ("ЯМЗ-236М2",)),
    Manual("yamz236_rk", "ЯМЗ_236_руководство по РЕМОНТУ.pdf", "236.01.01 РК",
           "руководство по ремонту", ("ЯМЗ-236М2",)),
    Manual("yamz536_re", "yamz-536_re_2016.pdf", "536.3902150 РЭ",
           "руководство по эксплуатации", ("ЯМЗ-536",)),
    Manual("yamz536_rk", "yamz-536_rk_2013.pdf", "536.01.02 РК",
           "руководство по ремонту", ("ЯМЗ-536",)),
    Manual("zmz5234_rk", "zmz-5234_rk_2025.pdf",
           "Двигатели ЗМЗ-5234.10 со сцеплением. Руководство по ремонту",
           "руководство по ремонту", ("ЗМЗ-5234.10",)),
    Manual("zmz409_rk", "zmz-40904-40905_rk_2025.pdf",
           "ЗМЗ-40904.10, ЗМЗ-40905.10. Руководство по эксплуатации, техническому обслуживанию и ремонту",
           "руководство по эксплуатации, ТО и ремонту", ("ЗМЗ-40904.10", "ЗМЗ-40905.10")),
]

BY_ID = {m.id: m for m in MANUALS}
BY_DESIGNATION = {m.designation: m for m in MANUALS}


def manuals_for_engine(engine_model: str) -> list[Manual]:
    return [m for m in MANUALS if engine_model in m.engines]


def manual_path(m: Manual):
    return settings.manuals_dir / m.file
