# Helix Deployment Failure Analyzer

An AI-powered AIOps tool that automatically analyzes BMC Helix deployment failures, classifies them as **deployment-team fixable** or **product-side issues**, and generates root-cause analysis with actionable fix suggestions.

Built using **RAG (Retrieval-Augmented Generation)** over real infrastructure repositories — Ansible playbooks, Jenkins pipelines, Helm charts, and Kubernetes deployment automation.

## Problem

During Helix deployments, Jenkins pipelines fail at various stages. The deployment team manually reads through logs, traces the failure to specific Ansible roles or Helm charts, and determines whether the issue is something they can fix (infra/config) or needs escalation to the product team. This process takes **30+ minutes per failure** and requires deep knowledge of the deployment stack.

## Solution

This tool automates the triage process:

1. **Paste a failure log** (Jenkins console output or Ansible error)
2. **Automatic classification** — determines if it is a deployment-team issue (K8s, Helm, Ansible, Jenkins) or a product-side issue (application bugs, D2P errors, Java exceptions)
3. **Root-cause analysis** — uses RAG to search relevant infrastructure code and generates a detailed diagnosis with suggested fixes
4. **Actionable output** — step-by-step fix for infra issues, or structured escalation guidance for product issues

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Streamlit Web UI                         │
│                  (app.py — paste log, view results)          │
└──────────────────────────┬──────────────────────────────────┘
                           │
                    ┌──────▼──────┐
                    │  analyze.py  │  ← Orchestrates the pipeline
                    └──────┬──────┘
                           │
          ┌────────────────┼────────────────┐
          │                │                │
   ┌──────▼──────┐ ┌──────▼──────┐ ┌──────▼──────┐
   │  log_parser  │ │  classifier  │ │ root_cause   │
   │  (regex      │ │  (pattern +  │ │ (RAG + LLM)  │
   │   extraction)│ │   heuristic) │ │              │
   └─────────────┘ └─────────────┘ └──────┬──────┘
                                          │
                                   ┌──────▼──────┐
                                   │ vectorstore  │
                                   │ (ChromaDB +  │
                                   │  embeddings) │
                                   └──────┬──────┘
                                          │
                              ┌───────────┴───────────┐
                              │                       │
                    ┌─────────▼────────┐  ┌──────────▼─────────┐
                    │ helix-deploy-    │  │ helix-playbook-     │
                    │ playbooks        │  │ pipelines           │
                    │ (849 YAML files, │  │ (54 Jenkinsfiles)   │
                    │  223 J2 templates)│  │                     │
                    └──────────────────┘  └─────────────────────┘
```

## Classification Logic

The tool categorizes failures using a layered approach:


| Layer | Method                                                  | Confidence  |
| ----- | ------------------------------------------------------- | ----------- |
| 1     | Error type lookup (17 known types)                      | High        |
| 2     | Regex pattern matching (24 infra + 12 product patterns) | High/Medium |
| 3     | Heuristic tie-breaking when both sides match            | Medium      |
| 4     | Fallback to ambiguous                                   | Low         |


**Deployment Team (infra):** ImagePullBackOff, Helm upgrade failures, Ansible unreachable, KUBECONFIG errors, podChecker timeouts, OOMKilled, CrashLoopBackOff, Jenkins timeouts, etc.

**Product Side:** D2P exceptions, NullPointerException, database connection failures, SSO/license errors, application servlet errors, etc.

## Tech Stack


| Component         | Technology                                        | Purpose                                |
| ----------------- | ------------------------------------------------- | -------------------------------------- |
| **LLM**           | Groq (Llama 3.3 70B)                              | Root-cause analysis generation         |
| **Embeddings**    | Sentence Transformers (all-MiniLM-L6-v2)          | Local vector embeddings, zero API cost |
| **Vector Store**  | ChromaDB                                          | Persistent local vector database       |
| **RAG Framework** | Custom (2-pass retrieval with metadata filtering) | Context retrieval from infra repos     |
| **UI**            | Streamlit                                         | Web interface with history and export  |
| **Language**      | Python 3.11+                                      | Core runtime                           |


## Features

- **RAG over real infrastructure code** — indexes 900+ files from Ansible playbooks and Jenkins pipelines
- **Two-pass retrieval** — filtered search by component/file-type + broad semantic search
- **Format-aware chunking** — splits YAML by task boundaries, Jenkinsfiles by stage blocks
- **Metadata-filtered search** — query by component (platform, midtier, smartit), file type, or repo
- **Classification with confidence** — high/medium/low confidence with pattern-match evidence
- **Graceful degradation** — if LLM is unavailable, classification still works
- **Session history** — review past analyses without re-running LLM
- **JSON export** — download reports for integration with ticketing systems
- **100% free inference** — local embeddings + Groq free tier

## Project Structure

```
helix-log-analyzer/
├── config.py              # Central configuration, repo paths, failure patterns
├── run_ingest.py          # One-time script to index repos into ChromaDB
├── analyze.py             # CLI entry point + pipeline orchestration
├── app.py                 # Streamlit web UI
├── requirements.txt
├── .env                   # API keys (not committed)
├── .gitignore
│
├── ingest/
│   ├── repo_loader.py     # File discovery with metadata tagging
│   └── chunker.py         # Format-aware text splitting (YAML, Groovy, Jinja2)
│
├── vectorstore/
│   └── store.py           # ChromaDB indexing + 2-pass retrieval
│
├── analyzer/
│   ├── log_parser.py      # Regex-based log parsing (17 extractors)
│   ├── classifier.py      # Layered classification (deploy-team vs product-side)
│   └── root_cause.py      # RAG chain: retrieve context + LLM analysis
│
├── sample_logs/           # 6 representative failure scenarios
│   ├── helm_image_pull_failure.txt
│   ├── helm_release_conflict.txt
│   ├── ansible_kubeconfig_failure.txt
│   ├── ansible_timeout_podchecke.txt
│   ├── product_d2p_error.txt
│   └── product_sso_error.txt
│
└── chroma_db/             # Persistent vector store (auto-generated)
```

## Setup

### Prerequisites

- Python 3.11+
- Access to the Helix deployment repos (helix-deploy-playbooks, helix-playbook-pipelines)
- Groq API key (free at [https://console.groq.com](https://console.groq.com))

### Installation

```bash
git clone https://github.com/YOUR_USERNAME/helix-log-analyzer.git
cd helix-log-analyzer
python -m venv venv
venv\Scripts\Activate      # Windows
# source venv/bin/activate  # Linux/Mac

pip install -r requirements.txt
```

### Configuration

1. Create `.env` file:

```
GROQ_API_KEY=gsk_your_key_here
```

1. Update repo paths in `config.py`:

```python
REPO_BASE = r"C:\path\to\your\cloned\repos"
```

### Index the Repos (one-time)

```bash
python run_ingest.py
```

### Run the Analyzer

**Web UI:**

```bash
streamlit run app.py
```

**CLI:**

```bash
python analyze.py path/to/failure_log.txt
python analyze.py --sample  # Run all sample logs
```

## Sample Output

### Deployment Team Issue (Helm Image Pull)

- **Classification:** Deployment Team (High Confidence)
- **Root Cause:** Image tag `ars:23.3.04` does not exist in Harbor registry
- **Fix:** Update `platformimagetag` in `devops.yaml` to an existing tag or trigger a Docker build

### Product Side Issue (D2P Failure)

- **Classification:** Product Side (High Confidence)
- **Root Cause:** NullPointerException in D2P FormProcessor during upgrade
- **Escalation:** Collect D2P pod logs, failing form name (HPD:Help Desk), source/target versions

## Future Roadmap

- **Phase 2:** Jira integration — auto-trigger on defect creation, post analysis as comment
- **Phase 3:** Auto-fix + PR generation — generate code fixes and raise PRs with human review
- **Phase 4:** LLMOps observability — prompt versioning, accuracy tracking, cost monitoring

## License

MIT