from sqlalchemy import Column, Integer, String, ForeignKey, Text, Boolean, DateTime
from sqlalchemy.orm import relationship

from db.base import Base
from db.soft_delete import SoftDelete
from db.clock import utc_now


class TaskList(SoftDelete, Base):
    # deleted_at/trash_batch: lixeira (db/soft_delete.py)
    __tablename__ = "task_lists"

    id = Column(Integer, primary_key=True, index=True)

    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)

    color = Column(String, nullable=True)
    icon = Column(String, nullable=True)

    is_pinned = Column(Boolean, default=False, nullable=False)

    order = Column(Integer, nullable=False)

    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, nullable=True)


    notes_id = Column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)

    # Slot de nota aceita nota OU pasta (nunca os dois): setar um zera o

    # outro (ver routes/links.py). Pasta é dinâmica: valem as notas que

    # estiverem nela no momento.

    note_folder_id = Column(Integer, ForeignKey("note_folders.id", ondelete="SET NULL"), nullable=True)

    # Prazo = um Event de verdade, não uma data literal (ver models/event.py).
    event_id = Column(Integer, ForeignKey("events.id", ondelete="SET NULL"), nullable=True)

    # Quadrante do Eisenhower (1 FAZER, 2 AGENDAR, 3 DELEGAR, 4 DELETAR — ver
    # aba Prioridades em templates/tasks.html). Único lugar onde prioridade existe: Task e Card
    # não têm rank próprio; o card vinculado a esta lista mostra este.
    rank = Column(Integer, nullable=True)

    # Relacionamentos
    tasks = relationship(
        "Task",
        backref="task_list",
        cascade="all, delete-orphan",
        order_by="Task.order"
    )