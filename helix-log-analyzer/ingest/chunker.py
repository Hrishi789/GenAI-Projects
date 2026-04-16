import re
from dataclasses import dataclass, field
from langchain_text_splitters import RecursiveCharacterTextSplitter

from config import CHUNK_SIZE, CHUNK_OVERLAP


@dataclass
class Chunk:
    content: str
    metadata: dict = field(default_factory=dict)


def chunk_ansible_yaml(content: str, metadata: dict) -> list[Chunk]:
    """Split Ansible YAML by task boundaries (- name: blocks)."""
    task_pattern = re.compile(r'^(\s*-\s+(?:name|ansible\.builtin\.\w+|block|when|tags):)', re.MULTILINE)
    splits = task_pattern.split(content)

    chunks = []
    current = ""
    header = ""

    if splits and not task_pattern.match(splits[0]):
        header = splits[0]
        splits = splits[1:]

    for i in range(0, len(splits), 2):
        marker = splits[i] if i < len(splits) else ""
        body = splits[i + 1] if i + 1 < len(splits) else ""
        block = marker + body

        if len(current) + len(block) > CHUNK_SIZE and current:
            chunk_meta = {**metadata, "chunk_type": "ansible-task-block"}
            chunks.append(Chunk(content=(header[:300] + "\n...\n" + current).strip(), metadata=chunk_meta))
            current = block
        else:
            current += block

    if current.strip():
        chunk_meta = {**metadata, "chunk_type": "ansible-task-block"}
        chunks.append(Chunk(content=(header[:300] + "\n...\n" + current).strip(), metadata=chunk_meta))

    if not chunks and content.strip():
        chunks.append(Chunk(content=content, metadata={**metadata, "chunk_type": "ansible-full-file"}))

    return chunks


def chunk_jenkinsfile(content: str, metadata: dict) -> list[Chunk]:
    """Split Jenkinsfile by stage/function definitions."""
    block_pattern = re.compile(
        r'^(\s*(?:def\s+\w+|stage\s*\(|parallel\s*\(|try\s*\{|node\s*\(|timeout\s*\())',
        re.MULTILINE
    )
    splits = block_pattern.split(content)

    chunks = []
    current = ""
    header = ""

    if splits and not block_pattern.match(splits[0]):
        header = splits[0]
        splits = splits[1:]

    for i in range(0, len(splits), 2):
        marker = splits[i] if i < len(splits) else ""
        body = splits[i + 1] if i + 1 < len(splits) else ""
        block = marker + body

        if len(current) + len(block) > CHUNK_SIZE and current:
            chunk_meta = {**metadata, "chunk_type": "jenkins-stage-block"}
            chunks.append(Chunk(content=(header[:400] + "\n...\n" + current).strip(), metadata=chunk_meta))
            current = block
        else:
            current += block

    if current.strip():
        chunk_meta = {**metadata, "chunk_type": "jenkins-stage-block"}
        chunks.append(Chunk(content=(header[:400] + "\n...\n" + current).strip(), metadata=chunk_meta))

    if not chunks and content.strip():
        chunks.append(Chunk(content=content, metadata={**metadata, "chunk_type": "jenkins-full-file"}))

    return chunks


def chunk_jinja_template(content: str, metadata: dict) -> list[Chunk]:
    """Split Jinja2 templates by block/section markers."""
    block_pattern = re.compile(r'^(\s*(?:\{%|#\s*-+))', re.MULTILINE)
    splits = block_pattern.split(content)

    chunks = []
    current = ""

    for i, part in enumerate(splits):
        if len(current) + len(part) > CHUNK_SIZE and current:
            chunks.append(Chunk(content=current.strip(), metadata={**metadata, "chunk_type": "jinja-block"}))
            current = part
        else:
            current += part

    if current.strip():
        chunks.append(Chunk(content=current.strip(), metadata={**metadata, "chunk_type": "jinja-block"}))

    if not chunks and content.strip():
        chunks.append(Chunk(content=content, metadata={**metadata, "chunk_type": "jinja-full-file"}))

    return chunks


def chunk_generic(content: str, metadata: dict) -> list[Chunk]:
    """Fallback: use LangChain's RecursiveCharacterTextSplitter."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", " "],
    )
    texts = splitter.split_text(content)
    return [
        Chunk(content=t, metadata={**metadata, "chunk_type": "generic"})
        for t in texts if t.strip()
    ]


def chunk_file(content: str, metadata: dict) -> list[Chunk]:
    """Route to the right chunker based on file_type metadata."""
    file_type = metadata.get("file_type", "")

    if len(content) <= CHUNK_SIZE:
        return [Chunk(content=content, metadata={**metadata, "chunk_type": "whole-file"})]

    if file_type == "jenkinsfile":
        return chunk_jenkinsfile(content, metadata)

    if file_type in ("ansible-playbook", "ansible-role-task", "ansible-role-entry",
                     "ansible-validation", "ansible-job-executor", "ansible-defaults",
                     "ansible-vars", "ansible-other"):
        return chunk_ansible_yaml(content, metadata)

    if file_type == "jinja-template":
        return chunk_jinja_template(content, metadata)

    return chunk_generic(content, metadata)


def chunk_all_files(loaded_files: list) -> list[Chunk]:
    """Chunk all loaded files and return flat list of chunks."""
    all_chunks = []
    for loaded_file in loaded_files:
        chunks = chunk_file(loaded_file.content, loaded_file.metadata)
        all_chunks.extend(chunks)

    type_counts = {}
    for c in all_chunks:
        ct = c.metadata.get("chunk_type", "unknown")
        type_counts[ct] = type_counts.get(ct, 0) + 1

    print(f"  Total chunks created: {len(all_chunks)}")
    for ct, count in sorted(type_counts.items(), key=lambda x: -x[1]):
        print(f"    {ct}: {count}")

    return all_chunks