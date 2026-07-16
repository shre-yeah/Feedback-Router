from typing import Optional
from fastapi import FastAPI, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from classifier import classify
from database import init_db, get_db
from models import TicketLog



app= FastAPI(title ="Smart ticket Routing")

@app.on_event("startup")
def on_startup():
    init_db()

class TicketRequest(BaseModel):
    ticket_text: str

class TicketResponse(BaseModel):
    category: str
    priority: str
    assigned_team: str
    confidence: float
    reasoning : Optional[str] = Field(description="Reasoning for the classification, max 12 words")

class TicketErrorResponse(BaseModel):
    error: str

@app.get("/health")
def health_check():
    print("health is foiiiineeee")
    return {"status": "health is okaiiiii"}

@app.post("/classify", response_model=TicketResponse)
def classify_ticket(ticket_request: TicketRequest, db: Session = Depends(get_db)):
    result = classify(ticket_request.ticket_text)

    log_entry = TicketLog(query=ticket_request.ticket_text, response=result)
    db.add(log_entry)
    db.commit()

    return TicketResponse(**result)

@app.get("/tickets")
def list_tickets(limit: int = 20, db: Session = Depends(get_db)):
    logs = db.query(TicketLog).order_by(TicketLog.id.desc()).limit(limit).all()
    return [
        {
            "id": log.id,
            "query": log.query,
            "response": log.response,
            "created_at": log.created_at,
        }
        for log in logs
    ]
 



