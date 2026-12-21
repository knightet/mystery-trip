import logging

from dotenv import load_dotenv
from fastapi import FastAPI

from app.errors import install_error_handlers
from app.routes import router

load_dotenv()

# 앱 로그(app.*)를 표준 출력으로. uvicorn 자기 로그는 uvicorn 설정을 따른다 (B10)
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="Mystery Trip API", version="0.1.0")
install_error_handlers(app)
app.include_router(router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
