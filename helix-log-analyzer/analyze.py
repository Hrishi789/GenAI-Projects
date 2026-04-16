import sys
import os
import time
import logging

from analyzer.log_parser import parse_failure_log
from analyzer.classifier import classify_failure
from analyzer.root_cause import analyze_failure, AnalysisResult

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("helix-analyzer")


def run_analysis(log_text: str, verbose: bool = False) -> AnalysisResult:
    """Full pipeline: raw log -> parsed -> classified -> analyzed."""
    start = time.time()

    if not log_text or not log_text.strip():
        logger.warning("Empty log provided")
        return AnalysisResult(
            root_cause="No log content provided.",
            suggested_fix="Please paste a valid deployment failure log.",
            category="ambiguous",
            confidence="low",
        )

    try:
        if verbose:
            print("[1/3] Parsing failure log...")
        parsed = parse_failure_log(log_text)
        logger.info(f"Parsed: pipeline={parsed.pipeline_name}, error_type={parsed.error_type}, component={parsed.component}")

        if verbose:
            print(f"       Pipeline: {parsed.pipeline_name}")
            print(f"       Stage: {parsed.failed_stage} > {parsed.failed_substage}")
            print(f"       Error Type: {parsed.error_type}")
            print(f"       Component: {parsed.component}")
    except Exception as e:
        logger.error(f"Parsing failed: {e}")
        return AnalysisResult(
            root_cause=f"Failed to parse the log: {str(e)}",
            suggested_fix="Check that the log is in a valid Jenkins/Ansible output format.",
            category="ambiguous",
            confidence="low",
        )

    try:
        if verbose:
            print("[2/3] Classifying failure...")
        classification = classify_failure(parsed, log_text)
        logger.info(f"Classified: {classification.category} ({classification.confidence})")

        if verbose:
            print(f"       Category: {classification.category} ({classification.confidence})")
    except Exception as e:
        logger.error(f"Classification failed: {e}")
        return AnalysisResult(
            root_cause=f"Log parsed but classification failed: {str(e)}",
            suggested_fix="The failure patterns could not be matched. Manual review needed.",
            category="ambiguous",
            confidence="low",
        )

    try:
        if verbose:
            print("[3/3] Generating root-cause analysis (calling LLM)...")
        result = analyze_failure(parsed, classification)
        elapsed = time.time() - start
        logger.info(f"Analysis complete in {elapsed:.1f}s")

        if verbose:
            print(f"\nAnalysis complete in {elapsed:.1f} seconds.")

        return result
    except Exception as e:
        logger.error(f"LLM analysis failed: {e}")
        return AnalysisResult(
            root_cause=f"Classification: {classification.category} ({classification.confidence}). "
                       f"LLM analysis failed: {str(e)}",
            suggested_fix="The LLM service may be unavailable. The classification above is still valid. "
                          f"Reasoning: {classification.reasoning}",
            category=classification.category,
            confidence=classification.confidence,
            classification_reasoning=classification.reasoning,
        )


def print_report(result: AnalysisResult):
    """Print a formatted analysis report to console."""
    border = "=" * 70

    print(f"\n{border}")
    print(f"  HELIX DEPLOYMENT FAILURE ANALYSIS REPORT")
    print(f"{border}")

    category_label = {
        "deployment_team": "DEPLOYMENT TEAM (Fixable by your team)",
        "product_side": "PRODUCT SIDE (Escalate to product team)",
        "ambiguous": "AMBIGUOUS (Manual review needed)",
    }

    print(f"\n  Category:   {category_label.get(result.category, result.category)}")
    print(f"  Confidence: {result.confidence}")

    print(f"\n{'─'*70}")
    print(f"  ROOT CAUSE")
    print(f"{'─'*70}")
    print(f"  {result.root_cause}")

    print(f"\n{'─'*70}")
    if result.category == "product_side":
        print(f"  ESCALATION GUIDANCE")
    else:
        print(f"  SUGGESTED FIX")
    print(f"{'─'*70}")
    print(f"  {result.suggested_fix}")

    if result.affected_files:
        print(f"\n{'─'*70}")
        print(f"  AFFECTED FILES")
        print(f"{'─'*70}")
        for f_path in result.affected_files:
            print(f"    - {f_path}")

    if result.retrieved_context:
        print(f"\n{'─'*70}")
        print(f"  RETRIEVED CONTEXT ({len(result.retrieved_context)} chunks used)")
        print(f"{'─'*70}")
        for ctx in result.retrieved_context[:5]:
            sim = ctx.get("similarity", 0)
            source = ctx["metadata"].get("source", "N/A")
            pass_type = ctx.get("retrieval_pass", "N/A")
            print(f"    [{sim:.2f}] [{pass_type}] {source}")

    print(f"\n{border}\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python analyze.py <path_to_failure_log.txt>")
        print("       python analyze.py --sample  (run all sample logs)")
        sys.exit(1)

    if sys.argv[1] == "--sample":
        sample_dir = os.path.join(os.path.dirname(__file__), "sample_logs")
        for filename in sorted(os.listdir(sample_dir)):
            if not filename.endswith(".txt"):
                continue
            filepath = os.path.join(sample_dir, filename)
            print(f"\n>>> Analyzing: {filename}")
            with open(filepath, "r") as f:
                log_text = f.read()
            result = run_analysis(log_text, verbose=True)
            print_report(result)
    else:
        log_path = sys.argv[1]
        if not os.path.isfile(log_path):
            print(f"Error: File not found: {log_path}")
            sys.exit(1)
        with open(log_path, "r") as f:
            log_text = f.read()
        result = run_analysis(log_text, verbose=True)
        print_report(result)