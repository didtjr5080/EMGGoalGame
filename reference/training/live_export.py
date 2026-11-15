"""Rebuild a portable causal Ridge candidate, preserving historical outer roles."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import pandas as pd
from scipy.signal import butter, sosfiltfilt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--game-root', type=Path, required=True)
    parser.add_argument('--source-run', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.game_root.resolve()))
    from emg_game.ai_features import CONTRACT, EMG_FEATURES, POSE_FEATURES, causal_filter, emg_features, pose_features, digest
    from emg_game.ai_model import predict, personalize, metrics
    from emg_pilot.person_balance import balanced_branch, person_weights
    from emg_pilot.prepare import load_signal
    from emg_pilot.common import file_info

    source, out = args.source_run.resolve(), args.output.resolve()
    if out.exists():
        raise ValueError('Use a new output directory; prior results are immutable')
    out.mkdir(parents=True)
    plan = json.loads((source/'experiment_plan.json').read_text())
    config = plan['config']
    labels = pd.read_csv(source/'development_labels.csv').reset_index(drop=True)
    roles = pd.read_csv(source/'offline_roles.csv').set_index('example_id')
    expected = pd.read_csv(source/'oof_predictions.csv')
    expected = expected.loc[expected.variant.eq('all_ai_person_balanced') & expected.model.eq('motion15_both_rls')]
    assert not labels.participant_group.isin(['P01', 'P02']).any()
    dataset = Path(config['dataset_dir'])
    old_emg = pd.read_csv(dataset/'X_emg_features.csv').set_index('example_id').loc[labels.example_id, EMG_FEATURES].to_numpy(float)
    old_pose = pd.read_csv(source/'X_motion_features.csv').set_index('example_id').loc[labels.example_id, POSE_FEATURES].to_numpy(float)
    source_hashes = {str(p): file_info(p) for p in [source/'experiment_plan.json', source/'development_labels.csv', source/'offline_roles.csv', source/'oof_predictions.csv', dataset/'X_emg_features.csv', source/'X_motion_features.csv']}
    causal = np.full_like(old_emg, np.nan)
    motion = np.full_like(old_pose, np.nan)
    delayed = np.full_like(old_emg, np.nan)
    failures, boundary_comparison, profiles = [], [], []
    roots = {json.loads(p.read_text(encoding='utf-8-sig'))['session_id']: p.parent for p in Path(config['raw_dir']).rglob('metadata.json')}
    for sid, members in labels.groupby('session_id', sort=True):
        root = roots[sid]
        meta = json.loads((root/'metadata.json').read_text(encoding='utf-8-sig'))
        profiles.append(dict(session=sid, original_channels=meta['channels'], correction='User confirmed on 2026-11-16: physical CH2 was brachioradialis in all training sessions; legacy triceps field name. Both channels on right exercise arm.'))
        for name in ['metadata.json', 'samples.csv', 'labeled_samples.csv', 'pose_metrics.csv']:
            source_hashes[str(root/name)] = file_info(root/name)
        samples, labeled, times_ns = load_signal(root)
        t = times_ns/1e9
        raw = samples[['s1_raw', 's2_raw']].to_numpy(float)
        epochs = samples.epoch_id.to_numpy()
        good = np.isfinite(raw).all(axis=1) & ((raw > 2) & (raw < 4093)).all(axis=1)
        breaks = np.r_[True, (np.diff(t) > .020001) | (np.diff(t) <= 0) | (epochs[1:] != epochs[:-1])]
        starts = np.flatnonzero(good & (breaks | ~np.r_[False, good[:-1]]))
        ends = np.flatnonzero(good & (np.r_[breaks[1:], True] | ~np.r_[good[1:], False]))+1
        blocks = []
        for a, b in zip(starts, ends):
            if b-a >= 125:
                blocks.append(causal_filter(t[a:b], raw[a:b]))
        pose = pd.read_csv(root/'pose_metrics.csv')
        valid = pose.quality_mask.eq('ok').to_numpy()
        pose_rows = np.column_stack([pose.capture_host_ns.to_numpy(float)/1e9, pose.elbow_angle_deg, pose.trunk_tilt_deg, pose.upperarm_delta_deg])
        # Compare the fixed model feature contract against the independently stored motion15 table.
        for i, row in members.iterrows():
            start, end = int(row.start_ns)/1e9, int(row.end_ns)/1e9
            try:
                part = pose_rows[(pose_rows[:, 0] >= start) & (pose_rows[:, 0] < end)]
                mask = valid[(pose_rows[:, 0] >= start) & (pose_rows[:, 0] < end)]
                if not mask.all():
                    raise ValueError('pose quality gap: abstain rather than drop hidden frames')
                motion[i] = pose_features(part, start, end)
                chosen = next((b for b in blocks if b[0][0] <= start and b[0][-1]+.002 >= end), None)
                if chosen is None:
                    raise ValueError('no continuous causal block covering repetition')
                source_times = t[(t >= start) & (t < end)]
                if not 450 <= max(0, len(source_times)-1)/(end-start) <= 550:
                    raise ValueError('raw EMG rate outside 450-550Hz')
                uncertainty = pd.to_numeric(labeled.alignment_uncertainty_ns.iloc[np.searchsorted(t, start):np.searchsorted(t, end)], errors='coerce')
                if (uncertainty > 50_000_000).any():
                    raise ValueError('alignment uncertainty exceeds historical threshold')
                causal[i] = emg_features(*chosen, start, end)
                # Finite look-ahead candidate, distinct from the stateful causal pipeline.
                a, b = np.searchsorted(t, [start-1., end+.25])
                if a > 0 and b < len(t) and np.max(np.diff(t[a:b])) <= .020001 and good[a:b].all() and len(set(epochs[a:b])) == 1:
                    grid = t[a]+np.arange(int((t[b-1]-t[a])*500+1e-5)+1)/500
                    values = np.column_stack([np.interp(grid,t[a:b],raw[a:b,ch]) for ch in (0,1)])
                    values = sosfiltfilt(butter(4,[20,200],fs=500,btype='bandpass',output='sos'),values-np.median(raw[a:b],axis=0),axis=0)
                    delayed[i] = emg_features(grid,values,(grid>=grid[0]+.25)&(grid<=grid[-1]-.25),start,end)
            except ValueError as error:
                failures.append(dict(example_id=row.example_id, reason=str(error)))
            angle = part[:, 1] if len(part) else np.array([])
            boundary_comparison.append(dict(example_id=row.example_id, offline_start=start, offline_end=end,
                duration_s=end-start, start_angle=float(angle[0]) if len(angle) else None,
                end_angle=float(angle[-1]) if len(angle) else None,
                live_boundary_match='not established: live rest/active calibration is not stored'))
        print(sid, 'causal features:', np.isfinite(causal[members.index]).all(axis=1).sum(), '/', len(members), flush=True)
    usable = np.isfinite(causal).all(axis=1) & np.isfinite(motion).all(axis=1)
    classif = roles.loc[labels.example_id, 'role'].to_numpy() == 'classifier'
    y = labels.label.to_numpy(int)
    groups = labels.participant_group.to_numpy()

    def fit(train, x, p):
        weights = person_weights(groups[train], y[train])
        branches = {}
        for name, values, names in [('emg', x, EMG_FEATURES), ('pose', p, POSE_FEATURES)]:
            b = balanced_branch(pd.DataFrame(values, columns=names), y, train, weights)
            branches[name] = dict(features=names, mean=b['scaler'].mean_.tolist(), scale=b['scaler'].scale_.tolist(), weights=b['weights'].tolist())
        return branches

    predictions, reproduced = [], []
    for group in sorted(expected.participant_group.unique()):
        test_ids = set(expected.loc[expected.participant_group.eq(group), 'example_id'])
        test = np.flatnonzero(labels.example_id.isin(test_ids))
        old_train = np.flatnonzero(classif & (groups != group))
        old_cal = np.flatnonzero(~classif & (groups == group))
        old = fit(old_train, old_emg, old_pose)
        cal_records = [dict(features=dict(emg=old_emg[i].tolist(), pose=old_pose[i].tolist()), review=dict(label=int(y[i]))) for i in old_cal]
        personal_old = personalize(old, cal_records)
        train = np.flatnonzero(classif & (groups != group) & usable)
        cal = np.flatnonzero(~classif & (groups == group) & usable)
        model = fit(train, causal, motion)
        personal = None
        if set(y[cal]) == {0, 1}:
            personal = personalize(model, [dict(features=dict(emg=causal[i].tolist(), pose=motion[i].tolist()), review=dict(label=int(y[i]))) for i in cal])
        for i in test:
            old_prediction = predict(old, dict(emg=old_emg[i].tolist(), pose=old_pose[i].tolist()), personal_old)['valid']
            expected_prediction = int(expected.loc[expected.example_id.eq(labels.example_id[i]), 'y_pred'].iloc[0])
            reproduced.append(old_prediction == expected_prediction)
            row = dict(example_id=labels.example_id[i], participant_group=group, label_source=labels.label_source[i], y_true=int(y[i]), offline_original=old_prediction, unchanged_weights_causal=None, joint_contract_change=None, delayed_offline_candidate=None, causal_ridge=None, causal_rls=None)
            if np.isfinite(delayed[i]).all() and np.isfinite(motion[i]).all():
                row['delayed_offline_candidate'] = predict(old,dict(emg=delayed[i].tolist(),pose=old_pose[i].tolist()),personal_old)['valid']
            if usable[i]:
                f = dict(emg=causal[i].tolist(), pose=motion[i].tolist())
                row['unchanged_weights_causal'] = predict(old, dict(emg=f['emg'],pose=old_pose[i].tolist()), personal_old)['valid']
                row['joint_contract_change'] = predict(old, f, personal_old)['valid']
                row['causal_ridge'] = predict(model, f)['valid']
                row['causal_rls'] = predict(model, f, personal)['valid'] if personal is not None else None
            predictions.append(row)
    assert all(reproduced), 'Historical selected-model predictions failed exact reconstruction'
    differences = []
    for j, name in enumerate(EMG_FEATURES):
        a, b = old_emg[usable, j], causal[usable, j]
        differences.append(dict(feature=name, n=len(a), mean_absolute_error=float(np.abs(a-b).mean()),
            mean_relative_error=float((np.abs(a-b)/np.maximum(np.abs(a), 1e-9)).mean()),
            correlation=float(np.corrcoef(a, b)[0, 1]) if np.std(a)*np.std(b) else None))
    for j,name in enumerate(POSE_FEATURES):
        a,b=old_pose[usable,j],motion[usable,j]
        differences.append(dict(feature='pose:'+name,n=len(a),mean_absolute_error=float(np.abs(a-b).mean()),
            mean_relative_error=float((np.abs(a-b)/np.maximum(np.abs(a),1e-9)).mean()),
            correlation=float(np.corrcoef(a,b)[0,1]) if np.std(a)*np.std(b) else None))
    keys = ['offline_original', 'unchanged_weights_causal', 'joint_contract_change', 'delayed_offline_candidate', 'causal_ridge', 'causal_rls']
    report = dict(scope='retrospective development pilot; original class-aware roles; not prospective or independent human validation',
        physical_sync_verified=False, protected_test_evaluated=False, original_predictions_reproduced=all(reproduced),
        compatibility_accepted=False, compatibility_reason='No pre-registered feature-error tolerance; causal model retrained instead of treating unchanged offline weights as compatible.',
        delayed_candidate=dict(pre_context_s=1.,lookahead_s=.25,edge_guard_s=.25,operational_latency_verified=False),
        pose_quality_change='Original motion15 requires all six continuous pose metrics finite; live candidate requires only four selected joints and its three angles. Early frames may differ. Retrained jointly; not asserted compatible.',
        eligible_repetitions=int(usable.sum()), source_repetitions=len(labels), pose_contract_max_error=float(np.max(np.abs(motion[usable]-old_pose[usable]))),
        summary={k:metrics([(r['y_true'], r[k]) for r in predictions if r[k] is not None], len(predictions)) for k in keys},
        per_person={g:{k:metrics([(r['y_true'], r[k]) for r in predictions if r['participant_group']==g and r[k] is not None],sum(r['participant_group']==g for r in predictions)) for k in keys} for g in sorted(expected.participant_group.unique())},
        live_rules_comparison='Not fabricated from offline validity labels. Live calibration/online boundaries absent; three-way comparisons are collected by the game on identical online repetitions.',
        unresolved=['clinical/operational performance thresholds','sample size and label reviewer policy','prospective independent sessions and electrode reattachment','physical synchronization and camera model domain shift','live rules boundary versus reviewed boundary comparison'])
    train = np.flatnonzero(classif & usable)
    source_hashes[str((args.game_root/'emg_game/ai_features.py').resolve())] = file_info(args.game_root/'emg_game/ai_features.py')
    source_hashes[str((args.game_root/'emg_game/ai_model.py').resolve())] = file_info(args.game_root/'emg_game/ai_model.py')
    source_hashes[str(Path(__file__).resolve())] = file_info(Path(__file__))
    artifact = dict(schema='rehab-ridge-rls-v1', contract=CONTRACT, classes=['invalid','valid'],
        rls=dict(initial_covariance=5.,forgetting_factor=1.,freeze_after_calibration=True),
        created_at=datetime.now(timezone.utc).isoformat(), research_only=True, independent_validation_complete=False,
        training_example_ids=labels.iloc[train].example_id.tolist(), training_groups=sorted(set(groups[train])),
        excluded_calibration_ids=labels.loc[~classif,'example_id'].tolist(), protected_groups_excluded=['P01','P02'],
        label_sources=labels.iloc[train].label_source.value_counts().to_dict(), source_hashes=source_hashes,
        ridge_policy=dict(alpha=5.,bias_alpha=.01,weighting='equal_person_then_within_person_class'),
        source_run=str(source), provenance='Fresh all-development classifier-role fit after retrospective outer comparison. This full-fit model has no independent test metric.',
        train_code_commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
        channel_correction='User confirmation 2026-11-16: historical triceps CH2 is physically brachioradialis on the same right arm.',
        **fit(train, causal, motion))
    artifact['sha256'] = digest(artifact)
    for p, info in source_hashes.items():
        assert file_info(Path(p)) == info, 'Source data changed during training'
    for name, value in [('live_ai.json',artifact),('comparison.json',report),('feature_differences.json',differences),('channel_provenance.json',profiles),('source_hashes.json',source_hashes)]:
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    corrected=out/'corrected_metadata';corrected.mkdir()
    for sid,root in roots.items():
        meta=json.loads((root/'metadata.json').read_text(encoding='utf-8-sig'))
        meta['channel_correction']=dict(source='user_confirmation',confirmed_on='2026-11-16',original_sha256=file_info(root/'metadata.json')['sha256'],reason='Legacy triceps name; actual CH2 placement was brachioradialis on the exercise arm.')
        for channel in meta.get('channels',[]):
            if channel.get('sensor_id')=='sensor2':
                channel['original_muscle']=channel.get('muscle');channel['muscle']='brachioradialis'
        (corrected/(sid+'.json')).write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    pd.DataFrame(predictions).to_csv(out/'paired_predictions.csv',index=False)
    pd.DataFrame(failures,columns=['example_id','reason']).to_csv(out/'abstentions.csv',index=False)
    pd.DataFrame(boundary_comparison).to_csv(out/'boundary_audit.csv',index=False)
    np.savez_compressed(out/'causal_features.npz',emg=causal,pose=motion,delayed=delayed,usable=usable)
    (out/'report.md').write_text('# Causal Ridge/RLS retrospective pilot\n\n'+json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report['summary'],indent=2),flush=True)
    print('Artifact:',out/'live_ai.json',flush=True)


if __name__ == '__main__':
    main()
