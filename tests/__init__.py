"""Testes do Planner. Rodar da raiz do projeto:

    venv/Scripts/python -W ignore::DeprecationWarning -m unittest discover -s tests -t .

(o -W só cala o aviso de datetime.utcnow() do Python 3.12+.)

Nunca tocam no planner.db real: tests/support.py aponta PLANNER_DB pra um
arquivo descartável numa pasta temporária ANTES de importar o app.
"""
