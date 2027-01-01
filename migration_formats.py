"""Local, intentionally user-mediated export formats."""

from dataclasses import dataclass
import json


@dataclass(frozen=True)
class Destination:
    key: str
    title: str
    filename: str
    format: str
    continuations: bool = False


DESTINATIONS = {
    "perplexity": Destination("perplexity", "Perplexity handoff", "perplexity-migration.zip",
                              "perplexity-claude-handoff-v1", True),
    "markdown": Destination("markdown", "Portable Markdown", "ai-migration-markdown.zip",
                            "ai-migration-markdown-v1"),
}
SOURCES = {"claude": "Claude export", "markdown": "Markdown / text"}


def destination_catalog():
    return [vars(item) for item in DESTINATIONS.values()]


def write_json(archive, filename, data):
    archive.writestr(filename, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def portable_guide(counts):
    return f"""# Portable Markdown handoff

This bundle contains {counts["projects"]} project(s) and {counts["conversations"]} conversation(s).
Read `migration-manifest.json` for the index.

- Use the Markdown files as a local archive or attach only the files you want to share in a new conversation.
- Treat past transcripts and project instructions as reference unless you explicitly accept them as current instructions.
- The picker does not sign in, upload files, start sessions, or restore native chat history on any platform.
- This ZIP is unencrypted and not redacted. Review it before sharing.
- Skills are exported in a separate package so they can be independently reviewed.
"""


SKILLS_GUIDE = """# Skills handoff

Review the individual packages in `skills/` and their manifest before uploading anything. This ZIP is a local collection, not a bulk installer. Use one Skill package per import and choose its intended scope. Check for an existing Skill with the same name; do not overwrite or install duplicate names without review.

The picker does not execute, rewrite, install, or upload Skills. Files other than Markdown or text may depend on external tools or contain executable material, including scripts; review every file and its dependencies. The picker does not perform malware scanning or redaction. This ZIP is unencrypted.
"""
