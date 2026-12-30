"""The depth step must never wait on a prompt, a download or the network."""

import builtins
import logging
import socket
import time
from types import SimpleNamespace

import numpy as np
import pytest
import torch.hub

from app.cv import depth as depth_cv
from app.cv.depth import DepthEstimator, missing_local_dependencies
from app.services.image_processor import ImageProcessor

HUBCONF = '''
dependencies = ["torch"]
import torch


class _Net(torch.nn.Module):
    def forward(self, x):
        return x.mean(1)


def MiDaS_small(pretrained=True, **kwargs):
    %s
    return _Net()


def transforms():
    class T:
        small_transform = staticmethod(
            lambda rgb: torch.from_numpy(rgb).permute(2, 0, 1).float().unsqueeze(0) / 255.0)
    return T
'''


def build_hub(root, *, midas=True, backbone=True, weights=True, hubconf_body="pass"):
    root.mkdir(parents=True, exist_ok=True)
    if midas:
        repo = root / "intel-isl_MiDaS_master"
        repo.mkdir()
        (repo / "hubconf.py").write_text(HUBCONF % hubconf_body, encoding="utf-8")
    if backbone:
        (root / "rwightman_gen-efficientnet-pytorch_master").mkdir()
    if weights:
        (root / "checkpoints").mkdir()
        (root / "checkpoints" / "midas_v21_small_256.pt").write_bytes(b"x")
    return root


@pytest.fixture
def no_network(monkeypatch):
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    return attempts


@pytest.fixture
def hub(monkeypatch):
    """Point torch.hub at a directory chosen by the test."""
    def use(path):
        monkeypatch.setattr(torch.hub, "_hub_dir", str(path))
    return use


# ── what counts as "available" ─────────────────────────────────────────────

def test_an_empty_hub_is_missing_everything(tmp_path):
    missing = missing_local_dependencies(tmp_path)
    assert len(missing) == 3
    assert any("MiDaS" in m for m in missing)
    assert any("gen-efficientnet" in m for m in missing)
    assert any("midas_v21_small_256.pt" in m for m in missing)


@pytest.mark.parametrize("kwargs,what", [
    ({"midas": False}, "MiDaS"),
    ({"backbone": False}, "gen-efficientnet"),
    ({"weights": False}, "midas_v21_small_256.pt"),
])
def test_each_missing_piece_is_named(tmp_path, kwargs, what):
    missing = missing_local_dependencies(build_hub(tmp_path / "hub", **kwargs))
    assert len(missing) == 1 and what in missing[0]


def test_a_complete_hub_is_missing_nothing(tmp_path):
    assert missing_local_dependencies(build_hub(tmp_path / "hub")) == []


def test_checking_creates_nothing(tmp_path):
    hub_dir = tmp_path / "does-not-exist"
    missing_local_dependencies(hub_dir)
    assert not hub_dir.exists()


# ── missing dependencies: fail at once, no prompt, no network ──────────────

def test_missing_dependencies_mean_no_depth_immediately(tmp_path, hub, no_network, monkeypatch, caplog):
    hub(tmp_path / "empty-hub")

    def forbidden(*args, **kwargs):
        raise AssertionError("torch.hub.load must not be called when files are missing")

    monkeypatch.setattr(torch.hub, "load", forbidden)
    monkeypatch.setattr(builtins, "input", forbidden)

    est = DepthEstimator()
    started = time.perf_counter()
    with caplog.at_level(logging.WARNING, logger="app.cv.depth"):
        assert est.disparity(np.zeros((90, 160, 3), np.uint8)) is None
        assert est.disparity(np.zeros((90, 160, 3), np.uint8)) is None
    assert time.perf_counter() - started < 1.0
    assert no_network == []
    warnings = [r for r in caplog.records if "Depth model unavailable" in r.getMessage()]
    assert len(warnings) == 1, "reported once, not on every scan"
    assert "not downloaded" in warnings[0].getMessage()


def test_depth_turns_on_later_when_the_files_appear(tmp_path, hub, no_network):
    est = DepthEstimator()
    hub(tmp_path / "hub")
    assert est._ensure_loaded() is False          # nothing there yet
    build_hub(tmp_path / "hub")
    assert est._ensure_loaded() is True           # and now it is, with no restart


# ── dependencies present: loads from disk, still no prompt or network ──────

def test_a_complete_local_hub_loads_and_runs_without_network(tmp_path, hub, no_network):
    hub(build_hub(tmp_path / "hub"))
    est = DepthEstimator()
    image = np.random.default_rng(0).integers(0, 255, (60, 80, 3)).astype(np.uint8)
    disparity = est.disparity(image)
    assert disparity is not None and disparity.shape == (60, 80)
    assert no_network == []


def test_a_surprise_prompt_while_loading_is_refused_not_waited_for(tmp_path, hub, no_network):
    original_input = builtins.input
    hub(build_hub(tmp_path / "hub", hubconf_body='input("Do you trust this repository (y/N)?")'))
    est = DepthEstimator()
    started = time.perf_counter()
    assert est.disparity(np.zeros((40, 40, 3), np.uint8)) is None
    assert time.perf_counter() - started < 5.0
    assert builtins.input is original_input        # the guard was put back


def test_a_surprise_download_while_loading_is_refused(tmp_path, hub, no_network):
    hub(build_hub(tmp_path / "hub", hubconf_body=(
        'torch.hub.download_url_to_file("https://example.invalid/w.pt", "w.pt")')))
    assert DepthEstimator().disparity(np.zeros((40, 40, 3), np.uint8)) is None
    assert no_network == []


def test_the_hub_guard_is_always_restored():
    before = (torch.hub.urlopen, torch.hub.download_url_to_file, builtins.input)
    with pytest.raises(RuntimeError):
        with depth_cv._offline_hub():
            assert torch.hub.urlopen is not before[0]
            raise RuntimeError("boom")
    assert (torch.hub.urlopen, torch.hub.download_url_to_file, builtins.input) == before


# ── preloading the detectors ───────────────────────────────────────────────

def _processor(detector, parser):
    p = ImageProcessor.__new__(ImageProcessor)
    p._object_detector = detector
    p._scene_parser = parser
    return p


class _Detector:
    def __init__(self, fail=False, loads=True):
        self._model, self.fail, self.loads, self.calls = None, fail, loads, 0

    def detect(self, image):
        self.calls += 1
        if self.fail:
            raise RuntimeError("weights missing")
        self._model = object() if self.loads else None
        return image, SimpleNamespace(detected=[])


class _Parser:
    def __init__(self, fail=False, available=True):
        self.id2label, self.fail, self.available = {}, fail, available
        self.calls = 0

    def parse_scored(self, image):
        self.calls += 1
        if self.fail:
            raise RuntimeError("no model")
        if self.available:
            self.id2label = {0: "wall"}
        return (None, None) if not self.available else (np.zeros(image.shape[:2], np.int32), None)


def test_preload_loads_both_models_and_reports_seconds():
    detector, parser = _Detector(), _Parser()
    timings = _processor(detector, parser).preload_models()
    assert set(timings) == {"YOLO", "SegFormer"}
    assert all(isinstance(v, float) and v >= 0 for v in timings.values())
    assert detector.calls == 1 and parser.calls == 1


def test_a_model_that_will_not_load_is_reported_not_raised():
    timings = _processor(_Detector(fail=True), _Parser(fail=True)).preload_models()
    assert timings == {"YOLO": None, "SegFormer": None}


def test_one_failure_does_not_stop_the_other_model_loading():
    parser = _Parser()
    timings = _processor(_Detector(fail=True), parser).preload_models()
    assert timings["YOLO"] is None and isinstance(timings["SegFormer"], float)
    assert parser.calls == 1


def test_a_silently_unavailable_model_is_reported_as_unavailable():
    timings = _processor(_Detector(loads=False), _Parser(available=False)).preload_models()
    assert timings == {"YOLO": None, "SegFormer": None}
