from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Date
from sqlalchemy.orm import relationship
from datetime import datetime

from db.base import Base


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)

    task_list_id = Column(Integer, ForeignKey("task_lists.id"), nullable=False)

    name = Column(String, nullable=False)

    # Sem cor/ícone/descrição próprios — herda visual da TaskList (ver
    # routes/tasks.py) e não tem campo de observação de texto livre.

    # Sem prioridade própria: o rank (Eisenhower) é da TaskList.

    order = Column(Integer, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=True)

    # Data em que foi marcada (None = aberta). Lista comum: presença = feito.
    # Lista com prazo recorrente: só vale se for da ocorrência vigente em
    # diante, então a tarefa "reinicia" sozinha à meia-noite (ver
    # _task_is_done em routes/tasks.py). Sem histórico.
    last_check = Column(Date, nullable=True)

    # Task só existe dentro da sua TaskList — sem ícone, cor, nota vinculada
    # ou prazo próprios (ver routes/tasks.py). Único vínculo possível é
    # task_list_id acima; visual e prazo vêm inteiramente da lista-mãe.