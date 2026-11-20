"""Export the paper's final baseline results to static/data/results.json for the results explorer and the §4 takeaways.

Usage (from this repo root): python tools/export_paper_results.py [path/to/codesign-baselines/exp_results/rebuttal_metrics]
Source: the files behind the paper's Table 1, Fig. 8 and App. C (35 presets x CMA-ES, FastTD3, PPO+NGOpt, LOKI):
  extended_table.csv   final eval return and normalized score, mean +- std over seeds (the paper tables' numbers)
  curves.csv           every evaluation of every run; curves = seed mean +- std of each seed's latest eval on a 4 h grid
                       (LOKI shifted by its 1 h preparation, as in Fig. 8)
  efficiency_metrics.csv  share of final-eval designs rejected
  controls_table.csv   policy-only (PPO, fixed base design) and design-only (NGOpt, random policy) controls (App. C.2)
  paper_numbers.txt    IQM of the normalized score over runs (Table 1)
"""
import csv, collections, json, os, re, sys
import numpy as np

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '..', 'codesign-baselines', 'exp_results', 'rebuttal_metrics'))
METHOD = {'CMA-ES': 'cmaes', 'FastTD3': 'fasttd3', 'PPO+NGOpt': 'ppo_ngopt', 'LOKI': 'loki'}
SITE_ID = {'HandPickUpCube': 'HandPickUp-Cube', 'HandPickUpHammer': 'HandPickUp-Hammer', 'RotateInHandCube': 'RotateInHand-Cube', 'LQStructureLQR': 'LQStructure-LQR-v0'}
GRID = np.round(np.linspace(0, 4, 81), 4)
LOKI_PREP_H = 1.0
rd = lambda x: None if x is None or not np.isfinite(x) else float(f'{x:.4g}')

old = json.load(open(os.path.join(ROOT, 'static', 'data', 'results.json')))
names = {p['id']: p['name'] for p in old['presets']}
old_rej = {(p['id'], m): v['final'].get('rejection') for p in old['presets'] for m, v in p['methods'].items()}  # fallback where efficiency_metrics has no rejection rate
order = [p['id'] for p in old['presets']]

table = collections.defaultdict(dict)   # preset -> method -> row
cat = {}
for r in csv.DictReader(open(os.path.join(SRC, 'extended_table.csv'))):
    table[r['preset']][METHOD[r['method']]] = r; cat[r['preset']] = r['category']
reject = {(r['preset'], METHOD[r['method']]): float(r['eval_reject_pct']) / 100 if r['eval_reject_pct'] else None for r in csv.DictReader(open(os.path.join(SRC, 'efficiency_metrics.csv')))}

evals = collections.defaultdict(lambda: collections.defaultdict(list))   # (preset, method) -> seed -> [(h, v)]
for r in csv.DictReader(open(os.path.join(SRC, 'curves.csv'))):
    if r['kind'] != 'eval': continue
    h = float(r['t_seconds']) / 3600 + (LOKI_PREP_H if r['method'] == 'LOKI' else 0.0)
    evals[(r['preset'], METHOD[r['method']])][r['seed']].append((h, float(r['value'])))


def curve(preset, m):
    seeds = [sorted(p) for p in evals[(preset, m)].values()]
    mean, std = [], []
    for g in GRID:
        vals = [[v for h, v in s if h <= g + 1e-6][-1] for s in seeds if s and s[0][0] <= g + 1e-6]
        mean.append(rd(np.mean(vals)) if vals else None); std.append(rd(np.std(vals)) if vals else None)
    return dict(mean=mean, std=std)


presets = []
for pid in table:
    sid = SITE_ID.get(pid, pid)
    methods = {}
    for m in ['cmaes', 'fasttd3', 'ppo_ngopt', 'loki']:
        r = table[pid].get(m)
        if not r: continue
        methods[m] = dict(curve=curve(pid, m), final=dict(mean=rd(float(r['raw_mean'])), std=rd(float(r['raw_std'])), n=int(r['n_seeds']),
                                                          rejection=reject.get((pid, m), None) if reject.get((pid, m)) is not None else old_rej.get((sid, m)), norm=rd(float(r['norm_mean'])), norm_std=rd(float(r['norm_std']))),
                          rejected_evals=0)
    presets.append(dict(id=sid, name=names.get(sid, sid), group=cat[pid], loki='loki' in methods, methods=methods))
presets.sort(key=lambda p: (['Native', 'Reframed', 'Extended'].index(p['group']), order.index(p['id']) if p['id'] in order else 999))

controls = []
for r in csv.DictReader(open(os.path.join(SRC, 'controls_table.csv'))):
    if not r['ppo_fixed_norm']: continue
    f = lambda k: rd(float(r[k])) if r[k] else None
    controls.append(dict(id=SITE_ID.get(r['preset'], r['preset']), group=r['category'], best=METHOD[r['best_codesign_method']], codesign=f('best_codesign_norm'),
                         policy_only=f('ppo_fixed_norm'), design_only=f('ngopt_random_norm')))

nums = open(os.path.join(SRC, 'paper_numbers.txt')).read()
iqm = {METHOD[k]: float(v) for k, v in re.findall(r"'([^']+)': ([0-9.]+)", nums.split('IQM normalized over runs:')[1].split('\n')[0])}

out = dict(t=[float(x) for x in GRID], methods=old['methods'], loki_prep_h=LOKI_PREP_H, budget_h=4.0, presets=presets, iqm=iqm, controls=controls)
json.dump(out, open(os.path.join(ROOT, 'static', 'data', 'results.json'), 'w'), separators=(',', ':'))
print(f'{len(presets)} presets, {len(controls)} control rows, IQM {iqm}')
