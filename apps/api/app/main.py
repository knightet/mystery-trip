from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

app = FastAPI(title="Mystery Trip API", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
