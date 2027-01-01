from argparse import Namespace
import http.client
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from zipfile import ZipFile

from claude_migrate_ui import LocalServer, build_zip, catalog, demo_picker, preview


class BrowserPickerTests(unittest.TestCase):
    def setUp(self):
        self.args = Namespace(skill=[], include_attachment_text=False, no_browser=True)
        self.picker = demo_picker(self.args)

    def test_catalog_records_links_without_manually_grouping_other_chats(self):
        data = catalog(self.picker, demo=True)
        self.assertTrue(data["demo"])
        self.assertEqual(len(data["projects"]), 3)
        self.assertEqual(len(data["chats"]), 8)
        self.assertEqual([x["project"] for x in data["chats"][:4]], ["P1", "P1", "P3", None])
        self.assertEqual(data["chats"][3]["linkNote"], "no project link in export")
        self.assertNotIn("fictional example transcript", json.dumps(data))
        self.assertEqual([skill["title"] for skill in data["skills"]], ["meeting-to-actions", "research-brief"])
        self.assertIn("references/action-log.md", data["skills"][0]["files"])
        self.assertEqual(self.args.skill, [])

    def test_project_and_transcript_previews_are_on_demand(self):
        self.assertIn("DESCRIPTION", preview(self.picker, "P1")["text"])
        self.assertIn("fictional example transcript", preview(self.picker, "C1")["text"])
        with self.assertRaises(ValueError):
            preview(self.picker, "../README.md")

    def test_zip_contains_only_chosen_chats_with_explicit_assignments(self):
        selection = {"projects": ["P1", "N1"], "chats": {"C1": None, "C4": "P1", "C5": "N1"},
                     "newProjects": {"N1": "A new local project"}}
        with io.BytesIO() as output:
            index = build_zip(self.picker, selection, output)
            with ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(json.loads(archive.read("migration-manifest.json")), index)
                self.assertEqual(index["format"], "perplexity-claude-handoff-v1")
                self.assertEqual([chat["project_id"] for chat in index["conversations"]], [None, "P1", "N1"])
                self.assertTrue(index["conversations"][0]["transcript"].startswith("standalone/"))
                self.assertNotIn("Budget assumptions", json.dumps(index))
                self.assertIn("fictional example transcript", archive.read(index["conversations"][1]["transcript"]).decode())
                guide = archive.read("START-HERE.md").decode()
                self.assertIn("Uploading the ZIP is a separate action", guide)
                self.assertIn("skip and report those instead of editing existing Projects", guide)
        self.assertFalse(self.picker.picked)
        self.assertNotIn("N1", self.picker.projects)

    def test_can_intentionally_export_context_only(self):
        with io.BytesIO() as output:
            index = build_zip(self.picker, {"projects": ["P1"], "chats": {}}, output)
            self.assertEqual(len(index["projects"]), 1)
            self.assertFalse(index["conversations"])
            self.assertTrue(index["projects"][0]["knowledge"])

    def test_ui_zip_plan_is_optional_and_accepts_explicitly_assigned_chats(self):
        selection = {"projects": ["P1"], "chats": {"C1": "P1", "C4": "P1", "C8": None}}
        for requested in ([], ["C4", "C4"]):
            with self.subTest(requested=requested), io.BytesIO() as output:
                index = build_zip(self.picker, {**selection, "continuations": requested}, output)
                self.assertEqual(len(index["conversations"]), 3)
                with ZipFile(output) as bundle:
                    if not requested:
                        self.assertNotIn("continuation-plan.json", bundle.namelist())
                        continue
                    plan = json.loads(bundle.read("continuation-plan.json"))
                    self.assertEqual(len(plan["sessions"]), 1)
                    item = plan["sessions"][0]
                    self.assertEqual(item["conversation_id"], "C4")
                    self.assertEqual(item["project_id"], "P1")
                    self.assertEqual(item["project_transcript"], "conversations/c4-draft-outline.md")
                    self.assertIn(item["transcript"], bundle.namelist())
        self.assertFalse(self.picker.continuations)

    def test_ui_rejects_unknown_or_unselected_continuations(self):
        selection = {"projects": ["P1"], "chats": {"C1": "P1", "C4": None}}
        for bad in (["C2"], ["not-a-chat"], [{"id": "C1"}], "C1"):
            with self.subTest(bad=bad), io.BytesIO() as output, self.assertRaises(ValueError):
                build_zip(self.picker, {**selection, "continuations": bad}, output)

    def test_rejects_unknown_paths_destinations_and_empty_requests(self):
        choices = [
            {"projects": [], "chats": {}, "skills": ["../README.md"]},
            {"projects": [], "chats": {"C1": "P1"}},
            {"projects": ["P1"], "chats": {"C1": ["P1"]}},
            {"projects": ["P1"], "chats": {"../README.md": None}},
            {"projects": [], "chats": {}},
            {"projects": ["N1"], "chats": {}, "newProjects": {"N1": []}},
        ]
        for choice in choices:
            with self.subTest(choice=choice), io.BytesIO() as output, self.assertRaises(ValueError):
                build_zip(self.picker, choice, output)

    def test_explicit_opt_in_for_skill_files(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "skill.md"
            path.write_text("# A test skill", encoding="utf-8")
            self.picker.args.skill = [path]
            self.assertEqual(catalog(self.picker)["skills"], [{"id": "S1", "title": "skill.md"}])
            with io.BytesIO() as output:
                index = build_zip(self.picker, {"projects": [], "chats": {}, "skills": ["S1"]}, output)
                with ZipFile(output) as archive:
                    self.assertEqual(archive.read(index["skills"][0]["path"]), b"# A test skill")

    def test_http_is_loopback_allowlisted_and_session_guarded(self):
        with LocalServer(self.picker, demo=True) as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
            thread.start()
            self.addCleanup(thread.join, 2)

            def request(method, path, body=None, headers=None):
                connection = http.client.HTTPConnection(*server.server_address, timeout=3)
                try:
                    connection.request(method, path, body, headers or {})
                    response = connection.getresponse()
                    return response.status, dict(response.getheaders()), response.read()
                finally:
                    connection.close()

            try:
                status, headers, _ = request("GET", "/")
                self.assertEqual(status, 200)
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
                self.assertEqual(request("GET", "/claude_migrate.py")[0], 404)
                self.assertEqual(request("GET", "/api/catalog")[0], 404)
                auth = {"Content-Type": "application/json", "X-Picker-Session": server.token}
                self.assertEqual(request("POST", "/api/catalog", "{}")[0], 403)
                self.assertEqual(request("POST", "/api/catalog", "{}", {**auth, "Host": "other.invalid"})[0], 403)
                self.assertEqual(request("POST", "/api/catalog", "{}", {**auth, "Origin": "https://other.invalid"})[0], 403)
                self.assertEqual(request("POST", "/api/catalog", "{}", {**auth, "Sec-Fetch-Site": "cross-site"})[0], 403)
                status, headers, data = request("POST", "/api/catalog", "{}", {**auth, "Origin": server.origin})
                self.assertEqual(status, 200)
                self.assertTrue(json.loads(data)["demo"])
                self.assertNotIn("Access-Control-Allow-Origin", headers)
                status, headers, data = request("POST", "/api/export", '{"projects":[],"chats":{"C1":null}}', auth)
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Type"], "application/zip")
                with ZipFile(io.BytesIO(data)) as archive:
                    self.assertIsNone(archive.testzip())
            finally:
                server.shutdown()


if __name__ == "__main__":
    unittest.main()
