"""Data loaders for the I6 variants: Flex deck, method cards, membrane catalogue, actor models and the registry."""
from __future__ import annotations
import copy
from functools import lru_cache
import json
import os
from pathlib import Path
import subprocess
import sys
import yaml

from ...benchmark_v5.definitions import REPO

CONFIG = REPO/'configs'/'experiments'/'i6_variants'
SKILL_ROOT = REPO/'skills'/'i6'
DOWNSTREAM_SKILLS = {'sample_traceability': REPO/'skills'/'v5'/'sample_traceability.md'}


def _yaml(path):
    return yaml.safe_load(Path(path).read_text(encoding='utf-8'))


def registry():
    return _yaml(CONFIG/'variants.yaml')


VERSION = registry()['version']
VARIANT_NAMES = tuple(registry()['variants'])


def deck():
    return _yaml(CONFIG/'deck_flex.yaml')


def method_cards():
    return sorted(p.stem for p in (CONFIG/'method_cards').glob('*.yaml'))


def method_card(name):
    path = CONFIG/'method_cards'/f'{name}.yaml'
    if name not in method_cards():
        raise ValueError(f'Unknown method card {name!r}; available: {method_cards()}')
    return _yaml(path)


def catalogue():
    return _yaml(CONFIG/'membrane_catalogue.yaml')


def actors():
    return _yaml(CONFIG/'actors.yaml')


def variant(name):
    try:
        return dict(copy.deepcopy(registry()['variants'][name]), name=name)
    except KeyError:
        raise ValueError(f'Unknown I6 variant {name!r}; available: {list(VARIANT_NAMES)}') from None


def hardware(name):
    """The initial lab config of one session: the shared deck plus the variant's identity."""
    cfg = deck()
    cfg['i6_variant'] = variant(name)
    cfg['i6_plan'] = {}
    return cfg


def files():
    """Every data and skill file that defines the family (for implementation fingerprints)."""
    paths = sorted(CONFIG.rglob('*.yaml')) + sorted(p for p in SKILL_ROOT.rglob('*') if p.is_file() and p.suffix in
                                                     ('.md', '.json', '.py'))
    return paths + list(DOWNSTREAM_SKILLS.values())


class SimulatorMismatch(RuntimeError):
    """The interpreter offered for the I6-A..D simulator is missing or has the wrong opentrons release."""


_PROBE = ("import numpy\nif not hasattr(numpy, 'trapz'): numpy.trapz = numpy.trapezoid\n"
          "import json, opentrons\nfrom opentrons.protocols.api_support.definitions import MAX_SUPPORTED_VERSION\n"
          "print(json.dumps(dict(version=opentrons.__version__, max_api=str(MAX_SUPPORTED_VERSION))))")


def _version(text):
    return tuple(int(x) for x in str(text).split('.')[:2])


def _conda_candidates(env):
    roots = []
    if os.environ.get('CONDA_EXE'):
        roots.append(Path(os.environ['CONDA_EXE']).resolve().parents[1])
    prefix = Path(sys.prefix)
    roots.append(prefix.parent.parent if prefix.parent.name == 'envs' else prefix)
    roots += [Path.home()/name for name in ('miniconda3', 'anaconda3', 'miniforge3')]
    for root in dict.fromkeys(roots):
        for exe in (root/'envs'/env/'python.exe', root/'envs'/env/'bin'/'python'):
            if exe.is_file():
                return str(exe)
    return None


@lru_cache(maxsize=8)
def probe_simulator(python):
    """The opentrons release and maximum apiLevel of one interpreter, checked against the pin."""
    pin, api_level = registry()['simulator'], str(deck()['api_level'])
    # Same isolated config dir as the simulator harness: importing opentrons must never rewrite the tracked
    # robot_data config (src/core/config.py points OT_API_CONFIG_DIR there for the robot tools).
    isolated = REPO/'.test_tmp'/'opentrons-simulator'
    isolated.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OT_API_CONFIG_DIR=str(isolated))
    try:
        done = subprocess.run([python, '-c', _PROBE], capture_output=True, text=True, timeout=180, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SimulatorMismatch(f'I6-A..D simulator {python} could not run: {exc}') from None
    lines = [l for l in done.stdout.splitlines() if l.startswith('{')]
    if done.returncode or not lines:
        raise SimulatorMismatch(f'I6-A..D simulator {python} cannot import opentrons: {done.stderr.strip()[-400:]}')
    found = json.loads(lines[-1])
    if found['version'] != pin['opentrons_version']:
        raise SimulatorMismatch(
            f"I6-A..D need opentrons {pin['opentrons_version']} (Flex, apiLevel {api_level}); {python} has opentrons "
            f"{found['version']}. Pass --flex-simulator-python or set {pin['env_var']} to the opentrons "
            f"{pin['opentrons_version']} interpreter. I6_legacy and the ablations keep their own simulators.")
    if _version(found['max_api']) < _version(api_level):
        raise SimulatorMismatch(f"{python} supports apiLevel <= {found['max_api']}, below the variants' {api_level}")
    return dict(python=str(Path(python)), opentrons_version=found['version'], max_api_level=found['max_api'],
                api_level=api_level, robot_type=deck()['robot_type'])


def flex_simulator(explicit=None):
    """Pinned I6-A..D simulator: explicit path, else the env var, else the configured conda env. Never sys.executable
    by default; the chosen interpreter must have the pinned opentrons release."""
    pin = registry()['simulator']
    if explicit:
        python, chosen = explicit, '--flex-simulator-python'
    elif os.environ.get(pin['env_var']):
        python, chosen = os.environ[pin['env_var']], pin['env_var']
    else:
        python, chosen = _conda_candidates(pin['conda_env']), f"conda env {pin['conda_env']!r}"
    if not python:
        raise SimulatorMismatch(
            f"No opentrons {pin['opentrons_version']} interpreter found for I6-A..D. Pass --flex-simulator-python "
            f"or set {pin['env_var']} (expected conda env {pin['conda_env']!r}).")
    return dict(probe_simulator(str(python)), selected_by=chosen)
