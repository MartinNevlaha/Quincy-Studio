def test_write_gallery_regeneration_removes_unreferenced_previews(tmp_path):
    import pytest

    image = pytest.importorskip("PIL.Image")
    from scripts.quincydraw_pilot_review import write_gallery

    previews = tmp_path / "previews"
    previews.mkdir()
    image.new("RGB", (12, 12)).save(previews / "sample.png")
    sample = {"valid": True, "sample": "sample"}
    results = {"Quincy": {"by_class": {"bicycle": {"candidates": [sample, sample]}}}}
    write_gallery(tmp_path, results, ["bicycle"])

    results["Quincy"]["by_class"]["bicycle"]["candidates"][1] = {"valid": False}
    write_gallery(tmp_path, results, ["bicycle"])

    assert sorted(path.name for path in (tmp_path / "review-images").iterdir()) == ["01-A-1.png"]
