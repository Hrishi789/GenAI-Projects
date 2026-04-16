import re
from dataclasses import dataclass, field


@dataclass
class ParsedFailure:
    pipeline_name: str = ""
    failed_stage: str = ""
    failed_substage: str = ""
    ansible_role: str = ""
    ansible_task: str = ""
    error_type: str = ""
    error_messages: list[str] = field(default_factory=list)
    component: str = ""
    image_references: list[str] = field(default_factory=list)
    raw_log_snippet: str = ""
    pod_status: str = ""
    helm_release: str = ""
    k8s_namespace: str = ""


def extract_pipeline_name(log: str) -> str:
    patterns = [
        r"Pipeline:\s*(HELIX_\w+)",
        r"Building\s+(HELIX_\w+)",
        r"(HELIX_\w+)\s+#\d+",
        r"job[/\\](HELIX_\w+)",
    ]
    for p in patterns:
        match = re.search(p, log, re.IGNORECASE)
        if match:
            return match.group(1).upper()
    return ""


def extract_failed_stage(log: str) -> tuple[str, str]:
    stage_match = re.search(r'\[Pipeline\]\s+stage\s*\(([^)]+)\)', log)
    stage = stage_match.group(1) if stage_match else ""

    branch_match = re.search(r'\[Pipeline\]\s+\{\s*\(Branch:\s*([^)]+)\)', log)
    substage = branch_match.group(1) if branch_match else ""

    return stage, substage


def extract_ansible_info(log: str) -> tuple[str, str]:
    role_match = re.search(r'TASK\s+\[(\w+)\s*:', log)
    role = role_match.group(1) if role_match else ""

    task_match = re.search(r'TASK\s+\[[^]]*:\s*([^\]]+)\]', log)
    task = task_match.group(1).strip() if task_match else ""

    if not role:
        role_alt = re.search(r'ansible-playbook\s+.*?/roles/(\w+)', log)
        if role_alt:
            role = role_alt.group(1)

    return role, task


def extract_error_messages(log: str) -> list[str]:
    error_patterns = [
        r'fatal:\s+\[.*?\].*?=>\s*\{.*?"msg":\s*"([^"]+)"',
        r'fatal:\s+\[.*?\].*?=>\s*\{.*?"stderr":\s*"([^"]+)"',
        r'Error:\s+(.+?)(?:\n|$)',
        r'ERROR!\s+(.+?)(?:\n|$)',
        r'hudson\.AbortException:\s+(.+?)(?:\n|$)',
        r'Exception\s+occured\s*:\s*(.+?)(?:\n|$)',
        r'\[ERROR\]\s+(.+?)(?:\n|$)',
    ]
    errors = []
    seen = set()
    for pattern in error_patterns:
        for match in re.finditer(pattern, log, re.DOTALL):
            msg = match.group(1).strip()[:500]
            if msg and msg not in seen:
                seen.add(msg)
                errors.append(msg)
    return errors


def extract_error_type(log: str) -> str:
    type_map = [
        (r"ImagePullBackOff|ErrImagePull|InvalidImageName", "image_pull"),
        (r"CrashLoopBackOff|Back-off restarting", "crash_loop"),
        (r"OOMKilled", "oom_killed"),
        (r"Error:\s*UPGRADE FAILED|Error:\s*INSTALLATION FAILED", "helm_failure"),
        (r"rendered manifests contain a resource that already exists", "helm_conflict"),
        (r"another operation.*is in progress", "helm_lock"),
        (r"UNREACHABLE!", "ansible_unreachable"),
        (r"fatal:.*FAILED!", "ansible_task_failure"),
        (r"ERROR!\s*(Syntax Error|the role.*was not found|couldn't resolve)", "ansible_syntax"),
        (r"AnsibleUndefinedVariable|undefined variable", "ansible_undefined_var"),
        (r"KUBECONFIG.*(not found|permission denied|does not exist)", "kubeconfig_error"),
        (r"Permission denied", "permission_denied"),
        (r"Timeout has been exceeded|timed out waiting", "timeout"),
        (r"podChecker.*timeout", "pod_checker_timeout"),
        (r"NullPointerException|java\.lang\.\w+Exception", "java_exception"),
        (r"D2P.*failed|D2PException", "d2p_failure"),
        (r"Database connection.*(failed|refused|timeout)", "db_connection"),
    ]
    for pattern, error_type in type_map:
        if re.search(pattern, log, re.IGNORECASE):
            return error_type
    return "unknown"


def extract_image_references(log: str) -> list[str]:
    pattern = r'(?:image|pull|push).*?["\s]([a-zA-Z0-9._\-/]+(?::[a-zA-Z0-9._\-]+))["\s]'
    refs = re.findall(pattern, log, re.IGNORECASE)

    registry_pattern = r'([\w.\-]+\.(?:com|io|dev)/[\w.\-/]+:[\w.\-]+)'
    refs.extend(re.findall(registry_pattern, log))

    return list(set(refs))


def extract_pod_status(log: str) -> str:
    status_match = re.search(
        r'(ImagePullBackOff|CrashLoopBackOff|OOMKilled|Pending|Error|'
        r'CreateContainerConfigError|InvalidImageName|Completed|Running|Failed)',
        log,
    )
    return status_match.group(1) if status_match else ""


def extract_helm_info(log: str) -> tuple[str, str]:
    release_match = re.search(r'helm\s+(?:upgrade|install)\s+(?:--install\s+)?(\S+)', log)
    release = release_match.group(1) if release_match else ""

    ns_match = re.search(r'--namespace\s+(\S+)', log)
    namespace = ns_match.group(1) if ns_match else ""

    return release, namespace


def extract_log_snippet(log: str, max_lines: int = 50) -> str:
    """Extract the most relevant portion of the log around the failure point."""
    lines = log.strip().splitlines()

    failure_markers = ["fatal:", "FAILED!", "Error:", "ERROR!", "UNREACHABLE!", "Exception"]
    failure_idx = -1
    for i, line in enumerate(lines):
        if any(marker in line for marker in failure_markers):
            failure_idx = i
            break

    if failure_idx >= 0:
        start = max(0, failure_idx - 10)
        end = min(len(lines), failure_idx + max_lines - 10)
        return "\n".join(lines[start:end])

    return "\n".join(lines[-max_lines:])


def parse_failure_log(log: str) -> ParsedFailure:
    """Main entry point: parse a raw failure log into structured data."""
    pipeline_name = extract_pipeline_name(log)
    failed_stage, failed_substage = extract_failed_stage(log)
    ansible_role, ansible_task = extract_ansible_info(log)
    error_messages = extract_error_messages(log)
    error_type = extract_error_type(log)
    image_refs = extract_image_references(log)
    pod_status = extract_pod_status(log)
    helm_release, k8s_namespace = extract_helm_info(log)
    raw_snippet = extract_log_snippet(log)

    component = ansible_role
    if not component and helm_release:
        component = helm_release.split("-")[0] if "-" in helm_release else helm_release
    if not component and failed_stage:
        component = failed_stage.lower().replace(" ", "_")

    return ParsedFailure(
        pipeline_name=pipeline_name,
        failed_stage=failed_stage,
        failed_substage=failed_substage,
        ansible_role=ansible_role,
        ansible_task=ansible_task,
        error_type=error_type,
        error_messages=error_messages,
        component=component,
        image_references=image_refs,
        raw_log_snippet=raw_snippet,
        pod_status=pod_status,
        helm_release=helm_release,
        k8s_namespace=k8s_namespace,
    )