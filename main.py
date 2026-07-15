from fastapi import FastAPI
from pydantic import BaseModel

from classifier import classify

app= FastAPI(title ="Smart ticket Routing")

class TicketRequest(BaseModel):
    ticket_text: str

class TicketResponse(BaseModel):
    category: str
    priority: str
    assigned_team: str
    confidence: float
    reasoning : Optional[str] = Field(, description="Reasoning for the classification, max 12 words")

class TicketErrorResponse(BaseModel):
    error: str

@app.get("/health")
def health_check():
    print("health is foiiiineeee")
    return {"status": "okaiiiii"}

@app.post("/classify", response_model=TicketResponse)
def classify_ticket(ticket_request: TicketRequest):
    result = classify(ticket_request.ticket_text)
    return TicketResponse(**result)





