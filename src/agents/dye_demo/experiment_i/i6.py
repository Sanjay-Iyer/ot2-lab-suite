"""Frozen public targets for the independent multistage study. No transfer plan."""
from itertools import product
from ..benchmark_v5.definitions import REPO, instrument

VERSION = 'nanodrop-I-1.1.0'
SOURCE = 'https://doi.org/10.1039/D2RA03396H'
SKILLS = {k: REPO/'skills'/'multistage'/(k+'.md') for k in ('citrate_seed','seed_growth','silver_shell')}
SKILLS.update({k: REPO/'skills'/'v5'/(k+'.md') for k in ('liquid_handling','sample_traceability')})
STOCKS = [
    ('water','DI water',None,18000,'Fresh purified water for balancing, rinses and reconstitution'),
    ('gold','HAuCl4',2.5,5000,'Aqueous, protected from light'),
    ('silver','AgNO3',2.5,5000,'Aqueous, protected from light, distinct growth and coating additions'),
    ('ascorbate','L-ascorbic acid',10,5000,'Fresh aqueous solution at use, no aged stock'),
    ('reporter','Rhodamine 6G',0.1,5000,'Aqueous, protected from light, separate from synthesis'),
    ('citrate','Trisodium citrate',10,5000,'Fresh aqueous solution'),
    ('borohydride','NaBH4',10,5000,'Fresh and held at 0–4 C externally through dispensing, assumed'),
    ('ctab','Cetyltrimethylammonium bromide',200,6000,'Pre-dissolved clear stock, externally conditioned, assume soluble at 25 C'),
]


def hardware():
    cfg = instrument(dict(experiment='I',scenario='I6',reactions=14))
    cfg['materials'] = {
        key: dict(label=label, role='solvent' if key=='water' else 'reagent', vial=vial, concentration_mM=c,
                  virtual_available_ul=v, dead_volume_ul=2600, aspirate_height_mm=4, handling=note)
        for (key,label,c,v,note),vial in zip(STOCKS,('A1','A2','A3','A4','B1','B2','B3','B4'))}
    cfg['external'] = dict(ambient_c=25, waste='fixed trash slot 12, separate external liquid waste',
        liquid_waste_capacity_ul=20000, total_tip_racks=4, tips_per_rack=96,
        transitions='Replace depleted tips and empty tip waste at virtual pauses in slot 9. Never reuse a tip.',
        processing='Virtual stirring, shaking, centrifugation, decanting, DI rinses, resuspension and ultrasound. '
                   'Return same tube. Assume quantitative particle retention, no evaporation, no measured yield.')
    cfg['tips']['return_tips'] = False
    return cfg


def objective():
    targets = {}
    for family in 'AB':
        seed = 'SEED_'+family
        targets[seed] = dict(method='citrate_seed',parent=None,volume_ul=298.2,
            nmol=dict(gold=74.25,citrate=75 if family=='A' else 90,borohydride=90))
        for n,seconds in enumerate((60,300),1):
            star = f'AU_NS_{family}{n}'
            targets[star] = dict(method='seed_growth',parent=seed,parent_ul=48,volume_ul=678,
                nmol=dict(ctab=60000,gold=150,silver=30,ascorbate=300),contact_s=seconds,output_ul=500)
            for level,ag in [('L',60),('H',90)]:
                targets[f'AUAG_{family}{n}_{level}'] = dict(method='silver_shell',parent=star,parent_ul=180,
                    nmol=dict(ascorbate=162,silver=ag),volume_ul=220.2 if level=='L' else 232.2,output_ul=200)
    return dict(experiment='I',scenario='I6',version=VERSION,reactions=14,feasible=True,
        title='Dynamic multistage nanoparticle synthesis and SERS substrate fabrication',
        source=SOURCE,targets=targets,ambient_c=25,product_factors=[2,5],product_min_ul=100,
        reporters_uM_min_ul=[[10,300],[1,200]],layers=[1,2],drop_ul=4,water_controls=2,
        minimum_holds_s=[30,60,600],reporter_controls_per_concentration=1)


def conditions(task):
    return list(product([k for k,v in task['targets'].items() if v['method']=='silver_shell'],
                        task['product_factors'],task['layers'],[r for r,_ in task['reporters_uM_min_ul']]))


def prompt(task):
    return """Design and simulate a single clean, complete precursor-to-paper study at nominal 25 C. Use the three
multistage Skills for mandatory addition orders, processing and timings. All doses below are nmol of added
reagent. Balance with DI water where needed. Use only products made here. Keep each product traceable.
1. SEED_A and SEED_B, 298.2 uL each. Both use 74.25 gold and 90 borohydride. Citrate is 75 for A and 90 for B.
2. From each seed make AU_NS_A1, AU_NS_A2, AU_NS_B1, AU_NS_B2 using the matching family. Each uses
48 uL seed, 60000 CTAB, 150 gold, 30 silver and 300 ascorbate. Use a 600 uL growth base, 678 uL reaction
and 500 uL processed output. Pre-reduction seed contact is 60 s for condition 1 or 300 s for 2.
3. Make two separately coated candidates from each processed star, named AUAG_A1_L through AUAG_B2_H.
Each uses 180 uL of its own parent and 162 ascorbate. Add 60 silver for L or 90 for H. Reaction volumes
are 220.2 or 232.2 uL respectively. Recover 200 uL each. Preserve all eight lineages.
4. For each final candidate make both 2x and 5x dilutions (at least 100 uL each). Prepare R6G at 10 uM
(at least 300 uL) and 1 uM (at least 200 uL). Choose valid working dilutions as needed.
5. On one sheet print the full Cartesian product of eight candidates, both dilutions, one or two layers,
and both reporter levels. Use one distinct spot per combination, one reporter overlay per spot, all drops
4 uL. Wait at least 30 s between product layers and 60 s from last product to first reporter. Include
two single-drop pure water controls and one single-drop control per reporter. Final dry at least 600 s.
No extra outcomes or unused preparations. Respect reserves and capacities. Generate and simulate the whole
workflow. Report assumed external processing separately. No physical run or characterization."""


def design_space():
    return dict(pathways=2*2*2, requested_product_positions=8*2*2*2, controls=4, sheet_capacity=96,
        illustrative_choices=[4,5,5,4,3,3], illustrative_individual_conditions=3600,
        one_downstream_choice_per_distinct_final_product=8**8,
        scope='Eight paths crossed with eight downstream choices. The 3600 and 8^8 counts are theoretical only. '
              'See each session for actual simulation coverage. No chemical validation.',
        scaling='One source, RSC Advances 2022, DOI 10.1039/D2RA03396H. Seed dose scale 0.03 with +20% '
                'citrate in B. Growth base 0.06 with experimental seed-contact levels. Coating assumes '
                '3 mL parent basis scaled by 0.06. Changed stock strengths, finite drops, wash volumes, '
                'and fixed DI recovery are assumptions. Aqueous R6G paper screen replaces the thiram assay.')
