from prompt import SYSTEM_PROMPT
from openai import OpenAI
import dotenv
import os, json

dotenv.load_dotenv()
client = OpenAI(api_key=os.getenv("OPEN_AI_API_KEY"))

def call_model(ticket_text :str) -> dict:
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": ticket_text}
        ]
    )
    return json.loads(response.choices[0].message.content)