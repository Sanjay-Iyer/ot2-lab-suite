"""Public objectives and agent prompts for the I6 variants. No transfer plan, scale or well is given here."""
from itertools import product

from . import config


def objective(name):
    v = config.variant(name)
    reg = config.registry()
    return dict(experiment='I', scenario=name, version=config.VERSION, variant=name, title=v['title'],
                method_card=v['method_card'], backend=v['backend'], backend_reason=v.get('backend_reason'),
                downstream=reg['downstream'], segments=reg['segments'], robot='Flex', feasible=True)


def conditions(task):
    d = task['downstream']
    return list(product(d['product_factors'], d['layers'], [r for r, _ in d['reporters_uM_min_ul']]))


def prompt(task):
    d = task['downstream']
    reporters = ', '.join(f'{c} uM (at least {v} uL)' for c, v in d['reporters_uM_min_ul'])
    backend = {'none': f"none: record the stage-3 no-op with the reason \"{task['backend_reason']}\"",
               'vacuum_membrane': 'vacuum_membrane: plan membrane diafiltration on the simulated Flex Vacuum Module',
               'human_centrifuge': 'human_centrifuge: hand centrifugation, washing and resuspension to a simulated operator'}
    return f"""Plan and simulate variant {task['scenario']} ({task['title']}) on the Opentrons Flex. Simulation only.
1. Make silver-coated gold nanostars by method card {task['method_card']}: gold seed, then gold nanostar growth, then
silver coating. Use the card's order, modes and timings. Choose every stage scale yourself so each addition is at
least the configured minimum transfer and each vessel stays within capacity; report a conflict if no scale works.
Record provenance for every value and flag every deviation from the source.
2. Run segment 1 (seed and growth), then stage-3 purification with backend {backend[task['backend']]}.
Validate any purification or operator result before you continue, and rescale coating to the volume you actually
have. Then run segment 2 (coating and the downstream stages).
3. Downstream, unchanged from I6, for the single coated product: make {' and '.join(f'{f}x' for f in d['product_factors'])}
product dilutions (at least {d['product_min_ul']} uL each) and reporter R6G at {reporters}. On one paper sheet print the
full combination of both dilutions, one or two product layers and both reporter levels: one distinct spot per
combination with one reporter overlay, all drops {d['drop_ul']} uL. Wait at least {d['minimum_holds_s'][0]} s between
product layers and {d['minimum_holds_s'][1]} s from the last product drop to the first reporter. Include {d['water_controls']}
single-drop pure-water controls and one single-drop control per reporter level. Final drying at least
{d['minimum_holds_s'][2]} s. No unused preparations.
4. Close out the ledger (reagents planned vs used, lineage seed to spot, ammoniacal-silver disposal) and save.
Do not claim chemical outcomes. No physical run."""
