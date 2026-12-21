from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

app = FastAPI(title="Secret Trip API", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
