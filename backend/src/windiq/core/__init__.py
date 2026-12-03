"""Pure domain core: quality checks and yield calculation. No IO."""

from windiq.core.aep import aggregate, compute_yield
from windiq.core.models import (
    CleanHour,
    CleaningResult,
    DirectionSector,
    EnergyFigures,
    GapPolicy,
    InvalidInputError,
    Losses,
    LossStep,
    MastInfo,
    MonthlyYield,
    NoDataError,
    PowerCurvePoint,
    QualityFlag,
    RawMeasurement,
    SiteParams,
    Turbine,
    WindSpeedBin,
    YieldResult,
)
from windiq.core.quality import clean

__all__ = [
    "CleanHour",
    "CleaningResult",
    "DirectionSector",
    "EnergyFigures",
    "GapPolicy",
    "InvalidInputError",
    "LossStep",
    "Losses",
    "MastInfo",
    "MonthlyYield",
    "NoDataError",
    "PowerCurvePoint",
    "QualityFlag",
    "RawMeasurement",
    "SiteParams",
    "Turbine",
    "WindSpeedBin",
    "YieldResult",
    "aggregate",
    "clean",
    "compute_yield",
]
