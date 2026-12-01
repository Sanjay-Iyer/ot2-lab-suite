"""Offline output-root regression for the observed WORK Windows path failure."""
from pathlib import Path,PureWindowsPath

import pytest
import yaml

from src.agents.dye_demo.component_ablation.standardized import collection_output_root
from src.agents.dye_demo.component_ablation.standardized_support import CONDITIONS
from src.agents.dye_demo.model import REPO


@pytest.mark.parametrize('modular',[True,False])
def test_work_profile_uses_short_root_for_both_studies(modular):
    profile=yaml.safe_load((REPO/'configs/work/agent.yaml').read_text(encoding='utf-8'))
    assert str(PureWindowsPath(profile['ablation_output_root']))==r'C:\01_agents'
    assert collection_output_root(None,profile,modular=modular)==Path(profile['ablation_output_root'])


def test_explicit_output_override_and_home_defaults_are_preserved(tmp_path):
    profile={'ablation_output_root':r'C:\01_agents'}
    assert collection_output_root(tmp_path,profile,modular=True)==tmp_path
    assert collection_output_root(Path('custom_results'),profile,modular=True)==REPO/'custom_results'
    assert collection_output_root(None,{},modular=True)==REPO/'ablation_results_generalized'
    assert collection_output_root(None,{},modular=False)==REPO/'ablation_results_standardized'


@pytest.mark.parametrize('condition',list(CONDITIONS))
@pytest.mark.parametrize('part',['part1_initial_experiment','part2_recalled_experiment'])
def test_short_work_root_keeps_evidence_below_traditional_windows_limits(condition,part):
    for experiment in ('A','B','C'):
        root=PureWindowsPath(r'C:\01_agents\controls')/experiment/'20261130_204007_996369'
        attempt=root/f'experiment_{experiment}'/condition/'trial_001'/part/'agent_tool_builds/build_01/simulation_attempts'/('a'*32)
        assert len(str(attempt))<248
        assert len(str(attempt/'simulation.log'))<260
    old=PureWindowsPath(r'C:\Code\opentrons_home\versions\git\ot2-lab-suite\ablation_results_generalized\separate_controls\A\20261130_204007_996369\experiment_A\01_control\trial_001\part1_initial_experiment\agent_tool_builds\build_01\simulation_attempts')/('a'*32)
    assert len(str(old))==260
