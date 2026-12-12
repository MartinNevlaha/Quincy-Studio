"""TDD tests for streaming .ias parsing, serialization and path rules."""

from __future__ import annotations

import inspect
from itertools import islice
from pathlib import Path

import pytest

from quincy_formats import (
    IasPathError,
    IasProgram,
    IasSyntaxError,
    IasTooLargeError,
    iter_ias_lines,
    normalize_ias_path,
    parse_ias,
    serialize_ias,
    write_ias,
)

QUIZ_LINE = "{[C:z][a:/mini/correct.snd][b:/mini/retry.snd][c:/mini/answer.pmd][e:/mini/tip.snd]}"


def test_parse_ias_synthetic_fixture_returns_instructions_with_columns(synthetic_fixture_dir: Path):
    program = parse_ias(synthetic_fixture_dir / "mini.ias")

    assert str(program.source).endswith("mini.ias")
    assert len(program.lines) == 3
    first = program.lines[0]
    assert first.number == 1
    assert first.instructions[0].op == "P"
    assert first.instructions[0].path == "/mini/intro.snd"
    assert first.instructions[0].line_no == 1
    assert first.instructions[0].column == 2
    assert program.lines[1].instructions == ()
    assert program.lines[1].number == 2

    quiz = program.lines[2].instructions
    assert [instruction.op for instruction in quiz] == ["C", "a", "b", "c", "e"]
    assert quiz[0].arg == "z"
    assert quiz[0].path is None
    assert [instruction.column for instruction in quiz] == [2, 7, 28, 47, 67]


def test_parse_ias_blank_lines_preserve_line_numbers():
    source = "\n{[P:/a/x.snd]}\n\n{[B:]}\n"

    program = parse_ias(source, source_name="inline.ias")

    assert program.source == "inline.ias"
    assert [line.number for line in program.lines] == [1, 2, 3, 4]
    assert [len(line.instructions) for line in program.lines] == [0, 1, 0, 1]
    assert program.lines[3].instructions[0].op == "B"
    assert program.lines[3].instructions[0].arg == ""


def test_parse_ias_quiz_line_parses_c_a_b_c_e():
    program = parse_ias(QUIZ_LINE, source_name="quiz.ias")

    ops = [instruction.op for instruction in program.lines[0].instructions]
    paths = [instruction.path for instruction in program.lines[0].instructions]
    assert ops == ["C", "a", "b", "c", "e"]
    assert paths[1:] == [
        "/mini/correct.snd",
        "/mini/retry.snd",
        "/mini/answer.pmd",
        "/mini/tip.snd",
    ]


def test_iter_ias_lines_streams_large_program_without_materializing(tmp_path: Path):
    path = tmp_path / "large.ias"
    path.write_text("{*[D:/testimg/S01.pmd]}\n".replace("*", "") * 100_000, encoding="ascii")

    lines = iter_ias_lines(path)

    assert inspect.isgenerator(lines)
    first = list(islice(lines, 3))
    assert [line.number for line in first] == [1, 2, 3]
    assert first[0].instructions[0].path == "/testimg/S01.pmd"
    with pytest.raises(IasTooLargeError) as excinfo:
        parse_ias(path, max_lines=10)
    assert excinfo.value.line_count == 11
    assert excinfo.value.max_lines == 10


def test_parse_ias_unknown_op_raises_ias_syntax_error():
    with pytest.raises(IasSyntaxError) as excinfo:
        parse_ias("{[X:/mini/a.snd]}", source_name="bad.ias")

    assert excinfo.value.line_no == 1
    assert "op" in str(excinfo.value).lower()
    assert "bad.ias" in str(excinfo.value)


def test_parse_ias_unclosed_brace_raises_ias_syntax_error():
    with pytest.raises(IasSyntaxError) as excinfo:
        parse_ias("{[P:/mini/a.snd]}\n{[P:/mini/a.snd]", source_name="bad.ias")

    assert excinfo.value.line_no == 2
    assert "brace" in str(excinfo.value).lower()


def test_parse_ias_missing_bracket_or_colon_raises_ias_syntax_error():
    for source in ("{P:/mini/a.snd}", "{[P:/mini/a.snd}", "{[P]}"):
        with pytest.raises(IasSyntaxError):
            parse_ias(source, source_name="bad.ias")


def test_parse_ias_quiz_missing_branch_raises_ias_syntax_error():
    with pytest.raises(IasSyntaxError) as excinfo:
        parse_ias("{[C:z][a:/mini/a.snd]}", source_name="bad.ias")

    assert "a/b/c/e" in str(excinfo.value)


def test_parse_ias_traversal_path_raises_ias_path_error():
    with pytest.raises(IasPathError) as excinfo:
        parse_ias("{[P:/mini/../a.snd]}", source_name="bad.ias")

    assert excinfo.value.line_no == 1
    assert "bad.ias" in str(excinfo.value)
    assert "../a.snd" in str(excinfo.value)


def test_parse_ias_nonempty_b_arg_raises_ias_syntax_error():
    with pytest.raises(IasSyntaxError) as excinfo:
        parse_ias("{[B:x]}", source_name="bad.ias")

    assert "empty" in str(excinfo.value).lower()


def test_parse_ias_non_ascii_c_arg_raises_ias_syntax_error():
    with pytest.raises(IasSyntaxError) as excinfo:
        parse_ias("{[C:\u017e]}", source_name="bad.ias")

    assert "ASCII" in str(excinfo.value)


def test_normalize_ias_path_returns_canonical_sd_path():
    assert normalize_ias_path("/mini/S00.snd") == "/mini/S00.snd"
    assert normalize_ias_path("mini/S00.PMD") == "/mini/S00.PMD"
    assert normalize_ias_path("S00.snd", card_folder="strawbe") == "/strawbe/S00.snd"


@pytest.mark.parametrize(
    "raw",
    ["", "/", "..", "../a.snd", "/mini/../a.snd", "/mini/./a.snd",
     "\\mini\\a.snd", "//server/share/a.snd", "C:/a.snd", "/mini//a.snd", "/mini/a.snd/"],
)
def test_normalize_ias_path_unsafe_path_raises_ias_path_error(raw: str):
    with pytest.raises(IasPathError) as excinfo:
        normalize_ias_path(raw)

    assert excinfo.value.token == raw


def test_serialize_ias_roundtrip_is_byte_identical(synthetic_fixture_dir: Path):
    path = synthetic_fixture_dir / "mini.ias"
    program = parse_ias(path)

    assert serialize_ias(program).encode("ascii") == path.read_bytes()


def test_write_ias_roundtrip_is_byte_identical(synthetic_fixture_dir: Path, tmp_path: Path):
    path = synthetic_fixture_dir / "mini.ias"
    original = path.read_bytes()

    write_ias(tmp_path / "copy.ias", parse_ias(path))

    assert (tmp_path / "copy.ias").read_bytes() == original


def test_serialize_ias_without_trailing_newline_stays_without_one():
    text = "{[P:/mini/a.snd]}\n\n{[B:]}"
    program = parse_ias(text, source_name="inline.ias")
    assert isinstance(program, IasProgram)

    assert serialize_ias(program) == text


def test_iter_ias_lines_reference_testbur_streams_first_lines(reference_roots: list[Path]):
    candidates = [root / "testbur" / "01.ias" for root in reference_roots if (root / "testbur" / "01.ias").is_file()]
    if not candidates:
        pytest.skip("reference testbur/01.ias not present")

    lines = list(islice(iter_ias_lines(candidates[0]), 5))

    assert [line.number for line in lines] == [1, 2, 3, 4, 5]
    assert lines[0].instructions[0].op == "D"
    assert lines[0].instructions[0].path == "/testimg/S01.pmd"


def test_parse_ias_reference_strawbe_program_contains_quiz(reference_roots: list[Path]):
    candidates = [root / "strawbe" / "01.ias" for root in reference_roots if (root / "strawbe" / "01.ias").is_file()]
    if not candidates:
        pytest.skip("reference strawbe/01.ias not present")

    program = parse_ias(candidates[0])

    assert len(program.lines) == 20
    assert any(
        [instruction.op for instruction in line.instructions] == ["C", "a", "b", "c", "e"]
        for line in program.lines
    )
