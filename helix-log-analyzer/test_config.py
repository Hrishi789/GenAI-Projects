import os
from analyzer.log_parser import parse_failure_log
from analyzer.classifier import classify_failure
from analyzer.root_cause import analyze_failure

SAMPLE_DIR = os.path.join(os.path.dirname(__file__), "sample_logs")

for filename in sorted(os.listdir(SAMPLE_DIR)):
    if not filename.endswith(".txt"):
        continue
    filepath = os.path.join(SAMPLE_DIR, filename)
    with open(filepath, "r") as f:
        log_content = f.read()

    print(f"\n{'='*70}")
    print(f"  Analyzing: {filename}")
    print(f"{'='*70}")

    parsed = parse_failure_log(log_content)
    classification = classify_failure(parsed, log_content)

    print(f"  Category:   {classification.category} ({classification.confidence})")
    print(f"  Error Type: {parsed.error_type}")
    print(f"  Component:  {parsed.component}")

    print(f"\n  Calling LLM for analysis...")
    result = analyze_failure(parsed, classification)

    print(f"\n  --- ROOT CAUSE ---")
    print(f"  {result.root_cause[:500]}")

    print(f"\n  --- SUGGESTED FIX ---")
    print(f"  {result.suggested_fix[:500]}")

    print(f"\n  --- AFFECTED FILES ---")
    for f_path in result.affected_files:
        print(f"    - {f_path}")

    print(f"\n  --- CONTEXT USED ({len(result.retrieved_context)} chunks) ---")
    for ctx in result.retrieved_context[:3]:
        print(f"    [{ctx.get('similarity', 0):.2f}] {ctx['metadata'].get('source', 'N/A')}")