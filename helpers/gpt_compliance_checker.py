#!/usr/bin/env python3
"""
gpt_compliance_checker.py

Uses GPT-4o-mini to generate complete deviation table by comparing
tender technical specifications against full product JSON.

NEW APPROACH:
• Single GPT call with complete context (tender specs + full product JSON)
• Generates entire deviation table in one shot
• More context-aware compliance checking
"""

import json
from typing import Dict, List
from openai import OpenAI

# ---------------------------------------------------------
# OPENAI CONFIG
# ---------------------------------------------------------

gpt_client = OpenAI()  # Uses OPENAI_API_KEY from environment
MODEL_NAME = "gpt-4o-mini"


# ---------------------------------------------------------
# MAIN COMPLIANCE FUNCTION
# ---------------------------------------------------------


def generate_deviation_table_with_gpt(
    tender_specs: Dict, product: Dict, department: str = "analyser"  # NEW parameter
) -> Dict:
    """
    Generate complete deviation table using GPT-4o-mini.

    Args:
        tender_specs: Technical specifications from tender (dict of spec_name: value)
        product: Complete product JSON from analyser.json

    Returns:
        {
            "relevancy_score": int (0-100),
            "suggested_product": {...},
            "deviations": [
                {
                    "specification": str,
                    "tender_requirement": str,
                    "product_offered": str,
                    "status": "Complied" | "Deviation" | "Not Specified",
                    "reason": str
                },
                ...
            ]
        }
    """

    # Build department-specific prompt
    if department == "endo":
        # For endo products, parse the tender item description and compare against normalized_attributes
        prompt = f"""You are a SENIOR MEDICAL TENDER TECHNICAL EVALUATION EXPERT specializing in surgical products.

Your task is to PARSE the tender item description and compare it against the product's normalized attributes.

# TENDER ITEM DESCRIPTION:
{json.dumps(tender_specs, indent=2)}

# PRODUCT SPECIFICATIONS:
Product Name: {product.get('product_name', 'N/A')}
Item Code: {product.get('item_code', 'N/A')}
Brand: {product.get('brand', 'N/A')}
Category: {product.get('category', 'N/A')}

Normalized Attributes:
{json.dumps(product.get('normalized_attributes', {}), indent=2)}

# TASK:
1. Parse the tender item description to extract key specifications:
   - Material (e.g., Polyglactin 910, Polyglycolic Acid, Chromic Catgut)
   - Size (e.g., 2-0, 3-0, 1, 0)
   - Length in cm (e.g., 70-90 cm, 76 cm)
   - Needle shape (e.g., 1/2 Circle, 3/8 Circle)
   - Needle type (e.g., Reverse Cutting, Round Body, Taper Cut)
   - Needle length in mm (e.g., 20-25 mm, 45 mm)

2. Compare each extracted specification against the product's normalized_attributes

3. Generate a deviation table with spec-by-spec comparison

# EVALUATION RULES:
- **Material Match**: Check if suture_material matches (Polyglactin 910 = Polyglactin 910 FAST)
- **Size Match**: Exact match required (2-0 must match 2-0)
- **Length**: Product can be longer than required (140cm ≥ 70-90cm is acceptable with note)
- **Needle Shape**: Exact match required (1/2 Circle must match 1/2 Circle)
- **Needle Type**: Exact match required (Reverse Cutting must match Reverse Cutting)
- **Needle Length**: Product can be larger (36mm ≥ 20-25mm is acceptable with note)

# OUTPUT FORMAT (STRICT JSON):

Return ONLY a valid JSON array:

[
  {{
    "specification": "Material",
    "tender_requirement": "Synthetic Absorbable Polyglactin 910",
    "product_offered": "Polyglactin 910 FAST",
    "status": "Complied",
    "reason": "Product material matches tender requirement"
  }},
  {{
    "specification": "Size",
    "tender_requirement": "2-0",
    "product_offered": "2-0",
    "status": "Complied",
    "reason": "Exact size match"
  }},
  {{
    "specification": "Length",
    "tender_requirement": "70-90 cm",
    "product_offered": "140 cm",
    "status": "Complied",
    "reason": "Product length (140cm) exceeds minimum requirement (70-90cm)"
  }},
  {{
    "specification": "Needle Shape",
    "tender_requirement": "1/2 Circle",
    "product_offered": "1/2 Circle",
    "status": "Complied",
    "reason": "Exact needle shape match"
  }},
  {{
    "specification": "Needle Type",
    "tender_requirement": "Reverse Cutting",
    "product_offered": "Reverse Cutting",
    "status": "Complied",
    "reason": "Exact needle type match"
  }},
  {{
    "specification": "Needle Length",
    "tender_requirement": "20-25 mm",
    "product_offered": "36 mm",
    "status": "Complied",
    "reason": "Product needle length (36mm) exceeds minimum requirement (20-25mm)"
  }}
]

CRITICAL:
- Return ONLY the JSON array
- Include ALL specifications found in tender description
- Use "Complied", "Deviation", or "Not Specified" as status
- Be specific in the reason field
"""
    elif department == "rapid_elisa":
        # For rapid_elisa products, compare test specifications
        prompt = f"""You are a SENIOR MEDICAL TENDER TECHNICAL EVALUATION EXPERT specializing in diagnostic tests.

Your task is to compare tender requirements against rapid/ELISA test product specifications.

# TENDER TECHNICAL SPECIFICATIONS:
{json.dumps(tender_specs, indent=2)}

# PRODUCT SPECIFICATIONS:
{json.dumps(product, indent=2)}

# TASK:
1. Extract key specifications from tender:
   - Test Type (e.g., HIV ELISA, HCV Rapid, Dengue NS1)
   - Generation (e.g., 3rd Gen, 4th Gen)
   - Pack Size (e.g., 96 wells, 50 tests, 10 tests)
   - Technology (e.g., Flow Through, ELISA, Immunochromatographic)
   - Sensitivity/Specificity (e.g., >99%, >98%)
   - Specimen Type (e.g., Serum, Plasma, Whole Blood)
   - Result Time (e.g., 3 minutes, 15 minutes)

2. Compare against product specifications

3. Generate deviation table with spec-by-spec comparison

# EVALUATION RULES:
- **Test Type**: Must match (HIV ELISA = HIV ELISA, HCV Rapid = HCV Rapid)
- **Generation**: Higher generation is acceptable (4th Gen ≥ 3rd Gen)
- **Pack Size**: Exact match or larger pack acceptable
- **Sensitivity/Specificity**: Product must meet or exceed requirement
- **Technology**: Must match or be equivalent
- **Specimen Type**: Must match or be compatible
- **Result Time**: Faster is acceptable

# OUTPUT FORMAT (STRICT JSON):

Return ONLY a valid JSON array:

[
  {
    "specification": "Test Type",
    "tender_requirement": "HIV ELISA 4th Generation",
    "product_offered": "HIV ELISA 4th Gen",
    "status": "Complied",
    "reason": "Exact test type and generation match"
  },
  {
    "specification": "Pack Size",
    "tender_requirement": "96 Wells",
    "product_offered": "96 Wells",
    "status": "Complied",
    "reason": "Exact pack size match"
  },
  {
    "specification": "Sensitivity",
    "tender_requirement": ">99%",
    "product_offered": ">99%",
    "status": "Complied",
    "reason": "Product meets sensitivity requirement"
  }
]

CRITICAL:
- Return ONLY the JSON array
- Include ALL specifications found in tender
- Use "Complied", "Deviation", or "Not Specified" as status
- Be specific in the reason field
"""
    elif department == "reagents":
        # For reagents products, compare reagent specifications
        # Use string concatenation to avoid f-string format errors with JSON
        prompt = (
            """You are a SENIOR MEDICAL TENDER TECHNICAL EVALUATION EXPERT specializing in biochemistry reagents.

Your task is to compare tender requirements against reagent product specifications.

# TENDER TECHNICAL SPECIFICATIONS:
"""
            + json.dumps(tender_specs, indent=2)
            + """

# PRODUCT SPECIFICATIONS:
"""
            + json.dumps(product, indent=2)
            + """

# TASK:
1. Extract key specifications from tender:
   - Test Parameter (e.g., ALBUMIN, GLUCOSE, CHOLESTEROL, BILIRUBIN)
   - Pack Size (e.g., 4 x 50, 2 x 25, 5 x 100)
   - Reagent Type (e.g., Fluid Stable, Freeze Dried, ELISA, Coagulation)
   - Method/Technology (if specified)

2. Compare against product specifications

3. Generate deviation table with spec-by-spec comparison

# EVALUATION RULES:
- **Test Parameter**: Must match (ALBUMIN = ALBUMIN, GLUCOSE = GLUCOSE)
- **Pack Size**: Exact match or larger pack acceptable
- **Reagent Type**: Must match category (FSR, FDR, FloQuant, etc.)
- **Method**: Must match if specified in tender

# OUTPUT FORMAT (STRICT JSON):

Return ONLY a valid JSON array:

[
  {
    "specification": "Test Parameter",
    "tender_requirement": "ALBUMIN",
    "product_offered": "ALBUMIN",
    "status": "Complied",
    "reason": "Exact test parameter match"
  },
  {
    "specification": "Pack Size",
    "tender_requirement": "4 x 50",
    "product_offered": "4 x 50",
    "status": "Complied",
    "reason": "Exact pack size match"
  },
  {
    "specification": "Reagent Type",
    "tender_requirement": "Fluid Stable",
    "product_offered": "FluidStableReagents",
    "status": "Complied",
    "reason": "Product is fluid stable reagent"
  }
]

CRITICAL:
- Return ONLY the JSON array
- Include ALL specifications found in tender
- Use "Complied", "Deviation", or "Not Specified" as status
- Be specific in the reason field
"""
        )
    elif department == "systempacks":
        # For systempacks products, compare reagent specifications
        # Use string concatenation to avoid f-string format errors with JSON
        prompt = (
            """You are a SENIOR MEDICAL TENDER TECHNICAL EVALUATION EXPERT specializing in biochemistry reagents.

Your task is to compare tender requirements against system pack/reagent product specifications.

# TENDER TECHNICAL SPECIFICATIONS:
"""
            + json.dumps(tender_specs, indent=2)
            + """

# PRODUCT SPECIFICATIONS:
"""
            + json.dumps(product, indent=2)
            + """

# TASK:
1. Extract key specifications from tender:
   - Test Parameter (e.g., GLUCOSE, CHOLESTEROL, CREATININE, BILIRUBIN)
   - Pack Size (e.g., 4 x 20, 6 x 15, 10 x 20)
   - Analyzer Compatibility (e.g., AQ 100, AQ 200, AQ 400)
   - Method/Technology (if specified)

2. Compare against product specifications

3. Generate deviation table with spec-by-spec comparison

# EVALUATION RULES:
- **Test Parameter**: Must match (GLUCOSE = GLUCOSE, CREATININE = CREATININE)
- **Pack Size**: Exact match or larger pack acceptable
- **Analyzer Compatibility**: Product must be compatible with required analyzer
- **Method**: Must match if specified in tender

# OUTPUT FORMAT (STRICT JSON):

Return ONLY a valid JSON array:

[
  {
    "specification": "Test Parameter",
    "tender_requirement": "GLUCOSE",
    "product_offered": "GLUCOSE",
    "status": "Complied",
    "reason": "Exact test parameter match"
  },
  {
    "specification": "Pack Size",
    "tender_requirement": "10 x 20",
    "product_offered": "10 x 20",
    "status": "Complied",
    "reason": "Exact pack size match"
  },
  {
    "specification": "Analyzer Compatibility",
    "tender_requirement": "AQ 100/200",
    "product_offered": "AQ 100 / 200SystemPacks",
    "status": "Complied",
    "reason": "Product compatible with required analyzer"
  }
]

CRITICAL:
- Return ONLY the JSON array
- Include ALL specifications found in tender
- Use "Complied", "Deviation", or "Not Specified" as status
- Be specific in the reason field
"""
        )
    else:
        # Analyser products - use existing prompt
        prompt = f"""You are a SENIOR MEDICAL TENDER TECHNICAL EVALUATION EXPERT.

Your task is to generate a COMPLETE DEVIATION TABLE comparing tender requirements against product specifications.

# TENDER TECHNICAL SPECIFICATIONS:
{json.dumps(tender_specs, indent=2)}

# PRODUCT COMPLETE SPECIFICATIONS:
{json.dumps(product, indent=2)}

# EVALUATION RULES (MANDATORY):

1. **IGNORE NON-TECHNICAL SPECS**:
   - Warranty, AMC, CMC, pricing, payment terms
   - EMD, bank guarantee, contracts, logistics
   - Packing, marking, delivery terms

2. **INTENT-BASED EVALUATION**:
   - If product achieves SAME or BETTER technical outcome → Complied
   - Accept technical equivalence (e.g., "Semiconductor laser" = "Laser based")

3. **STATUS DEFINITIONS**:
   - **Complied**: Product meets or exceeds requirement
   - **Deviation**: Product does not meet requirement
   - **Not Specified**: Product specification not available in database

4. **REASON FIELD**:
   - Provide clear, concise explanation for each status
   - Examples:
     * "Exact match with tender requirement"
     * "Product offers semiconductor laser which is equivalent to laser-based analysis"
     * "Product offers 2 years but tender requires 5 years"
     * "Product specification not available in database"

5. **POSITIVE BIAS**:
   - Default to "Complied" if requirement is clearly met or exceeded
   - Only mark "Deviation" for genuine technical gaps or contradictions

6. **SEARCH PRODUCT THOROUGHLY**:
   - Check ALL product fields: technical_specifications, advanced_principle_features, 
     performance_and_usability, positioning_summary, etc.
   - Don't mark "Not Specified" if info exists elsewhere in product JSON

# OUTPUT FORMAT (STRICT JSON):

Return ONLY a valid JSON array with this exact structure:

[
  {{
    "specification": "User Interface",
    "tender_requirement": "LCD display with Touch Key board",
    "product_offered": "10.4 inch high-resolution touch screen",
    "status": "Complied",
    "reason": "Product offers touch screen which meets LCD touch keyboard requirement"
  }},
  {{
    "specification": "Warranty Period",
    "tender_requirement": "5 year Or higher",
    "product_offered": "2 Years",
    "status": "Not Applicable",
    "reason": "Warranty is a commercial specification, not technical"
  }},
  ...
]

CRITICAL:
- Return ONLY the JSON array, no explanations
- Include ALL tender specifications in the output
- Ensure valid JSON syntax
"""

    try:
        response = gpt_client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {
                    "role": "system",
                    "content": "You are a medical tender technical evaluation expert. Return only valid JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=4000,
        )

        result_text = response.choices[0].message.content.strip()

        # Remove markdown code blocks if present
        if result_text.startswith("```"):
            result_text = result_text.split("```")[1]
            if result_text.startswith("json"):
                result_text = result_text[4:]
            result_text = result_text.strip()

        # Parse JSON
        deviations = json.loads(result_text)

        # Calculate relevancy score
        total_specs = len(deviations)
        complied_count = sum(1 for d in deviations if d.get("status") == "Complied")

        relevancy_score = (
            int((complied_count / total_specs) * 100) if total_specs > 0 else 0
        )

        # 🔥 SMART FALLBACK: If 0% match, try all products of same type
        if relevancy_score == 0:
            print(
                f"   ⚠️  0% relevancy detected - trying alternative products of same type..."
            )
            alternative_result = try_alternative_products_with_gpt(
                tender_specs,
                product.get("type"),  # e.g., "Fully Automated Biochemistry Analyzer"
                product.get("product_code"),  # Exclude current product
            )
            if alternative_result:
                return alternative_result

        # Build result with department-aware fields
        if department == "endo":
            result = {
                "relevancy_score": relevancy_score,
                "suggested_product": {
                    "item_category": product.get("category", "N/A"),
                    "product_code": product.get("item_code", "N/A"),
                    "product_name": product.get("product_name", "N/A"),
                    "segment": product.get("brand", "N/A"),
                    "match_score": relevancy_score,
                },
                "deviations": deviations,
            }
        else:
            result = {
                "relevancy_score": relevancy_score,
                "suggested_product": {
                    "item_category": product.get("type", "N/A"),
                    "product_code": product.get("product_code", "N/A"),
                    "product_name": product.get("instrument_name", "N/A"),
                    "segment": product.get("segment", "N/A"),
                    "match_score": relevancy_score,
                },
                "deviations": deviations,
            }

        return result

    except json.JSONDecodeError as e:
        print(f"⚠️  GPT returned invalid JSON: {e}")
        print(f"   Response: {result_text[:200]}...")
        return generate_fallback_deviation_table(tender_specs, product)

    except Exception as e:
        print(f"⚠️  GPT compliance check failed: {e}")
        return generate_fallback_deviation_table(tender_specs, product)


# ---------------------------------------------------------
# SMART FALLBACK: TRY ALTERNATIVE PRODUCTS
# ---------------------------------------------------------


def try_alternative_products_with_gpt(
    tender_specs: Dict, product_type: str, exclude_product_code: str
) -> Dict:
    """
    When initial product has 0% relevancy, try all products of same type.

    Args:
        tender_specs: Tender technical specifications
        product_type: Product type to search for (e.g., "Fully Automated Biochemistry Analyzer")
        exclude_product_code: Product code to exclude (the one that failed)

    Returns:
        Best matching product's deviation table, or None if no better match found
    """
    import os

    # Load analyser.json
    analyser_json_path = os.path.join(os.path.dirname(__file__), "..", "analyser.json")

    try:
        with open(analyser_json_path, "r", encoding="utf-8") as f:
            all_products = json.load(f)
    except Exception as e:
        print(f"   ❌ Failed to load analyser.json: {e}")
        return None

    # Filter products by type (exclude the failed one)
    matching_products = [
        p
        for p in all_products
        if p.get("type") == product_type
        and p.get("product_code") != exclude_product_code
    ]

    if not matching_products:
        print(f"   ❌ No alternative products found for type: {product_type}")
        return None

    print(
        f"   ✅ Found {len(matching_products)} alternative product(s) of type: {product_type}"
    )

    # Ask GPT to select the best product from the list
    prompt = f"""You are a SENIOR MEDICAL TENDER TECHNICAL EVALUATION EXPERT.

Your task is to SELECT THE BEST MATCHING PRODUCT from the list below that best meets the tender requirements.

# TENDER TECHNICAL SPECIFICATIONS:
{json.dumps(tender_specs, indent=2)}

# AVAILABLE PRODUCTS (Complete JSON for each):
{json.dumps(matching_products, indent=2)}

# TASK:
1. Analyze each product against the tender requirements
2. Select the product that has the HIGHEST compliance
3. Generate a complete deviation table for the BEST product only

# OUTPUT FORMAT (STRICT JSON):

Return ONLY a valid JSON object with this structure:

{{
  "best_product_code": "PRODUCT_CODE_HERE",
  "best_product_name": "PRODUCT_NAME_HERE",
  "reason_for_selection": "Brief explanation of why this product is best",
  "deviations": [
    {{
      "specification": "...",
      "tender_requirement": "...",
      "product_offered": "...",
      "status": "Complied" | "Deviation" | "Not Specified",
      "reason": "..."
    }},
    ...
  ]
}}

CRITICAL:
- Return ONLY the JSON object, no explanations
- Include ALL tender specifications in deviations array
- Ensure valid JSON syntax
"""

    try:
        response = gpt_client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {
                    "role": "system",
                    "content": "You are a medical tender technical evaluation expert. Return only valid JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=4000,
        )

        result_text = response.choices[0].message.content.strip()

        # Remove markdown code blocks if present
        if result_text.startswith("```"):
            result_text = result_text.split("```")[1]
            if result_text.startswith("json"):
                result_text = result_text[4:]
            result_text = result_text.strip()

        # Parse JSON
        gpt_result = json.loads(result_text)

        # Find the selected product
        best_product_code = gpt_result.get("best_product_code")
        best_product = next(
            (
                p
                for p in matching_products
                if p.get("product_code") == best_product_code
            ),
            None,
        )

        if not best_product:
            print(f"   ❌ GPT selected invalid product code: {best_product_code}")
            return None

        # Calculate relevancy score
        deviations = gpt_result.get("deviations", [])
        total_specs = len(deviations)
        complied_count = sum(1 for d in deviations if d.get("status") == "Complied")
        relevancy_score = (
            int((complied_count / total_specs) * 100) if total_specs > 0 else 0
        )

        print(
            f"   ✅ GPT selected: {gpt_result.get('best_product_name')} (Score: {relevancy_score}%)"
        )
        print(f"   📝 Reason: {gpt_result.get('reason_for_selection')}")

        # Build result
        result = {
            "relevancy_score": relevancy_score,
            "suggested_product": {
                "item_category": best_product.get("type", "N/A"),
                "product_code": best_product.get("product_code", "N/A"),
                "product_name": best_product.get("instrument_name", "N/A"),
                "segment": best_product.get("segment", "N/A"),
                "match_score": relevancy_score,
            },
            "deviations": deviations,
        }

        return result

    except Exception as e:
        print(f"   ❌ Alternative product selection failed: {e}")
        return None


# ---------------------------------------------------------
# FALLBACK FUNCTION
# ---------------------------------------------------------


def generate_fallback_deviation_table(tender_specs: Dict, product: Dict) -> Dict:
    """
    Fallback to simple keyword-based compliance if GPT fails.
    """
    deviations = []

    for spec_name, tender_value in tender_specs.items():
        # Simple keyword matching
        product_value = find_matching_spec_in_product(spec_name, product)

        if not product_value:
            status = "Not Specified"
            reason = "Product specification not available in database"
        elif str(tender_value).lower() in str(product_value).lower():
            status = "Complied"
            reason = "Product specification contains tender requirement"
        else:
            status = "Deviation"
            reason = "Product specification does not match tender requirement"

        deviations.append(
            {
                "specification": spec_name,
                "tender_requirement": str(tender_value),
                "product_offered": (
                    str(product_value) if product_value else "Not specified"
                ),
                "status": status,
                "reason": reason,
            }
        )

    total_specs = len(deviations)
    complied_count = sum(1 for d in deviations if d["status"] == "Complied")
    relevancy_score = (
        int((complied_count / total_specs) * 100) if total_specs > 0 else 0
    )

    return {
        "relevancy_score": relevancy_score,
        "suggested_product": {
            "item_category": product.get("type", "N/A"),
            "product_code": product.get("product_code", "N/A"),
            "product_name": product.get("instrument_name", "N/A"),
            "segment": product.get("segment", "N/A"),
            "match_score": relevancy_score,
        },
        "deviations": deviations,
    }


def find_matching_spec_in_product(spec_name: str, product: Dict) -> str:
    """
    Search for matching specification across all product fields.
    """
    spec_lower = spec_name.lower()

    # Search in technical_specifications
    tech_specs = product.get("technical_specifications", {})
    for key, value in tech_specs.items():
        if spec_lower in key.lower():
            return str(value)

    # Search in advanced_principle_features
    adv_features = product.get("advanced_principle_features", {})
    for key, value in adv_features.items():
        if spec_lower in key.lower():
            return str(value)

    # Search in performance_and_usability
    perf = product.get("performance_and_usability", {})
    for key, value in perf.items():
        if spec_lower in key.lower():
            return str(value)

    return None


# ---------------------------------------------------------
# SELF TEST
# ---------------------------------------------------------

if __name__ == "__main__":
    print("🔍 GPT-4o-mini Compliance Test\n")

    # Sample tender specs
    tender_specs = {
        "User Interface": "LCD display with Touch Key board",
        "Analysis principle": "Laser based scatter analysis",
        "Warranty Period": "5 year Or higher",
        "Differential type": "5 Part WBC differential",
    }

    # Sample product (simplified)
    sample_product = {
        "product_code": "HMFCLQ-04",
        "instrument_name": "CelQuant 5 Plus",
        "type": "5-Part Hematology Analyzer",
        "segment": "Hematology",
        "technical_specifications": {
            "test_principle": [
                "Semiconductor laser Flow Cytometry",
                "Cyanide-free colorimetry for Hemoglobin",
            ]
        },
        "performance_and_usability": {
            "user_interface": ["10.4 inch high-resolution touch screen"]
        },
        "commercial_details": {"warranty": "2 Years"},
    }

    result = generate_deviation_table_with_gpt(tender_specs, sample_product)

    print(json.dumps(result, indent=2))
