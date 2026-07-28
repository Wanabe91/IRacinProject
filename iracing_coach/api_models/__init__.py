"""Pydantic Response-модели для HTTP-ручек ``iracing_coach.api``.

Каждая подгруппа ручек (метрики, сессии, повороты, инженер, настройки,
auth/live) вынесена в отдельный модуль. Этот ``__init__.py`` реэкспортирует
все модели для удобства импорта в ``api.py`` (``from .api_models import X``)
и для ``codegen.py`` Этапа 2 (``from iracing_coach.api_models import *``).

Входные модели (ImportRequest, TurnEdit, TurnNote, EngineerAsk,
ProviderSettings, ProviderTestBody, AppSettingsBody, LoginBody) остаются
в ``api.py`` — это Response-этап, а не реорганизация входных схем.
"""

from __future__ import annotations

from .auth import (
    AnalyseStats,
    ImportResponse,
    LiveStatusResponse,
    AuthLoginResponse,
    SyncResponse,
    OkResponse,
    AuthStatusResponse,
    Garage61AuthorizeResponse,
    Garage61StatusResponse,
    Garage61CredentialsResponse,
)

from .engineer import (
    AiStatusResponse,
    SetupItem,
    SetupResponse,
    ThreadMeta,
    ThreadMessage,
    ThreadDetailResponse,
    ThreadRow,
)

from .metrics import (
    Finding,
    TrackMap,
    LapDetailResponse,
    LapTraceResponse,
    TurnDelta,
    CompareResponse,
    IdealSegment,
    IdealLapResponse,
)

from .sessions import (
    SessionRow,
    LapRow,
    CatalogCarRow,
    CatalogTrackRow,
    TurnRow,
)

from .settings import (
    PathValidationResponse,
    ProviderView,
    ProviderSaveResponse,
    ProviderKeyDeleteResponse,
    ProviderTestResponse,
    AppSettingsView,
    AppSettingsSaveResponse,
    SettingsResponse,
    DriverIdentity,
    FavoriteTrack,
    FavoriteCar,
    ProfileFavorites,
    ProfileSkill,
    ProfileBestLap,
    ProfileResponse,
)

from .turns import (
    TurnResponse,
    TurnNoteRow,
    DeletedResponse,
)

__all__ = [
    'AnalyseStats',
    'ImportResponse',
    'LiveStatusResponse',
    'AuthLoginResponse',
    'SyncResponse',
    'OkResponse',
    'AuthStatusResponse',
    'Garage61AuthorizeResponse',
    'Garage61StatusResponse',
    'Garage61CredentialsResponse',
    'AiStatusResponse',
    'SetupItem',
    'SetupResponse',
    'ThreadMeta',
    'ThreadMessage',
    'ThreadDetailResponse',
    'ThreadRow',
    'Finding',
    'TrackMap',
    'LapDetailResponse',
    'LapTraceResponse',
    'TurnDelta',
    'CompareResponse',
    'IdealSegment',
    'IdealLapResponse',
    'SessionRow',
    'LapRow',
    'CatalogCarRow',
    'CatalogTrackRow',
    'TurnRow',
    'PathValidationResponse',
    'ProviderView',
    'ProviderSaveResponse',
    'ProviderKeyDeleteResponse',
    'ProviderTestResponse',
    'AppSettingsView',
    'AppSettingsSaveResponse',
    'SettingsResponse',
    'DriverIdentity',
    'FavoriteTrack',
    'FavoriteCar',
    'ProfileFavorites',
    'ProfileSkill',
    'ProfileBestLap',
    'ProfileResponse',
    'TurnResponse',
    'TurnNoteRow',
    'DeletedResponse',
]
