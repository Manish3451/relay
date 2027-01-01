"""Every job starts with a whole prompt the business can read and edit."""

from app.agents.templates import TEMPLATES

SECTIONS = ["WHO YOU ARE", "YOUR GOAL", "HOW YOU SOUND", "HOW A CALL GOES", "RULES", "NEVER"]


def test_every_template_has_the_whole_prompt() -> None:
    for t in TEMPLATES.values():
        for section in SECTIONS:
            assert section in t.spec.prompt, (t.template, section)
        assert len(t.spec.prompt) < 8000  # AgentSpec.prompt max_length
