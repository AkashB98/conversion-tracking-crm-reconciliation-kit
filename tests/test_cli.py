"""CLI exit-code behaviour: demo/report 0, check is a real gate."""
import cli


def test_demo_and_report_exit_zero(capsys):
    assert cli.main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "UNEXPLAINED RESIDUAL: +$68.00" in out
    assert cli.main(["report"]) == 0


def test_check_default_threshold_fails_on_residual(capsys):
    assert cli.main(["check"]) == 1
    assert "CHECK FAIL" in capsys.readouterr().out


def test_check_with_tolerance_passes(capsys):
    assert cli.main(["check", "--max-residual-cents", "10000"]) == 0
    assert "CHECK PASS" in capsys.readouterr().out


def test_check_threshold_boundary():
    assert cli.main(["check", "--max-residual-cents", "6800"]) == 0
    assert cli.main(["check", "--max-residual-cents", "6799"]) == 1
