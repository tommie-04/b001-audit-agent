from pathlib import Path

import pytest

from app.demo_case import read_demo


def test_only_materials_below_the_input_directory_can_be_loaded(tmp_path):
    from app.demo_case import material_path
    with pytest.raises(ValueError, match="relative"):
        material_path(tmp_path, "../outside.png")
    with pytest.raises(ValueError, match="relative"):
        material_path(tmp_path, "/another/image.png")
    assert material_path(tmp_path, "a/b.png") == tmp_path / "a/b.png"
