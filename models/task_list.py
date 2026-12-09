from sqlalchemy import Column, Integer, String, ForeignKey, Text, Boolean, DateTime
from sqlalchemy.orm import relationship
from datetime import datetime

from db.base import Base


class TaskList(Base):
    __tablename__ = "task_lists"

    id = Column(Integer, primary_key=True, index=True)

    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)

    color = Column(String, nullable=True)
    icon = Column(String, nullable=True)

    is_pinned = Column(Boolean, default=False, nullable=False)

    order = Column(Integer, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=True)

    # Preenchido quando a lista vai pra Lixeira — controla a retenção antes
    # da exclusão permanente automática (mesmo esquema de Note.deleted_at).
    # Task individual NUNCA passa por aqui: apagar task é sempre definitivo
    # (recriar uma task é trivial; recriar uma lista inteira, não).
    deleted_at = Column(DateTime, nullable=True)

    notes_id = Column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)

    # Slot de nota aceita nota OU pasta (nunca os dois): setar um zera o

    # outro (ver routes/links.py). Pasta é dinâmica: valem as notas que

    # estiverem nela no momento.

    note_folder_id = Column(Integer, ForeignKey("note_folders.id", ondelete="SET NULL"), nullable=True)

    # Prazo = um Event de verdade, não uma data literal (ver models/event.py).
    event_id = Column(Integer, ForeignKey("events.id", ondelete="SET NULL"), nullable=True)

    # Quadrante do Eisenhower (1 FAZER, 2 AGENDAR, 3 DELEGAR, 4 DELETAR — ver
    # templates/ranks.html). Quando esta lista está linkada a um Card de
    # projeto, é ESTE campo (não Card.rank) que decide a prioridade exibida
    # no card — sem meio-termo, mesma regra de nome/cor/ícone/nota/prazo
    # (ver models/project_card.py e routes/projects.py).
    rank = Column(Integer, nullable=True)

    # Relacionamentos
    tasks = relationship(
        "Task",
        backref="task_list",
        cascade="all, delete-orphan",
        order_by="Task.order"
    )