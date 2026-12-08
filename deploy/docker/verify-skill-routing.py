"""Network-free installed-candidate verification using synthetic private fixtures."""
import tempfile
from pathlib import Path

from xdsh.core.learning import LearningLedger
from xdsh.core.product_control import ProductSessionControl

with tempfile.TemporaryDirectory(prefix="xdsh-skill-routing-") as temporary:
    root = Path(temporary)
    for name, description in {
        "city-transit": "city transit current user historical project notes authority",
        "model-availability": "coding model availability",
        "model-plan": "coding plan model",
    }.items():
        path = root / ".xdsh" / "skills" / name
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text(f"---\ndescription: {description}\n---\nProcedure")
    memory = LearningLedger(root / "state")
    entry = memory.stage(7, "city transit rules", origin="test")
    memory.approve(7, entry.id)
    control = ProductSessionControl(root / "state")
    for intent in ("请查 coding plan model availability", "請查 coding plan model availability",
                   "Check coding plan model availability"):
        result = control.prepare_task(
            "test", memory.augment_task(7, intent), workspace=root, routing_task=intent,
        )
        assert set(result.selected_skills) == {"model-availability", "model-plan"}
        assert "city transit rules" in result.task
        assert '<skill name="city-transit">' not in result.task
    control.set_skill_enabled("test", workspace=root, name="model-plan", enabled=False)
    assert control.prepare_task("test", "Use model-plan", workspace=root).selected_skills == (
        "model-availability",
    )
print("installed_skill_routing=PASS; locale_cases=3; memory_retained=true; disabled_respected=true")
