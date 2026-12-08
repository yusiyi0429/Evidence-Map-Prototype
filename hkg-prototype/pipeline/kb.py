"""Load the YAML knowledge base (vocabulary, sources, claims) and local settings."""
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    """Populate os.environ from .env without overriding variables already set."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.startswith("#") and value:
            os.environ.setdefault(key.strip(), value.strip())


def load_kb() -> dict:
    concepts = yaml.safe_load((ROOT / "claims/concepts.yaml").read_text())["concepts"]
    sources = yaml.safe_load((ROOT / "sources/sources.yaml").read_text())["sources"]
    claims = []
    for path in sorted((ROOT / "claims").glob("*.yaml")):
        if path.name != "concepts.yaml":
            claims += yaml.safe_load(path.read_text())["claims"]
    return {"concepts": concepts, "sources": sources, "claims": claims}
