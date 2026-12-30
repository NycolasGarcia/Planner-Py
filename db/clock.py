"""Hora atual em UTC, no formato que o banco sempre guardou.

datetime.utcnow() foi descontinuado (Python 3.12+). Isto devolve o mesmo
valor: UTC sem fuso (naive), que é como as colunas DateTime gravam e como o
front lê (Planner.parseUtc em static/js/utils.js acrescenta o "Z").
"""
from datetime import datetime, timezone


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)
