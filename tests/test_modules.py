from rb_library_manager.core.capabilities import Capability
from rb_library_manager.core.modules import ModuleSpec, availability
from rb_library_manager.modules import all_modules

SPEC = ModuleSpec(
    id="test",
    title=lambda: "Test",
    description=lambda: "",
    icon="home",
    requires=frozenset({Capability.READ, Capability.WRITE}),
    create_widget=lambda context: None,
)


def test_no_library_keeps_module_enabled(qapp):
    assert availability(SPEC, None).enabled


def test_source_with_all_capabilities(qapp):
    assert availability(SPEC, {Capability.READ, Capability.WRITE, Capability.CUES}).enabled


def test_missing_capability_disables_with_reason(qapp):
    state = availability(SPEC, {Capability.READ})
    assert not state.enabled
    assert "writing to the library" in state.reason


def test_module_ids_are_unique():
    ids = [spec.id for spec in all_modules()]
    assert len(ids) == len(set(ids))
