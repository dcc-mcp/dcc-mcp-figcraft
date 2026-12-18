import hashlib
import os
import time

import pytest

from dcc_mcp_figcraft.workspace import Workspace, logical_name


@pytest.mark.parametrize("name", ["../outside", "/outside", "a/b", "a\\b", ".", "..", "", None, "a\x00b", "a:b"])
def test_artifact_names_are_plain_basenames(name):
    with pytest.raises(ValueError):
        logical_name(name)


def test_private_directory_is_fresh_per_session(tmp_path):
    first, second = Workspace(tmp_path), Workspace(tmp_path)
    assert first.private != second.private
    assert first.private.parent == tmp_path


@pytest.mark.skipif(os.name != "posix", reason="descriptor-relative no-follow publication requires POSIX")
def test_publication_hash_and_create_new_preserve_existing_outputs(tmp_path):
    workspace = Workspace(tmp_path)
    workspace.path("sample.svg").write_bytes(b"<svg/>")
    result = workspace.publish("sample.svg")
    assert result["bytes"] == 6 and result["sha256"] == hashlib.sha256(b"<svg/>").hexdigest()
    with pytest.raises(FileExistsError):
        workspace.publish("sample.svg")
    assert (tmp_path / "sample.svg").read_bytes() == b"<svg/>"


@pytest.mark.skipif(os.name != "posix", reason="descriptor-relative no-follow publication requires POSIX")
def test_staging_uses_an_explicit_immutable_copy_and_records_hash(tmp_path):
    workspace = Workspace(tmp_path)
    source = tmp_path / "source.deckcraft"
    source.write_bytes(b"authored project")
    receipt = workspace.stage(source, "staged.deckcraft")
    source.write_bytes(b"source changed later")
    assert workspace.path("staged.deckcraft").read_bytes() == b"authored project"
    assert receipt["sha256"] == hashlib.sha256(b"authored project").hexdigest()
    with pytest.raises(FileExistsError):
        workspace.stage(source, "staged.deckcraft")


@pytest.mark.skipif(os.name != "posix", reason="no-follow descriptor snapshots require POSIX")
def test_data_only_snapshot_is_create_new_bounded_and_never_follows_final_links(tmp_path):
    workspace = Workspace(tmp_path)
    raw = b"original bounded static document"
    receipt = workspace.write_new("snapshot.figcraft", raw)
    assert receipt["sha256"] == hashlib.sha256(raw).hexdigest()
    assert workspace.read("snapshot.figcraft", 64) == raw
    with pytest.raises(FileExistsError):
        workspace.write_new("snapshot.figcraft", b"replacement")
    with pytest.raises(ValueError, match="bounded regular"):
        workspace.read("snapshot.figcraft", 3)
    workspace.path("link.figcraft").symlink_to(workspace.path("snapshot.figcraft"))
    with pytest.raises(OSError):
        workspace.read("link.figcraft")


@pytest.mark.skipif(os.name != "posix", reason="exact validated-byte publication requires POSIX")
def test_published_snapshot_ignores_changed_native_name_and_never_overwrites(tmp_path):
    workspace = Workspace(tmp_path)
    native_path = workspace.path("output.svg")
    admitted = b'<svg><rect width="1"/></svg>'
    native_path.write_bytes(admitted)
    snapshot = workspace.read(native_path.name)
    native_path.write_bytes(b"<svg><script>changed after admission</script></svg>")
    receipt = workspace.publish_snapshot(native_path.name, snapshot)
    assert (workspace.root / native_path.name).read_bytes() == admitted
    assert receipt["sha256"] == hashlib.sha256(admitted).hexdigest()
    with pytest.raises(FileExistsError):
        workspace.publish_snapshot(native_path.name, b"replacement")


@pytest.mark.skipif(os.name != "posix", reason="descriptor-relative no-follow publication requires POSIX")
def test_final_symlinks_are_not_followed_for_input_or_published_output(tmp_path):
    workspace = Workspace(tmp_path)
    source = tmp_path / "source"
    source.write_bytes(b"must not follow")
    link = tmp_path / "linked"
    link.symlink_to(source)
    with pytest.raises(OSError):
        workspace.stage(link)
    workspace.path("output.png").symlink_to(source)
    with pytest.raises(OSError):
        workspace.publish("output.png")
    assert not (tmp_path / "output.png").exists()


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX FIFO")
def test_fifo_is_rejected_without_blocking_on_input_or_publication(tmp_path):
    workspace = Workspace(tmp_path)
    source = tmp_path / "source.pipe"
    os.mkfifo(source)
    os.mkfifo(workspace.path("output.png"))
    started = time.monotonic()
    with pytest.raises(ValueError, match="regular"):
        workspace.stage(source)
    with pytest.raises(ValueError, match="regular"):
        workspace.publish("output.png")
    assert time.monotonic() - started < 1


@pytest.mark.skipif(os.name != "posix", reason="descriptor-relative no-follow publication requires POSIX")
def test_oversized_file_cannot_be_staged(tmp_path):
    workspace = Workspace(tmp_path)
    source = tmp_path / "oversized"
    with source.open("wb") as output:
        output.truncate(64 * 1024 * 1024 + 1)
    with pytest.raises(ValueError, match="64 MiB"):
        workspace.stage(source)
    assert not workspace.path(source.name).exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows publication capability guard")
def test_windows_input_and_publication_fail_before_content_copy(tmp_path):
    workspace = Workspace(tmp_path)
    source = tmp_path / "source"
    source.write_bytes(b"not copied")
    with pytest.raises(RuntimeError, match="POSIX"):
        workspace.stage(source)
    with pytest.raises(RuntimeError, match="POSIX"):
        workspace.publish("new.png")
    assert list(workspace.private.iterdir()) == []
