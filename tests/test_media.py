# ===== TESTS OF THE MEDIA FOLDER =====
# WHAT: Correct assignment of the pictures and protection of files outside media/.
# CHECKS: powder_tool/media.py.
"""Tests for the media/ folder: listing the files and serving single files safely."""

import pytest

from powder_tool import media


@pytest.fixture
def media_dir(tmp_path, monkeypatch):
    """A temporary media/ folder that the tool uses instead of the real one."""
    folder = tmp_path / "media"
    folder.mkdir()
    (tmp_path / "secret.svg").write_text("<svg/>")          # lies outside media/
    monkeypatch.setattr(media, "get_media_roots", lambda: [folder])
    return folder


def add_files(folder, *names):
    """Creates small files with the given names (folders in a name are created too)."""
    for name in names:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("content")


def test_files_are_sorted_into_experiments_and_kinds(media_dir):
    add_files(media_dir, "sieve_analysis.svg", "carr_hausner_video.mp4", "Angle-of-repose.PNG",
              "orifice/manual.pdf", "team_photo.jpg")
    answer = media.list_available_media()

    assert answer["ok"] is True and answer["media_dir_exists"] is True
    assert [item["filename"] for item in answer["all_files"]] == [
        "Angle-of-repose.PNG", "carr_hausner_video.mp4", "orifice/manual.pdf", "sieve_analysis.svg", "team_photo.jpg",
    ]
    assert [item["kind"] for item in answer["all_files"]] == ["image", "video", "pdf", "image", "image"]

    experiments = {name: [item["filename"] for item in items] for name, items in answer["experiments"].items()}
    assert experiments == {
        "sieve": ["sieve_analysis.svg"],
        "carr": ["carr_hausner_video.mp4"],
        "angle": ["Angle-of-repose.PNG"],
        "flow": ["orifice/manual.pdf"],        # sorted by its folder name
    }


def test_each_file_has_a_label_and_a_link(media_dir):
    add_files(media_dir, "flow rate_setup.svg")
    assert media.list_available_media()["all_files"] == [{
        "filename": "flow rate_setup.svg",
        "label": "Flow Rate Setup",
        "kind": "image",
        "url": "/media/flow%20rate_setup.svg",
    }]


def test_hidden_and_disallowed_files_are_skipped(media_dir):
    add_files(media_dir, "sieve.svg", ".DS_Store", ".hidden.svg", ".git/sieve.png", "notes.txt", "page.html", "tool.py")
    assert [item["filename"] for item in media.list_available_media()["all_files"]] == ["sieve.svg"]


def test_missing_folder_gives_an_empty_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "get_media_roots", lambda: [tmp_path / "does_not_exist"])
    assert media.list_available_media() == {
        "ok": True,
        "media_dir_exists": False,
        "experiments": {"sieve": [], "carr": [], "angle": [], "flow": []},
        "all_files": [],
    }
    assert media.resolve_media_file("sieve.svg") is None


def test_a_file_next_to_the_program_hides_the_bundled_one(tmp_path, monkeypatch):
    external, bundled = tmp_path / "external", tmp_path / "bundled"
    add_files(external, "sieve.svg")
    add_files(bundled, "sieve.svg", "carr.svg")
    monkeypatch.setattr(media, "get_media_roots", lambda: [external, bundled])

    assert [item["filename"] for item in media.list_available_media()["all_files"]] == ["carr.svg", "sieve.svg"]
    assert media.resolve_media_file("sieve.svg")[0] == (external / "sieve.svg").resolve()
    assert media.resolve_media_file("carr.svg")[0] == (bundled / "carr.svg").resolve()


def test_a_normal_file_is_served_with_its_content_type(media_dir):
    add_files(media_dir, "sieve.svg", "videos/flow run.mp4", "manual.PDF")
    picture = (media_dir / "sieve.svg").resolve()
    video = (media_dir / "videos/flow run.mp4").resolve()
    assert media.resolve_media_file("sieve.svg") == (picture, "image/svg+xml; charset=utf-8")
    assert media.resolve_media_file("videos/flow%20run.mp4") == (video, "video/mp4")
    assert media.resolve_media_file("manual.PDF")[1] == "application/pdf"


@pytest.mark.parametrize("path", [
    "",
    "missing.svg",
    "../secret.svg",                # leaves the media folder
    "sub/../../secret.svg",
    "%2e%2e/secret.svg",            # the same, hidden by URL encoding
    "..%2fsecret.svg",
    "/etc/hosts",                   # absolute path
    "%2fetc/hosts",
    "sub\\..\\..\\secret.svg",      # Windows separators
    "..%5csecret.svg",
    "sieve.svg%00.txt",
    ".hidden.svg",
    ".git/sieve.png",
    "notes.txt",                    # ending that is not allowed
    "sub",                          # a folder, not a file
])
def test_unsafe_or_unknown_paths_are_refused(media_dir, path):
    add_files(media_dir, "sieve.svg", ".hidden.svg", ".git/sieve.png", "notes.txt", "sub/inner.svg")
    assert media.resolve_media_file(path) is None


def test_a_link_out_of_the_media_folder_is_not_followed(media_dir):
    try:
        (media_dir / "link.svg").symlink_to(media_dir.parent / "secret.svg")
    except OSError:
        pytest.skip("links cannot be created on this system")
    assert media.resolve_media_file("link.svg") is None
    assert media.list_available_media()["all_files"] == []


def test_the_real_media_folder_is_found():
    # Without the monkeypatch the folder next to Group_5_tool.py is used
    assert media.resolve_media_file("sieve_analysis.svg") is not None
