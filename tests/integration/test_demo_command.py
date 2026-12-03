"""One-command demo acceptance test (M0.7)."""

import subprocess


def test_demo_exits_zero_and_prints_citation():
    proc = subprocess.run(
        ["bash", "scripts/demo.sh"],
        capture_output=True, check=False,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"demo failed:\n{proc.stdout}\n{proc.stderr}"
    assert "citation: https://" in proc.stdout
    assert "[demo] PASS" in proc.stdout


def test_demo_is_deterministic():
    first = subprocess.run(["bash", "scripts/demo.sh"], capture_output=True, check=False, text=True, timeout=120)
    second = subprocess.run(["bash", "scripts/demo.sh"], capture_output=True, check=False, text=True, timeout=120)
    assert first.returncode == 0 and second.returncode == 0
    lines1 = [l for l in first.stdout.splitlines() if "receipt_id" in l or "answer:" in l]
    lines2 = [l for l in second.stdout.splitlines() if "receipt_id" in l or "answer:" in l]
    # receipt ids differ only if correlation ids differ; the answer text must match
    assert [l for l in lines1 if "answer:" in l] == [l for l in lines2 if "answer:" in l]
