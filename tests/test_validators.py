import re

import pytest

from makid_mcp import validators


def test_iso_now_format():
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$", validators.iso_now())


def test_normalize_genre_lowercases_and_trims():
    assert validators.normalize_genre("  Drum & Bass  ") == "drum & bass"


def test_normalize_tag_capitalizes_first_only():
    assert validators.normalize_tag("video-Game") == "Video-Game"
    assert validators.normalize_tag("dark") == "Dark"


def test_normalize_status_preserves_case():
    assert validators.normalize_status("  needs composition ") == "needs composition"


@pytest.mark.parametrize("bad", ["", "  "])
def test_empty_names_rejected(bad):
    for fn in (validators.normalize_genre, validators.normalize_tag, validators.normalize_status):
        with pytest.raises(ValueError):
            fn(bad)


def test_validate_color_normalizes_uppercase_and_hash():
    assert validators.validate_color("6495ed") == "#6495ED"
    assert validators.validate_color("#8e7cc3") == "#8E7CC3"


@pytest.mark.parametrize("bad", ["#12345", "#GGGGGG", "blue", "#1234567"])
def test_validate_color_rejects_bad(bad):
    with pytest.raises(ValueError):
        validators.validate_color(bad)


@pytest.mark.parametrize("good", ["C", "Cm", "F#", "Ebm", "B", "Bm"])
def test_valid_keys_pass(good):
    assert validators.validate_key(good) == good


def test_validate_key_rejects_and_suggests_enharmonic():
    with pytest.raises(ValueError, match="C#"):
        validators.validate_key("Db")


def test_suggest_key_handles_words_and_enharmonics():
    assert validators.suggest_key("C minor") == "Cm"
    assert validators.suggest_key("Cmaj") == "C"
    assert validators.suggest_key("Dbm") == "C#m"
    assert validators.suggest_key("Cmixolydian") is None  # modes are not guessed


def test_validate_tier_uppercases():
    assert validators.validate_tier("a") == "A"
    with pytest.raises(ValueError):
        validators.validate_tier("Z")


def test_validate_progress():
    assert validators.validate_progress("completed") == "COMPLETED"
    with pytest.raises(ValueError):
        validators.validate_progress("done")
