"""Command-line interface for Overleaf two-way synchronization."""

import fnmatch
import glob
import io
import json
import os
import tempfile
import traceback
import zipfile
from pathlib import Path, PurePosixPath

import click
import dateutil.parser
from yaspin import yaspin

try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

try:
    from olsync.olclient import OverleafClient
except ImportError:
    from olclient import OverleafClient


@click.group(invoke_without_command=True)
@click.option(
    "-l", "--local-only", is_flag=True, help="Sync local files to Overleaf only."
)
@click.option(
    "-r", "--remote-only", is_flag=True, help="Sync Overleaf files to local only."
)
@click.option(
    "-n",
    "--name",
    "project_name",
    default="",
    help="Use this exact Overleaf project name instead of the sync directory name.",
)
@click.option(
    "--store-path",
    "cookie_path",
    default=".olauth",
    type=click.Path(exists=False),
    help="Path to the persisted Overleaf session.",
)
@click.option(
    "-p",
    "--path",
    "sync_path",
    default=".",
    type=click.Path(exists=True, file_okay=False),
    help="Local directory to synchronize.",
)
@click.option(
    "-i",
    "--olignore",
    "olignore_path",
    default=".olignore",
    type=click.Path(exists=False),
    help="Ignore file relative to the sync directory.",
)
@click.option("-v", "--verbose", is_flag=True, help="Show detailed errors.")
@click.option(
    "--server",
    default=None,
    help="Overleaf server URL. Defaults to the URL saved during login.",
)
@click.option(
    "--no-verify",
    is_flag=True,
    help="Disable TLS certificate verification for a private server.",
)
@click.option(
    "-d", "--dry-run", is_flag=True, help="Show the plan without changing files."
)
@click.option(
    "--force",
    is_flag=True,
    help="With one-way sync, overwrite differing files regardless of timestamps.",
)
@click.version_option(package_name="overleaf-sync")
@click.pass_context
def main(
    ctx,
    local_only,
    remote_only,
    project_name,
    cookie_path,
    sync_path,
    olignore_path,
    verbose,
    server,
    no_verify,
    dry_run,
    force,
):
    if ctx.invoked_subcommand is not None:
        return
    if local_only and remote_only:
        raise click.UsageError("--local-only and --remote-only cannot be used together")
    if force and not (local_only or remote_only):
        raise click.UsageError("--force requires --local-only or --remote-only")

    auth_path = Path(cookie_path).expanduser().resolve()
    store = load_auth_store(auth_path)
    client = make_client(store, server, no_verify)

    sync_root = Path(sync_path).expanduser().resolve()
    os.chdir(sync_root)
    project_name = project_name or sync_root.name

    project = execute_action(
        lambda: client.get_project(project_name),
        "Querying project",
        "Project queried.",
        f"Project '{project_name}' could not be queried.",
        verbose,
    )
    project_id = get_project_id(project)

    archive = execute_action(
        lambda: zipfile.ZipFile(io.BytesIO(client.download_project(project_id))),
        "Downloading project",
        "Project downloaded.",
        "Project could not be downloaded.",
        verbose,
    )

    project_infos = None
    if not dry_run and not remote_only:
        project_infos = execute_action(
            lambda: client.get_project_infos(project_id),
            "Querying project details",
            "Project details queried.",
            "Project details could not be queried.",
            verbose,
        )

    remote_files = safe_zip_file_names(archive)
    local_files = set(olignore_keep_list(olignore_path))
    remote_mtime = dateutil.parser.isoparse(project["lastUpdated"]).timestamp()

    def upload(name):
        if project_infos is None:
            raise RuntimeError("Project details are unavailable")
        return client.upload_file(project_id, project_infos, name)

    def delete_remote(name):
        if project_infos is None:
            raise RuntimeError("Project details are unavailable")
        return client.delete_file(project_id, project_infos, name)

    try:
        sync_func(
            remote_files=remote_files,
            local_files=local_files,
            content_equal=lambda name: (
                Path(name).is_file() and Path(name).read_bytes() == archive.read(name)
            ),
            local_is_newer=lambda name: os.path.getmtime(name) > remote_mtime,
            download=lambda name: write_file(
                name, archive.read(name), mtime=remote_mtime
            ),
            upload=upload,
            delete_local=delete_file,
            delete_remote=delete_remote,
            local_only=local_only,
            remote_only=remote_only,
            verbose=verbose,
            dry_run=dry_run,
            force=force,
        )
    finally:
        archive.close()


@main.command()
@click.option(
    "--path",
    "cookie_path",
    default=".olauth",
    type=click.Path(exists=False),
    help="Path where the Overleaf session will be stored.",
)
@click.option(
    "--server",
    default="https://www.overleaf.com",
    help="Overleaf server URL.",
)
@click.option(
    "--no-verify",
    is_flag=True,
    help="Disable TLS certificate verification for a private server.",
)
@click.option("-v", "--verbose", is_flag=True, help="Show detailed errors.")
def login(cookie_path, server, no_verify, verbose):
    auth_path = Path(cookie_path).expanduser().resolve()
    if auth_path.is_file() and not click.confirm(
        "A persisted Overleaf session already exists. Replace it?"
    ):
        return

    click.clear()
    execute_action(
        lambda: login_handler(auth_path, server, no_verify),
        "Login",
        f"Session stored in `{click.format_filename(auth_path)}`.",
        "Login failed. Please try again.",
        verbose,
    )


@main.command(name="list")
@click.option(
    "--store-path",
    "cookie_path",
    default=".olauth",
    type=click.Path(exists=False),
    help="Path to the persisted Overleaf session.",
)
@click.option(
    "--server",
    default=None,
    help="Overleaf server URL. Defaults to the URL saved during login.",
)
@click.option("--no-verify", is_flag=True, help="Disable TLS certificate verification.")
@click.option("-v", "--verbose", is_flag=True, help="Show detailed errors.")
def list_projects(cookie_path, server, no_verify, verbose):
    store = load_auth_store(Path(cookie_path).expanduser().resolve())
    client = make_client(store, server, no_verify)

    def query_projects():
        projects = sorted(
            client.all_projects(),
            key=lambda project: project["lastUpdated"],
            reverse=True,
        )
        for project in projects:
            updated = dateutil.parser.isoparse(project["lastUpdated"])
            click.echo(f"{updated.strftime('%m/%d/%Y, %H:%M:%S')} - {project['name']}")
        return True

    click.clear()
    execute_action(
        query_projects,
        "Querying all projects",
        "Projects listed.",
        "Querying all projects failed.",
        verbose,
    )


@main.command(name="download")
@click.option(
    "-n",
    "--name",
    "project_name",
    default="",
    help="Use this exact Overleaf project name instead of the current directory name.",
)
@click.option(
    "--download-path",
    default=".",
    type=click.Path(exists=True, file_okay=False),
)
@click.option(
    "--store-path",
    "cookie_path",
    default=".olauth",
    type=click.Path(exists=False),
    help="Path to the persisted Overleaf session.",
)
@click.option(
    "--server",
    default=None,
    help="Overleaf server URL. Defaults to the URL saved during login.",
)
@click.option("--no-verify", is_flag=True, help="Disable TLS certificate verification.")
@click.option("-v", "--verbose", is_flag=True, help="Show detailed errors.")
def download_pdf(project_name, download_path, cookie_path, server, no_verify, verbose):
    store = load_auth_store(Path(cookie_path).expanduser().resolve())
    client = make_client(store, server, no_verify)
    project_name = project_name or Path.cwd().name

    def download_project_pdf():
        project = client.get_project(project_name)
        if project is None:
            return False
        file_name, content = client.download_pdf(get_project_id(project))
        output = Path(download_path).expanduser().resolve() / Path(file_name).name
        output.write_bytes(content)
        return True

    click.clear()
    execute_action(
        download_project_pdf,
        "Downloading project's PDF",
        "PDF downloaded.",
        "Downloading project's PDF failed.",
        verbose,
    )


def get_project_id(project):
    project_id = project.get("id") or project.get("_id")
    if not project_id:
        raise RuntimeError("Overleaf project data has no ID")
    return project_id


def make_client(store, server=None, no_verify=False):
    base_url = server or store.get("server", "https://www.overleaf.com")
    verify = not (no_verify or store.get("no_verify", False))
    return OverleafClient(
        store["cookie"],
        store["csrf"],
        base_url=base_url,
        verify=verify,
    )


def load_auth_store(path):
    if not path.is_file():
        raise click.ClickException(
            f"Persisted Overleaf session not found at {click.format_filename(path)}. "
            "Run `ols login --path PATH` first."
        )
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise click.ClickException(
            "The session file is invalid or uses the legacy pickle format. "
            "Delete it and run `ols login` again."
        ) from error

    if not isinstance(store, dict) or not isinstance(store.get("cookie"), dict):
        raise click.ClickException("The session file does not contain valid cookies")
    if not isinstance(store.get("csrf"), str) or not store["csrf"]:
        raise click.ClickException("The session file does not contain a CSRF token")
    return store


def save_auth_store(path, store):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_path = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file_handle:
            json.dump(store, file_handle, ensure_ascii=True)
            file_handle.write("\n")
            file_handle.flush()
            os.fsync(file_handle.fileno())
        os.replace(temporary_path, path)
        os.chmod(path, 0o600)
    except Exception:
        try:
            os.close(descriptor)
        except OSError:
            pass
        Path(temporary_path).unlink(missing_ok=True)
        raise


def login_handler(path, base_url="https://www.overleaf.com", no_verify=False):
    try:
        from olsync import olbrowserlogin
    except ImportError:
        import olbrowserlogin

    store = olbrowserlogin.login(base_url=base_url)
    if store is None:
        return False
    store["server"] = base_url.rstrip("/")
    store["no_verify"] = no_verify
    save_auth_store(path, store)
    return True


def safe_relative_path(value):
    value = str(value).replace("\\", "/")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or not path.parts
        or any(part in ("", ".", "..") for part in path.parts)
    ):
        raise click.ClickException(f"Unsafe project path: {value!r}")
    return path.as_posix()


def safe_zip_file_names(archive):
    names = set()
    for info in archive.infolist():
        if info.is_dir():
            continue
        names.add(safe_relative_path(info.filename))
    return names


def delete_file(path):
    Path(safe_relative_path(path)).unlink(missing_ok=True)


def write_file(path, content, mtime=None):
    destination = Path(safe_relative_path(path))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    if mtime is not None:
        os.utime(destination, (mtime, mtime))


def sync_func(
    remote_files,
    local_files,
    content_equal,
    local_is_newer,
    download,
    upload,
    delete_local,
    delete_remote,
    local_only=False,
    remote_only=False,
    verbose=False,
    dry_run=False,
    force=False,
):
    if local_only and remote_only:
        raise ValueError("local_only and remote_only are mutually exclusive")
    if force and not (local_only or remote_only):
        raise ValueError("force requires one-way sync")

    if local_only:
        header = "local -> remote"
    elif remote_only:
        header = "remote -> local"
    else:
        header = "local <-> remote"
    click.echo(f"\n{'[dry run] ' if dry_run else ''}{header}")

    download_list = []
    upload_list = []
    prompt_list = []
    skipped_list = []
    in_sync = []

    for name in sorted(remote_files | local_files):
        in_remote = name in remote_files
        in_local = name in local_files

        if in_remote and not in_local:
            if local_only:
                prompt_list.append((name, "remote"))
            else:
                download_list.append(name)
        elif in_local and not in_remote:
            if remote_only:
                prompt_list.append((name, "local"))
            else:
                upload_list.append(name)
        elif content_equal(name):
            in_sync.append(name)
        elif force and local_only:
            upload_list.append(name)
        elif force and remote_only:
            download_list.append(name)
        elif local_is_newer(name):
            if remote_only:
                skipped_list.append((name, "local file is newer"))
            else:
                upload_list.append(name)
        elif local_only:
            skipped_list.append((name, "remote project is newer"))
        else:
            download_list.append(name)

    delete_local_list = []
    delete_remote_list = []
    if not dry_run:
        for name, side in prompt_list:
            if side == "remote":
                answer = click.prompt(
                    f"\n<{name}> exists on remote but not locally.\n"
                    "[d]elete from remote or [i]gnore?",
                    default="i",
                    type=click.Choice(["d", "i"]),
                )
                if answer == "d":
                    delete_remote_list.append(name)
            else:
                answer = click.prompt(
                    f"\n<{name}> exists locally but not on remote.\n"
                    "[d]elete locally or [i]gnore?",
                    default="i",
                    type=click.Choice(["d", "i"]),
                )
                if answer == "d":
                    delete_local_list.append(name)

    for name in download_list:
        click.echo(f"  DOWN  {name}")
    for name in upload_list:
        click.echo(f"  UP    {name}")
    if dry_run:
        for name, side in prompt_list:
            click.echo(f"  ASK   {name}  (only on {side})")
    for name, reason in skipped_list:
        click.echo(f"  SKIP  {name}  ({reason})")
    for name in delete_remote_list:
        click.echo(f"  DEL   {name}  (remote)")
    for name in delete_local_list:
        click.echo(f"  DEL   {name}  (local)")
    if in_sync:
        click.echo(f"  SAME  {len(in_sync)} file(s)")

    def run(operation, name, failure_message):
        try:
            result = operation(name)
            if result is False:
                raise RuntimeError("operation returned False")
        except Exception as error:
            if verbose:
                click.echo(traceback.format_exc(), err=True)
            raise click.ClickException(f"{failure_message}: {error}") from error

    if not dry_run:
        for name in download_list:
            run(download, name, f"Failed to download '{name}'")
        for name in upload_list:
            run(upload, name, f"Failed to upload '{name}'")
        for name in delete_remote_list:
            run(delete_remote, name, f"Failed to delete '{name}' from remote")
        for name in delete_local_list:
            run(delete_local, name, f"Failed to delete '{name}' locally")
    else:
        click.echo("\nDry run complete; no changes were made.")

    return {
        "download": download_list,
        "upload": upload_list,
        "prompt": prompt_list,
        "skipped": skipped_list,
        "delete_local": delete_local_list,
        "delete_remote": delete_remote_list,
        "unchanged": in_sync,
    }


def execute_action(
    action,
    progress_message,
    success_message,
    fail_message,
    verbose_error_logging=False,
):
    error = None
    with yaspin(text=progress_message, color="green") as spinner:
        try:
            success = action()
        except Exception as caught:  # noqa: BLE001 - CLI boundary reports any action failure.
            error = caught
            if verbose_error_logging:
                click.echo(traceback.format_exc(), err=True)
            success = False

        if success:
            spinner.text = success_message
            spinner.ok("OK ")
        else:
            spinner.text = fail_message
            spinner.fail("FAIL ")

    if not success:
        detail = f" {error}" if error else ""
        raise click.ClickException(f"{fail_message}{detail}")
    return success


def olignore_keep_list(olignore_path):
    """Return regular, non-hidden, non-symlink files not matched by .olignore."""
    patterns = []
    if os.path.isfile(olignore_path):
        with open(olignore_path, encoding="utf-8") as file_handle:
            patterns = [
                line.strip()
                for line in file_handle
                if line.strip() and not line.lstrip().startswith("#")
            ]

    keep_list = []
    for item in glob.glob("**", recursive=True):
        path = Path(item)
        if not path.is_file() or path.is_symlink():
            continue
        relative = safe_relative_path(path.as_posix())
        if any(fnmatch.fnmatch(relative, pattern) for pattern in patterns):
            continue
        keep_list.append(relative)
    return keep_list


if __name__ == "__main__":
    main()
