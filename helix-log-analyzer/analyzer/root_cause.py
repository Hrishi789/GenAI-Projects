from dataclasses import dataclass, field
from openai import OpenAI

from config import LLM_MODEL, GROQ_API_KEY, GROQ_BASE_URL
from analyzer.log_parser import ParsedFailure
from analyzer.classifier import ClassificationResult
from vectorstore.store import retrieve_for_failure


client = OpenAI(
    api_key=GROQ_API_KEY,
    base_url=GROQ_BASE_URL,
)


@dataclass
class AnalysisResult:
    root_cause: str
    suggested_fix: str
    affected_files: list[str] = field(default_factory=list)
    category: str = ""
    confidence: str = ""
    classification_reasoning: str = ""
    retrieved_context: list[dict] = field(default_factory=list)
    raw_llm_response: str = ""


SYSTEM_PROMPT = """You are a senior DevOps engineer specializing in BMC Helix deployment automation.
You analyze deployment failures across Jenkins pipelines and Ansible playbooks.

The deployment stack:
- Jenkins pipelines (*.jenkinsfile) in the helix-playbook-pipelines repo orchestrate deployments
- Ansible playbooks and roles in the helix-deploy-playbooks repo execute the actual work
- Pipelines call ansible-playbook with specific tags (-t admin, -t fts, -t common, etc.)
- Ansible roles use helm upgrade/install to deploy Kubernetes workloads
- podChecker.sh validates pod rollout health
- Key components: platform (StatefulSet), midtier (Deployment), smartit, openfire, tsom, virtual_chat
- Image tags are managed in devops.yaml / qa.yaml
- Parallel stages use failFast:true — one branch failure kills the entire stage

You are given:
1. A parsed failure summary (pipeline, stage, role, error type, error messages)
2. A classification (deployment_team or product_side)
3. Relevant code snippets retrieved from the infrastructure repos

Your job is to provide:
1. A clear root cause explanation
2. A specific, actionable fix (if deployment_team) or escalation guidance (if product_side)
3. Which files are likely affected"""


DEPLOYMENT_TEAM_PROMPT = """Analyze this deployment failure. The failure has been classified as FIXABLE BY THE DEPLOYMENT TEAM.

## Failure Summary
- Pipeline: {pipeline_name}
- Failed Stage: {failed_stage} {substage_info}
- Ansible Role: {ansible_role}
- Ansible Task: {ansible_task}
- Error Type: {error_type}
- Pod Status: {pod_status}
- Helm Release: {helm_release}
- Namespace: {k8s_namespace}
- Image References: {image_refs}

## Error Messages
{error_messages}

## Classification
Category: {category} (Confidence: {confidence})
Reasoning: {classification_reasoning}

## Relevant Infrastructure Code
{retrieved_code}

## Raw Log Snippet
{raw_log_snippet}

---

Provide your analysis in this EXACT format:

### Root Cause
[Explain what went wrong and why, referencing specific files/lines from the retrieved code]

### Suggested Fix
[Step-by-step fix that the deployment team can execute. Be specific — mention exact file paths, variable names, helm commands, or kubectl commands]

### Affected Files
[List each file that needs to be checked or modified, one per line]

### Severity
[Critical / High / Medium / Low]"""


PRODUCT_SIDE_PROMPT = """Analyze this deployment failure. The failure has been classified as a PRODUCT-SIDE ISSUE that the deployment team CANNOT fix.

## Failure Summary
- Pipeline: {pipeline_name}
- Failed Stage: {failed_stage} {substage_info}
- Ansible Role: {ansible_role}
- Ansible Task: {ansible_task}
- Error Type: {error_type}
- Pod Status: {pod_status}
- Helm Release: {helm_release}
- Namespace: {k8s_namespace}

## Error Messages
{error_messages}

## Classification
Category: {category} (Confidence: {confidence})
Reasoning: {classification_reasoning}

## Relevant Infrastructure Code
{retrieved_code}

## Raw Log Snippet
{raw_log_snippet}

---

Provide your analysis in this EXACT format:

### Root Cause
[Explain what went wrong. Clarify WHY this is a product-side issue and not an infrastructure problem]

### Escalation Guidance
[What information should the deployment team include when escalating to the product team — specific logs, error codes, environment details]

### Workaround (if any)
[Any temporary workaround the deployment team can try while waiting for a product fix, or "None — requires product fix"]

### Affected Component
[Which product component is failing — AR System, Midtier, D2P, CMDB, SmartIT, etc.]"""


def _format_retrieved_code(results: list[dict]) -> str:
    formatted = []
    for i, r in enumerate(results):
        source = r["metadata"].get("source", "unknown")
        file_type = r["metadata"].get("file_type", "unknown")
        similarity = r.get("similarity", 0)
        content = r["content"][:1200]  # cap per chunk to save tokens

        formatted.append(
            f"--- [{i+1}] {source} (type: {file_type}, relevance: {similarity:.2f}) ---\n"
            f"{content}\n"
        )
    return "\n".join(formatted)


def _format_error_messages(messages: list[str]) -> str:
    if not messages:
        return "(No specific error messages extracted)"
    return "\n".join(f"- {msg}" for msg in messages[:5])


def analyze_failure(
    parsed: ParsedFailure,
    classification: ClassificationResult,
) -> AnalysisResult:
    """Run the full RAG analysis: retrieve context + LLM root-cause generation."""

    retrieved = retrieve_for_failure(
        error_message=" ".join(parsed.error_messages[:3]) if parsed.error_messages
                      else f"{parsed.error_type} {parsed.ansible_role} {parsed.failed_stage}",
        component=parsed.component if parsed.component else None,
        n_results=8,
    )

    retrieved_code = _format_retrieved_code(retrieved)

    substage_info = f"> {parsed.failed_substage}" if parsed.failed_substage else ""

    template_vars = {
        "pipeline_name": parsed.pipeline_name or "Unknown",
        "failed_stage": parsed.failed_stage or "Unknown",
        "substage_info": substage_info,
        "ansible_role": parsed.ansible_role or "N/A",
        "ansible_task": parsed.ansible_task or "N/A",
        "error_type": parsed.error_type or "Unknown",
        "pod_status": parsed.pod_status or "N/A",
        "helm_release": parsed.helm_release or "N/A",
        "k8s_namespace": parsed.k8s_namespace or "N/A",
        "image_refs": ", ".join(parsed.image_references) if parsed.image_references else "N/A",
        "error_messages": _format_error_messages(parsed.error_messages),
        "category": classification.category,
        "confidence": classification.confidence,
        "classification_reasoning": classification.reasoning,
        "retrieved_code": retrieved_code,
        "raw_log_snippet": parsed.raw_log_snippet[:2000],
    }

    if classification.category == "product_side":
        user_prompt = PRODUCT_SIDE_PROMPT.format(**template_vars)
    else:
        user_prompt = DEPLOYMENT_TEAM_PROMPT.format(**template_vars)

    response = client.chat.completions.create(
        model=LLM_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        max_tokens=2000,
    )

    llm_output = response.choices[0].message.content

    root_cause = _extract_section(llm_output, "Root Cause")
    affected_files = _extract_file_list(llm_output)

    if classification.category == "product_side":
        suggested_fix = _extract_section(llm_output, "Escalation Guidance")
        workaround = _extract_section(llm_output, "Workaround")
        if workaround:
            suggested_fix += f"\n\nWorkaround: {workaround}"
    else:
        suggested_fix = _extract_section(llm_output, "Suggested Fix")

    return AnalysisResult(
        root_cause=root_cause,
        suggested_fix=suggested_fix,
        affected_files=affected_files,
        category=classification.category,
        confidence=classification.confidence,
        classification_reasoning=classification.reasoning,
        retrieved_context=retrieved,
        raw_llm_response=llm_output,
    )


def _extract_section(text: str, heading: str) -> str:
    """Extract content under a ### heading."""
    import re
    pattern = rf'###\s*{re.escape(heading)}\s*\n(.*?)(?=\n###|\Z)'
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else ""


def _extract_file_list(text: str) -> list[str]:
    """Extract file paths from the Affected Files / Affected Component section."""
    section = _extract_section(text, "Affected Files")
    if not section:
        section = _extract_section(text, "Affected Component")
    if not section:
        return []

    files = []
    for line in section.splitlines():
        line = line.strip().lstrip("- ").strip("`")
        if line and ("/" in line or "." in line):
            files.append(line)
    return files