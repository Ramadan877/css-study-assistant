from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse

from schemas import QuestionRequest
from retrieval.database_search import load_database_chunks
from run_search import answer_question


app = FastAPI(title="CSS Study Assistant")
HOME_PAGE = Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/", response_class=FileResponse, include_in_schema=False)
def home():
    return FileResponse(HOME_PAGE, media_type="text/html")


@app.get("/health")
def health_check():
    return {"state": "ok"}


@app.post("/questions")
def submit_question(request: QuestionRequest):
    chunks = load_database_chunks()
    answer = answer_question(request.question, chunks)
    return {"answer": answer}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
