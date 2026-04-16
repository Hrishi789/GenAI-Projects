import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
EMBEDDING_MODEL = "text-embedding-3-small"
LLM_MODEL = "llama-3.3-70b-versatile"

CHROMA_PERSIST_DIR = str(Path(__file__).parent / "chroma_db")
CHROMA_COLLECTION_NAME = "helix_infra"

REPO_BASE = r"C:\Users\hrkale\Documents\cloned repository"

REPOS = {
    "helix-deploy-playbooks": {
        "path": os.path.join(REPO_BASE, "helix-deploy-playbooks"),
        "include_patterns": [
            "deploy_containers/*.yml",
            "deploy_containers/roles/*/tasks/*.yml",
            "deploy_containers/roles/*/defaults/*.yml",
            "deploy_containers/roles/*/vars/*.yml",
            "deploy_containers/roles/*/templates/*.j2",
            "deploy_containers/roles/*/files/*.sh",
        ],
        "exclude_dirs": [".git", "__pycache__"],
    },
    "helix-playbook-pipelines": {
        "path": os.path.join(REPO_BASE, "helix-playbook-pipelines"),
        "include_patterns": [
            "*.jenkinsfile",
        ],
        "exclude_dirs": [".git"],
    },
}

FILE_TYPE_MAP = {
    ".jenkinsfile":         "jenkinsfile",
    ".j2":                  "jinja-template",
    ".sh":                  "shell-script",
    "main.yml":             "ansible-role-entry",
    "deploy_platform.yml":  "ansible-playbook",
    "deploy_midtier.yml":   "ansible-playbook",
    "deploy_smartit.yml":   "ansible-playbook",
    "get_helm_charts.yml":  "ansible-playbook",
    "get_namespace_logs.yml": "ansible-playbook",
    "defaults/":            "ansible-defaults",
    "vars/":                "ansible-vars",
    "templates/":           "jinja-template",
    "validate_":            "ansible-validation",
    "execute.yml":          "ansible-job-executor",
}

def classify_file_type(file_path: str) -> str:
    """Determine the semantic file type from path for metadata tagging."""
    path_lower = file_path.replace("\\", "/").lower()
    if path_lower.endswith(".jenkinsfile"):
        return "jenkinsfile"
    if path_lower.endswith(".j2"):
        return "jinja-template"
    if path_lower.endswith(".sh"):
        return "shell-script"
    if "/defaults/" in path_lower:
        return "ansible-defaults"
    if "/vars/" in path_lower:
        return "ansible-vars"
    if "/templates/" in path_lower:
        return "jinja-template"
    if "validate_" in path_lower:
        return "ansible-validation"
    if "execute.yml" in path_lower:
        return "ansible-job-executor"
    if "/tasks/" in path_lower:
        return "ansible-role-task"
    if path_lower.endswith(".yml") and "/roles/" not in path_lower:
        return "ansible-playbook"
    return "ansible-other"


def extract_component(file_path: str) -> str:
    """Extract the component name (platform, midtier, smartit, etc.) from path."""
    path_lower = file_path.replace("\\", "/").lower()
    if "/roles/" in path_lower:
        parts = path_lower.split("/roles/")
        if len(parts) > 1:
            return parts[1].split("/")[0]
    for comp in ["platform", "midtier", "smartit", "openfire", "tsom",
                 "virtual_chat", "pipeline_job_container", "get_helm_charts",
                 "get_namespace_logs", "smartreporting", "ccsupdater"]:
        if comp in path_lower:
            return comp
    if path_lower.endswith(".jenkinsfile"):
        name = path_lower.split("/")[-1].replace(".jenkinsfile", "").lower()
        return name
    return "general"


CHUNK_SIZE = 1500
CHUNK_OVERLAP = 200

# --- Failure Classification Patterns ---
# These patterns in logs indicate issues the DEPLOYMENT TEAM can fix

DEPLOYMENT_TEAM_PATTERNS = [
    # Kubernetes / Pod issues
    r"ImagePullBackOff",
    r"ErrImagePull",
    r"InvalidImageName",
    r"CrashLoopBackOff",
    r"CreateContainerConfigError",
    r"pod has unbound immediate PersistentVolumeClaims",
    r"Insufficient (cpu|memory)",
    r"nodes? .* (NotReady|SchedulingDisabled)",
    r"Back-off restarting failed container",
    r"OOMKilled",
    r"FailedScheduling",
    r"timed out waiting for the condition",

    # Helm issues
    r"Error: UPGRADE FAILED",
    r"Error: INSTALLATION FAILED",
    r"Error: rendered manifests contain a resource that already exists",
    r"Error: release .* not found",
    r"helm.*timeout",
    r"another operation .* is in progress",

    # Ansible / Playbook issues
    r"fatal: \[.*\]: FAILED!",
    r"UNREACHABLE!",
    r"Could not match supplied host pattern",
    r"ERROR! the role .* was not found",
    r"ERROR! Syntax Error",
    r"undefined variable",
    r"AnsibleUndefinedVariable",
    r"ERROR! couldn't resolve module",
    r"Permission denied",

    # Pipeline issues
    r"Timeout has been exceeded",
    r"OUTPUT ZIP FILE IS MISSING",
    r"podChecker\.sh .* timeout",
    r"failFast",
    r"KUBECONFIG.*(not found|permission denied|invalid)",
    r"git.*clone.*fatal",
    r"Please keep .* in customer_repo",

    # Jenkins specific
    r"hudson\.AbortException",
    r"script returned exit code \d+",
    r"java\.io\.(IOException|FileNotFoundException)",
]

# These patterns indicate PRODUCT-SIDE issues (deployment team cannot fix)
PRODUCT_SIDE_PATTERNS = [
    r"\[ERROR\].*D2P",
    r"platformupgradevalidation not ran successfully",
    r"Application server .* (not responding|failed to start)",
    r"Database connection .* (failed|refused|timeout)",
    r"License .* (expired|invalid|not found)",
    r"NullPointerException",
    r"java\.lang\.\w+Exception",
    r"AR System .* error",
    r"CMDB .* reconciliation .* failed",
    r"Plugin .* initialization failed",
    r"Midtier .* servlet .* error",
    r"SSO .* (failed|invalid|expired)",
]