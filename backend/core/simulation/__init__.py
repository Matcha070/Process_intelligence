"""What-if simulation (Phase 5, ADR-017). Domain-agnostic: no activity names here."""

from core.simulation.analysis import compare_scenarios, sensitivity_analysis
from core.simulation.model import (
    Scenario,
    ScenarioChange,
    SimulationModel,
    build_simulation_model,
    compile_scenario,
)

__all__ = [
    "Scenario",
    "ScenarioChange",
    "SimulationModel",
    "build_simulation_model",
    "compare_scenarios",
    "compile_scenario",
    "sensitivity_analysis",
]
