from bmxv.preview import EXAMPLE_PROMPT, matches
from bmxv.store import example


def test_matches_only_applicable_tips():
    archive = example()
    assert [t.id for t in matches(archive, EXAMPLE_PROMPT)] == ["load-assets", "capture-frame", "side-light"]
    assert [t.id for t in matches(archive, "Why is my exported Three.js canvas blank?")] == ["capture-frame"]
    assert [t.id for t in matches(archive, EXAMPLE_PROMPT + " Use a transparent background.")] == ["load-assets", "capture-frame"]
    assert not matches(archive, "How do I groom a white Maltese?")
    assert not matches(archive, "Generate an image using NotThree.js.")


def test_repeated_advice_does_not_interrupt_again():
    archive = example()
    full = EXAMPLE_PROMPT + " " + " ".join(t.text for t in matches(archive, EXAMPLE_PROMPT))
    assert not matches(archive, full)


def test_a_second_topic_can_be_matched():
    assert [t.id for t in matches(example(), "Summarize my customer call notes")] == ["trace-quotes"]


def test_terminal_task_and_edit_preserve_multiline_text(monkeypatch, capsys):
    import io
    import sys
    from bmxv.cli import main

    class Terminal(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setattr(sys, "argv", ["bmxv", "demo"])
    monkeypatch.setattr(sys, "stdin", Terminal("e\nRevised task\nSecond line\n.\n"))
    assert main() == 0
    assert "Selected prompt\nRevised task\nSecond line" in capsys.readouterr().out
