#!/usr/bin/env python3
"""
gpt_compliance_checker.py

Uses GPT-4.1-nano to determine TECHNICAL compliance between
tender requirements and product specifications.

STRICT RULE:
• LLM is used ONLY for technical intent evaluation
• Commercial / contractual specs are ignored entirely
"""

import re
from openai import OpenAI

# ---------------------------------------------------------
# OPENAI CONFIG
# ---------------------------------------------------------

client = OpenAI(api_key="YOUR_OPENAI_API_KEY")
MODEL_NAME = "gpt-4.1-nano"

# ---------------------------------------------------------
# PRE-FILTER: NON-TECHNICAL SPEC GUARD
# ---------------------------------------------------------

NON_TECH_KEYWORDS = {
    "warranty", "cmc", "amc", "price", "pricing",
    "payment", "emd", "bank guarantee",
    "packing", "marking", "delivery",
    "agreement", "contract", "bid", "commercial"
}

def is_non_technical_spec(spec_name: str) -> bool:
    return any(k in spec_name.lower() for k in NON_TECH_KEYWORDS)

# ---------------------------------------------------------
# MAIN COMPLIANCE FUNCTION
# ---------------------------------------------------------

def check_compliance_with_llm(
    spec_name: str,
    tender_requirement: str,
    product_offered: str
) -> str:
    """
    Returns:
        Complied
        Deviation
        Not Specified
        Not Applicable
    """

    # --- Guard 1: Non-technical ---
    if is_non_technical_spec(spec_name):
        return "Not Applicable"

    # --- Guard 2: Missing product info ---
    if not product_offered or product_offered.strip().lower() in {
        "not specified", "na", "n/a", "-"
    }:
        return "Not Specified"

    # --- Guard 3: Numeric hard check ---
    if is_numeric_requirement(tender_requirement):
        return evaluate_numeric_requirement(
            tender_requirement, product_offered
        )

    # -------------------------------------------------
    # GPT PROMPT
    # -------------------------------------------------

    prompt = f"""
You are a SENIOR MEDICAL TENDER TECHNICAL EVALUATION EXPERT.

SPECIFICATION NAME:
{spec_name}

TENDER REQUIREMENT:
{tender_requirement}

PRODUCT OFFERED:
{product_offered}

EVALUATION RULES (MANDATORY):

1. Evaluate ONLY PRODUCT-LEVEL TECHNICAL FEATURES.
   IGNORE COMPLETELY:
   - Warranty / AMC / CMC
   - Pricing / payment terms
   - EMD, BG, contracts, logistics

2. INTENT-BASED EVALUATION:
   If the PRODUCT achieves the SAME or BETTER
   technical outcome → Complied.

3. TECHNICAL EQUIVALENCE:
   Different implementation is acceptable ONLY if
   functional result is identical.

4. POSITIVE BIAS:
   Return Complied if requirement is met, exceeded,
   or clearly implied by specs.

5. STRICT DEVIATION:
   Return Deviation ONLY if mandatory function is
   missing or contradicted.

FINAL OUTPUT:
Respond with ONE WORD ONLY:
Complied
Deviation
"""

    try:
        response = client.responses.create(
            model=MODEL_NAME,
            input=prompt,
            max_output_tokens=5,
            temperature=0.05
        )

        text = response.output_text.strip().upper()

        if "COMPLIED" in text:
            return "Complied"
        if "DEVIATION" in text:
            return "Deviation"

        return fallback_compliance_check(
            tender_requirement, product_offered
        )

    except Exception:
        return fallback_compliance_check(
            tender_requirement, product_offered
        )

# ---------------------------------------------------------
# NUMERIC HANDLING
# ---------------------------------------------------------

def is_numeric_requirement(text: str) -> bool:
    return bool(re.search(r"\d", text))

def extract_numbers(text: str):
    return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]

def evaluate_numeric_requirement(
    tender_requirement: str,
    product_offered: str
) -> str:
    try:
        tender_nums = extract_numbers(tender_requirement)
        product_nums = extract_numbers(product_offered)

        if not tender_nums or not product_nums:
            return "Not Specified"

        if max(product_nums) >= min(tender_nums):
            return "Complied"

        return "Deviation"

    except Exception:
        return "Not Specified"

# ---------------------------------------------------------
# FALLBACK LOGIC (CONSERVATIVE)
# ---------------------------------------------------------

def fallback_compliance_check(
    tender_requirement: str,
    product_offered: str
) -> str:
    tender = tender_requirement.lower()
    product = product_offered.lower()

    contradiction_pairs = [
        ("laser", "thermal"),
        ("closed", "open"),
        ("automatic", "manual")
    ]

    for a, b in contradiction_pairs:
        if a in tender and b in product:
            return "Deviation"

    tender_words = set(re.findall(r"\w+", tender))
    product_words = set(re.findall(r"\w+", product))

    if len(tender_words & product_words) >= 2:
        return "Complied"

    return "Deviation"

# ---------------------------------------------------------
# SELF TEST
# ---------------------------------------------------------

if __name__ == "__main__":
    print("🔍 GPT-4.1-nano Compliance Test\n")

    tests = [
        ("Analysis principle", "Laser based scatter analysis",
         "Semiconductor laser flow cytometry", "Complied"),

        ("Type of printer", "Laser Printer",
         "In-built Thermal Printer", "Deviation"),

        ("Warranty in years", "5 years", "2 years", "Not Applicable"),

        ("System shall be provided with desktop PC", "Yes",
         "USB PC connectivity supported", "Complied"),
    ]

    for s, t, p, exp in tests:
        res = check_compliance_with_llm(s, t, p)
        print(f"{s} → {res} (expected: {exp})")
