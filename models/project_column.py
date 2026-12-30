from sqlalchemy import Column, Integer, String, ForeignKey, Text, DateTime
from sqlalchemy.orm import relationship

from db.base import Base
from db.soft_delete import SoftDelete
from db.clock import utc_now


class Column(SoftDelete, Base):
    # deleted_at/trash_batch: lixeira (db/soft_delete.py)
    __tablename__ = "project_columns"

    id = Column(Integer, primary_key=True, index=True)

    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)

    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)

    color = Column(String, nullable=True)
    icon = Column(String, nullable=True)

    notes_id = Column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)

    order = Column(Integer, nullable=False)

    created_at = Column(DateTime, default=utc_now, nullable=False)

    # Relacionamentos
    cards = relationship(
        "Card",
        backref="column",
        cascade="all, delete-orphan",
        order_by="Card.order"
    )