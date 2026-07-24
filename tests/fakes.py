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
