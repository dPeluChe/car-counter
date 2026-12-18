"""Metadatos de una corrida del pipeline principal."""

from __future__ import annotations

from importlib.metadata import version

from carcounter.detection_cache import file_digest


def build_run_metadata(args, cfg, *, detector_backend, device, tracker_backend,
                       sort_tracker, cache_writer, cache_reader, vid_fps, signature=None):
    uses_cache = cache_writer is not None or cache_reader is not None
    return {
        "status": "completed", "requested_max_frames": args.max_frames, "start_frame": args.start_frame,
        "config_snapshot": cfg["raw_config"], "model_path": cfg["model_path"],
        "effective_conf": cfg["effective_conf"], "imgsz": cfg["imgsz"],
        "detector": detector_backend, "device": device,
        "tracker": tracker_backend, "requested_tracker": args.tracker,
        "tracker_parameters": getattr(sort_tracker, "options", None) or {
            key: cfg["tracker_cfg"][key] for key in ("max_age", "min_hits", "iou_threshold")
            if key in cfg["tracker_cfg"]},
        "ultralytics_version": version("ultralytics"),
        "detection_source": "cache" if cache_reader is not None else "inference",
        "cache_path": args.record_detections or args.replay_detections,
        "video_sha256": signature["video_sha256"] if uses_cache else file_digest(cfg["video_path"]),
        "source_fps": vid_fps,
    }
