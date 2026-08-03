"""Unofficial client for the Overleaf web application."""

import json
import mimetypes
import ssl
import time
import uuid
from pathlib import PurePosixPath
from urllib.parse import quote, urljoin, urlparse

import requests
import urllib3
import websocket
from bs4 import BeautifulSoup

DEFAULT_TIMEOUT = 30
PATH_SEP = "/"


class OverleafClient:
    """Small wrapper around the web endpoints used by Overleaf's frontend."""

    @staticmethod
    def filter_projects(projects, more_attrs=None):
        more_attrs = more_attrs or {}
        for project in projects:
            if project.get("archived") or project.get("trashed"):
                continue
            if all(project.get(key) == value for key, value in more_attrs.items()):
                yield project

    @staticmethod
    def _extract_projects_from_page(page_content):
        """Read project data from both current and legacy dashboard markup."""
        soup = BeautifulSoup(page_content, "html.parser")
        for meta_name in ("ol-prefetchedProjectsBlob", "ol-projects"):
            meta = soup.find("meta", {"name": meta_name})
            if meta is None or not meta.get("content"):
                continue

            payload = json.loads(meta["content"])
            projects = payload.get("projects") if isinstance(payload, dict) else payload
            if not isinstance(projects, list):
                raise TypeError(f"Invalid project data in {meta_name}")
            return projects

        login_form = soup.find("form", action=lambda value: value and "/login" in value)
        if login_form is not None:
            raise RuntimeError("Overleaf session expired; run `ols login` again")
        raise RuntimeError("Overleaf dashboard did not contain project data")

    def __init__(
        self,
        cookie=None,
        csrf=None,
        base_url="https://www.overleaf.com",
        verify=True,
        timeout=DEFAULT_TIMEOUT,
        session=None,
    ):
        self._csrf = csrf
        self._verify = verify
        self._timeout = timeout
        self._session = session or requests.Session()
        self._session.cookies.update(cookie or {})

        if not verify:
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        self._base_url = base_url.rstrip("/")
        self._login_url = f"{self._base_url}/login"
        self._project_url = f"{self._base_url}/project"
        self._api_project_url = f"{self._base_url}/api/project"
        self._download_url = f"{self._base_url}/project/{{}}/download/zip"
        self._upload_url = f"{self._base_url}/project/{{}}/upload"
        self._folder_url = f"{self._base_url}/project/{{}}/folder"
        self._delete_doc_url = f"{self._base_url}/project/{{}}/doc/{{}}"
        self._delete_file_url = f"{self._base_url}/project/{{}}/file/{{}}"
        self._compile_url = (
            f"{self._base_url}/project/{{}}/compile?enable_pdf_caching=true"
        )

    @property
    def cookie(self):
        return requests.utils.dict_from_cookiejar(self._session.cookies)

    def _request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", self._timeout)
        kwargs.setdefault("verify", self._verify)
        response = self._session.request(method, url, **kwargs)

        final_path = urlparse(response.url or url).path.rstrip("/")
        if response.status_code in (401, 403) or final_path == "/login":
            raise RuntimeError("Overleaf authentication failed; run `ols login` again")
        return response

    def _csrf_headers(self, **headers):
        if self._csrf:
            headers["X-CSRF-TOKEN"] = self._csrf
        return headers

    def _projects_from_dashboard(self):
        response = self._request("GET", self._project_url)
        response.raise_for_status()
        return self._extract_projects_from_page(response.content)

    def all_projects(self):
        """Return all active, non-trashed projects visible to the user."""
        response = self._request(
            "POST",
            self._api_project_url,
            headers=self._csrf_headers(Accept="application/json"),
            json={"sort": {"by": "lastUpdated", "order": "desc"}},
        )

        if response.ok:
            try:
                payload = response.json()
                projects = payload.get("projects")
                if isinstance(projects, list):
                    return list(self.filter_projects(projects))
            except (ValueError, AttributeError):
                pass
        elif response.status_code not in (404, 405):
            response.raise_for_status()

        projects = self._projects_from_dashboard()
        return list(self.filter_projects(projects))

    def get_project(self, project_name):
        """Return the active project whose name exactly matches project_name."""
        return next(
            self.filter_projects(self.all_projects(), {"name": project_name}),
            None,
        )

    def download_project(self, project_id):
        """Download an Overleaf project as a zip archive."""
        response = self._request("GET", self._download_url.format(project_id))
        response.raise_for_status()
        return response.content

    def create_folder(self, project_id, parent_folder_id, folder_name):
        """Create and return a folder below parent_folder_id."""
        response = self._request(
            "POST",
            self._folder_url.format(project_id),
            headers=self._csrf_headers(),
            json={"parent_folder_id": parent_folder_id, "name": folder_name},
        )
        response.raise_for_status()
        folder = response.json()
        if not isinstance(folder, dict) or not folder.get("_id"):
            raise RuntimeError(
                f"Overleaf returned invalid data for folder '{folder_name}'"
            )
        folder.setdefault("folders", [])
        folder.setdefault("docs", [])
        folder.setdefault("fileRefs", [])
        return folder

    @staticmethod
    def _project_from_socket_packet(packet):
        if isinstance(packet, bytes):
            packet = packet.decode("utf-8", errors="replace")
        if not packet.startswith("5:"):
            return None

        payload = packet[2:].lstrip(":")
        event = json.loads(payload)
        if event.get("name") != "joinProjectResponse":
            return None

        args = event.get("args") or []
        if not args or not isinstance(args[0], dict):
            raise RuntimeError("Overleaf returned an invalid joinProjectResponse")
        project = args[0].get("project", args[0])
        if not isinstance(project, dict) or "rootFolder" not in project:
            raise RuntimeError("Overleaf project response has no file tree")
        return project

    def _socket_handshake(self, project_id):
        timestamp = int(time.time() * 1000)
        response = self._request(
            "GET",
            f"{self._base_url}/socket.io/1/",
            params={"projectId": project_id, "t": timestamp},
        )
        response.raise_for_status()
        socket_id = response.text.split(":", 1)[0].strip()
        if not socket_id or "<" in socket_id:
            raise RuntimeError("Could not parse the Overleaf Socket.IO handshake")
        return socket_id

    def _project_infos_via_websocket(self, project_id, socket_id):
        parsed = urlparse(self._base_url)
        ws_scheme = "wss" if parsed.scheme == "https" else "ws"
        ws_url = (
            f"{ws_scheme}://{parsed.netloc}/socket.io/1/websocket/{socket_id}"
            f"?projectId={project_id}"
        )
        cookie_header = "; ".join(
            f"{cookie.name}={cookie.value}" for cookie in self._session.cookies
        )
        ssl_options = (
            {}
            if self._verify
            else {"cert_reqs": ssl.CERT_NONE, "check_hostname": False}
        )
        connection = websocket.create_connection(
            ws_url,
            cookie=cookie_header,
            sslopt=ssl_options,
            timeout=self._timeout,
        )
        try:
            deadline = time.monotonic() + self._timeout
            while time.monotonic() < deadline:
                packet = connection.recv()
                if isinstance(packet, bytes):
                    packet = packet.decode("utf-8", errors="replace")
                if packet.startswith("7:"):
                    raise RuntimeError("Overleaf rejected the project connection")
                if packet.startswith("2::"):
                    connection.send("2::")
                    continue
                project = self._project_from_socket_packet(packet)
                if project is not None:
                    return project
        finally:
            connection.close()
        raise TimeoutError("Timed out while loading the Overleaf project tree")

    def _project_infos_via_polling(self, project_id, socket_id):
        poll_url = f"{self._base_url}/socket.io/1/xhr-polling/{socket_id}"
        deadline = time.monotonic() + self._timeout

        while time.monotonic() < deadline:
            response = self._request(
                "GET",
                poll_url,
                params={"projectId": project_id, "t": int(time.time() * 1000)},
            )
            response.raise_for_status()
            packets = [
                part for part in response.text.split("\ufffd") if not part.isdigit()
            ]
            for packet in packets:
                if packet.startswith("2::"):
                    heartbeat = self._request(
                        "POST",
                        poll_url,
                        params={"projectId": project_id, "t": int(time.time() * 1000)},
                        data="2::",
                        headers={"Content-Type": "text/plain"},
                    )
                    heartbeat.raise_for_status()
                    continue
                project = self._project_from_socket_packet(packet)
                if project is not None:
                    return project
        raise TimeoutError("Timed out while polling the Overleaf project tree")

    def get_project_infos(self, project_id):
        """Load the project file tree, with polling as a WebSocket fallback."""
        socket_id = self._socket_handshake(project_id)
        try:
            return self._project_infos_via_websocket(project_id, socket_id)
        except (OSError, TimeoutError, websocket.WebSocketException):
            socket_id = self._socket_handshake(project_id)
            return self._project_infos_via_polling(project_id, socket_id)

    @staticmethod
    def _normalize_project_path(file_name):
        value = str(file_name).replace("\\", PATH_SEP)
        path = PurePosixPath(value)
        if (
            path.is_absolute()
            or not path.parts
            or any(part in ("", ".", "..") for part in path.parts)
        ):
            raise ValueError(f"Unsafe project path: {file_name!r}")
        return path.as_posix()

    def _resolve_folder(self, project_id, project_infos, file_name):
        """Return the destination folder ID and basename, creating folders as needed."""
        file_name = self._normalize_project_path(file_name)
        root_folder = project_infos["rootFolder"][0]
        folder_id = root_folder["_id"]
        parts = file_name.split(PATH_SEP)
        current_folders = root_folder.setdefault("folders", [])

        for folder_name in parts[:-1]:
            match = next(
                (
                    folder
                    for folder in current_folders
                    if folder["name"].casefold() == folder_name.casefold()
                ),
                None,
            )
            if match is None:
                match = self.create_folder(project_id, folder_id, folder_name)
                current_folders.append(match)
            folder_id = match["_id"]
            current_folders = match.setdefault("folders", [])

        return folder_id, parts[-1]

    def upload_file(self, project_id, project_infos, file_name):
        """Upload or replace one local file in an Overleaf project."""
        file_name = self._normalize_project_path(file_name)
        folder_id, base_name = self._resolve_folder(
            project_id, project_infos, file_name
        )
        mime_type = mimetypes.guess_type(base_name)[0] or "application/octet-stream"

        with open(file_name, "rb") as file_handle:
            response = self._request(
                "POST",
                self._upload_url.format(project_id),
                headers=self._csrf_headers(),
                params={"folder_id": folder_id},
                data={"name": base_name},
                files={"qqfile": (base_name, file_handle, mime_type)},
            )
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as error:
            raise RuntimeError(
                "Overleaf upload returned a non-JSON response"
            ) from error
        if not payload.get("success"):
            reason = payload.get("error", "server rejected the upload")
            raise RuntimeError(f"Upload of '{file_name}' failed: {reason}")
        return True

    @staticmethod
    def _find_folder(project_infos, file_name):
        file_name = OverleafClient._normalize_project_path(file_name)
        parts = file_name.split(PATH_SEP)
        folder = project_infos["rootFolder"][0]
        for folder_name in parts[:-1]:
            folder = next(
                (
                    candidate
                    for candidate in folder.get("folders", [])
                    if candidate["name"].casefold() == folder_name.casefold()
                ),
                None,
            )
            if folder is None:
                raise RuntimeError(f"Folder not found while deleting '{file_name}'")
        return folder, parts[-1]

    def delete_file(self, project_id, project_infos, file_name):
        """Delete a text document or binary file from an Overleaf project."""
        folder, base_name = self._find_folder(project_infos, file_name)
        entry = next(
            (item for item in folder.get("docs", []) if item["name"] == base_name),
            None,
        )
        if entry is not None:
            delete_url = self._delete_doc_url.format(project_id, entry["_id"])
        else:
            binary_files = folder.get("fileRefs", folder.get("files", []))
            entry = next(
                (item for item in binary_files if item["name"] == base_name),
                None,
            )
            if entry is None:
                raise RuntimeError(
                    f"'{file_name}' was not found in the Overleaf file tree"
                )
            delete_url = self._delete_file_url.format(project_id, entry["_id"])

        response = self._request(
            "DELETE",
            delete_url,
            headers=self._csrf_headers(),
            allow_redirects=False,
        )
        if response.is_redirect:
            raise RuntimeError(
                "Overleaf redirected the delete request; run `ols login` again"
            )
        response.raise_for_status()
        return True

    def download_pdf(self, project_id):
        """Compile a project and return the first generated PDF."""
        editor_id = str(uuid.uuid4())
        response = self._request(
            "POST",
            self._compile_url.format(project_id),
            headers=self._csrf_headers(),
            json={
                "check": "silent",
                "draft": False,
                "incrementalCompilesEnabled": True,
                "editorId": editor_id,
                "rootDoc_id": "",
                "stopOnFirstError": False,
            },
        )
        response.raise_for_status()
        compile_result = response.json()
        if compile_result.get("status") != "success":
            raise RuntimeError(
                f"Overleaf compile failed: {compile_result.get('status')}"
            )

        pdf_file = next(
            (
                item
                for item in compile_result.get("outputFiles", [])
                if item.get("type") == "pdf"
            ),
            None,
        )
        if pdf_file is None:
            raise RuntimeError("Overleaf compile produced no PDF")

        download_url = pdf_file.get("downloadURL")
        params = None
        if download_url:
            download_url = urljoin(self._base_url + "/", download_url)
        elif pdf_file.get("build"):
            output_path = self._normalize_project_path(pdf_file["path"])
            download_url = (
                f"{self._base_url}/download/project/"
                f"{quote(str(project_id), safe='')}/build/"
                f"{quote(str(pdf_file['build']), safe='')}/output/"
                f"{quote(output_path, safe='/')}"
            )
            params = {
                "compileGroup": compile_result.get("compileGroup", "standard"),
                "popupDownload": "true",
                "editorId": editor_id,
            }
            if compile_result.get("clsiServerId"):
                params["clsiserverid"] = compile_result["clsiServerId"]
        elif pdf_file.get("url"):
            download_url = urljoin(self._base_url + "/", pdf_file["url"])
        else:
            raise RuntimeError("Overleaf PDF response contained no download location")

        download = self._request(
            "GET",
            download_url,
            headers=self._csrf_headers(),
            params=params,
        )
        download.raise_for_status()
        return pdf_file["path"], download.content
