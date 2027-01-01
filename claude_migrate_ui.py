"""Loopback-only UI for the local migration picker. No third-party dependencies."""

from argparse import Namespace
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import shutil
from tempfile import SpooledTemporaryFile, TemporaryDirectory
from threading import Lock, Thread
import webbrowser
from zipfile import BadZipFile

from claude_migrate import (MAX_INPUT, Picker, clean, entry_id, line, load_inputs, messages,
                            project_docs, render_chat, string, write_skills_bundle)
from migration_formats import DESTINATIONS, SOURCES, destination_catalog
from skill_packages import Skill, pack_skill, safe_parts


ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
ASSET_DIR = Path(__file__).resolve().with_name("ui")
MAX_BODY = 2 * 1024 * 1024
MAX_PREVIEW = 120_000
MAX_INPUT_METADATA = 128 * 1024
PORTABLE_SKILLS = "ai-migration-skills.zip"
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def catalog(picker, demo=False):
    def project_summary(ref, project):
        docs = project_docs(project)
        available = sum(bool(string(doc.get("content"), doc.get("text"))) for doc in docs)
        return {"id": ref, "title": picker.titles[ref], "knowledge": available,
                "missingKnowledge": len(docs) - available,
                "instructions": bool(string(project.get("prompt_template"), project.get("instructions")))}

    skills = picker.args.skill
    names = [item.name for item in skills if isinstance(item, Skill)]
    return {
        "demo": demo,
        "projects": [project_summary(ref, project) for ref, project in picker.projects.items()],
        "chats": [
            {"id": ref, "sourceId": line(entry_id(chat)), "title": picker.titles[ref],
             "summary": line(string(chat.get("summary")))[:420],
             "date": line(string(chat.get("updated_at"), chat.get("created_at")))[:10],
             "messages": len(messages(chat)) if "_pasted_markdown" not in chat else None,
             "project": picker.link[ref][0], "linkNote": picker.link[ref][1]}
            for ref, chat in picker.chats.items()
        ],
        "skills": [
            {"id": f"S{i}", "title": item.name, "file": line(item.filename),
             "description": line(item.description), "files": [line(name) for name in item.files],
             "reviewNonText": item.extra_formats, "duplicate": names.count(item.name) > 1}
            if isinstance(item, Skill) else {"id": f"S{i}", "title": line(item.name)}
            for i, item in enumerate(skills, 1)
        ],
        "source": getattr(picker.args, "source", "claude"),
        "sources": SOURCES,
        "target": getattr(picker.args, "target", "perplexity"),
        "targets": destination_catalog(),
        "notes": picker.notes,
        "attachmentText": picker.args.include_attachment_text,
    }


def preview(picker, ref):
    if not isinstance(ref, str):
        raise ValueError("Invalid preview item.")
    if ref in picker.chats:
        body = render_chat(picker.chats[ref], picker.args.include_attachment_text)
    elif ref in picker.projects:
        project = picker.projects[ref]
        body = neat_project_preview(project)
    elif re.fullmatch(r"S[1-9][0-9]{0,2}", ref):
        i = int(ref[1:]) - 1
        if i >= len(picker.args.skill) or not isinstance(picker.args.skill[i], Skill):
            raise ValueError("Unknown Skill.")
        body = clean(picker.args.skill[i].text)
    else:
        raise ValueError("Unknown preview item.")
    return {"text": body[:MAX_PREVIEW], "truncated": len(body) > MAX_PREVIEW}


def neat_project_preview(project):
    parts = []
    description = string(project.get("description"))
    instructions = string(project.get("prompt_template"), project.get("instructions"))
    if description:
        parts.append("DESCRIPTION\n" + description)
    if instructions:
        parts.append("PROJECT INSTRUCTIONS\n" + instructions)
    docs = project_docs(project)
    if docs:
        parts.append("KNOWLEDGE FILES\n" + "\n".join(
            "- " + line(string(doc.get("filename"), doc.get("name"), "Untitled document")) +
            ("" if string(doc.get("content"), doc.get("text")) else " (text unavailable)")
            for doc in docs
        ))
    return clean("\n\n".join(parts)) or "This project has no description, instructions, or knowledge files in the loaded export."


def build_zip(picker, selection, stream):
    """Validate the browser's selection. Never accept filesystem paths from it."""
    project_refs = selection.get("projects")
    chat_refs = selection.get("chats")
    new_projects = selection.get("newProjects", {})
    skills = selection.get("skills", [])
    continuations = selection.get("continuations", [])
    target = selection.get("target", getattr(picker.args, "target", "perplexity"))
    if (not isinstance(project_refs, list) or not isinstance(chat_refs, dict)
            or not isinstance(new_projects, dict) or not isinstance(skills, list)
            or not isinstance(continuations, list)):
        raise ValueError("Invalid bundle selection.")
    if not isinstance(target, str) or target not in DESTINATIONS:
        raise ValueError("Unknown export destination.")
    if len(new_projects) > 100:
        raise ValueError("At most 100 new projects can be added in one session.")
    job = copy.copy(picker)
    job.args = copy.copy(picker.args)
    job.projects, job.titles = dict(picker.projects), dict(picker.titles)
    for ref, title in new_projects.items():
        if (not re.fullmatch(r"N[1-9][0-9]{0,2}", ref) or not isinstance(title, str)
                or not line(title) or len(title) > 120):
            raise ValueError("Invalid name or ID for a new project.")
        job.projects[ref] = {"name": line(title)}
        job.titles[ref] = line(title)
    if any(not isinstance(ref, str) or ref not in job.projects for ref in project_refs):
        raise ValueError("Unknown project in bundle.")
    if set(new_projects) - set(project_refs):
        raise ValueError("Only included new projects can be exported.")
    if any(ref not in picker.chats or (dest is not None and
           (not isinstance(dest, str) or dest not in project_refs)) for ref, dest in chat_refs.items()):
        raise ValueError("Unknown conversation or excluded destination in bundle.")
    available = {f"S{i}": path for i, path in enumerate(picker.args.skill, 1)}
    if any(not isinstance(ref, str) or ref not in available for ref in skills):
        raise ValueError("Unknown skill file in bundle.")
    if continuations and (not DESTINATIONS[target].continuations or any(
            not isinstance(ref, str) or ref not in chat_refs for ref in continuations)):
        raise ValueError("Continuation threads require included chats in a Perplexity handoff.")
    job.picked = set(project_refs) | chat_refs.keys()
    job.overrides = chat_refs
    job.continuations = set(continuations)
    job.args.skill = [available[ref] for ref in dict.fromkeys(skills)]
    job.args.target = target
    return job.write_bundle(stream)


def build_skills_zip(picker, selection, stream):
    refs = selection.get("skills")
    available = {f"S{i}": item for i, item in enumerate(picker.args.skill, 1)}
    if not isinstance(refs, list) or any(not isinstance(ref, str) or ref not in available for ref in refs):
        raise ValueError("Unknown Skill selection.")
    return write_skills_bundle([available[ref] for ref in dict.fromkeys(refs)], stream)


def browser_intake(stream, length, args):
    """Receive one user-selected batch, in a temporary directory cleaned even on failure."""
    header = stream.read(9)
    if not re.fullmatch(rb"[0-9]{8}\n", header):
        raise ValueError("Invalid input batch header.")
    size = int(header)
    if size > MAX_INPUT_METADATA or size + 9 > length:
        raise ValueError("Invalid input batch metadata size.")
    meta = json.loads(stream.read(size))
    if not isinstance(meta, dict):
        raise ValueError("Invalid input batch metadata.")
    source, target, items = meta.get("source"), meta.get("target"), meta.get("items")
    if (not isinstance(source, str) or source not in SOURCES or not isinstance(target, str)
            or target not in DESTINATIONS or not isinstance(items, list) or not 1 <= len(items) <= 250):
        raise ValueError("Choose valid sources and a supported destination.")
    requested = {"archive": [], "memory": [], "transcript": [], "skill": []}
    remaining = length - size - 9
    batch = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Invalid source item.")
        kind, filename, count = item.get("kind"), item.get("name"), item.get("size")
        if (not isinstance(kind, str) or kind not in requested or not isinstance(filename, str)
                or type(count) is not int or count < 0 or count > remaining
                or safe_parts(filename) != [filename] or len(filename.encode("utf-8")) > 220):
            raise ValueError("Invalid source filename, kind, or size.")
        suffix = Path(filename).suffix.lower()
        extensions = {"archive": {".zip", ".json"}, "memory": {".zip"},
                      "transcript": {".md", ".markdown", ".txt"}, "skill": {".zip", ".skill", ".md"}}
        if suffix not in extensions[kind] or (source == "markdown" and kind == "archive"):
            raise ValueError("File type doesn't match the selected input.")
        if kind == "skill" and count > 64 * 1024 * 1024:
            raise ValueError("A Skills archive must be at most 64 MiB.")
        if kind == "transcript" and count > 20 * 1024 * 1024:
            raise ValueError("A text transcript must be at most 20 MiB.")
        remaining -= count
        batch.append((kind, filename, count))
    if remaining:
        raise ValueError("File lengths do not match the selected inputs.")
    with TemporaryDirectory(prefix="ai-migration-input-") as root:
        for i, (kind, filename, count) in enumerate(batch):
            path = Path(root) / str(i) / filename
            path.parent.mkdir()
            with path.open("xb") as file:
                while count:
                    chunk = stream.read(min(count, 1024 * 1024))
                    if not chunk:
                        raise ValueError("Input stopped before all files were received.")
                    file.write(chunk)
                    count -= len(chunk)
            requested[kind].append(path)
        parsed = Namespace(sources=requested["archive"], project_folder=[], memory=requested["memory"],
                           transcript=requested["transcript"], skill=requested["skill"], source=source,
                           target=target, include_attachment_text=meta.get("includeAttachments") is True,
                           no_browser=getattr(args, "no_browser", False))
        picker = load_inputs(parsed)
        if not (picker.projects or picker.chats or picker.args.skill):
            raise ValueError("No compatible files found. " + " ".join(picker.notes[:4]))
        for field in ("sources", "project_folder", "memory", "transcript"):
            setattr(parsed, field, [])
        return picker


class LocalServer(ThreadingHTTPServer):
    def __init__(self, picker, demo=False):
        self.picker, self.demo = picker, demo
        self.lock = Lock()
        self.revision = 0
        self.token = secrets.token_urlsafe(24)
        super().__init__(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"
        self.url = f"{self.origin}/#{self.token}"


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, fmt, *args):
        # Do not log paths, previews, or selections.
        pass

    def begin(self, status, content_type, length, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if filename is not None:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()

    def reply(self, status, value, content_type="application/json; charset=utf-8"):
        data = (json.dumps(value, ensure_ascii=True).encode("utf-8")
                if content_type.startswith("application/json") else value)
        self.begin(status, content_type, len(data))
        self.wfile.write(data)

    def same_host(self):
        return (self.headers.get_all("Host") == [self.server.host]
                and self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin"))

    def do_GET(self):
        if not self.same_host():
            return self.reply(403, {"error": "Only the launched local address is allowed."})
        if self.path == "/favicon.ico":
            return self.reply(204, b"", "image/x-icon")
        asset = ASSETS.get(self.path)
        if not asset:
            return self.reply(404, {"error": "Not found."})
        try:
            data = (ASSET_DIR / asset[0]).read_bytes()
        except OSError:
            return self.reply(500, {"error": "App files are missing. Extract the full picker ZIP."})
        self.reply(200, data, asset[1])

    def do_POST(self):
        key = self.headers.get("X-Picker-Session", "")
        if (not self.same_host() or self.headers.get("Origin") not in (None, self.server.origin)
                or not key.isascii() or not secrets.compare_digest(key, self.server.token)):
            return self.reply(403, {"error": "Open the session URL printed in your terminal."})
        if self.path not in {"/api/catalog", "/api/preview", "/api/export", "/api/skills", "/api/load"}:
            return self.reply(404, {"error": "Not found."})
        length = self.headers.get("Content-Length", "")
        loading = self.path == "/api/load"
        content_type = "application/octet-stream" if loading else "application/json"
        if (self.headers.get_content_type() != content_type or self.headers.get("Transfer-Encoding")
                or not re.fullmatch(r"[0-9]{1,9}", length)
                or len(self.headers.get_all("Content-Length", [])) != 1):
            return self.reply(400, {"error": "Unexpected content type or invalid request length."})
        if int(length) > (MAX_INPUT if loading else MAX_BODY):
            return self.reply(413, {"error": "Selection too large. Use smaller batches."})
        if loading:
            if not self.server.lock.acquire(blocking=False):
                return self.reply(409, {"error": "Another file operation is running. Try again when it finishes."})
            try:
                self.server.picker = browser_intake(self.rfile, int(length), self.server.picker.args)
                self.server.demo = False
                self.server.revision += 1
                return self.reply(200, self.current_catalog())
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                return
            except (ValueError, OSError, BadZipFile, OverflowError, RuntimeError, NotImplementedError) as error:
                return self.reply(400, {"error": line(str(error)) or "Could not read the selected files."})
            finally:
                self.server.lock.release()
        try:
            data = json.loads(self.rfile.read(int(length)))
            if not isinstance(data, dict):
                raise ValueError("Invalid request.")
        except (ValueError, OSError, RecursionError):
            return self.reply(400, {"error": "Invalid JSON request."})
        try:
            with self.server.lock:
                if self.path == "/api/catalog":
                    return self.reply(200, self.current_catalog())
                if data.get("revision", 0) != self.server.revision:
                    return self.reply(409, {"error": "The input batch changed in another tab. Reload before continuing."})
                picker = self.server.picker
                if self.path == "/api/preview":
                    return self.reply(200, preview(picker, data.get("id")))
                with SpooledTemporaryFile(max_size=8 * 1024 * 1024) as output:
                    if self.path == "/api/skills":
                        build_skills_zip(picker, data, output)
                        name = PORTABLE_SKILLS
                    else:
                        build_zip(picker, data, output)
                        name = DESTINATIONS[data.get("target", getattr(picker.args, "target", "perplexity"))].filename
                    size = output.tell()
                    output.seek(0)
                    self.begin(200, "application/zip", size, filename=name)
                    shutil.copyfileobj(output, self.wfile, length=1024 * 1024)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except (ValueError, OSError, BadZipFile, RuntimeError, NotImplementedError) as error:
            self.reply(400, {"error": line(str(error)) or "The picker could not complete this request."})


    def current_catalog(self):
        return {**catalog(self.server.picker, self.server.demo), "revision": self.server.revision}


def serve(picker, demo=False):
    with LocalServer(picker, demo) as server:
        print(f"Claude Migration Picker: {len(picker.projects)} project(s), {len(picker.chats)} conversation(s).")
        print(f"Open this local session URL: {server.url}\nPress Ctrl+C to stop.", flush=True)
        if not picker.args.no_browser:
            Thread(target=webbrowser.open, args=(server.url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nPicker stopped. Your input files were not changed.")
    return 0


def demo_picker(args):
    args = copy.copy(args)
    projects = [
        {"uuid": "demo-research", "name": "Field Notes",
         "description": "A fictional research project for testing a migration.",
         "instructions": "Keep assumptions separate from observations.",
         "docs": [{"filename": "Research brief", "content": "Fictional material for the picker demo."}]},
        {"uuid": "demo-studio", "name": "Studio Planning", "description": "Fictional notes for the studio."},
        {"uuid": "demo-library", "name": "Reading Library", "description": "A project with no recorded chats."},
    ]
    examples = [
        ("Brief and open questions", "Confirm the scope and outstanding decisions.", "demo-research"),
        ("Interview synthesis", "Summarize recurring themes across draft notes.", "demo-research"),
        ("August planning notes", "Priorities for the next sprint.", "demo-studio"),
        ("Draft outline", "An outline for the project recap.", None),
        ("Design handoff checklist", "List assets and decisions to retain.", None),
        ("Draft outline", "An older outline using the same title.", None),
        ("Budget assumptions", "A standalone discussion about planning numbers.", None),
        ("Reading list", "Books and articles to transfer as references.", None),
    ]
    chats = [
        {"uuid": f"8a9faf01-7c14-4bb9-985c-{i:012d}", "name": title, "summary": summary,
         "project_uuid": project, "updated_at": f"2026-08-{24-i:02d}T12:00:00Z",
         "chat_messages": [{"sender": "human", "text": f"Can you help me with {title.lower()}?"},
                           {"sender": "assistant", "text": summary + "\n\nThis is a fictional example transcript."}]}
        for i, (title, summary, project) in enumerate(examples, 1)
    ]
    args.skill = [
        pack_skill("meeting-to-actions.skill", {
            "SKILL.md": b'---\nname: meeting-to-actions\ndescription: Turn meeting notes into decisions, owners, and next actions.\n---\n\n# Meeting to actions\n\nList decisions and open questions separately. Only assign owners or dates if the notes name them.\n',
            "references/action-log.md": b"# Action log template\n\n- Decision\n- Owner, if stated\n- Next action\n",
        }),
        pack_skill("research-brief.skill", {
            "SKILL.md": b'---\nname: research-brief\ndescription: Summarize findings and supporting evidence for a research handoff.\n---\n\n# Research brief\n\nSeparate sources, findings, and open questions. Flag uncertainty instead of filling gaps.\n',
            "references/evidence-checklist.md": b"# Evidence checklist\n\n- Is each claim supported?\n- Are caveats clearly stated?\n",
        }),
    ]
    return Picker(projects, chats, [], args)
