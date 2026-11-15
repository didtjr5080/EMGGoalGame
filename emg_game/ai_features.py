"""Versioned features shared by recorded-data training and the live game."""
from collections import deque
import hashlib
import json
import math
import numpy as np
from scipy.signal import butter, sosfilt

EMG_FEATURES = [f's{s}_raw_{m}_{a}' for s in (1, 2) for m in ('rms', 'mav', 'wl') for a in ('mean', 'median', 'p90')]
POSE_FEATURES = ['start_extension_margin_deg', 'end_extension_margin_deg', 'peak_flexion_margin_deg',
                 'rom_margin_deg', 'duration_s', 'flexion_speed_p90', 'extension_speed_p90']
POSE_FEATURES += [f'{p}_excess_{s}' for p in ('trunk', 'upperarm') for s in ('max_deg', 'mean_deg', 'time_s', 'longest_s')]
PROTOCOL = dict(start_angle_deg=155., top_angle_deg=60., min_rom_deg=80.,
                max_trunk_tilt_deg=20., max_upperarm_delta_deg=25., max_pose_gap_s=.15)
CONTRACT = dict(schema='rehab-live-features-v1', rate_hz=500, filter='causal-butterworth-sos',
                order=4, band_hz=[20, 200], baseline='first 125 samples median, frozen per continuous block',
                warmup_samples=125, window_samples=100, stride_samples=25,
                max_emg_gap_s=.02, raw_rate_hz=[450, 550], max_alignment_uncertainty_s=.05,
                channels=['right:biceps:RAW', 'right:brachioradialis:RAW'],
                pose='aspect_corrected_2d_v1; absolute trunk tilt; first visible upper-arm reference',
                pose_quality='selected shoulder/elbow/wrist/hip visible>=0.6, finite; >=5 frames, span>=0.8, boundary gap<=0.25s; auxiliary pelvis metrics not required',
                physical_sync_verified=False, protocol=PROTOCOL,
                emg_features=EMG_FEATURES, pose_features=POSE_FEATURES)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def causal_filter(times, raw):
    """Batch equivalent of CausalStream; never reads samples after each output time."""
    times, raw = np.asarray(times, float), np.asarray(raw, float)
    check(times.ndim == 1 and raw.shape == (len(times), 2) and len(times) >= 125, 'short EMG block')
    check(np.isfinite(times).all() and np.isfinite(raw).all(), 'nonfinite EMG')
    check(np.all(np.diff(times) > 0) and np.max(np.diff(times)) <= .020001, 'EMG time gap/reversal')
    check(np.all((raw > 2) & (raw < 4093)), 'raw saturation')
    grid = times[0] + np.arange(int((times[-1]-times[0])*500 + 1e-5)+1)/500
    values = np.column_stack([np.interp(grid, times, raw[:, i]) for i in (0, 1)])
    baseline = np.median(raw[:125], axis=0)
    filtered = sosfilt(butter(4, [20, 200], fs=500, btype='bandpass', output='sos'), values-baseline, axis=0)
    # Baseline initialization depends on these 125 samples; they are never eligible as features.
    eligible = grid >= times[124]
    return grid, filtered, eligible


class CausalStream:
    def __init__(self):
        self.rows = deque(maxlen=25000)
        self.warmup = []
        self.previous = None
        self.raw_times = deque(maxlen=30000)
        self.sos = butter(4, [20, 200], fs=500, btype='bandpass', output='sos')
        self.zi = np.zeros((len(self.sos), 2, 2))
        self.baseline = None
        self.origin = None
        self.next_index = 0
        self.reason = 'EMG warmup'

    def feed(self, stamp, raw):
        raw = np.asarray(raw, float)
        check(math.isfinite(stamp) and raw.shape == (2,) and np.isfinite(raw).all(), 'nonfinite EMG')
        check(np.all((raw > 2) & (raw < 4093)), 'raw saturation')
        if self.previous is not None:
            check(0 < stamp-self.previous[0] <= .020001, 'EMG time gap/reversal')
        self.raw_times.append(stamp)
        if self.baseline is None:
            self.warmup.append((stamp, raw.copy()))
            if len(self.warmup) == 125:
                t = np.array([x[0] for x in self.warmup])
                v = np.array([x[1] for x in self.warmup])
                self.baseline = np.median(v, axis=0)
                self.origin = t[0]
                self.next_index = int((t[-1]-t[0])*500+1e-5)+1
                grid = t[0]+np.arange(self.next_index)/500
                values = np.column_stack([np.interp(grid, t, v[:, i]) for i in (0, 1)])
                filtered, self.zi = sosfilt(self.sos, values-self.baseline, axis=0, zi=self.zi)
                self.rows.extend((float(a), float(b[0]), float(b[1]), bool(a >= t[-1])) for a, b in zip(grid, filtered))
                self.warmup = []
                self.reason = None
        else:
            grid = []
            while self.origin+self.next_index/500 <= stamp+1e-10:
                grid.append(self.origin+self.next_index/500)
                self.next_index += 1
            if grid:
                fraction = (np.asarray(grid)-self.previous[0])/(stamp-self.previous[0])
                values = self.previous[1]+fraction[:, None]*(raw-self.previous[1])
                filtered, self.zi = sosfilt(self.sos, values-self.baseline, axis=0, zi=self.zi)
                self.rows.extend((float(a), float(b[0]), float(b[1]), True) for a, b in zip(grid, filtered))
        self.previous = (stamp, raw)

    def features(self, start, end):
        rows = np.asarray(self.rows, float)
        check(rows.ndim == 2, self.reason or 'no EMG')
        raw_times = np.asarray(self.raw_times)
        count = np.sum((raw_times >= start) & (raw_times < end))
        check(450 <= max(0, count-1)/(end-start) <= 550, 'raw EMG rate outside 450-550Hz')
        return emg_features(rows[:, 0], rows[:, 1:3], rows[:, 3].astype(bool), start, end)


def emg_features(times, filtered, eligible, start, end):
    check(end-start >= .2, 'repetition shorter than 200ms')
    windows = []
    accepted = 0
    for n in range(int((end-start-.2)*20+1e-6)+1):
        a = start+n*.05
        left, right = np.searchsorted(times, [a-1e-9, a+.2-1e-9])
        if right-left != 100 or not np.all(eligible[left:right]):
            continue
        chosen = filtered[left:right]
        if not np.isfinite(chosen).all():
            continue
        windows.append([value for ch in (0, 1) for value in
                        (np.sqrt(np.mean(chosen[:, ch]**2)), np.mean(np.abs(chosen[:, ch])),
                         np.sum(np.abs(np.diff(chosen[:, ch]))))])
        accepted += 1
    check(accepted > 0, 'no quality-eligible 200ms EMG windows')
    v = np.asarray(windows)
    return [float(x) for col in v.T for x in (col.mean(), np.median(col), np.percentile(col, 90))]


def pose_features(rows, start, end):
    """rows: time, elbow, absolute trunk tilt, upper-arm delta from first visible frame."""
    rows = np.asarray(rows, float)
    check(rows.ndim == 2 and rows.shape[1] == 4 and np.isfinite(rows).all(), 'pose schema/nonfinite')
    part = rows[(rows[:, 0] >= start) & (rows[:, 0] < end)]
    check(len(part) >= 5, 'too few pose frames')
    times, angle = part[:, 0], part[:, 1]
    dt = np.diff(times)
    check(np.all(dt > 0) and np.max(np.diff(np.r_[start, times, end])) <= .250001, 'pose boundary/gap')
    check((times[-1]-times[0])/(end-start) >= .8, 'pose coverage')
    connected = dt <= PROTOCOL['max_pose_gap_s']
    check(connected.any(), 'no connected pose frames')
    velocity = np.diff(angle)[connected]/dt[connected]
    result = [angle[0]-155, angle[-1]-155, 60-angle.min(), np.ptp(angle)-80, end-start,
              np.percentile(np.maximum(-velocity, 0), 90), np.percentile(np.maximum(velocity, 0), 90)]
    for column, limit in [(2, 20), (3, 25)]:
        excess = np.maximum(np.abs(part[:, column])-limit, 0)
        bad = excess > 0
        elapsed = dt*(connected & bad[1:] & bad[:-1])
        longest = current = 0.
        for step in elapsed:
            current = current+step if step > 0 else 0.
            longest = max(longest, current)
        result.extend([excess.max(), excess.mean(), elapsed.sum(), longest])
    check(len(result) == 15 and np.isfinite(result).all(), 'pose feature schema')
    return list(map(float, result))


class ClockAlignment:
    """Causal lower-envelope receive-clock mapping; physical synchrony remains unverified."""
    def __init__(self):
        self.offsets = deque(maxlen=500)
        self.previous = None
        self.unwrapped = 0

    def feed(self, device_us, received):
        if self.previous is None:
            self.unwrapped = device_us
        else:
            gap = (device_us-self.previous) % 2**32
            check(0 < gap <= 20000, 'device restart/time gap')
            self.unwrapped += gap
        self.previous = device_us
        device = self.unwrapped/1e6
        self.offsets.append(received-device)
        offset = min(self.offsets)
        return device+offset, max(self.offsets)-offset
