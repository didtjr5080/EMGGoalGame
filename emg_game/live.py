"""Local ESP32 + camera input. Live decisions use calibrated rules, not OOF models."""
import json
import math
import statistics
import threading
import time
from collections import deque
from pathlib import Path
from .common import pose_model_path

ROOT = Path(__file__).resolve().parents[1]
HEADER = 'time_us,biceps_env,biceps_raw,brachio_env,brachio_raw'
# The installed v3 firmware retains triceps names for the physical forearm sensor.
V3_HEADER = 'time_us,biceps_env,biceps_raw,triceps_env,triceps_raw'
DEFAULTS = dict(port='', baud=460800, camera=0, arm='right', emg_channel=1,
                goal=10, activation=.25, min_duration=.6, max_duration=12.)


def validate_settings(value):
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError('알 수 없는 장치 설정입니다.')
    out = {**DEFAULTS, **value}
    if not isinstance(out['port'], str) or not out['port'].startswith('COM') or not out['port'][3:].isdigit():
        raise ValueError('COM 포트를 선택하세요.')
    for key, low, high in [('camera', 0, 20), ('goal', 1, 50), ('emg_channel', 1, 2)]:
        if type(out[key]) is not int or not low <= out[key] <= high:
            raise ValueError(f'{key} 설정 범위를 확인하세요.')
    if out['arm'] not in ('left', 'right') or type(out['baud']) is not int or out['baud'] != 460800:
        raise ValueError('운동할 팔 또는 통신 속도가 올바르지 않습니다.')
    for key, low, high in [('activation', .1, .9), ('min_duration', .3, 3), ('max_duration', 4, 30)]:
        if type(out[key]) not in (int, float) or not math.isfinite(out[key]) or not low <= out[key] <= high:
            raise ValueError(f'{key} 설정 범위를 확인하세요.')
    return out


class StreamParser:
    def __init__(self):
        self.header = False
        self.previous = None
        self.bad = 0

    def parse(self, line):
        line = line.strip()
        if line.startswith('time_us,'):
            if self.header:
                raise ValueError('센서가 재시작됐습니다. 다시 연결하고 보정하세요.')
            if line not in (HEADER, V3_HEADER):
                raise ValueError(f'센서 프로필 불일치: 지원하지 않는 CSV 헤더입니다: {line}')
            self.header = True
            self.previous = None
            return None
        if not self.header:
            return None
        try:
            fields = [int(v) for v in line.split(',')]
            if len(fields) != 5 or not 0 <= fields[0] < 2**32 or any(not 0 <= v <= 4095 for v in fields[1:]):
                raise ValueError()
        except ValueError:
            self.bad += 1
            return None
        stamp = fields[0]
        gap = 0 if self.previous is None else (stamp - self.previous) % 2**32
        if self.previous is not None and (gap == 0 or gap > 20000):
            self.previous = stamp
            raise ValueError('EMG 시각 역전·재시작 또는 20ms 이상 데이터 손실: 다시 연결하고 보정하세요.')
        self.previous = stamp
        return fields[1:]


def pose_metrics(landmarks, width, height, arm):
    ids = (11, 13, 15, 23) if arm == 'left' else (12, 14, 16, 24)
    points = [landmarks[i] for i in ids]
    if any(p.visibility < .6 or (p.presence is not None and p.presence < .6)
           or not all(math.isfinite(v) and 0 <= v <= 1 for v in (p.x, p.y)) for p in points):
        return None
    shoulder, elbow, wrist, hip = [(p.x * width, p.y * height) for p in points]
    u = (shoulder[0]-elbow[0], shoulder[1]-elbow[1])
    v = (wrist[0]-elbow[0], wrist[1]-elbow[1])
    norm = math.hypot(*u) * math.hypot(*v)
    if norm < 1:
        return None
    angle = math.degrees(math.acos(max(-1, min(1, sum(a*b for a, b in zip(u, v))/norm))))
    trunk = math.degrees(math.atan2(shoulder[0]-hip[0], hip[1]-shoulder[1]))
    upper = math.degrees(math.atan2(elbow[0]-shoulder[0], elbow[1]-shoulder[1]))
    return dict(angle=angle, trunk=trunk, upper=upper)


class LiveSession:
    def __init__(self, settings_path=None, clock=time.monotonic):
        self.lock = threading.RLock()
        self.clock = clock
        self.settings_path = Path(settings_path) if settings_path else ROOT/'settings.json'
        self.settings = DEFAULTS.copy()
        if self.settings_path.is_file():
            try:
                self.settings = validate_settings(json.loads(self.settings_path.read_text(encoding='utf-8')))
            except (OSError, ValueError, TypeError):
                pass
        self.stop = threading.Event()
        self.threads = []
        self.connected = False
        self.errors = {}
        self.emg = deque(maxlen=250)
        self.pose = None
        self.pose_at = self.emg_at = -math.inf
        self.jpeg = None
        self.calibration = None
        self.phase = 'none'
        self.samples = []
        self.rest = None
        self.generation = 0
        self.reset()

    def reset(self):
        self.auto_resume = False
        self.generation += 1
        self.mode = 'ready'
        self.valid = self.invalid = self.streak = self.best = 0
        self.history = []
        self.elapsed = 0.
        self.cycle = None
        self.armed = False

    def fresh(self):
        now = self.clock()
        return self.connected and not any(key != 'calibration' for key in self.errors) and now-self.emg_at < .35 and now-self.pose_at < .5 and self.pose is not None

    def levels(self):
        if not self.emg:
            return [0., 0.]
        return [statistics.fmean(row[i] for row in self.emg) for i in (0, 2)]

    def fail(self, device, message):
        with self.lock:
            self.auto_resume = False
            self.errors[device] = str(message)
            self.calibration = None
            self.phase = 'none'
            self.cycle = None
            self.armed = False
            if self.mode == 'playing':
                self.mode = 'paused'

    def feed_emg(self, row):
        with self.lock:
            if self.clock()-self.emg_at > .35:
                self.auto_resume = False
            if self.clock()-self.emg_at > .35 and self.mode == 'playing':
                self.mode = 'paused'
                self.cycle, self.armed = None, False
            self.emg.append(row)
            self.emg_at = self.clock()

    def feed_pose(self, pose, jpeg=None):
        with self.lock:
            now = self.clock()
            if now-self.pose_at > .5:
                self.cycle = None
                self.armed = False
                if self.mode == 'playing':
                    self.mode = 'paused'
                    self.auto_resume = True
            self.pose, self.pose_at, self.jpeg = pose, now, jpeg
            if self.phase in ('rest', 'active'):
                self.collect()
            if self.mode != 'playing':
                if self.mode == 'paused' and self.auto_resume and self.fresh() and self.calibration is not None:
                    self.mode = 'playing'
                    self.auto_resume = False
                    self.cycle, self.armed = None, False
                else:
                    return
            if not self.fresh():
                self.auto_resume = self.pose is None and now-self.emg_at < .35 and not self.errors
                self.mode = 'paused'
                self.cycle = None
                self.armed = False
                return
            self.repetition(now)

    def calibrate(self, phase):
        if self.mode == 'playing' or not self.fresh():
            raise ValueError('게임을 멈추고 캠·EMG 신호가 정상인지 확인하세요.')
        if phase not in ('rest', 'active') or phase == 'active' and self.rest is None:
            raise ValueError('먼저 힘을 빼고 팔을 편 상태에서 안정 보정을 진행하세요.')
        self.errors.pop('calibration', None)
        self.auto_resume = False
        self.calibration = None
        self.cycle = None
        self.armed = False
        if phase == 'rest':
            self.rest = None
        self.phase, self.samples, self.phase_start = phase, [], self.clock()

    def collect(self):
        if not self.fresh():
            self.phase = 'none'
            self.errors['calibration'] = '보정 중 신호가 누락됐습니다. 다시 연결하고 보정하세요.'
            return
        self.samples.append((*self.levels(), self.pose.copy()))
        if self.clock()-self.phase_start < 3:
            return
        rows = self.samples
        self.phase = 'none'
        if len(rows) < 15:
            self.errors['calibration'] = '보정 프레임 부족: 다시 연결하고 보정하세요.'
            return
        med = lambda key: statistics.median(row[2][key] for row in rows)
        summary = dict(env=[statistics.median(row[i] for row in rows) for i in (0, 1)],
                       angle=med('angle'), trunk=med('trunk'), upper=med('upper'))
        if self.rest is None:
            self.rest = summary
            self.phase = 'rest_done'
            return
        spans = [summary['env'][i]-self.rest['env'][i] for i in (0, 1)]
        channel = self.settings['emg_channel']-1
        angle_span = self.rest['angle']-summary['angle']
        reasons = []
        if spans[channel] < 30:
            reasons.append(f'CH{channel+1} 수축 신호 부족: 안정 {self.rest["env"][channel]:.0f} → 수축 {summary["env"][channel]:.0f} ADC (증가 {spans[channel]:.0f}, 최소 30 필요)')
        if angle_span < 35:
            reasons.append(f'팔꿈치 굽힘 부족: 안정 {self.rest["angle"]:.0f}° → 수축 {summary["angle"]:.0f}° (차이 {angle_span:.0f}°, 최소 35° 필요)')
        if reasons:
            self.phase = 'rest_done'
            self.errors['calibration'] = ' / '.join(reasons) + '. 자세·센서를 확인하고 수축 보정을 다시 누르세요. 안정 자세를 바꾸면 안정 보정부터 다시 진행하세요.'
            return
        self.calibration = dict(rest=self.rest, active=summary, spans=spans)
        self.phase = 'complete'

    def repetition(self, now):
        cal = self.calibration
        if cal is None:
            self.mode = 'paused'
            return
        pose = self.pose
        extended = cal['rest']['angle']-10
        flexed = cal['active']['angle']+10
        angle = pose['angle']
        if angle >= extended and self.cycle is None:
            self.armed = True
        if not self.armed:
            return
        if self.cycle is None and angle < extended:
            self.cycle = dict(start=now, last=now, flexed=False, emg_seconds=0., pose=True, rms=[[], []])
        cycle = self.cycle
        if cycle is None:
            return
        cycle['flexed'] |= angle <= flexed
        delta = lambda a, b: abs((a-b+180) % 360-180)
        cycle['pose'] &= delta(pose['trunk'], cal['rest']['trunk']) <= 15 and delta(pose['upper'], cal['rest']['upper']) <= 20
        index = self.settings['emg_channel']-1
        level = self.levels()[index]
        if level >= cal['rest']['env'][index] + cal['spans'][index]*self.settings['activation']:
            cycle['emg_seconds'] += min(.2, now-cycle['last'])
        cycle['last'] = now
        for i, raw_index in enumerate((1, 3)):
            values = [row[raw_index] for row in self.emg]
            mean = statistics.fmean(values)
            cycle['rms'][i].append(math.sqrt(statistics.fmean((v-mean)**2 for v in values)))
        duration = now-cycle['start']
        if duration > self.settings['max_duration'] or angle >= extended:
            emg = int(cycle['emg_seconds'] >= .2)
            pose_ok = int(cycle['pose'] and cycle['flexed'] and self.settings['min_duration'] <= duration <= self.settings['max_duration'])
            valid = emg & pose_ok
            num = len(self.history)+1
            self.history.append(dict(id=f'live-{self.generation}-{num}', attempt_id=f'LIVE-SET{num}',
                                     valid=valid, emg_valid=emg, pose_valid=pose_ok, reference_valid=None,
                                     rms1=statistics.fmean(cycle['rms'][0]), rms2=statistics.fmean(cycle['rms'][1])))
            self.elapsed += duration
            self.valid += valid
            self.invalid += 1-valid
            self.streak = self.streak+1 if valid else 0
            self.best = max(self.best, self.streak)
            self.cycle, self.armed = None, False
            if self.valid >= self.settings['goal']:
                self.mode = 'complete'

    def snapshot(self):
        with self.lock:
            fresh = self.fresh()
            if self.mode == 'playing' and not fresh:
                self.auto_resume = (self.pose is None or self.clock()-self.pose_at >= .5) and self.clock()-self.emg_at < .35 and not self.errors
                self.mode = 'paused'
                self.cycle = None
                self.armed = False
            phase = self.phase
            if phase in ('rest', 'active') and (not fresh or self.clock()-self.phase_start > 6):
                self.phase = phase = 'none'
                self.calibration = None
                self.errors['calibration'] = '보정 중 신호가 누락되거나 시간이 초과됐습니다. 다시 연결하세요.'
            return dict(source='live', generation=self.generation, group='live', person='실시간 센서',
                        mode=self.mode, goal=self.settings['goal'], cursor=len(self.history), event_count=0,
                        valid_count=self.valid, invalid_count=self.invalid, elapsed_s=self.elapsed,
                        streak=self.streak, best_streak=self.best, current=None, history=self.history[-16:],
                        telemetry=dict(connected=self.connected, fresh=fresh, errors=self.errors.copy(),
                                       auto_resume=self.auto_resume, angle=self.pose['angle'] if fresh else None, env=self.levels(),
                                       calibration=phase, progress=min(1, (self.clock()-self.phase_start)/3) if phase in ('rest', 'active') else 0,
                                       ready=fresh and self.calibration is not None), settings=self.settings.copy())

    def control(self, payload):
        with self.lock:
            if not isinstance(payload, dict) or set(payload)-{'action', 'goal', 'group'}:
                raise ValueError('알 수 없는 실시간 조작입니다.')
            action = payload.get('action')
            if action == 'configure':
                if self.mode == 'playing':
                    raise ValueError('게임을 멈추고 설정하세요.')
                self.settings = validate_settings({**self.settings, 'goal':payload.get('goal', self.settings['goal'])})
                self.reset()
            elif action == 'reset':
                self.reset()
            elif action == 'start':
                if self.mode not in ('ready', 'paused') or not self.fresh() or self.calibration is None:
                    raise ValueError('캠·EMG 연결과 두 단계 초기 보정을 완료하세요.')
                self.mode = 'playing'
                self.auto_resume = False
                self.cycle, self.armed = None, False
            elif action == 'pause':
                self.auto_resume = False
                if self.mode == 'playing':
                    self.mode = 'paused'
                self.cycle, self.armed = None, False
            else:
                raise ValueError('실시간 모드에서는 저장 기록을 진행할 수 없습니다.')
            return self.snapshot()

    def connect(self, settings):
        settings = validate_settings(settings)
        import serial.tools.list_ports
        if settings['port'] not in [p.device for p in serial.tools.list_ports.comports()]:
            raise ValueError('선택한 COM 포트를 찾을 수 없습니다.')
        import cv2
        import mediapipe
        if not pose_model_path().is_file():
            raise ValueError('자세 모델이 없습니다. scripts/Setup-Live.ps1을 실행하세요.')
        self.close()
        with self.lock:
            self.settings = settings
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.settings_path.with_suffix('.tmp')
            temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(self.settings_path)
            self.errors, self.rest, self.calibration, self.phase = {}, None, None, 'none'
            self.emg.clear()
            self.pose, self.jpeg = None, None
            self.pose_at = self.emg_at = -math.inf
            self.reset()
            self.stop = threading.Event()
            self.connected = True
            self.threads = [threading.Thread(target=fn, daemon=True) for fn in (self.serial_worker, self.camera_worker)]
            for worker in self.threads:
                worker.start()

    def close(self):
        self.auto_resume = False
        self.stop.set()
        for worker in self.threads:
            worker.join(timeout=3)
        if any(worker.is_alive() for worker in self.threads):
            raise ValueError('장치 종료를 기다리는 중입니다. 잠시 후 다시 시도하세요.')
        with self.lock:
            self.connected = False
            self.calibration, self.rest, self.phase, self.jpeg = None, None, 'none', None
            self.cycle, self.armed = None, False
            if self.mode == 'playing':
                self.mode = 'paused'

    def serial_worker(self):
        try:
            import serial
            parser = StreamParser()
            clipped = deque(maxlen=100)
            with serial.Serial(self.settings['port'], 460800, timeout=.2) as conn:
                conn.dtr = False
                conn.rts = True
                if self.stop.wait(.15):
                    return
                conn.reset_input_buffer()
                conn.rts = False
                started = self.clock()
                while not self.stop.is_set():
                    line = conn.read_until(b'\n', 256)
                    if line:
                        row = parser.parse(line.decode('ascii', errors='replace'))
                        if row:
                            clipped.append(any(row[i] <= 2 or row[i] >= 4093 for i in (1, 3)) or any(row[i] >= 4093 for i in (0, 2)))
                            if len(clipped) == 100 and sum(clipped) > 5:
                                raise ValueError('ADC 포화 또는 센서 단선: 부착·배선을 확인하세요.')
                            self.feed_emg(row)
                    if self.clock()-max(started, self.emg_at) > 2:
                        raise ValueError('유효한 센서 데이터가 없습니다. 펌웨어·케이블·프로필을 확인하세요.')
        except Exception as error:
            self.fail('emg', error)

    def camera_worker(self):
        camera = None
        try:
            import cv2
            import mediapipe as mp
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision
            options = vision.PoseLandmarkerOptions(
                base_options=python.BaseOptions(model_asset_buffer=pose_model_path().read_bytes()),
                running_mode=vision.RunningMode.VIDEO, num_poses=1)
            camera = cv2.VideoCapture(self.settings['camera'], cv2.CAP_DSHOW)
            if not camera.isOpened():
                raise ValueError('카메라를 열 수 없습니다. 번호·권한·다른 프로그램 사용 여부를 확인하세요.')
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            with vision.PoseLandmarker.create_from_options(options) as detector:
                previous = -1
                while not self.stop.is_set():
                    ok, frame = camera.read()
                    if not ok:
                        raise ValueError('카메라 영상 수신이 중단됐습니다.')
                    stamp = max(previous+1, int(self.clock()*1000))
                    previous = stamp
                    result = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,
                        data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), stamp)
                    pose = None
                    if result.pose_landmarks:
                        rows = result.pose_landmarks[0]
                        h, w = frame.shape[:2]
                        pose = pose_metrics(rows, w, h, self.settings['arm'])
                        ids = (11, 13, 15) if self.settings['arm'] == 'left' else (12, 14, 16)
                        if pose:
                            for a, b in zip(ids, ids[1:]):
                                cv2.line(frame, (int(rows[a].x*w), int(rows[a].y*h)),
                                         (int(rows[b].x*w), int(rows[b].y*h)), (50, 220, 220), 3)
                    encoded, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    self.feed_pose(pose, jpeg.tobytes() if encoded else None)
                    self.stop.wait(.07)
        except Exception as error:
            self.fail('camera', error)
        finally:
            if camera is not None:
                camera.release()


def devices():
    try:
        from serial.tools.list_ports import comports
        return dict(ports=[dict(device=p.device, description=p.description) for p in comports()], error=None)
    except ImportError:
        return dict(ports=[], error='pyserial이 없습니다. scripts/Setup-Live.ps1을 실행하세요.')
