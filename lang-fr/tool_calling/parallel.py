"""Host prototype: bounded parallel read-only tool calls for ORBE-P4.

No shell, network, device access or arbitrary registry. The caller supplies
an immutable operational snapshot. Untrusted model output is data only.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
from typing import Any

MAX_CALLS = 4
MAX_JSON = 8192
MAX_WORKERS = 2


@dataclass(frozen=True)
class Snapshot:
    free_ram: int
    ram_reserve: int
    active_neurons: int
    total_neurons: int
    audio_active: bool

    def __post_init__(self):
        fields = (self.free_ram, self.ram_reserve, self.active_neurons, self.total_neurons)
        if any(type(n) is not int or not 0 <= n <= 2**31 - 1 for n in fields):
            raise ValueError('invalid snapshot count')
        if self.active_neurons > self.total_neurons or type(self.audio_active) is not bool:
            raise ValueError('invalid snapshot state')


TOOLS = [
    {'type': 'function', 'function': {'name':'resource_status',
        'description':'Read the supplied memory and audio snapshot; no device access.',
        'parameters':{'type':'object','properties':{},'additionalProperties':False}}},
    {'type': 'function', 'function': {'name':'memory_fit',
        'description':'Check a requested byte budget against the supplied snapshot.',
        'parameters':{'type':'object','properties':{'bytes':{'type':'integer','minimum':0,'maximum':2147483647}},
                      'required':['bytes'],'additionalProperties':False}}},
    {'type': 'function', 'function': {'name':'neuron_status',
        'description':'Read active and total neuron counts from the supplied snapshot.',
        'parameters':{'type':'object','properties':{},'additionalProperties':False}}},
]
NAMES = frozenset(t['function']['name'] for t in TOOLS)


def decode(raw: str) -> Any:
    if not isinstance(raw, str) or len(raw.encode('utf-8')) > MAX_JSON:
        raise ValueError('invalid JSON byte budget')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    def invalid(_):
        raise ValueError('nonfinite JSON value')
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('invalid JSON') from exc


def validate(raw: str) -> list[tuple[str, str, dict]]:
    obj = decode(raw)
    if not isinstance(obj, dict) or set(obj) != {'tool_calls'}:
        raise ValueError('expected tool_calls envelope')
    calls = obj['tool_calls']
    if not isinstance(calls, list) or not 1 <= len(calls) <= MAX_CALLS:
        raise ValueError('invalid number of calls')
    result, ids = [], set()
    for call in calls:
        if not isinstance(call, dict) or set(call) != {'id','type','function'} or call['type'] != 'function':
            raise ValueError('invalid tool call')
        cid, fn = call['id'], call['function']
        if not isinstance(cid, str) or not 1 <= len(cid) <= 64 or cid in ids or not cid.isascii() or not all(c.isalnum() or c in '_-' for c in cid):
            raise ValueError('invalid or duplicate call id')
        if not isinstance(fn, dict) or set(fn) != {'name','arguments'} or not isinstance(fn['name'], str) or fn['name'] not in NAMES:
            raise ValueError('tool not allowed')
        args = decode(fn['arguments'])
        if not isinstance(args, dict):
            raise ValueError('arguments must be object')
        if fn['name'] == 'memory_fit':
            if set(args) != {'bytes'} or type(args['bytes']) is not int or not 0 <= args['bytes'] <= 2**31-1:
                raise ValueError('invalid byte budget')
        elif args:
            raise ValueError('unexpected arguments')
        ids.add(cid)
        result.append((cid, fn['name'], args))
    return result


def _dispatch(name: str, args: dict, snapshot: Snapshot) -> dict:
    available = max(0, snapshot.free_ram - snapshot.ram_reserve)
    if name == 'resource_status':
        return {'free_ram':snapshot.free_ram,'reserve':snapshot.ram_reserve,
                'available':available,'audio_active':snapshot.audio_active}
    if name == 'memory_fit':
        return {'requested':args['bytes'],'available':available,'fits':args['bytes'] <= available}
    if name == 'neuron_status':
        return {'active':snapshot.active_neurons,'total':snapshot.total_neurons}
    raise ValueError('tool not allowed')


def execute(raw: str, snapshot: Snapshot) -> list[dict]:
    # Validate the WHOLE batch before dispatch. Model text never invokes I/O.
    calls = validate(raw)
    def one(call):
        cid, name, args = call
        return {'role':'tool','tool_call_id':cid,
                'content':json.dumps(_dispatch(name,args,snapshot), sort_keys=True, allow_nan=False)}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        # map preserves input order even if tasks complete out of order.
        return list(pool.map(one, calls))


def run_turn(model, messages: list[dict], snapshot: Snapshot) -> dict:
    """One tool batch, then one final model turn; caller owns the model adapter."""
    import copy
    conversation = copy.deepcopy(messages)
    first = model(messages=copy.deepcopy(conversation),
                  tools=copy.deepcopy(TOOLS), parallel_tool_calls=True)
    if not isinstance(first, dict) or first.get('role') != 'assistant':
        raise ValueError('invalid model response')
    if not first.get('tool_calls'):
        if not isinstance(first.get('content'), str):
            raise ValueError('model returned neither text nor tool calls')
        return first
    raw = json.dumps({'tool_calls':first['tool_calls']}, allow_nan=False)
    results = execute(raw, snapshot)
    final = model(messages=conversation + [copy.deepcopy(first)] + results,
                  tools=[], parallel_tool_calls=False)
    if (not isinstance(final, dict) or final.get('role') != 'assistant'
            or final.get('tool_calls') or not isinstance(final.get('content'), str)):
        raise ValueError('model must finish without further tool calls')
    return final
