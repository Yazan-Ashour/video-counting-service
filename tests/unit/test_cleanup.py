"""Unit tests for expired job folder cleanup."""

import os
import time

from app.core.config import settings
from app.services import storage


def make_job_dir(root, name, age_seconds):
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "report.json").write_text("{}")
    stamp = time.time() - age_seconds
    os.utime(directory, (stamp, stamp))
    return directory


def test_old_job_folders_are_deleted_and_fresh_ones_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    jobs = tmp_path / "jobs"
    old = make_job_dir(jobs, "old", 7200)
    fresh = make_job_dir(jobs, "fresh", 10)
    assert storage.delete_expired_jobs(3600) == 1
    assert not old.exists()
    assert fresh.exists()


def test_cleanup_without_a_jobs_folder_returns_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    assert storage.delete_expired_jobs(3600) == 0


def test_cleanup_ignores_plain_files(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    stray = jobs / "stray.txt"
    stray.write_text("x")
    stamp = time.time() - 7200
    os.utime(stray, (stamp, stamp))
    assert storage.delete_expired_jobs(3600) == 0
    assert stray.exists()