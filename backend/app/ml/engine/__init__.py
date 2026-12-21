"""Cost-intelligence engine — reused OSS architecture, PulseLine governance.

Layout
------
``feature_spec``   ordered feature contract for the INR pricing model
``preprocessing``  deterministic encoder (no pandas dependency)
``registry``       model zoo: median baseline / ridge / random forest / xgboost / lightgbm
``metrics``        point + interval metrics
``intervals``      quantile models with a residual-quantile fallback
``explain``        SHAP adapter plus a model-agnostic perturbation fallback
``trainer``        comparison harness, governance gates, bundle persistence
``runtime``        bundle loading, cached prediction, hard serving guard
``sparcs_benchmark`` US research benchmark adapter (USD, never served as INR)

Architecture adapted from "Hospital Inpatient Cost Predictor v2" by Karthik Mulugu
(MIT licence — see ``THIRD_PARTY_NOTICES.md``). No upstream weights, data or
dependencies are reused: the upstream artifacts are not published and its target
(USD total inpatient discharge cost) is not transferable to an INR procedure price.
"""
from __future__ import annotations

ENGINE_NAME = "pulseline_cost_intelligence"
ENGINE_VERSION = "1.0.0"
UPSTREAM_REPOSITORY = (
    "https://github.com/Karthik0809/"
    "Predicting-Hospital-Inpatient-Costs-Using-Machine-Learning"
)
UPSTREAM_LICENSE = "MIT"

__all__ = ["ENGINE_NAME", "ENGINE_VERSION", "UPSTREAM_REPOSITORY", "UPSTREAM_LICENSE"]
