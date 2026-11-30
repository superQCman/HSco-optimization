"""Readback of the locked attempt and historical numerical context. Never starts gem5."""
import csv
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from launch import LOCK, parked
from offline import A, H, P, R, metrics, read, sha, verify_manifests


def rangeof(values):
    values = list(values)
    return [min(values),max(values)]


def signed_historical_context():
    dev = {}
    for q in [23,25]:
        r, = read(H/f'raw/P4/factorial/n24/sq{q}/reference.json')['rows']
        assert r['id'] == 's0_e21'
        assert r['end']-r['begin']==500*r['cycles']
        dev[q] = r['cycles']
    w = (Fraction(1,24)-Fraction(1,25))/(Fraction(1,23)-Fraction(1,25))
    inverse = w * dev[23] + (1-w) * dev[25]
    line_q = Fraction(dev[23]+dev[25], 2)
    with (H/'closeout/PAIRS.csv').open() as f: pairs = list(csv.DictReader(f))
    bad = [r for r in pairs if r['gem5'] != r['fused']]
    assert len(bad) == 22 and len(pairs) == 381
    assert all((r['family'], r['q1'], r['q2'], r['gem5'], r['fused']) == ('ln_mid','16','24','1','0') for r in bad)
    with (H/'closeout/POINTS.csv').open() as f:
        pts = {(r['case'],int(r['sq'])):r for r in csv.DictReader(f)}
    ref, pred, under, p16err, p24err, margin = [], [], [], [], [], []
    for r in bad:
        a,b = [pts[r['case'],q] for q in [16,24]]
        assert a['family'] == b['family'] == 'ln_mid' and a['rows'] == b['rows'] == '24'
        c16,c24 = (int(v['gem5']) for v in [a,b])
        p16,p24 = (float(v['fused']) for v in [a,b])
        assert math.isclose(p24,float(inverse))
        obs, est = (c16-c24)/c16*100, (p16-p24)/p16*100
        assert math.isclose(float(r['observed_pct']),obs) and math.isclose(float(r['forecast_pct']),est)
        ref.append(obs); pred.append(est)
        under.append((c16-c24)-(p16-p24)); p16err.append(p16-c16); p24err.append(p24-c24)
        margin.append(p24-.99*p16)
    return dict(historical_development_case='s0_e21, not the probe input', historical_development_cycles=dev,
        historical_observed_23_to_25_improvement_pct=100*(dev[23]-dev[25])/dev[23],
        inverse_q_weight_23=float(w), historical_q24_prediction_inverse_q_cycles=float(inverse),
        historical_q24_prediction_linear_q_cycles=float(line_q), historical_inverse_minus_linear_cycles=float(inverse-line_q),
        historical_q24_actual_on_s0_e21=None, historical_same_case_interpolation_residual=None,
        published_heldout_151_16_to_24_false_ties=len(bad), published_heldout_151_pairs=len(pairs),
        heldout_actual_improvement_pct=rangeof(ref), heldout_predicted_improvement_pct=rangeof(pred),
        heldout_improvement_underprediction_percentage_points=rangeof(a-b for a,b in zip(ref,pred)),
        heldout_savings_underprediction_cycles=rangeof(under),
        heldout_q16_prediction_minus_reference_cycles=rangeof(p16err),
        heldout_q24_prediction_minus_reference_cycles=rangeof(p24err),
        minimum_q24_prediction_downshift_to_reach_1pct_tie_boundary_if_q16_prediction_fixed_cycles=rangeof(margin),
        interpretation='Historical endpoint sensitivity is not a measured interpolation residual. Heldout point errors combine all model effects, not the adjacent-SQ mechanism. The probe cannot establish sufficiency.')


def main():
    l = read(LOCK)
    assert all(sha(R/p)==h for p,h in l['sha256'].items())
    nold, nhold = verify_manifests()
    pre = read(P/'derived/preflight.json')
    folders = sorted((P/'raw').glob('sq*'))
    assert [p.name for p in folders] == ['sq23']
    d, = folders
    a,r = read(d/'attempt.json'), read(d/'receipt.json')
    assert tuple(a['argv'])==tuple(l['argv']['23']) and a['lock_sha256']==sha(LOCK)
    assert (r['end_monotonic_ns'] - a['start_monotonic_ns'])/1e9 == r['wall_s']
    assert l['frozen_at_utc'] < a['started_utc'] < r['ended_utc']
    assert a['parked_151'] == r['parked_151'] == l['protected_151']
    assert all(p['state'] in ('T','t') for p in r['parked_151'])
    if '--live-151' in sys.argv: assert parked() == r['parked_151']
    assert r['returncode'] == 1 and not r['timeout']
    log = (d/'gem5.log').read_text()
    assert 'Entering event queue' not in log and f'pid {r["pid"]}' in log
    assert "AttributeError: module 'hashlib' has no attribute 'file_digest'" in log
    assert (d/'stats.txt').stat().st_size == 0
    assert not any((d/p).exists() for p in ('config.ini','output.bin','timing.json','aggregate.csv','roi_trace.bin.gz'))
    assert pre['archive']['archived_roi_cycles'] == 253094 and not pre['archive']['archive_output_parity']
    vals = metrics(P/'derived/offline_disabled.csv')
    assert vals['samples'] == pre['archive']['prefix_cycles'] and vals['matched'] == pre['archive']['paired_receipts']
    active = dict(started_utc=a['started_utc'], done_utc=r['ended_utc'], q=23,pid=r['pid'],
                  wall_s=r['wall_s'],returncode=1, reached_roi=False, actual_guest_output=False)
    print(json.dumps(dict(lock_sha256=sha(LOCK), frozen_file_count=len(l['sha256']),
        admission_manifest_files_verified=nold, heldout_manifest_files_verified=nhold, parked_151=len(r['parked_151']),
        cpu27=active, new_gem5_starts=1, new_gem5_successes=0, q_not_started=[24,25],
        q_roi_cycles={'23':None,'24':None,'25':None}, ranking=None, inverse_q_same_input_residual_cycles=None,
        archive_only_s0_e66=pre['archive'], archive_only_receipt_latency={
            k:{'count':vals[f'latency.{k}.count'], 'off_grid_ticks_count':vals[f'latency.{k}.off_grid'],
               'min_ticks':vals[f'latency.{k}.min_ticks'], 'max_ticks':vals[f'latency.{k}.max_ticks']}
            for k in ('H','M')}, historical_context=signed_historical_context()),indent=2))


if __name__ == '__main__': main()
