from dotenv import load_dotenv
from fastapi import FastAPI

from app.errors import install_error_handlers
from app.routes import router

load_dotenv()

app = FastAPI(title="Mystery Trip API", version="0.1.0")
install_error_handlers(app)
app.include_router(router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
