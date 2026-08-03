import io
import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

import click

from olsync.olsync import (
    load_auth_store,
    olignore_keep_list,
    safe_zip_file_names,
    save_auth_store,
    sync_func,
)


def noop(_):
    return True


class SyncPlanTests(unittest.TestCase):
    def test_two_way_plan_uses_content_and_timestamp(self):
        plan = sync_func(
            remote_files={"same.tex", "remote.tex", "both.tex"},
            local_files={"same.tex", "local.tex", "both.tex"},
            content_equal=lambda name: name == "same.tex",
            local_is_newer=lambda name: name == "both.tex",
            download=noop,
            upload=noop,
            delete_local=noop,
            delete_remote=noop,
            dry_run=True,
        )

        self.assertEqual(plan["download"], ["remote.tex"])
        self.assertEqual(plan["upload"], ["both.tex", "local.tex"])
        self.assertEqual(plan["unchanged"], ["same.tex"])

    def test_force_local_overrides_remote_timestamp(self):
        plan = sync_func(
            remote_files={"main.tex"},
            local_files={"main.tex"},
            content_equal=lambda _: False,
            local_is_newer=lambda _: False,
            download=noop,
            upload=noop,
            delete_local=noop,
            delete_remote=noop,
            local_only=True,
            force=True,
            dry_run=True,
        )

        self.assertEqual(plan["upload"], ["main.tex"])
        self.assertEqual(plan["skipped"], [])

    def test_failed_callback_is_not_reported_as_success(self):
        with self.assertRaises(click.ClickException):
            sync_func(
                remote_files=set(),
                local_files={"main.tex"},
                content_equal=lambda _: False,
                local_is_newer=lambda _: True,
                download=noop,
                upload=lambda _: False,
                delete_local=noop,
                delete_remote=noop,
                local_only=True,
            )


class PathSafetyTests(unittest.TestCase):
    def test_zip_path_traversal_is_rejected(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("../outside.tex", "bad")
        data.seek(0)

        with zipfile.ZipFile(data) as archive, self.assertRaises(click.ClickException):
            safe_zip_file_names(archive)

    def test_olignore_filters_outputs_and_symlinks(self):
        old_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "main.tex").write_text("paper", encoding="utf-8")
            (root / "main.aux").write_text("build", encoding="utf-8")
            (root / ".olignore").write_text("*.aux\n", encoding="utf-8")
            (root / "linked.tex").symlink_to(root / "main.tex")
            os.chdir(root)
            try:
                files = olignore_keep_list(".olignore")
            finally:
                os.chdir(old_cwd)

        self.assertEqual(files, ["main.tex"])


class AuthStoreTests(unittest.TestCase):
    def test_auth_store_is_json_with_owner_only_permissions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "session.json"
            expected = {
                "cookie": {"overleaf_session2": "secret"},
                "csrf": "token",
                "server": "https://www.overleaf.com",
                "no_verify": False,
            }

            save_auth_store(path, expected)

            self.assertEqual(load_auth_store(path), expected)
            mode = stat.S_IMODE(path.stat().st_mode)
            self.assertEqual(mode, 0o600)
            self.assertTrue(path.read_text(encoding="utf-8").startswith("{"))
            self.assertEqual(list(path.parent.glob(".session.json.*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
