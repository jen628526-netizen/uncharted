from uncharted.models.null_adapter import NullAdapter
from uncharted.models.registry import AdapterRegistry


def test_register_and_bind():
    reg = AdapterRegistry()
    reg.register_adapter("null", NullAdapter())
    reg.bind_role("hypothesis_generator", "null")
    assert reg.has_role("hypothesis_generator")
    assert reg.for_role("hypothesis_generator").descriptor.name == "null"


def test_missing_role_raises():
    reg = AdapterRegistry()
    try:
        reg.for_role("nope")
        assert False, "expected KeyError"
    except KeyError:
        pass


def test_skeptic_independence_false_with_same_provider():
    reg = AdapterRegistry()
    reg.register_adapter("null", NullAdapter())
    reg.bind_role("hypothesis", "null")
    reg.bind_role("skeptic", "null")
    assert reg.assert_skeptic_independence() is False
