#!/usr/bin/env python3
"""
FastAPI Tender Processing API

Endpoints:
- POST /process - Process single or multiple tenders by bid_no
- GET /status/{bid_no} - Get processing status of a tender
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional, Dict
from concurrent.futures import ThreadPoolExecutor, as_completed
import sys
import os

# Add helpers to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "helpers"))

# Import processing function from runSingle_simplified
from runSingle_simplified import process_single_tender, db_connect

app = FastAPI(
    title="Tender Processing API",
    description="API for processing GeM tenders with product matching and deviation analysis",
    version="1.0.0",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request/Response Models
class ProcessRequest(BaseModel):
    bid_numbers: List[str]  # Can be single or multiple bid numbers
    max_workers: Optional[int] = 10  # Number of parallel workers


class ProcessResponse(BaseModel):
    status: str  # "processing", "completed", "failed"
    total: int
    processed: int
    failed: int
    results: List[Dict]


class StatusResponse(BaseModel):
    bid_no: str
    status: str  # "completed", "not_relevant", "failed", "processing", "not_found"
    tender_title: Optional[str] = None
    relevancy: Optional[str] = None
    suggested_products: Optional[List] = None
    processing_date: Optional[str] = None


# Global processing tracker
processing_tracker = {}


def process_tender_wrapper(bid_number: str) -> Dict:
    """Wrapper to process a single tender and return result."""
    try:
        # Mark as processing
        processing_tracker[bid_number] = {"status": "processing"}

        # Process the tender
        process_single_tender(bid_number)

        # Update tracker
        processing_tracker[bid_number] = {"status": "completed"}

        return {
            "bid_no": bid_number,
            "status": "completed",
            "message": "Successfully processed",
        }
    except Exception as e:
        # Update tracker
        processing_tracker[bid_number] = {"status": "failed", "error": str(e)}

        return {"bid_no": bid_number, "status": "failed", "message": str(e)}


@app.post("/process", response_model=ProcessResponse)
async def process_tenders(request: ProcessRequest, background_tasks: BackgroundTasks):
    """
    Process single or multiple tenders.

    Example:
    ```json
    {
        "bid_numbers": ["GEM/2025/B/6970957"],
        "max_workers": 10
    }
    ```
    """
    bid_numbers = request.bid_numbers
    max_workers = request.max_workers

    if not bid_numbers:
        raise HTTPException(status_code=400, detail="No bid numbers provided")

    results = []
    success_count = 0
    failed_count = 0

    # Process in parallel
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_bid = {
            executor.submit(process_tender_wrapper, bid_no): bid_no
            for bid_no in bid_numbers
        }

        for future in as_completed(future_to_bid):
            result = future.result()
            results.append(result)

            if result["status"] == "completed":
                success_count += 1
            else:
                failed_count += 1

    return ProcessResponse(
        status="done",
        total=len(bid_numbers),
        processed=success_count,
        failed=failed_count,
        results=results,
    )


@app.get("/status/{bid_no}", response_model=StatusResponse)
async def get_tender_status(bid_no: str):
    """
    Get processing status of a tender.

    Example: GET /status/GEM/2025/B/6970957
    """
    # Check if currently processing
    if bid_no in processing_tracker:
        tracker_status = processing_tracker[bid_no]
        return StatusResponse(
            bid_no=bid_no, status=tracker_status["status"], tender_title=None
        )

    # Check database for completed/failed tenders
    conn = db_connect()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT 
                bid_no,
                tender_title,
                status,
                JSON_EXTRACT(relevancy_check, '$.relevancy') as relevancy,
                suggested_products,
                processing_date
            FROM tender_processing_results
            WHERE bid_no = %s
        """,
            (bid_no,),
        )

        result = cursor.fetchone()

        if result:
            return StatusResponse(
                bid_no=result["bid_no"],
                status=result["status"],
                tender_title=result["tender_title"],
                relevancy=result["relevancy"],
                suggested_products=result["suggested_products"],
                processing_date=(
                    str(result["processing_date"])
                    if result["processing_date"]
                    else None
                ),
            )
        else:
            return StatusResponse(bid_no=bid_no, status="not_found", tender_title=None)

    finally:
        cursor.close()
        conn.close()


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "Tender Processing API"}


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "service": "Tender Processing API",
        "version": "1.0.0",
        "endpoints": {
            "POST /process": "Process single or multiple tenders",
            "GET /status/{bid_no}": "Get tender processing status",
            "GET /health": "Health check",
        },
        "example": {
            "process_single": {
                "url": "POST /process",
                "body": {"bid_numbers": ["GEM/2025/B/6970957"]},
            },
            "process_multiple": {
                "url": "POST /process",
                "body": {
                    "bid_numbers": [
                        "GEM/2025/B/6970957",
                        "GEM/2025/B/6970958",
                        "GEM/2025/B/6970959",
                    ],
                    "max_workers": 10,
                },
            },
        },
    }


if __name__ == "__main__":
    import uvicorn

    print("\n" + "=" * 60)
    print("🚀 TENDER PROCESSING API")
    print("=" * 60)
    print("Starting FastAPI server...")
    print("API URL: http://localhost:8000")
    print("Docs: http://localhost:8000/docs")
    print("=" * 60 + "\n")

    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
