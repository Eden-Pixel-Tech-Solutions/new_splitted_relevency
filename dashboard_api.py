"""
Simple Flask API server for tender processing dashboard.

Provides real-time statistics for the HTML dashboard.
"""

from flask import Flask, jsonify
from flask_cors import CORS
import mysql.connector
import os
from datetime import datetime

app = Flask(__name__)
CORS(app)  # Enable CORS for local development


def get_db_connection():
    """Get database connection."""
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "tender_automation_with_ai"),
    )


@app.route("/api/stats")
def get_stats():
    """Get processing statistics."""
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        # Total tenders in gem_tenders
        cursor.execute("SELECT COUNT(*) as count FROM gem_tenders")
        total = cursor.fetchone()["count"]

        # Processed tenders
        cursor.execute(
            """
            SELECT COUNT(*) as count 
            FROM tender_processing_results 
            WHERE status IN ('completed', 'not_relevant')
        """
        )
        processed = cursor.fetchone()["count"]

        # Failed tenders
        cursor.execute(
            """
            SELECT COUNT(*) as count 
            FROM tender_processing_results 
            WHERE status = 'failed'
        """
        )
        failed = cursor.fetchone()["count"]

        # Pending tenders
        pending = total - processed - failed

        # Average processing time (estimate: 30 seconds per tender)
        avg_time_per_tender = 30  # seconds

        # Recent logs (last 50 processed tenders)
        cursor.execute(
            """
            SELECT 
                bid_no,
                status,
                processing_date,
                JSON_EXTRACT(relevancy_check, '$.relevancy') as relevancy
            FROM tender_processing_results
            ORDER BY processing_date DESC
            LIMIT 50
        """
        )

        recent_results = cursor.fetchall()
        recent_logs = []

        for result in recent_results:
            timestamp = result["processing_date"].strftime("%H:%M:%S")
            bid_no = result["bid_no"]
            status = result["status"]

            if status == "completed":
                log_type = "success"
                message = f"✅ {bid_no} - Processed successfully"
            elif status == "not_relevant":
                log_type = "warning"
                message = f"⏭️  {bid_no} - Not relevant to Meril"
            elif status == "failed":
                log_type = "error"
                message = f"❌ {bid_no} - Processing failed"
            else:
                log_type = "info"
                message = f"ℹ️  {bid_no} - {status}"

            recent_logs.append(
                {"timestamp": timestamp, "message": message, "type": log_type}
            )

        return jsonify(
            {
                "total": total,
                "processed": processed,
                "pending": pending,
                "failed": failed,
                "avg_time_per_tender": avg_time_per_tender,
                "recent_logs": recent_logs,
            }
        )

    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("🌐 Starting Dashboard API Server")
    print("=" * 60)
    print("\nDashboard URL: http://localhost:5000")
    print("API Endpoint: http://localhost:5000/api/stats")
    print("\nPress Ctrl+C to stop\n")

    app.run(host="0.0.0.0", port=5000, debug=True)
