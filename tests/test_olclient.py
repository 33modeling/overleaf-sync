import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import requests

from olsync.olclient import OverleafClient


class FakeResponse:
    def __init__(
        self,
        status_code=200,
        json_data=None,
        content=b"",
        text=None,
        url="https://www.overleaf.com/project",
        headers=None,
        is_redirect=False,
    ):
        self.status_code = status_code
        self._json_data = json_data
        self.content = content
        self.text = (
            text if text is not None else content.decode("utf-8", errors="replace")
        )
        self.url = url
        self.headers = headers or {}
        self.is_redirect = is_redirect

    @property
    def ok(self):
        return 200 <= self.status_code < 400

    def json(self):
        if self._json_data is None:
            raise requests.JSONDecodeError("no json", self.text, 0)
        return self._json_data

    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def make_client(*responses):
    session = requests.Session()
    session.request = Mock(side_effect=responses)
    client = OverleafClient(
        cookie={"overleaf_session2": "session"},
        csrf="csrf-token",
        session=session,
    )
    return client, session


class ProjectListTests(unittest.TestCase):
    def test_extracts_current_prefetched_projects_blob(self):
        payload = {"totalSize": 1, "projects": [{"id": "p1", "name": "Paper"}]}
        html = (
            '<meta name="ol-prefetchedProjectsBlob" content="'
            + json.dumps(payload).replace('"', "&quot;")
            + '">'
        )

        projects = OverleafClient._extract_projects_from_page(html)

        self.assertEqual(projects, payload["projects"])

    def test_extracts_legacy_project_array(self):
        payload = [{"id": "p1", "name": "Paper"}]
        html = (
            '<meta name="ol-projects" content="'
            + json.dumps(payload).replace('"', "&quot;")
            + '">'
        )

        self.assertEqual(OverleafClient._extract_projects_from_page(html), payload)

    def test_api_project_list_filters_archived_and_trashed(self):
        response = FakeResponse(
            json_data={
                "projects": [
                    {"id": "active", "name": "Paper"},
                    {"id": "archived", "name": "Old", "archived": True},
                    {"id": "trashed", "name": "Trash", "trashed": True},
                ]
            },
            url="https://www.overleaf.com/api/project",
        )
        client, session = make_client(response)

        projects = client.all_projects()

        self.assertEqual([project["id"] for project in projects], ["active"])
        method, url = session.request.call_args.args
        self.assertEqual(
            (method, url), ("POST", "https://www.overleaf.com/api/project")
        )
        self.assertEqual(
            session.request.call_args.kwargs["json"],
            {"sort": {"by": "lastUpdated", "order": "desc"}},
        )

    def test_project_list_falls_back_to_dashboard_meta(self):
        payload = {"projects": [{"id": "p1", "name": "Paper"}]}
        html = (
            '<meta name="ol-prefetchedProjectsBlob" content="'
            + json.dumps(payload).replace('"', "&quot;")
            + '">'
        ).encode()
        client, session = make_client(
            FakeResponse(status_code=404, url="https://www.overleaf.com/api/project"),
            FakeResponse(content=html),
        )

        self.assertEqual(client.get_project("Paper")["id"], "p1")
        self.assertEqual(session.request.call_count, 2)


class MutationTests(unittest.TestCase):
    def setUp(self):
        self.project_infos = {
            "rootFolder": [
                {
                    "_id": "root",
                    "folders": [],
                    "docs": [{"_id": "doc-id", "name": "main.tex"}],
                    "fileRefs": [{"_id": "file-id", "name": "figure.png"}],
                }
            ]
        }

    def test_upload_uses_current_overleaf_multipart_fields(self):
        client, session = make_client(
            FakeResponse(
                json_data={"success": True, "entity_id": "new-id"},
                url="https://www.overleaf.com/project/project-id/upload",
            )
        )
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as temp_dir:
            os.chdir(temp_dir)
            Path("main.tex").write_text("paper", encoding="utf-8")
            try:
                self.assertTrue(
                    client.upload_file("project-id", self.project_infos, "main.tex")
                )
            finally:
                os.chdir(old_cwd)

        method, url = session.request.call_args.args
        kwargs = session.request.call_args.kwargs
        self.assertEqual(method, "POST")
        self.assertEqual(url, "https://www.overleaf.com/project/project-id/upload")
        self.assertEqual(kwargs["params"], {"folder_id": "root"})
        self.assertEqual(kwargs["data"], {"name": "main.tex"})
        self.assertEqual(kwargs["files"]["qqfile"][0], "main.tex")
        self.assertEqual(kwargs["headers"]["X-CSRF-TOKEN"], "csrf-token")

    def test_upload_rejection_raises_instead_of_reporting_success(self):
        client, _ = make_client(
            FakeResponse(
                json_data={"success": False, "error": "duplicate_file_name"},
                url="https://www.overleaf.com/project/project-id/upload",
            )
        )
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as temp_dir:
            os.chdir(temp_dir)
            Path("main.tex").write_text("paper", encoding="utf-8")
            try:
                with self.assertRaisesRegex(RuntimeError, "duplicate_file_name"):
                    client.upload_file("project-id", self.project_infos, "main.tex")
            finally:
                os.chdir(old_cwd)

    def test_delete_uses_distinct_doc_and_binary_routes(self):
        client, session = make_client(
            FakeResponse(status_code=204),
            FakeResponse(status_code=204),
        )

        self.assertTrue(
            client.delete_file("project-id", self.project_infos, "main.tex")
        )
        self.assertTrue(
            client.delete_file("project-id", self.project_infos, "figure.png")
        )

        urls = [call.args[1] for call in session.request.call_args_list]
        self.assertEqual(
            urls,
            [
                "https://www.overleaf.com/project/project-id/doc/doc-id",
                "https://www.overleaf.com/project/project-id/file/file-id",
            ],
        )

    def test_rejects_paths_outside_project(self):
        client, _ = make_client()

        for path in ("../secret", "/etc/passwd", "sections/../../secret"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                client._normalize_project_path(path)


class CompileTests(unittest.TestCase):
    def test_pdf_download_uses_current_overleaf_build_route(self):
        client, session = make_client(
            FakeResponse(
                json_data={
                    "status": "success",
                    "compileGroup": "standard",
                    "clsiServerId": "clsi-server",
                    "outputFiles": [
                        {
                            "path": "output.pdf",
                            "build": "build-id",
                            "type": "pdf",
                            "url": "/project/legacy/output.pdf",
                        }
                    ],
                }
            ),
            FakeResponse(content=b"%PDF-1.4"),
        )

        file_name, content = client.download_pdf("project-id")

        self.assertEqual((file_name, content), ("output.pdf", b"%PDF-1.4"))
        compile_call, download_call = session.request.call_args_list
        editor_id = compile_call.kwargs["json"]["editorId"]
        expected_url = (
            "https://www.overleaf.com/download/project/project-id/"
            "build/build-id/output/output.pdf"
        )
        self.assertEqual(
            download_call.args,
            ("GET", expected_url),
        )
        self.assertEqual(
            download_call.kwargs["params"],
            {
                "compileGroup": "standard",
                "popupDownload": "true",
                "editorId": editor_id,
                "clsiserverid": "clsi-server",
            },
        )


class SocketPacketTests(unittest.TestCase):
    def test_extracts_join_project_response(self):
        packet = "5:::" + json.dumps(
            {
                "name": "joinProjectResponse",
                "args": [{"project": {"rootFolder": [{"_id": "root"}]}}],
            }
        )

        project = OverleafClient._project_from_socket_packet(packet)

        self.assertEqual(project["rootFolder"][0]["_id"], "root")


if __name__ == "__main__":
    unittest.main()
