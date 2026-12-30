from sqlalchemy import Column, Integer, String, Boolean, DateTime


from db.base import Base
from db.soft_delete import SoftDelete
from db.clock import utc_now


class NoteFolder(SoftDelete, Base):
    # deleted_at/trash_batch: lixeira (db/soft_delete.py)
    __tablename__ = "note_folders"

    id = Column(Integer, primary_key=True, index=True)

    name = Column(String, nullable=False)

    color = Column(String, nullable=True)
    icon = Column(String, nullable=True)

    order = Column(Integer, nullable=False)

    is_pinned = Column(Boolean, nullable=True)


    created_at = Column(DateTime, default=utc_now, nullable=False)
