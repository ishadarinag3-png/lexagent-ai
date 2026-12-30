"""Read-only inventory tests: real local Git, synthetic source strings."""
from pathlib import Path
import subprocess
import pytest

from lexagent.provision_inventory import FILES, inventory_texts, inventory_checkout, MAX_BYTES
from test_durable_service_tasks import git_fixture


def test_explicit_reference_inventory_not_coverage():
    raw = b"BNS Section 103; Section 103 of the BNS; BNSS 482; BSA s. 63; BNS 2023; section 99; BSA section 63a."
    result = inventory_texts({FILES[0]: raw})
    assert result["acts"]["BNS"]["unique_candidate_sections"] == ["103"]
    assert result["acts"]["BNSS"]["unique_candidate_sections"] == ["482"]
    assert result["acts"]["BSA"]["unique_candidate_sections"] == ["63", "63A"]
    assert not result["coverage_verified"] and not result["publication_allowed"]
    assert "BNS Section" not in str(result)


def test_path_and_size_fail_closed():
    with pytest.raises(ValueError):
        inventory_texts({"data/client-records.json": b"BNS 103"})
    with pytest.raises(ValueError):
        inventory_texts({FILES[0]: b"x"*(MAX_BYTES+1)})


def test_real_git_clean_revision_and_no_edits(tmp_path):
    repo = git_fixture(tmp_path/"v5")
    file = repo/FILES[0]
    file.parent.mkdir()
    file.write_text("BNS section 103; Section 63 BSA")
    subprocess.run(["git","add",FILES[0]],cwd=repo,check=True)
    subprocess.run(["git","commit","-m","fixture"],cwd=repo,check=True,capture_output=True)
    report = inventory_checkout(repo)
    assert report["acts"]["BNS"]["count"] == report["acts"]["BSA"]["count"] == 1
    assert len(report["revision"]) == 40
    assert subprocess.check_output(["git","status","--porcelain"],cwd=repo) == b""
    file.write_text("BNSS 482")
    with pytest.raises(ValueError):
        inventory_checkout(repo)


def test_wrong_target(tmp_path):
    repo = git_fixture(tmp_path/"other", "example/wrong")
    with pytest.raises(ValueError):
        inventory_checkout(repo)


def test_inventory_does_not_execute_git_hooks_or_filters(tmp_path):
    repo = git_fixture(tmp_path/"v5")
    file = repo/FILES[0]
    file.parent.mkdir()
    file.write_text("BNS section 103")
    (repo/".gitattributes").write_text("*.ts filter=marker\n")
    subprocess.run(["git","add",FILES[0],".gitattributes"],cwd=repo,check=True)
    subprocess.run(["git","commit","-m","fixture"],cwd=repo,check=True,capture_output=True)
    marker = tmp_path/"executed"
    hook = tmp_path/"marker.sh"
    hook.write_text("#!/bin/sh\ntouch '"+str(marker)+"'\ncat\n")
    hook.chmod(0o700)
    subprocess.run(["git","config","core.fsmonitor",str(hook)],cwd=repo,check=True)
    subprocess.run(["git","config","filter.marker.clean",str(hook)],cwd=repo,check=True)
    file.touch()
    assert inventory_checkout(repo)["acts"]["BNS"]["count"] == 1
    assert not marker.exists()
