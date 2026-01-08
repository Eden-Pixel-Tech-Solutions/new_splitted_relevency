"""
GPT-based tender relevancy checker for Meril Diagnostics.

Checks if a tender is relevant to Meril's product portfolio before processing.
"""

import json
from openai import OpenAI
import os

# Initialize OpenAI client (API key should be set in environment)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


def check_tender_relevancy(item_category: str, use_gpt4: bool = False) -> dict:
    """
    Check if tender is relevant to Meril's product portfolio using GPT.

    Args:
        item_category: Tender item category/title from database
        use_gpt4: If True, use GPT-4 (more accurate but slower/expensive)
                  If False, use GPT-4o-mini (faster and cheaper)

    Returns:
        {
            "relevancy": "yes" | "no" | "doubt",
            "reason": "brief explanation"
        }
    """
    if not item_category or not item_category.strip():
        return {"relevancy": "doubt", "reason": "Empty or invalid item category"}

    # Build GPT prompt
    prompt = f"""
You are a medical diagnostics tender relevancy expert for Meril Diagnostics.

Meril Diagnostics product portfolio includes the following categories:

**Analyzers & Instruments**:
- Hematology Analyzers (3-part, 5-part, CBC)
- Biochemistry / Clinical Chemistry Analyzers
- Immunology / Immunoassay Analyzers
- Electrolyte Analyzers
- Coagulation Analyzers
- Nephelometry Systems

**Endoscopy & Surgical Products**:
- Endoscopes, Laparoscopes, Arthroscopes
- Surgical Instruments (forceps, trocars, cannulas)
- Surgical Sutures and Needles
- Surgical Staplers and Skin Staplers
- Surgical Clips (hemostatic, ligating)
- Wound Closure Devices
- Biopsy Needles and Forceps

**Diagnostic Kits & Assays**:
- Rapid Diagnostic Test Kits (HIV, HCV, HBsAg, Dengue, Malaria, Typhoid, etc.)
- ELISA Kits
- Immunoassay Kits
- Meriscreen Rapid Cards

**Reagents & Consumables**:
- Biochemistry Reagents (FSR, FDR: glucose, cholesterol, creatinine, etc.)
- Hematology Reagents (diluent, lyse, rinse, cleaning solutions)
- Immunology & Nephelometry Reagents
- Coagulation Reagents
- Blood Grouping Reagents
- Controls & Calibrators
- Analyzer-specific System Packs

**Laboratory Accessories**:
- Pipettes (fixed volume, variable volume)

**Dental / Endodontic Products**:
- Endodontic consumables and instruments (files, accessories, related items)

---

**Tender Item Category**:
"{item_category}"

---

**Task**:
Determine whether the tender item is relevant to Meril Diagnostics' product portfolio.

Return a strict decision based ONLY on the category relevance.

---

**Return ONLY valid JSON** (no markdown, no explanation outside JSON):

{{
  "relevancy": "yes" | "no" | "doubt",
  "reason": "brief reason (max 100 chars)"
}}

---

**Decision Rules**:

- Return **"yes"** ONLY if the tender item clearly and directly matches one or more Meril product categories  
  (e.g., "Hematology Analyzer", "ELISA Kit", "Skin Stapler", "Surgical Suture", "Biochemistry Reagent", "Pipette").

- Return **"no"** if the item is completely unrelated to medical diagnostics or laboratory use  
  (e.g., "Office Furniture", "Construction Material", "IT Hardware", "Vehicles", "Civil Works").

- Return **"doubt"** if the item is medical or laboratory-related but too generic or unclear  
  (e.g., "Laboratory Equipment", "Medical Consumables", "Hospital Supplies").

---

Be strict and conservative.
Only return "yes" when relevance is unambiguous.
"""

    try:
        # Choose model based on use_gpt4 flag
        model = "gpt-4" if use_gpt4 else "gpt-4o-mini"

        # Call GPT
        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You are a medical device tender relevancy expert. Return only valid JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,  # Low temperature for consistent results
            max_tokens=150,
        )

        # Extract response
        result_text = response.choices[0].message.content.strip()

        # Remove markdown code blocks if present
        if result_text.startswith("```"):
            result_text = result_text.split("```")[1]
            if result_text.startswith("json"):
                result_text = result_text[4:]
            result_text = result_text.strip()

        # Parse JSON
        result = json.loads(result_text)

        # Validate response
        if "relevancy" not in result or result["relevancy"] not in [
            "yes",
            "no",
            "doubt",
        ]:
            return {"relevancy": "doubt", "reason": "Invalid GPT response format"}

        return result

    except json.JSONDecodeError as e:
        print(f"   ⚠️  Failed to parse GPT response: {e}")
        return {"relevancy": "doubt", "reason": "Failed to parse GPT response"}
    except Exception as e:
        print(f"   ⚠️  GPT relevancy check failed: {e}")
        return {"relevancy": "doubt", "reason": f"Error: {str(e)[:50]}"}


# Test function
if __name__ == "__main__":
    # Test cases
    test_cases = [
        "Hematology Analyzer Reagents",
        "Surgical Sutures - Polyglactin 910",
        "HIV Rapid Test Kit",
        "Office Furniture and Chairs",
        "Laboratory Consumables",
        "Biochemistry Reagents for Clinical Chemistry",
    ]

    print("Testing GPT Relevancy Checker\n" + "=" * 50)

    for item in test_cases:
        print(f"\n📋 Item: {item}")
        result = check_tender_relevancy(item)
        print(f"   Result: {result['relevancy'].upper()}")
        print(f"   Reason: {result['reason']}")
