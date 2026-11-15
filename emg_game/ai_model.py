"""Portable JSON Ridge/RLS artifact. No sklearn or training-repository runtime dependency."""
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import json
import math
import numpy as np
from .ai_features import CONTRACT, EMG_FEATURES, POSE_FEATURES, digest, check


def load_model(path):
    model = json.loads(Path(path).read_text(encoding='utf-8'))
    expected = model.pop('sha256', None)
    check(expected == digest(model), 'AI artifact hash mismatch')
    model['sha256'] = expected
    check(model['schema'] == 'rehab-ridge-rls-v1' and model['contract'] == CONTRACT, 'AI feature contract mismatch')
    check(model['classes'] == ['invalid', 'valid'], 'AI class order mismatch')
    for key, names in [('emg', EMG_FEATURES), ('pose', POSE_FEATURES)]:
        b = model[key]
        check(b['features'] == names, 'AI feature order mismatch')
        mean, scale, weights = [np.asarray(b[k], float) for k in ('mean', 'scale', 'weights')]
        check(mean.shape == scale.shape == (len(names),) and weights.shape == (len(names)+1, 2), 'AI dimensions mismatch')
        check(np.isfinite(mean).all() and np.isfinite(scale).all() and np.isfinite(weights).all() and (scale > 0).all(), 'AI numeric contract')
    check(model['rls'] == dict(initial_covariance=5., forgetting_factor=1., freeze_after_calibration=True), 'RLS policy mismatch')
    return model


def branch(model, key, values, weights=None):
    b = model[key]
    values = np.asarray(values, float)
    check(values.shape == (len(b['features']),) and np.isfinite(values).all(), 'feature vector mismatch')
    z = np.r_[(values-np.asarray(b['mean']))/np.asarray(b['scale']), 1.]
    scores = z @ (np.asarray(b['weights']) if weights is None else weights)
    check(np.isfinite(scores).all(), 'nonfinite Ridge score')
    return dict(scores=scores.tolist(), label=int(np.argmax(scores))), z


def predict(model, features, personal=None):
    result = {key: branch(model, key, features[key], None if personal is None else personal[key])[0] for key in ('emg', 'pose')}
    result['valid'] = result['emg']['label'] & result['pose']['label']
    return result


def personalize(model, records):
    check(len(records) > 0 and {r['review']['label'] for r in records} == {0, 1}, 'RLS requires reviewed valid and invalid calibration repetitions')
    result = {}
    for key in ('emg', 'pose'):
        weights = np.asarray(model[key]['weights'], float).copy()
        covariance = 5.*np.eye(len(weights))
        for row in records:
            _, z = branch(model, key, row['features'][key])
            pz = covariance @ z
            denominator = float(1.+z @ pz)
            check(math.isfinite(denominator) and denominator > 0, 'invalid RLS denominator')
            gain = pz/denominator
            weights += np.outer(gain, np.eye(2)[row['review']['label']]-z @ weights)
            covariance -= np.outer(gain, z @ covariance)
            covariance = (covariance+covariance.T)/2
        check(np.isfinite(weights).all(), 'nonfinite RLS weights')
        result[key] = weights
    return result


def metrics(pairs, total):
    cm = [[0, 0], [0, 0]]
    for actual, predicted in pairs:
        cm[actual][predicted] += 1
    recalls = [cm[i][i]/sum(cm[i]) if sum(cm[i]) else None for i in (0, 1)]
    f1 = [2*cm[i][i]/(sum(cm[i])+sum(r[i] for r in cm)) if sum(cm[i])+sum(r[i] for r in cm) else None for i in (0, 1)]
    return dict(confusion_matrix=cm, class_order=['invalid', 'valid'], classified=len(pairs), total=total,
                abstentions=total-len(pairs), abstention_rate=(total-len(pairs))/total if total else None,
                accuracy=sum(cm[i][i] for i in (0, 1))/len(pairs) if pairs else None,
                balanced_accuracy=sum(recalls)/2 if None not in recalls else None,
                macro_f1=sum(f1)/2 if None not in f1 else None,
                invalid_recall=recalls[0], valid_false_reject=1-recalls[1] if recalls[1] is not None else None)


class ResearchSession:
    def __init__(self, model_path, storage):
        self.model = None
        self.error = None
        try:
            self.model = load_model(model_path)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.error = str(error)
        self.storage = Path(storage)
        self.new('')

    def new(self, user):
        check(isinstance(user, str) and len(user) <= 80, 'invalid user identifier')
        self.user = user.strip()
        self.session = uuid4().hex
        self.mode = 'rules'
        self.role = 'evaluation'
        self.records = []
        self.personal = None
        self.frozen_ids = []
        self.channel_confirmed = False
        self.research_acknowledged = False
        self.finalized = False
        self.invalidated = None

    def configure(self, value):
        check(isinstance(value, dict), 'AI configuration must be an object')
        check(set(value) <= {'mode', 'role', 'user', 'channel_confirmed', 'research_acknowledged'}, 'unknown AI configuration')
        mode = value.get('mode', self.mode)
        role = value.get('role', self.role)
        check(mode in ('rules', 'shadow', 'ai') and role in ('calibration', 'evaluation'), 'invalid AI mode/role')
        user = value.get('user', self.user)
        check(user == self.user or not self.records, 'create a new session before changing user')
        check(isinstance(user, str) and len(user.strip()) <= 80 and (bool(user.strip()) or mode == 'rules'), 'user identifier required')
        confirmed = value.get('channel_confirmed', self.channel_confirmed)
        acknowledged = value.get('research_acknowledged', self.research_acknowledged)
        check(type(confirmed) is bool and type(acknowledged) is bool, 'invalid confirmation')
        if mode != 'rules':
            check(self.model is not None, self.error or 'AI model unavailable')
            check(confirmed and acknowledged, 'confirm channel placement and research-only use')
        check(not self.finalized or mode == 'rules', 'start a new session after finalizing evaluation')
        check(not self.invalidated or mode == 'rules', 'start a new session after device/reference changes')
        if role == 'calibration':
            check(not any(r['role'] == 'evaluation' for r in self.records), 'create a new session: evaluation repetitions already collected')
        if mode == 'ai':
            check(self.personal is not None and role == 'evaluation', 'freeze a two-class reviewed calibration before AI scoring')
        check(not (self.personal is not None and role == 'calibration'), 'clear personal model before collecting more calibration')
        self.mode, self.role, self.user = mode, role, user.strip()
        self.channel_confirmed, self.research_acknowledged = confirmed, acknowledged

    def add(self, event_id, start, end, features, rule, reason=None, decision_at=None, quality=None):
        check(not any(r['id'] == event_id for r in self.records), 'duplicate repetition')
        row = dict(id=event_id, user=self.user, session=self.session, role=self.role, start=start, end=end,
                   decision_at=decision_at, quality=quality or {}, reason=reason, features=features,
                   rules=rule, ridge=None, rls=None, review=None,
                   artifact_sha256=self.model['sha256'] if self.model else None)
        if reason is None and features is not None and self.model is not None:
            row['ridge'] = predict(self.model, features)
            if self.personal is not None:
                row['rls'] = predict(self.model, features, self.personal)
        self.records.append(row)
        return row

    def review(self, event_id, label, reviewer):
        check(not self.finalized, 'evaluation labels are finalized; start a new session')
        check(type(label) is int and label in (-1, 0, 1), 'label must be pending(-1), invalid(0), or valid(1)')
        check(isinstance(reviewer, str) and 0 < len(reviewer.strip()) <= 80, 'reviewer required')
        row = next((r for r in self.records if r['id'] == event_id), None)
        check(row is not None and event_id not in self.frozen_ids, 'unknown or frozen calibration repetition')
        row['review'] = dict(label=label, reviewer=reviewer.strip(), source='human_review',
                             reviewed_at=datetime.now(timezone.utc).isoformat())

    def freeze(self):
        check(self.model is not None and self.user, 'model and user required')
        check(self.personal is None, 'clear personal model before refreezing')
        check(not self.frozen_ids and not self.invalidated, 'start a new session before a new calibration')
        check(not any(r['role'] == 'evaluation' and r['review'] for r in self.records), 'start a new session: evaluation labels already reviewed before calibration')
        rows = [r for r in self.records if r['role'] == 'calibration' and r['features'] is not None
                and r['reason'] is None and r['review'] and r['review']['label'] in (0, 1)]
        self.personal = personalize(self.model, rows)
        self.frozen_ids = [r['id'] for r in rows]
        self.role = 'evaluation'

    def clear_personal(self):
        self.personal = None
        self.frozen_ids = []
        self.mode = 'rules'
        # A fresh session prevents reusing old evaluation data as new calibration.
        self.new(self.user)

    def invalidate(self, reason):
        self.personal = None
        self.mode = 'rules'
        self.invalidated = reason

    def finalize(self):
        rows = [r for r in self.records if r['role'] == 'evaluation']
        check(rows and all(r['review'] for r in rows), 'review every evaluation repetition (pending allowed) before finalizing')
        self.finalized = True
        self.mode = 'rules'

    def report(self):
        rows = [r for r in self.records if self.finalized and r['role'] == 'evaluation' and r['review'] and r['review']['label'] in (0, 1)]
        report = {key: metrics([(r['review']['label'], r[key]['valid'] if isinstance(r[key], dict) else r[key])
                                for r in rows if r[key] is not None], len(rows)) for key in ('rules', 'ridge', 'rls')}
        paired = [r for r in rows if r['ridge'] is not None and r['rls'] is not None]
        report['paired_rls'] = dict(n=len(paired), corrected=sum(r['ridge']['valid'] != r['review']['label'] and r['rls']['valid'] == r['review']['label'] for r in paired),
                                    harmed=sum(r['ridge']['valid'] == r['review']['label'] and r['rls']['valid'] != r['review']['label'] for r in paired))
        report['scope'] = 'single-user, single-session pilot; prospective independent validation pending'
        report['by_user_session'] = dict(user=self.user, session=self.session)
        return report

    def snapshot(self):
        return dict(mode=self.mode, role=self.role, user=self.user, session=self.session, error=self.error,
                    artifact_sha256=self.model['sha256'] if self.model else None, personal_ready=self.personal is not None,
                    physical_sync_verified=False, independent_validation_complete=False,
                    finalized=self.finalized, invalidated=self.invalidated,
                    # Keep all predictions hidden while the reviewer supplies reference labels.
                    records=[dict(id=r['id'], role=r['role'], reason=r['reason'], review=r['review']) for r in self.records[-100:]],
                    report=self.report(), frozen_ids=self.frozen_ids)

    def export(self, blind=True):
        rows = json.loads(json.dumps(self.records, allow_nan=False))
        if blind and not self.finalized:
            for row in rows:
                if row['role'] == 'evaluation':
                    row.update(rules=None, ridge=None, rls=None, features=None)
        value = dict(schema='rehab-research-session-v1', user=self.user, session=self.session,
                     artifact_sha256=self.model['sha256'] if self.model else None, contract=CONTRACT,
                     records=rows, frozen_ids=self.frozen_ids, finalized=self.finalized,
                     invalidated=self.invalidated, report=self.report())
        value['sha256'] = digest(value)
        return value

    def save(self):
        check(self.user, 'user identifier required')
        self.storage.mkdir(parents=True, exist_ok=True)
        path = self.storage/(self.session+'.json')
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.export(blind=False), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
        temporary.replace(path)
        return path.name

    def restore(self, session, user):
        check(isinstance(session, str) and len(session) == 32 and all(c in '0123456789abcdef' for c in session), 'invalid session ID')
        value = json.loads((self.storage/(session+'.json')).read_text(encoding='utf-8'))
        expected = value.pop('sha256', None)
        check(expected == digest(value) and value['schema'] == 'rehab-research-session-v1', 'session hash/schema mismatch')
        check(self.model is not None and value['artifact_sha256'] == self.model['sha256'] and value['user'] == user, 'user/model mismatch')
        check(value['session'] == session and value['contract'] == CONTRACT, 'session contract mismatch')
        rows = value['records']
        ids = [r['id'] for r in rows]
        check(len(ids) == len(set(ids)) and all(r['user'] == user and r['session'] == session for r in rows), 'record ownership/duplicate mismatch')
        frozen = value['frozen_ids']
        calibration = [r for r in rows if r['id'] in frozen]
        check(len(calibration) == len(frozen) and all(r['role'] == 'calibration' for r in calibration), 'calibration/evaluation overlap')
        personal = personalize(self.model, calibration) if frozen else None
        self.new(user)
        self.session, self.records, self.frozen_ids, self.personal = session, rows, frozen, personal
        self.finalized = bool(value.get('finalized'))
        self.invalidated = value.get('invalidated')
        if self.invalidated:
            self.personal = None
