def build_summary_prompt(text: str, summary_type: str) -> str:
    if summary_type == "full":
        instruction = "Provide a concise full document summary."
    elif summary_type == "section":
        instruction = "Provide section-wise summaries with clear headings."
    elif summary_type == "paragraph":
        instruction = "Provide paragraph-wise summaries."
    else:
        raise ValueError("Invalid summary type")

    return f"""
INSTRUCTION:
{instruction}

DOCUMENT:
{text[:12000]}
"""
