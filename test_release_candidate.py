from argparse import Namespace
import http.client
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import claude_migrate as app
from claude_migrate_ui import LocalServer, browser_intake, build_skills_zip, build_zip, catalog, preview
from skill_packages import load_skills, skill_archive


ROOT = Path(__file__).resolve().parent


def skill_text(name):
    return f'---\nname: {name}\ndescription: "Synthetic test capability."\n---\n# Instructions\n'


def bundle(files):
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        for key, value in files.items():
            archive.writestr(key, value)
    return output.getvalue()


def request_batch(items, target="perplexity", source="claude"):
    meta = json.dumps({"source": source, "target": target, "items": [
        {"kind": kind, "name": name, "size": len(data)} for kind, name, data in items
    ]}).encode()
    return f"{len(meta):08d}\n".encode() + meta + b"".join(data for _, _, data in items)


class ReleaseCandidateTests(unittest.TestCase):
    def setUp(self):
        self.options = Namespace(no_browser=True, include_attachment_text=False, skill=[])
        self.picker = app.Picker([], [], [], self.options)

    def test_batch_of_claude_skill_packages_with_references(self):
        reference = b"fictional reference"
        export = bundle({
            "bundle/first.skill": bundle({"first/SKILL.md": skill_text("first"),
                                          "first/references/example.md": reference}),
            "second.skill": bundle({"second/SKILL.md": skill_text("second")}),
            "__MACOSX/._second.skill": b"Ignored metadata",
        })
        body = request_batch([("skill", "skills.zip", export)])
        loaded = browser_intake(io.BytesIO(body), len(body), self.options)
        cards = catalog(loaded)["skills"]
        self.assertEqual([x["title"] for x in cards], ["first", "second"])
        self.assertIn("Instructions", preview(loaded, "S1")["text"])
        with io.BytesIO() as output:
            index = build_skills_zip(loaded, {"skills": ["S1"]}, output)
            with ZipFile(output) as archive:
                self.assertEqual(archive.testzip(), None)
                self.assertEqual(index, json.loads(archive.read("skills-manifest.json")))
                self.assertNotIn("migration-manifest.json", archive.namelist())
                with ZipFile(io.BytesIO(archive.read(index["skills"][0]["path"]))) as skill:
                    self.assertEqual(skill.read("references/example.md"), reference)
                    self.assertIn("SKILL.md", skill.namelist())
                self.assertNotIn("second", str(index["skills"]))

    def test_distinguishes_duplicate_non_text_and_skill_folder(self):
        archive = bundle({"example/SKILL.md": skill_text("example"),
                          "example/scripts/test.sh": "not executed"})
        with TemporaryDirectory() as root:
            path = Path(root) / "plain"
            path.mkdir()
            (path / "SKILL.md").write_text(skill_text("example"), encoding="utf-8")
            self.options.skill = skill_archive("example.skill", archive) + load_skills([path])
        first, second = catalog(self.picker)["skills"]
        self.assertTrue(first["duplicate"] and second["duplicate"])
        self.assertTrue(first["reviewNonText"])
        self.assertFalse(second["reviewNonText"])
        with io.BytesIO() as dest, self.assertRaisesRegex(ValueError, "only one package"):
            build_skills_zip(self.picker, {"skills": ["S1", "S2"]}, dest)

    def test_rejects_bad_metadata_nested_archive_and_path_collisions(self):
        for bad in (
            bundle({"example/SKILL.md": "# No metadata"}),
            bundle({"example/SKILL.md": skill_text("example"), "example/../escape.md": "x"}),
            bundle({"example/SKILL.md": skill_text("example"), "example/CON.txt": "x"}),
            bundle({"example/SKILL.md": skill_text("example"), "example/README.md": "x", "example/readme.md": "x"}),
            bundle({"example/SKILL.md": skill_text("example"), "example/file": "x", "example/FILE/child.md": "x"}),
            bundle({"inner.skill": bundle({"extra.skill": bundle({"SKILL.md": skill_text("example")})})}),
        ):
            with self.subTest(bad=bad[:12]), self.assertRaises(ValueError):
                skill_archive("bad.zip", bad)

    def test_skill_batch_unpacked_limit(self):
        data = bundle({"first.skill": bundle({"SKILL.md": skill_text("first")}),
                       "second.skill": bundle({"SKILL.md": skill_text("second"), "extra.txt": "x" * 2500})})
        with patch("skill_packages.MAX_SKILL_BATCH", 1900), self.assertRaises(ValueError):
            skill_archive("skills.zip", data)

    def test_memory_zip_finds_projects_and_explicit_transcripts(self):
        backup = bundle({"memory.md": "Shared context", "wrap/projects/Atlas/INSTRUCTIONS.md": "Use plain language.",
                         "wrap/projects/Atlas/notes.md": "Context for Atlas",
                         "wrap/projects/Atlas/chats/debug.md": "A saved conversation",
                         "wrap/projects/Atlas/credentials.txt": "NOT INCLUDED"})
        body = request_batch([("memory", "backup.zip", backup)])
        loaded = browser_intake(io.BytesIO(body), len(body), self.options)
        self.assertEqual(len(loaded.projects), 2)
        self.assertEqual(len(loaded.chats), 1)
        record = catalog(loaded)
        self.assertEqual(record["projects"][0]["title"], "Atlas")
        self.assertEqual(record["projects"][0]["knowledge"], 1)
        self.assertEqual(record["chats"][0]["project"], "P1")
        self.assertIn("Use plain language", preview(loaded, "P1")["text"])
        self.assertTrue(record["projects"][1]["knowledge"])

    def test_portable_bundle_reopens_with_same_groups_and_text(self):
        self.picker = app.Picker(
            [{"uuid": "p", "name": "Fictional work", "description": "Work summary",
              "docs": [{"filename": "FAQ [internal]", "content": "Item description"},
                       {"filename": "Not exported.pdf"}]}],
            [{"uuid": "1", "title": "First", "project_uuid": "p", "chat_messages": [{"sender": "human", "text": "Question"}]},
             {"title": "A portable note", "_pasted_markdown": "Independent"}], [], self.options)
        selected = {"projects": ["P1"], "chats": {"C1": "P1", "C2": None}, "target": "markdown"}
        with io.BytesIO() as output:
            index = build_zip(self.picker, selected, output)
            self.assertEqual(index["format"], "ai-migration-markdown-v1")
            payload = output.getvalue()
            with ZipFile(output) as archive:
                self.assertNotIn("continuation-plan.json", archive.namelist())
                refs = {item["title"]: archive.read(item["transcript"]).decode() for item in index["conversations"]}
        body = request_batch([("memory", "backup.zip", payload)], target="perplexity", source="markdown")
        loaded = browser_intake(io.BytesIO(body), len(body), self.options)
        self.assertEqual(loaded.titles["P1"], "Fictional work")
        self.assertEqual(app.project_docs(loaded.projects["P1"]), app.project_docs(self.picker.projects["P1"]))
        for ref, chat in loaded.chats.items():
            self.assertEqual(preview(loaded, ref)["text"], refs[chat["title"]])
            self.assertEqual(loaded.link[ref][0], "P1" if chat["title"] == "First" else None)
        with io.BytesIO() as output, self.assertRaisesRegex(ValueError, "Perplexity handoff"):
            build_zip(self.picker, {**selected, "continuations": ["C1"]}, output)

    def test_browser_intake_denies_parent_paths_and_truncated_body(self):
        body = request_batch([("transcript", "../note.md", b"sample")], source="markdown")
        with self.assertRaises(ValueError):
            browser_intake(io.BytesIO(body), len(body), self.options)
        body = request_batch([("transcript", "note.md", b"sample")], source="markdown")
        with self.assertRaisesRegex(ValueError, "before all files"):
            browser_intake(io.BytesIO(body[:-1]), len(body), self.options)

    def test_export_uses_combined_size_budget(self):
        with TemporaryDirectory() as temporary, patch("claude_migrate.MAX_INPUT", 70):
            first = Path(temporary) / "conversations-000.zip"
            second = Path(temporary) / "conversations-001.zip"
            first.write_bytes(bundle({"conversations.json": json.dumps([{"chat_messages": [], "name": "A" * 16}])}))
            second.write_bytes(bundle({"conversations.json": json.dumps([{"chat_messages": [], "name": "B" * 16}])}))
            with self.assertRaises(OverflowError):
                app.load_export([first, second])

    def test_handoff_output_skips_partial_bundle_on_size_error(self):
        with TemporaryDirectory() as temporary, patch("claude_migrate.MAX_INPUT", 30):
            self.options.output = Path(temporary) / "handoff.zip"
            picker = app.Picker([], [{"title": "Synthetic", "_pasted_markdown": "long text " * 10}], [], self.options)
            picker.picked.add("C1")
            with self.assertRaisesRegex(ValueError, "Export smaller batches"):
                picker.write()
            self.assertFalse(self.options.output.exists())

    def test_browser_load_rejects_stale_tabs_and_preserves_catalog_on_failure(self):
        with LocalServer(self.picker) as server:
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
            worker.start()

            def send(endpoint, payload, kind="application/json", token=True):
                headers = {"Content-Type": kind, "Origin": server.origin}
                if token:
                    headers["X-Picker-Session"] = server.token
                conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                try:
                    conn.request("POST", "/api/" + endpoint, payload, headers)
                    result = conn.getresponse()
                    return result.status, result.read()
                finally:
                    conn.close()
            try:
                body = request_batch([("transcript", "a.md", b"Fictional note")], source="markdown")
                self.assertEqual(send("load", body, "application/octet-stream", token=False)[0], 403)
                status, result = send("load", body, "application/octet-stream")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(result)["revision"], 1)
                self.assertEqual(send("preview", '{"id":"C1","revision":0}')[0], 409)
                self.assertEqual(send("load", b"malformed", "application/octet-stream")[0], 400)
                status, payload = send("preview", '{"id":"C1","revision":1}')
                self.assertEqual(status, 200)
                self.assertIn(b"Fictional note", payload)
            finally:
                server.shutdown()
                worker.join(2)


if __name__ == "__main__":
    unittest.main()
