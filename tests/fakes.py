"""Подставной irDataClient для тестов онлайн-слоя (сеть не нужна).

Отдаёт заготовленные каталоги/профиль/ассеты и записывает вызовы. Имена методов
повторяют `iracingdataapi` (см. webdata/client._ir_data_client)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FakeIrClient:
    cust_id: int = 42
    calls: list[str] = field(default_factory=list)

    def _log(self, name: str) -> None:
        self.calls.append(name)

    def member_info(self) -> dict:
        self._log("member_info")
        return {"cust_id": self.cust_id, "display_name": "Test Driver"}

    def get_cars(self) -> list[dict]:
        self._log("get_cars")
        return [
            {"car_id": 111, "car_dirpath": "rt2000", "car_name": "Skip Barber RT2000",
             "categories": ["road"]},
            {"car_id": 222, "car_dirpath": "mx5 mx52016", "car_name": "Mazda MX-5",
             "categories": ["road"]},
        ]

    def get_tracks(self) -> list[dict]:
        self._log("get_tracks")
        return [
            {"track_id": 18, "track_dirpath": "okayama\\full", "track_name": "Okayama",
             "config_name": "Full", "category": "road", "track_config_length": 3.703,
             "corners_per_lap": 13},
        ]

    def get_tracks_assets(self) -> dict:
        self._log("get_tracks_assets")
        return {
            "18": {
                "track_map": "https://dqfp1ltauwzas.cloudfront.net/public/track-maps/18/",
                "track_map_layers": {
                    "background": "background.svg", "inactive": "inactive.svg",
                    "active": "active.svg", "pitroad": "pitroad.svg",
                    "start-finish": "start-finish.svg", "turns": "turns.svg",
                },
            }
        }

    def stats_member_career(self, cust_id: int) -> dict:
        self._log("stats_member_career")
        return {"stats": [{"category": "Road", "starts": 120, "wins": 8, "avg_finish_position": 6.2}]}

    def member_profile(self, cust_id: int) -> dict:
        self._log("member_profile")
        return {"member_info": {"display_name": "Test Driver", "member_since": "2019"}}

    def stats_member_recent_races(self, cust_id: int) -> dict:
        self._log("stats_member_recent_races")
        return {"races": [{"series_name": "GT3 Challenge", "finish_position": 3, "start_time": "2026-07-20"}]}

    def member_chart_data(self, cust_id: int, category_id: int = 2, chart_type: int = 1) -> dict:
        self._log("member_chart_data")
        return {"data": [{"when": "2026-06-01", "value": 3200}, {"when": "2026-07-01", "value": 3420}]}

    def lookup_licenses(self) -> list[dict]:
        self._log("lookup_licenses")
        return [{"license_group": 3, "group_name": "Class A"}]


@dataclass
class FakeG61Client:
    """Подставной Garage61Client для тестов онлайн-слоя Garage61 (сеть не нужна).

    Отдаёт заготовленные ответы и записывает вызовы. Имена методов повторяют
    `garage61api.client.Garage61Client` (см. garage61/client._garage61_client).

    Поля ``laps_data``/``csv_by_id``/``raise_on_laps`` позволяют настроить ответ
    ``laps()`` и ``lap_csv()`` под конкретный сценарий: пустой список, несколько
    кругов с разными временами, сетевая ошибка (эмуляция «нет Pro»).
    """

    token: str = ""
    calls: list[str] = field(default_factory=list)
    #: Ответ ``laps()`` по умолчанию — один круг; тест может переопределить.
    laps_data: list[dict] = field(
        default_factory=lambda: [{"id": "lap-1", "lapTime": 83.5}]
    )
    #: ``lap_csv(lap_id)`` по ``lap_id``; дефолт — минимальный валидный CSV.
    csv_by_id: dict[str, str] = field(default_factory=dict)
    #: Если выставлен — ``laps()`` поднимает это исключение (эмуляция сети/Pro).
    raise_on_laps: Exception | None = None
    #: Если выставлен — ``me_statistics()`` поднимает это исключение.
    raise_on_stats: Exception | None = None
    #: Ответ ``me_statistics()``; тест может переопределить под сценарий.
    stats_data: list[dict] = field(
        default_factory=lambda: [{"platform": "iracing", "cars": 1, "tracks": 1, "laps": 10}]
    )
    #: Каталоги для тестов моста по имени (``ids.name_match``).
    cars_data: list[dict] = field(
        default_factory=lambda: [{"id": 1, "name": "Skip Barber RT2000"}]
    )
    tracks_data: list[dict] = field(
        default_factory=lambda: [{"id": 18, "name": "Okayama"}]
    )

    def _log(self, name: str) -> None:
        self.calls.append(name)

    def set_token(self, new_token: str) -> None:
        self._log("set_token")
        self.token = new_token

    def me(self) -> dict:
        self._log("me")
        return {"id": "u-1", "firstName": "Test", "lastName": "Driver"}

    def me_accounts(self, rating_history: bool = False) -> list[dict]:
        self._log("me_accounts")
        return [{"platform": "iracing", "id": "123456"}]

    def me_statistics(self, date_start=None, date_end=None,
                      cars=None, tracks=None) -> list[dict]:
        self._log("me_statistics")
        if self.raise_on_stats is not None:
            raise self.raise_on_stats
        return self.stats_data

    def teams(self, **kwargs) -> list[dict] | dict:
        self._log("teams")
        return [{"id": "t-1", "name": "Test Team"}]

    def car_groups(self) -> list[dict]:
        self._log("car_groups")
        return [{"id": 1, "name": "Skippy"}]

    def cars(self) -> list[dict]:
        self._log("cars")
        return self.cars_data

    def platforms(self) -> list[dict]:
        self._log("platforms")
        return [{"id": 1, "name": "iracing"}]

    def tracks(self) -> list[dict]:
        self._log("tracks")
        return self.tracks_data

    def laps(self, **kwargs) -> list[dict]:
        self._log("laps")
        if self.raise_on_laps is not None:
            raise self.raise_on_laps
        return self.laps_data

    def lap_csv(self, lap_id: str) -> str:
        self._log("lap_csv")
        if lap_id in self.csv_by_id:
            return self.csv_by_id[lap_id]
        return "LapDist,SessionTime,Speed\n0,0,80\n4000,90,140\n"
