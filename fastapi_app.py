from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import asyncio
import nest_asyncio
import uvicorn
from concurrent.futures import ThreadPoolExecutor

# Apply nest_asyncio
nest_asyncio.apply()

# Import logic
import runSingle
from runSingle import scraper_worker, db_consumer, QUEUE_MAXSIZE, DB_WORKER_THREADS

app = FastAPI(title="Tender Scraper API")

# ✅ ADD CORS MIDDLEWARE
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",   # React dev
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ScrapeRequest(BaseModel):
    query: str


@app.post("/scrape")
async def scrape_tender(request: ScrapeRequest):
    if not request.query or not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    runSingle.SHUTDOWN = False

    queue = asyncio.Queue(maxsize=QUEUE_MAXSIZE)
    executor = ThreadPoolExecutor(max_workers=DB_WORKER_THREADS)

    try:
        scraper_task = asyncio.create_task(
            scraper_worker(queue, search_query=request.query.strip())
        )
        consumer_task = asyncio.create_task(db_consumer(queue, executor))

        await asyncio.gather(scraper_task, consumer_task)

        return {
            "status": "success",
            "message": f"Scraping completed for query: {request.query}",
        }

    except Exception as e:
        runSingle.SHUTDOWN = True
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8007)
