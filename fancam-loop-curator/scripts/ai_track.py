#!/usr/bin/env python3
"""
AI Keypoint Subject Tracker & Pixel-Exact Eye-Lock Match-Cut Renderer.

Features:
- Multi-person Face + Pose keypoint detection via MediaPipe Tasks (auto-cached in
  ~/.cache/fancam_models/), with automatic OpenCV Haar cascade fallback if offline.
- Multi-track Hungarian association + velocity gating so crossing dancers never
  hijack the locked performer.
- Zero-lag Savitzky-Golay / forward-backward EMA trajectory smoothing.
- Mode A (--mode anchors): emits clean t_rel:cx:cy anchor strings ready for
  render_clip.py plus detailed per-frame keypoint JSON.
- Mode B (--mode eye-lock): pixel-exact sub-pixel Lanczos-4 eye-locked match-cut
  renderer that pins the performer's eye midpoint onto a target coordinate across
  clips/outfits with optional post-render visual QA verification sheet.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request


def _require_pkg(import_name, pip_name=None):
    try:
        return __import__(import_name)
    except ImportError:
        pkg = pip_name or import_name
        sys.stderr.write(
            f"Error: Missing required package '{import_name}'.\n"
            f"Install with: pip install {pkg}\n"
        )
        sys.exit(1)


cv2 = _require_pkg("cv2", "opencv-python")
np = _require_pkg("numpy", "numpy")

try:
    from scipy.optimize import linear_sum_assignment
    from scipy.signal import savgol_filter

    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False

try:
    import mediapipe as mp

    HAS_MEDIAPIPE = True
except ImportError:
    mp = None
    HAS_MEDIAPIPE = False

try:
    from PIL import Image, ImageDraw, ImageFont

    HAS_PIL = True
except ImportError:
    HAS_PIL = False


MODEL_CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "fancam_models")
FACE_MODEL_NAME = "face_landmarker.task"
POSE_MODEL_NAME = "pose_landmarker_lite.task"
FACE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
)
POSE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
)

# MediaPipe FaceLandmarker indices
IDX_L_IRIS = 468
IDX_R_IRIS = 473
IDX_L_EYE_CORNERS = (33, 133)
IDX_R_EYE_CORNERS = (362, 263)

# MediaPipe PoseLandmarker indices
POSE_NOSE = 0
POSE_L_EYE = 2
POSE_R_EYE = 5
POSE_L_SHOULDER = 11
POSE_R_SHOULDER = 12
POSE_L_HIP = 23
POSE_R_HIP = 24


def require_bin(name):
    if shutil.which(name) is None:
        sys.stderr.write(f"Error: '{name}' not found in PATH.\n")
        sys.exit(1)


def parse_pair(text, name):
    try:
        a, b = map(float, text.split(",", 1))
        return a, b
    except Exception:
        raise argparse.ArgumentTypeError(f"Invalid {name} '{text}': expected 'x,y'")


def parse_fps_rational(fps_str):
    if "/" in str(fps_str):
        num, den = map(float, str(fps_str).split("/", 1))
        return num / den if den else 60.0
    return float(fps_str)


def probe_video(path):
    require_bin("ffprobe")
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=index,codec_type,width,height,r_frame_rate,avg_frame_rate,duration",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        path,
    ]
    data = json.loads(subprocess.check_output(cmd))
    v_stream = None
    has_audio = False
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and v_stream is None:
            v_stream = s
        elif s.get("codec_type") == "audio":
            has_audio = True
    if v_stream is None:
        raise RuntimeError(f"No video stream found in {path}")
    fps_str = v_stream.get("r_frame_rate") or v_stream.get("avg_frame_rate") or "60/1"
    if fps_str == "0/0":
        fps_str = v_stream.get("avg_frame_rate") or "60/1"
    fps = parse_fps_rational(fps_str)
    dur = float(v_stream.get("duration") or data.get("format", {}).get("duration") or 0.0)
    return {
        "width": int(v_stream["width"]),
        "height": int(v_stream["height"]),
        "fps": fps,
        "fps_str": fps_str,
        "duration": dur,
        "has_audio": has_audio,
    }


def ensure_model(filename, url, timeout=30):
    os.makedirs(MODEL_CACHE_DIR, exist_ok=True)
    dst = os.path.join(MODEL_CACHE_DIR, filename)
    if os.path.isfile(dst) and os.path.getsize(dst) > 100_000:
        return dst
    tmp = dst + f".part.{os.getpid()}"
    try:
        sys.stderr.write(f"[ai_track] Downloading {filename} -> {dst} ...\n")
        req = urllib.request.Request(url, headers={"User-Agent": "fancam-ai-track/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as f:
            shutil.copyfileobj(resp, f)
        if os.path.getsize(tmp) < 100_000:
            raise IOError("Downloaded model unexpectedly small")
        os.replace(tmp, dst)
        return dst
    except Exception as exc:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        sys.stderr.write(
            f"[ai_track] Warning: Could not download {filename} ({exc}); "
            "falling back to OpenCV Haar detector.\n"
        )
        return None


class KeypointDetector:
    """Multi-person face + pose detector using MediaPipe Tasks with Haar fallback."""

    def __init__(self, need_pose=True, max_people=6):
        self.backend = "haar"
        self.face_lm = None
        self.pose_lm = None
        self.haar_face = None
        self.haar_eye = None
        self.need_pose = need_pose

        if HAS_MEDIAPIPE and hasattr(mp, "tasks") and hasattr(mp.tasks, "vision"):
            face_path = ensure_model(FACE_MODEL_NAME, FACE_MODEL_URL)
            pose_path = ensure_model(POSE_MODEL_NAME, POSE_MODEL_URL) if need_pose else None
            if face_path is not None:
                try:
                    vision = mp.tasks.vision
                    base_opts = mp.tasks.BaseOptions
                    f_opts = vision.FaceLandmarkerOptions(
                        base_options=base_opts(model_asset_path=face_path),
                        running_mode=vision.RunningMode.IMAGE,
                        num_faces=max_people,
                        min_face_detection_confidence=0.25,
                        min_face_presence_confidence=0.25,
                    )
                    self.face_lm = vision.FaceLandmarker.create_from_options(f_opts)
                    if need_pose and pose_path is not None:
                        p_opts = vision.PoseLandmarkerOptions(
                            base_options=base_opts(model_asset_path=pose_path),
                            running_mode=vision.RunningMode.IMAGE,
                            num_poses=max_people,
                            min_pose_detection_confidence=0.25,
                            min_pose_presence_confidence=0.25,
                        )
                        self.pose_lm = vision.PoseLandmarker.create_from_options(p_opts)
                    self.backend = "mediapipe"
                except Exception as exc:
                    sys.stderr.write(
                        f"[ai_track] Warning: MediaPipe init failed ({exc}); "
                        "falling back to OpenCV Haar.\n"
                    )
                    self.close()
        elif not HAS_MEDIAPIPE:
            sys.stderr.write(
                "[ai_track] Note: 'mediapipe' not installed (pip install mediapipe); "
                "using OpenCV Haar face/eye fallback.\n"
            )

        if self.backend == "haar":
            hdir = getattr(cv2.data, "haarcascades", "")
            self.haar_face = cv2.CascadeClassifier(
                os.path.join(hdir, "haarcascade_frontalface_default.xml")
            )
            self.haar_eye = cv2.CascadeClassifier(
                os.path.join(hdir, "haarcascade_eye.xml")
            )

    def close(self):
        if self.face_lm is not None:
            try:
                self.face_lm.close()
            except Exception:
                pass
            self.face_lm = None
        if self.pose_lm is not None:
            try:
                self.pose_lm.close()
            except Exception:
                pass
            self.pose_lm = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def detect_people(self, bgr):
        """Return list of per-person keypoint dicts in normalized coords + interocular_px."""
        h, w = bgr.shape[:2]
        if self.backend == "mediapipe":
            return self._detect_mediapipe(bgr, w, h)
        return self._detect_haar(bgr, w, h)

    def _detect_mediapipe(self, bgr, w, h):
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        faces = []
        fres = self.face_lm.detect(mp_img)
        for lm in fres.face_landmarks:
            if len(lm) > IDX_R_IRIS:
                lx, ly = lm[IDX_L_IRIS].x, lm[IDX_L_IRIS].y
                rx, ry = lm[IDX_R_IRIS].x, lm[IDX_R_IRIS].y
            else:
                lx = 0.5 * (lm[IDX_L_EYE_CORNERS[0]].x + lm[IDX_L_EYE_CORNERS[1]].x)
                ly = 0.5 * (lm[IDX_L_EYE_CORNERS[0]].y + lm[IDX_L_EYE_CORNERS[1]].y)
                rx = 0.5 * (lm[IDX_R_EYE_CORNERS[0]].x + lm[IDX_R_EYE_CORNERS[1]].x)
                ry = 0.5 * (lm[IDX_R_EYE_CORNERS[0]].y + lm[IDX_R_EYE_CORNERS[1]].y)
            eye_cx = 0.5 * (lx + rx)
            eye_cy = 0.5 * (ly + ry)
            dx_px = (rx - lx) * w
            dy_px = (ry - ly) * h
            io_px = math.hypot(dx_px, dy_px)
            # Ensure left-to-right orientation for roll angle
            if dx_px < 0:
                dx_px, dy_px = -dx_px, -dy_px
            roll_deg = math.degrees(math.atan2(dy_px, dx_px)) if io_px > 1e-3 else 0.0
            faces.append(
                {
                    "eye_cx": float(eye_cx),
                    "eye_cy": float(eye_cy),
                    "l_eye": (float(lx), float(ly)),
                    "r_eye": (float(rx), float(ry)),
                    "interocular_px": float(io_px),
                    "roll_deg": float(roll_deg),
                    "shoulder_cx": None,
                    "shoulder_cy": None,
                    "hip_cx": None,
                    "hip_cy": None,
                    "confidence": 1.0,
                }
            )

        poses = []
        if self.pose_lm is not None:
            pres = self.pose_lm.detect(mp_img)
            for plm in pres.pose_landmarks:
                ls, rs = plm[POSE_L_SHOULDER], plm[POSE_R_SHOULDER]
                lh, rh = plm[POSE_L_HIP], plm[POSE_R_HIP]
                le, re = plm[POSE_L_EYE], plm[POSE_R_EYE]
                nose = plm[POSE_NOSE]

                sh_vis = min(ls.visibility, rs.visibility)
                hip_vis = min(lh.visibility, rh.visibility)
                eye_vis = min(le.visibility, re.visibility)

                sh_cx = 0.5 * (ls.x + rs.x) if sh_vis >= 0.25 else None
                sh_cy = 0.5 * (ls.y + rs.y) if sh_vis >= 0.25 else None
                hip_cx = 0.5 * (lh.x + rh.x) if hip_vis >= 0.25 else None
                hip_cy = 0.5 * (lh.y + rh.y) if hip_vis >= 0.25 else None

                if eye_vis >= 0.25:
                    pe_cx = 0.5 * (le.x + re.x)
                    pe_cy = 0.5 * (le.y + re.y)
                    p_io = math.hypot((re.x - le.x) * w, (re.y - le.y) * h)
                elif nose.visibility >= 0.25:
                    pe_cx, pe_cy, p_io = nose.x, nose.y, None
                elif sh_cx is not None:
                    pe_cx, pe_cy, p_io = sh_cx, max(0.0, sh_cy - 0.14), None
                else:
                    continue

                poses.append(
                    {
                        "eye_cx": float(pe_cx),
                        "eye_cy": float(pe_cy),
                        "interocular_px": float(p_io) if p_io is not None else None,
                        "shoulder_cx": float(sh_cx) if sh_cx is not None else None,
                        "shoulder_cy": float(sh_cy) if sh_cy is not None else None,
                        "hip_cx": float(hip_cx) if hip_cx is not None else None,
                        "hip_cy": float(hip_cy) if hip_cy is not None else None,
                        "confidence": float(max(sh_vis, eye_vis, nose.visibility) * 0.8),
                    }
                )

        # Merge faces and poses by head proximity; suppress duplicate ghost poses
        # overlapping an already-detected face so they never create fake people.
        used_poses = set()
        for f in faces:
            best_j = -1
            best_d = 0.20
            for j, p in enumerate(poses):
                if j in used_poses:
                    continue
                d = math.hypot(f["eye_cx"] - p["eye_cx"], f["eye_cy"] - p["eye_cy"])
                if d < best_d:
                    best_d = d
                    best_j = j
            if best_j >= 0:
                used_poses.add(best_j)
                p = poses[best_j]
                f["shoulder_cx"] = p["shoulder_cx"]
                f["shoulder_cy"] = p["shoulder_cy"]
                f["hip_cx"] = p["hip_cx"]
                f["hip_cy"] = p["hip_cy"]

        people = list(faces)
        for j, p in enumerate(poses):
            if j in used_poses:
                continue
            # Discard duplicate pose detections whose head sits on top of a detected face
            if any(
                math.hypot(f["eye_cx"] - p["eye_cx"], f["eye_cy"] - p["eye_cy"]) < 0.20
                for f in faces
            ):
                continue
            people.append(
                {
                    "eye_cx": p["eye_cx"],
                    "eye_cy": p["eye_cy"],
                    "l_eye": None,
                    "r_eye": None,
                    "interocular_px": p["interocular_px"],
                    "roll_deg": 0.0,
                    "shoulder_cx": p["shoulder_cx"],
                    "shoulder_cy": p["shoulder_cy"],
                    "hip_cx": p["hip_cx"],
                    "hip_cy": p["hip_cy"],
                    "confidence": p["confidence"],
                }
            )
        return people

    def _detect_haar(self, bgr, w, h):
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        rects = self.haar_face.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=4, minSize=(36, 36)
        )
        people = []
        for fx, fy, fw, fh in rects:
            roi = gray[fy : fy + int(fh * 0.65), fx : fx + fw]
            eyes = self.haar_eye.detectMultiScale(roi, scaleFactor=1.1, minNeighbors=3)
            eye_cx = (fx + 0.5 * fw) / float(w)
            eye_cy = (fy + 0.38 * fh) / float(h)
            io_px = 0.42 * fw
            if len(eyes) >= 2:
                eyes_sorted = sorted(eyes, key=lambda e: e[2] * e[3], reverse=True)[:2]
                eyes_sorted.sort(key=lambda e: e[0])
                e1, e2 = eyes_sorted
                x1, y1 = fx + e1[0] + 0.5 * e1[2], fy + e1[1] + 0.5 * e1[3]
                x2, y2 = fx + e2[0] + 0.5 * e2[2], fy + e2[1] + 0.5 * e2[3]
                eye_cx = 0.5 * (x1 + x2) / float(w)
                eye_cy = 0.5 * (y1 + y2) / float(h)
                io_px = math.hypot(x2 - x1, y2 - y1)
            people.append(
                {
                    "eye_cx": float(eye_cx),
                    "eye_cy": float(eye_cy),
                    "l_eye": None,
                    "r_eye": None,
                    "interocular_px": float(io_px),
                    "roll_deg": 0.0,
                    "shoulder_cx": float(eye_cx),
                    "shoulder_cy": float(min(1.0, eye_cy + (fh * 1.15) / float(h))),
                    "hip_cx": None,
                    "hip_cy": None,
                    "confidence": 0.65,
                }
            )
        return people


def person_target_point(person, target):
    """Extract normalized (cx, cy) for the requested body target."""
    ex, ey = person["eye_cx"], person["eye_cy"]
    sx, sy = person.get("shoulder_cx"), person.get("shoulder_cy")
    hx, hy = person.get("hip_cx"), person.get("hip_cy")

    if target == "face":
        return ex, ey
    if target == "upper":
        if sx is not None and sy is not None:
            return 0.45 * ex + 0.55 * sx, 0.45 * ey + 0.55 * sy
        return ex, min(0.95, ey + 0.12)
    if target == "torso":
        if sx is not None and sy is not None and hx is not None and hy is not None:
            return 0.60 * sx + 0.40 * hx, 0.60 * sy + 0.40 * hy
        if sx is not None and sy is not None:
            return sx, min(0.95, sy + 0.14)
        return ex, min(0.95, ey + 0.25)
    if target == "hips":
        if hx is not None and hy is not None:
            return hx, hy
        if sx is not None and sy is not None:
            return sx, min(0.95, sy + 0.28)
        return ex, min(0.95, ey + 0.42)
    return ex, ey


class MultiPersonTracker:
    """Hungarian multi-person tracker that locks onto the seeded performer."""

    def __init__(self, seed_xy, target="face", max_jump=0.22):
        self.seed_xy = seed_xy
        self.target = target
        self.max_jump = max_jump
        self.tracks = {}
        self.next_id = 1
        self.primary_id = None

    def _anchor_of(self, person):
        # Use eye midpoint for matching consistency (tighter than hips/shoulders)
        return person["eye_cx"], person["eye_cy"]

    def update(self, people, frame_idx):
        # Predict each active track's current position using damped velocity
        active_ids = [
            tid for tid, tr in self.tracks.items() if (frame_idx - tr["last_seen"]) <= 30
        ]
        preds = {}
        for tid in active_ids:
            tr = self.tracks[tid]
            dt = max(1, frame_idx - tr["last_seen"])
            decay = 0.80 ** dt
            px = tr["x"] + tr["vx"] * min(dt, 4) * decay
            py = tr["y"] + tr["vy"] * min(dt, 4) * decay
            preds[tid] = (px, py, tr.get("io_px"))

        matched_tracks = {}
        matched_dets = set()

        if active_ids and people:
            cost = np.full((len(active_ids), len(people)), 1e6, dtype=np.float64)
            for i, tid in enumerate(active_ids):
                px, py, p_io = preds[tid]
                for j, p in enumerate(people):
                    ax, ay = self._anchor_of(p)
                    dist = math.hypot(ax - px, ay - py)
                    scale_pen = 0.0
                    if p_io and p.get("interocular_px"):
                        ratio = max(p_io, p["interocular_px"]) / max(
                            1.0, min(p_io, p["interocular_px"])
                        )
                        scale_pen = 0.06 * max(0.0, ratio - 1.15)
                    cost[i, j] = dist + scale_pen

            if HAS_SCIPY:
                row_ind, col_ind = linear_sum_assignment(cost)
            else:
                # Greedy fallback if scipy unavailable
                pairs = []
                for i in range(len(active_ids)):
                    for j in range(len(people)):
                        pairs.append((cost[i, j], i, j))
                pairs.sort()
                used_r, used_c = set(), set()
                row_ind, col_ind = [], []
                for c, i, j in pairs:
                    if i not in used_r and j not in used_c:
                        used_r.add(i)
                        used_c.add(j)
                        row_ind.append(i)
                        col_ind.append(j)

            for i, j in zip(row_ind, col_ind):
                tid = active_ids[i]
                dt = max(1, frame_idx - self.tracks[tid]["last_seen"])
                gate = self.max_jump * (1.0 + 0.12 * min(dt - 1, 10))
                if cost[i, j] <= gate:
                    matched_tracks[tid] = j
                    matched_dets.add(j)

        # Update matched tracks
        for tid, j in matched_tracks.items():
            p = people[j]
            ax, ay = self._anchor_of(p)
            tr = self.tracks[tid]
            dt = max(1, frame_idx - tr["last_seen"])
            new_vx = (ax - tr["x"]) / dt
            new_vy = (ay - tr["y"]) / dt
            tr["vx"] = 0.55 * tr["vx"] + 0.45 * new_vx
            tr["vy"] = 0.55 * tr["vy"] + 0.45 * new_vy
            tr["x"] = ax
            tr["y"] = ay
            if p.get("interocular_px"):
                tr["io_px"] = (
                    p["interocular_px"]
                    if tr.get("io_px") is None
                    else 0.7 * tr["io_px"] + 0.3 * p["interocular_px"]
                )
            tr["last_seen"] = frame_idx
            tr["last_person"] = p

        # Create tracks for unmatched detections
        for j, p in enumerate(people):
            if j in matched_dets:
                continue
            ax, ay = self._anchor_of(p)
            tid = self.next_id
            self.next_id += 1
            self.tracks[tid] = {
                "x": ax,
                "y": ay,
                "vx": 0.0,
                "vy": 0.0,
                "io_px": p.get("interocular_px"),
                "last_seen": frame_idx,
                "last_person": p,
            }
            matched_tracks[tid] = j

        # Lock primary_id on first available detection closest to seed
        if self.primary_id is None and matched_tracks:
            sx, sy = self.seed_xy
            best_tid = None
            best_d = 1e9
            for tid, j in matched_tracks.items():
                p = people[j]
                tx, ty = person_target_point(p, self.target)
                ex, ey = p["eye_cx"], p["eye_cy"]
                d = min(math.hypot(tx - sx, ty - sy), math.hypot(ex - sx, ey - sy))
                if d < best_d:
                    best_d = d
                    best_tid = tid
            self.primary_id = best_tid

        if self.primary_id is not None and self.primary_id in matched_tracks:
            return people[matched_tracks[self.primary_id]]

        # If primary was lost for a long occlusion (>12 frames), allow careful re-lock
        # near primary's last known position
        if self.primary_id is not None and people:
            ptr = self.tracks[self.primary_id]
            if (frame_idx - ptr["last_seen"]) > 12:
                best_j = -1
                best_d = 0.18
                for j, p in enumerate(people):
                    d = math.hypot(p["eye_cx"] - ptr["x"], p["eye_cy"] - ptr["y"])
                    if d < best_d:
                        best_d = d
                        best_j = j
                if best_j >= 0:
                    p = people[best_j]
                    ptr["x"], ptr["y"] = p["eye_cx"], p["eye_cy"]
                    ptr["vx"], ptr["vy"] = 0.0, 0.0
                    ptr["last_seen"] = frame_idx
                    ptr["last_person"] = p
                    return p

        return None


def is_scene_cut(prev_small, cur_small):
    """Fast scene-cut detector on 64x64 thumbnails (catches hard cuts without false positives)."""
    if prev_small is None or cur_small is None:
        return False
    mad = float(np.mean(np.abs(cur_small.astype(np.float32) - prev_small.astype(np.float32))))
    if mad > 34.0:
        return True
    h1 = cv2.calcHist([prev_small], [0, 1, 2], None, [8, 8, 8], [0, 256, 0, 256, 0, 256]).flatten()
    h2 = cv2.calcHist([cur_small], [0, 1, 2], None, [8, 8, 8], [0, 256, 0, 256, 0, 256]).flatten()
    cv2.normalize(h1, h1)
    cv2.normalize(h2, h2)
    corr = float(cv2.compareHist(h1, h2, cv2.HISTCMP_CORREL))
    return corr < 0.52 and mad > 18.0


def interpolate_and_smooth(series, fps, smooth_sec=0.30, shot_ids=None):
    """Interpolate NaN gaps and apply zero-lag Savitzky-Golay (or zero-lag EMA) smoothing.
    When shot_ids is provided, smooths each shot independently so hard cuts never smear.
    """
    arr = np.asarray(series, dtype=np.float64)
    n = len(arr)
    if n == 0:
        return arr

    if shot_ids is not None and len(shot_ids) == n:
        out = np.zeros(n, dtype=np.float64)
        start = 0
        while start < n:
            sid = shot_ids[start]
            end = start + 1
            while end < n and shot_ids[end] == sid:
                end += 1
            seg = interpolate_and_smooth(arr[start:end], fps, smooth_sec=smooth_sec, shot_ids=None)
            out[start:end] = seg
            start = end
        return out

    valid = np.isfinite(arr)
    if not np.any(valid):
        return np.zeros(n, dtype=np.float64)
    idx = np.arange(n, dtype=np.float64)
    filled = np.interp(idx, idx[valid], arr[valid])
    if n < 5 or smooth_sec <= 0:
        return filled

    win = int(round(smooth_sec * fps))
    if win % 2 == 0:
        win += 1
    win = max(5, min(win, n if n % 2 == 1 else n - 1))
    if win < 5:
        return filled

    if HAS_SCIPY:
        poly = min(2, win - 2)
        return savgol_filter(filled, window_length=win, polyorder=poly, mode="interp")

    # Zero-lag forward-backward EMA fallback
    alpha = 2.0 / (win + 1.0)
    fwd = filled.copy()
    for i in range(1, n):
        fwd[i] = alpha * filled[i] + (1.0 - alpha) * fwd[i - 1]
    bwd = fwd.copy()
    for i in range(n - 2, -1, -1):
        bwd[i] = alpha * fwd[i] + (1.0 - alpha) * bwd[i + 1]
    return bwd


def open_ffmpeg_reader(video_path, start, dur, out_w, out_h, fps_str=None):
    require_bin("ffmpeg")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.6f}"]
    cmd += ["-i", video_path]
    if dur > 0:
        cmd += ["-t", f"{dur:.6f}"]
    vf_parts = []
    if fps_str:
        vf_parts.append(f"fps={fps_str}")
    if vf_parts:
        cmd += ["-vf", ",".join(vf_parts)]
    cmd += ["-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return proc


def read_raw_frame(proc, w, h):
    nbytes = w * h * 3
    buf = proc.stdout.read(nbytes)
    if len(buf) < nbytes:
        return None
    return np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 3))


def build_qa_sheet(frames_info, out_path, title=""):
    """Build a crisp 3x2 labeled visual QA contact sheet JPEG."""
    if not frames_info:
        return
    cols = min(3, len(frames_info))
    rows = int(math.ceil(len(frames_info) / float(cols)))
    tile_w = 360
    sample_h, sample_w = frames_info[0]["bgr"].shape[:2]
    tile_h = int(round(tile_w * sample_h / float(sample_w)))
    pad = 8
    header_h = 34 if title else 0

    canvas = np.full(
        (header_h + rows * (tile_h + pad) + pad, cols * (tile_w + pad) + pad, 3),
        18,
        dtype=np.uint8,
    )
    if title:
        cv2.putText(
            canvas,
            title,
            (12, 23),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.58,
            (235, 240, 245),
            1,
            cv2.LINE_AA,
        )

    for idx, item in enumerate(frames_info):
        r = idx // cols
        c = idx % cols
        tile = cv2.resize(item["bgr"], (tile_w, tile_h), interpolation=cv2.INTER_AREA)
        # Draw target crosshair if provided
        if "target_xy" in item and item["target_xy"] is not None:
            tx = int(round(item["target_xy"][0] * tile_w))
            ty = int(round(item["target_xy"][1] * tile_h))
            cv2.line(tile, (0, ty), (tile_w - 1, ty), (0, 255, 255), 1, cv2.LINE_AA)
            cv2.line(tile, (tx, 0), (tx, tile_h - 1), (0, 255, 255), 1, cv2.LINE_AA)
            cv2.circle(tile, (tx, ty), 7, (0, 255, 255), 1, cv2.LINE_AA)
        if "meas_xy" in item and item["meas_xy"] is not None:
            mx = int(round(item["meas_xy"][0] * tile_w))
            my = int(round(item["meas_xy"][1] * tile_h))
            cv2.circle(tile, (mx, my), 4, (0, 255, 90), -1, cv2.LINE_AA)
        if "eyes_xy" in item and item["eyes_xy"] is not None:
            for ex, ey in item["eyes_xy"]:
                px = int(round(ex * tile_w))
                py = int(round(ey * tile_h))
                cv2.circle(tile, (px, py), 3, (255, 80, 220), -1, cv2.LINE_AA)

        label = item.get("label", "")
        if label:
            cv2.rectangle(tile, (0, 0), (tile_w, 24), (0, 0, 0), -1)
            cv2.putText(
                tile,
                label,
                (6, 17),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.44,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

        y0 = header_h + pad + r * (tile_h + pad)
        x0 = pad + c * (tile_w + pad)
        canvas[y0 : y0 + tile_h, x0 : x0 + tile_w] = tile

    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    cv2.imwrite(out_path, canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 92])


def run_mode_anchors(args, info):
    w, h = info["width"], info["height"]
    dur = args.dur if args.dur > 0 else max(0.0, info["duration"] - args.start)
    sample_fps = max(1.0, float(args.sample_fps))
    seed_xy = parse_pair(args.seed, "--seed")

    t0 = time.perf_counter()
    proc = open_ffmpeg_reader(
        args.input, args.start, dur, w, h, fps_str=f"{sample_fps:.6f}"
    )
    tracker = MultiPersonTracker(seed_xy=seed_xy, target=args.target)
    raw_records = []
    shot_ids = []
    qa_samples = []
    prev_small = None
    cur_shot = 0

    with KeypointDetector(need_pose=True, max_people=6) as det:
        idx = 0
        while True:
            frame = read_raw_frame(proc, w, h)
            if frame is None:
                break
            t_rel = idx / sample_fps
            cur_small = cv2.resize(frame, (64, 64), interpolation=cv2.INTER_AREA)
            if is_scene_cut(prev_small, cur_small):
                cur_shot += 1
                tracker = MultiPersonTracker(seed_xy=seed_xy, target=args.target)
            prev_small = cur_small
            shot_ids.append(cur_shot)
            people = det.detect_people(frame)
            p = tracker.update(people, idx)

            if p is not None:
                tcx, tcy = person_target_point(p, args.target)
                rec = {
                    "t_rel": round(t_rel, 4),
                    "eye_cx": p["eye_cx"],
                    "eye_cy": p["eye_cy"],
                    "interocular_px": p["interocular_px"],
                    "shoulder_cx": p["shoulder_cx"],
                    "shoulder_cy": p["shoulder_cy"],
                    "hip_cx": p["hip_cx"],
                    "hip_cy": p["hip_cy"],
                    "target_cx": tcx,
                    "target_cy": tcy,
                    "confidence": round(float(p["confidence"]), 4),
                }
            else:
                rec = {
                    "t_rel": round(t_rel, 4),
                    "eye_cx": math.nan,
                    "eye_cy": math.nan,
                    "interocular_px": math.nan,
                    "shoulder_cx": math.nan,
                    "shoulder_cy": math.nan,
                    "hip_cx": math.nan,
                    "hip_cy": math.nan,
                    "target_cx": math.nan,
                    "target_cy": math.nan,
                    "confidence": 0.0,
                }
            raw_records.append(rec)
            if args.qa_out:
                qa_samples.append((t_rel, frame.copy()))
            idx += 1

        backend_used = det.backend

    proc.wait()
    n = len(raw_records)
    if n == 0:
        sys.stderr.write("Error: No frames decoded from input slice.\n")
        sys.exit(1)

    def _smooth_field(key, default_val=None):
        vals = [
            float(r[key]) if (r[key] is not None and math.isfinite(r[key])) else math.nan
            for r in raw_records
        ]
        if not any(math.isfinite(v) for v in vals):
            return [default_val] * n
        sm = interpolate_and_smooth(
            vals, sample_fps, smooth_sec=args.smooth_win, shot_ids=shot_ids
        )
        return [float(v) for v in sm]

    sm_eye_x = _smooth_field("eye_cx", seed_xy[0])
    sm_eye_y = _smooth_field("eye_cy", seed_xy[1])
    sm_io = _smooth_field("interocular_px", 0.0)
    sm_sh_x = _smooth_field("shoulder_cx", None)
    sm_sh_y = _smooth_field("shoulder_cy", None)
    sm_hip_x = _smooth_field("hip_cx", None)
    sm_hip_y = _smooth_field("hip_cy", None)
    sm_tx = _smooth_field("target_cx", seed_xy[0])
    sm_ty = _smooth_field("target_cy", seed_xy[1])

    frames_out = []
    for i, r in enumerate(raw_records):
        frames_out.append(
            {
                "t_rel": round(r["t_rel"], 4),
                "eye_cx": round(sm_eye_x[i], 5),
                "eye_cy": round(sm_eye_y[i], 5),
                "interocular_px": round(sm_io[i], 2) if sm_io[i] is not None else None,
                "shoulder_cx": round(sm_sh_x[i], 5) if sm_sh_x[i] is not None else None,
                "shoulder_cy": round(sm_sh_y[i], 5) if sm_sh_y[i] is not None else None,
                "hip_cx": round(sm_hip_x[i], 5) if sm_hip_x[i] is not None else None,
                "hip_cy": round(sm_hip_y[i], 5) if sm_hip_y[i] is not None else None,
                "target_cx": round(sm_tx[i], 5),
                "target_cy": round(sm_ty[i], 5),
                "confidence": r["confidence"],
            }
        )

    # Emit compact anchor knots at requested spacing (default every 0.50s + final frame)
    step = max(0.0, float(args.anchor_step))
    anchor_indices = []
    if step <= 0:
        anchor_indices = list(range(n))
    else:
        last_t = -1e9
        for i, f in enumerate(frames_out):
            if f["t_rel"] - last_t >= step - 1e-4 or i == n - 1:
                anchor_indices.append(i)
                last_t = f["t_rel"]

    anchors_str = ",".join(
        f"{frames_out[i]['t_rel']:.2f}:{frames_out[i]['target_cx']:.3f}:{frames_out[i]['target_cy']:.3f}"
        for i in anchor_indices
    )

    det_rate = sum(1 for r in raw_records if r["confidence"] > 0) / float(n)
    elapsed = time.perf_counter() - t0

    if args.out_json:
        out_dir = os.path.dirname(os.path.abspath(args.out_json))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        payload = {
            "mode": "anchors",
            "backend": backend_used,
            "input": os.path.basename(args.input),
            "start": args.start,
            "dur": round(dur, 4),
            "width": w,
            "height": h,
            "sample_fps": sample_fps,
            "target": args.target,
            "seed": list(seed_xy),
            "detection_rate": round(det_rate, 4),
            "anchors": anchors_str,
            "frames": frames_out,
        }
        with open(args.out_json, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

    if args.qa_out and qa_samples:
        pick_idx = np.linspace(0, len(qa_samples) - 1, min(6, len(qa_samples))).astype(int)
        qa_items = []
        for pi in pick_idx:
            t_rel, bgr = qa_samples[pi]
            fo = frames_out[pi]
            qa_items.append(
                {
                    "bgr": bgr,
                    "target_xy": (fo["target_cx"], fo["target_cy"]),
                    "meas_xy": (fo["eye_cx"], fo["eye_cy"]),
                    "label": f"t={t_rel:.2f}s target=({fo['target_cx']:.2f},{fo['target_cy']:.2f}) c={fo['confidence']:.2f}",
                }
            )
        build_qa_sheet(
            qa_items,
            args.qa_out,
            title=f"AI Track Anchors ({args.target}, {backend_used}, det={det_rate*100:.0f}%)",
        )

    print(f"[ai_track] backend={backend_used} frames={n} det_rate={det_rate*100:.1f}% time={elapsed:.2f}s")
    print(f'--anchors "{anchors_str}"')
    print(f'--keyframes "{anchors_str}"')
    if args.out_json:
        print(f"[ai_track] JSON saved: {args.out_json}")


def run_mode_eye_lock(args, info):
    if not args.out:
        sys.stderr.write("Error: --out is required for --mode eye-lock.\n")
        sys.exit(1)

    src_w, src_h = info["width"], info["height"]
    dur = args.dur if args.dur > 0 else max(0.0, info["duration"] - args.start)
    out_w, out_h = int(args.width), int(args.height)
    fps_str = info["fps_str"] if args.fps == "source" else str(args.fps)
    out_fps = parse_fps_rational(fps_str)
    seed_xy = parse_pair(args.seed, "--seed")
    target_eye = parse_pair(args.target_eye, "--target-eye")
    eye_scale = float(args.eye_scale)

    t0 = time.perf_counter()

    # Pass 1: Detect eye landmarks at exact output fps so hard-cut boundaries align frame-for-frame.
    detect_fps = min(out_fps, float(args.detect_fps)) if args.detect_fps > 0 else out_fps
    det_fps_str = fps_str if (args.detect_fps <= 0 or abs(detect_fps - out_fps) < 0.1) else f"{detect_fps:.6f}"
    proc_det = open_ffmpeg_reader(
        args.input, args.start, dur, src_w, src_h, fps_str=det_fps_str
    )
    tracker = MultiPersonTracker(seed_xy=seed_xy, target="face")
    det_t = []
    det_shots = []
    det_ex, det_ey, det_io, det_roll, det_conf = [], [], [], [], []
    prev_small = None
    cur_shot = 0

    with KeypointDetector(need_pose=False, max_people=6) as det:
        idx = 0
        while True:
            frame = read_raw_frame(proc_det, src_w, src_h)
            if frame is None:
                break
            cur_small = cv2.resize(frame, (64, 64), interpolation=cv2.INTER_AREA)
            if is_scene_cut(prev_small, cur_small):
                cur_shot += 1
                tracker = MultiPersonTracker(seed_xy=seed_xy, target="face")
            prev_small = cur_small
            det_shots.append(cur_shot)
            people = det.detect_people(frame)
            p = tracker.update(people, idx)
            det_t.append(idx / detect_fps)
            if p is not None and p.get("interocular_px") and p["interocular_px"] > 2.0:
                det_ex.append(p["eye_cx"] * src_w)
                det_ey.append(p["eye_cy"] * src_h)
                det_io.append(p["interocular_px"])
                det_roll.append(p.get("roll_deg", 0.0))
                det_conf.append(p["confidence"])
            elif p is not None:
                det_ex.append(p["eye_cx"] * src_w)
                det_ey.append(p["eye_cy"] * src_h)
                det_io.append(math.nan)
                det_roll.append(math.nan)
                det_conf.append(p["confidence"] * 0.5)
            else:
                det_ex.append(math.nan)
                det_ey.append(math.nan)
                det_io.append(math.nan)
                det_roll.append(math.nan)
                det_conf.append(0.0)
            idx += 1
        backend_used = det.backend
    proc_det.wait()

    n_det = len(det_t)
    if n_det == 0:
        sys.stderr.write("Error: No frames decoded from input slice.\n")
        sys.exit(1)

    det_rate = sum(1 for c in det_conf if c > 0) / float(n_det)
    if det_rate == 0.0:
        sys.stderr.write("Error: No faces or poses detected in input slice.\n")
        sys.exit(1)

    # Zero-lag shot-segmented smoothing: tight window on eye midpoint (razor-pinned lock)
    # and heavier window on inter-ocular scale (smooth breathing zoom, zero cross-cut smear).
    eye_smooth = min(args.smooth_win, 0.12)
    sm_ex_det = interpolate_and_smooth(det_ex, detect_fps, smooth_sec=eye_smooth, shot_ids=det_shots)
    sm_ey_det = interpolate_and_smooth(det_ey, detect_fps, smooth_sec=eye_smooth, shot_ids=det_shots)
    sm_io_det = interpolate_and_smooth(
        det_io, detect_fps, smooth_sec=max(0.30, args.smooth_win * 1.5), shot_ids=det_shots
    )
    sm_roll_det = interpolate_and_smooth(
        det_roll, detect_fps, smooth_sec=max(0.30, args.smooth_win * 1.5), shot_ids=det_shots
    )

    t_det_arr = np.asarray(det_t, dtype=np.float64)

    tx = target_eye[0] * out_w
    ty = target_eye[1] * out_h
    target_io_px = eye_scale * out_w

    # Compute per-shot canvas-cover scale floor when border-mode == cover
    # so one tight shot never over-zooms wider shots, while eliminating letterbox seams.
    shot_cover_floor = {}
    if args.border_mode == "cover":
        for sid, sx, sy in zip(det_shots, sm_ex_det, sm_ey_det):
            req = max(
                tx / max(sx, 1.0),
                (out_w - tx) / max(src_w - sx, 1.0),
                ty / max(sy, 1.0),
                (out_h - ty) / max(src_h - sy, 1.0),
            )
            shot_cover_floor[sid] = max(shot_cover_floor.get(sid, 0.0), req * 1.01)

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    # Pass 2: Stream source at exact output fps, warp each frame with Lanczos-4, pipe to ffmpeg
    proc_in = open_ffmpeg_reader(args.input, args.start, dur, src_w, src_h, fps_str=fps_str)

    ff_out = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{out_w}x{out_h}",
        "-r",
        fps_str,
        "-i",
        "-",
    ]
    use_audio = info["has_audio"] and (not args.no_audio)
    if use_audio:
        if args.start > 0:
            ff_out += ["-ss", f"{args.start:.6f}"]
        if dur > 0:
            ff_out += ["-t", f"{dur:.6f}"]
        ff_out += ["-i", args.input]

    ff_out += [
        "-map",
        "0:v:0",
    ]
    if use_audio:
        ff_out += ["-map", "1:a:0?", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        ff_out += ["-an"]

    ff_out += [
        "-vf",
        "setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        str(args.crf),
        "-pix_fmt",
        "yuv420p",
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        args.out,
    ]
    proc_out = subprocess.Popen(ff_out, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    n_expected = max(1, int(round(dur * out_fps)))
    qa_pick = set(np.linspace(0, max(0, n_expected - 1), min(6, n_expected)).astype(int).tolist())
    qa_captured = []
    eff_scales = []
    scale_bumped = False

    fidx = 0
    exact_1to1 = (det_fps_str == fps_str)
    while True:
        frame = read_raw_frame(proc_in, src_w, src_h)
        if frame is None:
            break
        t_cur = fidx / out_fps
        if exact_1to1:
            di = min(fidx, n_det - 1)
            sx = float(sm_ex_det[di])
            sy = float(sm_ey_det[di])
            s_io = float(sm_io_det[di])
            roll = float(sm_roll_det[di]) if args.lock_roll else 0.0
            sid = det_shots[di]
        else:
            di = int(np.clip(round(t_cur * detect_fps), 0, n_det - 1))
            sid = det_shots[di]
            # Interpolate only within same shot to avoid cross-cut blending
            same = [k for k in (di - 1, di, di + 1) if 0 <= k < n_det and det_shots[k] == sid]
            sub_t = np.array([det_t[k] for k in same], dtype=np.float64)
            sx = float(np.interp(t_cur, sub_t, [sm_ex_det[k] for k in same]))
            sy = float(np.interp(t_cur, sub_t, [sm_ey_det[k] for k in same]))
            s_io = float(np.interp(t_cur, sub_t, [sm_io_det[k] for k in same]))
            roll = (
                float(np.interp(t_cur, sub_t, [sm_roll_det[k] for k in same]))
                if args.lock_roll
                else 0.0
            )

        desired_scale = target_io_px / max(s_io, 10.0)
        scale = max(0.25, min(4.5, desired_scale))
        c_floor = shot_cover_floor.get(sid, 0.0)
        if args.border_mode == "cover" and scale < c_floor:
            scale = min(4.5, c_floor)
            scale_bumped = True
        eff_scales.append((scale * s_io) / float(out_w))

        # Build exact affine matrix mapping (sx, sy) -> (tx, ty) with scale & optional roll leveling
        theta = math.radians(-roll) if args.lock_roll else 0.0
        ca = math.cos(theta) * scale
        sa = math.sin(theta) * scale
        m = np.array(
            [
                [ca, -sa, tx - (ca * sx - sa * sy)],
                [sa, ca, ty - (sa * sx + ca * sy)],
            ],
            dtype=np.float64,
        )

        if args.border_mode == "blur":
            warped = cv2.warpAffine(
                frame,
                m,
                (out_w, out_h),
                flags=cv2.INTER_LANCZOS4,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0),
            )
            mask = cv2.warpAffine(
                np.full((src_h, src_w), 255, dtype=np.uint8),
                m,
                (out_w, out_h),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=0,
            )
            if np.any(mask < 250):
                # Ambient cover-scaled heavily blurred backdrop underneath
                bg_scale = max(out_w / float(src_w), out_h / float(src_h))
                bw = int(round(src_w * bg_scale))
                bh = int(round(src_h * bg_scale))
                bg = cv2.resize(frame, (bw, bh), interpolation=cv2.INTER_AREA)
                bx0 = max(0, (bw - out_w) // 2)
                by0 = max(0, (bh - out_h) // 2)
                bg = bg[by0 : by0 + out_h, bx0 : bx0 + out_w]
                bg = cv2.GaussianBlur(bg, (0, 0), sigmaX=28, sigmaY=28)
                alpha = cv2.GaussianBlur(mask, (15, 15), 0).astype(np.float32) / 255.0
                alpha = alpha[:, :, None]
                warped = np.clip(
                    warped.astype(np.float32) * alpha + bg.astype(np.float32) * (1.0 - alpha),
                    0,
                    255,
                ).astype(np.uint8)
        elif args.border_mode == "reflect":
            warped = cv2.warpAffine(
                frame,
                m,
                (out_w, out_h),
                flags=cv2.INTER_LANCZOS4,
                borderMode=cv2.BORDER_REFLECT_101,
            )
        elif args.border_mode == "black":
            warped = cv2.warpAffine(
                frame,
                m,
                (out_w, out_h),
                flags=cv2.INTER_LANCZOS4,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0),
            )
        else:
            # cover
            warped = cv2.warpAffine(
                frame,
                m,
                (out_w, out_h),
                flags=cv2.INTER_LANCZOS4,
                borderMode=cv2.BORDER_REFLECT_101,
            )

        proc_out.stdin.write(warped.tobytes())
        if args.qa_out and fidx in qa_pick:
            qa_captured.append((t_cur, warped.copy()))
        fidx += 1

    proc_in.wait()
    proc_out.stdin.close()
    err_bytes = proc_out.stderr.read()
    ret = proc_out.wait()
    if ret != 0:
        sys.stderr.write(f"Error: ffmpeg encode failed:\n{err_bytes.decode('utf-8', 'replace')}\n")
        sys.exit(ret)

    elapsed = time.perf_counter() - t0
    eff_mean = float(np.mean(eff_scales)) if eff_scales else eye_scale
    if scale_bumped:
        sys.stderr.write(
            f"[ai_track] Info: --border-mode cover raised effective eye_scale "
            f"{eye_scale:.3f} -> {eff_mean:.3f} to eliminate letterbox borders "
            "(pass --border-mode blur to force exact eye_scale with ambient fill).\n"
        )

    # Post-render independent QA verification of eye pin accuracy
    qa_errs = []
    if args.qa_out and qa_captured:
        qa_items = []
        with KeypointDetector(need_pose=False, max_people=4) as qa_det:
            for t_cur, wbgr in qa_captured:
                people = qa_det.detect_people(wbgr)
                meas_xy = None
                eyes_xy = None
                err_txt = "no-face"
                if people:
                    best = min(
                        people,
                        key=lambda p: math.hypot(
                            p["eye_cx"] - target_eye[0], p["eye_cy"] - target_eye[1]
                        ),
                    )
                    meas_xy = (best["eye_cx"], best["eye_cy"])
                    if best.get("l_eye") and best.get("r_eye"):
                        eyes_xy = [best["l_eye"], best["r_eye"]]
                    err_px = math.hypot(
                        (best["eye_cx"] - target_eye[0]) * out_w,
                        (best["eye_cy"] - target_eye[1]) * out_h,
                    )
                    qa_errs.append(err_px)
                    err_txt = f"err={err_px:.1f}px"
                qa_items.append(
                    {
                        "bgr": wbgr,
                        "target_xy": target_eye,
                        "meas_xy": meas_xy,
                        "eyes_xy": eyes_xy,
                        "label": f"t={t_cur:.2f}s pin=({target_eye[0]:.2f},{target_eye[1]:.2f}) {err_txt}",
                    }
                )
        mean_err = float(np.mean(qa_errs)) if qa_errs else -1.0
        build_qa_sheet(
            qa_items,
            args.qa_out,
            title=f"Eye-Lock QA ({out_w}x{out_h}, pin={target_eye[0]:.2f},{target_eye[1]:.2f}, mean_err={mean_err:.1f}px)",
        )
        print(f"[ai_track] QA sheet saved: {args.qa_out} (mean eye pin error: {mean_err:.2f} px)")

    fps_proc = fidx / max(elapsed, 1e-6)
    print(
        f"[ai_track] Eye-lock rendered: {args.out} "
        f"({fidx} frames @ {fps_str} fps, {out_w}x{out_h}, backend={backend_used}, "
        f"det_rate={det_rate*100:.1f}%, {fps_proc:.1f} fps proc, {elapsed:.2f}s)"
    )


def build_parser():
    ap = argparse.ArgumentParser(
        description="AI Keypoint Subject Tracker & Pixel-Exact Eye-Lock Match-Cut Renderer."
    )
    ap.add_argument(
        "--mode",
        choices=["anchors", "eye-lock"],
        required=True,
        help="Operating mode: 'anchors' (emit render_clip anchors + JSON) or 'eye-lock' (render eye-locked MP4).",
    )
    ap.add_argument("--in", dest="input", required=True, help="Input video path.")
    ap.add_argument("--start", type=float, default=0.0, help="Start time in seconds (default: 0.0).")
    ap.add_argument(
        "--dur",
        type=float,
        default=0.0,
        help="Duration in seconds (0 = until end of clip; default: 0.0).",
    )
    ap.add_argument(
        "--seed",
        default="0.5,0.4",
        help="Normalized seed 'cx,cy' near target performer at start (default: 0.5,0.4).",
    )
    ap.add_argument(
        "--target",
        choices=["face", "upper", "torso", "hips"],
        default="upper",
        help="[anchors] Body zone to emit anchor trajectory for (default: upper).",
    )
    ap.add_argument(
        "--sample-fps",
        type=float,
        default=6.0,
        help="[anchors] Detection sampling rate in FPS (default: 6.0).",
    )
    ap.add_argument(
        "--anchor-step",
        type=float,
        default=0.5,
        help="[anchors] Time spacing in seconds between emitted --anchors knots (default: 0.5; 0 = all).",
    )
    ap.add_argument(
        "--smooth-win",
        type=float,
        default=0.25,
        help="Zero-lag smoothing window in seconds (default: 0.25).",
    )
    ap.add_argument("--out-json", default=None, help="[anchors] Path to save detailed per-frame keypoint JSON.")
    ap.add_argument(
        "--target-eye",
        default="0.50,0.34",
        help="[eye-lock] Target normalized eye midpoint 'x,y' in output frame (default: 0.50,0.34).",
    )
    ap.add_argument(
        "--eye-scale",
        type=float,
        default=0.14,
        help="[eye-lock] Target inter-ocular distance as fraction of output width (default: 0.14).",
    )
    ap.add_argument("--width", type=int, default=1080, help="[eye-lock] Output width in px (default: 1080).")
    ap.add_argument("--height", type=int, default=1920, help="[eye-lock] Output height in px (default: 1920).")
    ap.add_argument(
        "--fps",
        default="60000/1001",
        help="[eye-lock] Output CFR frame rate (e.g. 60000/1001, 60, or 'source'; default: 60000/1001).",
    )
    ap.add_argument(
        "--detect-fps",
        type=float,
        default=0.0,
        help="[eye-lock] Landmark detection sampling fps interpolated to output fps (0 = exact output fps; default: 0).",
    )
    ap.add_argument(
        "--border-mode",
        choices=["cover", "blur", "reflect", "black"],
        default="cover",
        help="[eye-lock] Canvas edge handling when eye-scale doesn't fill output aspect (default: cover).",
    )
    ap.add_argument(
        "--lock-roll",
        action="store_true",
        help="[eye-lock] Also gently level horizontal eye roll tilt.",
    )
    ap.add_argument("--crf", type=int, default=18, help="[eye-lock] H.264 CRF quality (default: 18).")
    ap.add_argument("--no-audio", action="store_true", help="[eye-lock] Output silent video.")
    ap.add_argument("--out", default=None, help="[eye-lock] Output MP4 path.")
    ap.add_argument("--qa-out", default=None, help="Optional visual QA contact sheet JPEG path.")
    return ap


def main():
    ap = build_parser()
    args = ap.parse_args()
    if not os.path.isfile(args.input):
        sys.stderr.write(f"Error: Input file not found: {args.input}\n")
        sys.exit(1)
    info = probe_video(args.input)
    if args.mode == "anchors":
        run_mode_anchors(args, info)
    else:
        run_mode_eye_lock(args, info)


if __name__ == "__main__":
    main()
