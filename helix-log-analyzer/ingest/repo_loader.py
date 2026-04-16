import os
import glob
from dataclasses import dataclass, field
from pathlib import Path

from config import REPOS, classify_file_type, extract_component


@dataclass
class LoadedFile:
    content: str
    metadata: dict = field(default_factory=dict)


def discover_files(repo_name: str, repo_config: dict) -> list[str]:
    """Find all files in a repo matching the configured include patterns."""
    repo_path = repo_config["path"]
    exclude_dirs = set(repo_config.get("exclude_dirs", []))
    matched_files = []

    for pattern in repo_config["include_patterns"]:
        full_pattern = os.path.join(repo_path, pattern)
        for file_path in glob.glob(full_pattern, recursive=True):
            if any(excluded in file_path.replace("/", os.sep).split(os.sep)
                   for excluded in exclude_dirs):
                continue
            if os.path.isfile(file_path):
                matched_files.append(file_path)

    return sorted(set(matched_files))


def read_file_safe(file_path: str, max_size_kb: int = 500) -> str | None:
    """Read a file with size guard and encoding fallback."""
    try:
        size_kb = os.path.getsize(file_path) / 1024
        if size_kb > max_size_kb:
            return None

        for encoding in ["utf-8", "latin-1", "cp1252"]:
            try:
                with open(file_path, "r", encoding=encoding) as f:
                    return f.read()
            except UnicodeDecodeError:
                continue
        return None
    except OSError:
        return None


def build_metadata(file_path: str, repo_name: str, repo_base_path: str) -> dict:
    """Build rich metadata dict for a file — used for filtered retrieval."""
    relative_path = os.path.relpath(file_path, repo_base_path).replace("\\", "/")
    file_type = classify_file_type(relative_path)
    component = extract_component(relative_path)

    metadata = {
        "repo": repo_name,
        "file_path": relative_path,
        "file_name": os.path.basename(file_path),
        "file_type": file_type,
        "component": component,
        "source": f"{repo_name}/{relative_path}",
    }

    if file_type == "jenkinsfile":
        pipeline_name = os.path.basename(file_path).replace(".jenkinsfile", "")
        metadata["pipeline_name"] = pipeline_name

    if "/roles/" in relative_path.replace("\\", "/"):
        parts = relative_path.replace("\\", "/").split("/roles/")
        if len(parts) > 1:
            role_name = parts[1].split("/")[0]
            metadata["role_name"] = role_name
            sub_parts = parts[1].split("/")
            if len(sub_parts) > 1:
                metadata["role_section"] = sub_parts[1]

    return metadata


def load_repo(repo_name: str) -> list[LoadedFile]:
    """Load all matching files from a single repo with metadata."""
    repo_config = REPOS[repo_name]
    files = discover_files(repo_name, repo_config)
    loaded = []

    for file_path in files:
        content = read_file_safe(file_path)
        if content is None or len(content.strip()) == 0:
            continue

        metadata = build_metadata(file_path, repo_name, repo_config["path"])
        loaded.append(LoadedFile(content=content, metadata=metadata))

    return loaded


def load_all_repos() -> list[LoadedFile]:
    """Load files from all configured repos."""
    all_files = []
    for repo_name in REPOS:
        repo_files = load_repo(repo_name)
        all_files.extend(repo_files)
        print(f"  [{repo_name}] Loaded {len(repo_files)} files")
    print(f"  Total files loaded: {len(all_files)}")
    return all_files