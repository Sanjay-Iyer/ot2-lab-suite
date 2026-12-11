"""Gemini demo choices and endpoint routing, with no SDK or credential loading."""
from __future__ import annotations

import argparse
import os

DEMO_MODELS = {
    "neon": "gemini-4-neon",
    "carbon": "gemini-4-carbon",
    "hydrogen": "gemini-4-hydrogen",
}
DEFAULT_MODEL = DEMO_MODELS["neon"]
DEFAULT_LOCATION = "us"


def vertex_host(location: str) -> str:
    """Use jurisdictional endpoints for multi-regions, regional hosts otherwise."""
    location = location.strip().lower()
    if location in {"us", "eu"}:
        return f"aiplatform.{location}.rep.googleapis.com"
    if location == "global":
        return "aiplatform.googleapis.com"
    return f"{location}-aiplatform.googleapis.com"


def model_name(value: str) -> str:
    value = value.strip()
    if not value:
        raise argparse.ArgumentTypeError("model must not be empty")
    return DEMO_MODELS.get(value.lower(), value)


def add_llm_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", type=model_name, default=None,
                        help="Gemini model or preset: neon (balanced), carbon (deep reasoning), "
                             "hydrogen (fast). Presets select Vertex location us; otherwise retain .env.")
    parser.add_argument("--location", default=None,
                        help="Process-local Vertex location override, e.g. us or us-central1.")


def apply_llm_overrides(model: str | None, location: str | None) -> None:
    """Override this process only; keep provider, credentials and .env intact."""
    if model is not None:
        model = model_name(model)
        os.environ["GEMINI_MODEL"] = model
        if model in DEMO_MODELS.values() and location is None:
            os.environ["GOOGLE_CLOUD_LOCATION"] = DEFAULT_LOCATION
    if location is not None:
        location = location.strip().lower()
        if not location:
            raise ValueError("location must not be empty")
        os.environ["GOOGLE_CLOUD_LOCATION"] = location
