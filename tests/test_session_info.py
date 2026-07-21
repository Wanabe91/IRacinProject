from iracing_coach.session_info import parse

from conftest import SAMPLE_SESSION_INFO


def test_reads_track_fields():
    info = parse(SAMPLE_SESSION_INFO)
    assert info.track_name == "testtrack short"
    assert info.track_display_name == "Test Circuit"
    assert info.track_config == "Short"
    assert info.track_length_m == 2000.0
    assert info.track_num_turns == 3


def test_picks_car_by_driver_index_not_first_entry():
    """В ростере до сотни машин, и первая — почти никогда не твоя."""
    info = parse(SAMPLE_SESSION_INFO)
    assert info.driver_car_idx == 7
    assert info.car_path == "testcar"
    assert info.car_screen_name == "Test Car GT3"


def test_survives_colons_and_quotes_in_driver_names():
    """Строгий YAML-парсер на таких именах падает — свой не должен."""
    assert parse(SAMPLE_SESSION_INFO).car_screen_name == "Test Car GT3"


def test_maps_session_numbers_to_types():
    assert parse(SAMPLE_SESSION_INFO).sessions == {0: "Practice", 1: "Race"}


def test_reads_sector_marks():
    assert parse(SAMPLE_SESSION_INFO).sector_start_pcts == (0.0, 0.5)


def test_missing_fields_do_not_raise():
    info = parse("---\nWeekendInfo:\n TrackName: bare\n...")
    assert info.track_name == "bare"
    assert info.car_screen_name == "Unknown car"
    assert info.sessions == {}
