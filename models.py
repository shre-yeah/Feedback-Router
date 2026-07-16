from datetime import datetime
 
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean
from sqlalchemy.dialects.postgresql import JSONB
 
from database import Base
 
 
class TicketLog(Base):
    __tablename__ = "ticket_logs"
 
    id = Column(Integer, primary_key=True)
    query = Column(Text, nullable=False)
    response = Column(JSONB, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

