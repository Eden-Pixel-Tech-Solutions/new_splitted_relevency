#!/usr/bin/env python3
"""
Retry Failed Tenders

This script:
1. Fetches tenders with status = 'failed' from tender_processing_results
2. Re-processes them using the full Stage 2 pipeline
3. Updates status to 'completed' if successful
"""

import os
import sys
import mysql.connector
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# Add helpers to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "helpers"))

# Import from stage2_full_processing
from stage2_full_processing import process_relevant_tender, db_connect


def fetch_failed_tenders(batch_size: int = 100):
    """
    Fetch tenders with status = 'failed' that need to be retried.

    Returns:
        List of dicts with bid_no, tender_title, detail_url
    """
    conn = db_connect()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT 
                tpr.bid_no,
                tpr.tender_title,
                gt.detail_url
            FROM tender_processing_results tpr
            JOIN gem_tenders gt ON tpr.bid_no = gt.bid_number
            WHERE tpr.status = 'failed'
            LIMIT %s
        """,
            (batch_size,),
        )

        return cursor.fetchall()

    finally:
        cursor.close()
        conn.close()


def retry_failed_tenders(batch_size: int = 100, max_workers: int = 10):
    """
    Retry processing of failed tenders with parallel workers.

    Args:
        batch_size: Number of tenders to fetch
        max_workers: Number of parallel workers
    """
    print("\n" + "=" * 60)
    print("🔄 RETRY FAILED TENDERS")
    print("=" * 60)
    print(f"⚙️  Using {max_workers} parallel workers")
    print("=" * 60)

    # Fetch failed tenders
    tenders = fetch_failed_tenders(batch_size)

    if not tenders:
        print("\n✅ No failed tenders to retry!")
        return

    print(f"\n📋 Found {len(tenders)} failed tender(s) to retry")
    print(f"🚀 Starting parallel retry processing...\n")

    # Counters
    completed_count = 0
    failed_count = 0

    # Thread-safe printing
    progress_lock = threading.Lock()

    def process_with_lock(tender, idx, total):
        """Thread-safe wrapper."""
        result = process_relevant_tender(
            tender["bid_no"], tender["tender_title"], tender["detail_url"]
        )

        with progress_lock:
            print(f"\n[{idx}/{total}] Retry: {result['bid_no']} → {result['status']}")

        return result

    # Process in parallel
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_tender = {
            executor.submit(process_with_lock, tender, idx, len(tenders)): tender
            for idx, tender in enumerate(tenders, 1)
        }

        for future in as_completed(future_to_tender):
            result = future.result()

            if result["status"] == "completed":
                completed_count += 1
            else:
                failed_count += 1

    # Summary
    print("\n" + "=" * 60)
    print("📊 RETRY PROCESSING SUMMARY")
    print("=" * 60)
    print(f"Total Retried: {len(tenders)}")
    print(f"✅ Now Completed: {completed_count}")
    print(f"❌ Still Failed: {failed_count}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Retry Failed Tenders")
    parser.add_argument(
        "--batch-size", type=int, default=100, help="Number of failed tenders to retry"
    )
    parser.add_argument(
        "--workers", type=int, default=10, help="Number of parallel workers"
    )

    args = parser.parse_args()

    retry_failed_tenders(batch_size=args.batch_size, max_workers=args.workers)
