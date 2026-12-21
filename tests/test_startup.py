from hergomesh.__main__ import supports_python


def test_runtime_version_guard_matches_the_declared_python_minimum():
    assert not supports_python((3, 11))
    assert supports_python((3, 12))
    assert supports_python((3, 13))
