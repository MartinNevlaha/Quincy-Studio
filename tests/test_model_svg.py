import pytest

from quincy_studio.authoring.validation import validate_drawing
from quincy_studio.importers.model_svg import model_svg_to_paths


def test_model_svg_ignores_definitions_and_supports_arcs_and_group_transforms():
    pytest.importorskip("fontTools")
    svg = """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
      <defs><path id="unused" d="M 0 0 H 100"/></defs>
      <g transform="translate(20,25)">
        <path d="M 0 20 A 20 20 0 1 1 40 20 A 20 20 0 1 1 0 20 Z"/>
        <line x1="20" y1="8" x2="20" y2="20"/>
      </g>
    </svg>
    """
    paths = model_svg_to_paths(svg)
    assert len(paths) == 2
    loop, hand = paths
    assert len(loop) > 10 and loop[0] == loop[-1]
    assert hand[1] == pytest.approx((3, 14))
    assert not validate_drawing(paths)


@pytest.mark.parametrize("value", ['<use href="#external"/>', '<image href="https://example.com"/>'])
def test_model_svg_rejects_reference_elements(value):
    pytest.importorskip("fontTools")
    with pytest.raises(ValueError, match="unsupported SVG element"):
        model_svg_to_paths(f'<svg>{value}</svg>')
