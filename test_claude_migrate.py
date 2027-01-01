import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import claude_migrate as app


APP = Path(__file__).with_name("claude_migrate.py")


def archive(path, entries):
    with ZipFile(path, "w") as z:
        for name, value in entries.items():
            z.writestr(name, json.dumps(value) if isinstance(value, (list, dict)) else value)


def chat(cid, name, text, **fields):
    return {"uuid": cid, "name": name, "chat_messages": [{"sender": "human", "text": text}], **fields}


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "handoff.zip"

    def cli(self, commands, *args):
        return subprocess.run([sys.executable, str(APP), *map(str, args), "--output", str(self.output)],
                              input=commands, capture_output=True, text=True, timeout=12)

    def split_export(self):
        archive(self.root / "projects-000.zip", {
            "export/projects/proj-a.json": {"uuid": "proj-a", "name": "Atlas", "description": "Project description",
                                           "prompt_template": "Use release notes.",
                                           "docs": [{"filename": "../design.md", "content": "Design rules"},
                                                    {"filename": "binary.png"}]},
            "projects/proj-b.json": {"uuid": "proj-b", "name": "Beacon", "prompt_template": "PRIVATE-OTHER-PROJECT"},
        })
        archive(self.root / "conversations-000.zip", {"conversations.json": [
            chat("c1", "Roadmap", "Chosen context", updated_at="2026-12-19T13:00:00Z"),
            chat("c2", "Other", "UNSELECTED-PRIVATE", updated_at="2026-12-18T13:00:00Z"),
        ], "users.json": {"email": "NOT-IN-BUNDLE"}})
        (self.root / "manifest.json").write_text(json.dumps({"data_files": [
            {"filename": "conversations-000.zip", "export_url": "https://example.invalid/signed-secret"},
            {"filename": "conversations-001.zip"}, {"filename": "light_metadata-000.zip"},
        ]}), encoding="utf-8")

    def test_split_export_manual_assignment_only_selected_material(self):
        self.split_export()
        result = self.cli("c road\nfind Chosen context\nview C1\nto P1 C1\nreview\nsave\ny\n", self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Manifest lists missing ZIP parts: conversations-001.zip", result.stdout)
        self.assertNotIn("signed-secret", result.stdout)
        self.assertIn("no confirmed project", result.stdout)
        self.assertIn("Roadmap -> Atlas", result.stdout)
        with ZipFile(self.output) as z:
            self.assertNotIn("continuation-plan.json", z.namelist())
            manifest = json.loads(z.read("migration-manifest.json"))
            self.assertEqual([p["title"] for p in manifest["projects"]], ["Atlas"])
            self.assertEqual([c["title"] for c in manifest["conversations"]], ["Roadmap"])
            proj, conv = manifest["projects"][0], manifest["conversations"][0]
            self.assertEqual(conv["project_id"], proj["id"])
            self.assertIn(b"Chosen context", z.read(conv["transcript"]))
            self.assertIn(b"Use release notes.", z.read(proj["instructions"]))
            self.assertIn(b"Design rules", z.read(proj["knowledge"][0]))
            self.assertEqual(proj["knowledge_without_text"], ["binary.png"])
            self.assertFalse(any(".." in name.split("/") for name in z.namelist()))
            all_data = b"".join(z.read(name) for name in z.namelist())
            for unwanted in (b"UNSELECTED-PRIVATE", b"PRIVATE-OTHER-PROJECT", b"NOT-IN-BUNDLE", b"signed-secret"):
                self.assertNotIn(unwanted, all_data)

    def test_cli_continuation_plan_only_contains_opted_in_project_chats(self):
        self.split_export()
        result = self.cli("continue C1\nto P1 C1 C2\ncontinue C1 C2\ncontext-only C2\nreview\nsave\ny\n", self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Include these chats in a Perplexity handoff", result.stdout)
        self.assertIn("Roadmap -> Atlas [continuation requested]", result.stdout)
        self.assertNotIn("Other -> Atlas [continuation requested]", result.stdout)
        with ZipFile(self.output) as bundle:
            entries = json.loads(bundle.read("migration-manifest.json"))["conversations"]
            plan = json.loads(bundle.read("continuation-plan.json"))
            self.assertEqual(plan["format"], "perplexity-claude-continuation-v1")
            self.assertEqual(len(entries), 2)
            self.assertEqual(plan["sessions"], [{
                "conversation_id": "C1", "source_key": "claude:c1", "title": "Roadmap",
                "project_id": "P1", "transcript": entries[0]["transcript"],
                "project_transcript": "conversations/c1-roadmap.md",
            }])
            self.assertIn(b"Optional: create continuation threads", bundle.read("START-HERE.md"))

    def test_cli_keeps_standalone_continuation_but_clears_dropped_chat(self):
        self.split_export()
        result = self.cli("to P1 C1 C2\ncontinue C1 C2\nto none C1\ndrop P1 C2\nsave\ny\n", self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cleared 1 continuation request", result.stdout)
        with ZipFile(self.output) as bundle:
            plan = json.loads(bundle.read("continuation-plan.json"))
            self.assertEqual(plan["format"], "perplexity-claude-continuation-v2")
            self.assertEqual(len(plan["sessions"]), 1)
            self.assertIsNone(plan["sessions"][0]["project_id"])
            self.assertNotIn("project_transcript", plan["sessions"][0])
            self.assertEqual(len(json.loads(bundle.read("migration-manifest.json"))["conversations"]), 1)

    def test_manual_transcript_key_is_stable_without_a_claude_id(self):
        record = {"title": "Saved chat", "_pasted_markdown": "Message text"}
        key = app.continuation_source_key(record)
        self.assertRegex(key, r"^transcript-sha256:[0-9a-f]{64}$")
        self.assertEqual(key, app.continuation_source_key(dict(record)))
        self.assertNotEqual(key, app.continuation_source_key({**record, "_pasted_markdown": "Edited text"}))

    def test_single_zip_links_and_standalone_override(self):
        src = self.root / "legacy.zip"
        archive(src, {"outer/projects.json": [{"uuid": "p", "name": "Atlas"}], "outer/conversations.json": [
            chat("a", "Found linked", "a body", project_uuid="p", updated_at="2026-01-03T00:00:00Z"),
            chat("b", "Also linked", "b body", project={"uuid": "p"}, updated_at="2026-01-02T00:00:00Z"),
            chat("c", "Unlinked", "c body", updated_at="2026-01-01T00:00:00Z"),
        ]})
        result = self.cli("linked P1\nadd-linked P1\nto none C2\nsave\ny\n", src)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 explicitly linked", result.stdout)
        with ZipFile(self.output) as z:
            records = json.loads(z.read("migration-manifest.json"))["conversations"]
            self.assertEqual([(r["title"], r["project_id"]) for r in records], [("Found linked", "P1"), ("Also linked", None)])
            self.assertTrue(records[1]["transcript"].startswith("standalone/"))

    def test_conflicting_links_not_guessed(self):
        projects = {"P1": {"uuid": "p"}, "P2": {"uuid": "q", "conversation_ids": ["a"]}}
        self.assertEqual(app.original_link(projects, chat("a", "", "", project_uuid="p")),
                         (None, "conflicting project links"))

    def test_active_branch_and_internal_blocks(self):
        root = {"uuid": "root", "parent_message_uuid": next(r for r in app.ROOTS if r and "4000" in r),
                "sender": "human", "text": "prompt"}
        old = {"uuid": "old", "parent_message_uuid": "root", "sender": "assistant", "created_at": "2026-01-01T00:00:00Z",
               "content": [{"type": "thinking", "thinking": "NOT-OUTPUT"}, {"type": "text", "text": "earlier answer"}]}
        new = {"uuid": "new", "parent_message_uuid": "root", "sender": "assistant", "created_at": "2026-02-01T00:00:00Z",
               "content": [{"type": "text", "text": "new answer"}]}
        hidden = {"uuid": "hidden", "parent_message_uuid": "new", "sender": "assistant", "created_at": "2026-02-02T00:00:00Z",
                  "text": "DO-NOT-USE-FALLBACK", "content": [{"type": "injected_prompt_block", "prompt": "INTERNAL"}]}
        record = {"chat_messages": [hidden, new, old, root]}
        latest = app.render_chat(record, False)
        self.assertIn("new answer", latest)
        self.assertIn("newest final message", latest)
        for hidden_text in ("earlier answer", "DO-NOT-USE-FALLBACK", "INTERNAL"):
            self.assertNotIn(hidden_text, latest)
        active = app.render_chat({**record, "current_leaf_message_uuid": "old"}, False)
        self.assertIn("earlier answer", active)
        self.assertNotIn("NOT-OUTPUT", active)
        self.assertNotIn("new answer", active)

    def test_malformed_branch_and_attachment_excerpt_switch(self):
        record = {"chat_messages": [{"uuid": "a", "parent_message_uuid": "a", "text": "visible prompt", "sender": "user",
                                    "attachments": [{"file_name": "brief.txt", "extracted_content": "EXCERPT"}]}]}
        off = app.render_chat(record, False)
        self.assertIn("incomplete or invalid", off)
        self.assertIn("visible prompt", off)
        self.assertIn("brief.txt", off)
        self.assertNotIn("EXCERPT", off)
        self.assertIn("EXCERPT", app.render_chat(record, True))

    def test_manual_transcript_and_explicit_skill_wrapped(self):
        transcript = self.root / "notes.md"
        transcript.write_text("This chat was pasted manually.", encoding="utf-8")
        skill = self.root / "release.zip"
        archive(skill, {"release/SKILL.md": "---\nname: release\ndescription: Help with releases.\n---\n", "release/references/example.md": "Rules"})
        result = self.cli("add C1\nsave\ny\n", "--transcript", transcript, "--skill", skill)
        self.assertEqual(result.returncode, 0, result.stderr)
        with ZipFile(self.output) as z:
            manifest = json.loads(z.read("migration-manifest.json"))
            self.assertIn(b"pasted manually", z.read(manifest["conversations"][0]["transcript"]))
            with ZipFile(io.BytesIO(z.read(manifest["skills"][0]["path"]))) as nested:
                self.assertEqual(set(nested.namelist()), {"SKILL.md", "references/example.md"})

    def test_unsafe_skill_archive_is_refused_before_creating_output(self):
        skill = self.root / "unsafe.zip"
        archive(skill, {"release/SKILL.md": "Body", "release/../outside.txt": "Outside"})
        result = self.cli("save\ny\nquit\n", "--skill", skill)
        self.assertIn("unsafe or duplicate paths", result.stderr)
        self.assertFalse(self.output.exists())

    def test_no_overwrite_and_no_save_on_decline(self):
        transcript = self.root / "notes.txt"
        transcript.write_text("text", encoding="utf-8")
        result = self.cli("add C1\nsave\nn\nquit\n", "--transcript", transcript)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.output.exists())
        self.output.write_bytes(b"first bundle")
        result = self.cli("add C1\nsave\ny\nquit\n", "--transcript", transcript)
        self.assertIn("Nothing was overwritten", result.stdout)
        self.assertEqual(self.output.read_bytes(), b"first bundle")

    def test_manifest_only_explains_next_step(self):
        src = self.root / "manifest.json"
        src.write_text(json.dumps({"data_files": [{"filename": "projects-000.zip"}]}), encoding="utf-8")
        result = self.cli("", src)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Manifest lists missing ZIP parts: projects-000.zip", result.stderr)
        self.assertIn("not only Claude's download manifest", result.stderr)

    def test_overlapping_parts_and_unpacked_projects(self):
        sub = self.root / "projects"
        sub.mkdir()
        (sub / "p.json").write_text(json.dumps({"name": "Atlas"}), encoding="utf-8")
        for i in range(2):
            archive(self.root / f"conversations-00{i}.zip", {"conversations.json": [
                chat("same", "Example", "content", project_id="p"),
                chat(f"part-{i}", f"Part {i}", "part"),
            ]})
        projects, chats, notes = app.load_export([self.root])
        self.assertEqual(notes, [])
        self.assertEqual(len(chats), 3)
        self.assertEqual(app.entry_id(projects[0]), "p")

    def test_project_folder_matching_reported_path_works_positionally(self):
        project = self.root / "handoffs" / "claude-memory-demo" / "projects" / "Studio & Fieldwork"
        (project / "conversations").mkdir(parents=True)
        (project / "skills").mkdir()
        inputs = {"memory.md": "Project summary.", "PROJECT_INSTRUCTIONS.md": "Standing instructions.",
                  "conversations/Field plan.md": "Selected conversation.",
                  "conversations/Not selected.txt": "OTHER CONVERSATION",
                  ".env.txt": "HIDDEN INPUT", "skills/SKILL.md": "NESTED SKILL",
                  "secrets.txt": "SECRET FILE", "raw.json": "UNSUPPORTED FILE"}
        for path, body in inputs.items():
            (project / path).write_text(body, encoding="utf-8")
        outside = self.root / "outside.md"
        outside.write_text("OUTSIDE FOLDER", encoding="utf-8")
        try:
            (project / "outside-link.md").symlink_to(outside)
        except OSError as error:
            if getattr(error, "winerror", None) != 1314:
                raise
        # Match a positional invocation with spaces, an ampersand, and a trailing slash.
        result = self.cli("linked P1\nadd P1 C1\nsave\ny\n", str(project) + "/")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Studio & Fieldwork", result.stdout)
        self.assertIn("1 reference file(s), 2 transcript file(s)", result.stdout)
        for path, body in inputs.items():
            self.assertEqual((project / path).read_bytes(), body.encode("utf-8"))
        self.assertEqual(outside.read_bytes(), b"OUTSIDE FOLDER")
        with ZipFile(self.output) as z:
            manifest = json.loads(z.read("migration-manifest.json"))
            record, transcript = manifest["projects"][0], manifest["conversations"][0]
            self.assertEqual(record["title"], "Studio & Fieldwork")
            self.assertEqual(transcript["project_id"], record["id"])
            self.assertIn(b"Project summary.", z.read(record["knowledge"][0]))
            self.assertIn(b"Standing instructions.", z.read(record["instructions"]))
            self.assertIn(b"Selected conversation.", z.read(transcript["transcript"]))
            all_data = b"".join(z.read(name) for name in z.namelist())
            for unwanted in (b"OTHER CONVERSATION", b"HIDDEN INPUT", b"NESTED SKILL", b"SECRET FILE",
                             b"OUTSIDE FOLDER", b"UNSUPPORTED FILE", str(self.root).encode()):
                self.assertNotIn(unwanted, all_data)

    def test_explicit_folder_keeps_ambiguous_instructions_as_references(self):
        project = self.root / "Misc"
        project.mkdir()
        (project / "instructions.md").write_text("First set.", encoding="utf-8")
        (project / "project instructions.txt").write_text("Second set.", encoding="utf-8")
        (project / "notes.md").write_text("Useful summary.", encoding="utf-8")
        result = self.cli("add P1\nsave\ny\n", "--project-folder", project)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Multiple instructions files found", result.stdout)
        self.assertIn("No transcript files recognized", result.stdout)
        with ZipFile(self.output) as z:
            manifest = json.loads(z.read("migration-manifest.json"))
            self.assertNotIn("instructions", manifest["projects"][0])
            self.assertEqual(len(manifest["projects"][0]["knowledge"]), 3)
            self.assertEqual(manifest["conversations"], [])

    def test_manual_transcript_assigns_to_a_project_folder(self):
        project = self.root / "Misc"
        project.mkdir()
        (project / "summary.txt").write_text("Useful summary.", encoding="utf-8")
        pasted = self.root / "Copied thread.md"
        pasted.write_text("The transcript.", encoding="utf-8")
        result = self.cli("to P1 C1\nsave\ny\n", "--project-folder", project, "--transcript", pasted)
        self.assertEqual(result.returncode, 0, result.stderr)
        with ZipFile(self.output) as z:
            manifest = json.loads(z.read("migration-manifest.json"))
            self.assertEqual(manifest["conversations"][0]["project_id"], manifest["projects"][0]["id"])

    def test_export_folder_with_handoff_marker_still_prefers_export(self):
        self.split_export()
        (self.root / "HANDOFF.md").write_text("A note next to the ZIPs, not an actual project.", encoding="utf-8")
        result = self.cli("add P1\nsave\ny\n", self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        with ZipFile(self.output) as z:
            manifest = json.loads(z.read("migration-manifest.json"))
            self.assertEqual(manifest["projects"][0]["title"], "Atlas")


if __name__ == "__main__":
    unittest.main()
