import base64

import pytest

from conftest import make_pdf
from momllm.core.errors import NotAllowed
from momllm.core.uploads import safe_name


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def test_an_uploaded_lab_keeps_no_trace_of_its_file_name(services, models, tmp_path):
    report = tmp_path / "Jane Doe labs.txt"
    report.write_text("Ferritin 18 ng/mL (30-300)\nTSH 2.1 mIU/L (0.4-4.0)")
    record = services.labs.submit_upload(report.name, b64(report.read_bytes()), client="J.T.")
    folder = services.labs.root / record.id
    assert sorted(p.name for p in folder.iterdir()) == ["original.txt", "record.json", "source.txt"]
    assert not list((services.labs.root / ".uploads").iterdir())  # the staged copy is gone
    assert "Jane" not in (folder / "record.json").read_text(encoding="utf-8")


def test_only_lab_reports_can_be_uploaded(services):
    with pytest.raises(NotAllowed):
        services.labs.submit_upload("labs.exe", b64(b"x"))


def test_a_broken_upload_is_refused_in_plain_words(services):
    with pytest.raises(NotAllowed, match="didn't arrive whole"):
        services.labs.submit_upload("labs.pdf", "not base64!!")


def test_an_uploaded_book_lands_on_her_shelves(services, tmp_path):
    book = tmp_path / "herbal.pdf"
    make_pdf(book, ["Nettle supports iron stores and is gently drying."], first_label=3)
    result = services.library.add_upload("herbal.pdf", b64(book.read_bytes()))
    assert result["status"] == "indexed"
    assert (services.settings.books_dir / "herbal.pdf").exists()


def test_a_different_book_with_the_same_name_is_kept_separately(services, tmp_path):
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    first.write_text("Chamomile is relaxant and carminative. " * 20)
    second.write_text("Yarrow is a bitter and astringent herb. " * 20)
    services.library.add_upload("herbal.txt", b64(first.read_bytes()))
    services.library.add_upload("herbal.txt", b64(second.read_bytes()))
    assert sorted(p.name for p in services.settings.books_dir.iterdir()) == ["herbal-2.txt", "herbal.txt"]


def test_book_names_are_made_safe():
    assert safe_name(r"..\..\evil:name?.pdf") == "evil_name_.pdf"
