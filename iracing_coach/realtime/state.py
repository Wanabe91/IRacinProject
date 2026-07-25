"""Состояние стинта: катящаяся история топлива и темпа, текущий прогресс круга.

Обновляется движком по каждому кадру. Расход за круг — дельта `FuelLevel` на
завершении круга; пит-круги и первый (без опорной точки) в выборку не идут, иначе
дозаправка отравит среднее. История ограничена окном `avg_laps` — стратег берёт
именно последние N кругов.
"""

from __future__ import annotations

from collections import deque

from .source import Frame


class StintState:
    def __init__(self, avg_laps: int = 3) -> None:
        self.avg_laps = avg_laps
        self.fuel_used_samples: deque[float] = deque(maxlen=avg_laps)
        self.lap_time_samples: deque[float] = deque(maxlen=avg_laps)

        # Текущие поля (последний кадр).
        self.fuel_level = 0.0
        self.lap_completed = 0
        self.lap_dist_pct = 0.0
        self.on_pit_road = False
        self.track_surface = 3
        self.session_flags = 0
        self.session_laps_remain = -1
        self.session_time_remain = -1.0
        self.last_lap_time = 0.0
        self.best_lap_time = 0.0

        # Быстрые каналы: стратегии не нужны, нужны HUD-у как признак жизни.
        self.session_time = 0.0
        self.lap = 0
        self.speed = 0.0
        self.gear = 0
        self.rpm = 0.0
        self.throttle = 0.0
        self.brake = 0.0
        self.steering = 0.0
        self.rpm_first = 0.0
        self.rpm_shift = 0.0
        self.rpm_blink = 0.0

        self._seen = False
        self._fuel_at_boundary = 0.0
        self._pit_this_lap = False

    def update(self, frame: Frame) -> None:
        if not self._seen:
            # Первый кадр — только опорная точка, расходу не с чем сравниться.
            self._seen = True
            self._fuel_at_boundary = frame.fuel_level
            self.lap_completed = frame.lap_completed

        if frame.on_pit_road:
            self._pit_this_lap = True

        if frame.lap_completed > self.lap_completed:
            if not self._pit_this_lap:
                used = self._fuel_at_boundary - frame.fuel_level
                if used > 0:
                    self.fuel_used_samples.append(round(used, 6))
                if frame.lap_last_time > 0:
                    self.lap_time_samples.append(round(frame.lap_last_time, 6))
            self._fuel_at_boundary = frame.fuel_level
            self._pit_this_lap = frame.on_pit_road
            self.lap_completed = frame.lap_completed

        self.fuel_level = frame.fuel_level
        self.lap_dist_pct = frame.lap_dist_pct
        self.on_pit_road = frame.on_pit_road
        self.track_surface = frame.track_surface
        self.session_flags = frame.session_flags
        self.session_laps_remain = frame.session_laps_remain
        self.session_time_remain = frame.session_time_remain
        self.last_lap_time = frame.lap_last_time
        self.best_lap_time = frame.lap_best_time

        self.session_time = frame.session_time
        self.lap = frame.lap
        self.speed = frame.speed
        self.gear = frame.gear
        self.rpm = frame.rpm
        self.throttle = frame.throttle
        self.brake = frame.brake
        self.steering = frame.steering
        self.rpm_first = frame.rpm_first
        self.rpm_shift = frame.rpm_shift
        self.rpm_blink = frame.rpm_blink

    def snapshot(self) -> dict:
        """Плоский снимок текущих чисел — для телеметрийного кадра и лога."""
        return {
            "fuel_level": self.fuel_level,
            "lap_completed": self.lap_completed,
            "laps_remain": self.session_laps_remain,
            "time_remain": self.session_time_remain,
            "last_lap_time": self.last_lap_time,
            "best_lap_time": self.best_lap_time,
            "on_pit_road": self.on_pit_road,
            "lap": self.lap,
            "lap_dist_pct": self.lap_dist_pct,
            "speed": self.speed,
            "gear": self.gear,
            "rpm": self.rpm,
            "throttle": self.throttle,
            "brake": self.brake,
            "steering": self.steering,
        }
