import re
from dataclasses import dataclass
from analyzer.log_parser import ParsedFailure
from config import DEPLOYMENT_TEAM_PATTERNS, PRODUCT_SIDE_PATTERNS


@dataclass
class ClassificationResult:
    category: str             # "deployment_team" or "product_side" or "ambiguous"
    confidence: str           # "high", "medium", "low"
    matched_patterns: list[str]
    reasoning: str


INFRA_ERROR_TYPES = {
    "image_pull", "crash_loop", "oom_killed",
    "helm_failure", "helm_conflict", "helm_lock",
    "ansible_unreachable", "ansible_task_failure",
    "ansible_syntax", "ansible_undefined_var",
    "kubeconfig_error", "permission_denied",
    "timeout", "pod_checker_timeout",
}

PRODUCT_ERROR_TYPES = {
    "java_exception", "d2p_failure", "db_connection",
}


def classify_by_patterns(log: str) -> tuple[list[str], list[str]]:
    """Match log against known deployment-team and product-side patterns."""
    deploy_matches = []
    for pattern in DEPLOYMENT_TEAM_PATTERNS:
        if re.search(pattern, log, re.IGNORECASE):
            deploy_matches.append(pattern)

    product_matches = []
    for pattern in PRODUCT_SIDE_PATTERNS:
        if re.search(pattern, log, re.IGNORECASE):
            product_matches.append(pattern)

    return deploy_matches, product_matches


def classify_by_error_type(error_type: str) -> str | None:
    """Classify based on the parsed error type."""
    if error_type in INFRA_ERROR_TYPES:
        return "deployment_team"
    if error_type in PRODUCT_ERROR_TYPES:
        return "product_side"
    return None


def classify_failure(parsed: ParsedFailure, raw_log: str) -> ClassificationResult:
    """Classify a parsed failure as deployment_team, product_side, or ambiguous.
    
    Uses a layered approach:
    1. Error type lookup (fastest, highest confidence)
    2. Pattern matching against raw log (catches edge cases)
    3. Heuristic tie-breaking when both match
    """

    deploy_matches, product_matches = classify_by_patterns(raw_log)
    type_classification = classify_by_error_type(parsed.error_type)

    has_deploy = len(deploy_matches) > 0
    has_product = len(product_matches) > 0

    # Layer 1: Error type gives a strong signal
    if type_classification and not (has_deploy and has_product):
        confidence = "high"
        if type_classification == "deployment_team":
            return ClassificationResult(
                category="deployment_team",
                confidence=confidence,
                matched_patterns=deploy_matches,
                reasoning=_build_reasoning("deployment_team", parsed, deploy_matches),
            )
        else:
            return ClassificationResult(
                category="product_side",
                confidence=confidence,
                matched_patterns=product_matches,
                reasoning=_build_reasoning("product_side", parsed, product_matches),
            )

    # Layer 2: Only one side matched patterns
    if has_deploy and not has_product:
        return ClassificationResult(
            category="deployment_team",
            confidence="high" if len(deploy_matches) >= 2 else "medium",
            matched_patterns=deploy_matches,
            reasoning=_build_reasoning("deployment_team", parsed, deploy_matches),
        )

    if has_product and not has_deploy:
        return ClassificationResult(
            category="product_side",
            confidence="high" if len(product_matches) >= 2 else "medium",
            matched_patterns=product_matches,
            reasoning=_build_reasoning("product_side", parsed, product_matches),
        )

    # Layer 3: Both sides matched — need tie-breaking
    if has_deploy and has_product:
        deploy_score = len(deploy_matches)
        product_score = len(product_matches) * 1.5  # product patterns are more specific

        if product_score > deploy_score:
            return ClassificationResult(
                category="product_side",
                confidence="medium",
                matched_patterns=product_matches + deploy_matches,
                reasoning=_build_reasoning(
                    "product_side", parsed, product_matches,
                    note="Both infra and product patterns found, but product-side "
                         "patterns are more specific to the root cause.",
                ),
            )
        elif deploy_score > product_score:
            return ClassificationResult(
                category="deployment_team",
                confidence="medium",
                matched_patterns=deploy_matches + product_matches,
                reasoning=_build_reasoning(
                    "deployment_team", parsed, deploy_matches,
                    note="Both infra and product patterns found, but infra patterns "
                         "dominate the failure signals.",
                ),
            )
        else:
            return ClassificationResult(
                category="ambiguous",
                confidence="low",
                matched_patterns=deploy_matches + product_matches,
                reasoning=_build_reasoning(
                    "ambiguous", parsed, deploy_matches + product_matches,
                    note="Equal signals from both sides. Manual review recommended.",
                ),
            )

    # Layer 4: No patterns matched at all — use error type or mark ambiguous
    if type_classification:
        return ClassificationResult(
            category=type_classification,
            confidence="low",
            matched_patterns=[],
            reasoning=_build_reasoning(
                type_classification, parsed, [],
                note=f"No patterns matched in raw log, classified by error type: {parsed.error_type}",
            ),
        )

    return ClassificationResult(
        category="ambiguous",
        confidence="low",
        matched_patterns=[],
        reasoning="Unable to classify. No known failure patterns detected in the log. "
                  "Manual investigation required.",
    )


def _build_reasoning(
    category: str,
    parsed: ParsedFailure,
    matches: list[str],
    note: str = "",
) -> str:
    parts = []

    if category == "deployment_team":
        parts.append("This failure is fixable by the deployment team.")
    elif category == "product_side":
        parts.append("This failure requires a fix from the product side.")
    else:
        parts.append("This failure could not be clearly classified.")

    if parsed.error_type:
        parts.append(f"Error type: {parsed.error_type}.")

    if parsed.failed_stage:
        stage_info = parsed.failed_stage
        if parsed.failed_substage:
            stage_info += f" > {parsed.failed_substage}"
        parts.append(f"Failed at stage: {stage_info}.")

    if parsed.ansible_role:
        task_info = parsed.ansible_role
        if parsed.ansible_task:
            task_info += f" / {parsed.ansible_task}"
        parts.append(f"Ansible role: {task_info}.")

    if matches:
        parts.append(f"Matched {len(matches)} known pattern(s): {', '.join(matches[:3])}")
        if len(matches) > 3:
            parts.append(f"  ...and {len(matches) - 3} more.")

    if note:
        parts.append(note)

    return " ".join(parts)