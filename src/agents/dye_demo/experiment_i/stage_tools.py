"""Stage submissions share one V5 conversation, isolated ledger, and immutable simulation evidence."""
import copy
from pathlib import Path
import time
from types import SimpleNamespace
import uuid

from ..benchmark_v5.tools import Tools
from ..benchmark_v5.standardized import json_text, fingerprint, write
from ..component_ablation.plans import simulate_protocol
from ..component_ablation.standardized_support import sha_file
from ..memory import save_run
from .multistage import Segment, GRAMMAR, compile_plan, protocol, require
from .i6 import SKILLS


class StageTools(Tools):
    tool_names = ('list_skills','read_skill','inspect_laboratory_state','set_experiment_plan',
                  'validate_current_configuration','generate_protocol','simulate_protocol',
                  'save_completed_experiment','list_experiments','recall_experiment','recall_latest_experiment')

    def system_prompt(self):
        return '\n'.join(['You are the full simulation-only laboratory agent. Use provided tools only.',
            GRAMMAR,'Segment JSON schema',json_text(Segment.model_json_schema()),
            'Available hardware, stock keys and handling constraints',json_text(self.initial),
            'Limits',json_text({k:self.spec[k] for k in ('max_turns','max_output_tokens','max_tool_calls','session_timeout')})])

    def list_skills(self) -> dict:
        return dict(skills=list(SKILLS))

    def read_skill(self, name: str) -> dict:
        if name not in SKILLS:
            return dict(found=False,skills=list(SKILLS))
        self.skill_read = True
        return dict(found=True,name=name,content=SKILLS[name].read_text(encoding='utf-8'))

    def inspect_laboratory_state(self) -> dict:
        return dict(segments=[s['key'] for s in self.current.get('segments',[])],
                    state=self.resources.read()['lab'],assets=self.resources.read()['assets'],
                    completed=bool(self.completed),physical_status='NOT RUN')

    def set_experiment_plan(self, plan: str) -> dict:
        """Append or replace ONE JSON segment by key. Preview resource use without consuming anything."""
        require(not self.completed,'This session has already executed')
        segment = Segment.model_validate_json(plan)
        segments = {s['key']:s for s in self.current.get('segments',[])}
        segments[segment.key] = segment.model_dump()
        ordered = list(segments.values())
        graph = compile_plan(self.initial,ordered)
        self.current = dict(self.initial,segments=ordered)
        self.document = dict(batches=[ordered])
        self.plan_set = True
        self.last_build = None
        write(self.folder/'configuration.json',self.current)
        return self.preview(graph)

    def preview(self,graph):
        return dict(valid=True,segments=[s['key'] for s in self.current['segments']],
                    remaining_ul={k:round(v['remaining_ul'],4) for k,v in graph['products'].items()},
                    tips=graph['tips'],paper_positions=len(graph['paper']),
                    racks=len(graph['tip_batches']),scope='Resource and dependency preview only')

    def validate_current_configuration(self) -> dict:
        """Validate the staged plan and report the current inventory projection."""
        require(self.plan_set and not self.completed,'A pending plan is required')
        return self.preview(compile_plan(self.initial,self.current['segments']))

    def generate_protocol(self) -> dict:
        """Compile all current segments into one simulation-only protocol before execution."""
        require(self.plan_set and not self.completed,'A pending plan is required')
        graph = compile_plan(self.initial,self.current['segments'])
        self.build_count += 1
        directory = self.folder/'agent_tool_builds'/f'build_{self.build_count:02d}'
        directory.mkdir(parents=True)
        write(directory/'config.json',self.current)
        write(directory/'projection.json',graph)
        path = directory/'protocol.py'
        path.write_text(protocol(self.initial,graph),encoding='utf-8')
        self.last_build = dict(directory=str(directory),protocol_sha256=sha_file(path),
                               config=self.current,plan_sha256=fingerprint(self.current))
        return dict(generated=True,operations=len(graph['actions']),protocol_sha256=sha_file(path))

    def _consume(self, graph, sid):
        """Commit each exhausted tip rack, followed by the shared occupied labware and product ledger."""
        for index,tips in enumerate(graph['tip_batches']):
            if index:
                asset = self.resources.read()['assets']['tip_rack']
                self.resources.replace(['tip_rack'],dict(tip_rack=asset['id']),'Exhausted virtual tip rack')
            last = index==len(graph['tip_batches'])-1
            ops = [SimpleNamespace(kind=kind,destination=d) for kind,positions in
                   [('transfer',graph['occupancy']['plate']),('print',graph['paper'])] for d in positions]
            plan = SimpleNamespace(tips=[SimpleNamespace(tip=t) for t in tips],
                synthesis=dict(vessels=graph['occupancy']['heater']) if last else None,
                operations=ops if last else [])
            self.resources.consume(plan,sid if last else f'{sid}-{index}')
        self.resources.consume_sources(graph['source_draws'],sid)
        before = self.resources.read()
        after = copy.deepcopy(before)
        after['lab'].update(products=graph['products'],external_waste_ul=graph['external_waste_ul'])
        self.resources._commit(before,after,'virtual_resources_prepared',simulation_id=sid,
                               preparation='register synthesized and prepared materials')

    def simulate_protocol(self) -> dict:
        """Simulate the whole generated plan once and commit the ledger only after success."""
        build = self.last_build
        require(build and not self.completed and fingerprint(self.current)==build['plan_sha256'],'Generate the current plan first')
        directory = Path(build['directory'])
        path = directory/'protocol.py'
        require(sha_file(path)==build['protocol_sha256'],'Changed protocol')
        graph = compile_plan(self.initial,self.current['segments'])
        require(path.read_text(encoding='utf-8')==protocol(self.initial,graph),'Protocol differs from plan')
        started = time.perf_counter()
        sim = simulate_protocol(path,self.spec['simulator'])
        elapsed = time.perf_counter()-started
        self._check_simulator_infrastructure(sim)
        sid = uuid.uuid4().hex
        folder = directory/'attempts'/sid
        folder.mkdir(parents=True)
        (folder/'simulation.log').write_text(sim.output,encoding='utf-8')
        write(folder/'simulation.json',sim.summary())
        if not sim.ok:
            return dict(passed=False,error=sim.output[-1400:])
        write(folder/'resources_before.json',self.resources.read())
        self._consume(graph,sid)
        state = self.resources.read()
        write(folder/'resources_after.json',state)
        write(self.folder/'virtual_resources_after.json',state)
        self.completed.append(dict(build,evidence_directory=str(folder),simulation=sim.summary(),
            simulation_id=sid,simulation_log_sha256=sha_file(folder/'simulation.log'),simulator_seconds=elapsed))
        return dict(passed=True,physical_status='NOT RUN',simulator_seconds=elapsed,tips=graph['tips'],
                    positions=len(graph['paper']),external_operations=len(graph['processes']))

    def save_completed_experiment(self) -> dict:
        require(self.completed,'Simulate successfully before saving')
        if not self.saved:
            build = self.completed[0]
            artifacts = [dict(path=str(p.relative_to(self.trial)),sha256=sha_file(p))
                         for p in Path(build['directory']).rglob('*') if p.is_file()]
            session = dict(simulated_status='COMPLETED',physical_status='NOT RUN',tag='multistage',
                           configuration_sha256=fingerprint(self.current),session_id=self.spec['session_id'],
                           v5_artifacts=artifacts,simulation_id=build['simulation_id'])
            self.saved = save_run(operator=self.operator,config=self.current,mode='SIMULATION',
                                  session=session,directory=self.memory)
        return dict(saved=True,**self.saved)
