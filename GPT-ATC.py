#!/usr/bin/env python3
"""
ATC Technical Specification Extractor
--------------------------------------
• Uploads local tender PDF
• Detects ATC (Acceptance Test Criteria)
• Extracts ONLY technical specs mentioned inside ATC
• Returns STRICT JSON
"""

from openai import OpenAI
import json
import os
import sys

# -------------------------------
# CONFIG
# -------------------------------

MODEL_NAME = "gpt-4.1-nano"
TENDER_PDF_PATH = r"atc.pdf"  # 👈 CHANGE THIS

# -------------------------------
# INIT CLIENT
# -------------------------------

client = OpenAI()

# -------------------------------
# FILE VALIDATION
# -------------------------------

if not os.path.exists(TENDER_PDF_PATH):
    print(f"❌ File not found: {TENDER_PDF_PATH}")
    sys.exit(1)

# -------------------------------
# STEP 1: UPLOAD FILE
# -------------------------------

print("⬆️ Uploading tender document...")

uploaded_file = client.files.create(
    file=open(TENDER_PDF_PATH, "rb"),
    purpose="assistants"
)

file_id = uploaded_file.id
print(f"✅ File uploaded | File ID: {file_id}")

# -------------------------------
# STEP 2: ANALYZE ATC
# -------------------------------

print("🧠 Detecting ATC and extracting technical specifications...")

response = client.responses.create(
    model=MODEL_NAME,
    input=[
        {
            "role": "system",
            "content": [
                {
                    "type": "input_text",
                    "text": (
                        "You are a tender document analysis engine.\n\n"
                        "Your task is STRICTLY LIMITED to Acceptance Test Criteria (ATC).\n\n"
                        "RULES:\n"
                        "- Analyze ONLY the provided document\n"
                        "- Identify whether ATC exists\n"
                        "- Extract ONLY technical specifications mentioned inside ATC\n"
                        "- Do NOT extract general tender specifications\n"
                        "- Do NOT infer or assume specifications\n"
                        "- If ATC is not present, return empty specs\n"
                        "- Return ONLY valid JSON\n"
                        "- No explanations, no markdown, no extra text\n"
                    )
                }
            ]
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "input_text",
                    "text": (
                        "Analyze the uploaded tender document and return the result "
                        "in the EXACT JSON format below:\n\n"
                        "{\n"
                        "  \"atc_present\": true | false,\n"
                        "  \"atc_location\": \"inside_main_pdf\" | \"separate_file\" | \"not_found\",\n"
                        "  \"technical_specifications_from_atc\": {\n"
                        "    \"<specification_name>\": \"<value>\"\n"
                        "  }\n"
                        "}\n\n"
                        "DEFINITION:\n"
                        "- ATC includes sections titled like:\n"
                        "  \"Acceptance Test Criteria\", \"Acceptance Test\", \"ATC\",\n"
                        "  \"Post Installation Acceptance\", \"Performance Acceptance Test\"\n\n"
                        "INSTRUCTIONS:\n"
                        "- Extract specifications ONLY if they are explicitly mentioned "
                        "inside ATC sections\n"
                        "- If ATC refers to another document, mark location as \"separate_file\"\n"
                        "- If ATC is not found at all, set atc_present=false\n"
                        "- Return JSON ONLY"
                    )
                },
                {
                    "type": "input_file",
                    "file_id": file_id
                }
            ]
        }
    ]
)

# -------------------------------
# STEP 3: PARSE & PRINT OUTPUT
# -------------------------------

raw_output = response.output_text.strip()

print("\n📄 RAW MODEL OUTPUT:")
print(raw_output)

print("\n✅ PARSED JSON OUTPUT:")
try:
    parsed_json = json.loads(raw_output)
    print(json.dumps(parsed_json, indent=2))
except json.JSONDecodeError:
    print("❌ ERROR: Model did not return valid JSON")
