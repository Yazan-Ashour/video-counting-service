"""Unit tests for environment parsing in the settings."""

from app.core.config import Settings, read_classes, read_list


def test_read_list_splits_and_trims():
    assert read_list("UNSET_LIST_VARIABLE", " a, b ,,c ") == ("a", "b", "c")


def test_read_classes_parses_pairs():
    assert read_classes("UNSET_CLASSES_VARIABLE", "0:person, 2:car") == {0: "person", 2: "car"}


def test_target_classes_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("TARGET_CLASSES", "2:car")
    assert Settings().target_classes == {2: "car"}


def test_defaults_cover_the_standard_classes():
    assert Settings().target_classes[0] == "person"
    assert len(Settings().target_classes) == 6


def test_jwt_algorithm_is_configurable(monkeypatch):
    monkeypatch.setenv("JWT_ALGORITHM", "HS512")
    assert Settings().jwt_algorithm == "HS512"